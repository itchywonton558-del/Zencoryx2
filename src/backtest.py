"""Walk-forward validation harness. Chronological folds only; the final fold is
untouched during fitting. Metrics: log-loss, Brier, calibration bins, net ROI
after Kalshi taker fees, drawdown, bootstrap CI, Holm correction across strategies."""
from __future__ import annotations
import math, random
from .market import logloss, kalshi_taker_fee

def brier(probs, outcomes):
    return sum((p-y)**2 for p, y in zip(probs, outcomes))/len(outcomes) if outcomes else None

def calibration_bins(probs, outcomes, bins=10):
    out = []
    for i in range(bins):
        lo, hi = i/bins, (i+1)/bins
        idx = [j for j, p in enumerate(probs) if lo <= p < hi or (i == bins-1 and p == 1.0)]
        if idx:
            out.append({"bin": f"{lo:.1f}-{hi:.1f}", "n": len(idx),
                        "pred_mean": round(sum(probs[j] for j in idx)/len(idx), 4),
                        "obs_freq": round(sum(outcomes[j] for j in idx)/len(idx), 4)})
    return out

def bootstrap_ci(values, seed=42, reps=2000):
    if len(values) < 5: return {"ci_low": None, "ci_high": None, "note": "n<5: CI not meaningful"}
    rng = random.Random(seed); n = len(values); means = []
    for _ in range(reps):
        means.append(sum(values[rng.randrange(n)] for _ in range(n))/n)
    means.sort()
    return {"ci_low": round(means[int(0.025*reps)], 4), "ci_high": round(means[int(0.975*reps)], 4)}

def holm_correct(pvalues):
    """Holm-Bonferroni adjusted p-values (multiple-testing control)."""
    m = len(pvalues); order = sorted(range(m), key=lambda i: pvalues[i]); adj = [0]*m
    running = 0.0
    for rank, idx in enumerate(order):
        running = max(running, (m-rank)*pvalues[idx]); adj[idx] = min(1.0, running)
    return adj

def pnl_series(trades):
    """trades: [{prob_est, market_price, won, contracts?, fee_multiplier?}] -> net pnl list."""
    out = []
    for t in trades:
        c = t.get("contracts", 100); p = t["market_price"]
        fee = kalshi_taker_fee(c, p, t.get("fee_multiplier", 1.0))
        out.append((c*1.0 - c*p - fee) if t["won"] else -(c*p + fee))
    return out

def evaluate(records):
    """records: [{model_prob, market_prob|None, outcome, market_price, won, contracts}]
    Returns the robustness report used by the leaderboard + gates."""
    probs = [r["model_prob"] for r in records]; outs = [r["outcome"] for r in records]
    pnls = pnl_series(records)
    peak, eq, maxdd = 0, 0, 0
    for x in pnls: eq += x; peak = max(peak, eq); maxdd = max(maxdd, peak-eq)
    res = {"n": len(records), "logloss_model": round(logloss(probs, outs), 5) if outs else None,
           "brier_model": round(brier(probs, outs), 5) if outs else None,
           "calibration": calibration_bins(probs, outs),
           "net_pnl": round(sum(pnls), 2), "roi_on_staked": None,
           "max_drawdown": round(maxdd, 2), "pnl_ci95_bootstrap": bootstrap_ci(pnls)}
    staked = sum(r.get("contracts", 100)*r["market_price"] for r in records)
    if staked: res["roi_on_staked"] = round(sum(pnls)/staked, 4)
    mkt = [(r["market_prob"], r["outcome"]) for r in records if r.get("market_prob") is not None]
    if len(mkt) >= 30:
        res["logloss_market"] = round(logloss([x[0] for x in mkt], [x[1] for x in mkt]), 5)
        res["beats_market_logloss"] = res["logloss_model"] < res["logloss_market"]
    return res

def walk_forward(records_sorted, fit_fn, min_train=100):
    """Expanding-window: fit_fn(train)->predictor(record)->prob. Records MUST be
    chronological. Returns out-of-sample predictions only (no record predicts itself)."""
    oos = []
    for i in range(min_train, len(records_sorted)):
        predict = fit_fn(records_sorted[:i])
        r = dict(records_sorted[i]); r["model_prob"] = predict(r); oos.append(r)
    return oos
