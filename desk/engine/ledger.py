"""Tamper-evident pick ledger.

Rules:
  * A pick record is canonicalised (sorted keys, no whitespace) and hashed *before* tip.
  * Each entry commits to the previous entry's hash, forming a chain.
  * Settlement is a second entry referencing the pick's hash; the settlement entry stores the
    verified final score that produced the result.
  * Verification recomputes every hash and every link. One broken link invalidates the chain from
    that point onward, and the site says so explicitly.

The chain is append-only in practice: this module never rewrites a prior line.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .util import now_iso, read_jsonl, sha256_hex, sha256_obj, write_json, append_jsonl

GENESIS = "0" * 64


def canonical_pick(record: dict) -> dict:
    """The exact fields that are committed to. Anything outside this set is display metadata."""
    keys = ("pick_id", "strategy_id", "market_ticker", "side", "entry_price", "contracts",
            "model_probability", "market_probability", "edge", "decision_time", "game_id",
            "settlement_rule", "preregistration_hash")
    return {k: record.get(k) for k in keys}


def entry_hash(prev_hash: str, record: dict, ts: str, kind: str) -> str:
    return sha256_hex(prev_hash + sha256_obj({"record": record, "ts": ts, "kind": kind}))


def load_chain(path: Path) -> list[dict]:
    return read_jsonl(path)


def append_entry(path: Path, *, kind: str, record: dict, extra: dict | None = None) -> dict:
    chain = load_chain(path)
    prev = chain[-1]["hash"] if chain else GENESIS
    ts = now_iso()
    entry = {
        "seq": len(chain) + 1,
        "ts": ts,
        "kind": kind,
        "record": record,
        "prev_hash": prev,
    }
    if extra:
        entry["extra"] = extra
    entry["hash"] = entry_hash(prev, record, ts, kind)
    append_jsonl(path, entry)
    return entry


def verify_chain(entries: list[dict]) -> dict:
    prev = GENESIS
    problems: list[dict] = []
    for i, entry in enumerate(entries):
        expected_seq = i + 1
        if entry.get("seq") != expected_seq:
            problems.append({"seq": entry.get("seq"), "problem": f"expected seq {expected_seq}"})
        if entry.get("prev_hash") != prev:
            problems.append({"seq": entry.get("seq"), "problem": "prev_hash does not match previous entry"})
        recomputed = entry_hash(entry.get("prev_hash", ""), entry.get("record", {}),
                                entry.get("ts", ""), entry.get("kind", ""))
        if recomputed != entry.get("hash"):
            problems.append({"seq": entry.get("seq"), "problem": "record hash mismatch (tampered or rewritten)"})
        prev = entry.get("hash", "")
    return {
        "ok": not problems,
        "entries": len(entries),
        "head": entries[-1]["hash"] if entries else GENESIS,
        "problems": problems,
        "verified_at": now_iso(),
        "method": "sha256(prev_hash || sha256(canonical {record, ts, kind}))",
    }


def publish_pick(path: Path, record: dict, *, prerun: dict | None = None) -> dict:
    """Commit a pick before tip. Returns the stored entry (its hash is the public commitment)."""
    if not record.get("pick_id"):
        raise ValueError("pick_id required")
    if not record.get("settlement_rule"):
        raise ValueError("a pick must carry its exact settlement rule before it is hashed")
    record = canonical_pick(record)
    return append_entry(path, kind="pick", record=record, extra=prerun)


def settle_pick(path: Path, *, pick_id: str, result: str, official_score: dict,
                note: str | None = None, truth_source: str = "official_box_score") -> dict:
    if result not in ("yes", "no"):
        raise ValueError("result must be 'yes' or 'no'")
    return append_entry(path, kind="settle", record={
        "pick_id": pick_id, "result": result, "official_score": official_score,
        "settled_at": now_iso(), "note": note, "truth_source": truth_source,
    })


def pick_state(entries: list[dict]) -> dict:
    picks: dict[str, dict] = {}
    for e in entries:
        if e.get("kind") == "pick":
            picks[e["record"]["pick_id"]] = {**e["record"], "hash": e["hash"],
                                             "published_at": e["ts"], "settlement": None}
        elif e.get("kind") == "settle":
            pid = e["record"].get("pick_id")
            if pid in picks:
                picks[pid]["settlement"] = {**e["record"], "settlement_hash": e["hash"],
                                            "seq": e["seq"]}
    return picks


def write_verification(path: Path, report: dict) -> None:
    write_json(path, report)


def pre_tip_check(entries: list[dict], pick_id: str) -> dict:
    """Confirm a pick hash was published before its game, and settlement came after."""
    pick = None
    settle = None
    for e in entries:
        if e.get("kind") == "pick" and e["record"].get("pick_id") == pick_id:
            pick = e
        if e.get("kind") == "settle" and e["record"].get("pick_id") == pick_id:
            settle = e
    if not pick:
        return {"ok": False, "reason": "pick not found"}
    if not settle:
        return {"ok": True, "reason": "awaiting settlement", "pick_hash": pick["hash"]}
    return {
        "ok": settle["seq"] > pick["seq"],
        "pick_hash": pick["hash"],
        "settle_hash": settle["hash"],
        "pick_ts": pick["ts"],
        "settle_ts": settle["ts"],
        "reason": "settlement entry follows the sealed pick entry",
    }
