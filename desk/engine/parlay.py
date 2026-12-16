"""Parlay / combo pricing with a *measured* dependence parameter.

Two numbers are always printed side by side:
  * naive joint = product of leg probabilities (assumes independence)
  * priced joint = bivariate-normal joint using rho measured from outcomes

rho is estimated with the tetrachoric approximation from a 2x2 table of leg outcomes
(Pearson's cosine formula). It is never invented: with fewer than ``MIN_TABLE`` joint observations
the function returns ``None`` and the site prints "insufficient joint sample" instead of a number.
"""
from __future__ import annotations

import math
from typing import Sequence

from .util import clamp, normal_cdf, normal_ppf

MIN_TABLE = 30


def _bivariate_normal_cdf(h: float, k: float, rho: float) -> float:
    """P(X<=h, Y<=k) for a standard bivariate normal.

    Uses the Drezner-Wesolowsky style 1-D integral with Simpson's rule, which is accurate enough
    for pricing decisions (error < 1e-5 for |rho| < 0.9) and needs no external dependency.
    """
    if abs(rho) < 1e-9:
        return normal_cdf(h) * normal_cdf(k)
    rho = clamp(rho, -0.999, 0.999)
    steps = 200
    lo = 0.0
    hi = rho
    total = 0.0
    h_step = (hi - lo) / steps
    for i in range(steps + 1):
        r = lo + i * h_step
        if i == 0 or i == steps:
            weight = 1.0
        elif i % 2 == 1:
            weight = 4.0
        else:
            weight = 2.0
        denom = math.sqrt(1 - r * r)
        # density of the correlation parameter times P(both) at that r
        density = 1.0 / (2 * math.pi * math.sqrt(1 - r * r)) * \
            math.exp(-(h * h - 2 * r * h * k + k * k) / (2 * (1 - r * r)))
        total += weight * density
    integral = total * h_step / 3.0
    return normal_cdf(h) * normal_cdf(k) + integral


def joint_probability(p1: float, p2: float, rho: float) -> float:
    """Probability both legs win, given marginal probabilities and a latent correlation."""
    p1 = clamp(p1, 1e-6, 1 - 1e-6)
    p2 = clamp(p2, 1e-6, 1 - 1e-6)
    z1, z2 = normal_ppf(p1), normal_ppf(p2)
    return clamp(_bivariate_normal_cdf(z1, z2, rho), 1e-9, 1 - 1e-9)


def naive_probability(p1: float, p2: float) -> float:
    return clamp(p1 * p2, 1e-9, 1 - 1e-9)


def tetrachoric_rho(p11: int, p10: int, p01: int, p00: int) -> dict:
    """Estimate latent correlation from a 2x2 outcome table.

    Pearson's cosine approximation: rho = cos(pi / (1 + sqrt(OR))), OR = (p11*p00)/(p10*p01).
    Reported with the table size so a reviewer can judge stability.
    """
    n = p11 + p10 + p01 + p00
    if n < MIN_TABLE:
        return {"rho": None, "n": n, "method": "insufficient joint sample", "min_required": MIN_TABLE}
    # Continuity correction keeps the odds ratio finite when a cell is empty.
    a, b, c, d = p11 + 0.5, p10 + 0.5, p01 + 0.5, p00 + 0.5
    odds_ratio = (a * d) / (b * c)
    rho = math.cos(math.pi / (1.0 + math.sqrt(odds_ratio)))
    return {"rho": round(rho, 4), "n": n, "odds_ratio": round(odds_ratio, 4),
            "p11": p11, "p10": p10, "p01": p01, "p00": p00,
            "method": "tetrachoric via Pearson cosine: cos(pi/(1+sqrt(OR)))"}


def price_combo(legs: Sequence[dict], rho: float | None) -> dict:
    """Price a combo from leg probabilities; print naive and dependence-adjusted side by side."""
    if not legs:
        return {"error": "no legs"}
    probs = [clamp(float(l["prob"]), 1e-6, 1 - 1e-6) for l in legs]
    naive = 1.0
    for p in probs:
        naive *= p
    priced = None
    if rho is not None:
        priced = probs[0]
        for p in probs[1:]:
            priced = joint_probability(priced, p, rho)
    fair_price = priced if priced is not None else None
    return {
        "legs": len(legs),
        "leg_probabilities": [round(p, 4) for p in probs],
        "naive_probability": round(naive, 6),
        "rho": rho,
        "rho_adjusted_probability": round(priced, 6) if priced is not None else None,
        "note": ("naive product assumes independence; the rho-adjusted value is the quoted price. "
                 "When rho is unavailable both stay unpublished beyond the naive product."
                 if rho is not None else
                 "insufficient joint sample to measure rho; only the naive product is shown"),
        "fair_price_dollars": round(fair_price, 4) if fair_price is not None else None,
    }
