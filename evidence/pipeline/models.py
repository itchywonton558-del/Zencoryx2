"""Quantitative NBA projection estimators (stdlib-only).

Key invariants enforced here:
- Home-court advantage (HCA) is PINNED to the measured regular-season home-win rate,
  never freely fitted to match recent spreads.
- Totals are modeled as expected_possessions * (away_ppp + home_ppp), NOT the average
  of team scoring averages (which is returned separately solely for comparison).
- Two independent estimators are computed; their absolute disagreement |p_A - p_B|
  is surfaced as the primary headline confidence signal, with the blend underneath.
- Team luck is reported as a Pythagorean binomial z-score; teams outside |z| <= 1.96
  are flagged so bet-surface gating refuses strategies leaning on them.
- Market-anchored blending uses weights learned ONLY from out-of-sample log-loss;
  when no OOS sample exists yet, w_model is returned as None / display-only.
- Parlays are priced via a Gaussian copula with explicit rho alongside P(A)*P(B).
"""

from __future__ import annotations

import math
import statistics
import unicodedata
from typing import Any

MARGIN_SIGMA_PRIOR = 12.0  # Standard NBA game-margin SD prior (pts), pending OOS fit
PYTH_EXPONENT = 13.91  # Daryl Morey NBA Pythagorean exponent
NOISE_BAND_Z = 1.96  # 95% two-sided normal band
MAX_PLAYER_MINUTES = 42.0

OUT_DISCOUNT_WEIGHTS = {
    "Available": 0.0,
    "Active": 0.0,
    "Probable": 0.10,
    "Questionable": 0.50,
    "Doubtful": 0.75,
    "Out": 1.0,
}


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_ppf(p: float) -> float:
    """Inverse standard normal CDF (Acklam's rational approximation)."""
    p = min(1.0 - 1e-12, max(1e-12, p))
    a = [-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02,
         1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00]
    b = [-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02,
         6.680131188771972e01, -1.328068155288572e01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00,
         -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00,
         3.754408661907416e00]
    plow, phigh = 0.02425, 1.0 - 0.02425
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1.0)
    if p <= phigh:
        q = p - 0.5
        r = q * q
        return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1.0)
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1.0)


def wilson_ci(wins: int, total: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if total <= 0:
        return (0.0, 1.0)
    phat = wins / total
    denom = 1.0 + z * z / total
    center = (phat + z * z / (2.0 * total)) / denom
    half = z * math.sqrt((phat * (1.0 - phat) + z * z / (4.0 * total)) / total) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def compute_pinned_hca(standings_teams: list[dict[str, Any]], sigma: float = MARGIN_SIGMA_PRIOR) -> dict[str, Any]:
    """Pin home-court advantage directly to the measured league home-win rate."""
    home_w = sum(t["home_w"] for t in standings_teams)
    home_l = sum(t["home_l"] for t in standings_teams)
    neutral_w = sum(t["neutral_w"] for t in standings_teams)
    n = home_w + home_l
    rate = home_w / n if n > 0 else 0.5
    lo, hi = wilson_ci(home_w, n)
    hca_pts = sigma * norm_ppf(rate)
    return {
        "home_w": home_w,
        "home_l": home_l,
        "non_neutral_games": n,
        "neutral_games": neutral_w,
        "home_win_rate": round(rate, 4),
        "ci_low": round(lo, 4),
        "ci_high": round(hi, 4),
        "sigma_prior": sigma,
        "hca_points_pinned": round(hca_pts, 2),
        "note": "Pinned directly to measured 2026-27 NBA non-neutral home-win rate via sigma * Phi^-1(p_home), not freely fitted.",
    }


def compute_team_luck(standings_teams: list[dict[str, Any]], team_stats: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Compute Pythagorean expected win% and exact binomial luck z-score per team."""
    out: dict[str, dict[str, Any]] = {}
    for row in standings_teams:
        code = row["tricode"]
        ts = team_stats[code]
        gp = row["w"] + row["l"]
        actual = row["w"] / gp if gp > 0 else 0.5
        pf = max(1.0, float(ts["pts"]))
        pa = max(1.0, float(ts["opp_pts"]))
        pyth = (pf ** PYTH_EXPONENT) / (pf ** PYTH_EXPONENT + pa ** PYTH_EXPONENT)
        se = math.sqrt(pyth * (1.0 - pyth) / gp) if gp > 0 else 1.0
        z = (actual - pyth) / se if se > 0 else 0.0
        exp_wins = pyth * gp
        outside = abs(z) > NOISE_BAND_Z
        out[code] = {
            "tricode": code,
            "gp": gp,
            "actual_w": row["w"],
            "actual_pct": round(actual, 4),
            "pyth_pct": round(pyth, 4),
            "expected_w": round(exp_wins, 2),
            "wins_over_expected": round(row["w"] - exp_wins, 2),
            "se": round(se, 4),
            "luck_z": round(z, 2),
            "outside_noise_band": outside,
            "band_label": "OUTSIDE BAND" if outside else "IN BAND",
            "direction": "lucky" if z > NOISE_BAND_Z else ("unlucky" if z < -NOISE_BAND_Z else "noise"),
        }
    return out


def compute_league_baselines(team_stats: dict[str, dict[str, Any]]) -> dict[str, float]:
    teams = list(team_stats.values())
    total_poss = sum(t["poss"] for t in teams)
    avg_rtg = sum(t["off_rtg"] * t["poss"] for t in teams) / total_poss
    avg_pace = statistics.fmean(t["pace"] for t in teams)
    return {
        "avg_off_rtg": round(avg_rtg, 2),
        "avg_pace": round(avg_pace, 2),
        "avg_efg": round(statistics.fmean(t["efg_pct"] for t in teams), 2),
        "avg_tov": round(statistics.fmean(t["tov_pct"] for t in teams), 2),
        "avg_oreb": round(statistics.fmean(t["oreb_pct"] for t in teams), 2),
        "avg_ftr": round(statistics.fmean(t["ftm"] / t["fga"] for t in teams), 4),
    }


def _strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def _injury_key_from_first_last(name: str) -> str:
    """Convert 'Luka Doncic' or 'Terrence Shannon Jr' to normalized comparable tokens."""
    clean = _strip_accents(name).lower().replace(".", "").replace(",", "").strip()
    return " ".join(sorted(clean.split()))


def _injury_key_from_last_first(name: str) -> str:
    """Convert 'Doncic, Luka' or 'Shannon Jr, Terrence' to normalized sorted tokens."""
    clean = _strip_accents(name).lower().replace(".", "").strip()
    if "," in clean:
        last, first = [p.strip() for p in clean.split(",", 1)]
        clean = f"{first} {last}"
    return " ".join(sorted(clean.split()))


def redistribute_minutes(
    team_code: str,
    roster_entry: dict[str, Any],
    team_injuries: list[dict[str, Any]],
) -> dict[str, Any]:
    """Explicit top-8 minutes shares & replacement shares when players are out/questionable.

    Normalizes active top-12 baseline minutes to 240.0 team regulation minutes, removes
    status-discounted minutes (Out=100%, Doubtful=75%, Questionable=50%, Probable=10%),
    and redistributes them proportionally to remaining active players (capped at 42 MIN),
    tracking both top-8 internal absorption and bench (#9+) replacement shares.
    """
    inj_map = {_injury_key_from_last_first(e["player"]): e for e in team_injuries}
    sorted_players = sorted(roster_entry["players"], key=lambda p: p["min"], reverse=True)
    # Exclude players with < 5 min/g from baseline core unless only option
    pool = sorted_players[:12]
    total_raw_min = sum(p["min"] for p in pool)
    scale = 240.0 / total_raw_min if total_raw_min > 0 else 1.0

    rows = []
    for idx, p in enumerate(pool):
        inj = inj_map.get(_injury_key_from_first_last(p["name"]))
        status = inj["status"] if inj else "Active"
        discount = OUT_DISCOUNT_WEIGHTS.get(status, 0.0)
        base_scaled = p["min"] * scale
        kept = base_scaled * (1.0 - discount)
        rows.append(
            {
                "rank_min": idx + 1,
                "is_top8": idx < 8,
                "name": p["display"],
                "gp": p["gp"],
                "raw_mpg": p["min"],
                "pts": p["pts"],
                "plus_minus": p["plus_minus"],
                "status": status,
                "reason": inj["reason"] if inj else "Not listed on report",
                "base_min": base_scaled,
                "base_share": base_scaled / 240.0,
                "kept_min": kept,
                "removed_min": base_scaled - kept,
                "source_url": p["source_url"],
            }
        )

    removed_total = sum(r["removed_min"] for r in rows)
    adj = [r["kept_min"] for r in rows]

    # Iterative capped proportional redistribution among players eligible to gain minutes
    remaining = removed_total
    for _ in range(10):
        if remaining <= 1e-6:
            break
        eligible = [
            i for i, r in enumerate(rows)
            if r["status"] in ("Active", "Available", "Probable") and adj[i] < MAX_PLAYER_MINUTES - 1e-6
        ]
        if not eligible:
            break
        # Weight by baseline share; slightly boost bench (#9+) so they absorb realistic replacement load
        weights = [rows[i]["base_min"] * (1.0 if rows[i]["is_top8"] else 1.35) for i in eligible]
        w_sum = sum(weights)
        if w_sum <= 0:
            break
        distributed = 0.0
        for i, w in zip(eligible, weights):
            add = remaining * (w / w_sum)
            room = MAX_PLAYER_MINUTES - adj[i]
            take = min(add, room)
            adj[i] += take
            distributed += take
        remaining -= distributed

    top8_base_min = sum(r["base_min"] for r in rows if r["is_top8"])
    top8_kept_min = sum(r["kept_min"] for r in rows if r["is_top8"])
    replacement_added_min = sum(adj[i] - rows[i]["kept_min"] for i in range(len(rows)) if not rows[i]["is_top8"])

    for i, r in enumerate(rows):
        r["adj_min"] = round(adj[i], 1)
        r["base_min"] = round(r["base_min"], 1)
        r["base_share_pct"] = round(r["base_share"] * 100.0, 1)
        r["adj_share_pct"] = round((adj[i] / 240.0) * 100.0, 1)
        r["delta_min"] = round(adj[i] - r["base_min"], 1)
        r["replacement_added_min"] = round(adj[i] - r["kept_min"], 1) if not r["is_top8"] else 0.0
        r["removed_min"] = round(r["removed_min"], 1)

    avail_pct = (top8_kept_min / top8_base_min * 100.0) if top8_base_min > 0 else 0.0
    return {
        "team": team_code,
        "coverage": "full_top8",
        "top8_availability_pct": round(avail_pct, 1),
        "top8_removed_min": round(top8_base_min - top8_kept_min, 1),
        "replacement_bench_added_min": round(replacement_added_min, 1),
        "unallocated_min": round(remaining, 1),
        "source_url": roster_entry["source_url"],
        "players": rows,
    }


def devig_two_way_mid(home_bid: float, home_ask: float, away_bid: float, away_ask: float) -> dict[str, float]:
    """Compute midpoints and multiplicative devigged probabilities for a 2-way binary pair."""
    h_mid = 0.5 * (home_bid + home_ask)
    a_mid = 0.5 * (away_bid + away_ask)
    total = h_mid + a_mid
    p_home = h_mid / total if total > 0 else 0.5
    p_away = a_mid / total if total > 0 else 0.5
    return {
        "home_mid": round(h_mid, 4),
        "away_mid": round(a_mid, 4),
        "home_devig": round(p_home, 4),
        "away_devig": round(p_away, 4),
        "home_spread": round(home_ask - home_bid, 4),
        "away_spread": round(away_ask - away_bid, 4),
        "overround": round(home_ask + away_ask - 1.0, 4),
    }


def log_loss(y_true: list[int], probs: list[float]) -> float:
    if not y_true:
        raise ValueError("Empty sample")
    eps = 1e-12
    total = 0.0
    for y, p in zip(y_true, probs):
        pc = min(1.0 - eps, max(eps, p))
        total += -(y * math.log(pc) + (1 - y) * math.log(1.0 - pc))
    return total / len(y_true)


def fit_log_loss_weight(y_true: list[int], p_model: list[float], p_market: list[float], steps: int = 200) -> dict[str, Any]:
    """Find optimal convex blend weight w in [0, 1] minimizing out-of-sample log-loss."""
    if len(y_true) != len(p_model) or len(y_true) != len(p_market):
        raise ValueError("Mismatched input lengths")
    if len(y_true) < 10:
        return {
            "w_model": None,
            "n_oos": len(y_true),
            "model_ll": round(log_loss(y_true, p_model), 5) if y_true else None,
            "market_ll": round(log_loss(y_true, p_market), 5) if y_true else None,
            "blend_ll": None,
            "status": "insufficient_oos_sample",
        }
    best_w, best_ll = 0.0, float("inf")
    for k in range(steps + 1):
        w = k / steps
        blended = [w * pm + (1.0 - w) * pk for pm, pk in zip(p_model, p_market)]
        ll = log_loss(y_true, blended)
        if ll < best_ll:
            best_ll, best_w = ll, w
    return {
        "w_model": round(best_w, 4),
        "n_oos": len(y_true),
        "model_ll": round(log_loss(y_true, p_model), 5),
        "market_ll": round(log_loss(y_true, p_market), 5),
        "blend_ll": round(best_ll, 5),
        "status": "fitted_oos",
    }


def price_parlay_gaussian_copula(p_a: float, p_b: float, rho: float | None, steps: int = 200) -> dict[str, Any]:
    """Price 2-leg parlay P(A ∩ B) with Gaussian copula via Plackett's identity.

    Uses exact identity:
      d/dr Phi_2(a, b; r) = phi_2(a, b; r) = exp(-(a^2 - 2 r a b + b^2)/(2(1-r^2))) / (2 pi sqrt(1-r^2))
    integrated from 0 to rho via Simpson's rule (pure stdlib, ~1e-9 accuracy for |rho| <= 0.99).
    Always prints the naive independence product P(A)*P(B) next to the copula price.
    """
    naive = p_a * p_b
    if rho is None:
        return {
            "p_a": round(p_a, 4),
            "p_b": round(p_b, 4),
            "rho": None,
            "naive_product": round(naive, 5),
            "copula_prob": None,
            "diff_vs_naive": None,
            "status": "rho_unmeasured",
        }
    if abs(rho) >= 1.0:
        if rho >= 1.0:
            joint = min(p_a, p_b)
        else:
            joint = max(0.0, p_a + p_b - 1.0)
        return {
            "p_a": round(p_a, 4),
            "p_b": round(p_b, 4),
            "rho": round(rho, 4),
            "naive_product": round(naive, 5),
            "copula_prob": round(joint, 5),
            "diff_vs_naive": round(joint - naive, 5),
            "status": "boundary_rho",
        }

    a = norm_ppf(p_a)
    b = norm_ppf(p_b)
    n = steps if steps % 2 == 0 else steps + 1
    h = rho / n

    def integrand(r: float) -> float:
        om = 1.0 - r * r
        return math.exp(-(a * a - 2.0 * r * a * b + b * b) / (2.0 * om)) / (2.0 * math.pi * math.sqrt(om))

    total = integrand(0.0) + integrand(rho)
    for k in range(1, n):
        total += (4.0 if k % 2 == 1 else 2.0) * integrand(k * h)
    joint = min(min(p_a, p_b), max(max(0.0, p_a + p_b - 1.0), naive + (h / 3.0) * total))
    return {
        "p_a": round(p_a, 4),
        "p_b": round(p_b, 4),
        "rho": round(rho, 4),
        "naive_product": round(naive, 5),
        "copula_prob": round(joint, 5),
        "diff_vs_naive": round(joint - naive, 5),
        "status": "computed",
    }


def estimate_phi_correlation(leg_a: list[int], leg_b: list[int]) -> dict[str, Any]:
    """Compute empirical Pearson phi correlation and asymptotic SE for paired binary outcomes."""
    n = len(leg_a)
    if n != len(leg_b) or n < 2:
        return {"n": n, "phi": None, "se": None}
    n11 = sum(1 for a, b in zip(leg_a, leg_b) if a == 1 and b == 1)
    n10 = sum(1 for a, b in zip(leg_a, leg_b) if a == 1 and b == 0)
    n01 = sum(1 for a, b in zip(leg_a, leg_b) if a == 0 and b == 1)
    n00 = sum(1 for a, b in zip(leg_a, leg_b) if a == 0 and b == 0)
    denom = math.sqrt((n11 + n10) * (n01 + n00) * (n11 + n01) * (n10 + n00))
    if denom == 0:
        return {"n": n, "phi": None, "se": None}
    phi = (n11 * n00 - n10 * n01) / denom
    se = math.sqrt(max(0.0, (1.0 - phi * phi) / max(1, n - 2)))
    return {"n": n, "phi": round(phi, 4), "se": round(se, 4), "p_joint_emp": round(n11 / n, 4), "p_a_emp": round((n11 + n10) / n, 4), "p_b_emp": round((n11 + n01) / n, 4)}


def project_game(
    game: dict[str, Any],
    team_stats: dict[str, dict[str, Any]],
    standings_map: dict[str, dict[str, Any]],
    baselines: dict[str, float],
    pinned_hca: dict[str, Any],
    luck_map: dict[str, dict[str, Any]],
    away_sched: dict[str, Any],
    home_sched: dict[str, Any],
    kalshi_event: dict[str, Any],
    injury_summary_away: dict[str, Any],
    injury_summary_home: dict[str, Any],
    w_model_oos: float | None = None,
) -> dict[str, Any]:
    """Produce strictly a 'projection' surface record (never a 'bet' recommendation)."""
    away, home = game["away"], game["home"]
    ta, th = team_stats[away], team_stats[home]
    sa, sh = standings_map[away], standings_map[home]
    hca_pts = pinned_hca["hca_points_pinned"]
    lg_rtg = baselines["avg_off_rtg"]
    lg_pace = baselines["avg_pace"]

    # --- Estimator A: Efficiency / Possessions x PPP ---
    exp_poss = (ta["pace"] * th["pace"]) / lg_pace
    away_ppp = (ta["off_rtg"] + th["def_rtg"] - lg_rtg) / 100.0
    home_ppp = (th["off_rtg"] + ta["def_rtg"] - lg_rtg) / 100.0
    away_pts_a = exp_poss * away_ppp - 0.5 * hca_pts
    home_pts_a = exp_poss * home_ppp + 0.5 * hca_pts
    total_ppp = away_pts_a + home_pts_a
    # Naive average of team scoring averages (shown ONLY to contrast with poss x PPP)
    total_naive_avg = 0.5 * ((ta["pts"] + th["opp_pts"]) + (th["pts"] + ta["opp_pts"]))
    margin_home_a = home_pts_a - away_pts_a
    p_home_a = norm_cdf(margin_home_a / MARGIN_SIGMA_PRIOR)

    # --- Estimator B: Independent Four-Factors + Laplace Home/Road Split + Schedule Prior ---
    # Dean Oliver canonical Four Factors weights (0.40 eFG, 0.25 TOV, 0.20 REB, 0.15 FT/FGA)
    def ff_score(t: dict[str, Any]) -> float:
        efg_z = (t["efg_pct"] - baselines["avg_efg"]) / 1.8
        tov_z = -(t["tov_pct"] - baselines["avg_tov"]) / 1.5
        reb_z = (t["oreb_pct"] - baselines["avg_oreb"]) / 2.5
        ftr_z = (t["ftm"] / t["fga"] - baselines["avg_ftr"]) / 0.025
        return 0.40 * efg_z + 0.25 * tov_z + 0.20 * reb_z + 0.15 * ftr_z

    ff_margin = 5.5 * (ff_score(th) - ff_score(ta))

    # Laplace-smoothed Beta(4, 4) home/road win-rate log-odds
    p_h_split = (sh["home_w"] + 4.0) / (sh["home_w"] + sh["home_l"] + 8.0)
    p_a_split = (sa["road_w"] + 4.0) / (sa["road_w"] + sa["road_l"] + 8.0)
    split_logit = math.log(p_h_split / (1.0 - p_h_split)) - math.log(p_a_split / (1.0 - p_a_split))
    split_margin = 4.5 * split_logit

    # Documented uncalibrated prior adjustments for schedule fatigue & travel
    def fatigue_adj(sc: dict[str, Any]) -> float:
        adj = 0.0
        if sc["is_b2b"]:
            adj -= 1.5
        if sc["is_3_in_4"]:
            adj -= 0.8
        if sc["travel_miles"] is not None and sc["travel_miles"] >= 1500.0:
            adj -= 0.5
        return adj

    sched_margin = fatigue_adj(home_sched) - fatigue_adj(away_sched)
    margin_home_b = 0.55 * ff_margin + 0.45 * split_margin + hca_pts + sched_margin
    p_home_b = norm_cdf(margin_home_b / MARGIN_SIGMA_PRIOR)

    disagreement_prob = abs(p_home_a - p_home_b)
    disagreement_pts = abs(margin_home_a - margin_home_b)
    blend_unweighted = 0.5 * (p_home_a + p_home_b)

    hm = kalshi_event["home_market"]
    am = kalshi_event["away_market"]
    mkt = devig_two_way_mid(hm["yes_bid"], hm["yes_ask"], am["yes_bid"], am["yes_ask"])

    anchored = (
        round(w_model_oos * blend_unweighted + (1.0 - w_model_oos) * mkt["home_devig"], 4)
        if w_model_oos is not None
        else None
    )

    # Game flow indicators
    pace_tag = "Fast" if exp_poss >= 100.0 else ("Slow" if exp_poss <= 97.5 else "Average")
    oreb_edge = round((th["oreb_pct"] - (100.0 - ta["dreb_pct"])) - (ta["oreb_pct"] - (100.0 - th["dreb_pct"])), 1)
    tov_edge = round((ta["tov_pct"] - th["tov_pct"]), 1)

    return {
        "surface": "projection",
        "game_id": game["game_id"],
        "date": game["date"],
        "tip_et": game["tip_et"],
        "tip_utc": game["tip_utc"],
        "away": away,
        "home": home,
        "matchup": f"{away} @ {home}",
        "kalshi_event": kalshi_event["event_ticker"],
        "nba_url": game["source_url"],
        "kalshi_url": kalshi_event["source_url"],
        "disagreement_prob": round(disagreement_prob, 4),
        "disagreement_pts": round(disagreement_pts, 2),
        "disagreement_level": "HIGH" if disagreement_prob >= 0.08 else ("MODERATE" if disagreement_prob >= 0.04 else "LOW"),
        "est_a": {
            "name": "Possessions × PPP",
            "p_home": round(p_home_a, 4),
            "margin_home": round(margin_home_a, 2),
            "exp_poss": round(exp_poss, 2),
            "away_ppp": round(away_ppp, 4),
            "home_ppp": round(home_ppp, 4),
            "away_pts": round(away_pts_a, 1),
            "home_pts": round(home_pts_a, 1),
            "total_ppp": round(total_ppp, 1),
            "total_naive_avg": round(total_naive_avg, 1),
            "total_diff_vs_naive": round(total_ppp - total_naive_avg, 1),
        },
        "est_b": {
            "name": "Four-Factors + Split + Rest",
            "p_home": round(p_home_b, 4),
            "margin_home": round(margin_home_b, 2),
            "sched_adj_home": round(sched_margin, 2),
        },
        "blend_unweighted_home": round(blend_unweighted, 4),
        "market_home_devig": mkt["home_devig"],
        "market_home_bid": hm["yes_bid"],
        "market_home_ask": hm["yes_ask"],
        "market_spread": mkt["home_spread"],
        "market_anchored_home": anchored,
        "w_model_oos": w_model_oos,
        "model_minus_market": round(blend_unweighted - mkt["home_devig"], 4),
        "away_luck": luck_map[away],
        "home_luck": luck_map[home],
        "luck_gate_blocked": luck_map[away]["outside_noise_band"] or luck_map[home]["outside_noise_band"],
        "away_sched": away_sched,
        "home_sched": home_sched,
        "rotation_away": injury_summary_away,
        "rotation_home": injury_summary_home,
        "game_flow": {
            "pace_tag": pace_tag,
            "oreb_edge_home": oreb_edge,
            "tov_pressure_home": tov_edge,
        },
    }
