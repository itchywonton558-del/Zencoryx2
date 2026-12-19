"""Paper-only execution simulation and reconciliation; no exchange client exists."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

from .gates import validate_pick_candidate
from .ledger import append_entry, payload_hash
from .models import parse_timestamp, utc_now


def _price(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be numeric")
    result = float(value)
    if not math.isfinite(result) or not 0.01 <= result <= 0.99:
        raise ValueError(f"{field} must be between 0.01 and 0.99")
    return result


def simulate_paper_fill(
    candidate: dict,
    book: dict,
    as_of: str,
    protocol: dict,
    strategy_result: dict,
    ledger_path: Path,
    units: int = 1,
    sealed_at: Optional[str] = None,
    fill_at: Optional[str] = None,
) -> dict:
    """Validate, seal pre-tip, then simulate a fill against a public book snapshot.

    This function has no HTTP client and cannot place a real or demo order.
    Every accepted simulation returns a pre-tip hash and a separate fill hash.
    """

    gate = validate_pick_candidate(candidate, as_of, protocol, strategy_result)
    if not gate["validated_pick"]:
        return {"status": "rejected", "simulated": True, "gate": gate, "pre_tip_hash": None, "fill_hash": None}
    if isinstance(units, bool) or not isinstance(units, int) or units < 1:
        raise ValueError("units must be a positive integer")
    now = parse_timestamp(as_of)
    observed = parse_timestamp(book.get("observed_at", ""))
    age = (now - observed).total_seconds()
    if age < -30 or age > int(protocol.get("max_book_age_seconds", 60)):
        return {"status": "rejected", "simulated": True, "reason": "stale_or_future_book", "pre_tip_hash": None, "fill_hash": None}
    if candidate.get("execution_market_id") != book.get("market_id"):
        return {"status": "rejected", "simulated": True, "reason": "execution market mapping mismatch", "pre_tip_hash": None, "fill_hash": None}
    if candidate.get("execution_mapping_verified") is not True or not candidate.get("execution_review_url", "").startswith("https://"):
        return {"status": "rejected", "simulated": True, "reason": "execution mapping is not independently reviewed", "pre_tip_hash": None, "fill_hash": None}
    side = candidate.get("execution_side")
    if side not in {"YES", "NO"}:
        return {"status": "rejected", "simulated": True, "reason": "execution side must be YES or NO", "pre_tip_hash": None, "fill_hash": None}
    probability = candidate.get("execution_probability")
    if isinstance(probability, bool) or not isinstance(probability, (int, float)) or not 0 <= probability <= 1:
        return {"status": "rejected", "simulated": True, "reason": "explicit execution probability is required", "pre_tip_hash": None, "fill_hash": None}
    try:
        bid = _price(book.get("bid"), "bid")
        ask = _price(book.get("ask"), "ask")
        limit = _price(candidate.get("limit_price"), "limit_price")
        fee = float(book.get("fee_per_unit", 0.0))
        bid_depth = book.get("bid_depth")
        ask_depth = book.get("ask_depth")
    except (ValueError, TypeError) as exc:
        return {"status": "rejected", "simulated": True, "reason": str(exc), "pre_tip_hash": None, "fill_hash": None}
    if bid > ask or not 0 <= fee < 1:
        return {"status": "rejected", "simulated": True, "reason": "invalid book or fee", "pre_tip_hash": None, "fill_hash": None}
    if not isinstance(bid_depth, int) or not isinstance(ask_depth, int) or isinstance(bid_depth, bool) or isinstance(ask_depth, bool) or bid_depth < 0 or ask_depth < 0:
        return {"status": "rejected", "simulated": True, "reason": "integer bid/ask depth is required", "pre_tip_hash": None, "fill_hash": None}
    fill_price = ask if side == "YES" else 1.0 - bid
    available_depth = ask_depth if side == "YES" else bid_depth
    if fill_price > limit or probability - fill_price < float(protocol.get("min_execution_edge", 0.03)):
        return {"status": "rejected", "simulated": True, "reason": "limit_or_execution_edge_gate", "pre_tip_hash": None, "fill_hash": None}
    fill_units = min(units, available_depth, int(candidate.get("max_units", units)))
    if fill_units < 1:
        return {"status": "rejected", "simulated": True, "reason": "no_liquidity", "pre_tip_hash": None, "fill_hash": None}
    sealed_at = sealed_at or utc_now()
    fill_at = fill_at or utc_now()
    if parse_timestamp(fill_at) < parse_timestamp(sealed_at):
        raise ValueError("fill timestamp cannot precede pre-tip seal")
    pre_payload = {
        "candidate_sha256": payload_hash(candidate),
        "book_sha256": payload_hash(book),
        "protocol_sha256": protocol.get("protocol_sha256"),
        "strategy_result_sha256": payload_hash(strategy_result),
        "execution_market_id": book["market_id"],
        "side": side,
        "limit_price": limit,
        "requested_units": units,
        "simulated": True,
    }
    pre = append_entry(ledger_path, "pre_tip", pre_payload, sealed_at)
    fill_payload = {
        "pre_tip_hash": pre["entry_hash"],
        "execution_market_id": book["market_id"],
        "side": side,
        "fill_price": fill_price,
        "fill_units": fill_units,
        "partial": fill_units < units,
        "fee_per_unit": fee,
        "estimated_fees": fee * fill_units,
        "simulated": True,
        "actual_order_id": None,
        "book_observed_at": book["observed_at"],
        "source_url": book.get("source_url"),
    }
    fill = append_entry(ledger_path, "paper_fill", fill_payload, fill_at)
    return {
        "status": "partial_simulated_fill" if fill_units < units else "simulated_fill",
        "simulated": True,
        "gate": gate,
        "pre_tip_hash": pre["entry_hash"],
        "fill_hash": fill["entry_hash"],
        "fill": fill_payload,
    }


def reconcile_simulated_fill(simulation: dict, exchange_report: dict) -> dict:
    """Reconcile a simulator report without calling it actual exchange performance."""

    if not simulation.get("simulated") or simulation.get("fill_hash") is None:
        return {"status": "not_reconcilable", "actual_performance": None}
    fill = simulation["fill"]
    fields = ("execution_market_id", "side", "fill_price", "fill_units")
    mismatches = [field for field in fields if exchange_report.get(field) != fill.get(field)]
    reported_fees = exchange_report.get("fees")
    if reported_fees is not None and not math.isclose(float(reported_fees), float(fill["estimated_fees"]), abs_tol=1e-9):
        mismatches.append("fees")
    return {
        "status": "matched_simulated" if not mismatches else "mismatch",
        "mismatches": mismatches,
        "simulated": True,
        "actual_performance": None,
        "pre_tip_hash": simulation["pre_tip_hash"],
        "fill_hash": simulation["fill_hash"],
    }


def settle_simulated_position(simulation: dict, resolution: dict, ledger_path: Path, sealed_at: Optional[str] = None) -> dict:
    """Settle only with explicit verified binary resolution evidence."""

    if not simulation.get("simulated") or not simulation.get("fill_hash"):
        return {"status": "rejected", "reason": "missing simulated fill"}
    if resolution.get("game_settlement_eligible") is not True or resolution.get("resolution_verified") is not True:
        return {"status": "pending", "reason": "verified final and resolution are required", "actual_performance": None}
    if not resolution.get("source_url", "").startswith("https://") or not resolution.get("official_review_url", "").startswith("https://"):
        return {"status": "pending", "reason": "resolution source links are required", "actual_performance": None}
    outcome = resolution.get("outcome")
    side = simulation["fill"]["side"]
    if outcome not in {"YES", "NO"}:
        return {"status": "pending", "reason": "only explicit verified YES/NO outcomes are supported", "actual_performance": None}
    won = outcome == side
    units = simulation["fill"]["fill_units"]
    price = simulation["fill"]["fill_price"]
    fees = simulation["fill"]["estimated_fees"]
    profit = units * (1.0 - price) - fees if won else -units * price - fees
    payload = {
        "fill_hash": simulation["fill_hash"],
        "pre_tip_hash": simulation["pre_tip_hash"],
        "resolution_sha256": payload_hash(resolution),
        "outcome": outcome,
        "won": won,
        "simulated_profit_units": profit,
        "simulated": True,
        "actual_performance": None,
    }
    entry = append_entry(ledger_path, "settlement", payload, sealed_at or utc_now())
    return {
        "status": "settled_simulated",
        "simulated": True,
        "simulated_profit_units": profit,
        "actual_performance": None,
        "settlement_hash": entry["entry_hash"],
    }
