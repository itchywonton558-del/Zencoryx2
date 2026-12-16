"""Robustness gates and critique for the market-efficiency lab.

Every number published by the lab passes through these gates. A hypothesis is
only ever reported as ``pass`` when all of its gates pass; otherwise it is
``rejected`` or ``insufficient_data`` and the reason is published next to it.
"""
from __future__ import annotations

import math
import random
from statistics import mean


def brier(probs: list[float], outcomes: list[int]) -> float | None:
    if not probs or len(probs) != len(outcomes):
        return None
    s = 0.0
    for p, y in zip(probs, outcomes):
        p = min(0.9999, max(0.0001, p))
        s += (p - y) ** 2
    return s / len(probs)


def logloss(probs: list[float], outcomes: list[int]) -> float | None:
    if not probs or len(probs) != len(outcomes):
        return None
    s = 0.0
    for p, y in zip(probs, outcomes):
        p = min(0.9999, max(0.0001, p))
        s += -(y * math.log(p) + (1 - y) * math.log(1 - p))
    return s / len(probs)


def binom_z(wins: int, n: int, p0: float) -> float | None:
    """One-sample binomial z-score of the win rate against an implied probability."""
    if n <= 0 or not (0 < p0 < 1):
        return None
    p = wins / n
    return (p - p0) / math.sqrt(p0 * (1 - p0) / n)


def binom_ci(wins: int, n: int, z: float = 1.959964) -> tuple[float, float] | None:
    """Wilson score interval for a proportion."""
    if n <= 0:
        return None
    p = wins / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def bootstrap_mean_ci(values: list[float], draws: int = 2000, seed: int = 20261216,
                      z: float = 1.959964) -> tuple[float, float] | None:
    """Non-parametric bootstrap CI for the mean (fixed seed -> reproducible)."""
    if not values:
        return None
    rng = random.Random(seed)
    n = len(values)
    means = sorted(mean(rng.choice(values) for _ in range(n)) for _ in range(draws))
    lo = means[int((1 - 0.95) / 2 * draws)]
    hi = means[min(draws - 1, int((1 + 0.95) / 2 * draws))]
    return (round(lo, 6), round(hi, 6))


def time_split(values: list[float], frac: float = 0.7) -> tuple[list[float], list[float]]:
    """Deterministic chronological split (no shuffling -> no look-ahead)."""
    k = int(len(values) * frac)
    return values[:k], values[k:]


def bonferroni(alpha: float, m: int) -> float:
    """Family-wise alpha after Bonferroni correction for m hypotheses."""
    return alpha / max(1, m)


def fee_break_even(gross_pnl_per_contract: float) -> float:
    """Maximum total fee per contract (dollars) at which net ROI is still >= 0."""
    return gross_pnl_per_contract


def luck_z(residuals: list[float]) -> float | None:
    """z-score of the mean residual against its own standard error.

    Used as the noise-band test: a strategy whose mean residual is inside
    +/-2 standard errors is indistinguishable from luck.
    """
    if len(residuals) < 2:
        return None
    m = mean(residuals)
    var = sum((r - m) ** 2 for r in residuals) / (len(residuals) - 1)
    se = math.sqrt(var / len(residuals))
    if se == 0:
        return None
    return m / se


def critique(name: str, *, n: int, net_roi: float | None, z: float | None,
             oos_roi: float | None, gross_roi: float | None,
             min_n: int, luck: float | None = None,
             extra: list[str] | None = None) -> dict:
    """Apply the standard critique and return a structured verdict."""
    findings: list[dict] = []

    def add(gate: str, ok: bool | None, detail: str):
        findings.append({"gate": gate, "ok": bool(ok) if ok is not None else None,
                         "detail": detail})

    add("sample_size", n >= min_n, f"n={n} (min {min_n})")
    if net_roi is None:
        add("net_roi", None, "no observations")
    else:
        add("net_roi", net_roi > 0, f"net ROI/contract = {net_roi:+.4f}")
    if z is None:
        add("z_score", None, "not computable")
    else:
        add("z_score", z >= 1.96, f"z = {z:+.2f} (need >= 1.96)")
    if oos_roi is None:
        add("out_of_sample", None, "no out-of-sample tail")
    else:
        add("out_of_sample", oos_roi > 0, f"OOS ROI/contract = {oos_roi:+.4f}")
    if gross_roi is not None and net_roi is not None:
        drag = gross_roi - net_roi
        add("fee_drag", drag < abs(gross_roi) * 0.5 + 1e-9,
            f"fees consume {drag:+.4f} of {gross_roi:+.4f} gross")
    if luck is not None:
        add("luck_band", abs(luck) < 2.0, f"luck z = {luck:+.2f} (need |z| < 2)")
    for e in extra or []:
        findings.append({"gate": "note", "ok": None, "detail": e})

    failed = [f for f in findings if f["ok"] is False]
    blocked = [f for f in findings if f["ok"] is None]
    failed_gates = {f["gate"] for f in failed}
    if failed and not blocked:
        status = "rejected"
    elif failed and blocked:
        # a sample that is merely too small is "insufficient data", not a refutation
        status = "insufficient_data" if failed_gates <= {"sample_size"} else "rejected"
    elif blocked:
        status = "insufficient_data"
    else:
        status = "pass"
    return {"name": name, "status": status, "findings": findings,
            "failed": [f["gate"] for f in failed],
            "missing": [f["gate"] for f in blocked]}
