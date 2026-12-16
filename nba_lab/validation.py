"""Strategy validation gates. A strategy is published or bet only if every gate passes.

Inputs are out-of-sample settled bets (per-bet profit per $1 staked and a bet-level side label).
Gates are conservative by design; thresholds live in the pre-registration, not here.
"""
import math
import random


def bootstrap_mean_ci(values: list, n_boot: int = 2000, alpha: float = 0.05, seed: int = 7) -> tuple:
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_boot))
    lo = means[int((alpha / 2) * n_boot)]
    hi = means[int((1 - alpha / 2) * n_boot) - 1]
    return lo, hi


def permutation_p_value(values: list, n_perm: int = 2000, seed: int = 11) -> float:
    """Sign-flip test of H0: mean return is zero (two-sided)."""
    rng = random.Random(seed)
    obs = abs(sum(values) / len(values))
    hits = 0
    for _ in range(n_perm):
        s = sum(v if rng.random() < 0.5 else -v for v in values) / len(values)
        if abs(s) >= obs:
            hits += 1
    return (hits + 1) / (n_perm + 1)


def benjamini_hochberg(p_values: dict) -> dict:
    """Return BH-adjusted q-values across a strategy family."""
    items = sorted(p_values.items(), key=lambda kv: kv[1])
    m = len(items)
    adj = {}
    running = 1.0
    for rank, (k, p) in reversed(list(enumerate(items, start=1))):
        running = min(running, p * m / rank)
        adj[k] = round(running, 6)
    return adj


def evaluate(bets: list, min_bets: int, oos_flag: bool, luck_ok: bool,
             provenance_ok: bool, prereg_ok: bool, family_q: float | None = None,
             q_threshold: float = 0.10) -> dict:
    """bets: [{"ret": float per $1, "oos": bool}]. Returns gate-by-gate results."""
    oos = [b["ret"] for b in bets if b.get("oos")]
    gates = {}
    gates["prereg_frozen_before_first_bet"] = prereg_ok
    gates["provenance_verified_inputs"] = provenance_ok
    gates["team_luck_within_noise_band"] = luck_ok
    gates["enough_out_of_sample_bets"] = len(oos) >= min_bets
    if len(oos) >= 2:
        lo, hi = bootstrap_mean_ci(oos)
        mean = sum(oos) / len(oos)
        p = permutation_p_value(oos)
        gates["roi_ci_lower_bound_positive"] = lo > 0
    else:
        lo = hi = mean = p = None
        gates["roi_ci_lower_bound_positive"] = False
    gates["permutation_p_below_0.05"] = p is not None and p < 0.05
    gates["family_fdr_q_below_threshold"] = family_q is not None and family_q < q_threshold
    passed = all(gates.values())
    return {"passed": passed, "oos_bets": len(oos),
            "oos_mean_return": None if mean is None else round(mean, 5),
            "ci95": None if lo is None else [round(lo, 5), round(hi, 5)],
            "permutation_p": None if p is None else round(p, 4),
            "gates": gates, "oos_flag_present": oos_flag}


def leaderboard(results: dict) -> list:
    """Rank strategies: gate-passing first, then by CI lower bound. Failing strategies never rank first."""
    rows = []
    for sid, r in results.items():
        lo = r["ci95"][0] if r.get("ci95") else -math.inf
        rows.append({"strategy_id": sid, "passed": r["passed"], "ci_lower": lo, **{
            k: r.get(k) for k in ("oos_bets", "oos_mean_return", "permutation_p")}})
    rows.sort(key=lambda x: (not x["passed"], -x["ci_lower"]))
    return rows
