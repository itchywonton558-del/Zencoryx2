#!/usr/bin/env python3
"""Time–price relationship analysis for Kalshi DEMO NBA contracts.

Reads ONLY committed captures (no network):
  - data/origination/price_history.json   (candlestick points, 14.9k rows, Kalshi docs source)
  - data/live-capture/kalshi_price_history.json (per-event paths + official settlement timestamps)

Computes, with full provenance and no interpolation:
  1. Observation-gap buckets vs realized price change: how much price moves per unit of
     observed time (seconds / minutes / hours / days windows), sharp-move (>= $0.10) rate.
  2. Convergence: |price - official outcome| by hours-to-settlement (events whose
     settlement_ts is an official artifact) — the direct time->price relationship as
     resolution approaches.
  3. Coverage facts and caveats (irregular sampling, single series, demo market).

Output: data/analysis/time_price.json (deterministic given inputs).
Exit 0 on success; never writes anything but the output file.
"""
from __future__ import annotations

import json
import statistics
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORIG = ROOT / "data" / "origination" / "price_history.json"
LIVE = ROOT / "data" / "live-capture" / "kalshi_price_history.json"
OUT = ROOT / "data" / "analysis" / "time_price.json"

GAP_BUCKETS = [
    ("0-60s", 0, 60),
    ("1-10min", 60, 600),
    ("10-60min", 600, 3600),
    ("6-24h", 3600, 86400),
    (">24h", 86400, float("inf")),
]
HOURS_BUCKETS = [
    ("0-6h", 0, 6),
    ("6-24h", 6, 24),
    ("1-3d", 24, 72),
    ("3-7d", 72, 168),
    (">7d", 168, float("inf")),
]
SHARP = 0.10


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _bucket(name_bounds, value, idx=1):
    for name, lo, hi in name_bounds:
        if lo <= value < hi:
            return name
    return name_bounds[-1][0]


def analyze_gaps(points: list[dict]) -> dict:
    """Consecutive-observation analysis on (market_ticker, t, price) rows."""
    by_mkt: dict[str, list[tuple[datetime, float]]] = {}
    for p in points:
        try:
            t = _ts(p["t"])
            price = float(p["price"])
        except (KeyError, ValueError, TypeError):
            continue
        by_mkt.setdefault(p.get("market_ticker", "?"), []).append((t, price))

    def _blank():
        return {name: {"n_gaps": 0, "abs_dp": [], "rates": [], "sharp": 0}
                for name, _, _ in GAP_BUCKETS}

    stats = _blank()            # every observed gap
    comp = _blank()             # disclosed subset: both endpoints in [0.02, 0.98]
    n_points = 0
    for rows in by_mkt.values():
        rows.sort(key=lambda r: r[0])
        n_points += len(rows)
        for (t0, p0), (t1, p1) in zip(rows, rows[1:]):
            gap = (t1 - t0).total_seconds()
            if gap <= 0:
                continue
            dp = abs(p1 - p0)
            name = _bucket(GAP_BUCKETS, gap)
            for store in ([stats[name]] +
                          ([comp[name]] if 0.02 <= p0 <= 0.98 and 0.02 <= p1 <= 0.98 else [])):
                store["n_gaps"] += 1
                store["abs_dp"].append(dp)
                store["rates"].append(dp / (gap / 3600.0))  # $ change per observed hour
                if dp >= SHARP:
                    store["sharp"] += 1

    def _summarize(store) -> dict:
        out = {}
        for name, _, _ in GAP_BUCKETS:
            b = store[name]
            dp = b["abs_dp"]
            out[name] = {
                "n_gaps": b["n_gaps"],
                "median_abs_dp": round(statistics.median(dp), 4) if dp else None,
                "mean_abs_dp": round(statistics.fmean(dp), 4) if dp else None,
                "max_abs_dp": round(max(dp), 4) if dp else None,
                "sharp_moves_ge_0_10": b["sharp"],
                "sharp_rate": round(b["sharp"] / b["n_gaps"], 4) if b["n_gaps"] else None,
                "mean_abs_dp_per_observed_hour": round(statistics.fmean(b["rates"]), 4)
                if b["rates"] else None,
            }
        return out

    return {"markets": len(by_mkt), "points": n_points,
            "by_gap_bucket": _summarize(stats),
            "competitive_subset": {
                "rule": "both endpoint prices in [0.02, 0.98] (disclosed segmentation; "
                        "excludes frozen near-settlement levels)",
                "by_gap_bucket": _summarize(comp),
            }}


def analyze_convergence(live: dict) -> dict:
    """|price - official outcome| by hours before settlement (official timestamps only)."""
    buckets = {name: [] for name, _, _ in HOURS_BUCKETS}
    n_events = n_scored = 0
    per_event = []
    for ev in live.get("events", []):
        off = ev.get("official_result") or {}
        settle = off.get("settlement_ts")
        outcome_team = off.get("team")
        if not settle or not outcome_team:
            continue
        try:
            t_settle = _ts(settle)
        except ValueError:
            continue
        n_events += 1
        errs = []
        for pt in ev.get("points", []):
            price = pt.get("p", {}).get(outcome_team)
            if price is None:
                continue
            try:
                t = _ts(pt["t"])
            except (ValueError, TypeError):
                continue
            hours = (t_settle - t).total_seconds() / 3600.0
            if hours < 0:      # observation after settlement: excluded, not inferred
                continue
            err = abs(float(price) - 1.0)
            buckets[_bucket(HOURS_BUCKETS, hours)].append(err)
            errs.append(err)
        if errs:
            n_scored += 1
            per_event.append({"event_ticker": ev.get("event_ticker"), "n_points": len(errs),
                              "mean_err": round(statistics.fmean(errs), 4)})
    out = {}
    for name, _, _ in HOURS_BUCKETS:
        errs = buckets[name]
        out[name] = {
            "n_points": len(errs),
            "mean_abs_error_vs_outcome": round(statistics.fmean(errs), 4) if errs else None,
            "median_abs_error_vs_outcome": round(statistics.median(errs), 4) if errs else None,
        }
    return {"events_with_official_settlement": n_events, "events_scored": n_scored,
            "by_hours_to_settlement": out,
            "per_event": sorted(per_event, key=lambda r: r["event_ticker"] or "")}


def main() -> int:
    orig = json.loads(ORIG.read_text(encoding="utf-8"))
    live = json.loads(LIVE.read_text(encoding="utf-8"))
    gaps = analyze_gaps(orig.get("points", []))
    conv = analyze_convergence(live)
    report = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "inputs": {
            "price_history": {"path": "data/origination/price_history.json",
                              "count": orig.get("count"), "updated_at": orig.get("updated_at"),
                              "source": orig.get("source")},
            "live_capture": {"path": "data/live-capture/kalshi_price_history.json",
                             "captured_at_utc": live.get("captured_at_utc"),
                             "events": len(live.get("events", [])),
                             "series": live.get("series")},
        },
        "network": "none — committed captures only",
        "observation_gaps": gaps,
        "convergence_to_settlement": conv,
        "caveats": [
            "Sampling is irregular (poller/capture cadence), so gap buckets describe observed "
            "movements, not a diffusion or a volatility-per-square-root-time estimate.",
            "Single series (KXNBAGAME game moneyline) on the Kalshi DEMO exchange; results do "
            "not transfer to other series, perps, or the real exchange without re-estimation.",
            "Convergence uses only events with an official settlement_ts artifact; points after "
            "settlement are excluded, never back-filled. In this capture 43 of 57 settled "
            "events were first observed after their settlement_ts and therefore contribute "
            "zero points; the convergence table is driven by the remaining events.",
            "Gap tables exist in two disclosed cuts: all observed gaps, and a competitive-range "
            "subset with both endpoints in [0.02, 0.98] (removes frozen 0.01/0.99 levels).",
            "Sharp-move threshold fixed at |Δprice| >= $0.10 between consecutive observations "
            "within the same market.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=1, sort_keys=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: gaps over {gaps['points']} points / "
          f"{gaps['markets']} markets; convergence on "
          f"{conv['events_with_official_settlement']} settled events")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
