"""Stdlib-only quantitative modeling primitives for Zencoryx2 multisport research.

No external dependencies. All calculations are deterministic and transparent:
- Odds conversions and vig removal (multiplicative, additive, power method)
- Parameterized Kalshi fee estimator (explicitly labeled unverified until fee PDF confirmed)
- Wilson 95% confidence interval and Beta-Binomial Empirical Bayes shrinkage
- Correlated parlay pricing via bivariate/multivariate Gaussian copula (fixed-seed MC)
- SHA-256 tamper-evident append-only pre-tip pick ledger
- Dual independent estimators (Elo pinned to measured home-win rate; Possessions x PPP)
- Luck z-score noise-band filter (Pythagorean vs actual win rate)
- Rest / B2B / 3-in-4 / Haversine travel miles
- Top-8 minutes redistribution strictly conserving team minutes (240 NBA / 200 NCAAB)
- 8-gate strategy validation checklist (fail-closed)
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# Odds conversion & devigging
# ---------------------------------------------------------------------------

def american_to_decimal(odds: float) -> float:
    if odds == 0:
        raise ValueError("American odds cannot be 0")
    if odds > 0:
        return 1.0 + odds / 100.0
    return 1.0 + 100.0 / abs(odds)


def american_to_implied_prob(odds: float) -> float:
    return 1.0 / american_to_decimal(odds)


def prob_to_american(p: float) -> Optional[int]:
    if not (0.0 < p < 1.0):
        return None
    if p >= 0.5:
        return int(round(-100.0 * p / (1.0 - p)))
    return int(round(100.0 * (1.0 - p) / p))


def devig_multiplicative(probs: Sequence[float]) -> List[float]:
    total = sum(probs)
    if total <= 0 or any(p <= 0 or p >= 1 for p in probs):
        raise ValueError("Implied probabilities must lie in (0, 1) with positive sum")
    return [p / total for p in probs]


def devig_additive(probs: Sequence[float]) -> List[float]:
    n = len(probs)
    if n < 2 or any(p <= 0 or p >= 1 for p in probs):
        raise ValueError("Need >=2 implied probabilities in (0, 1)")
    overround = sum(probs) - 1.0
    raw = [max(1e-6, p - overround / n) for p in probs]
    s = sum(raw)
    return [x / s for x in raw]


def devig_power(probs: Sequence[float], tol: float = 1e-10, max_iter: int = 120) -> List[float]:
    """Solve sum_i p_i^k = 1 for k > 0 via bisection (handles favorite-longshot bias)."""
    if len(probs) < 2 or any(p <= 0 or p >= 1 for p in probs):
        raise ValueError("Need >=2 implied probabilities in (0, 1)")
    total = sum(probs)
    if abs(total - 1.0) < tol:
        return list(probs)
    lo, hi = 1e-4, 20.0
    for _ in range(max_iter):
        mid = 0.5 * (lo + hi)
        val = sum(p ** mid for p in probs)
        if abs(val - 1.0) < tol:
            return [p ** mid for p in probs]
        if val > 1.0:
            lo = mid
        else:
            hi = mid
    k = 0.5 * (lo + hi)
    raw = [p ** k for p in probs]
    s = sum(raw)
    return [x / s for x in raw]


def overround_pct(probs: Sequence[float]) -> float:
    return (sum(probs) - 1.0) * 100.0


# ---------------------------------------------------------------------------
# Kalshi fee estimator (explicitly parameterized, marked verified=False)
# ---------------------------------------------------------------------------

def kalshi_taker_fee_dollars(price: float, contracts: int = 1, coeff: float = 0.07) -> float:
    """Quadratic Kalshi fee schedule ceiling model: ceil_cent(coeff * C * p * (1 - p)).

    coeff=0.07 matches Kalshi's published general taker formula; marked unverified
    per contract/tier until GET /trade-api/v2/margin/fee_tiers or official fee PDF
    is checked for the specific series.
    """
    if not (0.0 <= price <= 1.0):
        raise ValueError("Contract price must be in [0, 1]")
    if contracts < 0:
        raise ValueError("Contracts must be non-negative")
    raw = coeff * contracts * price * (1.0 - price)
    return math.ceil(raw * 100.0 - 1e-12) / 100.0


def net_edge_after_fee(fair_prob: float, ask_price: float, coeff: float = 0.07) -> Dict[str, Any]:
    fee_per_contract = kalshi_taker_fee_dollars(ask_price, 1, coeff=coeff)
    effective_cost = ask_price + fee_per_contract
    gross_edge = fair_prob - ask_price
    net_edge = fair_prob - effective_cost
    # Kelly fraction on binary contract paying 1.0 at effective cost c
    kelly = 0.0
    if 0.0 < effective_cost < 1.0 and net_edge > 0.0:
        kelly = net_edge / (1.0 - effective_cost)
    return {
        "fair_prob": round(fair_prob, 6),
        "ask_price": round(ask_price, 4),
        "fee_estimate_dollars": round(fee_per_contract, 4),
        "fee_verified": False,
        "effective_cost": round(effective_cost, 4),
        "gross_edge": round(gross_edge, 6),
        "net_edge": round(net_edge, 6),
        "full_kelly": round(kelly, 6),
        "quarter_kelly": round(0.25 * kelly, 6),
    }


# ---------------------------------------------------------------------------
# Wilson CI & Beta-Binomial Empirical Bayes Shrinkage (9-of-10 protection)
# ---------------------------------------------------------------------------

def wilson_ci(wins: int, n: int, z: float = 1.959963984540054) -> Tuple[float, float]:
    if n <= 0:
        return (0.0, 1.0)
    if wins < 0 or wins > n:
        raise ValueError("wins must satisfy 0 <= wins <= n")
    phat = wins / n
    denom = 1.0 + (z * z) / n
    center = (phat + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((phat * (1.0 - phat) + (z * z) / (4.0 * n)) / n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def beta_binomial_shrink(
    wins: int,
    n: int,
    prior_mean: float = 0.55,
    prior_strength: float = 10.0,
) -> Dict[str, float]:
    """Shrink small-sample hit rate toward prior_mean with pseudo-count prior_strength."""
    if n < 0 or wins < 0 or wins > n:
        raise ValueError("Invalid wins/n")
    alpha0 = prior_mean * prior_strength
    beta0 = (1.0 - prior_mean) * prior_strength
    post_mean = (wins + alpha0) / (n + prior_strength)
    lo, hi = wilson_ci(wins, n)
    return {
        "raw_rate": round(wins / n, 6) if n > 0 else 0.0,
        "shrunk_prob": round(post_mean, 6),
        "wilson_lo": round(lo, 6),
        "wilson_hi": round(hi, 6),
        "prior_mean": round(prior_mean, 4),
        "prior_strength": round(prior_strength, 2),
        "shrinkage_weight": round(prior_strength / (n + prior_strength), 4),
    }


# ---------------------------------------------------------------------------
# Correlated parlay pricing (measured rho vs naive independent product)
# ---------------------------------------------------------------------------

def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    """Acklam rational approximation to standard normal inverse CDF."""
    if not (0.0 < p < 1.0):
        raise ValueError("p must be in (0, 1)")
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
        return (((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / \
               ((((d[0]*q + d[1])*q + d[2])*q + d[3])*q + 1.0)
    if p <= phigh:
        q = p - 0.5
        r = q * q
        return (((((a[0]*r + a[1])*r + a[2])*r + a[3])*r + a[4])*r + a[5]) * q / \
               (((((b[0]*r + b[1])*r + b[2])*r + b[3])*r + b[4])*r + 1.0)
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / \
            ((((d[0]*q + d[1])*q + d[2])*q + d[3])*q + 1.0)


def correlated_parlay_prob(
    leg_probs: Sequence[float],
    rho: float,
    n_sims: int = 25000,
    seed: int = 20261218,
) -> Dict[str, Any]:
    """Compare naive independent product with equicorrelated Gaussian copula probability."""
    if len(leg_probs) < 2:
        raise ValueError("Parlay requires at least 2 legs")
    if any(not (0.0 < p < 1.0) for p in leg_probs):
        raise ValueError("All leg probabilities must lie in (0, 1)")
    if not (-0.49 <= rho <= 0.99):
        raise ValueError("rho out of supported equicorrelated range [-0.49, 0.99]")

    naive = 1.0
    for p in leg_probs:
        naive *= p

    if abs(rho) < 1e-12:
        return {
            "n_legs": len(leg_probs),
            "rho": 0.0,
            "naive_independent_prob": round(naive, 6),
            "correlated_prob": round(naive, 6),
            "ratio_corr_to_naive": 1.0,
            "fair_decimal_naive": round(1.0 / naive, 4),
            "fair_decimal_corr": round(1.0 / naive, 4),
            "method": "exact_independent",
        }

    thresholds = [_norm_ppf(p) for p in leg_probs]
    if rho > 0:
        sqrt_r = math.sqrt(rho)
        sqrt_1mr = math.sqrt(1.0 - rho)
        # Deterministic quasi-exact 1D Gauss-Hermite-style midpoint quadrature over common factor Z
        grid = 160
        lo_z, hi_z = -4.5, 4.5
        dz = (hi_z - lo_z) / grid
        joint = 0.0
        inv_sqrt2pi = 1.0 / math.sqrt(2.0 * math.pi)
        for k in range(grid):
            z = lo_z + (k + 0.5) * dz
            w = inv_sqrt2pi * math.exp(-0.5 * z * z) * dz
            cond = 1.0
            for t in thresholds:
                cond *= _norm_cdf((t - sqrt_r * z) / sqrt_1mr)
            joint += w * cond
        method = "gaussian_copula_1d_quadrature"
    else:
        rng = random.Random(seed)
        m = len(leg_probs)
        # Cholesky for simple 2-leg negative correlation; fallback general pairwise check
        hits = 0
        for _ in range(n_sims):
            if m == 2:
                z1 = rng.gauss(0.0, 1.0)
                z2 = rho * z1 + math.sqrt(1.0 - rho * rho) * rng.gauss(0.0, 1.0)
                if z1 <= thresholds[0] and z2 <= thresholds[1]:
                    hits += 1
            else:
                z = [rng.gauss(0.0, 1.0) for _ in range(m)]
                if all(z[i] <= thresholds[i] for i in range(m)):
                    hits += 1
        joint = hits / n_sims
        method = f"gaussian_copula_mc_{n_sims}"

    joint = max(1e-9, min(1.0, joint))
    return {
        "n_legs": len(leg_probs),
        "rho": round(rho, 4),
        "naive_independent_prob": round(naive, 6),
        "correlated_prob": round(joint, 6),
        "ratio_corr_to_naive": round(joint / naive, 4),
        "fair_decimal_naive": round(1.0 / naive, 4),
        "fair_decimal_corr": round(1.0 / joint, 4),
        "method": method,
    }


# ---------------------------------------------------------------------------
# Dual independent estimators (Elo pinned to HCA + Possessions x PPP)
# ---------------------------------------------------------------------------

def calibrate_elo_hca(measured_home_win_rate: float) -> float:
    """Pin Elo home-court advantage (points) directly to measured home-win rate."""
    p = max(0.05, min(0.95, measured_home_win_rate))
    return -400.0 * math.log10(1.0 / p - 1.0)


def elo_win_prob(elo_home: float, elo_away: float, hca_elo: float) -> float:
    diff = (elo_home + hca_elo) - elo_away
    return 1.0 / (1.0 + 10.0 ** (-diff / 400.0))


def possessions_ppp_win_prob(
    home_off_rtg: float,
    home_def_rtg: float,
    away_off_rtg: float,
    away_def_rtg: float,
    league_avg_rtg: float = 114.0,
    pace: float = 99.0,
    hca_pts: float = 2.5,
    margin_sd: float = 11.5,
) -> Dict[str, float]:
    """Expected margin from Possessions x PPP efficiency model."""
    home_ppp = (home_off_rtg + away_def_rtg - league_avg_rtg) / 100.0
    away_ppp = (away_off_rtg + home_def_rtg - league_avg_rtg) / 100.0
    home_pts = pace * home_ppp + 0.5 * hca_pts
    away_pts = pace * away_ppp - 0.5 * hca_pts
    margin = home_pts - away_pts
    p_home = _norm_cdf(margin / margin_sd)
    return {
        "home_expected_pts": round(home_pts, 2),
        "away_expected_pts": round(away_pts, 2),
        "expected_margin": round(margin, 2),
        "home_win_prob": round(p_home, 6),
    }


def dual_estimator_report(
    p_elo: float,
    p_efficiency: float,
    w_elo: float = 0.5,
    w_eff: float = 0.5,
) -> Dict[str, Any]:
    """Disagreement |p_A - p_B| is the headline metric; weighted blend sits below."""
    s = w_elo + w_eff
    blend = (w_elo * p_elo + w_eff * p_efficiency) / s
    disagreement = abs(p_elo - p_efficiency)
    return {
        "disagreement_headline": round(disagreement, 6),
        "flag_high_disagreement": disagreement >= 0.08,
        "p_elo": round(p_elo, 6),
        "p_efficiency": round(p_efficiency, 6),
        "oos_weighted_blend": round(blend, 6),
        "weights": {"elo": round(w_elo / s, 4), "efficiency": round(w_eff / s, 4)},
    }


# ---------------------------------------------------------------------------
# Luck z-score noise-band filter (Pythagorean vs actual win%)
# ---------------------------------------------------------------------------

def luck_zscore(
    wins: int,
    losses: int,
    points_for: float,
    points_against: float,
    exponent: float = 13.91,
    band: float = 2.0,
) -> Dict[str, Any]:
    n = wins + losses
    if n <= 0 or points_for <= 0 or points_against <= 0:
        return {"actual_wp": None, "pyth_wp": None, "luck_z": None, "pass_noise_band": False}
    actual = wins / n
    pf_e = points_for ** exponent
    pa_e = points_against ** exponent
    pyth = pf_e / (pf_e + pa_e)
    se = math.sqrt(max(1e-6, pyth * (1.0 - pyth) / n))
    z = (actual - pyth) / se
    return {
        "games": n,
        "actual_wp": round(actual, 4),
        "pyth_wp": round(pyth, 4),
        "luck_diff": round(actual - pyth, 4),
        "luck_z": round(z, 3),
        "pass_noise_band": abs(z) <= band,
        "band": band,
    }


# ---------------------------------------------------------------------------
# Travel distance & schedule fatigue
# ---------------------------------------------------------------------------

def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 3958.7613
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def redistribute_minutes(
    player_minutes: Dict[str, float],
    out_players: Sequence[str],
    team_total_minutes: float = 240.0,
    top_n: int = 8,
) -> Dict[str, float]:
    """Redistribute injured players' minutes across active top-N rotation players."""
    out_set = set(out_players)
    active = {p: m for p, m in player_minutes.items() if p not in out_set and m > 0}
    if not active:
        raise ValueError("No active players available for minutes redistribution")
    ranked = sorted(active.items(), key=lambda kv: kv[1], reverse=True)
    recipients = dict(ranked[:top_n])
    bench = dict(ranked[top_n:])
    pool = max(0.0, team_total_minutes - sum(active.values()))
    rec_sum = sum(recipients.values())
    result: Dict[str, float] = {}
    for p, m in recipients.items():
        share = m / rec_sum if rec_sum > 0 else 1.0 / len(recipients)
        result[p] = round(m + pool * share, 2)
    for p, m in bench.items():
        result[p] = round(m, 2)
    # Fix rounding residual on top minute getter to strictly conserve total
    diff = round(team_total_minutes - sum(result.values()), 2)
    top_p = ranked[0][0]
    result[top_p] = round(result[top_p] + diff, 2)
    return result


# ---------------------------------------------------------------------------
# SHA-256 tamper-evident append-only pre-tip ledger
# ---------------------------------------------------------------------------

GENESIS_HASH = "0" * 64


def hash_record(payload: Dict[str, Any], prev_hash: str) -> str:
    canonical = json.dumps({"prev_hash": prev_hash, "payload": payload}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_ledger_chain(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    chain: List[Dict[str, Any]] = []
    prev = GENESIS_HASH
    for idx, rec in enumerate(records):
        entry_hash = hash_record(rec, prev)
        chain.append({
            "seq": idx,
            "prev_hash": prev,
            "entry_hash": entry_hash,
            "payload": rec,
        })
        prev = entry_hash
    return chain


def verify_ledger_chain(chain: Sequence[Dict[str, Any]]) -> Tuple[bool, Optional[str]]:
    prev = GENESIS_HASH
    for idx, entry in enumerate(chain):
        if entry.get("seq") != idx:
            return (False, f"Sequence mismatch at index {idx}")
        if entry.get("prev_hash") != prev:
            return (False, f"Broken prev_hash link at index {idx}")
        expected = hash_record(entry.get("payload", {}), prev)
        if entry.get("entry_hash") != expected:
            return (False, f"Hash mismatch at index {idx}")
        prev = expected
    return (True, None)


def preregistration_hash(spec: Dict[str, Any]) -> str:
    canonical = json.dumps(spec, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# 8-gate strategy validator (fail-closed)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GateResult:
    name: str
    passed: bool
    observed: str
    threshold: str
    source_url: str


def evaluate_8_gates(metrics: Dict[str, Any]) -> Dict[str, Any]:
    """Fail-closed 8-gate validation required before ANY strategy promotes to Bet."""
    gates: List[GateResult] = [
        GateResult(
            name="1_preregistration_frozen",
            passed=bool(metrics.get("prereg_hash")),
            observed=str(metrics.get("prereg_hash") or "MISSING")[:16],
            threshold="SHA-256 frozen pre-tip",
            source_url="https://itchywonton558-del.github.io/Zencoryx2/multisport-lab/ledger.html",
        ),
        GateResult(
            name="2_sample_size_settled",
            passed=int(metrics.get("n_settled", 0)) >= 100,
            observed=str(int(metrics.get("n_settled", 0))),
            threshold=">= 100 settled bets",
            source_url="https://external-api.demo.kalshi.co/trade-api/v2/markets",
        ),
        GateResult(
            name="3_net_pnl_after_fees",
            passed=float(metrics.get("net_pnl_dollars", -1.0)) > 0.0 and bool(metrics.get("fees_verified", False)),
            observed=f"${float(metrics.get('net_pnl_dollars', 0.0)):.2f} (fees_verified={bool(metrics.get('fees_verified', False))})",
            threshold="> $0.00 AND verified fee schedule",
            source_url="https://kalshi.com/docs/kalshi-fee-schedule.pdf",
        ),
        GateResult(
            name="4_stat_sig_vs_breakeven",
            passed=float(metrics.get("z_score", 0.0)) >= 1.96,
            observed=f"z={float(metrics.get('z_score', 0.0)):.2f}",
            threshold="z >= +1.96 (p < 0.05)",
            source_url="https://itchywonton558-del.github.io/Zencoryx2/multisport-lab/ncaab.html",
        ),
        GateResult(
            name="5_luck_stripped_residual",
            passed=float(metrics.get("luck_stripped_edge", -1.0)) > 0.0,
            observed=f"{float(metrics.get('luck_stripped_edge', 0.0)):+.4f}",
            threshold="> 0.0000 after Pythagorean luck strip",
            source_url="https://itchywonton558-del.github.io/Zencoryx2/multisport-lab/ncaab.html",
        ),
        GateResult(
            name="6_positive_clv_vs_close",
            passed=metrics.get("avg_clv") is not None and float(metrics.get("avg_clv")) > 0.0,
            observed="null" if metrics.get("avg_clv") is None else f"{float(metrics['avg_clv']):+.4f}",
            threshold="> 0.0000 vs closing line",
            source_url="https://itchywonton558-del.github.io/Zencoryx2/multisport-lab/timeprice.html",
        ),
        GateResult(
            name="7_bootstrap_ci_lower_bound",
            passed=metrics.get("bootstrap_ci_lo") is not None and float(metrics.get("bootstrap_ci_lo")) > 0.0,
            observed="null" if metrics.get("bootstrap_ci_lo") is None else f"{float(metrics['bootstrap_ci_lo']):+.4f}",
            threshold="95% CI lo > 0.0000",
            source_url="https://itchywonton558-del.github.io/Zencoryx2/multisport-lab/parlays.html",
        ),
        GateResult(
            name="8_live_dk_and_max_drawdown",
            passed=bool(metrics.get("live_dk_verified", False)) and float(metrics.get("max_dd_pct", 100.0)) <= 15.0,
            observed=f"dk={bool(metrics.get('live_dk_verified', False))}, dd={float(metrics.get('max_dd_pct', 0.0)):.1f}%",
            threshold="DK verified AND max DD <= 15%",
            source_url="https://itchywonton558-del.github.io/Zencoryx2/multisport-lab/props.html",
        ),
    ]
    n_pass = sum(1 for g in gates if g.passed)
    return {
        "n_passed": n_pass,
        "n_total": len(gates),
        "unlocked_for_bet": n_pass == len(gates),
        "status": "UNLOCKED" if n_pass == len(gates) else "LOCKED (FAIL-CLOSED)",
        "gates": [asdict(g) for g in gates],
    }
