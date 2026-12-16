"""Chronological walk-forward validation harness & 6-gate strategy evaluator.

Used strictly on verified historical out-of-sample rows (and synthetic test fixtures
inside tests/). Never mixes synthetic data into production dashboard outputs.
"""

from __future__ import annotations

import math
import random
from typing import Any

from pipeline.models import log_loss


def brier_score(y_true: list[int], probs: list[float]) -> float:
    return sum((p - y) ** 2 for y, p in zip(y_true, probs)) / len(y_true)


def max_drawdown(returns: list[float], initial_bankroll: float = 1.0) -> float:
    eq = initial_bankroll
    peak = eq
    mdd = 0.0
    for r in returns:
        eq += r
        peak = max(peak, eq)
        dd = (peak - eq) / peak if peak > 0 else 0.0
        mdd = max(mdd, dd)
    return mdd


def bootstrap_mean_ci(values: list[float], n_boot: int = 500, seed: int = 42) -> tuple[float, float]:
    if not values:
        return (0.0, 0.0)
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(rng.choice(values) for _ in range(n)) / n for _ in range(n_boot))
    return (means[int(0.025 * n_boot)], means[int(0.975 * n_boot)])


def permutation_pvalue_roi(stakes: list[float], profits: list[float], n_perm: int = 500, seed: int = 42) -> float:
    """One-sided sign-flip permutation test against zero mean edge."""
    total_stake = sum(stakes)
    if total_stake <= 0 or not profits:
        return 1.0
    obs = sum(profits) / total_stake
    rng = random.Random(seed)
    ge = 0
    for _ in range(n_perm):
        sim = sum((p if rng.random() < 0.5 else -p) for p in profits) / total_stake
        if sim >= obs - 1e-12:
            ge += 1
    return (ge + 1) / (n_perm + 1)


def benjamini_hochberg(p_values: list[float], alpha: float = 0.05) -> list[dict[str, Any]]:
    """Benjamini-Hochberg FDR adjustment across M candidate strategies."""
    m = len(p_values)
    indexed = sorted(enumerate(p_values), key=lambda x: x[1])
    adj = [1.0] * m
    running_min = 1.0
    for rank_rev in range(m, 0, -1):
        orig_idx, p = indexed[rank_rev - 1]
        val = min(running_min, p * m / rank_rev)
        running_min = val
        adj[orig_idx] = min(1.0, val)
    return [{"p_raw": round(p, 4), "q_fdr": round(q, 4), "reject": q <= alpha} for p, q in zip(p_values, adj)]


def evaluate_strategy_gates(
    prereg: dict[str, Any],
    oos_rows: list[dict[str, Any]],
    prereg_sha256: str,
    folds_completed: int = 0,
    fdr_q: float | None = None,
) -> dict[str, Any]:
    """Evaluate all 6 validation gates + luck/sample guard for a strategy."""
    n = len(oos_rows)
    th = prereg["thresholds"]
    min_n = th.get("min_oos_sample_bets", 100)
    min_folds = th.get("min_walk_forward_folds", 5)

    if n > 0:
        y = [int(r["y"]) for r in oos_rows]
        pm = [float(r["p_model"]) for r in oos_rows]
        pk = [float(r["p_market"]) for r in oos_rows]
        stakes = [float(r["stake"]) for r in oos_rows]
        profits = [float(r["profit_net"]) for r in oos_rows]
        m_ll = log_loss(y, pm)
        k_ll = log_loss(y, pk)
        brier = brier_score(y, pm)
        roi = sum(profits) / sum(stakes) if sum(stakes) > 0 else 0.0
        ci_lo, ci_hi = bootstrap_mean_ci([pr / st for pr, st in zip(profits, stakes) if st > 0])
        mdd = max_drawdown(profits, initial_bankroll=max(1.0, sum(stakes) * 0.25))
        pval = permutation_pvalue_roi(stakes, profits)
        luck_blocked_cnt = sum(1 for r in oos_rows if r.get("luck_outside_band"))
    else:
        m_ll = k_ll = brier = roi = ci_lo = ci_hi = mdd = pval = None
        luck_blocked_cnt = 0

    gates = {
        "G1_preregistered": bool(prereg_sha256),
        "G2_oos_sample_and_folds": n >= min_n and folds_completed >= min_folds,
        "G3_beats_market_logloss": (m_ll is not None and k_ll is not None and m_ll < k_ll),
        "G4_positive_roi_net_costs": (roi is not None and ci_lo is not None and roi > 0.0 and ci_lo > 0.0),
        "G5_fdr_skill_vs_luck": (fdr_q is not None and fdr_q <= th.get("fdr_alpha", 0.05)),
        "G6_no_luck_band_leakage": n > 0 and luck_blocked_cnt == 0,
    }
    passed = sum(1 for v in gates.values() if v)
    eligible = all(gates.values())

    return {
        "strategy_id": prereg["strategy_id"],
        "name": prereg["name"],
        "category": prereg["category"],
        "prereg_sha256": prereg_sha256,
        "source_url": prereg["source_url"],
        "n_oos": n,
        "min_oos": min_n,
        "folds_completed": folds_completed,
        "model_log_loss": round(m_ll, 4) if m_ll is not None else None,
        "market_log_loss": round(k_ll, 4) if k_ll is not None else None,
        "brier": round(brier, 4) if brier is not None else None,
        "roi_net": round(roi, 4) if roi is not None else None,
        "roi_ci_low": round(ci_lo, 4) if ci_lo is not None else None,
        "roi_ci_high": round(ci_hi, 4) if ci_hi is not None else None,
        "max_drawdown": round(mdd, 4) if mdd is not None else None,
        "p_value": round(pval, 4) if pval is not None else None,
        "q_fdr": round(fdr_q, 4) if fdr_q is not None else None,
        "gates": gates,
        "gates_passed": passed,
        "gates_total": len(gates),
        "bet_surface_eligible": eligible,
        "status": "QUALIFIED (DEMO ONLY)" if eligible else f"GATED — {'INSUFFICIENT OOS (N=0)' if n == 0 else 'FAILED GATES'}",
    }
