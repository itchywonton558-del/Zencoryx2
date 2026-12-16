"""Explicit minutes-redistribution model.

For each team: the top-8 minutes shares (from official game logs) and the
replacement shares applied when a player is out. Replacement minutes are
redistributed to remaining players proportional to their share, attenuated by
a diminishing-returns factor (bench minutes are less productive than starter
minutes — factor is a declared prior, flagged for calibration).
"""
from __future__ import annotations

from typing import Any

# Declared prior — must be calibrated against official data before live use.
REPLACEMENT_EFFICIENCY = 0.85  # flagged: prior constant, not yet calibrated


def minutes_shares(minutes_by_player: dict[str, float]) -> dict[str, float]:
    """Top-8 minutes shares of total team minutes."""
    total = sum(minutes_by_player.values())
    if total <= 0:
        return {}
    top8 = dict(sorted(minutes_by_player.items(),
                       key=lambda kv: -kv[1])[:8])
    return {p: round(m / total, 4) for p, m in top8.items()}


def redistribute_on_out(shares: dict[str, float],
                        out_players: list[str],
                        efficiency: float = REPLACEMENT_EFFICIENCY
                        ) -> dict[str, Any]:
    """Return new shares when `out_players` sit. Their share is redistributed
    to remaining players proportional to their original shares, scaled by
    `efficiency` (the rest is 'lost' production — models downgrade quality)."""
    remaining = {p: s for p, s in shares.items() if p not in out_players}
    freed = sum(shares.get(p, 0.0) for p in out_players)
    if not remaining or freed == 0:
        return {"new_shares": shares, "freed_share": freed,
                "lost_share": 0.0, "note": "no redistribution possible"}
    rem_total = sum(remaining.values())
    new_shares = {}
    for p, s in remaining.items():
        add = freed * efficiency * (s / rem_total)
        new_shares[p] = round(s + add, 4)
    lost = freed * (1 - efficiency)
    return {"new_shares": new_shares, "freed_share": round(freed, 4),
            "lost_share": round(lost, 4),
            "efficiency": efficiency,
            "out_players": out_players,
            "note": "shares renormalized implicitly; lost_share models "
                    "replacement-quality downgrade"}


def production_impact(shares: dict[str, float],
                      player_rates: dict[str, float],
                      out_players: list[str]) -> dict:
    """Estimate team production change when players sit, using per-player
    rates (e.g., points/minute) from official game logs when available."""
    before = sum(shares.get(p, 0) * player_rates.get(p, 0.0)
                 for p in shares)
    red = redistribute_on_out(shares, out_players)
    after = sum(red["new_shares"].get(p, 0) * player_rates.get(p, 0.0)
                for p in red["new_shares"])
    return {"production_before": round(before, 3),
            "production_after": round(after, 3),
            "delta": round(after - before, 3),
            "delta_pct": round((after - before) / before * 100, 2)
            if before else None,
            "redistribution": red}
