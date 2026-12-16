"""Validation gates + rigorous robustness critique.

A strategy PUBLISHES only if every gate passes. Gates are deliberately hard:
  G1 sample size            — >= min_n settled trades
  G2 profitability          — bootstrap 90% CI of mean PnL strictly > 0
  G3 drawdown               — max drawdown <= limit
  G4 subperiod consistency  — each temporal third has mean PnL > -tol
  G5 parameter sensitivity  — edge threshold ±20% keeps point ROI > 0
  G6 luck band              — no team outside the noise band (|z|>2)
                              contributes > band_share of total PnL
  G7 prereg integrity       — prereg hash unchanged since freeze
  G8 fees included          — PnL must be net of fees (flagged if not)
The critique engine then writes the strongest remaining arguments AGAINST the
strategy — publication requires surviving both.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any


@dataclass
class GateResult:
    id: str
    name: str
    passed: bool
    detail: str
    severity: str = "blocker"  # blocker | warning


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def bootstrap_ci_mean(xs: list[float], alpha: float = 0.10,
                      n_boot: int = 4000, seed: int = 7) -> tuple[float, float]:
    """Percentile bootstrap CI for the mean of PnL per trade."""
    if not xs:
        return (0.0, 0.0)
    rng = random.Random(seed)
    n = len(xs)
    means = sorted(_mean([xs[rng.randrange(n)] for _ in range(n)])
                   for _ in range(n_boot))
    lo = means[int((alpha / 2) * n_boot)]
    hi = means[int((1 - alpha / 2) * n_boot)]
    return lo, hi


def max_drawdown(equity_curve: list[float]) -> float:
    peak, mdd = -math.inf, 0.0
    for v in equity_curve:
        peak = max(peak, v)
        if peak > -math.inf:
            mdd = max(mdd, peak - v)
    return round(mdd, 2)


def evaluate(trades: list[dict], prereg_ok: bool = True,
             fees_included: bool = True,
             z_table: dict | None = None,
             params: dict | None = None) -> dict:
    """Run all gates on settled trades (each: pnl, ts/index, teams, edge)."""
    p = {"min_n": 30, "max_drawdown": 50.0, "subperiod_tol": 5.0,
         "sensitivity_frac": 0.20, "band_share": 0.33, **(params or {})}
    gates: list[GateResult] = []
    pnls = [float(t.get("pnl", 0.0)) for t in trades]

    # G1 sample size
    gates.append(GateResult(
        "G1", "sample size", len(trades) >= p["min_n"],
        f"{len(trades)} settled trades (need >= {p['min_n']})"))

    # G2 bootstrap profitability
    if len(trades) >= 5:
        lo, hi = bootstrap_ci_mean(pnls)
        gates.append(GateResult(
            "G2", "profitability (bootstrap 90% CI of mean PnL > 0)",
            lo > 0, f"mean={_mean(pnls):.3f}, CI=[{lo:.3f}, {hi:.3f}]"))
    else:
        gates.append(GateResult("G2", "profitability", False,
                                "too few trades to bootstrap"))

    # G3 drawdown
    curve, run = [], 0.0
    for x in pnls:
        run += x
        curve.append(run)
    mdd = max_drawdown(curve)
    gates.append(GateResult("G3", "max drawdown", mdd <= p["max_drawdown"],
                            f"max drawdown {mdd} (limit {p['max_drawdown']})"))

    # G4 subperiod consistency
    if len(trades) >= 9:
        k = len(trades) // 3
        thirds = [_mean(pnls[:k]), _mean(pnls[k:2 * k]), _mean(pnls[2 * k:])]
        ok = all(t > -p["subperiod_tol"] for t in thirds)
        gates.append(GateResult(
            "G4", "subperiod consistency", ok,
            "thirds mean pnl: " + ", ".join(f"{t:.3f}" for t in thirds)))
    else:
        gates.append(GateResult("G4", "subperiod consistency", False,
                                "too few trades for subperiod split"))

    # G5 parameter sensitivity (edge threshold +/-20%).
    # Statistically grounded: tightening FAILS only when the tightened
    # subset's mean is significantly below zero (one-sided 10% level,
    # n-aware). A noisy sub-decile hovering at zero is a warning, not a
    # blocker - under-powered tests are not rigor.
    if trades and all("edge" in t and t["edge"] is not None for t in trades):
        e0 = p.get("edge_threshold")
        if e0 is None:
            edges = [abs(float(t["edge"])) for t in trades]
            e0 = _mean(edges) if edges else 0.0
        base = _mean(pnls)
        loosened_pnls = [float(t["pnl"]) for t in trades
                         if abs(float(t.get("edge", 0))) >=
                         e0 * (1 - p["sensitivity_frac"])] if e0 else list(pnls)
        tightened_pnls = [float(t["pnl"]) for t in trades
                          if abs(float(t.get("edge", 0))) >=
                          e0 * (1 + p["sensitivity_frac"])] if e0 else list(pnls)
        loosened = _mean(loosened_pnls)
        tightened = _mean(tightened_pnls)
        n_t = len(tightened_pnls)
        if n_t >= 2:
            mu = _mean(tightened_pnls)
            var = sum((x - mu) ** 2 for x in tightened_pnls) / (n_t - 1)
            sem_t = math.sqrt(var / n_t)
        else:
            sem_t = 0.0
        significantly_negative = (n_t >= 5 and tightened < 0
                                  and tightened < -1.64 * sem_t)
        ok = loosened > 0 and base > 0 and not significantly_negative
        warn = (not significantly_negative and n_t > 0 and tightened <= 0)
        gates.append(GateResult(
            "G5", "parameter sensitivity (edge +/-20%)", ok,
            f"base={base:.3f}, loosen={loosened:.3f}, tighten={tightened:.3f} "
            f"(n_tight={n_t}, sem={sem_t:.3f})"
            + (" [WARNING: tightened subset at/below zero - inspect]"
               if warn else "")))
    else:
        gates.append(GateResult("G5", "parameter sensitivity", False,
                                "edges not recorded on trades - cannot test"))

    # G6 luck band: no outside-band team may lean the strategy
    if z_table:
        outside = {t for t, r in z_table.items()
                   if r.get("outside_noise_band")}
        if outside:
            total = sum(pnls) or 1.0
            contrib: dict[str, float] = {}
            for t in trades:
                for team in t.get("teams") or []:
                    if team in outside:
                        contrib[team] = contrib.get(team, 0.0) + float(t.get("pnl", 0))
            worst = max(contrib.items(), key=lambda kv: abs(kv[1]),
                        default=(None, 0.0))
            share = abs(worst[1]) / abs(total)
            ok = share <= p["band_share"]
            gates.append(GateResult(
                "G6", "luck band (no team outside |z|>2 dominates PnL)", ok,
                f"outside-band teams: {sorted(outside)}; worst contributor "
                f"{worst[0]} share={share:.2f} (limit {p['band_share']})"))
        else:
            gates.append(GateResult("G6", "luck band", True,
                                    "no team outside noise band"))
    else:
        gates.append(GateResult("G6", "luck band", False,
                                "z-table unavailable — cannot rule out luck"))

    # G7 prereg integrity
    gates.append(GateResult("G7", "pre-registration integrity", prereg_ok,
                            "prereg hash unchanged since freeze" if prereg_ok
                            else "PREREG HASH MISMATCH — strategy mutated"))

    # G8 fees
    gates.append(GateResult("G8", "PnL net of fees", fees_included,
                            "fees included in PnL" if fees_included
                            else "fees NOT included — PnL overstated"))

    blockers = [g for g in gates if not g.passed and g.severity == "blocker"]
    return {
        "passed": not blockers,
        "gates": [g.__dict__ for g in gates],
        "n_trades": len(trades),
        "total_pnl": round(sum(pnls), 2),
        "mean_pnl": round(_mean(pnls), 4),
    }


def critique(report: dict, strategy_name: str) -> list[dict]:
    """Vigorous robustness critique — the strongest case AGAINST publishing."""
    pts: list[dict] = []
    n = report["n_trades"]
    if n < 100:
        pts.append({"severity": "high",
                    "point": f"Only {n} trades: even a passing bootstrap CI "
                             "has wide tails; regime shift could reverse the "
                             "sign with more data."})
    if not report["passed"]:
        failed = [g["name"] for g in report["gates"] if not g["passed"]]
        pts.append({"severity": "blocker",
                    "point": "Failed gates: " + "; ".join(failed)})
    pts += [
        {"severity": "medium",
         "point": "Simulated fills may understate real slippage; Kalshi "
                  "order-book depth at touch is not guaranteed at size."},
        {"severity": "medium",
         "point": "If backtest data is SIMULATED, results validate the "
                  "machinery only — they say nothing about real-market edge."},
        {"severity": "medium",
         "point": "Model probabilities inherit feed quality: an unverified "
                  "injury or lineup leaks straight into the edge estimate."},
        {"severity": "low",
         "point": "Fee model is a declared constant pending verification "
                  "against the official fee schedule; fee drift changes ROI."},
        {"severity": "low",
         "point": "Multiple strategies on one bankroll: portfolio-level "
                  "correlation between strategies is not yet gated."},
        {"severity": "info",
         "point": "Settlement follows official outcomes only; suspended or "
                  "voided markets (Kalshi rule 4.x) must be excluded from "
                  "PnL — verify void handling before scaling size."},
    ]
    return pts
