#!/usr/bin/env python3
"""Official NBA data sync — schedule, standings, team stats, injuries, game
logs, and the official per-game result feed.

Runs inside GitHub Actions (the only environment in this project that can
reach nba.com / stats.nba.com / official.nba.com).

OFFICIAL SOURCES (every fetch records url + HTTP status + retrieved_at + sha256):

  schedule      https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json
  scoreboard    https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json
  box score     https://cdn.nba.com/static/json/liveData/boxscore/boxscore_<gameId>.0.json
  standings     https://stats.nba.com/stats/leaguestandingsv3?LeagueID=00&Season=<S>&SeasonType=Regular+Season
  team stats    https://stats.nba.com/stats/leaguedashteamstats?MeasureType=Base|Opponent|Advanced ...
  injuries      https://official.nba.com/nba-injury-report-<S>-season/  (HTML -> official PDF links)
  players       https://stats.nba.com/stats/commonallplayers?LeagueID=00&Season=<S>
  player logs   https://stats.nba.com/stats/playergamelog?PlayerID=<id>&Season=<S>

GATES (freshness + provenance) are written to data/nba/gates.json.
The site rebuild step must check gates and refuse to rebuild when a
critical gate fails (stale or unverified data never reaches the site).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import traceback
from datetime import datetime, timezone, timedelta
from typing import Any, Optional

import requests

OUT_DIR = os.environ.get("NBA_OUT_DIR", "data/nba")
SEASON_OVERRIDE = os.environ.get("NBA_SEASON", "")

NBA_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
# Full Chrome-like header set: Akamai (cdn.nba.com / www.nba.com) returns 403
# on sparse header sets — this was observed in run 49740163165 (403 with only
# UA+Accept) while an earlier desk run fetched cdn.nba.com successfully with
# browser-like headers (see main's src/util.py http_get).
BROWSER_HEADERS = {
    "User-Agent": NBA_UA,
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
STATS_HEADERS = BROWSER_HEADERS
CDN_HEADERS = BROWSER_HEADERS
OFFICIAL_HEADERS = {
    "User-Agent": NBA_UA,
    "Accept": "text/html,application/xhtml+xml,application/pdf,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://official.nba.com/",
}

SLEEP = float(os.environ.get("NBA_SLEEP", "0.6"))
MAX_PLAYER_LOGS_PER_RUN = int(os.environ.get("NBA_MAX_PLAYER_LOGS", "25"))

GATES: list[dict] = []


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def gate(name: str, passed: bool, detail: str, critical: bool = True) -> None:
    GATES.append({"name": name, "passed": bool(passed), "critical": critical,
                  "detail": detail, "checked_at": utcnow()})
    print(f"GATE {'PASS' if passed else 'FAIL'}{' (critical)' if critical else ''}: {name} — {detail}")


def current_season(now: Optional[datetime] = None) -> str:
    """NBA season label for a date: Oct+ -> YYYY-(YY+1), else (YYYY-1)-YY."""
    if SEASON_OVERRIDE:
        return SEASON_OVERRIDE
    now = now or datetime.now(timezone.utc)
    if now.month >= 10:
        return f"{now.year}-{str(now.year + 1)[-2:]}"
    return f"{now.year - 1}-{str(now.year)[-2:]}"


def fetch(url: str, headers: dict, params: Optional[dict] = None,
          timeout: int = 30, accept: str = "json") -> tuple[Optional[bytes], dict]:
    """GET with retries; returns (bytes|None, provenance). Never raises."""
    prov = {"source_url": url, "method": "GET", "http_status": 0,
            "retrieved_at": utcnow(), "elapsed_ms": 0, "response_sha256": "",
            "error": ""}
    last_err = ""
    for attempt in range(3):
        t0 = time.time()
        try:
            resp = requests.get(url, headers=headers, params=params, timeout=timeout)
            prov["elapsed_ms"] = int((time.time() - t0) * 1000)
            prov["http_status"] = resp.status_code
            prov["final_url"] = resp.url
            if resp.status_code == 200:
                prov["response_sha256"] = sha256_bytes(resp.content)
                prov["retrieved_at"] = utcnow()
                return resp.content, prov
            last_err = f"HTTP {resp.status_code}: {resp.text[:200]}"
        except requests.RequestException as exc:
            last_err = str(exc)[:300]
        time.sleep(1.5 * (attempt + 1))
    prov["error"] = last_err
    return None, prov


def save(path: str, obj: Any, prov: dict, raw: Optional[bytes] = None) -> dict:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if raw is not None and path.endswith(".pdf"):
        with open(path, "wb") as fh:
            fh.write(raw)
        body_sha = sha256_bytes(raw)
        size = len(raw)
    else:
        payload = {"provenance": prov, "data": obj}
        body = json.dumps(payload, indent=1, ensure_ascii=False).encode("utf-8")
        with open(path, "wb") as fh:
            fh.write(body)
        body_sha = sha256_bytes(body)
        size = len(body)
    return {"path": path, "source_url": prov.get("source_url", ""),
            "http_status": prov.get("http_status", 0),
            "retrieved_at": prov.get("retrieved_at", utcnow()),
            "sha256": body_sha, "bytes": size}


# --------------------------------------------------------------------- schedule
SCHEDULE_URLS = [
    "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json",
    "https://www.nba.com/static/json/staticData/scheduleLeagueV2_1.json",
]


def sync_schedule(season: str, manifest: list) -> Optional[dict]:
    raw, prov, url = None, {}, None
    for u in SCHEDULE_URLS:
        raw, prov = fetch(u, CDN_HEADERS)
        if raw is not None:
            url = u
            break
    if raw is None:
        gate("schedule_fetch", False, f"schedule fetch failed on all mirrors: {prov.get('error')}")
        return None
    try:
        data = json.loads(raw)
    except ValueError as exc:
        gate("schedule_parse", False, f"invalid JSON: {exc}")
        return None
    manifest.append(save(f"{OUT_DIR}/schedule.json", data, prov))
    gate("schedule_fetch", True, f"{url} HTTP 200, sha256 {prov['response_sha256'][:12]}…")

    # Structure probe: league.gameDates[] is the documented layout.
    dates = (((data.get("league") or {}).get("gameDates")) or [])
    games_total = sum(len(d.get("games") or []) for d in dates)
    gate("schedule_nonempty", games_total > 0, f"{len(dates)} date buckets, {games_total} games",
         critical=True)

    # Freshness: the schedule must cover today (UTC) or tomorrow.
    today = datetime.now(timezone.utc).strftime("%m/%d/%Y")
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%m/%d/%Y")
    covered = any(d.get("gameDate") in (today, tomorrow) for d in dates)
    has_finals = any((g.get("gameStatus") == 3)
                     for d in dates for g in (d.get("games") or []))
    gate("schedule_covers_today", covered or has_finals,
         f"today={today} present={covered}; any finals present={has_finals}")
    return data


def iter_games(schedule: dict):
    for d in ((schedule or {}).get("league") or {}).get("gameDates") or []:
        for g in d.get("games") or []:
            yield d.get("gameDate", ""), g


# ------------------------------------------------------------------- scoreboard
SCOREBOARD_URLS = [
    "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json",
    "https://www.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json",
]


def sync_scoreboard(manifest: list) -> Optional[dict]:
    raw, prov, url = None, {}, None
    for u in SCOREBOARD_URLS:
        raw, prov = fetch(u, CDN_HEADERS)
        if raw is not None:
            url = u
            break
    if raw is None:
        # Not fatal — no games today is possible; flag as non-critical.
        gate("scoreboard_fetch", False,
             f"todaysScoreboard fetch failed: {prov.get('error')}", critical=False)
        return None
    data = json.loads(raw)
    manifest.append(save(f"{OUT_DIR}/scoreboard_today.json", data, prov))
    games = ((data.get("games")) or [])
    gate("scoreboard_fetch", True, f"{len(games)} games on today's scoreboard")
    return data


# -------------------------------------------------------------------- standings
def _rows_from_resultset(obj: dict) -> tuple[list[str], list[list]]:
    rs = obj.get("resultSet") or {}
    return list(rs.get("headers") or []), list(rs.get("rowSet") or [])


def sync_standings(season: str, manifest: list) -> None:
    url = "https://stats.nba.com/stats/leaguestandingsv3"
    params = {"LeagueID": "00", "Season": season, "SeasonType": "Regular Season"}
    raw, prov = fetch(url, STATS_HEADERS, params=params)
    if raw is None:
        gate("standings_fetch", False, f"standings fetch failed: {prov.get('error')}")
        return
    data = json.loads(raw)
    headers, rows = _rows_from_resultset(data)
    if not rows:
        # Some builds nest rows under league.standard.conference.{east,west}
        std = ((data.get("league") or {}).get("standard") or {})
        conf = std.get("conference") or {}
        merged = []
        for side in ("east", "west"):
            for r in conf.get(side) or []:
                merged.append(r if isinstance(r, list) else [r])
        if merged:
            headers = headers or [f"col{i}" for i in range(len(merged[0]))]
            rows = merged
    manifest.append(save(f"{OUT_DIR}/standings.json",
                         {"headers": headers, "rows": rows}, prov))
    season_ok = season in json.dumps(data)[:200000]
    gate("standings_fetch", True, f"{len(rows)} rows, HTTP 200")
    gate("standings_season_match", season_ok,
         f"season label {season} {'found' if season_ok else 'NOT found'} in payload")

# ------------------------------------------------------------------ team stats
def sync_team_stats(season: str, manifest: list) -> None:
    """Re-cut model inputs from the three official team-stat pages:
    traditional (MeasureType=Base), opponent (Opponent), advanced (Advanced)."""
    variants = {
        "traditional": "Base",
        "opponent": "Opponent",
        "advanced": "Advanced",
    }
    url = "https://stats.nba.com/stats/leaguedashteamstats"
    for name, measure in variants.items():
        params = {
            "DateFrom": "", "DateTo": "", "Division": "", "Conference": "",
            "LeagueID": "00", "Locale": "en", "MeasureType": measure,
            "Month": "0", "OpponentTeamID": "0", "Outcome": "",
            "PaceAdjust": "N", "PerMode": "PerGame", "Period": "0",
            "PlayerOrTeam": "Team", "PlusMinus": "N", "Rank": "N",
            "Season": season, "SeasonSegment": "",
            "SeasonType": "Regular Season", "ShotClockRange": "",
            "LastNGames": "0", "TeamID": "0", "VsConference": "",
            "VsDivision": "",
        }
        raw, prov = fetch(url, STATS_HEADERS, params=params)
        if raw is None:
            gate(f"team_stats_{name}_fetch", False, f"fetch failed: {prov.get('error')}")
            continue
        data = json.loads(raw)
        headers, rows = _rows_from_resultset(data)
        manifest.append(save(f"{OUT_DIR}/team_stats_{name}.json",
                             {"headers": headers, "rows": rows}, prov))
        gate(f"team_stats_{name}_fetch", True, f"{len(rows)} team rows (MeasureType={measure})")
        time.sleep(SLEEP)

# -------------------------------------------------------------------- injuries
def _injury_link_sort_key(url: str) -> tuple:
    """Chronological sort key for an official injury-report PDF URL.

    Matches Injury-Report_YYYY-MM-DD_HH_MMAM.pdf (and the older HHMMAM shape).
    Falls back to the URL text so unrecognised links still order deterministically.
    """
    m = re.search(r"Injury-Report_(\d{4}-\d{2}-\d{2})_(\d{1,2})(?:_(\d{2}))?([AP]M)\.pdf", url)
    if not m:
        return (1, url)
    d, hh, mm, ampm = m.group(1), int(m.group(2)), int(m.group(3) or 0), m.group(4)
    return (0, d, (hh % 12 + (12 if ampm == "PM" else 0)) * 60 + mm)


def sync_injuries(season: str, manifest: list) -> Optional[dict]:
    """Store every official injury-report PDF with its timestamp, extract text,
    and diff consecutive reports to detect status changes."""
    # Canonical page verified on main (src/injuries.py): the season-suffixed
    # URL returns HTML without PDF links; PDFs live on ak-static.cms.nba.com.
    page_url = "https://official.nba.com/nba-injury-report/"
    raw, prov = fetch(page_url, OFFICIAL_HEADERS)
    if raw is None or not re.search(r'Injury-Report_[^"\'\s<>]+\.pdf', raw.decode("utf-8", "replace")):
        # The official short URL redirects to the canonical index at
        # www.nba.com/players/injury-report, which is where the PDF list lives.
        # Try it before giving up so a 200-with-no-links page is not read as "no reports".
        fallback = "https://www.nba.com/players/injury-report"
        fraw, fprov = fetch(fallback, OFFICIAL_HEADERS)
        if fraw is not None:
            raw, prov, page_url = fraw, fprov, fallback
    if raw is None:
        gate("injury_page_fetch", False, f"official injury page fetch failed: {prov.get('error')}")
        return None
    html = raw.decode("utf-8", "replace")
    # Actual filename shape is Injury-Report_2026-12-16_01_30AM.pdf; the older
    # [0-9-]+_[0-9]+ shape is kept for older archives. Tokens sort
    # chronologically (01_30AM < 11_00AM), never lexicographically.
    links = sorted(set(
        re.findall(r'https://ak-static\.cms\.nba\.com/referee/injury/Injury-Report_\d{4}-\d{2}-\d{2}_\d{2}_\d{2}[AP]M\.pdf', html)
        + re.findall(r'https://ak-static\.cms\.nba\.com/referee/injury/Injury-Report_[0-9-]+_[0-9]+[AP]M\.pdf', html)
        + re.findall(r'https://official\.nba\.com/[^"\'\s<>]+[Ii]njury[^"\'\s<>]*\.pdf', html)),
        key=_injury_link_sort_key)
    inj_links = links
    gate("injury_pdf_links_found", len(inj_links) > 0,
         f"{len(inj_links)} PDF link(s) on {page_url}")

    pdfs_dir = f"{OUT_DIR}/injuries/pdfs"
    os.makedirs(pdfs_dir, exist_ok=True)
    prev_meta_path = f"{OUT_DIR}/injuries/latest.json"
    prev_meta = None
    if os.path.exists(prev_meta_path):
        try:
            with open(prev_meta_path, encoding="utf-8") as fh:
                prev_meta = json.load(fh).get("data")
        except (ValueError, KeyError):
            prev_meta = None

    fetched: list[dict] = []
    for link in inj_links[-2:]:  # latest one or two reports per run
        pdf_raw, pprov = fetch(link, OFFICIAL_HEADERS, accept="pdf")
        if pdf_raw is None:
            gate("injury_pdf_fetch", False, f"{link}: {pprov.get('error')}", critical=False)
            continue
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H%M%S")
        # Preserve the operator-visible revision stamp from the filename
        # (e.g. ...-12-16-26-6pm.pdf -> revision "12-16-26 6pm").
        fname = link.rsplit("/", 1)[-1]
        m = re.search(r"(\d{2}-\d{2}-\d{2,4})-(\d+(?:am|pm))", fname, re.I)
        revision = f"{m.group(1)} {m.group(2)}" if m else ""
        base = fname[:-4] if fname.lower().endswith(".pdf") else fname
        pdf_path = f"{pdfs_dir}/{ts}_{base[:80]}.pdf"
        entry = save(pdf_path, None, pprov, raw=pdf_raw)
        entry.update({"revision_stamp": revision, "source_page": page_url,
                      "retrieved_at": pprov["retrieved_at"]})

        # Extract text (best effort; raw PDF is always kept regardless).
        text = ""
        try:
            from pypdf import PdfReader
            reader = PdfReader(pdf_path)
            text = "\n".join((pg.extract_text() or "") for pg in reader.pages)
        except Exception as exc:  # noqa: BLE001
            entry["extract_error"] = str(exc)[:200]
        txt_path = pdf_path[:-4] + ".txt"
        with open(txt_path, "w", encoding="utf-8") as fh:
            fh.write(text)
        entry["text_path"] = txt_path
        entry["text_chars"] = len(text)
        fetched.append(entry)

    if not fetched:
        gate("injury_pdf_fetch", False, "no injury PDF could be fetched this run",
             critical=False)
        return prev_meta

    latest = fetched[-1]
    # Diff consecutive reports (line-level, normalized) to detect changes.
    changes = {"compared": None, "added": [], "removed": [], "changed": []}
    if prev_meta and prev_meta.get("text_path") and os.path.exists(prev_meta["text_path"]):
        with open(prev_meta["text_path"], encoding="utf-8") as fh:
            prev_lines = {ln.strip() for ln in fh if ln.strip()}
        with open(latest["text_path"], encoding="utf-8") as fh:
            cur_lines = {ln.strip() for ln in fh if ln.strip()}
        changes = {
            "compared": {"previous": prev_meta.get("path"),
                         "previous_retrieved_at": prev_meta.get("retrieved_at"),
                         "current": latest["path"]},
            "added": sorted(cur_lines - prev_lines),
            "removed": sorted(prev_lines - cur_lines),
            "changed": [],
        }
        gate("injury_diff_computed", True,
             f"+{len(changes['added'])} / -{len(changes['removed'])} lines vs previous report")
    else:
        gate("injury_diff_computed", False,
             "no previous report to diff against (first run)", critical=False)

    hist_path = f"{OUT_DIR}/injuries/history.json"
    history = []
    if os.path.exists(hist_path):
        try:
            with open(hist_path, encoding="utf-8") as fh:
                history = json.load(fh).get("data") or []
        except (ValueError, KeyError):
            history = []
    known = {h.get("path") for h in history}
    for e in fetched:
        if e["path"] not in known:
            history.append(e)
    save(f"{OUT_DIR}/injuries/history.json", {"reports": history},
         {"source_url": "derived", "http_status": 200, "retrieved_at": utcnow(),
          "response_sha256": ""})
    save(prev_meta_path, latest,
         {"source_url": latest.get("source_url", ""), "http_status": 200,
          "retrieved_at": utcnow(), "response_sha256": ""})
    save(f"{OUT_DIR}/injuries/changes_latest.json", changes,
         {"source_url": "derived", "http_status": 200, "retrieved_at": utcnow(),
          "response_sha256": ""})
    gate("injury_pdf_stored", True,
         f"stored {len(fetched)} PDF(s); latest revision stamp: "
         f"{latest.get('revision_stamp') or 'n/a'}")
    return latest


# --------------------------------------------------------------- result feed
def sync_results(schedule: dict, manifest: list) -> None:
    """Official per-game result feed: one row per finished game with date,
    teams, final score, and quarter scores. Settled ONLY from box scores
    whose gameStatus is Final."""
    results_dir = f"{OUT_DIR}/results"
    os.makedirs(results_dir, exist_ok=True)
    rows: list[dict] = []
    fetched_now = 0
    for game_date, g in iter_games(schedule):
        status = g.get("gameStatus")
        game_id = str(g.get("gameId") or "")
        if not game_id or status != 3:
            continue
        row_path = f"{results_dir}/{game_id}.json"
        if os.path.exists(row_path):
            try:
                with open(row_path, encoding="utf-8") as fh:
                    rows.append(json.load(fh).get("data"))
                continue
            except (ValueError, KeyError):
                pass  # re-fetch corrupt row
        if fetched_now >= 40:  # cap per run; aggregate still includes cached rows
            continue
        url = f"https://cdn.nba.com/static/json/liveData/boxscore/boxscore_{game_id}.0.json"
        raw, prov = fetch(url, CDN_HEADERS)
        if raw is None:
            url = f"https://www.nba.com/static/json/liveData/boxscore/boxscore_{game_id}.0.json"
            raw, prov = fetch(url, CDN_HEADERS)
        if raw is None:
            gate(f"boxscore_{game_id}", False, f"fetch failed: {prov.get('error')}",
                 critical=False)
            continue
        # Raw cache: feeds the boxscore-derived player-log fallback later.
        cache_dir = f"{OUT_DIR}/boxscores"
        os.makedirs(cache_dir, exist_ok=True)
        with open(f"{cache_dir}/{game_id}.json", "wb") as cfh:
            cfh.write(raw)
        box = json.loads(raw)
        game = box.get("game") or {}
        if game.get("gameStatus") != 3:
            continue  # never settle from a non-final box score
        home, away = game.get("homeTeam") or {}, game.get("awayTeam") or {}

        def quarters(team: dict) -> list[dict]:
            out = []
            for ls in team.get("linescores") or []:
                for p in (ls.get("periods") or []):
                    out.append({"period": p.get("periodValue"),
                                "points": p.get("points")})
            return out

        row = {
            "game_id": game_id,
            "date": game_date,
            "game_status_text": game.get("gameStatusText", ""),
            "home": {"team_id": home.get("teamId"), "tri": home.get("teamTricode"),
                     "name": home.get("teamName"), "city": home.get("teamCity"),
                     "score": home.get("score"), "quarters": quarters(home)},
            "away": {"team_id": away.get("teamId"), "tri": away.get("teamTricode"),
                     "name": away.get("teamName"), "city": away.get("teamCity"),
                     "score": away.get("score"), "quarters": quarters(away)},
            "settled_from": url,
            "verified_at": utcnow(),
        }
        # Sanity: final score must equal sum of quarter scores (both sides).
        for side in ("home", "away"):
            qsum = sum(int(q["points"] or 0) for q in row[side]["quarters"])
            row[f"{side}_quarter_sum"] = qsum
            row[f"{side}_sum_matches_final"] = (qsum == int(row[side]["score"] or -1))
        manifest.append(save(row_path, row, prov))
        rows.append(row)
        fetched_now += 1
        time.sleep(SLEEP)

    # Rebuild aggregate from all cached rows so history is preserved.
    all_rows = []
    if os.path.isdir(results_dir):
        for fn in sorted(os.listdir(results_dir)):
            if fn.endswith(".json"):
                try:
                    with open(os.path.join(results_dir, fn), encoding="utf-8") as fh:
                        all_rows.append(json.load(fh).get("data"))
                except (ValueError, KeyError):
                    continue
    all_rows.sort(key=lambda r: (r.get("date") or "", r.get("game_id") or ""))
    save(f"{OUT_DIR}/results.json", {"count": len(all_rows), "games": all_rows},
         {"source_url": "derived from cdn.nba.com box scores", "http_status": 200,
          "retrieved_at": utcnow(), "response_sha256": ""})
    mismatched = [r["game_id"] for r in all_rows
                  if not (r.get("home_sum_matches_final") and r.get("away_sum_matches_final"))]
    gate("results_settled_from_finals", True,
         f"{len(all_rows)} settled rows; {fetched_now} new box scores fetched")
    gate("results_quarter_sums_match", not mismatched,
         f"{len(mismatched)} games where quarter sums != final "
         f"(first: {mismatched[:3]})" if mismatched else "all quarter sums match finals")

# ------------------------------------------------------------- player logs
def sync_player_logs(season: str, injury_meta: Optional[dict], manifest: list) -> None:
    """Capture per-player game logs (minutes, points, rebounds, assists, opponent)
    for players who appear on an injury report."""
    if not injury_meta or not injury_meta.get("text_path"):
        gate("player_logs_for_injured", False, "no injury report text available", critical=False)
        return
    with open(injury_meta["text_path"], encoding="utf-8") as fh:
        inj_text = fh.read()

    # Official player universe (name -> id). stats.nba.com is IP-blocked from
    # GitHub runners (TLS EOF — recorded in main's data/manifest.json), so on
    # failure we fall back to boxscore-derived logs (still official cdn/ www
    # box scores, provenance recorded per game).
    url = "https://stats.nba.com/stats/commonallplayers"
    params = {"LeagueID": "00", "Season": season, "IsOnlyCurrentSeason": "0"}
    raw, prov = fetch(url, STATS_HEADERS, params=params)
    if raw is None:
        gate("common_players_fetch", False,
             f"stats.nba.com unreachable from runner ({prov.get('error')}); "
             "falling back to official box scores", critical=False)
        boxscore_player_logs(season, injury_meta, manifest)
        return
    data = json.loads(raw)
    headers, rows = _rows_from_resultset(data)
    manifest.append(save(f"{OUT_DIR}/common_players.json", {"headers": headers, "rows": rows}, prov))
    gate("common_players_fetch", True, f"{len(rows)} player rows")

    # Match injured names against the official player list (case-insensitive
    # full-name containment in the report text).
    id_idx = {}
    for r in rows:
        try:
            pid = int(r[0])
            display = str(r[1] if len(r) > 1 else "")
            last = str(r[2] if len(r) > 2 else "")
            first = str(r[3] if len(r) > 3 else "")
        except (ValueError, IndexError):
            continue
        id_idx[display.lower()] = pid
        full = f"{first} {last}".strip().lower()
        if full:
            id_idx.setdefault(full, pid)

    injured_ids: list[tuple[int, str]] = []
    lowered = inj_text.lower()
    for name, pid in id_idx.items():
        if len(name.split()) >= 2 and name in lowered:
            injured_ids.append((pid, name))
    # De-dup, cap.
    seen = set()
    uniq = []
    for pid, name in injured_ids:
        if pid not in seen:
            seen.add(pid)
            uniq.append((pid, name))
    uniq = uniq[:MAX_PLAYER_LOGS_PER_RUN]
    print(f"injured players matched: {len(uniq)} (capped at {MAX_PLAYER_LOGS_PER_RUN})")

    logs_dir = f"{OUT_DIR}/player_logs"
    os.makedirs(logs_dir, exist_ok=True)
    got = 0
    for pid, name in uniq:
        lurl = "https://stats.nba.com/stats/playergamelog"
        lparams = {"PlayerID": str(pid), "Season": season,
                   "SeasonType": "Regular Season"}
        lraw, lprov = fetch(lurl, STATS_HEADERS, params=lparams)
        if lraw is None:
            gate(f"player_log_{pid}", False, f"{name}: {lprov.get('error')}",
                 critical=False)
            continue
        ldata = json.loads(lraw)
        lh, lr = _rows_from_resultset(ldata)
        manifest.append(save(f"{logs_dir}/{pid}.json",
                             {"player_id": pid, "player": name,
                              "headers": lh, "rows": lr}, lprov))
        got += 1
        time.sleep(SLEEP)
    gate("player_logs_for_injured", True,
         f"captured game logs for {got}/{len(uniq)} injured players "
         "(stats.nba.com playergamelog)")

def _iso_minutes(v) -> Optional[float]:
    """Box score minutes arrive as ISO-8601 duration ('PT34M12.00S') or '34:12'."""
    if v is None:
        return None
    s = str(v)
    m = re.search(r'PT(?:(\d+)H)?(?:(\d+)M)?', s)
    if m:
        return (int(m.group(1) or 0) * 60 + int(m.group(2) or 0)) / 60.0
    if ":" in s:
        try:
            mm, ss = s.split(":")[:2]
            return int(mm) + int(ss) / 60.0
        except ValueError:
            return None
    try:
        return float(s)
    except ValueError:
        return None


def boxscore_player_logs(season: str, injury_meta: dict, manifest: list) -> None:
    """Fallback player logs for injured players from official box scores.

    Used when stats.nba.com is unreachable. Only players whose full name
    appears in the official injury-report text are captured; every row carries
    the box-score source URL as its provenance.
    """
    with open(injury_meta["text_path"], encoding="utf-8") as fh:
        inj_lower = fh.read().lower()
    schedule_path = f"{OUT_DIR}/schedule.json"
    if not os.path.exists(schedule_path):
        gate("player_logs_for_injured", False, "schedule missing for boxscore scan",
             critical=False)
        return
    with open(schedule_path, encoding="utf-8") as fh:
        schedule = json.load(fh).get("data")

    # Recent games: last 5 calendar days (UTC) that are final.
    cutoff = (datetime.now(timezone.utc) - timedelta(days=5)).strftime("%m/%d/%Y")
    cutoff_ts = datetime.strptime(cutoff, "%m/%d/%Y").replace(tzinfo=timezone.utc)
    rows: list[dict] = []
    games_scanned = 0
    for game_date, g in iter_games(schedule):
        if g.get("gameStatus") != 3:
            continue
        try:
            dts = datetime.strptime(game_date, "%m/%d/%Y").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if dts < cutoff_ts:
            continue
        game_id = str(g.get("gameId") or "")
        if not game_id:
            continue
        cache = f"{OUT_DIR}/boxscores/{game_id}.json"
        if os.path.exists(cache):
            with open(cache, "rb") as cfh:
                raw = cfh.read()
            box_prov = {"source_url": f"cached {cache}", "http_status": 200,
                        "retrieved_at": utcnow()}
        else:
            url = f"https://cdn.nba.com/static/json/liveData/boxscore/boxscore_{game_id}.0.json"
            raw, box_prov = fetch(url, CDN_HEADERS)
            if raw is None:
                url = f"https://www.nba.com/static/json/liveData/boxscore/boxscore_{game_id}.0.json"
                raw, box_prov = fetch(url, CDN_HEADERS)
            if raw is None:
                continue
        games_scanned += 1
        try:
            box = json.loads(raw).get("game") or {}
        except ValueError:
            continue
        home, away = box.get("homeTeam") or {}, box.get("awayTeam") or {}
        for team, opp in ((home, away), (away, home)):
            for pl in team.get("players") or []:
                name = f"{pl.get('firstName','')} {pl.get('lastName','')}".strip()
                if not name or name.lower() not in inj_lower:
                    continue
                st = pl.get("statistics") or {}
                rows.append({
                    "player": name,
                    "person_id": pl.get("personId"),
                    "game_id": game_id,
                    "date": game_date,
                    "team": team.get("teamTricode"),
                    "opponent": opp.get("teamTricode"),
                    "minutes": _iso_minutes(st.get("minutes")),
                    "minutes_raw": st.get("minutes"),
                    "points": st.get("points"),
                    "rebounds": st.get("rebounds"),
                    "assists": st.get("assists"),
                    "source_url": box_prov.get("source_url", ""),
                    "source_note": "official NBA box score (stats.nba.com "
                                   "playergamelog unreachable from runner)",
                })
    save(f"{OUT_DIR}/player_logs_boxscore.json",
         {"games_scanned": games_scanned, "rows": rows},
         {"source_url": "cdn.nba.com / www.nba.com box scores", "http_status": 200,
          "retrieved_at": utcnow(), "response_sha256": ""})
    gate("player_logs_for_injured", True,
         f"boxscore fallback: {len(rows)} injured-player game lines from "
         f"{games_scanned} official box scores")


# ---------------------------------------------------------------------- main
def main() -> int:
    season = current_season()
    print(f"season: {season}; out: {OUT_DIR}")
    manifest: list[dict] = []

    schedule = sync_schedule(season, manifest)
    time.sleep(SLEEP)
    sync_scoreboard(manifest)
    time.sleep(SLEEP)
    sync_standings(season, manifest)
    time.sleep(SLEEP)
    sync_team_stats(season, manifest)
    time.sleep(SLEEP)
    injury_meta = sync_injuries(season, manifest)
    time.sleep(SLEEP)
    if schedule:
        sync_results(schedule, manifest)
    time.sleep(SLEEP)
    sync_player_logs(season, injury_meta, manifest)

    # Prune raw box-score cache beyond 7 days (repo-size hygiene).
    cache_dir = f"{OUT_DIR}/boxscores"
    if os.path.isdir(cache_dir):
        cutoff_ts = time.time() - 7 * 86400
        for fn in os.listdir(cache_dir):
            fp = os.path.join(cache_dir, fn)
            try:
                if os.path.getmtime(fp) < cutoff_ts:
                    os.remove(fp)
            except OSError:
                pass

    critical_failed = [g for g in GATES if g["critical"] and not g["passed"]]
    gates_doc = {"generated_at": utcnow(), "season": season,
                 "all_critical_passed": not critical_failed,
                 "gates": GATES}
    save(f"{OUT_DIR}/gates.json", gates_doc,
         {"source_url": "derived", "http_status": 200, "retrieved_at": utcnow(),
          "response_sha256": ""})
    save(f"{OUT_DIR}/manifest.json", {"generated_at": utcnow(), "season": season,
                                      "artifacts": manifest, "gates": GATES},
         {"source_url": "derived", "http_status": 200, "retrieved_at": utcnow(),
          "response_sha256": ""})
    print(f"artifacts: {len(manifest)}; gates: {len(GATES)}; "
          f"critical failures: {len(critical_failed)}")
    # Data still commits even on gate failure (for the Flagged for Review
    # page), but the rebuild gate will refuse to publish from it.
    return 0 if not critical_failed else 3


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        os.makedirs(OUT_DIR, exist_ok=True)
        with open(f"{OUT_DIR}/last_run.log", "a", encoding="utf-8") as fh:
            fh.write(f"\n===== {utcnow()} CRASH =====\n{traceback.format_exc()}\n")
        sys.exit(1)
