#!/usr/bin/env python3
"""Offline, fail-closed NBA strategy research utilities.

This module never contacts a sportsbook/exchange or places orders. It consumes
caller-supplied, already-settled observations and reports a fixed-fee, one-lot
paper simulation. It is not evidence of live fills or profitability.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from typing import Any, Iterable

SPEC_REQUIRED = {
    "strategy_id", "signal", "thresholds", "universe", "settlement_rule",
    "decision_time", "registered_at_utc", "holdout_start_utc",
    "max_contracts_per_event", "max_quote_age_seconds",
}
ROW_REQUIRED = {
    "event_id", "contract_ticker", "strategy_id", "decided_at_utc",
    "market_quote_at_utc", "market_source_retrieved_at_utc", "market_source_url",
    "settled_at_utc", "outcome_verified_at_utc", "outcome_source_url",
    "market_yes_ask_cents", "model_yes_probability", "outcome",
}
LEDGER_REQUIRED = {"record_type", "recorded_at_utc", "payload"}
GENESIS_HASH = "0" * 64


class DataError(ValueError):
    """Raised when an input fails a provenance or schema gate."""


def _parse_utc(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise DataError(f"{field} must be an ISO-8601 UTC timestamp")
    normalized = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise DataError(f"{field} is not a valid ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None or parsed.utcoffset().total_seconds() != 0:
        raise DataError(f"{field} must include UTC timezone information")
    return parsed.astimezone(timezone.utc)


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_spec(spec: Any) -> dict[str, Any]:
    if not isinstance(spec, dict):
        raise DataError("pre-registration must be a JSON object")
    missing = sorted(SPEC_REQUIRED - spec.keys())
    if missing:
        raise DataError("pre-registration missing: " + ", ".join(missing))
    for key in ("strategy_id", "signal", "settlement_rule"):
        if not isinstance(spec[key], str) or not spec[key].strip():
            raise DataError(f"{key} must be a non-empty string")
    if not isinstance(spec["thresholds"], dict) or not spec["thresholds"]:
        raise DataError("thresholds must be a non-empty object fixed before evaluation")
    if not isinstance(spec["universe"], list) or not spec["universe"] or any(not isinstance(x, str) or not x for x in spec["universe"]):
        raise DataError("universe must be a non-empty list of non-empty strings")
    _parse_utc(spec["registered_at_utc"], "registered_at_utc")
    holdout = _parse_utc(spec["holdout_start_utc"], "holdout_start_utc")
    decision_time = _parse_utc(spec["decision_time"], "decision_time")
    if decision_time >= holdout:
        raise DataError("holdout_start_utc must be later than decision_time")
    registered = _parse_utc(spec["registered_at_utc"], "registered_at_utc")
    if registered >= decision_time:
        raise DataError("strategy registration must be strictly before the registered decision_time")
    limit = spec["max_contracts_per_event"]
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise DataError("max_contracts_per_event must be a positive integer")
    max_quote_age = spec["max_quote_age_seconds"]
    if isinstance(max_quote_age, bool) or not isinstance(max_quote_age, int) or max_quote_age < 1:
        raise DataError("max_quote_age_seconds must be a positive integer frozen before evaluation")
    edge = spec["thresholds"].get("min_yes_edge")
    if isinstance(edge, bool) or not isinstance(edge, (int, float)) or not math.isfinite(edge) or not 0 <= edge <= 1:
        raise DataError("thresholds.min_yes_edge must be a fixed probability between 0 and 1")
    return spec


def freeze_spec(spec: dict[str, Any], output: Path) -> str:
    """Create-only write of a canonical frozen specification and its digest."""
    validate_spec(spec)
    document = {"schema_version": 1, "spec": spec, "sha256": sha256_hex(_canonical(spec))}
    output.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive create: never silently overwrite a prior registration.
    try:
        with output.open("x", encoding="utf-8") as stream:
            json.dump(document, stream, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write("\n")
    except FileExistsError as exc:
        raise DataError(f"refusing to overwrite frozen registration: {output}") from exc
    return document["sha256"]


def load_frozen(path: Path) -> tuple[dict[str, Any], str]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        spec = document["spec"]
        digest = document["sha256"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise DataError(f"cannot read frozen registration: {exc}") from exc
    validate_spec(spec)
    actual = sha256_hex(_canonical(spec))
    if digest != actual:
        raise DataError("frozen registration hash mismatch")
    return spec, actual


def _official_https_url(value: Any, field: str, allowed_domains: tuple[str, ...]) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DataError(f"{field} must be an HTTPS source URL")
    parsed = urlparse(value.strip())
    host = (parsed.hostname or "").lower().rstrip(".")
    trusted_host = any(host == domain or host.endswith("." + domain) for domain in allowed_domains)
    if parsed.scheme != "https" or not trusted_host:
        raise DataError(f"{field} must use HTTPS on an allowed official source domain: {', '.join(allowed_domains)}")
    return value.strip()


def _number(value: Any, field: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise DataError(f"{field} must be numeric") from exc
    if not math.isfinite(result):
        raise DataError(f"{field} must be finite")
    return result


def validate_rows(rows: Iterable[dict[str, Any]], spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate settled observations and reject duplicate or future information."""
    validate_spec(spec)
    checked: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    universe = set(spec["universe"])
    for index, source in enumerate(rows, 1):
        if not isinstance(source, dict):
            raise DataError(f"row {index} must be an object")
        missing = sorted(ROW_REQUIRED - source.keys())
        if missing:
            raise DataError(f"row {index} missing: " + ", ".join(missing))
        row = dict(source)
        for field in ("event_id", "contract_ticker", "strategy_id"):
            if not isinstance(row[field], str) or not row[field].strip():
                raise DataError(f"row {index} {field} must be non-empty")
        if row["strategy_id"] != spec["strategy_id"]:
            raise DataError(f"row {index} strategy_id does not match frozen registration")
        if row["contract_ticker"] not in universe and "*" not in universe:
            raise DataError(f"row {index} contract_ticker is outside frozen universe")
        decided = _parse_utc(row["decided_at_utc"], f"row {index} decided_at_utc")
        market_quote = _parse_utc(row["market_quote_at_utc"], f"row {index} market_quote_at_utc")
        market_retrieved = _parse_utc(row["market_source_retrieved_at_utc"], f"row {index} market_source_retrieved_at_utc")
        settled = _parse_utc(row["settled_at_utc"], f"row {index} settled_at_utc")
        outcome_verified = _parse_utc(row["outcome_verified_at_utc"], f"row {index} outcome_verified_at_utc")
        _official_https_url(row["market_source_url"], f"row {index} market_source_url", ("kalshi.com", "kalshi.co"))
        _official_https_url(row["outcome_source_url"], f"row {index} outcome_source_url", ("nba.com",))
        if market_quote > decided or market_retrieved > decided:
            raise DataError(f"row {index} market quote and retrieval must be no later than decision")
        quote_age = (decided - market_quote).total_seconds()
        if quote_age > spec["max_quote_age_seconds"]:
            raise DataError(f"row {index} market quote exceeds frozen max_quote_age_seconds")
        if market_retrieved < market_quote:
            raise DataError(f"row {index} market retrieval cannot precede the quote timestamp")
        if outcome_verified < settled:
            raise DataError(f"row {index} outcome verification cannot precede settlement")
        if settled <= decided:
            raise DataError(f"row {index} settlement must occur after decision")
        if decided < _parse_utc(spec["decision_time"], "decision_time"):
            raise DataError(f"row {index} decision precedes frozen decision_time")
        ask = _number(row["market_yes_ask_cents"], f"row {index} market_yes_ask_cents")
        probability = _number(row["model_yes_probability"], f"row {index} model_yes_probability")
        if not ask.is_integer() or not 1 <= ask <= 99:
            raise DataError(f"row {index} market_yes_ask_cents must be an integer from 1 through 99")
        if not 0 <= probability <= 1:
            raise DataError(f"row {index} model_yes_probability must be between 0 and 1")
        if row["outcome"] not in ("yes", "no"):
            raise DataError(f"row {index} outcome must be 'yes' or 'no'")
        key = (row["event_id"], row["contract_ticker"], row["strategy_id"])
        if key in seen:
            raise DataError(f"duplicate settled observation at row {index}: {key}")
        seen.add(key)
        row["_decided"] = decided
        row["_settled"] = settled
        row["_ask_cents"] = int(ask)
        row["_probability"] = probability
        checked.append(row)
    return checked


def _scores(probabilities: list[float], outcomes: list[int]) -> dict[str, float | None]:
    if not outcomes:
        return {"brier": None, "log_loss": None}
    epsilon = 1e-15
    brier = sum((p - y) ** 2 for p, y in zip(probabilities, outcomes)) / len(outcomes)
    log_loss = -sum(y * math.log(max(epsilon, min(1 - epsilon, p))) + (1 - y) * math.log(max(epsilon, min(1 - epsilon, 1 - p))) for p, y in zip(probabilities, outcomes)) / len(outcomes)
    return {"brier": brier, "log_loss": log_loss}


def evaluate(spec: dict[str, Any], rows: Iterable[dict[str, Any]], fee_cents_per_contract: float) -> dict[str, Any]:
    """Compute holdout proper scores and explicitly simplified one-lot YES simulation."""
    checked = validate_rows(rows, spec)
    fee = _number(fee_cents_per_contract, "fee_cents_per_contract")
    if fee < 0 or fee >= 100:
        raise DataError("fee_cents_per_contract must be explicitly supplied in [0, 100)")
    holdout_start = _parse_utc(spec["holdout_start_utc"], "holdout_start_utc")
    holdout = [r for r in checked if r["_decided"] >= holdout_start]
    labels = [1 if r["outcome"] == "yes" else 0 for r in holdout]
    model_ps = [r["_probability"] for r in holdout]
    market_ps = [r["_ask_cents"] / 100 for r in holdout]
    edge_threshold = float(spec["thresholds"]["min_yes_edge"])
    limit = int(spec["max_contracts_per_event"])
    trades = []
    total_cost = 0.0
    total_pnl = 0.0
    for row in holdout:
        edge = row["_probability"] - row["_ask_cents"] / 100
        if edge + 1e-12 < edge_threshold:
            continue
        quantity = limit
        cost = quantity * (row["_ask_cents"] + fee)
        payout = quantity * 100 if row["outcome"] == "yes" else 0
        pnl = payout - cost
        total_cost += cost
        total_pnl += pnl
        trades.append({
            "event_id": row["event_id"], "contract_ticker": row["contract_ticker"],
            "decided_at_utc": row["decided_at_utc"], "outcome": row["outcome"],
            "model_yes_probability": row["_probability"], "market_yes_ask_cents": row["_ask_cents"],
            "model_minus_ask_edge": edge, "quantity": quantity,
            "assumed_fee_cents_per_contract": fee, "net_pnl_cents": pnl,
        })
    return {
        "status": "research_only_no_live_execution",
        "publication_gate": {
            "status": "blocked",
            "reason": "This utility does not enforce minimum sample size, uncertainty bounds, multiple-testing correction, team/luck diagnostics, correlation calibration, adversarial subgroup tests, or complete execution costs.",
        },
        "strategy_id": spec["strategy_id"],
        "holdout_start_utc": spec["holdout_start_utc"],
        "observations_total": len(checked), "observations_holdout": len(holdout),
        "holdout_model_scores": _scores(model_ps, labels),
        "holdout_as_quoted_yes_ask_baseline_scores": _scores(market_ps, labels),
        "paper_simulation": {
            "trade_count": len(trades), "contract_count": sum(t["quantity"] for t in trades),
            "explicit_fixed_fee_cents_per_contract": fee,
            "net_pnl_cents": total_pnl,
            "net_return_on_assumed_cost": total_pnl / total_cost if total_cost else None,
            "assumptions": ["one-lot YES buys at recorded ask", "every assumed order fills completely", "fixed supplied fee per contract", "no spread movement, queue position, partial fills, limits, or portfolio-level risk"],
            "trades": trades,
        },
        "limitations": ["A non-empty holdout is not statistical evidence by itself.", "Market ask is not a calibrated market probability; it is shown only as an as-quoted baseline.", "Fee schedule and fill model must be verified from official current terms before use.", "This tool cannot establish a live edge or safely place orders."],
    }


def read_rows(path: Path) -> list[dict[str, Any]]:
    try:
        with path.open(newline="", encoding="utf-8") as stream:
            return list(csv.DictReader(stream))
    except OSError as exc:
        raise DataError(f"cannot read observations CSV: {exc}") from exc


def _ledger_body(entry: dict[str, Any]) -> dict[str, Any]:
    return {"sequence": entry["sequence"], "previous_hash": entry["previous_hash"], "record_type": entry["record_type"], "recorded_at_utc": entry["recorded_at_utc"], "payload": entry["payload"]}


def verify_ledger(path: Path) -> tuple[int, str]:
    previous = GENESIS_HASH
    count = 0
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise DataError(f"cannot read ledger: {exc}") from exc
    for number, line in enumerate(lines, 1):
        try:
            entry = json.loads(line)
            if not isinstance(entry, dict) or not LEDGER_REQUIRED <= entry.keys():
                raise DataError(f"ledger line {number} has missing required fields")
            if entry.get("sequence") != number or entry.get("previous_hash") != previous:
                raise DataError(f"ledger chain link is invalid at line {number}")
            _parse_utc(entry["recorded_at_utc"], f"ledger line {number} recorded_at_utc")
            expected = sha256_hex(_canonical(_ledger_body(entry)))
            if entry.get("hash") != expected:
                raise DataError(f"ledger hash mismatch at line {number}")
            previous = expected
            count += 1
        except json.JSONDecodeError as exc:
            raise DataError(f"invalid JSON in ledger line {number}") from exc
    return count, previous


def append_ledger(path: Path, record_type: str, recorded_at_utc: str, payload: Any) -> str:
    if not isinstance(record_type, str) or not record_type.strip():
        raise DataError("record_type must be non-empty")
    _parse_utc(recorded_at_utc, "recorded_at_utc")
    if not isinstance(payload, dict):
        raise DataError("ledger payload must be a JSON object")
    count, previous = verify_ledger(path) if path.exists() else (0, GENESIS_HASH)
    entry = {"sequence": count + 1, "previous_hash": previous, "record_type": record_type, "recorded_at_utc": recorded_at_utc, "payload": payload}
    entry["hash"] = sha256_hex(_canonical(_ledger_body(entry)))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    return entry["hash"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze_parser = commands.add_parser("freeze", help="create a write-once strategy pre-registration")
    freeze_parser.add_argument("--spec", required=True, type=Path)
    freeze_parser.add_argument("--output", required=True, type=Path)
    verify_parser = commands.add_parser("verify-freeze", help="verify frozen strategy digest")
    verify_parser.add_argument("--file", required=True, type=Path)
    eval_parser = commands.add_parser("evaluate", help="score supplied settled CSV rows on frozen holdout")
    eval_parser.add_argument("--frozen", required=True, type=Path)
    eval_parser.add_argument("--csv", required=True, type=Path)
    eval_parser.add_argument("--fee-cents-per-contract", required=True, type=float)
    eval_parser.add_argument("--output", type=Path)
    ledger_add = commands.add_parser("ledger-append", help="append a hash-chained JSON record")
    ledger_add.add_argument("--ledger", required=True, type=Path)
    ledger_add.add_argument("--type", required=True)
    ledger_add.add_argument("--recorded-at-utc", required=True)
    ledger_add.add_argument("--payload", required=True, type=Path)
    ledger_check = commands.add_parser("ledger-verify", help="verify every hash in a local append-only ledger")
    ledger_check.add_argument("--ledger", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "freeze":
            spec = json.loads(args.spec.read_text(encoding="utf-8"))
            print(f"Frozen strategy SHA-256: {freeze_spec(spec, args.output)}")
        elif args.command == "verify-freeze":
            _, digest = load_frozen(args.file)
            print(f"Verified frozen strategy SHA-256: {digest}")
        elif args.command == "evaluate":
            spec, _ = load_frozen(args.frozen)
            report = evaluate(spec, read_rows(args.csv), args.fee_cents_per_contract)
            rendered = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
            if args.output:
                args.output.write_text(rendered, encoding="utf-8")
            else:
                print(rendered, end="")
        elif args.command == "ledger-append":
            payload = json.loads(args.payload.read_text(encoding="utf-8"))
            print(f"Ledger entry SHA-256: {append_ledger(args.ledger, args.type, args.recorded_at_utc, payload)}")
        elif args.command == "ledger-verify":
            count, tip = verify_ledger(args.ledger)
            print(f"Verified {count} ledger entries; tip SHA-256: {tip}")
        return 0
    except (DataError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
