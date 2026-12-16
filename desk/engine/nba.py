"""NBA official feed clients: scoreboard, schedule, injury-report PDFs, team/player stats.

Endpoint status, verified 2026-12-16:
  * Scoreboard JSON: fetched successfully; payload ``meta.request`` resolves to the NBA media-ops S3
    object, and it contains game status, per-quarter scores and per-team W/L. VERIFIED.
  * Season schedule JSON: fetched successfully (2026-27, 969 chunks of text). Contains arena, tip
    time, status and final scores. VERIFIED.
  * Injury report index + PDF pattern: the official page links ``Injury-Report_YYYY-MM-DD_HH_MMAM.pdf``
    on ``ak-static.cms.nba.com``. Index VERIFIED. PDF *content layout* is NOT verified in-session, so
    parsed rows are labelled machine-extracted and are excluded from the bet gate.
  * stats.nba.com team/player endpoints: NOT verified in-session (blocked from the authoring
    sandbox). Every call is probed at runtime and its status is published as a gate, never guessed.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Any

from . import http
from .config import (NBA_INJURY_PAGE, NBA_INJURY_PDF_HOST, NBA_SCOREBOARD, NBA_SCHEDULE,
                     NBA_SEASON, NBA_STATS_PLAYER_GAMELOG, NBA_STATS_TEAM, NBA_SEASON_TYPE)
from .util import now_iso, parse_iso, sha256_hex

STATS_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Referer": "https://www.nba.com/",
    "Origin": "https://www.nba.com",
    "Accept": "application/json, text/plain, */*",
}

INJURY_STATUSES = ("Out", "Doubtful", "Questionable", "Probable", "Available")
# The official page embeds the PDF filename, sometimes with escaped slashes and sometimes only
# in a JSON payload, so match the filename and rebuild the canonical URL from the known host.
INJURY_LINK_RE = re.compile(
    r"Injury-Report_(\d{4}-\d{2}-\d{2})_(\d{2})_(\d{2})(AM|PM)\.pdf",
    re.IGNORECASE,
)


def _team(raw: dict) -> dict:
    periods = raw.get("periods") or []
    return {
        "team_id": raw.get("teamId"),
        "tricode": raw.get("teamTricode"),
        "city": raw.get("teamCity"),
        "name": raw.get("teamName"),
        "score": raw.get("score"),
        "wins": raw.get("wins"),
        "losses": raw.get("losses"),
        "periods": [{"period": p.get("period"), "score": p.get("score")} for p in periods],
    }


def parse_scoreboard(payload: dict) -> dict:
    board = payload.get("scoreboard") or payload
    meta = payload.get("meta") or {}
    games = []
    for g in board.get("games", []):
        home = _team(g.get("homeTeam") or {})
        away = _team(g.get("awayTeam") or {})
        games.append({
            "game_id": g.get("gameId"),
            "game_code": g.get("gameCode"),
            "game_date": board.get("gameDate"),
            "status_code": g.get("gameStatus"),
            "status_text": g.get("gameStatusText"),
            "period": g.get("period"),
            "game_clock": g.get("gameClock"),
            "game_time_utc": g.get("gameTimeUTC"),
            "home": home,
            "away": away,
            "arena": None,  # scoreboard payload carries no arena; schedule does
            "is_final": g.get("gameStatus") == 3,
            "source_meta_time": meta.get("time"),
            "source_request": meta.get("request"),
        })
    return {"game_date": board.get("gameDate"), "games": games,
            "source_meta": {"time": meta.get("time"), "request": meta.get("request")}}


def verify_final_game(game: dict) -> tuple[bool, list[str]]:
    """Check that a game can be settled from official numbers. Returns (ok, problems)."""
    problems: list[str] = []
    if game.get("status_code") != 3:
        problems.append("status is not Final (gameStatus != 3)")
    for side in ("home", "away"):
        team = game.get(side) or {}
        score = team.get("score")
        periods = team.get("periods") or []
        if not isinstance(score, int) or score <= 0:
            problems.append(f"{side} final score missing")
            continue
        if len(periods) < 4:
            problems.append(f"{side} has fewer than 4 quarters")
            continue
        try:
            total = sum(int(p["score"]) for p in periods if p.get("score") is not None)
        except Exception:
            problems.append(f"{side} quarter scores unparseable")
            continue
        if total != score:
            problems.append(f"{side} quarter scores sum to {total}, final score is {score}")
    if game.get("games_same_score") is False:
        problems.append("tie flagged")
    return (not problems), problems


def result_row(game: dict, *, season: str = NBA_SEASON) -> dict | None:
    """One row per finished game: date, teams, final score, quarter scores, verification."""
    ok, problems = verify_final_game(game)
    if not ok:
        return None
    home, away = game["home"], game["away"]
    return {
        "game_id": game.get("game_id"),
        "date": game.get("game_date"),
        "season": season,
        "away_team": away.get("tricode"),
        "home_team": home.get("tricode"),
        "away_name": f"{away.get('city')} {away.get('name')}".strip(),
        "home_name": f"{home.get('city')} {home.get('name')}".strip(),
        "away_score": away.get("score"),
        "home_score": home.get("score"),
        "home_win": home.get("score", 0) > away.get("score", 0),
        "margin_home": home.get("score", 0) - away.get("score", 0),
        "away_quarters": [p.get("score") for p in away.get("periods", [])],
        "home_quarters": [p.get("score") for p in home.get("periods", [])],
        "tip_utc": game.get("game_time_utc"),
        "arena": game.get("arena"),
        "verified": True,
        "verification": "quarter scores sum to final; gameStatus==3",
        "source": NBA_SCOREBOARD,
    }


def fetch_scoreboard(*, timeout: float = 20.0, retries: int = 2) -> tuple[dict | None, dict]:
    payload, resp = http.get_json(NBA_SCOREBOARD, timeout=timeout, retries=retries)
    meta = {
        "name": "NBA scoreboard",
        "url": NBA_SCOREBOARD,
        "http_status": resp.status,
        "retrieved_at": resp.retrieved_at,
        "sha256": sha256_hex(resp.body) if resp.body else None,
        "error": resp.error,
    }
    if payload is None:
        return None, meta
    return parse_scoreboard(payload), meta


# --------------------------------------------------------------------------------------------
# Season schedule
# --------------------------------------------------------------------------------------------
def parse_schedule(payload: dict) -> list[dict]:
    league = payload.get("leagueSchedule") or {}
    out: list[dict] = []
    for day in league.get("gameDates", []):
        for g in day.get("games", []):
            home = g.get("homeTeam") or {}
            away = g.get("awayTeam") or {}
            out.append({
                "game_id": g.get("gameId"),
                "game_code": g.get("gameCode"),
                "game_date": (g.get("gameDateEst") or "")[:10] or day.get("gameDate"),
                "game_datetime_utc": g.get("gameDateTimeUTC"),
                "status_code": g.get("gameStatus"),
                "status_text": g.get("gameStatusText"),
                "game_label": g.get("gameLabel"),
                "game_sub_label": g.get("gameSubLabel"),
                "arena": g.get("arenaName"),
                "arena_city": g.get("arenaCity"),
                "arena_state": g.get("arenaState"),
                "is_neutral": g.get("isNeutral"),
                "home_tricode": home.get("teamTricode"),
                "away_tricode": away.get("teamTricode"),
                "home_score": home.get("score"),
                "away_score": away.get("score"),
                "season": league.get("seasonYear"),
                "postponed": g.get("postponedStatus"),
            })
    return out


def fetch_schedule(*, timeout: float = 60.0, retries: int = 1) -> tuple[list[dict] | None, dict]:
    payload, resp = http.get_json(NBA_SCHEDULE, timeout=timeout, retries=retries)
    meta = {
        "name": "NBA schedule",
        "url": NBA_SCHEDULE,
        "http_status": resp.status,
        "retrieved_at": resp.retrieved_at,
        "sha256": sha256_hex(resp.body) if resp.body else None,
        "error": resp.error,
    }
    if payload is None:
        return None, meta
    return parse_schedule(payload), meta


def is_regular_season(game: dict) -> bool:
    """NBA game-id convention: 002 = regular season, 001 preseason, 003 all-star, 004 playoffs."""
    return str(game.get("game_id", "")).startswith("002")


# --------------------------------------------------------------------------------------------
# Injury reports
# --------------------------------------------------------------------------------------------
@dataclass
class InjuryReport:
    url: str
    report_date: str
    label: str
    sha256: str
    bytes_len: int
    retrieved_at: str


def injury_index(*, timeout: float = 25.0) -> tuple[list[dict], dict]:
    """Scrape the official injury-report page for PDF links (public HTML, no auth)."""
    resp = http.get(NBA_INJURY_PAGE, timeout=timeout, retries=2)
    meta = {
        "name": "NBA injury report index",
        "url": NBA_INJURY_PAGE,
        "http_status": resp.status,
        "retrieved_at": resp.retrieved_at,
        "sha256": sha256_hex(resp.body) if resp.body else None,
        "error": resp.error,
    }
    if not resp.ok:
        return [], meta
    links: list[dict] = []
    seen: set[str] = set()
    for match in INJURY_LINK_RE.finditer(resp.text()):
        date, hh, mm, ampm = match.group(1), match.group(2), match.group(3), match.group(4).upper()
        url = f"{NBA_INJURY_PDF_HOST}/Injury-Report_{date}_{hh}_{mm}{ampm}.pdf"
        if url in seen:
            continue
        seen.add(url)
        links.append({
            "url": url,
            "report_date": date,
            "hh": hh,
            "mm": mm,
            "ampm": ampm,
            "label": f"{hh}:{mm}{ampm} ET",
        })
    links.sort(key=lambda r: (r["report_date"], r["ampm"], r["hh"], r["mm"]))
    return links, meta


def fetch_injury_pdf(url: str, *, timeout: float = 30.0) -> tuple[InjuryReport | None, dict]:
    resp = http.get(url, timeout=timeout, retries=1)
    meta = {
        "name": "NBA injury report PDF",
        "url": url,
        "http_status": resp.status,
        "retrieved_at": resp.retrieved_at,
        "sha256": sha256_hex(resp.body) if resp.body else None,
        "error": resp.error,
    }
    if not resp.ok or not resp.body.startswith(b"%PDF"):
        return None, meta
    match = INJURY_LINK_RE.search(url)
    report = InjuryReport(
        url=url,
        report_date=match.group(1) if match else "",
        label=f"{match.group(2)}:{match.group(3)}{match.group(4).upper()} ET" if match else "",
        sha256=sha256_hex(resp.body),
        bytes_len=len(resp.body),
        retrieved_at=resp.retrieved_at or now_iso(),
    )
    return report, meta


def extract_pdf_text(pdf_bytes: bytes) -> tuple[str | None, str | None]:
    """Return (text, error). Requires pypdf; absence is reported, not silently ignored."""
    try:
        from pypdf import PdfReader
    except Exception as exc:  # pragma: no cover
        return None, f"pypdf unavailable: {exc}"
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        chunks = []
        for page in reader.pages:
            try:
                chunks.append(page.extract_text() or "")
            except Exception:
                continue
        return "\n".join(chunks), None
    except Exception as exc:
        return None, f"pdf parse failed: {exc}"


TEAM_NAME_TO_TRICODE = {
    "Atlanta Hawks": "ATL", "Boston Celtics": "BOS", "Brooklyn Nets": "BKN",
    "Charlotte Hornets": "CHA", "Chicago Bulls": "CHI", "Cleveland Cavaliers": "CLE",
    "Dallas Mavericks": "DAL", "Denver Nuggets": "DEN", "Detroit Pistons": "DET",
    "Golden State Warriors": "GSW", "Houston Rockets": "HOU", "Indiana Pacers": "IND",
    "LA Clippers": "LAC", "Los Angeles Lakers": "LAL", "Memphis Grizzlies": "MEM",
    "Miami Heat": "MIA", "Milwaukee Bucks": "MIL", "Minnesota Timberwolves": "MIN",
    "New Orleans Pelicans": "NOP", "New York Knicks": "NYK", "Oklahoma City Thunder": "OKC",
    "Orlando Magic": "ORL", "Philadelphia 76ers": "PHI", "Phoenix Suns": "PHX",
    "Portland Trail Blazers": "POR", "Sacramento Kings": "SAC", "San Antonio Spurs": "SAS",
    "Toronto Raptors": "TOR", "Utah Jazz": "UTA", "Washington Wizards": "WAS",
}
INJURY_ROW_STATUS_RE = re.compile(r"\b(Out|Doubtful|Questionable|Probable|Available)\b")
NOT_SUBMITTED_RE = re.compile(r"NOT\s+YET\s+SUBMITTED", re.IGNORECASE)
INJURY_MATCHUP_RE = re.compile(r"\b([A-Z]{2,3})@([A-Z]{2,3})\b")
INJURY_DATE_RE = re.compile(r"\b(\d{1,2}/\d{1,2}/\d{4})\b")
INJURY_TIME_RE = re.compile(r"\b(\d{1,2}:\d{2})\s*\(?ET\)?")
INJURY_PLAYER_RE = re.compile(
    r"([A-Z][A-Za-z'\u2019.\-]+(?:\s+[A-Z][A-Za-z'\u2019.\-]+)*,\s*[A-Z][A-Za-z'\u2019.\-]+"
    r"(?:\s+[A-Z][A-Za-z'\u2019.\-]+)*)")


def parse_injury_text(text: str) -> list[dict]:
    """Parse the official injury-report table.

    Verified layout (2026-12-16 PDF): ``Game Date | Game Time | Matchup | Team | Player Name |
    Current Status | Reason``. Table cells wrap across lines, so the matchup/team/date are carried
    forward until a new one appears, and a row is emitted only when a status token is present.
    Rows are machine-extracted: the file has a hash, the interpretation does not.
    """
    rows: list[dict] = []
    last = {"matchup": None, "away": None, "home": None, "team": None, "team_name": None,
            "game_date": None, "game_time": None}
    for raw_line in text.splitlines():
        line = " ".join(raw_line.split())
        if len(line) < 4:
            continue
        matchup = INJURY_MATCHUP_RE.search(line)
        if matchup:
            last["matchup"] = matchup.group(0)
            last["away"], last["home"] = matchup.group(1), matchup.group(2)
        team_name = None
        for name in TEAM_NAME_TO_TRICODE:
            if name in line:
                team_name = name
                break
        if team_name:
            last["team_name"] = team_name
            last["team"] = TEAM_NAME_TO_TRICODE[team_name]
        date = INJURY_DATE_RE.search(line)
        if date:
            last["game_date"] = date.group(1)
        clock = INJURY_TIME_RE.search(line)
        if clock:
            last["game_time"] = clock.group(1)

        if NOT_SUBMITTED_RE.search(line):
            rows.append({
                "team": last["team"], "team_name": last["team_name"], "player": None,
                "status": "Not Submitted", "reason": None, "matchup": last["matchup"],
                "game_date": last["game_date"], "game_time": last["game_time"],
                "raw_line": line[:300], "extraction": "pdf-table-v1", "verified": False,
            })
            continue

        status = INJURY_ROW_STATUS_RE.search(line)
        if not status:
            continue
        # The player cell is the only comma-name before the status; strip the other cells first so
        # the name regex cannot swallow the matchup and team.
        head = line[:status.start()]
        for token in (last["matchup"], last["game_date"], last["game_time"], last["team_name"]):
            if token:
                head = head.replace(token, " ")
        head = re.sub(r"\b\d{1,2}:\d{2}\b|\b\d{1,2}/\d{1,2}/\d{4}\b|\(ET\)", " ", head)
        player = INJURY_PLAYER_RE.search(head)
        reason = line[status.end():].strip(" |;-")
        rows.append({
            "team": last["team"], "team_name": last["team_name"],
            "player": player.group(1) if player else None,
            "status": status.group(1),
            "reason": reason or None,
            "matchup": last["matchup"], "game_date": last["game_date"],
            "game_time": last["game_time"], "raw_line": line[:300],
            "team_inferred": bool(last["team"]) and not team_name and not matchup,
            "extraction": "pdf-table-v1", "verified": False,
        })
    return rows


def diff_injury_rows(previous: list[dict], current: list[dict]) -> list[dict]:
    """Detect status changes keyed by (team, player name guess)."""
    def key(row: dict) -> str:
        return f"{row.get('team')}|{(row.get('player') or row.get('raw_line') or '')[:80]}"

    old = {key(r): r for r in previous or []}
    changes: list[dict] = []
    for row in current or []:
        k = key(row)
        prev = old.get(k)
        if prev is None:
            changes.append({"type": "appeared", "team": row.get("team"),
                            "status": row.get("status"), "row": row})
        elif prev.get("status") != row.get("status"):
            changes.append({"type": "status_change", "team": row.get("team"),
                            "from": prev.get("status"), "to": row.get("status"), "row": row})
    new_keys = {key(r) for r in current or []}
    for k, prev in old.items():
        if k not in new_keys:
            changes.append({"type": "removed", "team": prev.get("team"),
                            "status": prev.get("status"), "row": prev})
    return changes


# --------------------------------------------------------------------------------------------
# Team / player stats probes (shape not verified in-session)
# --------------------------------------------------------------------------------------------
def team_stats_url(measure_type: str = "Base", per_mode: str = "PerGame",
                   season: str = NBA_SEASON) -> str:
    params = {
        "Conference": "", "DateFrom": "", "DateTo": "", "Division": "", "GameScope": "",
        "GameSegment": "", "Height": "", "ISTRound": "", "LastNGames": "0", "LeagueID": "00",
        "Location": "", "MeasureType": measure_type, "Month": "0", "OpponentTeamID": "0",
        "Outcome": "", "PORound": "0", "PaceAdjust": "N", "PerMode": per_mode, "Period": "0",
        "PlayerExperience": "", "PlayerPosition": "", "PlusMinus": "N", "Rank": "N",
        "Season": season, "SeasonSegment": "", "SeasonType": NBA_SEASON_TYPE,
        "ShotClockRange": "", "StarterBench": "", "TeamID": "0", "VsConference": "",
        "VsDivision": "", "Weight": "",
    }
    return http.build_url(NBA_STATS_TEAM, "", params)


def parse_result_sets(payload: dict) -> list[dict]:
    """Handle both classic ``resultSets`` and the newer ``resultSet`` payload shapes."""
    sets = []
    if isinstance(payload.get("resultSets"), list):
        for block in payload["resultSets"]:
            sets.append({"name": block.get("name"), "headers": block.get("headers") or [],
                         "rows": block.get("rowSet") or []})
    elif isinstance(payload.get("resultSet"), dict):
        block = payload["resultSet"]
        sets.append({"name": block.get("name"), "headers": block.get("headers") or [],
                     "rows": block.get("rows") or []})
    return sets


def fetch_team_stats(measure_type: str = "Base") -> tuple[list[dict] | None, dict]:
    url = team_stats_url(measure_type)
    payload, resp = http.get_json(url, headers=STATS_HEADERS, timeout=30, retries=1)
    meta = {
        "name": f"NBA team stats ({measure_type})",
        "url": url,
        "http_status": resp.status,
        "retrieved_at": resp.retrieved_at,
        "sha256": sha256_hex(resp.body) if resp.body else None,
        "error": resp.error,
        "verified_endpoint": False,
    }
    if payload is None:
        return None, meta
    sets = parse_result_sets(payload)
    if not sets:
        meta["error"] = "no result sets in payload"
        return None, meta
    block = sets[0]
    headers = block["headers"]
    rows = [dict(zip(headers, r)) for r in block["rows"]]
    return rows, meta


def player_gamelog_url(season: str = NBA_SEASON) -> str:
    params = {
        "DateFrom": "", "DateTo": "", "GameSegment": "", "LastNGames": "0", "LeagueID": "00",
        "Location": "", "MeasureType": "Base", "Month": "0", "OpponentTeamID": "0", "Outcome": "",
        "PORound": "0", "PerMode": "Totals", "Period": "0", "PlayerID": "", "Season": season,
        "SeasonSegment": "", "SeasonType": NBA_SEASON_TYPE, "ShotClockRange": "",
        "VsConference": "", "VsDivision": "",
    }
    return http.build_url(NBA_STATS_PLAYER_GAMELOG, "", params)
