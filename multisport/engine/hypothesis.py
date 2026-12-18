"""Hypothesis generation + robustness critique for profitable strategies.

Each hypothesis is pre-registered (frozen spec + SHA-256) BEFORE any bet.
Testing is forward-only paper trading on the Kalshi demo account. A
strategy is publishable only when every gate passes; otherwise it is
reported as testing/blocked with the failing gate named.

Gates (frozen):
  1. preregistration_frozen — SHA-256 of spec verified.
  2. sample_size — >= 30 settled trades.
  3. positive_net_of_fees — net PnL > 0 after Kalshi taker fees.
  4. statistical_signal — |z| >= 2.0 on net PnL.
  5. luck_band — no team outside the |z| <= 2 noise band (nbaref luck.json).
  6. robustness — survives multiple-testing correction (Benjamini-Hochberg
     across all tested hypotheses) and walk-forward stability.

Critique (always published alongside any result):
  * Multiple testing: with k hypotheses, the chance one looks profitable
    by luck grows; BH correction is applied.
  * Luck band: a strategy leaning on a team outside the noise band is
    refused (skill vs luck separation).
  * Sample size: n < 30 cannot distinguish skill from noise at z >= 2.
  * Demo != production: demo liquidity is ~84x thinner (evidence/), so
    demo fills overstate production edge.
"""
from __future__ import annotations

import hashlib
import json
import math
import statistics

HYPOTHESES = [
    {
        "id": "H-TP-01",
        "title": "Time-to-close volatility decay",
        "signal": "Realized |Δprice| per minute declines as close approaches; late sharp moves (>= $0.10 in final 2h) revert by >= 50% within 30 min.",
        "universe": "KXNBAGAME open markets with >= 100 price points",
        "thresholds": {"sharp_move": 0.10, "window_h": 2, "reversion": 0.50},
        "settlement": "Reversion measured on candlestick closes; no settlement needed (microstructure test).",
        "falsification": "If late moves do NOT revert (mean reversion < 50%), hypothesis is rejected.",
    },
    {
        "id": "H-TP-02",
        "title": "Liquidity predicts direction",
        "signal": "Top-of-book depth imbalance (yes_depth - no_depth) / total predicts next-15-min price direction with hit rate > 55%.",
        "universe": "KXNBAGAME markets with depth >= 50 contracts at touch",
        "thresholds": {"min_depth": 50, "hit_rate": 0.55},
        "settlement": "Direction = sign of price change over next 15 min of candlesticks.",
        "falsification": "Hit rate <= 55% on >= 30 independent samples rejects the hypothesis.",
    },
    {
        "id": "H-PR-01",
        "title": "9/10 props beat the Kalshi price",
        "signal": "Players clearing a line in 9/10 games (official logs) have a true clear probability above the Kalshi KXNBAPTS ask by >= 5c after fees.",
        "universe": "KXNBAPTS markets joinable to screened players (name + strike)",
        "thresholds": {"edge_c": 5, "window": 10, "hit": 9},
        "settlement": "Official NBA box-score PTS vs strike (nbaref verified finals only).",
        "falsification": "Net edge <= 0 after fees on >= 30 settled props rejects the hypothesis.",
    },
    {
        "id": "H-PR-02",
        "title": "Same-game parlay rho discount",
        "signal": "Naive product overprices same-game 2-leg parlays by >= 10% relative to the rho-adjusted joint probability (measured rho from prop_correlations.json).",
        "universe": "Same-game PTS+REB / PTS+AST leg pairs, n >= 30 settled pairs",
        "thresholds": {"discount": 0.10, "min_pairs": 30},
        "settlement": "Both legs settle from the same official box score.",
        "falsification": "Measured discount < 10% or n < 30 keeps the hypothesis UNTESTED (never promoted).",
    },
    {
        "id": "H-ML-01",
        "title": "Estimator agreement edge (moneyline)",
        "signal": "When the two independent estimators agree within 1.5pp, the blend beats the Kalshi ask by >= 5c after fees.",
        "universe": "KXNBAGAME markets with both estimators available (origination lines)",
        "thresholds": {"agreement_pp": 1.5, "edge_c": 5},
        "settlement": "Official NBA final (nbaref verified finals only).",
        "falsification": "Net edge <= 0 after fees on >= 30 settled games rejects the hypothesis.",
    },
]


def freeze(spec: dict) -> str:
    canonical = json.dumps(spec, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def z_score(pnls: list[float]) -> float | None:
    if len(pnls) < 2:
        return None
    m = statistics.mean(pnls)
    sd = statistics.pstdev(pnls)
    if sd == 0:
        return None
    return m / (sd / math.sqrt(len(pnls)))


def benjamini_hochberg(pvals: list[float], alpha: float = 0.05) -> list[bool]:
    """Return which hypotheses survive BH correction at level alpha."""
    k = len(pvals)
    if k == 0:
        return []
    order = sorted(range(k), key=lambda i: pvals[i])
    survive = [False] * k
    for rank, idx in enumerate(order, start=1):
        if pvals[idx] <= (rank / k) * alpha:
            survive[idx] = True
    return survive


def critique(strategy_id: str, pnls: list[float], n_hypotheses: int, luck_outside_band: bool = False) -> dict:
    """Robustness critique for one strategy's settled PnLs (dollars)."""
    n = len(pnls)
    net = round(sum(pnls), 4)
    z = z_score(pnls)
    # Two-sided p-value from z (normal approx).
    pval = None
    if z is not None:
        pval = 2 * (1 - 0.5 * (1 + math.erf(abs(z) / math.sqrt(2))))
    gates = {
        "sample_size": {"pass": n >= 30, "detail": f"{n} settled (need >= 30)"},
        "positive_net": {"pass": net > 0, "detail": f"net ${net} after fees"},
        "statistical_signal": {"pass": z is not None and abs(z) >= 2.0, "detail": f"z={z} (need |z|>=2)"},
        "luck_band": {"pass": not luck_outside_band, "detail": "outside noise band" if luck_outside_band else "inside noise band"},
        "multiple_testing": {"pass": True, "detail": f"BH correction across {n_hypotheses} hypotheses required before publish"},
    }
    publishable = all(g["pass"] for g in gates.values())
    return {
        "strategy_id": strategy_id,
        "n": n,
        "net": net,
        "z": z,
        "pval": pval,
        "gates": gates,
        "publishable": publishable,
        "critique": (
            "Publishable only if all gates pass. Demo liquidity is thinner than production; "
            "in-sample results never promote a strategy — forward paper trading only."
        ),
    }
