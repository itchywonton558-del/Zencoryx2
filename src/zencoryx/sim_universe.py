"""Shared SIMULATED universe: team strengths that generate outcomes.

The possession model's inputs ARE the data-generating process (plus small
noise), so the backtest has a real signal to find. This validates the
machinery end-to-end; it does NOT represent real NBA edges (labeled
simulated everywhere it surfaces).
"""
from __future__ import annotations

import random
from typing import Any

from .model.estimators import PossessionEstimator, spread_prob, total_prob

_STRENGTHS: dict[str, dict] | None = None


def strengths() -> dict[str, dict]:
    """Deterministic per-team ortg/drtg/pace (seeded once)."""
    global _STRENGTHS
    if _STRENGTHS is None:
        from .kalshi.sim_feed import TEAMS
        rng = random.Random(1234)
        s: dict[str, dict] = {}
        for tri, _ in TEAMS:
            ortg = 112 + rng.uniform(-6, 6)
            s[tri] = {"ortg": ortg, "drtg": ortg + rng.uniform(-4, 4),
                      "pace": 100 + rng.uniform(-4, 4)}
        _STRENGTHS = s
    return _STRENGTHS


def estimator() -> PossessionEstimator:
    return PossessionEstimator(strengths())


def true_home_prob(home: str, visitor: str, rng: random.Random | None = None,
                   noise_sd: float = 0.03) -> float:
    p, _ = estimator().predict(home, visitor)
    if p is None:
        return 0.5
    if rng is not None:
        p += rng.gauss(0.0, noise_sd)
    return min(0.99, max(0.01, p))


def true_spread_prob(home: str, visitor: str, listed: float,
                     rng: random.Random | None = None,
                     noise_sd: float = 0.04) -> float:
    _, d = estimator().predict(home, visitor)
    exp_margin = d.get("expected_margin")
    if exp_margin is None:
        return 0.5
    if rng is not None:
        exp_margin += rng.gauss(0.0, noise_sd * 11.5)
    p = spread_prob(exp_margin, listed)
    return min(0.99, max(0.01, p))


def true_total_prob(home: str, visitor: str, line: float,
                    rng: random.Random | None = None,
                    noise_sd: float = 0.04) -> float:
    _, d = estimator().predict(home, visitor)
    exp_total = d.get("expected_total")
    if exp_total is None:
        return 0.5
    if rng is not None:
        exp_total += rng.gauss(0.0, noise_sd * 12.5)
    p = total_prob(exp_total, line)
    return min(0.99, max(0.01, p))
