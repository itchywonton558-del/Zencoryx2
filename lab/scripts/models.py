"""Two independent NBA estimators, disagreement signal, market-anchored prior, parlay rho, and Bet gate."""
from __future__ import annotations

import math
from typing import Any


def normal_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bivariate_normal_cdf_upper(a: float, b: float, rho: float) -> float:
    """Numerical integration (Simpson's rule) of P(Z1 <= a, Z2 <= b) under correlation rho."""
    rho = max(-0.999, min(0.999, rho))
    if abs(rho) < 1e-9:
        return normal_cdf(a) * normal_cdf(b)
    # Use conditional expectation: E[Phi((b - rho*Z1)/sqrt(1-rho^2)) | Z1 <= a]
    # Integrate Z1 from -6 to a with 200 even subintervals
    lo = -6.0
    hi = max(lo + 1e-6, min(6.0, a))
    n = 200
    h = (hi - lo) / n
    s = math.sqrt(1.0 - rho * rho)
    total = 0.0
    for i in range(n + 1):
        z1 = lo + i * h
        pdf = math.exp(-0.5 * z1 * z1) / math.sqrt(2.0 * math.pi)
        cond = normal_cdf((b - rho * z1) / s)
        weight = 1.0 if (i == 0 or i == n) else (4.0 if i % 2 == 1 else 2.0)
        total += weight * pdf * cond
    return max(0.0, min(1.0, total * (h / 3.0)))


def price_parlay(p1: float, p2: float, rho: float | None = None) -> dict[str, Any]:
    """Price a 2-leg parlay showing measured `rho` directly alongside the naive product."""
    from scripts.features import _norm_ppf_approx

    p1 = max(1e-4, min(1.0 - 1e-4, float(p1)))
    p2 = max(1e-4, min(1.0 - 1e-4, float(p2)))
    naive = p1 * p2
    if rho is None:
        return {
            "leg1_prob": round(p1, 4),
            "leg2_prob": round(p2, 4),
            "naive_product": round(naive, 4),
            "measured_rho": None,
            "rho_adjusted_prob": None,
            "dependence_delta": None,
            "note": "No paired historical outcome sample ingested yet; measured rho intentionally null.",
        }
    t1 = _norm_ppf_approx(p1)
    t2 = _norm_ppf_approx(p2)
    adj = bivariate_normal_cdf_upper(t1, t2, float(rho))
    return {
        "leg1_prob": round(p1, 4),
        "leg2_prob": round(p2, 4),
        "naive_product": round(naive, 4),
        "measured_rho": round(float(rho), 4),
        "rho_adjusted_prob": round(adj, 4),
        "dependence_delta": round(adj - naive, 4),
        "note": "Gaussian copula estimate from paired outcomes.",
    }


def market_anchored_blend(
    model_prob: float,
    market_prob: float | None,
    model_oos_log_loss: float | None = None,
    market_oos_log_loss: float | None = None,
) -> dict[str, Any]:
    """Blend model probability with closing line weighted by measured OOS log-loss.

    If OOS log-loss or closing line is missing, returns model_prob unblended and marks weight uncalibrated.
    """
    if market_prob is None:
        return {
            "blended_prob": round(model_prob, 4),
            "model_weight": 1.0,
            "market_weight": 0.0,
            "calibrated": False,
            "note": "Closing market line unavailable; no market-anchored blend applied.",
        }
    if model_oos_log_loss is None or market_oos_log_loss is None:
        return {
            "blended_prob": round(0.5 * model_prob + 0.5 * market_prob, 4),
            "model_weight": 0.5,
            "market_weight": 0.5,
            "calibrated": False,
            "note": "Uncalibrated 50/50 display prior pending chronological OOS log-loss measurement.",
        }
    # Softmax inverse log-loss weighting (sharpness k=10 is disclosed)
    w_mod_raw = math.exp(-10.0 * model_oos_log_loss)
    w_mkt_raw = math.exp(-10.0 * market_oos_log_loss)
    w_mod = w_mod_raw / (w_mod_raw + w_mkt_raw)
    w_mkt = 1.0 - w_mod
    return {
        "blended_prob": round(w_mod * model_prob + w_mkt * market_prob, 4),
        "model_weight": round(w_mod, 4),
        "market_weight": round(w_mkt, 4),
        "calibrated": True,
        "note": "Weighted by inverse chronological OOS log-loss.",
    }


def estimate_game(
    away_team: dict[str, Any],
    home_team: dict[str, Any],
    league_avg_off_rtg: float,
    league_avg_pace: float,
    pinned_hca_pts: float,
    away_rest: dict[str, Any],
    home_rest: dict[str, Any],
    margin_sd_pts: float = 13.5,
) -> dict[str, Any]:
    """Run two independent estimators and expose their disagreement as the primary confidence signal.

    - Estimator A (Possessions x PPP Efficiency Model):
      Total = projected_poss * (ppp_home + ppp_away), using OffRtg/DefRtg vs league mean,
      pinned HCA, and rest/B2B adjustment.
    - Estimator B (Traditional Scoring Margin + Record Model):
      Uses raw PPG / OppPPG scoring differential and season Win% log-odds spread with pinned HCA.
      Does NOT use OffRtg, DefRtg, or PACE.
    """
    # --- Estimator A: Efficiency / Possessions x PPP ---
    proj_poss = ((float(away_team["pace"]) + float(home_team["pace"])) / 2.0)
    # Slight regression toward league mean pace (20%) to damp early-season noise
    proj_poss = 0.8 * proj_poss + 0.2 * league_avg_pace

    away_ppp = (float(away_team["off_rtg"]) * float(home_team["def_rtg"])) / (league_avg_off_rtg * 100.0)
    home_ppp = (float(home_team["off_rtg"]) * float(away_team["def_rtg"])) / (league_avg_off_rtg * 100.0)

    # Disclosed schedule fatigue heuristic (small, transparent, zero free-fitting)
    rest_adj_home = 0.0
    if away_rest.get("is_b2b"):
        rest_adj_home += 1.0
    if home_rest.get("is_b2b"):
        rest_adj_home -= 1.0
    if (away_rest.get("travel_miles") or 0) >= 1500:
        rest_adj_home += 0.4

    away_pts_a = proj_poss * away_ppp - 0.5 * pinned_hca_pts - 0.5 * rest_adj_home
    home_pts_a = proj_poss * home_ppp + 0.5 * pinned_hca_pts + 0.5 * rest_adj_home
    spread_a_home = home_pts_a - away_pts_a  # positive => home favored
    total_a = home_pts_a + away_pts_a
    home_wp_a = normal_cdf(spread_a_home / margin_sd_pts)

    # --- Estimator B: Traditional Scoring Margin & Record ---
    away_net_ppg = float(away_team["pts"]) - float(away_team["opp_pts"])
    home_net_ppg = float(home_team["pts"]) - float(home_team["opp_pts"])
    margin_diff = home_net_ppg - away_net_ppg

    away_win_pct = float(away_team["w"]) / max(1, int(away_team["gp"]))
    home_win_pct = float(home_team["w"]) / max(1, int(home_team["gp"]))
    record_spread = (home_win_pct - away_win_pct) * 20.0  # linear 20-pt scale from win% differential

    spread_b_home = 0.65 * margin_diff + 0.35 * record_spread + pinned_hca_pts
    # Note: Estimator B purposefully does NOT model pace*PPP totals (kept distinct)
    home_wp_b = normal_cdf(spread_b_home / margin_sd_pts)

    # --- Headline Primary Signal: Disagreement ---
    disagreement_pts = abs(spread_a_home - spread_b_home)
    disagreement_prob = abs(home_wp_a - home_wp_b)

    # --- Secondary Underneath: Uncalibrated equal blend ---
    blend_spread_home = 0.5 * spread_a_home + 0.5 * spread_b_home
    blend_home_wp = 0.5 * home_wp_a + 0.5 * home_wp_b

    return {
        "estimator_a_efficiency": {
            "projected_possessions": round(proj_poss, 2),
            "away_ppp": round(away_ppp, 4),
            "home_ppp": round(home_ppp, 4),
            "away_pts": round(away_pts_a, 1),
            "home_pts": round(home_pts_a, 1),
            "home_spread_pts": round(spread_a_home, 2),
            "projected_total_pts": round(total_a, 1),
            "home_win_prob": round(home_wp_a, 4),
            "rest_travel_adj_pts": round(rest_adj_home, 2),
        },
        "estimator_b_scoring_record": {
            "home_spread_pts": round(spread_b_home, 2),
            "home_win_prob": round(home_wp_b, 4),
            "margin_diff_ppg": round(margin_diff, 2),
            "record_component_pts": round(record_spread, 2),
        },
        "disagreement_headline": {
            "spread_diff_pts": round(disagreement_pts, 2),
            "win_prob_diff": round(disagreement_prob, 4),
            "signal_band": "LOW" if disagreement_pts < 1.5 else ("MEDIUM" if disagreement_pts < 3.5 else "HIGH"),
        },
        "secondary_blend": {
            "home_spread_pts": round(blend_spread_home, 2),
            "home_win_prob": round(blend_home_wp, 4),
            "calibrated": False,
            "note": "Secondary display blend (50/50 uncalibrated until OOS log-loss is measured).",
        },
    }


def evaluate_bet_gates(
    away_luck_out: bool,
    home_luck_out: bool,
    injury_submitted_away: bool,
    injury_submitted_home: bool,
    has_live_kalshi_quote: bool = False,
    has_oos_log_loss: bool = False,
    key_rotated: bool = False,
    disagreement_pts: float = 0.0,
) -> dict[str, Any]:
    """Fail-closed Bet Surface gate evaluation. Returns exact unmet blockers."""
    blockers: list[str] = []
    if not key_rotated:
        blockers.append("Demo Ed25519 API key rotation unconfirmed (REV-01)")
    if not has_oos_log_loss:
        blockers.append("No chronological OOS log-loss backtest (REV-07)")
    if not has_live_kalshi_quote:
        blockers.append("No live executable Kalshi orderbook quote (REV-08)")
    if not injury_submitted_away:
        blockers.append("Away injury report NOT YET SUBMITTED (REV-04)")
    if not injury_submitted_home:
        blockers.append("Home injury report NOT YET SUBMITTED (REV-04)")
    if away_luck_out or home_luck_out:
        blockers.append("Team luck z-score outside +/-1.96 noise band")
    if disagreement_pts > 6.0:
        blockers.append(f"Estimator disagreement {disagreement_pts:.1f} pts exceeds 6.0 cap")
    return {"allowed": len(blockers) == 0, "status": "OPEN" if not blockers else "BLOCKED", "blockers": blockers}
