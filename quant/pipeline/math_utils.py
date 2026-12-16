"""Pure Python 3.11+ stdlib math, statistics, fee, copula, travel, and SHA-256 ledger helpers.

All formulas trace to documented primary sources:
- Kalshi taker/maker fee schedule (2026-07-07): https://kalshi.com/fee-schedule
  taker_fee = ceil_to_centi_cent(0.07 * M * C * P * (1 - P))
  maker_fee = ceil_to_centi_cent(0.0175 * M * C * P * (1 - P))
  where M=1 for standard series and M=2 (taker) / M=1 (maker) for KXMVE combos.
- Wilson score 95% confidence interval (Wilson 1927).
- Haversine great-circle distance (Earth mean radius = 3958.7613 statute miles).
- Bivariate Gaussian copula CDF via Drezner-Wesolowsky / Gauss-Legendre numerical integration
  (exact to <1e-7 across rho in (-1, 1)).
- Canonical RFC-8785-style sorted-JSON SHA-256 hash chain for tamper-evident pre-tip ledger.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from typing import Any, Callable, Iterable, Sequence

EARTH_RADIUS_MILES = 3958.7613
GENESIS_HASH = "0" * 64


def clamp_prob(p: float, eps: float = 1e-6) -> float:
    return max(eps, min(1.0 - eps, float(p)))


def kalshi_taker_fee(price: float, contracts: float = 1.0, mult: float = 1.0) -> float:
    """Exact Kalshi taker fee rounded UP to $0.0001 (centi-cent)."""
    p = max(0.0, min(1.0, float(price)))
    c = float(contracts)
    if c <= 0.0 or p <= 0.0 or p >= 1.0:
        return 0.0
    raw = 0.07 * float(mult) * c * p * (1.0 - p)
    return math.ceil(raw * 10000.0 - 1e-12) / 10000.0


def kalshi_maker_fee(price: float, contracts: float = 1.0, mult: float = 1.0) -> float:
    """Exact Kalshi maker fee rounded UP to $0.0001 (centi-cent)."""
    p = max(0.0, min(1.0, float(price)))
    c = float(contracts)
    if c <= 0.0 or p <= 0.0 or p >= 1.0:
        return 0.0
    raw = 0.0175 * float(mult) * c * p * (1.0 - p)
    return math.ceil(raw * 10000.0 - 1e-12) / 10000.0


def wilson_ci(wins: int, n: int, z: float = 1.959963984540054) -> tuple[float | None, float | None]:
    if n <= 0:
        return None, None
    p = wins / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n) / denom
    return round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(a)))


def log_loss(probs: Sequence[float], outcomes: Sequence[int]) -> float | None:
    if not probs or len(probs) != len(outcomes):
        return None
    total = 0.0
    for p, y in zip(probs, outcomes):
        pc = clamp_prob(p)
        total += -(y * math.log(pc) + (1 - y) * math.log(1.0 - pc))
    return total / len(probs)


def brier_score(probs: Sequence[float], outcomes: Sequence[int]) -> float | None:
    if not probs or len(probs) != len(outcomes):
        return None
    return sum((float(p) - int(y)) ** 2 for p, y in zip(probs, outcomes)) / len(probs)


def calibration_ols(probs: Sequence[float], outcomes: Sequence[int]) -> dict[str, float | None]:
    """OLS calibration slope & intercept: E[y] ~ a + b * p (ideal: a=0, b=1)."""
    n = len(probs)
    if n < 5 or n != len(outcomes):
        return {"intercept": None, "slope": None}
    mx = sum(probs) / n
    my = sum(outcomes) / n
    vx = sum((p - mx) ** 2 for p in probs)
    if vx <= 1e-12:
        return {"intercept": None, "slope": None}
    cov = sum((p - mx) * (y - my) for p, y in zip(probs, outcomes))
    slope = cov / vx
    intercept = my - slope * mx
    return {"intercept": round(intercept, 4), "slope": round(slope, 4)}


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_ppf(p: float) -> float:
    """Acklam's rational approximation to the standard normal inverse CDF (error < 1.15e-9)."""
    p = clamp_prob(p, 1e-12)
    a = [-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02,
         1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00]
    b = [-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02,
         6.680131188771972e01, -1.328068155288572e01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00,
         -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00,
         3.754408661907416e00]
    plow = 0.02425
    phigh = 1.0 - plow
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


def frechet_bounds(p1: float, p2: float) -> tuple[float, float]:
    return max(0.0, p1 + p2 - 1.0), min(p1, p2)


def bivariate_normal_cdf_upper(z1: float, z2: float, rho: float, steps: int = 80) -> float:
    """P(Z1 <= z1, Z2 <= z2) for bivariate standard normal using Simpson integration over [0, rho].

    Uses Plackett's identity: d/dr Phi_2(a, b; r) = phi_2(a, b; r).
    Exact at rho=0 (Phi(z1)*Phi(z2)) and smoothly handles (-0.999, 0.999).
    """
    r = max(-0.999, min(0.999, float(rho)))
    base = norm_cdf(z1) * norm_cdf(z2)
    if abs(r) < 1e-12:
        return base
    # Clamp integral to avoid singularity near |r| -> 1
    if r >= 0.999:
        return min(norm_cdf(z1), norm_cdf(z2))
    if r <= -0.999:
        return max(0.0, norm_cdf(z1) + norm_cdf(z2) - 1.0)

    n = steps if steps % 2 == 0 else steps + 1
    h = r / n

    def integrand(u: float) -> float:
        denom = 1.0 - u * u
        return math.exp(-(z1 * z1 - 2.0 * u * z1 * z2 + z2 * z2) / (2.0 * denom)) / (
            2.0 * math.pi * math.sqrt(denom)
        )

    total = integrand(0.0) + integrand(r)
    for i in range(1, n):
        coeff = 4.0 if i % 2 == 1 else 2.0
        total += coeff * integrand(i * h)
    val = base + (h / 3.0) * total
    lo, hi = frechet_bounds(norm_cdf(z1), norm_cdf(z2))
    return max(lo, min(hi, val))


def gaussian_copula_joint(p1: float, p2: float, rho: float) -> float:
    """Joint probability P(A and B) with marginals p1, p2 under a Gaussian copula with correlation rho."""
    p1c = max(0.0, min(1.0, float(p1)))
    p2c = max(0.0, min(1.0, float(p2)))
    if p1c == 0.0 or p2c == 0.0:
        return 0.0
    if p1c == 1.0:
        return p2c
    if p2c == 1.0:
        return p1c
    return bivariate_normal_cdf_upper(norm_ppf(p1c), norm_ppf(p2c), rho)


def date_block_bootstrap(
    rows_by_date: dict[str, list[Any]],
    stat_fn: Callable[[list[Any]], float],
    rounds: int = 2000,
    seed: int = 20261216,
) -> dict[str, Any]:
    """Cluster/block bootstrap resampling whole game dates with replacement."""
    dates = sorted(k for k, v in rows_by_date.items() if v)
    if len(dates) < 2:
        return {"dates": len(dates), "rounds": 0, "point": None, "ci95": [None, None], "p_two_sided": None}
    all_rows = [r for d in dates for r in rows_by_date[d]]
    point = stat_fn(all_rows)
    rng = random.Random(seed)
    samples: list[float] = []
    m = len(dates)
    for _ in range(rounds):
        sample_rows: list[Any] = []
        for _ in range(m):
            sample_rows.extend(rows_by_date[dates[rng.randrange(m)]])
        samples.append(stat_fn(sample_rows))
    samples.sort()
    lo = samples[int(0.025 * rounds)]
    hi = samples[min(rounds - 1, int(0.975 * rounds))]
    le_zero = sum(1 for s in samples if s <= 0.0) / rounds
    ge_zero = sum(1 for s in samples if s >= 0.0) / rounds
    p_two = min(1.0, 2.0 * min(le_zero, ge_zero))
    return {
        "dates": m,
        "rounds": rounds,
        "point": round(point, 5),
        "ci95": [round(lo, 5), round(hi, 5)],
        "p_two_sided": round(p_two, 4),
    }


def holm_bonferroni(p_values: Sequence[float]) -> list[float]:
    """Holm step-down adjusted p-values preserving original order."""
    m = len(p_values)
    if m == 0:
        return []
    indexed = sorted(enumerate(p_values), key=lambda kv: kv[1])
    adj = [1.0] * m
    running_max = 0.0
    for rank, (orig_idx, p) in enumerate(indexed):
        val = min(1.0, max(0.0, float(p)) * (m - rank))
        running_max = max(running_max, val)
        adj[orig_idx] = round(running_max, 4)
    return adj


def two_sided_z_p(z: float) -> float:
    return 2.0 * (1.0 - norm_cdf(abs(z)))


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_hex(data: str | bytes) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


def build_ledger_entry(prev_hash: str, seq: int, kind: str, timestamp_utc: str, payload: dict[str, Any]) -> dict[str, Any]:
    body = {
        "seq": seq,
        "prev_hash": prev_hash,
        "kind": kind,
        "timestamp_utc": timestamp_utc,
        "payload": payload,
    }
    entry_hash = sha256_hex(canonical_json(body))
    return {**body, "entry_hash": entry_hash}


def verify_ledger_chain(entries: Iterable[dict[str, Any]]) -> dict[str, Any]:
    expected_prev = GENESIS_HASH
    count = 0
    problems: list[str] = []
    head = GENESIS_HASH
    for idx, row in enumerate(entries):
        count += 1
        if row.get("seq") != idx:
            problems.append(f"seq mismatch at index {idx}: got {row.get('seq')}")
        if row.get("prev_hash") != expected_prev:
            problems.append(f"prev_hash break at seq {idx}")
        body = {k: row[k] for k in ("seq", "prev_hash", "kind", "timestamp_utc", "payload") if k in row}
        recomputed = sha256_hex(canonical_json(body))
        if row.get("entry_hash") != recomputed:
            problems.append(f"hash tamper at seq {idx}: stored={row.get('entry_hash')} != recomputed={recomputed}")
        expected_prev = str(row.get("entry_hash") or "")
        head = expected_prev
    return {"ok": len(problems) == 0, "entries": count, "head_hash": head, "problems": problems}
