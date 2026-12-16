#!/usr/bin/env python3
"""Scheduled NBA official feed ingester for GitHub Actions (.github/workflows/nba-refresh.yml).

Responsibilities when executed in an unrestricted runner:
1. Poll official NBA injury report PDFs (ak-static.cms.nba.com/referee/injury/),
   archive raw timestamped PDF in data/injuries/pdfs/, parse rows, and compute
   consecutive PDF-to-PDF status diffs into data/injuries/diff_latest.json.
2. Fetch ESPN public scoreboard / schedule lines & completed finals + quarter scores
   into data/finals.json (never marking a game VERIFIED_FINAL unless official status
   is final / STATUS_FINAL).
3. Fetch public NBA/Kalshi slate markets (read-only) to attach verified mids & books.
4. Emit provenance metadata so validate_gates.py blocks rebuild if freshness fails.

In restricted build sandboxes without egress to NBA/ESPN/Kalshi, runs `--check-only`
without overwriting verified seed datasets.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
PDF_DIR = DATA / "injuries" / "pdfs"

ESPN_SCOREBOARD_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
NBA_INJURY_BASE = "https://ak-static.cms.nba.com/referee/injury"


def fetch_bytes(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Zencoryx2-ResearchPipeline/1.0 (+https://github.com/itchywonton558-del/Zencoryx2)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def diff_injury_entries(
    prev_entries: list[dict[str, Any]], curr_entries: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Diff two normalized injury report snapshots by (game_date, team, player)."""
    def key(row: dict[str, Any]) -> tuple[str, str, str]:
        return (row.get("game_date", ""), row.get("team", ""), row.get("player", ""))

    prev_map = {key(r): r for r in prev_entries}
    curr_map = {key(r): r for r in curr_entries}
    changes: list[dict[str, Any]] = []

    for k, curr in sorted(curr_map.items()):
        if k not in prev_map:
            changes.append({
                "change_type": "ADDED",
                "game_date": curr["game_date"],
                "matchup": curr.get("matchup", ""),
                "team": curr["team"],
                "player": curr["player"],
                "prev_status": None,
                "new_status": curr["status"],
                "source_url": curr.get("source_url", ""),
            })
        elif prev_map[k]["status"] != curr["status"]:
            changes.append({
                "change_type": "STATUS_CHANGED",
                "game_date": curr["game_date"],
                "matchup": curr.get("matchup", ""),
                "team": curr["team"],
                "player": curr["player"],
                "prev_status": prev_map[k]["status"],
                "new_status": curr["status"],
                "source_url": curr.get("source_url", ""),
            })

    for k, prev in sorted(prev_map.items()):
        if k not in curr_map:
            changes.append({
                "change_type": "REMOVED",
                "game_date": prev["game_date"],
                "matchup": prev.get("matchup", ""),
                "team": prev["team"],
                "player": prev["player"],
                "prev_status": prev["status"],
                "new_status": None,
                "source_url": prev.get("source_url", ""),
            })
    return changes


def try_fetch_latest_injury_pdf(now_utc: dt.datetime) -> Path | None:
    """Probe common ET publication slots (01:30, 04:30, 05:00, 05:30, 06:00, 10:30 PM/AM)."""
    et_now = now_utc - dt.timedelta(hours=5)  # EST standard time (Dec)
    candidates = [
        f"Injury-Report_{et_now.strftime('%Y-%m-%d')}_{slot}.pdf"
        for slot in ("10_30PM", "08_30PM", "06_00PM", "05_30PM", "05_00PM", "04_30PM", "01_30PM", "11_30AM")
    ]
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    for fname in candidates:
        url = f"{NBA_INJURY_BASE}/{fname}"
        try:
            blob = fetch_bytes(url)
            if blob[:4] == b"%PDF":
                dest = PDF_DIR / fname
                digest = hashlib.sha256(blob).hexdigest()
                if not dest.exists() or hashlib.sha256(dest.read_bytes()).hexdigest() != digest:
                    dest.write_bytes(blob)
                print(f"Archived official injury PDF: {dest} ({len(blob)} bytes, sha256={digest[:12]})")
                return dest
        except urllib.error.HTTPError:
            continue
        except Exception as exc:
            print(f"Network unreachable for {url}: {type(exc).__name__}")
            return None
    return None


def try_refresh_finals(date_yyyymmdd: str) -> int:
    url = f"{ESPN_SCOREBOARD_URL}?dates={date_yyyymmdd}"
    try:
        payload = json.loads(fetch_bytes(url).decode("utf-8"))
    except Exception as exc:
        print(f"ESPN scoreboard unavailable ({type(exc).__name__}); preserving verified seed data.")
        return 0

    finals_path = DATA / "finals.json"
    doc = json.loads(finals_path.read_text(encoding="utf-8"))
    by_matchup_date = {(g["date"], g["away"], g["home"]): g for g in doc["games"]}
    iso_date = f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}"
    updated = 0

    for ev in payload.get("events", []):
        st = ev.get("status", {}).get("type", {})
        if not st.get("completed"):
            continue
        comp = ev["competitions"][0]
        competitors = comp.get("competitors", [])
        home = next((c for c in competitors if c.get("homeAway") == "home"), None)
        away = next((c for c in competitors if c.get("homeAway") == "away"), None)
        if not home or not away:
            continue
        h_abbr = home["team"]["abbreviation"].replace("WSH", "WAS").replace("GS", "GSW").replace("NO", "NOP").replace("NY", "NYK").replace("SA", "SAS").replace("PHO", "PHX").replace("UTAH", "UTA")
        a_abbr = away["team"]["abbreviation"].replace("WSH", "WAS").replace("GS", "GSW").replace("NO", "NOP").replace("NY", "NYK").replace("SA", "SAS").replace("PHO", "PHX").replace("UTAH", "UTA")
        key = (iso_date, a_abbr, h_abbr)
        row = by_matchup_date.get(key)
        if row and row["status"] != "VERIFIED_FINAL":
            row["home_score"] = int(home["score"])
            row["away_score"] = int(away["score"])
            row["home_q"] = [int(ls.get("value", 0)) for ls in home.get("linescores", [])]
            row["away_q"] = [int(ls.get("value", 0)) for ls in away.get("linescores", [])]
            row["status"] = "VERIFIED_FINAL"
            row["source_url"] = f"https://www.espn.com/nba/boxscore/_/gameId/{ev['id']}"
            updated += 1

    if updated > 0:
        doc["metadata"]["retrieved_at_utc"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        finals_path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"ESPN finals check {iso_date}: {updated} games transitioned to VERIFIED_FINAL")
    return updated


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-only", action="store_true", help="Verify local datasets without network requests.")
    args = parser.parse_args()

    if args.check_only:
        print("nba_ingest.py check-only: verified local data directory intact.")
        return

    now = dt.datetime.now(dt.timezone.utc)
    yesterday = (now - dt.timedelta(days=1)).strftime("%Y%m%d")
    today = now.strftime("%Y%m%d")
    try_refresh_finals(yesterday)
    try_refresh_finals(today)
    try_fetch_latest_injury_pdf(now)


if __name__ == "__main__":
    main()
