"""Luck measured as a z-score per team; publication gate on the noise band.

For each team: W_obs = observed wins, W_exp = sum of model win probabilities,
Var = sum p_i*(1-p_i) (binomial under the model). z = (W_obs - W_exp)/sqrt(Var).
A strategy that leans on a team with |z| > band is REFUSED by the gates.
"""
from __future__ import annotations

import math
from typing import Any

DEFAULT_BAND = 2.0  # noise band; outside -> team result is luck-dominated


def team_z_scores(games: list[dict], prob_key: str = "p_home_blend") -> dict:
    """games: iterable of dicts with home/visitor/<prob_key>/home_won(bool)."""
    stats: dict[str, dict] = {}

    def touch(t: str) -> dict:
        return stats.setdefault(t, {"w_exp": 0.0, "var": 0.0, "w_obs": 0,
                                    "n": 0})

    for g in games:
        p = g.get(prob_key)
        if p is None:
            continue
        home, vis = g.get("home"), g.get("visitor")
        if not home or not vis or g.get("home_won") is None:
            continue
        home_won = bool(g["home_won"])
        th, tv = touch(home), touch(vis)
        th["w_exp"] += p
        th["var"] += p * (1 - p)
        th["n"] += 1
        th["w_obs"] += 1 if home_won else 0
        tv["w_exp"] += 1 - p
        tv["var"] += p * (1 - p)
        tv["n"] += 1
        tv["w_obs"] += 0 if home_won else 1

    out = {}
    for team, s in stats.items():
        sd = math.sqrt(s["var"]) if s["var"] > 0 else None
        z = ((s["w_obs"] - s["w_exp"]) / sd) if sd else None
        out[team] = {
            "w_obs": s["w_obs"], "w_exp": round(s["w_exp"], 2),
            "sd": round(sd, 2) if sd else None,
            "z": round(z, 2) if z is not None else None,
            "n_games": s["n"],
            "outside_noise_band": bool(z is not None and abs(z) > DEFAULT_BAND),
        }
    return out


def teams_outside_band(z_table: dict, band: float = DEFAULT_BAND) -> list[str]:
    return sorted(t for t, r in z_table.items()
                  if r.get("z") is not None and abs(r["z"]) > band)
