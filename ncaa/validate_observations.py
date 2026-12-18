#!/usr/bin/env python3
"""Fail-closed validator for NCAA quote snapshots (stdlib only).

Input: JSON array of quote objects conforming to observation.schema.json.
This validator checks provenance/time/integrity essentials before analysis; it
cannot establish that a source is official, a line was executable, or a value
is truthful. Those require source-specific verification and audit.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

COMPETITIONS = {"NCAA_MBB_D1": "basketball", "NCAA_WBB_D1": "basketball", "NCAA_FBS": "football"}
REQUIRED = ("sport", "competition", "event_id", "market_id", "selection", "line", "odds_decimal", "event_time_utc", "retrieved_at_utc", "source_url", "market_rules_url", "status")
STATUSES = {"open", "suspended", "closed", "settled", "unknown"}
SHA = re.compile(r"^[a-f0-9]{64}$")


def _time(value: Any, field: str, errors: list[str]) -> datetime | None:
    if not isinstance(value, str):
        errors.append(f"{field}: required ISO-8601 timestamp")
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        errors.append(f"{field}: invalid ISO-8601 timestamp")
        return None
    if parsed.tzinfo is None:
        errors.append(f"{field}: timezone offset required")
        return None
    return parsed.astimezone(timezone.utc)


def validate(rows: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(rows, list):
        return ["root: expected a JSON array"]
    if not rows:
        return ["root: empty snapshot; no market data is available for analysis"]
    seen: set[tuple[str, str, str]] = set()
    for idx, row in enumerate(rows):
        prefix = f"row[{idx}]"
        if not isinstance(row, dict):
            errors.append(f"{prefix}: expected object")
            continue
        for key in row.keys() - set(REQUIRED) - {"player_id", "player_name", "bookmaker", "bid", "ask", "available_size", "raw_record_sha256", "contract_price", "contract_bid", "contract_ask", "bid_size", "ask_size"}:
            errors.append(f"{prefix}.{key}: unknown field; review schema before use")
        for key in REQUIRED:
            if key not in row:
                errors.append(f"{prefix}.{key}: missing required field")
        competition = row.get("competition")
        if competition not in COMPETITIONS:
            errors.append(f"{prefix}.competition: unsupported/unverified competition")
        elif row.get("sport") != COMPETITIONS[competition]:
            errors.append(f"{prefix}.sport: inconsistent with competition")
        for key in ("event_id", "market_id", "selection"):
            if not isinstance(row.get(key), str) or not row[key].strip():
                errors.append(f"{prefix}.{key}: non-empty string required")
        line = row.get("line")
        if line is not None and (isinstance(line, bool) or not isinstance(line, (int, float))):
            errors.append(f"{prefix}.line: number or null required; do not infer")
        odds = row.get("odds_decimal")
        if isinstance(odds, bool) or not isinstance(odds, (int, float)) or odds <= 1:
            errors.append(f"{prefix}.odds_decimal: decimal odds must be numeric and > 1")
        event_t = _time(row.get("event_time_utc"), f"{prefix}.event_time_utc", errors)
        retrieval_t = _time(row.get("retrieved_at_utc"), f"{prefix}.retrieved_at_utc", errors)
        if event_t and retrieval_t and retrieval_t < event_t:
            errors.append(f"{prefix}: retrieved_at precedes quote event_time")
        for key in ("source_url", "market_rules_url"):
            value = row.get(key)
            parsed = urlparse(value) if isinstance(value, str) else None
            if not parsed or parsed.scheme != "https" or not parsed.netloc:
                errors.append(f"{prefix}.{key}: absolute HTTPS URL required")
        if row.get("status") not in STATUSES:
            errors.append(f"{prefix}.status: unsupported status")
        for key in ("contract_price", "contract_bid", "contract_ask"):
            value = row.get(key)
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1):
                errors.append(f"{prefix}.{key}: contract price must be in [0,1] or null")
        for key in ("bid_size", "ask_size"):
            value = row.get(key)
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0):
                errors.append(f"{prefix}.{key}: size must be non-negative or null")
        sha = row.get("raw_record_sha256")
        if sha is not None and (not isinstance(sha, str) or not SHA.fullmatch(sha)):
            errors.append(f"{prefix}.raw_record_sha256: expected lowercase SHA-256 or null")
        identity = (str(row.get("market_id")), str(row.get("selection")), str(row.get("retrieved_at_utc")))
        if identity in seen:
            errors.append(f"{prefix}: duplicate market/selection/retrieval timestamp")
        seen.add(identity)
    return errors


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python3 ncaa/validate_observations.py SNAPSHOT.json", file=sys.stderr)
        return 2
    path = Path(argv[1])
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"cannot read valid JSON: {exc}", file=sys.stderr)
        return 2
    errors = validate(rows)
    if errors:
        print("REJECTED — no analysis permitted")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"STRUCTURE PASS — {len(rows)} observations. Source authenticity/executability still requires independent verification.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
