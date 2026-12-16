"""Append-only canonical SHA-256 ledger and official-final settlement."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import dt, digest, now, read_json, write_json


class LedgerError(ValueError):
    pass


def load(path: Path) -> dict:
    return read_json(path, {"schema": 1, "entries": []})


def verify(ledger: dict) -> dict:
    previous = "0" * 64
    for index, entry in enumerate(ledger.get("entries", [])):
        if entry.get("previous_hash") != previous:
            return {"valid": False, "index": index, "reason": "previous_hash_mismatch"}
        payload = {k: v for k, v in entry.items() if k != "hash"}
        if digest(payload) != entry.get("hash"):
            return {"valid": False, "index": index, "reason": "entry_hash_mismatch"}
        previous = entry["hash"]
    return {"valid": True, "entries": len(ledger.get("entries", [])), "head": previous if ledger.get("entries") else None}


def append(ledger: dict, payload: dict) -> dict:
    check = verify(ledger)
    if not check["valid"]:
        raise LedgerError(check["reason"])
    entry = {**payload, "previous_hash": check["head"] or "0" * 64}
    entry["hash"] = digest(entry)
    ledger["entries"].append(entry)
    return entry


def seal(ledger: dict, strategy: dict, pick: dict, tip: str, published_at: str | None = None) -> dict:
    published = published_at or now()
    if not dt(tip) or not dt(published) or dt(published) >= dt(tip):
        raise LedgerError("publication_must_precede_tip")
    if not strategy.get("frozen") or not strategy.get("signal") or not strategy.get("settlement_rule"):
        raise LedgerError("strategy_not_frozen")
    if not pick.get("id") or not pick.get("market_ticker") or not pick.get("side"):
        raise LedgerError("pick_incomplete")
    if any(e.get("type") == "seal" and e.get("pick", {}).get("id") == pick["id"] for e in ledger["entries"]):
        raise LedgerError("pick_already_sealed")
    return append(ledger, {"type": "seal", "published_at": published, "tip": tip, "strategy_hash": digest(strategy), "pick": pick})


def settle(ledger: dict, pick_id: str, result: dict, settled_at: str | None = None) -> dict:
    sealed = next((e for e in ledger["entries"] if e.get("type") == "seal" and e.get("pick", {}).get("id") == pick_id), None)
    if not sealed:
        raise LedgerError("pick_not_sealed")
    if any(e.get("type") == "settlement" and e.get("pick_id") == pick_id for e in ledger["entries"]):
        raise LedgerError("pick_already_settled")
    if not result.get("verified") or result.get("status") != "final" or not result.get("sources") or len(result["sources"]) < 2:
        raise LedgerError("official_final_not_verified")
    if result.get("home_score") is None or result.get("away_score") is None or result["home_score"] == result["away_score"]:
        raise LedgerError("final_score_invalid")
    stamp = settled_at or now()
    if not dt(stamp) or dt(stamp) < dt(sealed["published_at"]):
        raise LedgerError("invalid_settlement_timestamp")
    return append(ledger, {"type": "settlement", "pick_id": pick_id, "pick_hash": sealed["hash"], "result_hash": digest(result), "settled_at": stamp, "result": result})


def save(path: Path, ledger: dict) -> None:
    if not verify(ledger)["valid"]:
        raise LedgerError("invalid_ledger")
    write_json(path, ledger)
