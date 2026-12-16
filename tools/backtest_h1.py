#!/usr/bin/env python3
"""H1 backtest — favorite-longshot bias on Kalshi NBA game-winner markets.

Hypothesis (strategies/hypotheses.md, H1): YES contracts priced as longshots
(<= threshold) settle less often than their price implies, so buying the NO
side at close has positive expected value.

Evidence rules (NON-NEGOTIABLE):
  * Only markets with an explicit Kalshi `result` of "yes" or "no" are used.
  * Entry price = the market's last recorded price (`last_price_dollars`).
    This is a CLOSE-PRICE approximation, NOT tick-level entry; every output
    carries `"entry_price_note"` saying so. No fills are invented.
  * Sample-size gate: a profitability claim requires >= 100 settled markets in
    the cell; below that the cell is reported with `"claim": "insufficient_n"`
    regardless of ROI.
  * Luck: the binomial z-score vs the break-even rate is reported per cell;
    |z| < 1.96 => "within noise" (no skill claim).

Usage:
  python tools/backtest_h1.py                 # aggregates committed snapshots
  python tools/backtest_h1.py --out data/backtest_h1.json
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import os
import random
from datetime import datetime, timezone
from typing import Any, Optional

THRESHOLDS = [0.10, 0.12, 0.15]
MIN_N_CLAIM = 100


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_settled_markets() -> list[dict]:
    """Aggregate every settled NBA market available in committed snapshots."""
    by_ticker: dict[str, dict] = {}

    def add(ms: list[dict]) -> None:
        for m in ms:
            t = m.get("ticker")
            if t and m.get("result") in ("yes", "no"):
                by_ticker[t] = m

    p = "data/kalshi/settled_nba_markets.json"
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            add(json.load(fh).get("data", {}).get("markets") or [])

    for f in sorted(glob.glob("data/kalshi/settled_series_*.json")):
        try:
            with open(f, encoding="utf-8") as fh:
                add(json.load(fh).get("data", {}).get("markets") or [])
        except (ValueError, OSError):
            continue

    for f in sorted(glob.glob("data/kalshi/settled_event_*.json")):
        try:
            with open(f, encoding="utf-8") as fh:
                data = json.load(fh).get("data") or {}
        except (ValueError, OSError):
            continue
        add(data.get("markets") or (data.get("event") or {}).get("markets") or [])

    return list(by_ticker.values())


def close_price(m: dict) -> Optional[float]:
    lp = m.get("last_price_dollars")
    if lp is None:
        return None
    try:
        v = float(lp)
    except (TypeError, ValueError):
        return None
    return v if 0.0 < v < 1.0 else None


def binom_z(p_hat: float, p0: float, n: int) -> Optional[float]:
    if n <= 0 or p0 <= 0 or p0 >= 1:
        return None
    se = math.sqrt(p0 * (1 - p0) / n)
    return (p_hat - p0) / se if se > 0 else None


def bootstrap_roi_ci(pnls: list[float], rounds: int = 2000, seed: int = 20261216):
    if not pnls:
        return None
    rng = random.Random(seed)
    n = len(pnls)
    rois = []
    for _ in range(rounds):
        s = sum(pnls[rng.randrange(n)] for _ in range(n))
        rois.append(s / n)
    rois.sort()
    return [round(rois[int(0.025 * rounds)], 4), round(rois[int(0.975 * rounds)], 4)]


def cell(markets: list[dict], thr: float) -> dict[str, Any]:
    subset = [m for m in markets if (close_price(m) or 2.0) <= thr]
    n = len(subset)
    out: dict[str, Any] = {
        "threshold": thr,
        "n": n,
        "claim": "insufficient_n" if n < MIN_N_CLAIM else "evaluated",
        "entry_price_note": (
            "entry = last_price_dollars (close-price approximation; NOT "
            "tick-level fills; no slippage/fees modeled)"),
    }
    if n == 0:
        return out

    yes_settle = sum(1 for m in subset if m.get("result") == "yes")
    mean_price = sum(close_price(m) for m in subset) / n
    out["yes_settle_rate"] = round(yes_settle / n, 4)
    out["mean_yes_price"] = round(mean_price, 4)
    out["bias_gap"] = round(mean_price - yes_settle / n, 4)  # >0 => YES overpriced

    # --- Buy NO at close on longshots ---
    no_pnls = [(1.0 - close_price(m)) * -1 + (1.0 if m.get("result") == "no" else 0.0)
               for m in subset]
    # equivalently: payoff(1 if no) - cost(1 - yes_price)
    no_hit = sum(1 for m in subset if m.get("result") == "no")
    no_roi = sum(no_pnls) / n
    no_z = binom_z(no_hit / n, 1 - mean_price, n)
    out["buy_no"] = {
        "roi_per_contract": round(no_roi, 4),
        "hit_rate": round(no_hit / n, 4),
        "break_even_rate_at_mean_price": round(1 - mean_price, 4),
        "z_vs_break_even": round(no_z, 3) if no_z is not None else None,
        "noise": (abs(no_z) < 1.96) if no_z is not None else None,
        "bootstrap_roi_95ci": bootstrap_roi_ci(no_pnls),
    }

    # --- Baseline: buy YES on the same subset (what a naive bettor does) ---
    yes_pnls = [(1.0 if m.get("result") == "yes" else 0.0) - close_price(m)
                for m in subset]
    yes_z = binom_z(yes_settle / n, mean_price, n)
    out["buy_yes_baseline"] = {
        "roi_per_contract": round(sum(yes_pnls) / n, 4),
        "hit_rate": round(yes_settle / n, 4),
        "z_vs_break_even": round(yes_z, 3) if yes_z is not None else None,
        "bootstrap_roi_95ci": bootstrap_roi_ci(yes_pnls),
    }

    # --- Volume quartile robustness (does the edge live in illiquid games?) ---
    with_vol = [(m, float(m.get("volume_fp") or 0)) for m in subset]
    with_vol.sort(key=lambda x: x[1])
    if n >= 20:
        q = n // 4
        lo = with_vol[:q] or with_vol[:1]
        hi = with_vol[-q:] or with_vol[-1:]
        def roi(cells):
            pnls = [(1.0 - close_price(m)) * -1 + (1.0 if m.get("result") == "no" else 0.0)
                    for m, _ in cells]
            return round(sum(pnls) / len(pnls), 4)
        out["buy_no_roi_low_volume_quartile"] = roi(lo)
        out["buy_no_roi_high_volume_quartile"] = roi(hi)

    if n >= MIN_N_CLAIM:
        z = out["buy_no"]["z_vs_break_even"]
        out["claim"] = ("profitable_beyond_noise" if (z is not None and z >= 1.96
                                                      and no_roi > 0)
                        else "no_edge_or_within_noise")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/backtest_h1.json")
    args = ap.parse_args()

    markets = load_settled_markets()
    game_markets = [m for m in markets
                    if (m.get("ticker") or "").upper().startswith("KXNBAGAME")]
    # Fallback: if no KXNBAGAME prefix, game-winner markets are those whose
    # event_ticker matches the game pattern KXNBAGAME-*.
    if not game_markets:
        game_markets = [m for m in markets
                        if "NBAGAME" in (m.get("event_ticker") or "").upper()]

    result = {
        "generated_at": utcnow(),
        "strategy": "H1 favorite-longshot (buy NO on longshots at close)",
        "preregistration": "strategies/hypotheses.md#h1",
        "source_data": [
            "data/kalshi/settled_nba_markets.json",
            "data/kalshi/settled_event_*.json",
            "data/kalshi/settled_series_*.json",
        ],
        "settlement_source": "Kalshi market.result (yes/no) — cross-checked "
                             "against official NBA finals separately by "
                             "tools/nba_sync.py results feed",
        "universe": {
            "settled_nba_markets_total": len(markets),
            "game_winner_markets": len(game_markets),
        },
        "cells": [cell(game_markets, t) for t in THRESHOLDS],
        "all_settled_market_types_cell": [cell(markets, t) for t in THRESHOLDS],
        "caveats": [
            "Close-price approximation for entry; real fills need tick data "
            "(market tape route unverified on demo — see tape_probe.json).",
            "No fees/slippage modeled (Kalshi taker fees would reduce ROI).",
            "Cells with n < 100 are marked insufficient_n and must not be "
            "presented as profitable.",
            "Selection: thresholds pre-specified in hypotheses.md; no "
            "threshold mining beyond the three listed.",
        ],
    }

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1)

    print(f"settled NBA markets: {len(markets)}; game-winner: {len(game_markets)}")
    for c in result["cells"]:
        bn = c.get("buy_no", {})
        print(f"  thr={c['threshold']:.2f} n={c['n']:4d} claim={c['claim']:26s} "
              f"roi_no={bn.get('roi_per_contract')} z={bn.get('z_vs_break_even')} "
              f"gap={c.get('bias_gap')}")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
