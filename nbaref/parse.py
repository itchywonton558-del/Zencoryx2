"""Parsers for official www.nba.com `__NEXT_DATA__` payloads.

Values are copied, never computed or filled; missing fields stay None. Field names follow the
official payload so every value can be traced back to the page it came from.
"""
from __future__ import annotations

NBA_TEAM_IDS = range(1610612737, 1610612767)  # the 30 NBA franchise IDs used by nba.com
SEASON_TYPE_BY_PREFIX = {"001": "Preseason", "002": "Regular Season", "003": "All-Star",
                         "004": "Playoffs", "005": "Play-In", "006": "NBA Cup Championship"}
COUNTS_FOR_STANDINGS = {"002"}
COUNTS_FOR_FATIGUE = {"002", "004", "005", "006"}  # real competitive games; preseason/All-Star excluded


def season_type(game_id: str) -> str | None:
    return SEASON_TYPE_BY_PREFIX.get(str(game_id)[:3])


def minutes_to_float(text) -> float | None:
    """'30:22' -> 30.3667; '' / None -> None (did not play). 'PT30M22.00S' also accepted."""
    if text in (None, ""):
        return None
    s = str(text)
    if s.startswith("PT"):
        mins = s[2:].split("M")[0]
        secs = s.split("M")[1].rstrip("S") if "M" in s else "0"
        return round(int(mins) + float(secs) / 60.0, 4)
    if ":" in s:
        m, sec = s.split(":", 1)
        return round(int(m) + int(sec) / 60.0, 4)
    return float(s)


def team_page(pp: dict) -> dict:
    """Team page -> {'info', 'ranks', 'arena', 'roster', 'schedule'} with official values only."""
    t = (pp or {}).get("team") or {}
    info = t.get("info") or {}
    ranks = t.get("ranks") or {}
    bg = t.get("background") or {}
    out = {
        "team_id": info.get("TEAM_ID"), "slug": t.get("slug") or info.get("TEAM_SLUG"),
        "tricode": info.get("TEAM_ABBREVIATION"), "city": info.get("TEAM_CITY"), "name": info.get("TEAM_NAME"),
        "conference": info.get("TEAM_CONFERENCE"), "division": info.get("TEAM_DIVISION"),
        "season": info.get("SEASON_YEAR"), "w": info.get("W"), "l": info.get("L"), "pct": info.get("PCT"),
        "conf_rank": info.get("CONF_RANK"), "div_rank": info.get("DIV_RANK"),
        "pts_pg": ranks.get("PTS_PG"), "reb_pg": ranks.get("REB_PG"), "ast_pg": ranks.get("AST_PG"),
        "opp_pts_pg": ranks.get("OPP_PTS_PG"), "arena": bg.get("ARENA"), "arena_capacity": bg.get("ARENACAPACITY"),
        "roster": [{"player_id": r.get("PLAYER_ID"), "player": r.get("PLAYER"), "position": r.get("POSITION"),
                    "num": r.get("NUM")} for r in (t.get("roster") or [])],
        "schedule": [schedule_row(g) for g in (t.get("schedule") or [])],
    }
    return out


def schedule_row(g: dict) -> dict:
    h, a = g.get("homeTeam") or {}, g.get("awayTeam") or {}
    status = g.get("gameStatus")
    return {
        "game_id": g.get("gameId"), "game_code": g.get("gameCode"), "season_type": season_type(g.get("gameId", "")),
        "date_et": (g.get("gameDateEst") or "")[:10] or None, "datetime_utc": g.get("gameDateTimeUTC"),
        "label": g.get("gameLabel") or "", "sub_label": g.get("gameSubLabel") or "",
        "status": status, "status_text": g.get("gameStatusText"), "postponed": g.get("postponedStatus"),
        "arena_name": g.get("arenaName"), "arena_city": g.get("arenaCity"), "arena_state": g.get("arenaState"),
        "is_neutral": bool(g.get("isNeutral")),
        "home_id": h.get("teamId"), "home": h.get("teamTricode"), "home_slug": h.get("teamSlug"),
        "away_id": a.get("teamId"), "away": a.get("teamTricode"), "away_slug": a.get("teamSlug"),
        "home_score": h.get("score") if status == 3 else None,
        "away_score": a.get("score") if status == 3 else None,
    }


def team_directory(schedule_rows: list[dict]) -> dict[int, str]:
    """Discover NBA team id -> slug from a schedule (every team meets all 29 others)."""
    out = {}
    for g in schedule_rows:
        for tid, slug in ((g["home_id"], g["home_slug"]), (g["away_id"], g["away_slug"])):
            if tid in NBA_TEAM_IDS and slug:
                out[tid] = slug
    return out


PLAYER_FIELDS = {
    "min": "minutes", "pts": "points", "reb": "reboundsTotal", "oreb": "reboundsOffensive",
    "dreb": "reboundsDefensive", "ast": "assists", "stl": "steals", "blk": "blocks", "tov": "turnovers",
    "fgm": "fieldGoalsMade", "fga": "fieldGoalsAttempted", "fg3m": "threePointersMade",
    "fg3a": "threePointersAttempted", "ftm": "freeThrowsMade", "fta": "freeThrowsAttempted",
    "pf": "foulsPersonal", "pm": "plusMinusPoints",
}
TEAM_FIELDS = {k: v for k, v in PLAYER_FIELDS.items() if k != "pm"}


def _side(t: dict) -> dict:
    stats = t.get("statistics") or {}
    team_stats = {k: stats.get(v) for k, v in TEAM_FIELDS.items()}
    team_stats["min"] = minutes_to_float(stats.get("minutes"))
    players = []
    for p in t.get("players") or []:
        s = p.get("statistics") or {}
        row = {"player_id": p.get("personId"), "first": p.get("firstName"), "last": p.get("familyName"),
               "starter": bool(p.get("position")), "position": p.get("position") or "",
               "comment": p.get("comment") or ""}
        row.update({k: s.get(v) for k, v in PLAYER_FIELDS.items()})
        row["min"] = minutes_to_float(s.get("minutes"))
        if row["min"] is None:  # did not play: counting stats are not observations
            for k in PLAYER_FIELDS:
                if k != "min":
                    row[k] = None
        players.append(row)
    return {
        "team_id": t.get("teamId"), "tricode": t.get("teamTricode"), "score": t.get("score"),
        "periods": [{"period": p.get("period"), "type": p.get("periodType"), "score": p.get("score")}
                    for p in (t.get("periods") or [])],
        "stats": team_stats, "players": players,
        "inactives": [{"player_id": p.get("personId"), "first": p.get("firstName"), "last": p.get("familyName")}
                      for p in (t.get("inactives") or [])],
    }


def box_score(pp: dict) -> dict | None:
    g = (pp or {}).get("game")
    if not g:
        return None
    arena = g.get("arena") or {}
    return {
        "game_id": g.get("gameId"), "game_code": g.get("gameCode"), "season_type": season_type(g.get("gameId", "")),
        "status": g.get("gameStatus"), "status_text": g.get("gameStatusText"), "period": g.get("period"),
        "game_time_utc": g.get("gameTimeUTC"), "duration": g.get("duration"), "attendance": g.get("attendance"),
        "is_neutral": bool(g.get("isNeutral")), "arena_name": arena.get("arenaName"),
        "arena_city": arena.get("arenaCity"), "arena_state": arena.get("arenaState"),
        "arena_country": arena.get("arenaCountry"),
        "home": _side(g.get("homeTeam") or {}), "away": _side(g.get("awayTeam") or {}),
    }


def injury_index(pp: dict) -> dict:
    r = (pp or {}).get("injuryReports") or {}
    return {"date_label": r.get("date"), "last_updated": r.get("lastUpdated"),
            "reports": [{"url": x.get("url"), "label": x.get("label")} for x in (r.get("reports") or [])]}
