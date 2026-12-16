"""Luck as a per-team z-score, with a hard noise band used by the strategy gate.

Method: expected wins are the sum of pre-game win probabilities; the z-score of the observed win
count against that expectation is ``(W - E) / sqrt(sum p(1-p))``. This is the standard binomial
residual statistic and needs no fitted "luck" parameter. Teams inside |z| <= band are
indistinguishable from their expectation on this metric.
"""
from __future__ import annotations

import math
from typing import Iterable, Sequence


def team_luck(games: Sequence[dict], probs: dict[str, float], band: float = 2.0) -> dict:
    """``games`` are decided games with home/away tricodes; ``probs`` maps game_id -> P(home win)."""
    actual = {"home": 0, "away": 0}
    expected = {"home": 0.0, "away": 0.0}
    variance = {"home": 0.0, "away": 0.0}
    per_team: dict[str, dict] = {}
    for g in games:
        gid = g.get("game_id") or f"{g.get('date')}-{g.get('home')}-{g.get('away')}"
        p = probs.get(gid)
        hs, as_ = g.get("home_score"), g.get("away_score")
        if p is None or hs is None or as_ is None or hs == as_:
            continue
        home_won = hs > as_
        for team, side in ((g.get("home"), "home"), (g.get("away"), "away")):
            if not team:
                continue
            entry = per_team.setdefault(
                team, {"team": team, "games": 0, "wins": 0, "expected_wins": 0.0, "variance": 0.0})
            entry["games"] += 1
            win_prob = p if side == "home" else 1.0 - p
            won = home_won if side == "home" else not home_won
            entry["wins"] += int(won)
            entry["expected_wins"] += win_prob
            entry["variance"] += win_prob * (1.0 - win_prob)
        actual["home"] += int(home_won)
        actual["away"] += int(not home_won)
    rows = []
    for team, entry in per_team.items():
        sd = math.sqrt(entry["variance"]) if entry["variance"] > 0 else None
        z = (entry["wins"] - entry["expected_wins"]) / sd if sd else None
        rows.append({
            "team": team,
            "games": entry["games"],
            "wins": entry["wins"],
            "expected_wins": round(entry["expected_wins"], 2),
            "luck_z": round(z, 3) if z is not None else None,
            "inside_noise_band": (abs(z) <= band) if z is not None else None,
        })
    rows.sort(key=lambda r: (r["luck_z"] is None, r["luck_z"] or 0))
    return {
        "teams": rows,
        "band": band,
        "methodframe": "(W - E) / sqrt(sum p(1-p)) over decided games with published probabilities",
        "in_band": sum(1 for r in rows if r["inside_noise_band"]),
        "out_of_band": sum(1 for r in rows if r["inside_noise_band"] is False),
    }


def teams_outside_band(luck: dict) -> list[str]:
    return [r["team"] for r in luck.get("teams", []) if r.get("inside_noise_band") is False]


def leans_on_outside_band(picks: Iterable[dict], luck: dict, min_share: float = 0.5) -> dict:
    """Refuse a strategy whose picks mostly depend on teams outside the noise band."""
    outside = set(teams_outside_band(luck))
    picks = list(picks)
    if not picks:
        return {"blocked": False, "reason": "no picks", "share": 0.0}
    dependent = [p for p in picks if (p.get("team") in outside) or (p.get("home") in outside)
                 or (p.get("away") in outside)]
    share = len(dependent) / len(picks)
    return {
        "blocked": share >= min_share,
        "share": round(share, 3),
        "outside_teams": sorted(outside),
        "dependent_picks": len(dependent),
        "total_picks": len(picks),
        "reason": (f"{len(dependent)}/{len(picks)} picks depend on a team outside the luck noise band"
                   if share >= min_share else "picks are not concentrated in out-of-band teams"),
    }
