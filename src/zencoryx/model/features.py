"""Schedule-derived features: rest, back-to-back, 3-in-4, travel distance.

Rest / B2B / 3-in-4 are computed strictly from the official schedule feed.
Travel distance uses the sourced arena-coordinate table; it is disabled (None)
while coordinates are unverified.
"""
from __future__ import annotations

import datetime as dt
from typing import Any

from ..nba.arena_coords import arena_table, haversine_km


def _parse_date(s: str) -> dt.date | None:
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y%m%d"):
        try:
            return dt.datetime.strptime(s[:10] if fmt == "%Y-%m-%d" else s,
                                        fmt).date()
        except ValueError:
            continue
    return None


def team_schedule_features(games: list[dict], team: str) -> list[dict]:
    """For each game of `team` (chronological), compute rest days, b2b,
    3-in-4 and travel (if coordinates verified)."""
    mine = [g for g in games if team in (g.get("home"), g.get("visitor"))]
    mine.sort(key=lambda g: g.get("start_time_utc") or g.get("game_date") or "")
    out = []
    prev_dates: list[dt.date] = []
    for g in mine:
        d = _parse_date(g.get("game_date", ""))
        feat = {"game_id": g.get("game_id"), "team": team, "date":
                d.isoformat() if d else None,
                "rest_days": None, "b2b": None, "games_in_4": None,
                "travel_km": None}
        if d is not None:
            if prev_dates:
                feat["rest_days"] = (d - prev_dates[-1]).days
                feat["b2b"] = feat["rest_days"] == 1
            feat["games_in_4"] = 1 + sum(
                1 for pd in prev_dates if (d - pd).days <= 3)
            # travel: previous host arena -> this host arena (needs verified
            # coordinates; disabled while the arena table is unverified)
            coords = {r["team"]: (r["lat"], r["lon"]) for r in arena_table()}
            if prev_dates:
                prev_game = next(
                    (gg for gg in mine
                     if _parse_date(gg.get("game_date", "")) == prev_dates[-1]),
                    None)
                if prev_game and prev_game.get("home") and g.get("home"):
                    c1 = coords.get(prev_game["home"], (None, None))
                    c2 = coords.get(g["home"], (None, None))
                    if c1[0] is not None and c2[0] is not None:
                        feat["travel_km"] = round(
                            haversine_km(c1[0], c1[1], c2[0], c2[1]), 1)
            prev_dates.append(d)
        out.append(feat)
    return out
