"""Schedule fatigue, great-circle arena travel distance, and Pythagorean luck z-score features."""
from __future__ import annotations

from datetime import date
import math
from typing import Any

EARTH_RADIUS_MILES = 3958.7613
EARTH_RADIUS_KM = 6371.0088
NBA_PYTH_EXPONENT = 13.91  # Daryl Morey NBA Pythagorean expectation exponent


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in statute miles between two WGS84 decimal coordinate pairs."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(a)))


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    return haversine_miles(lat1, lon1, lat2, lon2) * (EARTH_RADIUS_KM / EARTH_RADIUS_MILES)


def pythagorean_win_pct(pts_for: float, pts_against: float, exponent: float = NBA_PYTH_EXPONENT) -> float:
    if pts_for <= 0 or pts_against <= 0:
        raise ValueError("Points scored/allowed must be positive")
    pf_e = pts_for ** exponent
    pa_e = pts_against ** exponent
    return pf_e / (pf_e + pa_e)


def compute_team_luck_table(
    standings_teams: list[dict[str, Any]],
    trad_teams: list[dict[str, Any]],
    opp_teams: list[dict[str, Any]],
    *,
    z_band: float = 1.65,
) -> list[dict[str, Any]]:
    """Compute per-team Pythagorean luck z-score and noise-band gate flag."""
    tr_map = {t["abbr"]: t for t in trad_teams}
    op_map = {t["abbr"]: t for t in opp_teams}
    rows: list[dict[str, Any]] = []
    for st in standings_teams:
        ab = st["abbr"]
        tr = tr_map[ab]
        op = op_map[ab]
        gp = st["w"] + st["l"]
        pyth_p = pythagorean_win_pct(tr["pts"], op["opp_pts"])
        exp_w = gp * pyth_p
        sd_w = math.sqrt(max(gp * pyth_p * (1.0 - pyth_p), 1e-9))
        luck_z = (st["w"] - exp_w) / sd_w
        outside_band = abs(luck_z) > z_band
        rows.append(
            {
                "abbr": ab,
                "name": st["name"],
                "gp": gp,
                "w": st["w"],
                "l": st["l"],
                "win_pct": round(st["w"] / gp, 4),
                "pts": tr["pts"],
                "opp_pts": op["opp_pts"],
                "pyth_win_pct": round(pyth_p, 4),
                "expected_w": round(exp_w, 2),
                "luck_wins": round(st["w"] - exp_w, 2),
                "luck_z": round(luck_z, 3),
                "z_band": z_band,
                "outside_noise_band": outside_band,
                "strategy_eligible": not outside_band,
                "direction": "OVERPERFORMING" if luck_z > z_band else ("UNDERPERFORMING" if luck_z < -z_band else "IN_BAND"),
            }
        )
    rows.sort(key=lambda r: abs(r["luck_z"]), reverse=True)
    return rows


def compute_game_fatigue(
    schedule_games: list[dict[str, Any]],
    arenas_by_abbr: dict[str, dict[str, Any]],
    game: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Compute rest days, B2B, 3-in-4, and sourced arena travel miles for both teams in `game`."""
    g_date = date.fromisoformat(game["date"])
    target_arena = arenas_by_abbr[game["home"]]
    out: dict[str, dict[str, Any]] = {}

    for side in ("away", "home"):
        team = game[side]
        prior: list[tuple[date, dict[str, Any]]] = []
        for g in schedule_games:
            if g["game_id"] == game["game_id"]:
                continue
            d = date.fromisoformat(g["date"])
            if d < g_date and team in (g["away"], g["home"]):
                prior.append((d, g))
        prior.sort(key=lambda x: x[0])

        games_in_last_3_days = sum(1 for d, _ in prior if 1 <= (g_date - d).days <= 3)
        is_3_in_4 = games_in_last_3_days >= 2

        if prior:
            prev_date, prev_game = prior[-1]
            rest_days = (g_date - prev_date).days - 1
            is_b2b = rest_days == 0
            prev_arena = arenas_by_abbr[prev_game["home"]]
            travel_mi = round(
                haversine_miles(prev_arena["lat"], prev_arena["lon"], target_arena["lat"], target_arena["lon"]), 1
            )
            travel_from = prev_game["home"]
        else:
            rest_days = None
            is_b2b = False
            travel_mi = None
            travel_from = None

        out[side] = {
            "team": team,
            "rest_days": rest_days,
            "is_b2b": is_b2b,
            "is_3_in_4": is_3_in_4,
            "prior_games_in_window": len(prior),
            "travel_miles": travel_mi,
            "travel_from_arena_team": travel_from,
            "to_arena_team": game["home"],
        }
    return out
