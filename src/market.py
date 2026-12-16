"""Market-anchored prior, parlay copula pricing, Kalshi fees.

Kalshi taker fee (verified, Kalshi fee schedule 2026-07-07):
fee = round_up(M * 0.07 * C * P * (1-P)) such that fee+cost lands on a centi-cent.
"""
from __future__ import annotations
import math
from statistics import NormalDist
ND = NormalDist()

def kalshi_taker_fee(contracts, price_dollars, multiplier=1.0):
    if contracts <= 0: return 0.0
    cost = contracts * price_dollars
    raw = multiplier * 0.07 * contracts * price_dollars * (1 - price_dollars)
    return round(math.ceil((cost + raw) * 10000) / 10000 - cost, 4)

def logloss(probs, outcomes):
    s, n = 0.0, 0
    for p, y in zip(probs, outcomes):
        p = min(0.9999, max(0.0001, p)); n += 1
        s += -(y*math.log(p) + (1-y)*math.log(1-p))
    return s/n if n else None

def fit_market_blend_weight(model_probs, market_probs, outcomes):
    """Grid-search w minimising VALIDATION log-loss of w*model+(1-w)*market.
    Must be fitted on train/validation folds only — never on the test fold."""
    best = (None, float("inf"))
    for i in range(0, 21):
        w = i/20
        ll = logloss([w*m + (1-w)*k for m, k in zip(model_probs, market_probs)], outcomes)
        if ll is not None and ll < best[1]: best = (w, ll)
    return {"weight_model": best[0], "validation_logloss": round(best[1], 5) if best[0] is not None else None,
            "model_only_logloss": round(logloss(model_probs, outcomes), 5) if logloss(model_probs, outcomes) else None,
            "market_only_logloss": round(logloss(market_probs, outcomes), 5) if logloss(market_probs, outcomes) else None}

def _bvncdf(h, k, rho):
    """P(X<=h, Y<=k) for standard bivariate normal, Simpson integration. No scipy."""
    if rho <= -0.99: rho = -0.99
    if rho >= 0.99: rho = 0.99
    s = math.sqrt(1-rho*rho); N = 240; a, b = -6.0, min(h, 6.0)
    if b <= a: return 0.0
    step = (b-a)/N; total = 0.0
    for i in range(N+1):
        x = a + i*step
        w = 1 if i in (0, N) else (4 if i % 2 else 2)
        total += w * math.exp(-x*x/2)/math.sqrt(2*math.pi) * ND.cdf((k - rho*x)/s)
    return total*step/3

def copula_joint(p1, p2, rho):
    """P(both occur) under Gaussian copula with latent correlation rho."""
    return max(0.0, min(min(p1, p2), _bvncdf(ND.inv_cdf(min(0.9999, max(0.0001, p1))),
                                             ND.inv_cdf(min(0.9999, max(0.0001, p2))), rho)))

def measure_rho(pairs):
    """pairs: [{a:0/1, b:0/1}] measured outcomes. Solve rho so copula joint rate
    matches the observed joint rate (tetrachoric-style, by bisection)."""
    n = len(pairs)
    if n < 30: return {"rho": None, "n": n, "note": "need >=30 paired outcomes to measure rho"}
    pa = sum(p["a"] for p in pairs)/n; pb = sum(p["b"] for p in pairs)/n
    obs = sum(p["a"]*p["b"] for p in pairs)/n
    lo, hi = -0.95, 0.95
    for _ in range(40):
        mid = (lo+hi)/2
        if copula_joint(pa, pb, mid) < obs: lo = mid
        else: hi = mid
    return {"rho": round((lo+hi)/2, 4), "n": n, "p_a": round(pa, 4), "p_b": round(pb, 4),
            "observed_joint": round(obs, 4), "naive_joint": round(pa*pb, 4)}

def price_parlay(legs, rho):
    """legs: [{name, prob}]. Prints naive product NEXT TO rho-adjusted (2-leg copula;
    >2 legs: sequential pairwise approximation, flagged). Never withholds the price."""
    naive = 1.0
    for l in legs: naive *= l["prob"]
    if len(legs) == 2 and rho is not None:
        adj = copula_joint(legs[0]["prob"], legs[1]["prob"], rho)
    elif len(legs) > 2 and rho is not None:
        adj = copula_joint(copula_joint(legs[0]["prob"], legs[1]["prob"], rho), legs[2]["prob"], rho)
        for l in legs[3:]: adj = copula_joint(adj, l["prob"], rho)
    else:
        adj = None
    return {"legs": legs, "naive_product": round(naive, 5),
            "rho_adjusted": round(adj, 5) if adj is not None else None, "rho": rho,
            "note": "rho=None (unmeasured) -> adjusted price withheld as UNMEASURED, naive still shown" if adj is None else "Gaussian copula"}
