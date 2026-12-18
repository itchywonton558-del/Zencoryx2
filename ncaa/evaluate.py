#!/usr/bin/env python3
"""Offline NCAA probability/price evaluation; does not create or place picks.

Each input row is an already timestamped forecast and settled result. This tool
is deliberately not a source verifier: callers must independently establish
authority, quote executability and settlement correctness. The evaluation
fails closed on missing provenance, non-walk-forward timestamps or inadequate
independent game-day clusters.
"""
from __future__ import annotations

import json
import math
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REQUIRED = {"strategy_id", "competition", "event_id", "game_date", "forecast_at_utc", "settled_at_utc", "source_url", "model_probability", "market_probability", "offered_decimal_odds", "fee_per_unit", "outcome"}


def parse_time(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("timestamp missing")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("timestamp must include timezone")
    return dt.astimezone(timezone.utc)


def validate_rows(rows: Any) -> list[dict[str, Any]]:
    if not isinstance(rows, list) or not rows:
        raise ValueError("dataset must be a non-empty array; no evidence is available")
    clean = []
    ids = set()
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"row {i}: expected object")
        missing = REQUIRED - row.keys()
        if missing:
            raise ValueError(f"row {i}: missing fields: {', '.join(sorted(missing))}")
        if row["outcome"] not in (0, 1, False, True):
            raise ValueError(f"row {i}: outcome must be binary 0/1")
        for key in ("model_probability", "market_probability"):
            value = row[key]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                raise ValueError(f"row {i}: {key} must be a probability in [0,1]")
        odds, fee = row["offered_decimal_odds"], row["fee_per_unit"]
        if isinstance(odds, bool) or not isinstance(odds, (int, float)) or odds <= 1:
            raise ValueError(f"row {i}: offered_decimal_odds must be > 1")
        if isinstance(fee, bool) or not isinstance(fee, (int, float)) or fee < 0:
            raise ValueError(f"row {i}: fee_per_unit must be >= 0")
        if not all(isinstance(row[k], str) and row[k].strip() for k in ("strategy_id", "competition", "event_id", "game_date", "source_url")):
            raise ValueError(f"row {i}: identifiers, game date and source URL are required")
        if not row["source_url"].startswith("https://"):
            raise ValueError(f"row {i}: source_url must use HTTPS")
        forecast, settled = parse_time(row["forecast_at_utc"]), parse_time(row["settled_at_utc"])
        if settled <= forecast:
            raise ValueError(f"row {i}: settlement must occur after forecast")
        identity = (row["strategy_id"], row["event_id"], row["forecast_at_utc"])
        if identity in ids:
            raise ValueError(f"row {i}: duplicate strategy/event/forecast")
        ids.add(identity)
        clean.append({**row, "outcome": int(row["outcome"]), "model_probability": float(row["model_probability"]), "market_probability": float(row["market_probability"])})
    return clean


def _brier(prob: list[float], y: list[int]) -> float:
    return sum((p - o) ** 2 for p, o in zip(prob, y)) / len(y)


def _logloss(prob: list[float], y: list[int]) -> float:
    eps = 1e-15
    return -sum(o * math.log(min(1-eps, max(eps, p))) + (1-o) * math.log(min(1-eps, max(eps, 1-p))) for p, o in zip(prob, y)) / len(y)


def _roi(rows: list[dict[str, Any]], edge_threshold: float, unit_stake: float) -> tuple[float, int, float]:
    selected = [r for r in rows if r["model_probability"] - r["market_probability"] >= edge_threshold]
    net = sum((unit_stake * (r["offered_decimal_odds"] - 1) if r["outcome"] else -unit_stake) - r["fee_per_unit"] * unit_stake for r in selected)
    risk = unit_stake * len(selected)
    return (net / risk if risk else 0.0, len(selected), net)


def _cluster_bootstrap(rows: list[dict[str, Any]], edge_threshold: float, unit_stake: float, reps: int, seed: int) -> list[float]:
    clusters: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        clusters.setdefault(r["game_date"], []).append(r)
    keys = sorted(clusters)
    rng = random.Random(seed)
    estimates = []
    for _ in range(reps):
        sampled = [r for key in (rng.choice(keys) for _ in keys) for r in clusters[key]]
        roi, n, _ = _roi(sampled, edge_threshold, unit_stake)
        if n:
            estimates.append(roi)
    return sorted(estimates)


def evaluate(rows: Any, *, min_clusters: int = 500, min_selections: int = 200, edge_threshold: float = 0.0, unit_stake: float = 1.0, bootstrap_reps: int = 2000, seed: int = 20261218) -> dict[str, Any]:
    if min_clusters < 1 or min_selections < 1 or unit_stake <= 0 or bootstrap_reps < 100:
        raise ValueError("invalid evaluation gate parameters")
    data = validate_rows(rows)
    y = [r["outcome"] for r in data]
    model = [r["model_probability"] for r in data]
    market = [r["market_probability"] for r in data]
    groups = sorted({r["game_date"] for r in data})
    model_roi, n_picks, net = _roi(data, edge_threshold, unit_stake)
    market_selected = [r for r in data if r["market_probability"] - (1 + r["fee_per_unit"]) / r["offered_decimal_odds"] >= edge_threshold]
    market_net = sum((unit_stake * (r["offered_decimal_odds"] - 1) if r["outcome"] else -unit_stake) - r["fee_per_unit"] * unit_stake for r in market_selected)
    market_n = len(market_selected)
    market_risk = unit_stake * market_n
    market_roi = market_net / market_risk if market_risk else 0.0
    boot = _cluster_bootstrap(data, edge_threshold, unit_stake, bootstrap_reps, seed) if n_picks else []
    low = boot[max(0, int(.025 * len(boot)) - 1)] if boot else None
    high = boot[min(len(boot)-1, int(.975 * len(boot)))] if boot else None
    enough = len(groups) >= min_clusters and n_picks >= min_selections
    return {
        "status": "EVIDENCE_GATE_PASS" if enough else "INSUFFICIENT_EVIDENCE",
        "n_observations": len(data), "n_independent_game_dates": len(groups),
        "model_brier": _brier(model, y), "market_brier": _brier(market, y),
        "model_log_loss": _logloss(model, y), "market_log_loss": _logloss(market, y),
        "edge_threshold": edge_threshold, "unit_stake": unit_stake,
        "selected_selections": n_picks, "net_profit_units": net,
        "net_roi": model_roi, "cluster_bootstrap_95pct_roi_interval": [low, high],
        "market_baseline_selected": market_n, "market_baseline_net_profit_units": market_net, "market_baseline_roi": market_roi,
        "profit_gate_pass": bool(enough and low is not None and low > 0 and _logloss(model, y) <= _logloss(market, y)),
        "limitations": ["Inputs are not source-authenticated by this program.", "No same-game correlation adjustment for multi-leg parlays.", "A passing numerical gate alone does not establish lawful data access or executable fills."],
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python3 ncaa/evaluate.py HISTORICAL_FORECASTS.json", file=sys.stderr); return 2
    try:
        rows = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        print(json.dumps(evaluate(rows), indent=2, sort_keys=True))
        return 0
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"REJECTED — {exc}", file=sys.stderr); return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
