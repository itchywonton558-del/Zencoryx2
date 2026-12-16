"""Model math. Every function takes its inputs as arguments; none fabricates data.

Formulas are standard closed forms. Constants that are modelling choices (not facts) are
named and listed in data/config/model_assumptions.json for manual review.
"""
import math
from datetime import date

PYTHAG_EXPONENT_DEFAULT = 13.91  # modelling assumption; flagged in model_assumptions.json
LUCK_BAND = 2.0                  # |z| above this = outside the noise band


def pythag_win_prob(points_for: float, points_against: float, exponent: float = PYTHAG_EXPONENT_DEFAULT) -> float:
    if points_for <= 0 or points_against <= 0:
        raise ValueError("points must be positive")
    return points_for ** exponent / (points_for ** exponent + points_against ** exponent)


def luck_z(wins: int, game_win_probs: list) -> dict:
    """z-score of actual wins vs expected wins from per-game win probabilities (Bernoulli sum)."""
    if not game_win_probs:
        raise ValueError("no games")
    expected = sum(game_win_probs)
    var = sum(p * (1 - p) for p in game_win_probs)
    z = (wins - expected) / math.sqrt(var) if var > 0 else 0.0
    return {"wins": wins, "expected_wins": round(expected, 3), "z": round(z, 3),
            "outside_noise_band": abs(z) > LUCK_BAND}


def pinned_home_win_rate(home_wins: int, games: int) -> float:
    """Home-court advantage is pinned to the measured home-win rate (not fitted)."""
    if games <= 0:
        raise ValueError("no games")
    return home_wins / games


def rest_flags(game_dates: list) -> list:
    """game_dates: sorted list of team game dates (date objects) from the OFFICIAL schedule.

    Returns per game: days_rest (None for first game), back_to_back (rest days == 0 i.e. consecutive
    calendar days), three_in_four (3 or more games in a window of 4 consecutive calendar days ending
    on this game).
    """
    out = []
    for i, d in enumerate(game_dates):
        rest = (d - game_dates[i - 1]).days - 1 if i > 0 else None
        b2b = i > 0 and (d - game_dates[i - 1]).days == 1
        window = [g for g in game_dates[:i + 1] if (d - g).days <= 3]
        out.append({"date": d.isoformat(), "days_rest": rest, "back_to_back": b2b,
                    "three_in_four": len(window) >= 3})
    return out


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def travel_km(prev_arena: dict | None, next_arena: dict | None):
    """Arena dicts need numeric lat/lon from a sourced table. Missing coordinates -> None (unverified)."""
    if not prev_arena or not next_arena:
        return None
    vals = [prev_arena.get("lat"), prev_arena.get("lon"), next_arena.get("lat"), next_arena.get("lon")]
    if any(v is None for v in vals):
        return None
    return round(haversine_km(*vals), 1)


def parlay_probability(p_a: float, p_b: float, rho: float | None) -> dict:
    """Joint probability of two legs with measured correlation rho (phi coefficient).

    P(A and B) = pA*pB + rho*sqrt(pA(1-pA)pB(1-pB)). Returns the naive product next to the
    correlated price. If rho is None (not measured), only the naive product is returned, flagged.
    """
    naive = p_a * p_b
    if rho is None:
        return {"naive_joint": round(naive, 6), "naive_decimal_odds": round(1 / naive, 3) if naive else None,
                "correlated_joint": None, "rho": None, "note": "rho not measured; correlated price withheld"}
    joint = p_a * p_b + rho * math.sqrt(p_a * (1 - p_a) * p_b * (1 - p_b))
    joint = min(max(joint, 0.0), min(p_a, p_b))  # Frechet bounds
    return {"naive_joint": round(naive, 6), "naive_decimal_odds": round(1 / naive, 3) if naive else None,
            "correlated_joint": round(joint, 6), "correlated_decimal_odds": round(1 / joint, 3) if joint else None,
            "rho": rho, "note": "measured rho"}


def phi_correlation(x: list, y: list) -> float:
    """Pearson correlation of two binary outcome series (phi coefficient)."""
    n = len(x)
    if n != len(y) or n < 2:
        raise ValueError("series must be equal length >= 2")
    mx, my = sum(x) / n, sum(y) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sx = math.sqrt(sum((a - mx) ** 2 for a in x))
    sy = math.sqrt(sum((b - my) ** 2 for b in y))
    return cov / (sx * sy) if sx and sy else 0.0


def expected_total(possessions: float, off_ppp_a: float, def_ppp_b: float,
                   off_ppp_b: float, def_ppp_a: float, league_ppp: float) -> float:
    """Total = possessions x points-per-possession, per team, then summed.

    Team points per possession = its offensive PPP adjusted by the opponent's defensive PPP
    relative to league average. Not an average of team scoring averages.
    """
    ppp_a = off_ppp_a + (def_ppp_b - league_ppp)
    ppp_b = off_ppp_b + (def_ppp_a - league_ppp)
    return possessions * (ppp_a + ppp_b)


def estimator_disagreement(p1: float, p2: float) -> dict:
    """Two independent estimators; disagreement is the headline confidence signal."""
    return {"p_estimator_1": round(p1, 4), "p_estimator_2": round(p2, 4),
            "abs_disagreement": round(abs(p1 - p2), 4)}


def log_loss(probs: list, outcomes: list) -> float:
    eps = 1e-12
    return -sum(o * math.log(min(max(p, eps), 1 - eps)) + (1 - o) * math.log(min(max(1 - p, eps), 1 - eps))
                for p, o in zip(probs, outcomes)) / len(probs)


def market_blend_weight(model_p: list, market_p: list, outcomes: list, step: float = 0.01) -> dict:
    """Choose w in [0,1] minimising OUT-OF-SAMPLE log-loss of w*market + (1-w)*model.

    Pass only out-of-sample predictions. Returns the weight and the losses at 0, w*, 1.
    """
    best = None
    w = 0.0
    while w <= 1.0 + 1e-9:
        blended = [w * m + (1 - w) * p for p, m in zip(model_p, market_p)]
        ll = log_loss(blended, outcomes)
        if best is None or ll < best[1]:
            best = (round(w, 4), ll)
        w += step
    return {"market_weight": best[0], "oos_log_loss": round(best[1], 5),
            "model_only_log_loss": round(log_loss(model_p, outcomes), 5),
            "market_only_log_loss": round(log_loss(market_p, outcomes), 5)}


def minutes_redistribution(roster: list, out_players: set) -> dict:
    """roster: [{player, minutes_share}] for one team (shares sum to 1 across the rotation).

    Returns the top-8 shares and the replacement shares when players in out_players are removed:
    the removed share is redistributed to remaining top-8 players in proportion to their shares.
    """
    ranked = sorted(roster, key=lambda r: -r["minutes_share"])
    top8 = ranked[:8]
    total = sum(r["minutes_share"] for r in top8)
    if total <= 0:
        raise ValueError("no minutes shares")
    base = {r["player"]: r["minutes_share"] / total for r in top8}
    removed = sum(base[p] for p in out_players if p in base)
    remaining = {p: s for p, s in base.items() if p not in out_players}
    rem_total = sum(remaining.values())
    replacement = {p: round(s + removed * s / rem_total, 4) for p, s in remaining.items()} if rem_total else {}
    return {"top8_shares": {p: round(s, 4) for p, s in base.items()},
            "out": sorted(p for p in out_players if p in base),
            "redistributed_share": round(removed, 4), "replacement_shares": replacement}


def dates_from_iso(values: list) -> list:
    return [date.fromisoformat(v) for v in values]
