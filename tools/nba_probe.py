#!/usr/bin/env python3
"""Official-source reachability probe for the NBA pipeline.

The authoring sandbox blocks nba.com entirely; GitHub-hosted runners are the
only fetch environment. This probe records, per official host, the HTTP
status and a content marker so the pipeline (and the Flagged for Review page)
know exactly which sources are live and which are blocked — no guessing.

Writes data/nba/reachability.json with provenance for every URL attempted.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone

import requests

OUT = os.environ.get("NBA_OUT_DIR", "data/nba")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
BROWSER_HEADERS = {
    "User-Agent": UA,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Referer": "https://www.nba.com/",
    "Origin": "https://www.nba.com",
    "sec-ch-ua": '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-site",
    "Connection": "keep-alive",
    "x-nba-stats-origin": "stats",
    "x-nba-stats-token": "true",
}

PROBES = [
    # (label, url, marker that must appear in body for "content ok")
    ("kalshi_demo", "https://external-api.demo.kalshi.co/trade-api/v2/exchange/status",
     "exchange_active"),
    ("cdn_schedule", "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json",
     "gameDates"),
    ("cdn_scoreboard",
     "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json",
     "games"),
    ("cdn_boxscore_example",
     "https://cdn.nba.com/static/json/liveData/boxscore/boxscore_0022600366.0.json",
     "homeTeam"),
    ("www_schedule", "https://www.nba.com/schedule", "schedule"),
    ("www_standings", "https://www.nba.com/standings", "standings"),
    ("www_static_schedule",
     "https://www.nba.com/static/json/staticData/scheduleLeagueV2_1.json", "gameDates"),
    ("stats_standings",
     "https://stats.nba.com/stats/leaguestandingsv3?LeagueID=00&Season=2026-27&SeasonType=Regular+Season",
     "rowSet"),
    ("stats_teamstats",
     "https://stats.nba.com/stats/leaguedashteamstats?LeagueID=00&MeasureType=Base&PerMode=PerGame&Season=2026-27&SeasonType=Regular+Season",
     "rowSet"),
    ("official_injury_page", "https://official.nba.com/nba-injury-report/",
     "Injury"),
    ("ak_static_injury_pdf",
     "https://ak-static.cms.nba.com/referee/injury/Injury-Report_12-15-26_6PM.pdf",
     "%PDF"),
]


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    results = []
    for label, url, marker in PROBES:
        entry = {"label": label, "url": url, "checked_at": utcnow(),
                 "http_status": 0, "marker_found": False, "error": ""}
        try:
            r = requests.get(url, headers=BROWSER_HEADERS, timeout=25,
                             stream=True)
            entry["http_status"] = r.status_code
            if r.status_code == 200:
                # Read a bounded prefix (PDFs can be MBs; marker is in header).
                body = b""
                for chunk in r.iter_content(8192):
                    body += chunk
                    if len(body) >= 1572864:
                        break
                text = body.decode("utf-8", "replace")
                entry["marker_found"] = marker in text or marker.encode() in body
                entry["bytes_sampled"] = len(body)
                # Keep raw samples so parsers can be developed offline from
                # committed evidence (sandbox cannot reach these hosts).
                if label in ("www_schedule", "www_standings",
                             "official_injury_page") and entry["marker_found"]:
                    os.makedirs(f"{OUT}/raw", exist_ok=True)
                    with open(f"{OUT}/raw/{label}.html", "wb") as fh:
                        fh.write(body)
                    entry["raw_saved"] = f"{OUT}/raw/{label}.html"
            r.close()
        except requests.RequestException as exc:
            entry["error"] = str(exc)[:200]
        results.append(entry)
        print(f"{label:24s} status={entry['http_status']:3d} "
              f"marker={entry['marker_found']} {entry['error'][:60]}")

    doc = {"generated_at": utcnow(), "environment": "github-actions-runner",
           "results": results}
    path = f"{OUT}/reachability.json"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"provenance": {"source_url": "derived from probe fetches",
                                  "retrieved_at": utcnow(), "http_status": 200},
                   "data": doc}, fh, indent=1)
    ok = sum(1 for r in results if r["http_status"] == 200 and r["marker_found"])
    print(f"reachable with content: {ok}/{len(results)} -> {path}")
    # Probe itself never blocks the pipeline; per-source gates do that.
    return 0


if __name__ == "__main__":
    sys.exit(main())
