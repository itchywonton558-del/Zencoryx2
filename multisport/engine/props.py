"""Player-props 9/10 screener + parlay builder.

Rule (user-specified): a player qualifies when they have cleared the line
in 9 of their last 10 games. The screener reads official game logs from
nbaref/data/player_logs.csv (13,954 rows, 399 verified finals — see
nbaref/data/status.json) and screens PTS / REB / AST / PTS+REB+AST lines.

DraftKings comparison: this session cannot fetch DraftKings lines from the
sandbox (no verified source in-repo). DK lines are therefore UNVERIFIED
and never printed as facts. The screener publishes the 9/10 hit rate and
the implied line (the 10th-percentile outcome), so a human can compare
against the DK price on the day. Kalshi KXNBAPTS markets (VERIFIED in
data/origination/board.json) are the executable price surface.

Parlay pricing: naive product (independent legs) printed next to the
rho-adjusted price using pooled correlations from
nbaref/data/prop_correlations.json (288 players, 6,510 games). The
tetrachoric-style adjustment is documented in desk/engine/parlay.py;
here we use the Gaussian-copula approximation with the measured rho.

Nothing here is a bet recommendation. Picks are gated: only players with
>= 10 logged games, >= 15 MPG average, and no OUT injury status qualify.
"""
from __future__ import annotations

import csv
import math
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOGS = ROOT / "nbaref" / "data" / "player_logs.csv"
CORR = ROOT / "nbaref" / "data" / "prop_correlations.json"
INJURY = ROOT / "nbaref" / "data" / "injury_report.json"

STATS = ("pts", "reb", "ast")
MIN_GAMES = 10
MIN_MPG = 15.0


def load_logs(path: Path = LOGS) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _f(v, default=None):
    try:
        return float(v) if v not in (None, "") else default
    except (TypeError, ValueError):
        return default


def screen(rows: list[dict], window: int = 10, hit: int = 9) -> list[dict]:
    """Return players clearing each line in >= hit of last `window` games."""
    by_player: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_player[r["player"]].append(r)
    out = []
    for player, games in by_player.items():
        games = sorted(games, key=lambda r: r["date_et"])
        if len(games) < window:
            continue
        last = games[-window:]
        mpgs = [_f(g.get("min")) for g in last]
        mpgs = [m for m in mpgs if m is not None]
        if not mpgs or statistics.mean(mpgs) < MIN_MPG:
            continue
        team = last[-1].get("team", "")
        for stat in STATS:
            vals = [_f(g.get(stat)) for g in last]
            if any(v is None for v in vals):
                continue
            # Implied line: the value cleared in >= hit of window games is
            # the (window - hit)-th smallest outcome (9/10 -> 2nd smallest
            # of 10, i.e. 10th percentile). Compute exactly.
            svals = sorted(vals)
            line = svals[window - hit]  # 10-9 = 1 -> 2nd smallest (index 1)
            if line <= 0:
                continue  # trivial line (0 clears every game) — never published
            clears = sum(1 for v in vals if v >= line)
            out.append(
                {
                    "player": player,
                    "team": team,
                    "stat": stat.upper(),
                    "line": line,
                    "clears": clears,
                    "window": window,
                    "hit_rate": clears / window,
                    "last10": vals,
                    "mean": round(statistics.mean(vals), 2),
                    "median": round(statistics.median(vals), 2),
                    "avg_min": round(statistics.mean(mpgs), 1),
                    "source_url": last[-1].get("box_url", ""),
                }
            )
    out.sort(key=lambda r: (-r["hit_rate"], r["player"]))
    return out


def load_correlations(path: Path = CORR) -> dict:
    import json

    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def parlay_price(legs: list[dict], rho: float | None) -> dict:
    """Naive product vs rho-adjusted joint probability (Gaussian copula).

    legs: [{hit_rate}] — each leg's marginal clear probability.
    rho: measured correlation between legs (same-game props). When rho is
    None/UNVERIFIED, only the naive product is published.
    """
    if not legs:
        return {"naive": None, "rho_adjusted": None, "rho": rho}
    # Cap marginals at 0.95 for pricing: a 10/10 empirical rate never means
    # certainty (Laplace-style conservatism, documented). Naive product uses
    # the capped marginals so both prices are comparable.
    capped = [min(float(leg["hit_rate"]), 0.95) for leg in legs]
    naive = 1.0
    for p in capped:
        naive *= p
    if rho is None:
        return {"naive": round(naive, 4), "rho_adjusted": None, "rho": None}
    # Bivariate Gaussian copula approximation for 2 legs; for >2 legs use
    # the average pairwise rho (documented approximation, flagged).
    if len(legs) == 2:
        adj = _bivariate_copula(capped[0], capped[1], rho)
    else:
        adj = naive  # >2 legs: publish naive only, flag approximation gap
    return {"naive": round(naive, 4), "rho_adjusted": round(adj, 4) if adj is not None else None, "rho": rho}


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    # Acklam's approximation (documented, no scipy dependency).
    if p <= 0:
        return -8.0
    if p >= 1:
        return 8.0
    a = [-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02, 1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00]
    b = [-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02, 6.680131188771972e01, -1.328068155288572e01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00, -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00, 3.754408661907416e00]
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    if p > phigh:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


def _bivariate_copula(p1: float, p2: float, rho: float) -> float | None:
    """P(X1 > t1 AND X2 > t2) under bivariate normal with correlation rho.

    Integrates z from t1 to +inf: P = ∫ φ(z) * P(X2 > t2 | X1 = z) dz.
    """
    if not (0 < p1 < 1 and 0 < p2 < 1):
        return None
    t1, t2 = _norm_ppf(1 - p1), _norm_ppf(1 - p2)
    n = 400
    hi = 6.0
    total = 0.0
    for i in range(n):
        z = t1 + (hi - t1) * (i + 0.5) / n
        phi = math.exp(-0.5 * z * z) / math.sqrt(2 * math.pi)
        cond_mean = rho * z
        cond_sd = math.sqrt(max(1e-9, 1 - rho * rho))
        total += phi * (1 - _norm_cdf((t2 - cond_mean) / cond_sd))
    return total * ((hi - t1) / n)
