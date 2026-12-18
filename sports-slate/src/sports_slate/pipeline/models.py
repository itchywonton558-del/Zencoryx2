"""Normalized records and fail-closed pricing math."""

from __future__ import annotations

from datetime import datetime, timezone
import math
import re
from typing import Any, Dict, Optional

from .sources import SPORT_KEYS

ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_timestamp(value: str) -> datetime:
    if not isinstance(value, str) or not ISO_RE.match(value):
        raise ValueError("timestamp must be ISO-8601 with an explicit timezone")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp timezone is required")
    return parsed.astimezone(timezone.utc)


def american_implied_probability(odds: int) -> float:
    """Return the no-vig-unadjusted implied probability for American odds.

    This is a price conversion, not a fairness adjustment and not a model estimate.
    """

    if isinstance(odds, bool) or not isinstance(odds, int):
        raise ValueError("American odds must be an integer")
    if odds == 0 or -100 < odds < 100:
        raise ValueError("valid American odds are +100/-100 or abs(odds) >= 100")
    if odds > 0:
        probability = 100.0 / (odds + 100.0)
    else:
        probability = (-odds) / ((-odds) + 100.0)
    if not 0.0 < probability < 1.0:
        raise ValueError("odds produced an invalid probability")
    return probability


def new_game(sport: str, game_id: str, source_url: str, retrieved_at: str) -> Dict[str, Any]:
    if sport not in SPORT_KEYS:
        raise ValueError(f"unknown sport: {sport}")
    if not game_id or not source_url.startswith("https://"):
        raise ValueError("game id and HTTPS source URL are required")
    parse_timestamp(retrieved_at)
    return {
        "sport": sport,
        "game_id": str(game_id),
        "game_date": None,
        "start_at_utc": None,
        "start_text": None,
        "away_team": None,
        "home_team": None,
        "away_abbr": None,
        "home_abbr": None,
        "status": "unverified",
        "status_text": None,
        "away_score": None,
        "home_score": None,
        "period_scores": {"away": [], "home": []},
        "score_provenance": "unverified",
        "settlement_eligible": False,
        "verification_notes": [],
        "match_key": None,
        "source_url": source_url,
        "retrieved_at": retrieved_at,
    }


def new_prop_observation(
    sport: str,
    market_id: str,
    source_url: str,
    observed_at: str,
) -> Dict[str, Any]:
    """Create an observation with unknown values explicitly null.

    A row is never made complete by filling a missing line, price, player, or
    estimate from another source. Complete price history accepts only rows for
    which ``price_complete`` is true.
    """

    game = new_game(sport, market_id, source_url, observed_at)
    return {
        "sport": sport,
        "market_id": str(market_id),
        "event_id": None,
        "player_id": None,
        "player_name": None,
        "team": None,
        "opponent": None,
        "stat": None,
        "selection": None,
        "line": None,
        "american_odds": None,
        "opposite_american_odds": None,
        "implied_probability": None,
        "estimator_a": None,
        "estimator_b_source": None,
        "estimator_a_source": None,
        "estimator_a_trained_before": None,
        "estimator_b_trained_before": None,
        "estimator_b": None,
        "estimator_disagreement": None,
        "cleared_last_10": None,
        "sample_size": None,
        "luck_z": None,
        "availability_status": None,
        "availability_source_url": None,
        "availability_observed_at": None,
        "rotation_projection": None,
        "game_flow_projection": None,
        "strategy_id": None,
        "protocol_hash": None,
        "strategy_evidence": None,
        "observed_at": observed_at,
        "event_start_at": None,
        "source_url": source_url,
        "price_complete": False,
        "verification": "unverified",
        "notes": [],
        "game_id": game["game_id"],
        "game": game,
    }


def finish_prop_observation(row: Dict[str, Any]) -> Dict[str, Any]:
    """Validate internal consistency without inventing missing values."""

    parse_timestamp(row["observed_at"])
    if row["sport"] not in SPORT_KEYS:
        raise ValueError("unknown sport")
    odds = row.get("american_odds")
    implied = row.get("implied_probability")
    if odds is not None:
        calculated = american_implied_probability(odds)
        if implied is None:
            row["implied_probability"] = calculated
        elif not math.isclose(float(implied), calculated, rel_tol=0, abs_tol=1e-12):
            raise ValueError("implied probability does not match American odds")
    elif implied is not None:
        raise ValueError("implied probability requires American odds")

    a, b = row.get("estimator_a"), row.get("estimator_b")
    if (a is None) != (b is None):
        raise ValueError("both independent estimators are required together")
    if a is not None:
        for value in (a, b):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                raise ValueError("estimator probabilities must be between zero and one")
        row["estimator_disagreement"] = abs(float(a) - float(b))
    elif row.get("estimator_disagreement") is not None:
        raise ValueError("disagreement requires two estimators")

    complete_fields = ("player_name", "stat", "selection", "line", "american_odds")
    row["price_complete"] = all(row.get(field) is not None for field in complete_fields)
    row["verification"] = "price_observed" if row["price_complete"] else "unverified"
    return row


def optional_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None
