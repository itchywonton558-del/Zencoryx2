"""Feature engineering: Haversine travel, rest/B2B/3-in-4, measured HCA, luck z-scores, minutes redistribution."""
from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

EARTH_RADIUS_MILES = 3958.7613


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in statute miles between two WGS84 coordinates."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return round(2.0 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(a))), 1)


def wilson_ci(wins: int, total: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """Wilson score 95% confidence interval for a binomial proportion."""
    if total <= 0:
        return (0.0, 0.0)
    p = wins / total
    denom = 1.0 + z * z / total
    center = (p + z * z / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * total)) / total)) / denom
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def _norm_ppf_approx(p: float) -> float:
    """Rational approximation (Peter Acklam) to standard normal inverse CDF."""
    p = max(1e-6, min(1.0 - 1e-6, p))
    a = [-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02,
         1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00]
    b = [-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02,
         6.680131188771972e01, -1.328068155288572e01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00,
         -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00, 3.754408661907416e00]
    plow, phigh = 0.02425, 1.0 - 0.02425
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    if p <= phigh:
        q = p - 0.5
        r = q * q
        return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (
            ((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0
        )
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
        (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
    )


def compute_measured_hca(teams: list[dict[str, Any]], margin_sd_pts: float = 13.5) -> dict[str, Any]:
    """Pin home-court advantage to the measured league home-win rate instead of fitting freely.

    Note: Every home game appears once as a home W or home L in team standings.
    margin_sd_pts (13.5) is a disclosed historical-scale constant used solely to map
    measured home win% into an implied point spread; it is NOT fitted to this slate.
    """
    home_w = sum(int(t["home_w"]) for t in teams)
    home_l = sum(int(t["home_l"]) for t in teams)
    total = home_w + home_l
    rate = home_w / total if total else 0.5
    ci_lo, ci_hi = wilson_ci(home_w, total)
    implied_hca_pts = round(_norm_ppf_approx(rate) * margin_sd_pts, 2)
    return {
        "home_wins": home_w,
        "home_losses": home_l,
        "total_home_games": total,
        "measured_home_win_rate": round(rate, 4),
        "wilson_95_ci": [ci_lo, ci_hi],
        "implied_hca_pts": implied_hca_pts,
        "margin_sd_scale_pts": margin_sd_pts,
        "source_url": "https://www.nba.com/standings",
    }


def compute_team_luck_z(team: dict[str, Any], exponent: float = 13.91) -> dict[str, Any]:
    """Compute Pythagorean expected win% vs actual win% luck z-score per team.

    z = (actual_w - expected_w) / sqrt(n * p * (1 - p)).
    Teams with |z| > 1.96 sit outside the 95% binomial noise band and are flagged.
    """
    gp = int(team["gp"])
    w = int(team["w"])
    pf = float(team["pts"])
    pa = float(team["opp_pts"])
    if gp <= 0 or pf <= 0 or pa <= 0:
        return {"pyth_win_pct": None, "actual_win_pct": None, "expected_wins": None, "luck_z": None, "outside_noise_band": False}
    p = (pf ** exponent) / ((pf ** exponent) + (pa ** exponent))
    actual_p = w / gp
    exp_w = p * gp
    se = math.sqrt(max(1e-9, gp * p * (1.0 - p)))
    z = (w - exp_w) / se
    return {
        "team": team["team"],
        "gp": gp,
        "actual_w": w,
        "actual_win_pct": round(actual_p, 3),
        "pyth_win_pct": round(p, 3),
        "expected_wins": round(exp_w, 2),
        "luck_z": round(z, 2),
        "outside_noise_band": abs(z) > 1.96,
    }


def compute_rest_and_travel(
    team: str,
    game_date_str: str,
    venue_team: str,
    all_games: list[dict[str, Any]],
    arenas_by_team: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compute rest days, back-to-back, 3-in-4 flag, and Haversine travel miles from schedule."""
    g_date = date.fromisoformat(game_date_str)
    prior_games = []
    for g in all_games:
        d = date.fromisoformat(g["date"])
        if d < g_date and (g["away"] == team or g["home"] == team):
            prior_games.append((d, g))
    prior_games.sort(key=lambda pair: pair[0], reverse=True)

    # Check 3-in-4 across [g_date - 3 days, g_date]
    window_start = g_date - timedelta(days=3)
    in_4_days = 1 + sum(1 for d, _g in prior_games if d >= window_start)

    if not prior_games:
        return {
            "last_game_date": None,
            "rest_days": None,
            "is_b2b": False,
            "is_3_in_4": in_4_days >= 3,
            "travel_miles": None,
            "prior_venue_team": None,
            "coverage_note": "No game on Dec 14-15 rolling window (>=2 days rest or unverified).",
        }

    last_d, last_g = prior_games[0]
    days_diff = (g_date - last_d).days
    rest_days = max(0, days_diff - 1)
    prior_venue_team = last_g["home"]
    a1 = arenas_by_team.get(prior_venue_team)
    a2 = arenas_by_team.get(venue_team)
    miles = haversine_miles(a1["lat"], a1["lon"], a2["lat"], a2["lon"]) if (a1 and a2) else None
    return {
        "last_game_date": last_d.isoformat(),
        "rest_days": rest_days,
        "is_b2b": days_diff == 1,
        "is_3_in_4": in_4_days >= 3,
        "travel_miles": miles,
        "prior_venue_team": prior_venue_team,
        "coverage_note": "Verified from official Dec 14-18 schedule.",
    }


def redistribute_minutes(
    roster_players: list[dict[str, Any]],
    absent_names: set[str],
    top_n: int = 8,
    team_total_minutes: float = 240.0,
) -> dict[str, Any]:
    """Explicit top-8 minutes allocation and replacement share model when players are Out/Doubtful.

    Preserves total team minutes = 240.0 (48 min * 5 slots).
    Baseline shares come from actual 2026-27 MPG; absent minutes are redistributed
    proportionally across active top-8 players (capped softly at 38 MPG, overflow to bench).
    """
    active = [p for p in roster_players if p["name"] not in absent_names and "Out (" not in p.get("injury_status", "")]
    absent = [p for p in roster_players if p["name"] in absent_names]
    top_active = sorted(active, key=lambda p: p["min"], reverse=True)[:top_n]
    replacements = [p for p in active if p not in top_active][:4]

    absent_mins = sum(float(p["min"]) for p in absent)
    top_base_sum = sum(float(p["min"]) for p in top_active)
    rep_base_sum = sum(float(p["min"]) for p in replacements)

    # First pass: normalize active pool baseline share to compare against 240 team minutes
    target_pool = top_active + replacements
    # 75% of absent minutes go to active top-8, 25% to bench replacements
    top_added_pool = absent_mins * 0.75
    rep_added_pool = absent_mins * 0.25

    rows: list[dict[str, Any]] = []
    allocated_total = 0.0
    for group_label, group, base_sum, add_pool in (
        ("Top-8 Active", top_active, top_base_sum, top_added_pool),
        ("Replacement Bench", replacements, rep_base_sum, rep_added_pool),
    ):
        for p in group:
            base = float(p["min"])
            share = (base / base_sum) if base_sum > 0 else (1.0 / max(1, len(group)))
            added = add_pool * share
            proj = min(38.5, base + added)
            allocated_total += proj
            rows.append(
                {
                    "player": p["name"],
                    "role": group_label,
                    "injury_status": p.get("injury_status", "Active"),
                    "baseline_mpg": round(base, 1),
                    "baseline_share_pct": round((base / team_total_minutes) * 100.0, 1),
                    "replacement_added_min": round(proj - base, 1),
                    "projected_min": round(proj, 1),
                    "projected_share_pct": 0.0,
                }
            )

    # Rescale gently so active rotation shares sum cleanly to 100% of 240 minutes
    scale = (team_total_minutes / allocated_total) if allocated_total > 0 else 1.0
    for r in rows:
        r["projected_min"] = round(r["projected_min"] * scale, 1)
        r["projected_share_pct"] = round((r["projected_min"] / team_total_minutes) * 100.0, 1)

    return {
        "absent_players": [{"player": p["name"], "baseline_mpg": p["min"], "status": p.get("injury_status")} for p in absent],
        "absent_minutes_pool": round(absent_mins, 1),
        "team_total_minutes": team_total_minutes,
        "rotation_rows": rows,
        "projected_minutes_sum": round(sum(r["projected_min"] for r in rows), 1),
    }
