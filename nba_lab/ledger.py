"""Tamper-evident, append-only hash-chain ledger.

Each entry stores: seq, recorded_at (UTC), kind, payload, payload_sha256, prev_hash,
and entry_hash = sha256(canonical(entry without entry_hash)).
Verification recomputes every hash and checks the chain links. Git commit history
provides the external publication time: publish the entry hash in a commit before tip-off.
"""
import json
from pathlib import Path

from .canon import canonical_json, sha256_hex, sha256_obj, utc_now_iso

GENESIS = "0" * 64


def _entry_hash(entry: dict) -> str:
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return sha256_hex(canonical_json(body))


def load(path: Path) -> list:
    if not Path(path).exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def append(path: Path, kind: str, payload: dict, recorded_at: str | None = None) -> dict:
    entries = load(path)
    prev = entries[-1]["entry_hash"] if entries else GENESIS
    entry = {
        "seq": len(entries),
        "recorded_at": recorded_at or utc_now_iso(),
        "kind": kind,
        "payload": payload,
        "payload_sha256": sha256_obj(payload),
        "prev_hash": prev,
    }
    entry["entry_hash"] = _entry_hash(entry)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n")
    return entry


def verify(path: Path) -> dict:
    """Return {ok, count, errors}. Any edit, reorder, or deletion breaks the chain."""
    errors = []
    entries = load(path)
    prev = GENESIS
    for i, e in enumerate(entries):
        if e.get("seq") != i:
            errors.append(f"seq mismatch at index {i}")
        if e.get("prev_hash") != prev:
            errors.append(f"prev_hash mismatch at seq {e.get('seq')}")
        if e.get("payload_sha256") != sha256_obj(e.get("payload")):
            errors.append(f"payload hash mismatch at seq {e.get('seq')}")
        if e.get("entry_hash") != _entry_hash(e):
            errors.append(f"entry hash mismatch at seq {e.get('seq')}")
        prev = e.get("entry_hash", "")
    return {"ok": not errors, "count": len(entries), "errors": errors, "head": prev if entries else GENESIS}
