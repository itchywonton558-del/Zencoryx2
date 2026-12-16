"""Independent NBA projection estimators, pinned HCA, market anchor, minutes redistribution, and parlay rho pricer."""
from __future__ import annotations

import math
from typing import Any


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_ppf(p: float) -> float:
    """Acklam inverse standard normal CDF approximation (error < 1.15e-9)."""
    if not (0.0 < p < 1.0):
        raise ValueError(f"Probability must be in (0, 1), got {p}")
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
        return (((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / ((((d[0]*q + d[1])*q + d[2])*q + d[3])*q + 1.0)
    if p <= phigh:
        q = p - 0.5
        r = q * q
        return (((((a[0]*r + a[1])*r + a[2])*r + a[3])*r + a[4])*r + a[5])*q / (((((b[0]*r + b[1])*r + b[2])*r + b[3])*r + b[4])*r + 1.0)
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / ((((d[0]*q + d[1])*q + d[2])*q + d[3])*q + 1.0)


def bivariate_normal_cdf(a: float, b: float, rho: float, steps: int = 200) -> float:
    """Exact Plackett-identity integral for Phi_2(a, b; rho) using theta = arcsin(rho) substitution."""
    if not (-1.0 <= rho <= 1.0):
        raise ValueError(f"rho must be in [-1, 1], got {rho}")
    if rho == 0.0:
        return norm_cdf(a) * norm_cdf(b)
    if rho == 1.0:
        return norm_cdf(min(a, b))
    if rho == -1.0:
        return max(0.0, norm_cdf(a) + norm_cdf(b) - 1.0)
    theta_max = math.asin(max(-0.999999, min(0.999999, rho)))
    n = steps if steps % 2 == 0 else steps + 1
    h = theta_max / n
    total = 0.0
    for i in range(n + 1):
        theta = i * h
        cos_t = math.cos(theta)
        denom = max(2.0 * cos_t * cos_t, 1e-12)
        val = math.exp(-(a * a - 2.0 * math.sin(theta) * a * b + b * b) / denom)
        weight = 1.0 if i in (0, n) else (4.0 if i % 2 == 1 else 2.0)
        total += weight * val
    integral = (h / 3.0) * total / (2.0 * math.pi)
    return max(0.0, min(1.0, norm_cdf(a) * norm_cdf(b) + integral))


def measure_pinned_hca(standings_teams: list[dict[str, Any]], margin_sd_pts: float = 13.0) -> dict[str, Any]:
    """Pin home-court advantage directly to measured home win rate (never freely fitted)."""
    home_w = sum(t["home_w"] for t in standings_teams)
    home_l = sum(t["home_l"] for t in standings_teams)
    total_home = home_w + home_l
    if total_home <= 0:
        raise ValueError("No home games found in standings")
    home_win_rate = home_w / total_home
    # Convert measured win rate to implied margin via Phi^-1(p) * margin_sd_pts (transparent fixed scaling).
    hca_pts_implied = norm_ppf(home_win_rate) * margin_sd_pts
    return {
        "home_wins": home_w,
        "home_losses": home_l,
        "total_non_neutral_games": total_home,
        "measured_home_win_rate": round(home_win_rate, 4),
        "margin_sd_assumption_pts": margin_sd_pts,
        "pinned_hca_pts": round(hca_pts_implied, 3),
        "method": "Pinned directly to measured 2026-27 league home win rate; converted to points via Phi^-1(p) * margin_sd (13.0 pts) without free-parameter fitting.",
    }


def compute_league_baselines(
    trad_teams: list[dict[str, Any]],
    opp_teams: list[dict[str, Any]],
    adv_teams: list[dict[str, Any]],
) -> dict[str, float]:
    """Game-weighted 2026-27 league averages."""
    total_gp = sum(t["gp"] for t in adv_teams)
    total_poss = sum(t["poss"] for t in adv_teams)
    league_pace = sum(t["pace"] * t["gp"] for t in adv_teams) / total_gp
    league_ortg = sum(t["off_rtg"] * t["poss"] for t in adv_teams) / total_poss
    league_drtg = sum(t["def_rtg"] * t["poss"] for t in adv_teams) / total_poss
    league_pts = sum(t["pts"] * t["gp"] for t in trad_teams) / total_gp
    league_opp_pts = sum(t["opp_pts"] * t["gp"] for t in opp_teams) / total_gp
    return {
        "league_pace": round(league_pace, 3),
        "league_ortg": round(league_ortg, 3),
        "league_drtg": round(league_drtg, 3),
        "league_ppp": round(league_ortg / 100.0, 5),
        "league_pts_per_game": round(league_pts, 3),
        "league_opp_pts_per_game": round(league_opp_pts, 3),
        "total_team_games": total_gp,
        "total_team_possessions": total_poss,
    }


def estimator_a_possessions_ppp(
    home_adv: dict[str, Any],
    away_adv: dict[str, Any],
    league_pace: float,
    league_ortg: float,
    pinned_hca_pts: float,
) -> dict[str, float]:
    """Estimator A: totals modeled strictly as projected_possessions * (home_ppp + away_ppp)."""
    proj_poss = (home_adv["pace"] * away_adv["pace"]) / league_pace
    home_ppp = ((home_adv["off_rtg"] * away_adv["def_rtg"]) / league_ortg) / 100.0
    away_ppp = ((away_adv["off_rtg"] * home_adv["def_rtg"]) / league_ortg) / 100.0
    home_pts = proj_poss * home_ppp + pinned_hca_pts / 2.0
    away_pts = proj_poss * away_ppp - pinned_hca_pts / 2.0
    return {
        "name": "Estimator A (Possessions × PPP Ratings)",
        "projected_possessions": round(proj_poss, 2),
        "home_ppp": round(home_ppp, 4),
        "away_ppp": round(away_ppp, 4),
        "home_pts": round(home_pts, 2),
        "away_pts": round(away_pts, 2),
        "total": round(home_pts + away_pts, 2),
        "home_margin": round(home_pts - away_pts, 2),
        "home_win_prob": round(norm_cdf((home_pts - away_pts) / 13.0), 4),
    }


def estimator_b_eb_boxscore(
    home_trad: dict[str, Any],
    home_opp: dict[str, Any],
    away_trad: dict[str, Any],
    away_opp: dict[str, Any],
    league_pts: float,
    pinned_hca_pts: float,
    shrinkage: float = 0.15,
) -> dict[str, float]:
    """Estimator B: independent Empirical-Bayes shrunk traditional/opponent box-score estimator."""
    keep = 1.0 - shrinkage
    h_off = keep * home_trad["pts"] + shrinkage * league_pts
    h_def = keep * home_opp["opp_pts"] + shrinkage * league_pts
    a_off = keep * away_trad["pts"] + shrinkage * league_pts
    a_def = keep * away_opp["opp_pts"] + shrinkage * league_pts
    home_pts = (h_off * a_def) / league_pts + pinned_hca_pts / 2.0
    away_pts = (a_off * h_def) / league_pts - pinned_hca_pts / 2.0
    return {
        "name": "Estimator B (EB-Shrunk Traditional/Opponent)",
        "shrinkage_weight": shrinkage,
        "home_pts": round(home_pts, 2),
        "away_pts": round(away_pts, 2),
        "total": round(home_pts + away_pts, 2),
        "home_margin": round(home_pts - away_pts, 2),
        "home_win_prob": round(norm_cdf((home_pts - away_pts) / 13.0), 4),
    }


def combine_estimators(est_a: dict[str, Any], est_b: dict[str, Any]) -> dict[str, Any]:
    """Disagreement is the HEADLINE primary confidence signal; equal-weight blend sits underneath."""
    disagree_margin = round(abs(est_a["home_margin"] - est_b["home_margin"]), 2)
    disagree_total = round(abs(est_a["total"] - est_b["total"]), 2)
    disagree_prob = round(abs(est_a["home_win_prob"] - est_b["home_win_prob"]), 4)
    headline = max(disagree_margin, disagree_total)
    if headline <= 1.5:
        tier = "HIGH_AGREEMENT"
    elif headline <= 3.5:
        tier = "MODERATE_DISAGREEMENT"
    else:
        tier = "HIGH_DISAGREEMENT"
    blend_home = round(0.5 * (est_a["home_pts"] + est_b["home_pts"]), 2)
    blend_away = round(0.5 * (est_a["away_pts"] + est_b["away_pts"]), 2)
    blend_margin = round(0.5 * (est_a["home_margin"] + est_b["home_margin"]), 2)
    blend_total = round(0.5 * (est_a["total"] + est_b["total"]), 2)
    blend_prob = round(0.5 * (est_a["home_win_prob"] + est_b["home_win_prob"]), 4)
    return {
        "headline_disagreement": {
            "margin_pts": disagree_margin,
            "total_pts": disagree_total,
            "win_prob_delta": disagree_prob,
            "tier": tier,
        },
        "blend": {
            "home_pts": blend_home,
            "away_pts": blend_away,
            "home_margin": blend_margin,
            "total": blend_total,
            "home_win_prob": blend_prob,
            "weights": {"estimator_a": 0.5, "estimator_b": 0.5},
        },
        "estimator_a": est_a,
        "estimator_b": est_b,
    }


def log_loss(y_true: list[int], probs: list[float]) -> float:
    if not y_true or len(y_true) != len(probs):
        raise ValueError("y_true and probs must be non-empty equal-length lists")
    eps = 1e-12
    total = 0.0
    for y, p in zip(y_true, probs):
        pc = max(eps, min(1.0 - eps, p))
        total += -(y * math.log(pc) + (1 - y) * math.log(1.0 - pc))
    return total / len(y_true)


def fit_market_anchor_weight(y_true: list[int], model_probs: list[float], market_probs: list[float], grid_steps: int = 100) -> dict[str, Any]:
    """Grid-search weight w* in [0, 1] minimizing out-of-sample log-loss of w*model + (1-w)*market."""
    best_w = 0.0
    best_ll = float("inf")
    for i in range(grid_steps + 1):
        w = i / grid_steps
        blended = [w * m + (1.0 - w) * mk for m, mk in zip(model_probs, market_probs)]
        ll = log_loss(y_true, blended)
        if ll < best_ll:
            best_ll = ll
            best_w = w
    return {
        "optimal_model_weight": round(best_w, 4),
        "market_weight": round(1.0 - best_w, 4),
        "model_logloss": round(log_loss(y_true, model_probs), 5),
        "market_logloss": round(log_loss(y_true, market_probs), 5),
        "blended_logloss": round(best_ll, 5),
        "n_games": len(y_true),
    }


def market_anchor_status(model_prob: float, market_prob: float | None = None, model_weight: float | None = None) -> dict[str, Any]:
    if market_prob is None or model_weight is None:
        return {
            "status": "BLOCKED_NO_CLOSING_LINE",
            "model_prob": round(model_prob, 4),
            "market_prob": None,
            "anchored_prob": None,
            "model_weight": None,
        }
    anchored = model_weight * model_prob + (1.0 - model_weight) * market_prob
    return {
        "status": "ANCHORED",
        "model_prob": round(model_prob, 4),
        "market_prob": round(market_prob, 4),
        "anchored_prob": round(anchored, 4),
        "model_weight": round(model_weight, 4),
        "market_weight": round(1.0 - model_weight, 4),
    }


def redistribute_minutes(
    roster: list[dict[str, Any]],
    out_players: set[str],
    *,
    max_player_min: float = 38.5,
    game_minutes: float = 240.0,
) -> dict[str, Any]:
    """Explicit top-8 rotation share + replacement tier redistribution model (always sums to 240.0 min)."""
    ordered = sorted(roster, key=lambda p: p["baseline_min"], reverse=True)
    top8 = ordered[:8]
    repl = ordered[8:]
    base_total = sum(p["baseline_min"] for p in ordered)
    scale = game_minutes / base_total if base_total > 0 else 1.0

    alloc: dict[str, float] = {}
    tier_map: dict[str, str] = {}
    for p in top8:
        alloc[p["player"]] = p["baseline_min"] * scale
        tier_map[p["player"]] = "top8"
    for p in repl:
        alloc[p["player"]] = p["baseline_min"] * scale
        tier_map[p["player"]] = "replacement"

    vacated = 0.0
    for name in list(alloc):
        if name in out_players:
            vacated += alloc[name]
            alloc[name] = 0.0

    # First absorb vacated minutes proportionally across remaining top-8 players up to cap
    rem = vacated
    while rem > 1e-6:
        eligible = [n for n, m in alloc.items() if tier_map[n] == "top8" and n not in out_players and m < max_player_min - 1e-6]
        if not eligible:
            break
        wsum = sum(alloc[n] if alloc[n] > 0 else 1.0 for n in eligible)
        absorbed = 0.0
        for n in eligible:
            share = rem * ((alloc[n] if alloc[n] > 0 else 1.0) / wsum)
            room = max_player_min - alloc[n]
            add = min(share, room)
            alloc[n] += add
            absorbed += add
        rem -= absorbed
        if absorbed < 1e-6:
            break

    # Overflow remaining minutes to replacement tier equally (or a synthetic replacement slot if empty)
    repl_active = [n for n, t in tier_map.items() if t == "replacement" and n not in out_players]
    synthetic_repl = 0.0
    if rem > 1e-6:
        if repl_active:
            add_each = rem / len(repl_active)
            for n in repl_active:
                alloc[n] += add_each
        else:
            synthetic_repl = rem

    rows = []
    for p in ordered:
        n = p["player"]
        rows.append(
            {
                "player": n,
                "tier": tier_map[n],
                "is_out": n in out_players,
                "baseline_min": round(p["baseline_min"] * scale, 2),
                "projected_min": round(alloc[n], 2),
                "delta_min": round(alloc[n] - p["baseline_min"] * scale, 2),
            }
        )
    if synthetic_repl > 1e-6:
        rows.append(
            {
                "player": "Replacement Pool (bench/10-day)",
                "tier": "replacement",
                "is_out": False,
                "baseline_min": 0.0,
                "projected_min": round(synthetic_repl, 2),
                "delta_min": round(synthetic_repl, 2),
            }
        )
    return {
        "vacated_minutes": round(vacated, 2),
        "total_projected_minutes": round(sum(r["projected_min"] for r in rows), 2),
        "max_player_min_cap": max_player_min,
        "players": rows,
    }


def price_parlay_rho_vs_naive(p1: float, p2: float, rho: float, *, kxmve_taker_mult: int = 2, kxmve_maker_mult: int = 1) -> dict[str, Any]:
    """Compare empirical correlation rho joint probability against naive independence product + KXMVE M=2 fees."""
    z1 = norm_ppf(p1)
    z2 = norm_ppf(p2)
    joint = bivariate_normal_cdf(z1, z2, rho)
    naive = p1 * p2
    # Kalshi July 7, 2026 fee schedule: taker round_up(M * 0.07 * C * P * (1-P)), maker round_up(M * 0.0175 * C * P * (1-P))
    taker_fee_1c = math.ceil(kxmve_taker_mult * 0.07 * joint * (1.0 - joint) * 10000.0) / 10000.0
    maker_fee_1c = math.ceil(kxmve_maker_mult * 0.0175 * joint * (1.0 - joint) * 10000.0) / 10000.0
    return {
        "p1": round(p1, 4),
        "p2": round(p2, 4),
        "rho": round(rho, 4),
        "naive_independence_prob": round(naive, 5),
        "correlated_prob_rho": round(joint, 5),
        "correlation_lift_pct": round(((joint / naive) - 1.0) * 100.0, 2) if naive > 0 else 0.0,
        "kxmve_taker_fee_usd_per_contract": round(taker_fee_1c, 4),
        "kxmve_maker_fee_usd_per_contract": round(maker_fee_1c, 4),
        "breakeven_ask_taker": round(max(0.0, joint - taker_fee_1c), 4),
        "breakeven_bid_maker": round(max(0.0, joint - maker_fee_1c), 4),
    }
