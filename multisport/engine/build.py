"""Build multisport dashboard data from committed verified snapshots.

Reads (read-only, never modifies):
  * desk/data/series.json — candlestick price history (time-price lab)
  * desk/data/markets.json — open NBA markets (liquidity)
  * mission/data/dashboard.json — series_points + jumps (cross-check)
  * nbaref/data/player_logs.csv — official game logs (props screener)
  * nbaref/data/prop_correlations.json — measured rho (parlay pricing)
  * nbaref/data/status.json — freshness gates
  * data/origination/board.json — Kalshi prop/total/spread quotes
  * multisport/data/series_probe.json — optional; public series probe evidence
    written by engine/series_probe.py on a networked runner. Absent = null.

Writes:
  * multisport/data/dashboard.json — consumed by the static site
  * multisport/data/series_registry.json
  * multisport/data/time_price.json
  * multisport/data/props.json
  * multisport/data/hypothesis.json

Never invents values: missing inputs produce null/UNVERIFIED rows.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import hypothesis, props, time_price
from engine.series_registry import REQUESTED_SPORTS, registry_rows

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parents[1] / "data"


def load_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {} if default is None else default


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def load_series() -> tuple[dict, dict]:
    """Return ({ticker: [(ts, price)]}, {ticker: close_ts})."""
    series: dict[str, list[tuple[int, float]]] = {}
    closes: dict[str, int] = {}
    desk = load_json(ROOT / "desk" / "data" / "series.json")
    for ticker, payload in (desk.get("series") or {}).items():
        pts = []
        for row in payload.get("points") or []:
            if len(row) >= 2 and row[0] is not None and row[1] is not None:
                pts.append((int(row[0]), float(row[1])))
        if pts:
            series[ticker] = sorted(pts)
    # Close times from desk markets (occurrence_datetime).
    markets = load_json(ROOT / "desk" / "data" / "markets.json")
    for m in markets.get("markets") or []:
        occ = m.get("occurrence_datetime")
        if occ and m.get("ticker"):
            try:
                dt = datetime.fromisoformat(str(occ).replace("Z", "+00:00"))
                closes[m["ticker"]] = int(dt.timestamp())
            except ValueError:
                pass
    # Fallback: mission series_points (same history, second source).
    mission = load_json(ROOT / "mission" / "data" / "dashboard.json")
    for ticker, pts in (mission.get("series_points") or {}).items():
        if ticker not in series and pts:
            series[ticker] = sorted((int(t), float(p)) for t, p in pts if t is not None and p is not None)
    return series, closes


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    series, closes = load_series()
    markets = load_json(ROOT / "desk" / "data" / "markets.json").get("markets") or []

    tp = time_price.summarize(series, markets, closes)

    rows = props.load_logs()
    screened = props.screen(rows)
    corr = props.load_correlations()
    pooled = {r["pair"]: r for r in corr.get("pooled") or []}
    rho_pts_reb = (pooled.get("same player, same game: PTS vs REB") or {}).get("rho")
    # Top parlay candidates: first two 9/10 legs from the same team.
    parlays = []
    by_team: dict[str, list[dict]] = {}
    for s in screened:
        by_team.setdefault(s["team"], []).append(s)
    for team, legs in list(by_team.items())[:5]:
        if len(legs) >= 2:
            parlays.append({"team": team, "legs": legs[:2], "pricing": props.parlay_price(legs[:2], rho_pts_reb)})

    probe = load_json(OUT / "series_probe.json", {}) or {}
    frozen = {h["id"]: hypothesis.freeze(h) for h in hypothesis.HYPOTHESES}
    status = load_json(ROOT / "nbaref" / "data" / "status.json")

    dashboard = {
        "meta": {
            "generated_at": now_iso(),
            "surface": "projection (safe) — no bets published; paper fills only",
            "disclaimer": "Demo != production. No strategy is claimed profitable. UNVERIFIED series are never traded.",
            "nbaref_built_at": status.get("built_at"),
            "nbaref_verified_finals": (status.get("counts") or {}).get("verified_finals"),
        },
        "requested_sports": REQUESTED_SPORTS,
        "series_registry": registry_rows(),
        "time_price": tp,
        "props": {"screened": screened[:100], "screened_count": len(screened), "parlays": parlays, "rho_pts_reb": rho_pts_reb},
        "series_probe": {
            "generated_at": probe.get("generated_at"),
            "base_url": probe.get("base_url"),
            "control": probe.get("control"),
            "control_ok": probe.get("control_ok"),
            "probes": probe.get("probes") or [],
            "notes": probe.get("notes"),
        } if probe else None,
        "hypotheses": [{"id": h["id"], "title": h["title"], "frozen_hash": frozen[h["id"]]} for h in hypothesis.HYPOTHESES],
        "markets_sample": [
            {"ticker": m.get("ticker"), "title": m.get("title"), "mid": m.get("mid"), "yes_bid": m.get("yes_bid"), "yes_ask": m.get("yes_ask")}
            for m in markets[:20]
        ],
    }
    (OUT / "dashboard.json").write_text(json.dumps(dashboard, indent=1), encoding="utf-8")
    (OUT / "series_registry.json").write_text(json.dumps(registry_rows(), indent=1), encoding="utf-8")
    (OUT / "time_price.json").write_text(json.dumps(tp, indent=1), encoding="utf-8")
    (OUT / "props.json").write_text(json.dumps({"screened": screened[:100], "count": len(screened), "parlays": parlays}, indent=1), encoding="utf-8")
    (OUT / "hypothesis.json").write_text(
        json.dumps({"hypotheses": hypothesis.HYPOTHESES, "frozen_hashes": frozen}, indent=1), encoding="utf-8"
    )
    print(f"dashboard: {tp['tickers']} tickers, {tp['points']} points, {tp['sharp_moves_ge_0_10']} sharp moves, {len(screened)} props screened")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
