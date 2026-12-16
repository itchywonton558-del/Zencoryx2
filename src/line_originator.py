"""NBA line origination — two independent estimators, measured calibration only.

Design rules enforced here
--------------------------
1. **Two independent estimators**, never one blended rating as the headline:
   * ``E1`` possessions x points-per-possession, built from official team
     pace / offensive rating / defensive rating pages.
   * ``E2`` raw scoring means: each team's points scored averaged with the
     opponent's points allowed, i.e. a "scoring-differential" view that does not
     reuse pace or ratings.
   Their **disagreement** is the published confidence signal; the blend sits
   underneath it.
2. **Home-court advantage is pinned** to the measured 2026-27 home-win rate and
   mean home margin (:mod:`src.verified_data`), never fitted.
3. **Totals are possessions x PPP**, not an average of team scoring averages.
4. **No invented market anchor.** A market-anchored prior is emitted only when a
   real, timestamped Kalshi quote is supplied *and* both the model and the market
   have a measured out-of-sample log-loss. Otherwise the anchor is reported as
   ``UNAVAILABLE`` with the reason, and the market comparison is left blank.
5. **Rotation availability is measured**, from minutes shares + the official
   injury report — not a per-team sentence typed into the source.

Sources:
* https://www.nba.com/stats/teams/advanced
* https://www.nba.com/stats/teams/traditional
* https://www.nba.com/stats/teams/opponent
* https://www.nba.com/players/injury-report
* https://www.nba.com/schedule
* https://docs.kalshi.com/ (quote shape: yes_bid/yes_ask in dollars)
"""
from __future__ import annotations

import math
from typing import Any, Dict, Optional, Tuple

from src import verified_data
from src.nba_pipeline import (
    OFFICIAL_TEAM_STATS,
    LEAGUE_PACE,
    LEAGUE_DEF_RTG,
    MEASURED_HOME_ADVANTAGE_PTS,
    MEASURED_HOME_WIN_RATE,
    ROTATION_MODELS,
    INJURY_REPORTS_ARCHIVE,
)

#: Residual scale for the normal margin model, measured out-of-sample by the
#: nbaref walk-forward backtest (margin MAE 11.92 -> normal sigma = MAE*sqrt(pi/2)).
_WALKFORWARD = verified_data.totals_walkforward()
MARGIN_MAE_OOS: float = float(_WALKFORWARD["margin"]["mae_model"])
MARGIN_SIGMA: float = round(MARGIN_MAE_OOS * math.sqrt(math.pi / 2.0), 2)
SIGMA_PROVENANCE = {
    "value": MARGIN_SIGMA,
    "method": "normal sigma = MAE * sqrt(pi/2) from the measured walk-forward margin MAE",
    "n": _WALKFORWARD["margin"]["n"],
    "mae_model": MARGIN_MAE_OOS,
    "source": "nbaref/data/totals_walkforward.json (official results, no look-ahead)",
}


def normal_cdf(x: float) -> float:
    """Standard normal CDF."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def compute_pythagorean_luck_z(team_code: str) -> Dict[str, Any]:
    """Measured Pythagorean luck z-score from the official results snapshot.

    ``luck.json`` is computed by ``nbaref`` from verified finals only
    (Pythagorean expectation vs actual record, normal-approximation z). Teams
    outside the +/-2.0 band are refused for betting strategies.
    """
    table = verified_data.luck()
    if team_code not in table:
        raise verified_data.VerificationError(f"no measured luck row for {team_code}")
    row = table[team_code]
    z = row["luck_z"]
    return {
        "team": team_code,
        "record": f"{row['w']}-{row['l']}",
        "games": row["gp"],
        "actual_win_pct": round(row["w"] / row["gp"], 4) if row.get("gp") else None,
        "pyth_win_pct": row["pyth_win_pct"],
        "luck_residual": round(row["w"] / row["gp"] - row["pyth_win_pct"], 4)
        if row.get("gp")
        else None,
        "z_score": round(z, 2),
        "in_noise_band": abs(z) <= 2.0,
        "status": "IN BAND (|z| <= 2.0)" if abs(z) <= 2.0 else "OUTSIDE NOISE BAND (|z| > 2.0)",
        "expected_wins": row.get("expected_w"),
        "luck_wins": row.get("luck_wins"),
        "source": row.get("source_url") or "https://www.nba.com/standings",
    }


def rotation_availability(team: str) -> Dict[str, Any]:
    """Minutes-weighted availability from the measured rotation + injury report.

    Returns the top-8 share, the share of that top-8 currently listed Out /
    Doubtful / Questionable on the official report, and the named players. If a
    team has no measured rotation row the result is ``available: False`` with the
    reason — never a placeholder string.
    """
    rot = ROTATION_MODELS.get(team)
    if not rot:
        return {"team": team, "available": False, "reason": "no measured rotation row"}
    report = INJURY_REPORTS_ARCHIVE.get("rows") or []
    by_player: Dict[str, str] = {}
    for row in report:
        if row.get("team") != team:
            continue
        last, first = row.get("last"), row.get("first")
        if last and first:
            by_player[f"{first} {last}"] = row.get("status") or ""
    out_share = doubtful_share = questionable_share = 0.0
    listed = []
    for p in rot.get("players", []):
        status = by_player.get(p["player"]) or p.get("status") or ""
        share = float(p.get("min_share") or 0.0)
        if status == "Out":
            out_share += share
            listed.append({"player": p["player"], "status": status, "min_share": share})
        elif status == "Doubtful":
            doubtful_share += share
            listed.append({"player": p["player"], "status": status, "min_share": share})
        elif status == "Questionable":
            questionable_share += share
            listed.append({"player": p["player"], "status": status, "min_share": share})
    return {
        "team": team,
        "available": True,
        "top8_share": rot.get("top8_share"),
        "out_share": round(out_share, 4),
        "doubtful_share": round(doubtful_share, 4),
        "questionable_share": round(questionable_share, 4),
        "listed": sorted(listed, key=lambda r: -r["min_share"]),
        "report_revision_et": INJURY_REPORTS_ARCHIVE.get("revision_et"),
        "report_retrieved_at": INJURY_REPORTS_ARCHIVE.get("retrieved_at"),
        "source": "https://www.nba.com/players/injury-report",
        "box_source": "https://www.nba.com/stats/players/boxscores",
    }


def _quote_is_usable(quote: Optional[Dict[str, Any]]) -> Tuple[bool, str]:
    if not quote:
        return False, "no market quote supplied"
    if quote.get("yes_bid") is None or quote.get("yes_ask") is None:
        return False, "quote missing yes_bid/yes_ask"
    if not (0.0 < float(quote["yes_ask"]) <= 1.0):
        return False, "quote price outside (0,1]"
    if not quote.get("retrieved_at"):
        return False, "quote has no retrieval timestamp"
    return True, ""


def market_view(
    quote: Optional[Dict[str, Any]], model_prob: Optional[float]
) -> Dict[str, Any]:
    """Market-implied probability and edge for the *home* side of one market."""
    ok, why = _quote_is_usable(quote)
    if not ok:
        return {
            "available": False,
            "reason": why,
            "edge": None,
            "market_prob": None,
            "note": "blank on purpose: no verified quote",
        }
    bid = float(quote["yes_bid"])
    ask = float(quote["yes_ask"])
    mid = round((bid + ask) / 2.0, 4)
    edge = None if model_prob is None else round(model_prob - mid, 4)
    return {
        "available": True,
        "market_prob": mid,
        "yes_bid": bid,
        "yes_ask": ask,
        "spread": round(ask - bid, 4),
        "depth_at_touch": quote.get("contracts_at_yes_touch"),
        "depth_within_5c": quote.get("yes_depth_within_5c"),
        "retrieved_at": quote.get("retrieved_at"),
        "source": quote.get("source_url")
        or "https://external-api.demo.kalshi.co/trade-api/v2/markets",
        "edge": edge,
    }


def market_anchored_prior(
    model_prob: Optional[float],
    market_prob: Optional[float],
    model_log_loss: Optional[float],
    market_log_loss: Optional[float],
) -> Dict[str, Any]:
    """Blend model with market, weighted by *measured* OOS log-loss.

    Weight on the model is ``LL_market / (LL_market + LL_model)`` — the model gets
    more weight only when it has demonstrably lower out-of-sample log-loss. With
    no measured closing-line log-loss the anchor is withheld rather than guessed.
    """
    if model_prob is None:
        return {"available": False, "reason": "no model probability"}
    if market_prob is None:
        return {"available": False, "reason": "no verified market quote"}
    if not model_log_loss or not market_log_loss:
        return {
            "available": False,
            "reason": (
                "market-anchored prior withheld: a measured out-of-sample log-loss "
                "is required for BOTH the model and the market closing line; the "
                "closing-line log-loss is not yet measured"
            ),
            "model_prob": model_prob,
            "market_prob": market_prob,
        }
    w_model = market_log_loss / (market_log_loss + model_log_loss)
    return {
        "available": True,
        "model_prob": model_prob,
        "market_prob": market_prob,
        "model_log_loss": model_log_loss,
        "market_log_loss": market_log_loss,
        "weight_model": round(w_model, 4),
        "weight_market": round(1.0 - w_model, 4),
        "blended_prob": round(w_model * model_prob + (1 - w_model) * market_prob, 4),
        "method": "weight = LL_market / (LL_market + LL_model)",
    }


def _pair(stats: Dict[str, Any], away: str, home: str) -> Dict[str, Any]:
    for code in (away, home):
        if code not in stats:
            raise verified_data.VerificationError(f"no verified stats for {code}")
    return {"away": stats[away], "home": stats[home]}


def run_line_origination(
    game: Dict[str, Any],
    quote: Optional[Dict[str, Any]] = None,
    model_log_loss: Optional[float] = None,
    market_log_loss: Optional[float] = None,
) -> Dict[str, Any]:
    """Originate both estimators, the disagreement headline and the totals line."""
    home, away = game["home_team"], game["away_team"]
    stats = _pair(OFFICIAL_TEAM_STATS, away, home)
    hs, as_ = stats["home"], stats["away"]

    # ---------------- Estimator 1: possessions x PPP -------------------- #
    poss = (hs["advanced"]["pace"] * as_["advanced"]["pace"]) / LEAGUE_PACE
    ppp_home = (hs["advanced"]["offrtg"] / 100.0) * (as_["advanced"]["defrtg"] / LEAGUE_DEF_RTG)
    ppp_away = (as_["advanced"]["offrtg"] / 100.0) * (hs["advanced"]["defrtg"] / LEAGUE_DEF_RTG)
    e1_total = poss * (ppp_home + ppp_away)
    e1_margin = poss * (ppp_home - ppp_away) + MEASURED_HOME_ADVANTAGE_PTS

    # ---------------- Estimator 2: scoring means ------------------------ #
    home_scoring = (hs["traditional"]["pts"] + as_["opponent"]["opp_pts"]) / 2.0
    away_scoring = (as_["traditional"]["pts"] + hs["opponent"]["opp_pts"]) / 2.0
    e2_total = home_scoring + away_scoring
    e2_margin = (home_scoring - away_scoring) + MEASURED_HOME_ADVANTAGE_PTS

    e1_prob = normal_cdf(e1_margin / MARGIN_SIGMA)
    e2_prob = normal_cdf(e2_margin / MARGIN_SIGMA)

    disagreement_pts = round(abs(e1_margin - e2_margin), 2)
    disagreement_pp = round(abs(e1_prob - e2_prob) * 100.0, 2)
    if disagreement_pts <= 1.5:
        grade = "HIGH"
    elif disagreement_pts <= 3.0:
        grade = "MEDIUM"
    else:
        grade = "LOW"

    blend_prob = round(0.5 * (e1_prob + e2_prob), 4)
    blend_total = round(0.5 * (e1_total + e2_total), 2)
    blend_margin = round(0.5 * (e1_margin + e2_margin), 2)

    # ---------------- schedule / travel --------------------------------- #
    travel = None
    prev = game.get("prev_away_arena")
    if prev and prev.get("arena_city") and prev["arena_city"] != game.get("arena_city"):
        # distance from the away team's previous arena city to tonight's arena
        travel = {
            "from_city": prev["arena_city"],
            "from_date": prev["date"],
            "to_city": game.get("arena_city"),
            "source": "nbaref/data/schedule.json + U.S. Census Gazetteer coordinates",
        }

    home_luck = compute_pythagorean_luck_z(home)
    away_luck = compute_pythagorean_luck_z(away)
    home_rot = rotation_availability(home)
    away_rot = rotation_availability(away)

    market = market_view(quote, e1_prob)
    anchor = market_anchored_prior(e1_prob, market.get("market_prob"), model_log_loss, market_log_loss)

    return {
        "game_id": game["game_id"],
        "date": game["date"],
        "tip_time_utc": game.get("tip_time_utc"),
        "tip_time_et": game.get("tip_time_et"),
        "matchup": f"{away} @ {home}",
        "home_team": home,
        "away_team": away,
        "venue": game.get("venue"),
        "source": game["source"],
        "schedule_source": game.get("schedule_source"),
        "estimators": {
            "e1_possessions_ppp": {
                "possessions": round(poss, 2),
                "ppp_home": round(ppp_home, 4),
                "ppp_away": round(ppp_away, 4),
                "total": round(e1_total, 2),
                "home_margin": round(e1_margin, 2),
                "home_win_prob": round(e1_prob, 4),
                "inputs": {
                    "pace_home": hs["advanced"]["pace"],
                    "pace_away": as_["advanced"]["pace"],
                    "league_pace": LEAGUE_PACE,
                    "offrtg_home": hs["advanced"]["offrtg"],
                    "defrtg_home": hs["advanced"]["defrtg"],
                    "offrtg_away": as_["advanced"]["offrtg"],
                    "defrtg_away": as_["advanced"]["defrtg"],
                    "league_def_rtg": LEAGUE_DEF_RTG,
                },
                "sources": [hs["source"], as_["source"], "https://www.nba.com/stats/teams/advanced"],
            },
            "e2_scoring_means": {
                "home_points": round(home_scoring, 2),
                "away_points": round(away_scoring, 2),
                "total": round(e2_total, 2),
                "home_margin": round(e2_margin, 2),
                "home_win_prob": round(e2_prob, 4),
                "sources": [hs["source"], as_["source"], "https://www.nba.com/stats/teams/traditional"],
            },
        },
        "headline_disagreement": {
            "points": disagreement_pts,
            "percentage_points": disagreement_pp,
            "grade": grade,
            "rule": "HIGH <= 1.5 pts, MEDIUM <= 3.0 pts, LOW > 3.0 pts",
        },
        "blend": {
            "total": blend_total,
            "home_margin": blend_margin,
            "home_win_prob": blend_prob,
            "note": "published underneath the disagreement headline, never as the headline",
        },
        "home_court": {
            "win_rate": MEASURED_HOME_WIN_RATE,
            "points": MEASURED_HOME_ADVANTAGE_PTS,
            "games": verified_data.home_court()["games"],
            "pinned": True,
            "source": "https://www.nba.com/schedule (measured on verified finals)",
        },
        "sigma": SIGMA_PROVENANCE,
        "rest": {
            "home_rest_days": game.get("home_rest_days"),
            "away_rest_days": game.get("away_rest_days"),
            "home_b2b": game.get("home_is_b2b"),
            "away_b2b": game.get("away_is_b2b"),
            "home_3_in_4": game.get("home_3_in_4"),
            "away_3_in_4": game.get("away_3_in_4"),
            "home_last_game": game.get("home_last_game"),
            "away_last_game": game.get("away_last_game"),
        },
        "travel": travel,
        "rotation": {"home": home_rot, "away": away_rot},
        "luck": {
            "home": home_luck,
            "away": away_luck,
            "gate_passed": bool(home_luck["in_noise_band"] and away_luck["in_noise_band"]),
        },
        "market": market,
        "market_anchor": anchor,
        "surface": "projection",
    }


# --------------------------------------------------------------------------- #
# parlay pricing
# --------------------------------------------------------------------------- #
def bivariate_normal_cdf(h: float, k: float, r: float) -> float:
    """Standard bivariate normal CDF, Drezner-Wesolowsky quadrature."""
    if abs(r) < 1e-9:
        return normal_cdf(h) * normal_cdf(k)
    if r > 0.999:
        return normal_cdf(min(h, k))
    if r < -0.999:
        return max(0.0, normal_cdf(h) - normal_cdf(-k))
    nodes = [-0.9739065285, -0.8650633667, -0.6794095683, -0.4333953941, -0.1488743390,
             0.1488743390, 0.4333953941, 0.6794095683, 0.8650633667, 0.9739065285]
    weights = [0.0666713443, 0.1494513492, 0.2190863625, 0.2692667193, 0.2955242247,
               0.2955242247, 0.2692667193, 0.2190863625, 0.1494513492, 0.0666713443]
    asin_r = math.asin(r)
    total = 0.0
    for node, weight in zip(nodes, weights):
        u = 0.5 * asin_r * (node + 1.0)
        sin_u, cos_u = math.sin(u), math.cos(u)
        term = math.exp(-(h * h + k * k - 2.0 * h * k * sin_u) / (2.0 * cos_u * cos_u))
        total += weight * term
    res = normal_cdf(h) * normal_cdf(k) + (0.5 * asin_r / (2.0 * math.pi)) * total
    return max(0.0, min(1.0, res))


def _inv_normal_cdf(p: float) -> float:
    if p <= 0:
        return -6.0
    if p >= 1:
        return 6.0
    t = math.sqrt(math.log(1.0 / (min(p, 1.0 - p) ** 2)))
    c0, c1, c2 = 2.515517, 0.802853, 0.010328
    d1, d2, d3 = 1.432788, 0.189269, 0.001308
    z = t - ((c2 * t + c1) * t + c0) / (((d3 * t + d2) * t + d1) * t + 1.0)
    return -z if p < 0.5 else z


def price_parlay_with_rho(
    leg_a: Dict[str, Any],
    leg_b: Dict[str, Any],
    rho: Optional[float],
    rho_source: Optional[str] = None,
    rho_n: Optional[int] = None,
    rho_ci: Optional[Tuple[float, float]] = None,
) -> Dict[str, Any]:
    """Price a two-leg parlay with a *measured* rho, beside the naive product.

    ``rho`` must be measured (nbaref/data/prop_correlations.json or another
    measured source). Passing ``None`` returns the naive product with an explicit
    "rho not measured" flag instead of inventing a correlation.
    """
    p_a, p_b = float(leg_a["prob"]), float(leg_b["prob"])
    naive = round(p_a * p_b, 6)
    out: Dict[str, Any] = {
        "leg_a_desc": leg_a.get("desc"),
        "leg_b_desc": leg_b.get("desc"),
        "prob_a": p_a,
        "prob_b": p_b,
        "naive_product_prob": naive,
        "naive_decimal_odds": round(1.0 / naive, 3) if naive else None,
        "naive_implied_american": _american(naive),
    }
    if rho is None:
        out.update(
            {
                "available": False,
                "reason": "rho not measured for this pair; naive product only",
                "measured_rho": None,
                "rho_adjusted_prob": None,
                "source": rho_source or "unmeasured",
            }
        )
        return out
    joint = bivariate_normal_cdf(_inv_normal_cdf(p_a), _inv_normal_cdf(p_b), float(rho))
    out.update(
        {
            "available": True,
            "measured_rho": float(rho),
            "rho_adjusted_prob": round(joint, 6),
            "rho_adjusted_decimal_odds": round(1.0 / joint, 3) if joint else None,
            "rho_adjusted_implied_american": _american(joint),
            "naive_vs_rho_gap_pct": round((joint - naive) / naive * 100.0, 2) if naive else None,
            "rho_source": rho_source,
            "rho_n": rho_n,
            "rho_ci95": list(rho_ci) if rho_ci else None,
            "source": rho_source or "unmeasured",
        }
    )
    return out


def _american(p: float) -> Optional[float]:
    if not p or p <= 0 or p >= 1:
        return None
    if p < 0.5:
        return round((1.0 / p - 1.0) * 100.0)
    return round(-100.0 / (1.0 / p - 1.0))
