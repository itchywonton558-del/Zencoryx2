"""Backtest harness: strictly chronological, market-anchored, cost-aware.

Every result is reported against two baselines: the market price itself and a constant base rate.
A strategy that cannot beat the market's own log-loss is not interesting, no matter its ROI.
"""
from __future__ import annotations

import math
import random
from typing import Callable, Iterable, Sequence

from .fees import trade_fee_dollars
from .util import clamp, mean


# --------------------------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------------------------
def log_loss(pairs: Sequence[tuple[float, int]]) -> float | None:
    if not pairs:
        return None
    total = 0.0
    for p, y in pairs:
        p = clamp(p, 1e-9, 1 - 1e-9)
        total -= y * math.log(p) + (1 - y) * math.log(1 - p)
    return total / len(pairs)


def brier(pairs: Sequence[tuple[float, int]]) -> float | None:
    if not pairs:
        return None
    return sum((p - y) ** 2 for p, y in pairs) / len(pairs)


def _r(value, digits: int = 4):
    return round(value, digits) if value is not None else None


def calibration(pairs: Sequence[tuple[float, int]], bins: int = 10) -> list[dict]:
    buckets: list[list[tuple[float, int]]] = [[] for _ in range(bins)]
    for p, y in pairs:
        idx = min(bins - 1, max(0, int(p * bins)))
        buckets[idx].append((p, y))
    rows = []
    for i, bucket in enumerate(buckets):
        if not bucket:
            continue
        rows.append({
            "bin": f"{i / bins:.1f}-{(i + 1) / bins:.1f}",
            "n": len(bucket),
            "mean_predicted": round(mean(p for p, _ in bucket), 4),
            "observed": round(sum(y for _, y in bucket) / len(bucket), 4),
        })
    return rows


def auc(pairs: Sequence[tuple[float, int]]) -> float | None:
    pos = [p for p, y in pairs if y == 1]
    neg = [p for p, y in pairs if y == 0]
    if not pos or not neg:
        return None
    wins = 0.0
    for a in pos:
        for b in neg:
            wins += 1.0 if a > b else 0.5 if a == b else 0.0
    return wins / (len(pos) * len(neg))


def max_drawdown(equity: Sequence[float]) -> float:
    peak = -math.inf
    worst = 0.0
    for value in equity:
        peak = max(peak, value)
        if peak > 0:
            worst = min(worst, (value - peak) / peak)
    return worst


def bootstrap_ci(values: Sequence[float], *, iters: int = 2000, seed: int = 42,
                 alpha: float = 0.05) -> dict:
    if not values:
        return {"mean": None, "low": None, "high": None, "n": 0}
    rng = random.Random(seed)
    n = len(values)
    means = []
    for _ in range(iters):
        means.append(sum(values[rng.randrange(n)] for _ in range(n)) / n)
    means.sort()
    lo = means[int(alpha / 2 * iters)]
    hi = means[int((1 - alpha / 2) * iters) - 1]
    return {"mean": round(sum(values) / n, 6), "low": round(lo, 6), "high": round(hi, 6),
            "n": n, "method": f"{iters} resamples, seed {seed}"}


def binomial_pvalue(k: int, n: int, p0: float = 0.5) -> float | None:
    """Two-sided exact binomial test (no SciPy)."""
    if n <= 0:
        return None
    def pmf(i: int) -> float:
        return math.comb(n, i) * (p0 ** i) * ((1 - p0) ** (n - i))
    observed = pmf(k)
    total = sum(pmf(i) for i in range(n + 1) if pmf(i) <= observed + 1e-12)
    return min(1.0, total)


def benjamini_hochberg(pvals: Sequence[tuple[str, float]], alpha: float = 0.10) -> list[dict]:
    """Multiple-testing correction across strategies; returns per-strategy decisions."""
    items = sorted(pvals, key=lambda x: x[1])
    m = len(items)
    out = []
    threshold_index = -1
    for i, (_, p) in enumerate(items, start=1):
        if p <= alpha * i / m:
            threshold_index = i
    for i, (name, p) in enumerate(items, start=1):
        out.append({"strategy": name, "p_value": round(p, 6),
                    "rank": i, "reject_null": i <= threshold_index,
                    "bh_threshold": round(alpha * i / m, 6)})
    return out


# --------------------------------------------------------------------------------------------
# Walk-forward evaluation
# --------------------------------------------------------------------------------------------
def chronological_split(rows: Sequence[dict], train_frac: float = 0.6,
                        val_frac: float = 0.2) -> dict:
    ordered = sorted(rows, key=lambda r: r["ts"])
    n = len(ordered)
    i1 = int(n * train_frac)
    i2 = int(n * (train_frac + val_frac))
    return {"train": ordered[:i1], "validation": ordered[i1:i2], "test": ordered[i2:]}


def walk_forward(rows: Sequence[dict], fit_predict: Callable[[Sequence[dict], dict], float | None],
                 *, folds: int = 4) -> list[dict]:
    """Expanding-window evaluation. Each fold predicts the next block using only prior rows."""
    ordered = sorted(rows, key=lambda r: r["ts"])
    n = len(ordered)
    if n < folds + 2:
        return []
    block = n // (folds + 1)
    results = []
    for f in range(folds):
        cut = block * (f + 1)
        train = ordered[:cut]
        test = ordered[cut:cut + block]
        preds = []
        for row in test:
            p = fit_predict(train, row)
            if p is None:
                continue
            preds.append((clamp(p, 1e-9, 1 - 1e-9), int(row["outcome"])))
        if preds:
            results.append({
                "fold": f + 1,
                "train_n": len(train),
                "test_n": len(preds),
                "log_loss": round(log_loss(preds) or 0.0, 6),
                "brier": round(brier(preds) or 0.0, 6),
            })
    return results


def evaluate_predictions(rows: Sequence[dict], *, bankroll: float = 1000.0,
                         min_edge: float = 0.03) -> dict:
    """Compare model vs. market on the same rows and price the edge after fees.

    ``rows`` items: ``{ts, p_model, p_market, outcome, price, contracts?}``.
    """
    model_pairs = [(float(r["p_model"]), int(r["outcome"])) for r in rows if r.get("p_model") is not None]
    market_pairs = [(float(r["p_market"]), int(r["outcome"])) for r in rows if r.get("p_market") is not None]
    equity = [bankroll]
    stakes = []
    for r in rows:
        p = r.get("p_model")
        price = r.get("price")
        if p is None or price is None:
            continue
        edge = p - price
        if abs(edge) < min_edge:
            continue
        contracts = r.get("contracts") or max(1.0, round(bankroll * 0.02 / max(price, 0.01), 2))
        side_yes = edge > 0
        price_paid = price if side_yes else 1.0 - price
        outcome = int(r["outcome"])
        won = outcome == 1 if side_yes else outcome == 0
        fee = float(trade_fee_dollars(price_paid, contracts))
        pnl = (contracts * (1.0 - price_paid) - fee) if won else (-contracts * price_paid - fee)
        stakes.append(float(pnl))
        equity.append(equity[-1] + float(pnl))
    wins = sum(1 for v in stakes if v > 0)
    return {
        "n": len(rows),
        "n_bets": len(stakes),
        "model": {
            "log_loss": _r(log_loss(model_pairs), 6) if model_pairs else None,
            "brier": _r(brier(model_pairs), 6) if model_pairs else None,
            "auc": _r(auc(model_pairs)) if model_pairs else None,
            "calibration": calibration(model_pairs),
        },
        "market_baseline": {
            "log_loss": _r(log_loss(market_pairs), 6) if market_pairs else None,
            "brier": _r(brier(market_pairs), 6) if market_pairs else None,
            "auc": _r(auc(market_pairs)) if market_pairs else None,
        },
        "beats_market": _beats(model_pairs, market_pairs),
        "trading": {
            "net_pnl": round(sum(stakes), 4),
            "roi": round(sum(stakes) / bankroll, 6) if bankroll else None,
            "hit_rate": round(wins / len(stakes), 4) if stakes else None,
            "max_drawdown": round(max_drawdown(equity), 4),
            "bootstrap": bootstrap_ci(stakes),
            "p_value_vs_coinflip": binomial_pvalue(wins, len(stakes)) if stakes else None,
            "fees_modeled": "Kalshi taker schedule 0.07*C*P*(1-P), rounded up",
        },
    }


def _beats(model_pairs, market_pairs) -> bool | None:
    if not model_pairs or not market_pairs:
        return None
    return log_loss(model_pairs) < log_loss(market_pairs)


def promote_or_reject(metrics: dict, *, min_bets: int, alpha: float = 0.10) -> dict:
    checks = [
        ("beats market log-loss", metrics.get("beats_market") is True),
        ("enough resolved bets", metrics.get("n_bets", 0) >= min_bets),
        ("positive net P&L after fees", (metrics.get("trading") or {}).get("net_pnl", 0) > 0),
        ("bootstrap low bound positive",
         ((metrics.get("trading") or {}).get("bootstrap") or {}).get("low", -1) > 0),
        ("not a coin flip", ((metrics.get("trading") or {}).get("p_value_vs_coinflip") or 1) <= alpha),
    ]
    return {"checks": [{"check": c, "passed": bool(ok)} for c, ok in checks],
            "promote": all(ok for _, ok in checks)}
