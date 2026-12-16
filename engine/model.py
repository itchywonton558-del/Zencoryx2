"""Independent estimators, transparent features and fail-closed validation gates."""
from __future__ import annotations

import math
import statistics
from datetime import date, datetime, timezone
from typing import Any

from .common import clamp, dt, number

NOISE_BAND = 1.96
MIN_LUCK_GAMES = 15
MIN_VALIDATION = 200


def average(values) -> float | None:
    values = [number(x) for x in values]
    values = [x for x in values if x is not None]
    return statistics.mean(values) if values else None


def log_loss(probabilities, outcomes) -> float | None:
    if not probabilities or len(probabilities) != len(outcomes):
        return None
    if any(not isinstance(y, (int, float)) or y not in (0, 1) for y in outcomes):
        return None
    if any(number(p) is None or not 0 < float(p) < 1 for p in probabilities):
        return None
    return -sum(y * math.log(p) + (1 - y) * math.log(1 - p) for p, y in zip(probabilities, outcomes)) / len(outcomes)


def brier(probabilities, outcomes) -> float | None:
    if not probabilities or len(probabilities) != len(outcomes):
        return None
    if any(number(p) is None or not 0 <= float(p) <= 1 or y not in (0, 1) for p, y in zip(probabilities, outcomes)):
        return None
    return sum((p - y) ** 2 for p, y in zip(probabilities, outcomes)) / len(outcomes)


def market_weight(model_loss, market_loss) -> float | None:
    a, b = number(model_loss), number(market_loss)
    if a is None or b is None or a <= 0 or b <= 0:
        return None
    return b / (a + b)


def anchored(model, market, model_loss, market_loss) -> dict:
    weight = market_weight(model_loss, market_loss)
    if weight is None or number(model) is None or number(market) is None:
        return {"model_weight": None, "market_weight": None, "blend": None}
    return {"model_weight": weight, "market_weight": 1 - weight, "blend": weight * float(model) + (1 - weight) * float(market)}


def home_win_rate(games) -> dict:
    eligible = [g for g in games if g.get("verified") and g.get("neutral") is not True and g.get("home_score") is not None and g.get("away_score") is not None and g["home_score"] != g["away_score"]]
    margins = [g["home_score"] - g["away_score"] for g in eligible]
    if not margins:
        return {"rate": None, "games": 0, "mean_margin": None}
    return {"rate": sum(m > 0 for m in margins) / len(margins), "games": len(margins), "mean_margin": statistics.mean(margins)}


def rest_features(schedule, team_id, game_date) -> dict:
    target = date.fromisoformat(str(game_date)[:10])
    prior = []
    for g in schedule:
        if str(g.get("home_id")) != str(team_id) and str(g.get("away_id")) != str(team_id):
            continue
        try:
            day = date.fromisoformat(str(g.get("date", ""))[:10])
        except ValueError:
            continue
        if day < target:
            prior.append(day)
    prior = sorted(set(prior), reverse=True)
    rest = (target - prior[0]).days - 1 if prior else None
    return {"rest_days": rest, "back_to_back": rest == 0 if rest is not None else None, "three_in_four": sum(0 < (target - d).days <= 3 for d in prior) >= 2 if prior else None}


def haversine(a, b) -> float | None:
    if not a or not b:
        return None
    try:
        lat1, lon1 = math.radians(float(a[0])), math.radians(float(a[1]))
        lat2, lon2 = math.radians(float(b[0])), math.radians(float(b[1]))
    except (TypeError, ValueError, IndexError):
        return None
    if not (-90 <= math.degrees(lat1) <= 90 and -90 <= math.degrees(lat2) <= 90 and -180 <= math.degrees(lon1) <= 180 and -180 <= math.degrees(lon2) <= 180):
        return None
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 6371.0088 * 2 * math.asin(math.sqrt(clamp(h)))


def travel_distance(schedule, team_id, game_date, arenas) -> dict:
    prior = [g for g in schedule if (str(g.get("home_id")) == str(team_id) or str(g.get("away_id")) == str(team_id)) and str(g.get("date", ""))[:10] < str(game_date)[:10]]
    current = [g for g in schedule if (str(g.get("home_id")) == str(team_id) or str(g.get("away_id")) == str(team_id)) and str(g.get("date", ""))[:10] == str(game_date)[:10]]
    if not prior or not current:
        return {"km": None, "source": None}
    previous = max(prior, key=lambda g: g.get("date", ""))
    game = current[0]
    origin, destination = arenas.get(str(previous.get("arena_id"))), arenas.get(str(game.get("arena_id")))
    if not origin or not destination or not origin.get("verified") or not destination.get("verified"):
        return {"km": None, "source": None}
    distance = haversine(origin.get("coordinates"), destination.get("coordinates"))
    return {"km": distance, "source": [origin.get("source"), destination.get("source")] if distance is not None else None}


def rotation(players, out=()) -> dict:
    """Top-eight minutes shares and proportional replacement from observed candidates."""
    available = [p for p in players if p.get("player") and number(p.get("minutes")) is not None and float(p["minutes"]) > 0]
    ordered = sorted(available, key=lambda p: (-float(p["minutes"]), str(p["player"])))
    top = ordered[:8]
    total = sum(float(p["minutes"]) for p in top)
    if len(top) < 8 or not total:
        return {"top8": [], "replacement": [], "status": "insufficient_observed_minutes"}
    excluded = set(str(x).casefold() for x in out)
    remaining = [p for p in top if str(p["player"]).casefold() not in excluded]
    replacement_pool = remaining + ordered[8:10]
    replacement_pool = [p for p in replacement_pool if str(p["player"]).casefold() not in excluded]
    denominator = sum(float(p["minutes"]) for p in replacement_pool)
    if not denominator:
        return {"top8": [], "replacement": [], "status": "no_available_replacement"}
    return {"top8": [{"player": p["player"], "share": float(p["minutes"]) / total} for p in top], "replacement": [{"player": p["player"], "share": float(p["minutes"]) / denominator} for p in replacement_pool], "status": "modelled_not_observed"}


def luck_z(residuals) -> dict:
    values = [number(x) for x in residuals]
    values = [x for x in values if x is not None]
    if len(values) < MIN_LUCK_GAMES:
        return {"z": None, "n": len(values), "band": NOISE_BAND, "gate": False}
    deviation = statistics.stdev(values)
    if not deviation:
        return {"z": None, "n": len(values), "band": NOISE_BAND, "gate": False}
    z = (values[-1] - statistics.mean(values[:-1])) / deviation
    return {"z": z, "n": len(values), "band": NOISE_BAND, "gate": abs(z) <= NOISE_BAND}


def rho(pairs) -> dict:
    valid = [p for p in pairs if len(p) == 2 and p[0] in (0, 1) and p[1] in (0, 1)]
    if len(valid) < 30:
        return {"rho": None, "n": len(valid), "status": "insufficient_pairs"}
    p = sum(x[0] for x in valid) / len(valid)
    q = sum(x[1] for x in valid) / len(valid)
    denominator = math.sqrt(p * (1 - p) * q * (1 - q))
    if not denominator:
        return {"rho": None, "n": len(valid), "status": "degenerate"}
    joint = sum(x[0] * x[1] for x in valid) / len(valid)
    return {"rho": (joint - p * q) / denominator, "n": len(valid), "status": "measured"}


def parlay(p1, p2, measured_rho) -> dict:
    a, b, r = number(p1), number(p2), number(measured_rho)
    if a is None or b is None or not 0 <= a <= 1 or not 0 <= b <= 1:
        return {"naive": None, "adjusted": None, "rho": None, "status": "missing_marginals"}
    naive = a * b
    if r is None or not -1 <= r <= 1:
        return {"naive": naive, "adjusted": None, "rho": None, "status": "rho_unmeasured"}
    lower, upper = max(0, a + b - 1), min(a, b)
    joint = naive + r * math.sqrt(a * (1 - a) * b * (1 - b))
    return {"naive": naive, "adjusted": clamp(joint, lower, upper), "rho": r, "status": "measured_rho" if lower <= joint <= upper else "clipped_to_frechet_bounds"}


def estimator_a(home, away, league) -> dict | None:
    fields = ("pace", "off_rating", "def_rating")
    if not all(number(home.get(x)) is not None and number(away.get(x)) is not None for x in fields):
        return None
    league_pace, league_rating = number(league.get("pace")), number(league.get("rating"))
    if league_pace is None or league_rating is None or league_pace <= 0 or league_rating <= 0:
        return None
    possessions = float(home["pace"]) + float(away["pace"]) - league_pace
    home_ppp = (float(home["off_rating"]) + float(away["def_rating"]) - league_rating) / 100
    away_ppp = (float(away["off_rating"]) + float(home["def_rating"]) - league_rating) / 100
    if possessions <= 0 or home_ppp <= 0 or away_ppp <= 0:
        return None
    return {"possessions": possessions, "home_ppp": home_ppp, "away_ppp": away_ppp, "home_points": possessions * home_ppp, "away_points": possessions * away_ppp, "total": possessions * (home_ppp + away_ppp), "spread": possessions * (home_ppp - away_ppp)}


def estimator_b(home_recent, away_recent, league) -> dict | None:
    if len(home_recent) < 5 or len(away_recent) < 5:
        return None
    hp, ap = average([x.get("possessions") for x in home_recent]), average([x.get("possessions") for x in away_recent])
    ho, ad = average([x.get("points_per_possession") for x in home_recent]), average([x.get("opponent_points_per_possession") for x in away_recent])
    ao, hd = average([x.get("points_per_possession") for x in away_recent]), average([x.get("opponent_points_per_possession") for x in home_recent])
    league_pace, league_ppp = number(league.get("pace")), number(league.get("points_per_possession"))
    if any(x is None for x in (hp, ap, ho, ad, ao, hd, league_pace, league_ppp)) or league_pace <= 0 or league_ppp <= 0:
        return None
    possessions = hp + ap - league_pace
    home_ppp, away_ppp = ho + ad - league_ppp, ao + hd - league_ppp
    if possessions <= 0 or home_ppp <= 0 or away_ppp <= 0:
        return None
    return {"possessions": possessions, "home_ppp": home_ppp, "away_ppp": away_ppp, "home_points": possessions * home_ppp, "away_points": possessions * away_ppp, "total": possessions * (home_ppp + away_ppp), "spread": possessions * (home_ppp - away_ppp)}


def disagreement(a, b) -> dict:
    if not a or not b:
        return {"total": None, "spread": None, "status": "independent_estimator_missing"}
    return {"total": abs(a["total"] - b["total"]), "spread": abs(a["spread"] - b["spread"]), "status": "raw_difference_not_confidence"}


def metrics(trades) -> dict:
    if not trades:
        return {"n": 0, "net": None, "roi": None, "drawdown": None, "win_rate": None}
    net = [number(t.get("net")) for t in trades]
    costs = [number(t.get("cost")) for t in trades]
    if any(x is None for x in net + costs):
        return {"n": len(trades), "net": None, "roi": None, "drawdown": None, "win_rate": None}
    total = sum(net)
    capital = sum(costs)
    equity = peak = drawdown = 0
    for x in net:
        equity += x
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
    return {"n": len(trades), "net": total, "roi": total / capital if capital else None, "drawdown": drawdown, "win_rate": sum(x > 0 for x in net) / len(net)}


def bootstrap_lower(values, iterations=500, seed=42) -> float | None:
    import random
    if len(values) < 20:
        return None
    rng = random.Random(seed)
    means = sorted(statistics.mean(rng.choices(values, k=len(values))) for _ in range(iterations))
    return means[max(0, int(iterations * .025) - 1)]


def holm(p_values, alpha=.05) -> list[bool]:
    if any(not isinstance(p, (int, float)) or not 0 <= p <= 1 for p in p_values):
        return [False] * len(p_values)
    decisions = [False] * len(p_values)
    for rank, (index, p) in enumerate(sorted(enumerate(p_values), key=lambda pair: pair[1])):
        if p > alpha / (len(p_values) - rank):
            break
        decisions[index] = True
    return decisions


def strategy_gate(strategy, evidence) -> dict:
    gates = {
        "preregistered": bool(strategy.get("frozen") and strategy.get("signal") and strategy.get("settlement_rule")),
        "chronological": bool(evidence.get("chronological")),
        "out_of_sample": bool(evidence.get("out_of_sample")),
        "minimum_sample": number(evidence.get("n")) is not None and evidence["n"] >= MIN_VALIDATION,
        "net_lower_ci_positive": number(evidence.get("net_lower_ci")) is not None and evidence["net_lower_ci"] > 0,
        "costs_included": bool(evidence.get("fees_verified") and evidence.get("slippage_modelled") and evidence.get("fills_modelled")),
        "market_baseline": bool(evidence.get("beats_market_baseline")),
        "multiple_testing": bool(evidence.get("multiple_testing_passed")),
        "luck_band": bool(evidence.get("team_luck")) and all(x.get("gate") for x in evidence["team_luck"]),
        "provenance": bool(evidence.get("freshness") and evidence.get("provenance")),
        "market_mapping": bool(evidence.get("market_mapping_verified")),
    }
    return {"passed": all(gates.values()), "checks": gates}


def leaderboard(strategies) -> list[dict]:
    eligible = [s for s in strategies if s.get("gate", {}).get("passed")]
    eligible.sort(key=lambda s: (-(s.get("metrics", {}).get("net_lower_ci") or 0), s.get("id", "")))
    for rank, strategy in enumerate(eligible, 1):
        strategy["rank"] = rank
        strategy["research_points"] = {1: 3, 2: 2, 3: 1}.get(rank, 0)
    return eligible
