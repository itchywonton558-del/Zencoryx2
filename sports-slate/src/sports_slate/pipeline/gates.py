"""Hard promotion gates separating projections, research screens, and bets."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Optional

from .models import parse_timestamp
from .research import no_vig_probability


def validate_pick_candidate(row: dict, as_of: str, protocol: dict, strategy_result: Optional[dict] = None) -> dict:
    """Return every failed gate; no partial or inferred values are accepted."""

    failures = []
    try:
        now = parse_timestamp(as_of)
    except (ValueError, TypeError) as exc:
        return {"validated_pick": False, "projection_only": True, "failures": [f"as_of: {exc}"]}

    observed = None
    start = None
    age = None
    try:
        observed = parse_timestamp(row.get("observed_at", ""))
        age = (now - observed).total_seconds()
        max_age = int(protocol.get("max_price_age_seconds", 300))
        if age < -30:
            failures.append("observation is from the future beyond clock tolerance")
        elif age > max_age:
            failures.append("price is stale")
    except (ValueError, TypeError) as exc:
        failures.append(f"observed_at: {exc}")
    try:
        start = parse_timestamp(row.get("event_start_at", ""))
        min_lead = int(protocol.get("min_seconds_before_event", 300))
        if (start - now).total_seconds() < min_lead:
            failures.append("event is inside the no-bet lead window")
    except (ValueError, TypeError) as exc:
        failures.append(f"event_start_at: {exc}")

    if not row.get("price_complete") or row.get("verification") != "price_observed":
        failures.append("complete observed price is required")
    market = None
    if row.get("line") is None or row.get("american_odds") is None or row.get("opposite_american_odds") is None:
        failures.append("two-way line and American prices are required")
    else:
        try:
            market = no_vig_probability(row["american_odds"], row["opposite_american_odds"])
        except (ValueError, TypeError) as exc:
            failures.append(f"two-way price: {exc}")

    estimate = None
    a, b = row.get("estimator_a"), row.get("estimator_b")
    if a is None or b is None:
        failures.append("two independent probability estimates are required")
    else:
        try:
            a_float, b_float = float(a), float(b)
            if not all(0 <= value <= 1 for value in (a_float, b_float)):
                failures.append("estimator probabilities must be between zero and one")
            estimate = min(a_float, b_float)  # conservative disagreement penalty
            if abs(a_float - b_float) > float(protocol.get("max_estimator_disagreement", 0.03)):
                failures.append("independent estimates disagree beyond protocol")
        except (TypeError, ValueError) as exc:
            failures.append(f"estimator values: {exc}")
        if not row.get("estimator_a_source") or not row.get("estimator_b_source"):
            failures.append("both estimator source identifiers are required")
        elif row.get("estimator_a_source") == row.get("estimator_b_source"):
            failures.append("estimator sources must be independent")
        for field in ("estimator_a_trained_before", "estimator_b_trained_before"):
            try:
                trained = parse_timestamp(row.get(field, ""))
                if observed is not None and trained >= observed:
                    failures.append(f"{field} is not prior to the price observation")
            except (ValueError, TypeError) as exc:
                failures.append(f"{field}: {exc}")
    if market is not None and estimate is not None:
        if estimate - market < float(protocol.get("min_edge_after_costs", 0.03)):
            failures.append("conservative edge does not clear the post-cost threshold")

    if row.get("availability_status") != "verified_available":
        failures.append("explicit fresh availability evidence is required")
    else:
        try:
            availability_at = parse_timestamp(row.get("availability_observed_at", ""))
            if not row.get("availability_source_url", "").startswith("https://"):
                failures.append("availability HTTPS source is required")
            availability_age = (now - availability_at).total_seconds()
            if availability_age < -30 or availability_age > int(protocol.get("max_availability_age_seconds", 21600)):
                failures.append("availability evidence is stale or from the future")
        except (ValueError, TypeError) as exc:
            failures.append(f"availability_observed_at: {exc}")

    if row.get("strategy_id") != protocol.get("strategy_id"):
        failures.append("strategy is not the preregistered strategy")
    if row.get("protocol_hash") != protocol.get("protocol_sha256"):
        failures.append("protocol hash does not match the sealed registration")
    result = strategy_result or row.get("strategy_evidence")
    if not result or not result.get("promotion_eligible"):
        failures.append("prospective walk-forward promotion evidence is missing")
    elif result.get("strategy_id") != protocol.get("strategy_id") or result.get("protocol_hash") != protocol.get("protocol_sha256"):
        failures.append("walk-forward evidence belongs to a different protocol")
    else:
        adjusted_p = (result.get("multiple_testing") or {}).get("adjusted_p")
        if adjusted_p is None:
            failures.append("multiple-testing-adjusted evidence is missing")
        elif adjusted_p > float(protocol.get("alpha", 0.05)):
            failures.append("family-wise adjusted p-value fails the protocol")
        if (result.get("robustness_review") or {}).get("status") != "passed":
            failures.append("preregistered robustness review has not passed")
    return {
        "validated_pick": not failures,
        "projection_only": bool(failures),
        "failures": failures,
        "market_probability_no_vig": market,
        "conservative_estimate": estimate,
        "price_age_seconds": age,
        "as_of": as_of,
    }


def annotate_price_moves(ticks: list[dict], threshold: float = 0.10) -> list[dict]:
    """Annotate observed moves; causes remain null without official evidence."""

    if not 0 < threshold <= 1:
        raise ValueError("invalid move threshold")
    by_market = {}
    for tick in ticks:
        by_market.setdefault(tick.get("market_id"), []).append(tick)
    annotations = []
    for market_id, market_ticks in by_market.items():
        if market_id is None:
            continue
        ordered = sorted(market_ticks, key=lambda tick: tick.get("observed_at", ""))
        for previous, current in zip(ordered, ordered[1:]):
            try:
                before = Decimal(str(previous["yes_price"]))
                after = Decimal(str(current["yes_price"]))
                if not 0 <= before <= 1 or not 0 <= after <= 1:
                    continue
                parse_timestamp(current["observed_at"])
                parse_timestamp(previous["observed_at"])
            except (KeyError, ValueError, TypeError, InvalidOperation):
                continue
            change = after - before
            if abs(change) >= Decimal(str(threshold)):
                annotations.append({
                    "market_id": current["market_id"],
                    "from": float(before),
                    "to": float(after),
                    "change": float(change),
                    "observed_at": current["observed_at"],
                    "source_url": current.get("source_url"),
                    "previous_source_url": previous.get("source_url"),
                    "cause": None,
                    "cause_verified": False,
                    "review_url": current.get("review_url"),
                })
    return annotations
