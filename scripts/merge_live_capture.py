#!/usr/bin/env python3
"""Fan-out step: copy the live-capture summary into data/site_bundle.json under `live_capture`.

Reads (written by pipeline/live_capture.py in the same workflow run):
  data/live-capture/site_refresh.json
  data/live-capture/capture_status.json
Writes:
  data/site_bundle.json  (adds/updates the top-level `live_capture` key; every other key untouched)

The merged block is a compact summary — the full detail stays in data/live-capture/*.json.
Nothing is inferred: if the capture files are missing the key is left out and the script says so.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT / "data" / "live-capture"
BUNDLE = ROOT / "data" / "site_bundle.json"


def build_summary() -> dict | None:
    refresh_path = CAPTURE / "site_refresh.json"
    if not refresh_path.is_file():
        return None
    refresh = json.loads(refresh_path.read_text(encoding="utf-8"))
    status = {}
    status_path = CAPTURE / "capture_status.json"
    if status_path.is_file():
        status = json.loads(status_path.read_text(encoding="utf-8"))
    markets = refresh.get("markets") or []
    history = refresh.get("price_history") or []
    topics = refresh.get("topics") or {}
    return {
        "generated_at_utc": refresh.get("generated_at_utc"),
        "capture_status_url": "data/live-capture/capture_status.json",
        "desk_snapshot_url": "data/live-capture/desk_snapshot.json",
        "price_history_url": "data/live-capture/kalshi_price_history.json",
        "orderbooks_url": "data/live-capture/kalshi_orderbooks.json",
        "injury_url": "data/live-capture/nba_injury_latest.json",
        "kpis": refresh.get("kpis") or {},
        "gates": refresh.get("gates") or {},
        "errors": refresh.get("errors") or [],
        "unverified": status.get("unverified") or [],
        "topics": {k: {"label": v.get("label"), "count": v.get("count")} for k, v in topics.items()},
        "markets": markets[:30],
        "settled": (refresh.get("settled") or [])[:20],
        "price_history": history[:12],
        "flow_events": (refresh.get("flow_events") or [])[:40],
        "scoreboard": (refresh.get("scoreboard") or [])[:16],
        "injury": refresh.get("injury") or {},
        "note": ("Live capture from official endpoints (Kalshi DEMO public REST, ESPN scoreboard, NBA injury PDF). "
                 "Each value keeps source_url + retrieved_at_utc in the full files under data/live-capture/."),
    }


def main() -> int:
    if not BUNDLE.is_file():
        print("site_bundle.json not found — run scripts/run_pipeline.py first", file=sys.stderr)
        return 1
    summary = build_summary()
    if summary is None:
        print("data/live-capture/site_refresh.json missing — nothing to merge (bundle left untouched)")
        return 0
    bundle = json.loads(BUNDLE.read_text(encoding="utf-8"))
    previous = bundle.get("live_capture")
    if previous == summary:
        print("site_bundle.json live_capture already up to date")
        return 0
    bundle["live_capture"] = summary
    BUNDLE.write_text(json.dumps(bundle, indent=2) + "\n", encoding="utf-8")
    print(f"merged live_capture into {BUNDLE.relative_to(ROOT)} "
          f"(kpis: {len(summary['kpis'])} keys, markets: {len(summary['markets'])}, "
          f"history events: {len(summary['price_history'])}, topics: {len(summary['topics'])})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
