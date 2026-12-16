"""Probe candidate NBA/Kalshi endpoints from the runner that actually has egress.

Writes `data/probe.json` with one row per candidate so the result is readable in git (Actions logs
and artifacts are not always reachable from the authoring environment). Run by desk-probe.yml.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine import http  # noqa: E402
from engine.util import now_iso  # noqa: E402

CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/124.0.0.0 Safari/537.36")

NBA_STATS_HEADERS = {
    "User-Agent": CHROME,
    "Referer": "https://www.nba.com/",
    "Origin": "https://www.nba.com",
    "x-nba-stats-origin": "stats",
    "x-nba-stats-token": "true",
    "Accept": "application/json, text/plain, */*",
}

CANDIDATES = [
    ("cdn scoreboard (lab UA)", "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json", {}),
    ("cdn scoreboard (chrome UA)", "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json",
     {"User-Agent": CHROME, "Referer": "https://www.nba.com/"}),
    ("cdn schedule (chrome UA)", "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json",
     {"User-Agent": CHROME, "Referer": "https://www.nba.com/"}),
    ("stats.nba.com teamstats + NBA headers",
     "https://stats.nba.com/stats/leaguedashteamstats?LastNGames=0&LeagueID=00&MeasureType=Base&Month=0"
     "&OpponentTeamID=0&PORound=0&PaceAdjust=N&PerMode=PerGame&Period=0&PlusMinus=N&Rank=N"
     "&Season=2026-27&SeasonType=Regular+Season&TeamID=0", NBA_STATS_HEADERS),
    ("stats.nba.com scoreboard + NBA headers",
     "https://stats.nba.com/stats/scoreboardv3?GameDate=2026-12-15&LeagueID=00", NBA_STATS_HEADERS),
    ("data.nba.net today", "https://data.nba.net/prod/v1/today.json", {"User-Agent": CHROME}),
    ("cdn boxscore 0022600366",
     "https://cdn.nba.com/static/json/liveData/boxscore/boxscore_0022600366.json", {"User-Agent": CHROME}),
    ("injury report page (chrome)", "https://www.nba.com/players/injury-report", {"User-Agent": CHROME}),
    ("official.nba.com injury page", "https://official.nba.com/nba-injury-report/", {"User-Agent": CHROME}),
    ("injury PDF host (ak-static)", "https://ak-static.cms.nba.com/referee/injury/"
     "Injury-Report_2026-12-16_12_00AM.pdf", {"User-Agent": CHROME}),
    ("kalshi demo markets", "https://external-api.demo.kalshi.co/trade-api/v2/markets?limit=1", {}),
    ("espn scoreboard (secondary)", "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard", {}),
]


def main() -> int:
    rows = []
    for label, url, headers in CANDIDATES:
        resp = http.get(url, headers=headers, retries=1, timeout=20)
        row = {
            "label": label,
            "url": url,
            "status": resp.status,
            "bytes": len(resp.body or b""),
            "attempts": resp.attempts,
            "error": resp.error,
            "content_type": (resp.headers or {}).get("content-type"),
            "server": (resp.headers or {}).get("server"),
            "preview": (resp.body or b"")[:120].decode("utf-8", "replace"),
            "retrieved_at": resp.retrieved_at,
        }
        rows.append(row)
        print(f"{resp.status:>4} {len(resp.body or b''):>8}B attempts={resp.attempts} {label} :: "
              f"{(resp.error or row['preview'][:80])}")
    out = Path(__file__).resolve().parent.parent / "data" / "probe.json"
    out.write_text(json.dumps({"generated_at": now_iso(), "candidates": rows}, indent=1) + "\n")
    ok = [r for r in rows if 200 <= r["status"] < 300]
    print(f"\n{len(ok)}/{len(rows)} reachable")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
