"""Rest days, back-to-back, 3-in-4, and Haversine travel distance calculations."""

from __future__ import annotations

import math
from datetime import date
from typing import Any

EARTH_RADIUS_MILES = 3958.7613
MI_TO_KM = 1.609344


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two WGS-84 coordinates in statute miles."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_MILES * math.asin(math.sqrt(min(1.0, max(0.0, a))))


def compute_team_schedule_context(
    team: str,
    game_date_str: str,
    dest_home_team: str,
    games: list[dict[str, Any]],
    arenas: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compute rest days, B2B, 3-in-4, timezone delta, and Haversine travel."""
    target = date.fromisoformat(game_date_str)
    prior = []
    for g in games:
        gd = date.fromisoformat(g["date"])
        if gd >= target:
            continue
        if g["away"] == team or g["home"] == team:
            prior.append((gd, g))
    prior.sort(key=lambda x: x[0])

    if not prior:
        return {
            "team": team,
            "prior_date": None,
            "prior_venue_team": None,
            "prior_matchup": None,
            "prior_source_url": "https://www.nba.com/schedule",
            "rest_days": None,
            "is_b2b": False,
            "games_in_4_days": 1,
            "is_3_in_4": False,
            "travel_miles": None,
            "travel_km": None,
            "tz_shift_hours": None,
        }

    last_date, last_game = prior[-1]
    gap_days = (target - last_date).days
    rest_days = max(0, gap_days - 1)
    is_b2b = gap_days == 1

    # Games including target date in the 4-day window [target-3, target]
    recent_3 = sum(1 for gd, _ in prior if 1 <= (target - gd).days <= 3)
    games_in_4 = recent_3 + 1
    is_3_in_4 = games_in_4 >= 3

    prior_venue = last_game["home"]
    a1 = arenas[prior_venue]
    a2 = arenas[dest_home_team]
    miles = 0.0 if prior_venue == dest_home_team else haversine_miles(a1["lat"], a1["lon"], a2["lat"], a2["lon"])
    tz_shift = a2["tz_offset_std"] - a1["tz_offset_std"]

    return {
        "team": team,
        "prior_date": last_game["date"],
        "prior_venue_team": prior_venue,
        "prior_venue_city": a1["city"],
        "dest_venue_team": dest_home_team,
        "dest_venue_city": a2["city"],
        "prior_matchup": f"{last_game['away']}@{last_game['home']}",
        "prior_source_url": last_game["source_url"],
        "rest_days": rest_days,
        "is_b2b": is_b2b,
        "games_in_4_days": games_in_4,
        "is_3_in_4": is_3_in_4,
        "travel_miles": round(miles, 1),
        "travel_km": round(miles * MI_TO_KM, 1),
        "tz_shift_hours": tz_shift,
    }
