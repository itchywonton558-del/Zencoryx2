"""Preregistered screening, walk-forward evaluation, and luck controls."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import math
import random
from statistics import NormalDist
from typing import Any, Iterable, Optional, Sequence

from .ledger import protocol_digest
from .models import american_implied_probability, parse_timestamp


def no_vig_probability(odds_a: int, odds_b: int) -> float:
    """Normalize a two-way price to remove the displayed overround."""

    raw_a = american_implied_probability(odds_a)
    raw_b = american_implied_probability(odds_b)
    total = raw_a + raw_b
    if total <= 0:
        raise ValueError("invalid two-way market")
    return raw_a / total


def profit_per_unit(american_odds: int, won: bool, fee_per_unit: float = 0.0) -> float:
    american_implied_probability(american_odds)
    if not 0 <= fee_per_unit < 1:
        raise ValueError("fee_per_unit must be in [0, 1)")
    if won:
        gross = american_odds / 100.0 if american_odds > 0 else 100.0 / abs(american_odds)
        return gross - fee_per_unit
    return -1.0 - fee_per_unit


def exact_binomial_upper_tail(successes: int, trials: int, probability: float) -> float:
    """P(X >= successes), used descriptively rather than as proof of edge."""

    if not 0 <= successes <= trials or trials < 0:
        raise ValueError("invalid binomial counts")
    if not 0 <= probability <= 1:
        raise ValueError("invalid binomial probability")
    return sum(math.comb(trials, k) * probability**k * (1 - probability) ** (trials - k) for k in range(successes, trials + 1))


def last_ten_screen(row: dict, family_size: int = 1, alpha: float = 0.05) -> dict:
    """Describe a 9/10 history; never promote it to a validated pick."""

    cleared = row.get("cleared_last_10")
    sample_size = row.get("sample_size")
    if not isinstance(cleared, int) or isinstance(cleared, bool) or not isinstance(sample_size, int) or isinstance(sample_size, bool):
        return {"screen_eligible": False, "reason": "last-ten counts are missing", "validated_pick": False}
    if sample_size != 10 or not 0 <= cleared <= 10:
        return {"screen_eligible": False, "reason": "exactly ten ordered results are required", "validated_pick": False}
    if family_size < 1 or not 0 < alpha < 1:
        raise ValueError("invalid family size or alpha")
    raw_p = exact_binomial_upper_tail(cleared, 10, 0.5)
    adjusted_p = min(1.0, raw_p * family_size)
    # Descriptive normal approximation only; the exact tail above is authoritative.
    luck_z = (cleared - 5.0) / math.sqrt(10 * 0.5 * 0.5)
    return {
        "screen_eligible": cleared >= 9,
        "screen_only": True,
        "validated_pick": False,
        "cleared_last_10": cleared,
        "sample_size": sample_size,
        "null_probability": 0.5,
        "raw_binomial_p": raw_p,
        "bonferroni_p": adjusted_p,
        "family_size": family_size,
        "luck_z_descriptive": luck_z,
        "passes_luck_screen": cleared >= 9 and adjusted_p <= alpha,
        "reason": "historical clearance is selected in-sample and is not prospective evidence",
    }


def bonferroni_adjust(p_values: Sequence[float]) -> list[float]:
    if not p_values:
        return []
    if any(isinstance(p, bool) or not isinstance(p, (int, float)) or not 0 <= p <= 1 for p in p_values):
        raise ValueError("p-values must be between zero and one")
    family = len(p_values)
    return [min(1.0, float(p) * family) for p in p_values]


def _percentile(sorted_values: Sequence[float], probability: float) -> float:
    if not sorted_values:
        raise ValueError("cannot take percentile of empty sequence")
    position = (len(sorted_values) - 1) * probability
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return float(sorted_values[lower])
    weight = position - lower
    return float(sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight)


def block_bootstrap(
    values: Sequence[float],
    block_size: int = 5,
    iterations: int = 2000,
    seed: int = 20261218,
) -> dict:
    """Circular block bootstrap for a mean and a one-sided luck p-value.

    Blocks preserve short-range dependence. The p-value resamples centered
    values under H0: mean <= 0; it is not a substitute for prospective sampling.
    """

    if not values:
        raise ValueError("bootstrap requires observations")
    if block_size < 1 or iterations < 99:
        raise ValueError("invalid bootstrap configuration")
    numeric = [float(value) for value in values]
    if any(not math.isfinite(value) for value in numeric):
        raise ValueError("bootstrap values must be finite")
    count = len(numeric)
    block_size = min(block_size, count)
    observed = sum(numeric) / count
    centered = [value - observed for value in numeric]
    rng = random.Random(seed)
    boot_means = []
    null_exceedances = 0
    blocks = math.ceil(count / block_size)
    for _ in range(iterations):
        sample = []
        null_sample = []
        for _ in range(blocks):
            start = rng.randrange(count)
            for offset in range(block_size):
                index = (start + offset) % count
                sample.append(numeric[index])
                null_sample.append(centered[index])
        sample = sample[:count]
        null_sample = null_sample[:count]
        boot_means.append(sum(sample) / count)
        null_mean = sum(null_sample) / count
        if null_mean >= observed:
            null_exceedances += 1
    boot_means.sort()
    return {
        "observed_mean": observed,
        "lower_95": _percentile(boot_means, 0.025),
        "upper_95": _percentile(boot_means, 0.975),
        "one_sided_p": (1 + null_exceedances) / (iterations + 1),
        "iterations": iterations,
        "block_size": block_size,
        "seed": seed,
    }


def _valid_backtest_row(row: dict) -> bool:
    required = ("available_at", "event_at", "settled_at", "american_odds", "outcome")
    if any(field not in row for field in required):
        return False
    try:
        available = parse_timestamp(row["available_at"])
        event = parse_timestamp(row["event_at"])
        settled = parse_timestamp(row["settled_at"])
        american_implied_probability(row["american_odds"])
    except (ValueError, TypeError):
        return False
    return available < event <= settled and row["outcome"] in {0, 1} and not isinstance(row["outcome"], bool)


def walk_forward(
    rows: Sequence[dict],
    strategy: dict,
    fold_count: int = 5,
    min_train_rows: int = 20,
    bootstrap_iterations: int = 2000,
) -> dict:
    """Forward-chaining evaluation of a fixed, preregistered threshold rule.

    No parameters are fit. Each test row must have features available before
    its event. Training rows must have settled before the test fold begins.
    Fold assignment uses event time, never a random shuffle.
    """

    strategy_id = str(strategy.get("strategy_id") or "")
    if not strategy_id:
        raise ValueError("strategy_id is required")
    protocol_hash = protocol_digest(strategy)
    min_edge = float(strategy.get("min_edge", 0.03))
    max_disagreement = float(strategy.get("max_disagreement", 0.03))
    fee = float(strategy.get("fee_per_unit", 0.0))
    if not 0 <= min_edge < 1 or not 0 <= max_disagreement < 1 or not 0 <= fee < 1:
        raise ValueError("invalid strategy thresholds")
    if fold_count < 2 or min_train_rows < 1:
        raise ValueError("invalid walk-forward configuration")

    valid = [dict(row) for row in rows if _valid_backtest_row(row)]
    rejected = len(rows) - len(valid)
    valid.sort(key=lambda row: (row["event_at"], row["available_at"], row.get("market_id", "")))
    if len(valid) < min_train_rows + fold_count:
        return {
            "strategy_id": strategy_id,
            "protocol_hash": protocol_hash,
            "status": "insufficient_data",
            "promotion_eligible": False,
            "rows": len(valid),
            "rejected_rows": rejected,
            "folds": [],
        }

    # The first min_train_rows are history only. Remaining rows are split into
    # contiguous forward test folds; no future outcome enters an earlier fold.
    test_rows = valid[min_train_rows:]
    actual_folds = min(fold_count, len(test_rows))
    fold_size = math.ceil(len(test_rows) / actual_folds)
    folds = []
    all_returns = []
    for fold_index in range(actual_folds):
        start = fold_index * fold_size
        test = test_rows[start : start + fold_size]
        if not test:
            continue
        fold_start = min(parse_timestamp(row["event_at"]) for row in test)
        train = [row for row in valid[: min_train_rows + start] if parse_timestamp(row["settled_at"]) <= fold_start]
        if len(train) < min_train_rows:
            folds.append({
                "fold": fold_index + 1,
                "train_rows_eligible": len(train),
                "test_rows": len(test),
                "bets": 0,
                "roi": None,
                "returns": [],
                "bet_records": [],
                "fold_start": fold_start.isoformat().replace("+00:00", "Z"),
                "status": "insufficient_settled_history",
            })
            continue
        returns = []
        bets = []
        rejected_fold = 0
        for row in test:
            try:
                a = float(row["estimator_a"])
                b = float(row["estimator_b"])
                market = float(row["market_probability"])
            except (KeyError, TypeError, ValueError):
                rejected_fold += 1
                continue
            if not all(0 <= value <= 1 and math.isfinite(value) for value in (a, b, market)):
                rejected_fold += 1
                continue
            estimate = (a + b) / 2
            if abs(a - b) > max_disagreement or estimate - market < min_edge:
                continue
            won = bool(row["outcome"])
            result = profit_per_unit(row["american_odds"], won, fee)
            returns.append(result)
            all_returns.append(result)
            bets.append({"market_id": row.get("market_id"), "return": result, "event_at": row["event_at"]})
        folds.append({
            "fold": fold_index + 1,
            "train_rows_eligible": len(train),
            "test_rows": len(test),
            "bets": len(returns),
            "rejected_rows": rejected_fold,
            "roi": sum(returns) / len(returns) if returns else None,
            "returns": returns,
            "bet_records": bets,
            "fold_start": fold_start.isoformat().replace("+00:00", "Z"),
            "status": "evaluated",
        })
    bootstrap = block_bootstrap(all_returns, block_size=5, iterations=bootstrap_iterations) if all_returns else None
    family_size = int(strategy.get("family_size", 1))
    if family_size < 1:
        raise ValueError("family_size must be positive")
    adjusted_p = min(1.0, bootstrap["one_sided_p"] * family_size) if bootstrap else None
    enough_folds = len(folds) >= min(3, fold_count) and sum(fold["bets"] > 0 for fold in folds) >= min(3, fold_count)
    enough_bets = len(all_returns) >= 30
    promotion = bool(
        bootstrap
        and enough_folds
        and enough_bets
        and bootstrap["lower_95"] > 0
        and adjusted_p <= 0.05
        and all(fold["roi"] is not None and fold["roi"] > 0 for fold in folds if fold["bets"])
    )
    return {
        "strategy_id": strategy_id,
        "protocol_hash": protocol_hash,
        "status": "evaluated",
        "promotion_eligible": promotion,
        "rows": len(valid),
        "rejected_rows": rejected,
        "folds": folds,
        "bets": len(all_returns),
        "roi": sum(all_returns) / len(all_returns) if all_returns else None,
        "bootstrap": bootstrap,
        "multiple_testing": {
            "method": "Bonferroni across registered strategy family",
            "family_size": family_size,
            "adjusted_p": adjusted_p,
        },
        "limitations": [
            "Fixed-threshold forward evaluation does not establish causality.",
            "Bootstrap luck control cannot repair selection bias or non-independent markets.",
            "Promotion also requires the registered family-wise adjusted p-value and robustness review.",
        ],
    }


def robustness_grid(base_strategy: dict, rows: Sequence[dict], fold_count: int = 5) -> list[dict]:
    """Evaluate preregistered perturbations; do not select the best variant."""

    variants = []
    for min_edge in (0.02, 0.03, 0.04):
        for max_disagreement in (0.02, 0.03, 0.04):
            strategy = dict(base_strategy)
            strategy["min_edge"] = min_edge
            strategy["max_disagreement"] = max_disagreement
            strategy["strategy_id"] = f"{base_strategy.get('strategy_id', 'strategy')}:e{min_edge}:d{max_disagreement}"
            result = walk_forward(rows, strategy, fold_count=fold_count, bootstrap_iterations=999)
            variants.append({
                "strategy_id": strategy["strategy_id"],
                "min_edge": min_edge,
                "max_disagreement": max_disagreement,
                "roi": result.get("roi"),
                "bets": result.get("bets", 0),
                "lower_95": (result.get("bootstrap") or {}).get("lower_95"),
                "raw_p": (result.get("bootstrap") or {}).get("one_sided_p"),
                "status": result.get("status"),
            })
    family_size = len(variants)
    for variant in variants:
        raw_p = variant["raw_p"]
        variant["family_size"] = family_size
        variant["bonferroni_p"] = min(1.0, raw_p * family_size) if raw_p is not None else None
        variant["robustness_review_required"] = True
        variant["selection_allowed"] = False
    return variants


def evaluate_registered_family(results: Sequence[dict], alpha: float = 0.05) -> list[dict]:
    """Apply family-wise luck control to actual walk-forward results."""

    raw = [(result.get("bootstrap") or {}).get("one_sided_p") for result in results]
    if any(p is None for p in raw):
        raise ValueError("every evaluated strategy needs a bootstrap p-value")
    adjusted = bonferroni_adjust(raw)
    output = []
    for result, adjusted_p in zip(results, adjusted):
        item = dict(result)
        item["family_size"] = len(results)
        item["family-wise_adjusted_p"] = adjusted_p
        item["promotion_eligible"] = bool(result.get("promotion_eligible") and adjusted_p <= alpha)
        output.append(item)
    return output
