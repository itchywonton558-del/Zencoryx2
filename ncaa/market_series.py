#!/usr/bin/env python3
"""Build compact time-price replay series from validated contract quote rows.

No sample series or network requests are generated. Inputs should be archival
observations containing contract_price (0..1) and source timestamps.
"""
from __future__ import annotations
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from ncaa.validate_observations import validate

WINDOWS = {"seconds": 60, "minutes": 3600, "hours": 86400, "day": 86400, "week": 604800, "all": None}


def build(rows, *, now=None, window="all", jump_threshold=0.10):
    errors = validate(rows)
    if errors:
        raise ValueError("invalid observations: " + "; ".join(errors))
    if window not in WINDOWS:
        raise ValueError("window must be seconds, minutes, hours, day, week, or all")
    if not 0 < jump_threshold <= 1:
        raise ValueError("jump threshold must be in (0,1]")
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=WINDOWS[window]) if WINDOWS[window] is not None else None
    groups = {}
    for row in rows:
        p = row.get("contract_price")
        if p is None: continue
        ts = datetime.fromisoformat(row["event_time_utc"].replace("Z", "+00:00"))
        if cutoff and ts < cutoff: continue
        key = (row["market_id"], row["selection"])
        groups.setdefault(key, []).append((ts, row))
    result = []
    for (market, selection), points in sorted(groups.items()):
        points.sort(key=lambda item: item[0])
        ticks = []
        jumps = []
        previous = None
        for ts, row in points:
            price = row["contract_price"]
            tick = {"time": ts.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"), "price": price,
                    "bid": row.get("contract_bid"), "ask": row.get("contract_ask"),
                    "bid_size": row.get("bid_size"), "ask_size": row.get("ask_size"),
                    "source_url": row["source_url"], "retrieved_at_utc": row["retrieved_at_utc"]}
            ticks.append(tick)
            if previous is not None:
                delta = price - previous["price"]
                if abs(delta) + 1e-12 >= jump_threshold:
                    jumps.append({"from_time": previous["time"], "to_time": tick["time"], "from_price": previous["price"], "to_price": price, "delta": round(delta, 8), "cause": None, "cause_status": "UNVERIFIED"})
            previous = tick
        result.append({"market_id": market, "selection": selection, "points": ticks, "jumps_ge_threshold": jumps})
    return {"window": window, "jump_threshold": jump_threshold, "series": result, "source_note": "Every point retains its source URL and retrieval timestamp; jump cause is UNVERIFIED unless separately sourced."}


def main(argv):
    if len(argv) not in (2, 3):
        print("usage: python3 ncaa/market_series.py OBSERVATIONS.json [window]", file=sys.stderr); return 2
    try:
        rows = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        out = build(rows, window=argv[2] if len(argv) == 3 else "all")
        print(json.dumps(out, indent=2))
        return 0
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"REJECTED — {exc}", file=sys.stderr); return 1

if __name__ == "__main__": raise SystemExit(main(sys.argv))
