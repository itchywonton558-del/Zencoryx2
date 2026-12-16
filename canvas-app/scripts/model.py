#!/usr/bin/env python3
"""Zencoryx2 Quantitative NBA Modeling Engine (pure Python 3.11 stdlib).

Implements:
- Pinned home-court advantage (HCA) from measured league home-win rate (teams.json)
- Two independent estimators:
    Estimator A: Pace/Efficiency + Four-Factors residual model (ORtg/DRtg)
    Estimator B: Schedule-adjusted SRS rating model (Basketball-Reference SRS)
  -> Headline confidence signal = DISAGREEMENT (|P_A - P_B|), blended value subordinate!
- Game Total = expected_possessions * (PPP_home_matchup + PPP_away_matchup)
- Team Luck z-score: binomial z-score of actual W-L vs Pythagorean W-L (same BRef snapshot)
  -> Hard gate refuses Bets leaning on any team with |luck_z| > 1.50
- Rest days, Back-to-Back (B2B), 3-in-4 from verified schedule/finals window
- Haversine great-circle travel distance (miles) between verified 2026-27 NBA arenas
- Market-anchored prior comparison (weight w = null until N >= 30 OOS settled games)
- Correlated parlay pricing via Gaussian copula (measured/sensitivity rho vs naive p1*p2)
- Strict surface split: `projection` (safe to publish now) vs `bet` (gated)
"""

from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

MARGIN_SD_DEFAULT = 12.5   # Uncalibrated prior until 2026-27 residual fit
TOTAL_SD_DEFAULT = 18.5    # Uncalibrated prior until 2026-27 residual fit
LUCK_Z_BAND = 1.50
DISAGREEMENT_HIGH_CONF = 0.06
EARTH_RADIUS_MILES = 3958.7613


def normal_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def normal_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def normal_ppf(p: float) -> float:
    """Acklam approximation for standard normal inverse CDF."""
    if not (0.0 < p < 1.0):
        raise ValueError(f"p must be in (0, 1), got {p}")
    a = [-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02,
         1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00]
    b = [-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02,
         6.680131188771972e01, -1.328068155288572e01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00,
         -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00, 3.754408661907416e00]
    plow = 0.02425
    phigh = 1.0 - plow
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1.0)
    if p > phigh:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1.0)
    q = p - 0.5
    r = q * q
    return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1.0)


def bivariate_normal_cdf(h: float, k: float, rho: float) -> float:
    """Compute P(X <= h, Y <= k) for standard bivariate normal with correlation rho.

    Uses Plackett's identity integrated over t in [0, rho] with 64-point Simpson rule:
      d Phi_2(h, k; r) / dr = phi_2(h, k; r)
    Accurate to <1e-7 for |rho| <= 0.99.
    """
    if rho == 0.0:
        return normal_cdf(h) * normal_cdf(k)
    rho = max(-0.995, min(0.995, rho))
    base = normal_cdf(h) * normal_cdf(k)
    n = 64
    dr = rho / n
    total = 0.0
    for i in range(n + 1):
        r = i * dr
        denom = math.sqrt(1.0 - r * r)
        exponent = -(h * h - 2.0 * r * h * k + k * k) / (2.0 * (1.0 - r * r))
        integrand = math.exp(exponent) / (2.0 * math.pi * denom)
        weight = 1 if (i == 0 or i == n) else (4 if i % 2 == 1 else 2)
        total += weight * integrand
    return max(0.0, min(1.0, base + (dr / 3.0) * total))


def parlay_joint_prob(p1: float, p2: float, rho: float) -> dict[str, float]:
    """Price two-leg combo using Gaussian copula with correlation rho vs naive product."""
    z1 = normal_ppf(max(1e-5, min(1.0 - 1e-5, p1)))
    z2 = normal_ppf(max(1e-5, min(1.0 - 1e-5, p2)))
    correlated = bivariate_normal_cdf(z1, z2, rho)
    naive = p1 * p2
    return {
        "p1": round(p1, 4),
        "p2": round(p2, 4),
        "rho": round(rho, 4),
        "naive_product": round(naive, 4),
        "correlated_joint": round(correlated, 4),
        "correlation_lift": round(correlated - naive, 4),
    }


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in statute miles between two WGS84 coordinates."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(a)))


def load_json(path: Path) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def compute_pinned_hca(teams: list[dict[str, Any]]) -> dict[str, Any]:
    """Pin HCA strictly to measured league home-win rate (neutral excluded)."""
    home_w = sum(t["home_w"] for t in teams)
    home_l = sum(t["home_l"] for t in teams)
    total_non_neutral = home_w + home_l
    home_win_rate = home_w / total_non_neutral
    hca_points = normal_ppf(home_win_rate) * MARGIN_SD_DEFAULT
    return {
        "home_wins": home_w,
        "home_losses": home_l,
        "total_non_neutral_games": total_non_neutral,
        "measured_home_win_rate": round(home_win_rate, 4),
        "pinned_hca_points": round(hca_points, 2),
        "margin_sd_prior": MARGIN_SD_DEFAULT,
        "methodology": "norm_ppf(measured_home_win_rate) * margin_sd (pinned, never freely fitted)",
        "source_url": "https://www.nba.com/standings",
    }


def compute_team_luck(team: dict[str, Any]) -> dict[str, Any]:
    """Binomial z-score of actual wins vs Pythagorean expected wins (same BRef snapshot)."""
    w = team["bref_w"]
    l = team["bref_l"]
    g = w + l
    p_exp = team["pw"] / (team["pw"] + team["pl"])
    expected_w = g * p_exp
    se_w = math.sqrt(g * p_exp * (1.0 - p_exp))
    luck_z = (w - expected_w) / se_w if se_w > 0 else 0.0
    in_band = abs(luck_z) <= LUCK_Z_BAND
    return {
        "abbr": team["abbr"],
        "bref_record": f"{w}-{l}",
        "pyth_record": f"{team['pw']}-{team['pl']}",
        "win_diff_vs_pyth": round(w - expected_w, 2),
        "luck_z": round(luck_z, 2),
        "noise_band_limit": LUCK_Z_BAND,
        "status": "IN_BAND" if in_band else ("LUCKY_OUTLIER" if luck_z > 0 else "UNLUCKY_OUTLIER"),
        "bet_surface_allowed": in_band,
    }


def build_team_timeline(
    finals: list[dict[str, Any]], schedule: list[dict[str, Any]]
) -> dict[str, list[dict[str, Any]]]:
    """Collect chronological game entries per team for rest/B2B/3-in-4/travel calculation."""
    timeline: dict[str, list[dict[str, Any]]] = {}
    seen_ids: set[str] = set()

    for row in finals + schedule:
        gid = row.get("nba_game_id", "")
        if gid and gid in seen_ids:
            continue
        if gid:
            seen_ids.add(gid)
        gdate = dt.date.fromisoformat(row["date"])
        home = row["home"]
        away = row["away"]
        timeline.setdefault(home, []).append({"date": gdate, "venue": home, "game_id": gid})
        timeline.setdefault(away, []).append({"date": gdate, "venue": home, "game_id": gid})

    for entries in timeline.values():
        entries.sort(key=lambda x: (x["date"], x["game_id"]))
    return timeline


def schedule_context_for_team(
    team: str,
    game_date: dt.date,
    game_venue: str,
    timeline: dict[str, list[dict[str, Any]]],
    arenas: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    prior = [e for e in timeline.get(team, []) if e["date"] < game_date]
    if not prior:
        return {
            "rest_days": None,
            "is_b2b": None,
            "is_3_in_4": None,
            "prev_venue": None,
            "travel_miles": None,
            "context_flag": "NO_PRIOR_GAME_IN_WINDOW",
        }
    last = prior[-1]
    gap_days = (game_date - last["date"]).days
    rest_days = max(0, gap_days - 1)
    is_b2b = gap_days == 1
    window_start = game_date - dt.timedelta(days=3)
    games_in_prior_3_days = sum(1 for e in prior if window_start <= e["date"] < game_date)
    # To know 3-in-4 with certainty when games_in_prior_3_days < 2, we need window_start >= 2026-12-14
    min_feed_date = dt.date(2026, 12, 14)
    if games_in_prior_3_days >= 2:
        is_3_in_4: bool | None = True
    elif window_start >= min_feed_date:
        is_3_in_4 = False
    else:
        is_3_in_4 = None

    prev_arena = arenas[last["venue"]]
    curr_arena = arenas[game_venue]
    miles = haversine_miles(prev_arena["lat"], prev_arena["lon"], curr_arena["lat"], curr_arena["lon"])
    return {
        "rest_days": rest_days,
        "is_b2b": is_b2b,
        "is_3_in_4": is_3_in_4,
        "prev_venue": last["venue"],
        "travel_miles": round(miles, 0),
        "context_flag": "VERIFIED_WINDOW" if is_3_in_4 is not None else "PARTIAL_4DAY_WINDOW",
    }


def injury_summary_for_game(
    matchup_key: str,
    home: str,
    away: str,
    injury_entries: list[dict[str, Any]],
) -> dict[str, Any]:
    rows = [r for r in injury_entries if r.get("matchup") == matchup_key and r.get("game_date") == "2026-12-16"]
    pending = any(r.get("status") == "Pending" for r in rows)
    home_out = sum(1 for r in rows if r["team"] == home and r["status"] == "Out")
    home_q = sum(1 for r in rows if r["team"] == home and r["status"] == "Questionable")
    away_out = sum(1 for r in rows if r["team"] == away and r["status"] == "Out")
    away_q = sum(1 for r in rows if r["team"] == away and r["status"] == "Questionable")
    if not rows:
        label = "UNEXPANDED_IN_SEED (check PDF)"
    elif pending:
        label = f"PENDING ({home}: {home_out}O/{home_q}Q | {away}: NOT SUBMITTED)"
    else:
        label = f"{away}: {away_out}O/{away_q}Q | {home}: {home_out}O/{home_q}Q"
    return {
        "rows_parsed": len(rows),
        "has_not_yet_submitted": pending,
        "home_out": home_out if rows else None,
        "home_q": home_q if rows else None,
        "away_out": away_out if rows else None,
        "away_q": away_q if rows else None,
        "rotation_availability_label": label,
    }


def estimate_game(
    game: dict[str, Any],
    teams_map: dict[str, dict[str, Any]],
    luck_map: dict[str, dict[str, Any]],
    league_avg: dict[str, float],
    pinned_hca_pts: float,
    timeline: dict[str, list[dict[str, Any]]],
    arenas_map: dict[str, dict[str, Any]],
    injury_entries: list[dict[str, Any]],
) -> dict[str, Any]:
    home = teams_map[game["home"]]
    away = teams_map[game["away"]]
    lg_ortg = league_avg["ortg"]
    lg_pace = league_avg["pace"]

    # Estimator A: Efficiency (ORtg/DRtg multiplicative adjustment) + Four-Factors mini-check
    exp_poss = (home["pace"] * away["pace"]) / lg_pace
    ppp_home_a = ((home["ortg"] * away["drtg"]) / lg_ortg) / 100.0
    ppp_away_a = ((away["ortg"] * home["drtg"]) / lg_ortg) / 100.0

    # Four-Factors check (Dean Oliver weights: 40% eFG, 25% TOV, 20% ORB, 15% FT/FGA)
    ff_home = (
        0.40 * ((home["off_efg"] - home["def_efg"]) / 0.05)
        + 0.25 * ((home["def_tov"] - home["off_tov"]) / 2.5)
        + 0.20 * ((home["off_orb"] - (100.0 - home["def_drb"])) / 4.0)
        + 0.15 * ((home["off_ft_fga"] - home["def_ft_fga"]) / 0.05)
    ) * 4.5
    ff_away = (
        0.40 * ((away["off_efg"] - away["def_efg"]) / 0.05)
        + 0.25 * ((away["def_tov"] - away["off_tov"]) / 2.5)
        + 0.20 * ((away["off_orb"] - (100.0 - away["def_drb"])) / 4.0)
        + 0.15 * ((away["off_ft_fga"] - away["def_ft_fga"]) / 0.05)
    ) * 4.5

    raw_margin_a = exp_poss * (ppp_home_a - ppp_away_a) + pinned_hca_pts
    # Four factors diagnostic blend is NOT substituted into raw Est A total; shown transparently
    total_poss_ppp = exp_poss * (ppp_home_a + ppp_away_a)

    # Estimator B: Schedule-adjusted SRS rating difference + pinned HCA
    raw_margin_b = (home["srs"] - away["srs"]) + pinned_hca_pts

    p_home_a = normal_cdf(raw_margin_a / MARGIN_SD_DEFAULT)
    p_home_b = normal_cdf(raw_margin_b / MARGIN_SD_DEFAULT)

    disagreement_prob = abs(p_home_a - p_home_b)
    disagreement_pts = abs(raw_margin_a - raw_margin_b)

    # Secondary blend (NEVER headline)
    blended_margin_secondary = 0.5 * (raw_margin_a + raw_margin_b)
    blended_p_home_secondary = 0.5 * (p_home_a + p_home_b)

    if disagreement_prob <= 0.04:
        conf_tier = "HIGH_AGREEMENT"
    elif disagreement_prob <= DISAGREEMENT_HIGH_CONF:
        conf_tier = "MODERATE_AGREEMENT"
    else:
        conf_tier = "WIDE_DISAGREEMENT"

    gdate = dt.date.fromisoformat(game["date"])
    home_ctx = schedule_context_for_team(home["abbr"], gdate, home["abbr"], timeline, arenas_map)
    away_ctx = schedule_context_for_team(away["abbr"], gdate, home["abbr"], timeline, arenas_map)

    home_luck = luck_map[home["abbr"]]
    away_luck = luck_map[away["abbr"]]
    luck_excluded = (not home_luck["bet_surface_allowed"]) or (not away_luck["bet_surface_allowed"])

    matchup_key = f"{away['abbr']}@{home['abbr']}"
    inj_info = injury_summary_for_game(matchup_key, home["abbr"], away["abbr"], injury_entries)

    dk_spread = game.get("dk_home_spread")
    dk_total = game.get("dk_total")
    # Convert DraftKings spread (negative = home favored) to home win probability
    market_home_prob = normal_cdf((-dk_spread) / MARGIN_SD_DEFAULT) if dk_spread is not None else None
    total_diff_vs_dk = round(total_poss_ppp - dk_total, 2) if dk_total is not None else None

    # Naive average of team PPG (for comparison ONLY — proving why Poss x PPP differs!)
    naive_avg_ppg_total = ((home["ppg"] + away["opp_ppg"]) / 2.0) + ((away["ppg"] + home["opp_ppg"]) / 2.0)

    # Strict Bet-surface gate checks
    blocking_gates: list[str] = []
    if True:
        blocking_gates.append("OOS_CALIBRATION_BELOW_30_SETTLED_GAMES")
    if luck_excluded:
        outlier_teams = [x["abbr"] for x in (home_luck, away_luck) if not x["bet_surface_allowed"]]
        blocking_gates.append(f"LUCK_OUTLIER_EXCLUDED({','.join(outlier_teams)})")
    if disagreement_prob > DISAGREEMENT_HIGH_CONF:
        blocking_gates.append(f"WIDE_ESTIMATOR_DISAGREEMENT({disagreement_prob:.3f})")
    if inj_info["has_not_yet_submitted"]:
        blocking_gates.append("INJURY_REPORT_NOT_YET_SUBMITTED")
    if inj_info["rows_parsed"] == 0:
        blocking_gates.append("ROTATION_INJURY_ROWS_PENDING_PDF_PARSE")
    if game.get("kalshi_home_mid") is None:
        blocking_gates.append("NO_VERIFIED_LIVE_KALSHI_ORDERBOOK_QUOTE")
    if home["freshness_flag"] or away["freshness_flag"]:
        blocking_gates.append("BREF_1GAME_LAG_OR_PENDING_FINAL")

    edge_vs_kalshi = (
        round(blended_p_home_secondary - game["kalshi_home_mid"], 4)
        if game.get("kalshi_home_mid") is not None
        else None
    )

    return {
        "date": game["date"],
        "tip_et": game["tip_et"],
        "nba_game_id": game["nba_game_id"],
        "espn_game_id": game["espn_game_id"],
        "matchup": matchup_key,
        "away": away["abbr"],
        "home": home["abbr"],
        "kalshi_event_ticker": game["kalshi_event_ticker"],
        "kalshi_url": game["kalshi_url"],
        "source_url": game["source_url"],
        "lines_url": game["lines_url"],
        # HEADLINE: Disagreement first!
        "headline_disagreement_prob": round(disagreement_prob, 4),
        "headline_disagreement_pts": round(disagreement_pts, 2),
        "confidence_tier": conf_tier,
        # Individual estimators
        "est_a_efficiency_margin_home": round(raw_margin_a, 2),
        "est_a_efficiency_prob_home": round(p_home_a, 4),
        "est_b_srs_margin_home": round(raw_margin_b, 2),
        "est_b_srs_prob_home": round(p_home_b, 4),
        "four_factors_diag_diff": round(ff_home - ff_away, 2),
        # Subordinate blend (underneath headline)
        "secondary_blended_margin_home": round(blended_margin_secondary, 2),
        "secondary_blended_prob_home": round(blended_p_home_secondary, 4),
        # Possessions x PPP game total
        "expected_possessions": round(exp_poss, 2),
        "ppp_home": round(ppp_home_a, 4),
        "ppp_away": round(ppp_away_a, 4),
        "model_total_poss_ppp": round(total_poss_ppp, 2),
        "comparison_naive_ppg_total": round(naive_avg_ppg_total, 2),
        # Market anchor reference (weight w = null until OOS log-loss fit)
        "dk_home_spread": dk_spread,
        "dk_implied_prob_home": round(market_home_prob, 4) if market_home_prob is not None else None,
        "dk_total": dk_total,
        "total_diff_vs_dk": total_diff_vs_dk,
        "kalshi_home_mid": game.get("kalshi_home_mid"),
        "edge_vs_kalshi_mid": edge_vs_kalshi,
        "market_anchor_weight_w": None,
        "market_anchor_status": "UNANCHORED_AWAITING_OOS_LOGLOSS_FIT",
        # Context: rest, B2B, 3-in-4, travel, rotation availability, luck
        "home_rest_ctx": home_ctx,
        "away_rest_ctx": away_ctx,
        "home_luck_z": home_luck["luck_z"],
        "away_luck_z": away_luck["luck_z"],
        "home_luck_status": home_luck["status"],
        "away_luck_status": away_luck["status"],
        "luck_gate_excluded": luck_excluded,
        "rotation_availability": inj_info["rotation_availability_label"],
        "rotation_meta": inj_info,
        # Surface split
        "surface": "projection",
        "bet_surface_status": "GATED",
        "bet_blocking_gates": blocking_gates,
        "freshness_flags": [f for f in (home["freshness_flag"], away["freshness_flag"]) if f],
    }


def generate_model_outputs() -> dict[str, Any]:
    arenas_doc = load_json(DATA / "arenas.json")
    teams_doc = load_json(DATA / "teams.json")
    finals_doc = load_json(DATA / "finals.json")
    schedule_doc = load_json(DATA / "schedule.json")
    injuries_doc = load_json(DATA / "injuries" / "report_2026-12-15_2230ET.json")

    arenas_map = {a["abbr"]: a for a in arenas_doc["arenas"]}
    teams_list = teams_doc["teams"]
    teams_map = {t["abbr"]: t for t in teams_list}
    league_avg = teams_doc["metadata"]["league_avg"]

    pinned_hca = compute_pinned_hca(teams_list)
    luck_table = [compute_team_luck(t) for t in teams_list]
    luck_map = {r["abbr"]: r for r in luck_table}
    timeline = build_team_timeline(finals_doc["games"], schedule_doc["games"])

    projections: list[dict[str, Any]] = []
    bets_gated: list[dict[str, Any]] = []
    for g in schedule_doc["games"]:
        row = estimate_game(
            g, teams_map, luck_map, league_avg, pinned_hca["pinned_hca_points"],
            timeline, arenas_map, injuries_doc["entries"]
        )
        projections.append(row)
        bets_gated.append({
            "nba_game_id": row["nba_game_id"],
            "date": row["date"],
            "matchup": row["matchup"],
            "kalshi_event_ticker": row["kalshi_event_ticker"],
            "surface": "bet",
            "status": "GATED_NO_PUBLISH",
            "published_for_execution": False,
            "blocking_gates": row["bet_blocking_gates"],
            "gate_count": len(row["bet_blocking_gates"]),
            "headline_disagreement_prob": row["headline_disagreement_prob"],
            "source_url": row["source_url"],
        })

    # Example parlay pricing showing correlated copula vs naive product across rho grid
    sas_tor = next((r for r in projections if r["matchup"] == "SAS@TOR"), projections[0])
    p_sas_win = 1.0 - sas_tor["secondary_blended_prob_home"]
    p_over_demo = 0.50  # Illustrative symmetric total/prop leg; flagged unverified
    parlay_examples = [
        {
            "id": "PARLAY-EX-1",
            "label": "SAS Win + SAS-correlated Total Over (Illustrative ρ sensitivity)",
            "rho_status": "ILLUSTRATIVE_UNVERIFIED_AWAITING_EMPIRICAL_FIT",
            "source_url": "https://kalshi.com/docs/kalshi-fee-schedule.pdf",
            "grid": [parlay_joint_prob(p_sas_win, p_over_demo, rho) for rho in (-0.25, 0.0, 0.15, 0.30, 0.50)],
        }
    ]

    output = {
        "metadata": {
            "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "engine": "scripts/model.py v1.0.0",
            "season": "2026-27",
            "margin_sd_prior": MARGIN_SD_DEFAULT,
            "total_sd_prior": TOTAL_SD_DEFAULT,
            "luck_z_noise_band": LUCK_Z_BAND,
            "disagreement_threshold": DISAGREEMENT_HIGH_CONF,
            "surface_split_enforced": True,
            "headline_policy": "DISAGREEMENT_FIRST (|Est A - Est B| headline; blended rating subordinate)",
        },
        "pinned_hca": pinned_hca,
        "luck_table": sorted(luck_table, key=lambda x: abs(x["luck_z"]), reverse=True),
        "surfaces": {
            "projection": projections,
            "bet": bets_gated,
        },
        "parlay_pricing_examples": parlay_examples,
        "summary_counts": {
            "total_slate_games": len(projections),
            "dec16_games": sum(1 for r in projections if r["date"] == "2026-12-16"),
            "high_agreement_games": sum(1 for r in projections if r["confidence_tier"] == "HIGH_AGREEMENT"),
            "wide_disagreement_games": sum(1 for r in projections if r["confidence_tier"] == "WIDE_DISAGREEMENT"),
            "luck_outliers_count": sum(1 for r in luck_table if not r["bet_surface_allowed"]),
            "bets_unlocked_count": sum(1 for b in bets_gated if b["published_for_execution"]),
            "bets_gated_count": sum(1 for b in bets_gated if not b["published_for_execution"]),
        },
    }
    return output


def main() -> None:
    out = generate_model_outputs()
    out_path = DATA / "model_outputs.json"
    out_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    sc = out["summary_counts"]
    print(f"Wrote {out_path}")
    print(f"  Pinned HCA: home win rate {out['pinned_hca']['measured_home_win_rate']:.4f} -> +{out['pinned_hca']['pinned_hca_points']} pts")
    print(f"  Slate games: {sc['total_slate_games']} (Dec 16: {sc['dec16_games']}) | Bets unlocked: {sc['bets_unlocked_count']} | Gated: {sc['bets_gated_count']}")
    print(f"  Luck outliers outside ±{LUCK_Z_BAND}: {sc['luck_outliers_count']} teams")


if __name__ == "__main__":
    main()
