"""Append-only SHA-256 hash chains for protocols, pre-tip picks, and settlement."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Optional

from .models import parse_timestamp, utc_now


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def payload_hash(value: Any) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def protocol_digest(protocol: dict) -> str:
    """Hash a protocol without its self-referential digest field."""

    material = {key: value for key, value in protocol.items() if key != "protocol_sha256"}
    return payload_hash(material)


def entry_hash(entry: dict) -> str:
    """Hash every field except the hash itself and optional verification metadata."""

    material = {key: value for key, value in entry.items() if key not in {"entry_hash", "verification"}}
    return payload_hash(material)


def make_entry(
    seq: int,
    entry_type: str,
    payload: dict,
    previous_hash: Optional[str],
    sealed_at: str,
) -> dict:
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 0:
        raise ValueError("seq must be a non-negative integer")
    if entry_type not in {"genesis", "protocol", "pre_tip", "paper_fill", "settlement", "review"}:
        raise ValueError("unsupported ledger entry type")
    parse_timestamp(sealed_at)
    if previous_hash is not None and (not isinstance(previous_hash, str) or len(previous_hash) != 64):
        raise ValueError("previous hash must be SHA-256 hex or null for genesis")
    entry = {
        "seq": seq,
        "entry_type": entry_type,
        "sealed_at": sealed_at,
        "payload": payload,
        "previous_hash": previous_hash,
    }
    entry["entry_hash"] = entry_hash(entry)
    return entry


def read_entries(path: Path) -> list[dict]:
    if not path.exists():
        return []
    entries = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSON on ledger line {line_number}: {exc.msg}") from exc
        if not isinstance(value, dict):
            raise ValueError(f"ledger line {line_number} is not an object")
        entries.append(value)
    return entries


def verify_entries(entries: list[dict]) -> dict:
    previous = None
    for expected_seq, entry in enumerate(entries):
        try:
            if entry.get("seq") != expected_seq:
                return {"valid": False, "error": f"sequence mismatch at entry {expected_seq}", "entries": expected_seq}
            if entry.get("previous_hash") != previous:
                return {"valid": False, "error": f"previous-hash mismatch at entry {expected_seq}", "entries": expected_seq}
            if expected_seq == 0 and entry.get("entry_type") != "genesis":
                return {"valid": False, "error": "first entry is not genesis", "entries": 0}
            if expected_seq > 0 and entry.get("entry_type") == "genesis":
                return {"valid": False, "error": "unexpected genesis entry", "entries": expected_seq}
            parse_timestamp(entry.get("sealed_at", ""))
            calculated = entry_hash(entry)
            if entry.get("entry_hash") != calculated:
                return {"valid": False, "error": f"entry-hash mismatch at entry {expected_seq}", "entries": expected_seq}
            previous = calculated
        except (ValueError, TypeError) as exc:
            return {"valid": False, "error": f"invalid entry {expected_seq}: {exc}", "entries": expected_seq}
    return {"valid": True, "entries": len(entries), "tip_hash": previous, "error": None}


def verify_chain(path: Path) -> dict:
    try:
        return verify_entries(read_entries(path))
    except (OSError, ValueError) as exc:
        return {"valid": False, "error": str(exc), "entries": 0, "tip_hash": None}


def append_entry(path: Path, entry_type: str, payload: dict, sealed_at: Optional[str] = None) -> dict:
    """Verify the entire existing chain before one atomic append.

    The caller must supply a pre-tip timestamp before any corresponding fill or
    settlement entry. This function does not place orders or contact a book.
    """

    entries = read_entries(path)
    state = verify_entries(entries)
    if entries and not state["valid"]:
        raise ValueError(f"refusing to append to invalid chain: {state['error']}")
    if not entries and entry_type != "genesis":
        genesis = make_entry(0, "genesis", {"protocol": "sports-slate-sha256-v1"}, None, sealed_at or utc_now())
        entries.append(genesis)
    previous = entries[-1]["entry_hash"] if entries else None
    entry = make_entry(len(entries), entry_type, payload, previous, sealed_at or utc_now())
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        if path.stat().st_size == 0 and entries:
            for existing in entries:
                handle.write(json.dumps(existing, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n")
        handle.write(json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    return entry


def seal_protocol(path: Path, protocol: dict, sealed_at: Optional[str] = None) -> dict:
    """Append a protocol only if its exact canonical payload has not been sealed."""

    digest = protocol_digest(protocol)
    entries = read_entries(path)
    state = verify_entries(entries)
    if entries and not state["valid"]:
        raise ValueError(f"refusing to seal against invalid chain: {state['error']}")
    for entry in entries:
        if entry.get("entry_type") == "protocol":
            if protocol_digest(entry.get("payload", {}).get("protocol", {})) == digest:
                return entry
            raise ValueError("a different protocol is already sealed; create a new versioned ledger")
    return append_entry(
        path,
        "protocol",
        {"protocol": protocol, "protocol_sha256": digest, "independent_of_other_sessions": False},
        sealed_at,
    )
