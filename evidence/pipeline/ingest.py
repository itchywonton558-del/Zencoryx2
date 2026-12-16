"""Scheduled live refresher (intended for GitHub Actions `refresh-data.yml`).

Refreshes official NBA scoreboard, latest 15-minute NBA injury PDF (archived with
SHA-256 checksum), and Kalshi public/demo exchange status + market quotes into a
staging check. Exits non-zero WITHOUT overwriting committed snapshot files if any
blocking provenance or consistency gate fails.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from pipeline.gates import has_blocking_failure, run_gates

SCOREBOARD_URL = "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json"
DEMO_STATUS_URL = "https://external-api.demo.kalshi.co/trade-api/v2/exchange/status"
PROD_MARKETS_URL = "https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker=KXNBAGAME&status=open&limit=50"
DEMO_SETTLED_URL = "https://demo-api.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=settled&limit=10"
UA = {"User-Agent": "Zencoryx2-DataRefresh/1.0 (https://github.com/itchywonton558-del/Zencoryx2)"}


def fetch_bytes(url: str, timeout: float = 20.0) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def latest_quarter_hour_et_pdf_url(now_utc: datetime) -> tuple[str, str]:
    """Build candidate NBA injury PDF URL for the most recent 15-min mark in America/New_York."""
    from datetime import timedelta
    try:
        from zoneinfo import ZoneInfo

        et = now_utc.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        et = now_utc - timedelta(hours=5)
    minute = (et.minute // 15) * 15
    et = et.replace(minute=minute, second=0, microsecond=0)
    ampm = "AM" if et.hour < 12 else "PM"
    hr12 = et.hour % 12 or 12
    stamp = f"{et.strftime('%Y-%m-%d')}_{hr12:02d}_{minute:02d}{ampm}"
    return stamp, f"https://ak-static.cms.nba.com/referee/injury/Injury-Report_{stamp}.pdf"


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh official NBA & Kalshi snapshots with provenance gates.")
    parser.add_argument("--dry-run", action="store_true", help="Fetch and verify without writing files.")
    parser.add_argument("--archive-pdf", action="store_true", help="Download latest NBA injury PDF to data/injuries/pdfs/.")
    args = parser.parse_args()

    now_utc = datetime.now(timezone.utc)
    now_iso = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"[ingest] Starting refresh at {now_iso}")

    raw_sb = fetch_bytes(SCOREBOARD_URL)
    sb = json.loads(raw_sb.decode("utf-8"))
    raw_status = fetch_bytes(DEMO_STATUS_URL)
    demo_status = json.loads(raw_status.decode("utf-8"))
    raw_mkts = fetch_bytes(PROD_MARKETS_URL)
    prod_mkts = json.loads(raw_mkts.decode("utf-8"))
    print(
        f"[ingest] Scoreboard meta={sb.get('meta', {}).get('time')} "
        f"games={len(sb.get('scoreboard', {}).get('games', []))} | "
        f"demo_active={demo_status.get('exchange_active')} | "
        f"prod_open_kxnbagame={len(prod_mkts.get('markets', []))}"
    )

    if args.archive_pdf:
        stamp, pdf_url = latest_quarter_hour_et_pdf_url(now_utc)
        try:
            pdf_bytes = fetch_bytes(pdf_url)
            digest = hashlib.sha256(pdf_bytes).hexdigest()
            print(f"[ingest] Downloaded {pdf_url} ({len(pdf_bytes)} bytes, sha256={digest[:16]}...)")
            if not args.dry_run:
                pdf_dir = Path(__file__).resolve().parent.parent / "data" / "injuries" / "pdfs"
                pdf_dir.mkdir(parents=True, exist_ok=True)
                out_path = pdf_dir / f"Injury-Report_{stamp}.pdf"
                out_path.write_bytes(pdf_bytes)
        except Exception as exc:
            print(f"[ingest] WARN: Could not fetch candidate PDF {pdf_url}: {exc}")

    # Load existing workspace data, patch refreshed official scoreboard/status, and gate-check
    data_dir = Path(__file__).resolve().parent.parent / "data"
    standings = json.loads((data_dir / "standings.json").read_text())
    team_stats = json.loads((data_dir / "team_stats.json").read_text())
    arenas = json.loads((data_dir / "arenas.json").read_text())
    schedule = json.loads((data_dir / "schedule.json").read_text())
    manifest = json.loads((data_dir / "injuries/manifest.json").read_text())
    latest_path = data_dir / "injuries" / f"{manifest['latest_revision_id']}.json"
    injury_latest = json.loads(latest_path.read_text())
    kalshi = json.loads((data_dir / "kalshi_markets.json").read_text())

    # Update matching schedule games from live official scoreboard
    sb_games = {g["gameId"]: g for g in sb.get("scoreboard", {}).get("games", [])}
    updated_games = 0
    for g in schedule["games"]:
        live = sb_games.get(g["game_id"])
        if not live:
            continue
        g["game_status"] = int(live.get("gameStatus", g["game_status"]))
        g["status_text"] = str(live.get("gameStatusText", g["status_text"])).strip()
        if g["game_status"] in (2, 3):
            g["away_score"] = int(live["awayTeam"]["score"])
            g["home_score"] = int(live["homeTeam"]["score"])
            g["away_q"] = [int(p["score"]) for p in live["awayTeam"].get("periods", [])] or g["away_q"]
            g["home_q"] = [int(p["score"]) for p in live["homeTeam"].get("periods", [])] or g["home_q"]
        updated_games += 1

    schedule["metadata"]["retrieved_utc"] = now_iso
    schedule["metadata"]["scoreboard_meta_time"] = str(sb.get("meta", {}).get("time", ""))
    kalshi["exchange_status"]["demo_external"]["exchange_active"] = bool(demo_status.get("exchange_active"))
    kalshi["exchange_status"]["demo_external"]["trading_active"] = bool(demo_status.get("trading_active"))
    kalshi["exchange_status"]["demo_external"]["retrieved_utc"] = now_iso

    # Patch matching Dec 16 market quotes from live fixed-point response before advancing metadata timestamp
    prod_by_ticker = {m.get("ticker"): m for m in prod_mkts.get("markets", []) if m.get("ticker")}
    updated_markets = 0
    for ev in kalshi.get("nba_dec16_events", []):
        for side_key in ("home_market", "away_market"):
            mkt = ev.get(side_key, {})
            live_m = prod_by_ticker.get(mkt.get("ticker"))
            if not live_m:
                continue
            for dst, src in (
                ("yes_bid", "yes_bid_dollars"),
                ("yes_ask", "yes_ask_dollars"),
                ("last", "last_price_dollars"),
                ("prev", "previous_price_dollars"),
                ("volume", "volume_fp"),
                ("open_interest", "open_interest_fp"),
            ):
                if live_m.get(src) is not None:
                    mkt[dst] = float(live_m[src])
            updated_markets += 1
        live_home = prod_by_ticker.get(ev.get("home_market", {}).get("ticker"))
        if live_home and live_home.get("status"):
            ev["status"] = str(live_home["status"])
    if updated_markets > 0:
        kalshi["metadata"]["retrieved_utc"] = now_iso

    checks = run_gates(standings, team_stats, arenas, schedule, injury_latest, kalshi, reference_utc=now_iso)
    for c in checks:
        print(f"  [{c['status']}] {c['id']}: {c['detail']}")

    if has_blocking_failure(checks):
        print("[ingest] ERROR: Blocking provenance/consistency gate failed. Aborting without writing.")
        return 1

    if args.dry_run:
        print(f"[ingest] Dry run complete ({updated_games} games would update). No files written.")
        return 0

    (data_dir / "schedule.json").write_text(json.dumps(schedule, indent=2) + "\n")
    (data_dir / "kalshi_markets.json").write_text(json.dumps(kalshi, indent=2) + "\n")
    print(f"[ingest] Wrote updated schedule.json ({updated_games} games) and kalshi_markets.json.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
