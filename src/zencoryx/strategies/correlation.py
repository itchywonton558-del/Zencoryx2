"""Correlation measurement and rho-aware parlay pricing.

Every parlay prints the naive product next to the rho-adjusted price — the
rho price is only ever computed from MEASURED joint outcomes (phi coefficient
of resolved leg outcomes across the population of resolved events), never
assumed. If joint history is insufficient, rho is None and NO parlay is
priced or traded.
"""
from __future__ import annotations

import math
from typing import Any

MIN_JOINT_HISTORY = 30


def phi_correlation(y1: list[int], y2: list[int]) -> float | None:
    """Phi coefficient for two binary outcome series; None if degenerate."""
    n = len(y1)
    if n != len(y2) or n < 5:
        return None
    a = b = c = d = 0
    for x, y in zip(y1, y2):
        if x and y:
            a += 1
        elif x and not y:
            b += 1
        elif not x and y:
            c += 1
        else:
            d += 1
    num = a * d - b * c
    den = math.sqrt((a + b) * (c + d) * (a + c) * (b + d))
    if den == 0:
        return None
    return num / den


def resolved_pairs(feed: Any, kind_a: str, kind_b: str) -> tuple[list[int], list[int]]:
    """Outcome series for market kind_a vs kind_b, aligned by event, across
    all RESOLVED events in the feed."""
    if not hasattr(feed, "_markets"):
        return [], []
    a: dict[str, int] = {}
    b: dict[str, int] = {}
    for _, m in feed._markets.items():
        if m.get("result") not in ("yes", "no"):
            continue
        ev = m.get("event_ticker")
        if not ev:
            continue
        y = 1 if m["result"] == "yes" else 0
        if m.get("kind") == kind_a:
            a[ev] = y
        elif m.get("kind") == kind_b:
            b[ev] = y
    common = sorted(set(a) & set(b))
    return [a[k] for k in common], [b[k] for k in common]


def measured_rho(feed: Any, kind_a: str, kind_b: str,
                 min_n: int = MIN_JOINT_HISTORY) -> tuple[float | None, int, str]:
    """Measure rho from joint resolved outcomes of two market kinds.
    Returns (rho|None, n, note). rho is NEVER produced below min_n."""
    if kind_a == kind_b:
        return None, 0, "cannot measure rho between identical kinds"
    y1, y2 = resolved_pairs(feed, kind_a, kind_b)
    if len(y1) < min_n:
        return None, len(y1), (
            f"only {len(y1)} joint resolved outcomes (< {min_n})")
    rho = phi_correlation(y1, y2)
    if rho is None:
        return None, len(y1), "degenerate outcome series"
    rho = max(-0.99, min(0.99, rho))  # clamp for copula stability
    return rho, len(y1), f"phi measured over {len(y1)} joint outcomes"


def _phi(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _invcdf(p: float) -> float:
    """Inverse standard-normal CDF (Acklam approximation)."""
    p = min(max(p, 1e-6), 1 - 1e-6)
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    pl = 0.02425
    if p < pl:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
               ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    if p <= 1 - pl:
        q = p - 0.5
        r = q * q
        return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / \
               (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)
    q = math.sqrt(-2 * math.log(1 - p))
    return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
            ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)


def bvn_cdf(z1: float, z2: float, rho: float, n: int = 96) -> float:
    """P(X<=z1, Y<=z2) for standard bivariate normal (rho), by integrating the
    conditional form over t<=z2: ∫ f_Y(t) * Phi((z1 - rho t)/sqrt(1-rho²)) dt."""
    if abs(rho) < 1e-9:
        return _phi(z1) * _phi(z2)
    if rho >= 0.999:
        return _phi(min(z1, z2))
    if rho <= -0.999:
        return max(0.0, _phi(z1) + _phi(z2) - 1.0)
    lo = -6.0
    hi = max(z2, lo + 1e-9)
    step = (hi - lo) / n
    acc = 0.0
    s = math.sqrt(1 - rho * rho)
    for i in range(n):
        t = lo + (i + 0.5) * step
        pdf = math.exp(-0.5 * t * t) / math.sqrt(2 * math.pi)
        acc += pdf * _phi((z1 - rho * t) / s) * step
    return max(0.0, min(1.0, acc))


def parlay_prices(p1: float, p2: float, rho: float) -> float:
    """Fair parlay price for two YES legs with probabilities p1, p2 and
    measured rho, via Gaussian copula (inverse-normal transform)."""
    z1, z2 = _invcdf(p1), _invcdf(p2)
    return bvn_cdf(z1, z2, rho)


def parlay_report(p1: float, p2: float, rho: float | None,
                  market_price: float | None = None) -> dict:
    """Rho price printed next to the naive product — required transparency."""
    naive = p1 * p2
    out: dict[str, Any] = {"naive_product": round(naive, 4)}
    if rho is None:
        out["rho_price"] = None
        out["note"] = "rho not measured — parlay NOT priced (never guessed)"
    else:
        rp = parlay_prices(p1, p2, rho)
        out["rho"] = round(rho, 4)
        out["rho_price"] = round(rp, 4)
        out["rho_vs_naive"] = round(rp - naive, 4)
    if market_price is not None:
        out["market_parlay_price"] = round(market_price, 4)
    return out
