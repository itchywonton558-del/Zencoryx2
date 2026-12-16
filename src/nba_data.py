"""Official NBA Stats ingestion (stats.nba.com) + result parsing.

Endpoints are the official NBA-hosted JSON endpoints backing nba.com/stats.
Chrome-like headers are required by stats.nba.com (documented behaviour of the
endpoint host). Every fetch returns provenance; callers must fail closed when
ok==False instead of publishing blanks as values.
Sources: https://www.nba.com/stats and the endpoint parameter docs mirrored at
https://github.com/swar/nba_api (third-party docs for the official endpoints).
"""
from __future__ import annotations
import json
from .util import http_get

BASE = "https://stats.nba.com/stats"
HEADERS = {
    "Host": "stats.nba.com", "Origin": "https://www.nba.com",
    "Referer": "https://www.nba.com/", "x-nba-stats-origin": "stats",
    "x-nba-stats-token": "true",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Connection": "keep-alive",
    "Sec-Fetch-Dest": "empty", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Site": "same-site",
}

# Official NBA CDN fallbacks (nba.com-hosted JSON). Used ONLY when the primary
# stats.nba.com endpoint fails; provenance records the URL actually fetched.
CDN_SCOREBOARD = "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json"

def cdn_todays_scoreboard():
    """Today's games from the official NBA CDN live-data JSON."""
    return http_get(CDN_SCOREBOARD, timeout=30)

def _get(endpoint: str, params: dict):
    qs = "&".join(f"{k}={_enc(v)}" for k, v in params.items())
    r = http_get(f"{BASE}/{endpoint}?{qs}", headers=HEADERS, timeout=40)
    parsed = None
    if r.ok and r.body:
        try: parsed = json.loads(r.body.decode("utf-8", "replace"))
        except Exception as e:
            r = type(r)(r.url, False, r.body, f"JSON parse error: {e}", r.retrieved_at, r.status)
    return r, parsed

def _enc(v):
    from urllib.parse import quote_plus
    return quote_plus(str(v))

def result_set_rows(payload, index=0):
    """stats.nba.com payload -> list[dict] using resultSets headers/rowSet."""
    if not payload: return []
    sets = payload.get("resultSets") or []
    if index >= len(sets): return []
    rs = sets[index]
    headers = rs.get("headers", [])
    return [dict(zip(headers, row)) for row in rs.get("rowSet", [])]

def league_game_finder(season="2026-27", season_type="Regular Season", player_or_team="T", date_from=None, date_to=None):
    """All team games for a season (schedule history + results)."""
    p = {"LeagueID": "00", "Season": season, "SeasonType": season_type,
         "PlayerOrTeam": player_or_team, "Sorter": "DATE"}
    if date_from: p["DateFrom"] = date_from
    if date_to: p["DateTo"] = date_to
    return _get("leaguegamefinder", p)

def league_standings(season="2026-27", season_type="Regular Season"):
    return _get("leaguestandingsv3", {"LeagueID": "00", "Season": season,
                                      "SeasonType": season_type, "SeasonYear": ""})

def team_dash_stats(measure="Base", season="2026-27", season_type="Regular Season"):
    """MeasureType Base=traditional, Opponent, Advanced on nba.com/stats team pages."""
    return _get("leaguedashteamstats", {"LeagueID": "00", "MeasureType": measure,
        "AheadBehind": "", "Conference": "", "DateFrom": "", "DateTo": "",
        "Division": "", "GameScope": "", "GameSegment": "", "LastNGames": "0",
        "LeagueID": "00", "Location": "", "Month": "0", "OpponentTeamID": "0",
        "Outcome": "", "PORound": "0", "PaceAdjust": "N", "PerMode": "PerGame",
        "Period": "0", "PlayerExperience": "", "PlayerPosition": "",
        "PlusMinus": "N", "Rank": "N", "Season": season, "SeasonSegment": "",
        "SeasonType": season_type, "ShotClockRange": "", "StarterBench": "",
        "TeamID": "0", "VsConference": "", "VsDivision": ""})

def player_game_logs(player_id, season="2026-27", season_type="Regular Season"):
    """Per-player game logs: MIN, PTS, REB, AST, opponent (MATCHUP)."""
    return _get("playergamelog", {"LeagueID": "00", "PlayerID": str(player_id),
        "Season": season, "SeasonType": season_type})

def box_score_summary(game_id):
    """Quarter scores come from boxscore endpoints; summary validates finals."""
    return _get("boxscoresummaryv2", {"GameID": str(game_id), "StartPeriod": "1", "EndPeriod": "10", "RangeType": "0", "ContextMeasure": "FGM"})

# --- Normalisers: raw rows -> canonical records (values untouched, only renamed) ---
def normalise_games(rows):
    games = []
    for r in rows:
        games.append({
            "game_id": str(r.get("GAME_ID", "")), "date": r.get("GAME_DATE", ""),
            "matchup": r.get("MATCHUP", ""), "team_id": r.get("TEAM_ID"),
            "team_abbr": r.get("TEAM_ABBREVIATION", ""), "wl": r.get("WL", ""),
            "pts": r.get("PTS"), "fg_pct": r.get("FG_PCT"), "reb": r.get("REB"),
            "ast": r.get("AST"), "plus_minus": r.get("PLUS_MINUS"),
        })
    return games

def pair_games(rows):
    """Pair home/away rows of the same GAME_ID into one row per game."""
    by_id = {}
    for g in normalise_games(rows):
        by_id.setdefault(g["game_id"], []).append(g)
    paired = []
    for gid, pair in by_id.items():
        if len(pair) != 2: continue
        home = next((g for g in pair if "vs." in g["matchup"]), pair[0])
        away = next(g for g in pair if g is not home)
        paired.append({"game_id": gid, "date": home["date"],
                       "home": home["team_abbr"], "away": away["team_abbr"],
                       "home_pts": home["pts"], "away_pts": away["pts"],
                       "home_pm": home["plus_minus"], "away_pm": away["plus_minus"],
                       "status": "final" if home["pts"] is not None and away["pts"] is not None else "scheduled"})
    return sorted(paired, key=lambda x: (x["date"], x["game_id"]))
