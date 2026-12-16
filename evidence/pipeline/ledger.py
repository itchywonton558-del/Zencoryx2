"""Tamper-evident SHA-256 ledger for pre-registrations, pre-tip snapshots, and bets.

Settlement strictly refuses any game without official NBA game_status == 3 (Final).
Kalshi demo finalized statuses are NEVER accepted as ground truth.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any


def canonical_json(payload: dict[str, Any]) -> str:
    """Deterministic JSON serialization matching browser WebCrypto verification."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_payload(payload: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def _parse_utc(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)


def create_ledger_entry(
    entry_id: str,
    kind: str,
    surface: str,
    payload: dict[str, Any],
    published_utc: str,
    source_url: str,
    tip_utc: str | None = None,
) -> dict[str, Any]:
    if surface not in ("preregistration", "projection", "bet"):
        raise ValueError(f"Invalid surface: {surface}")
    pre_tip_ok = None
    if tip_utc is not None:
        pre_tip_ok = _parse_utc(published_utc) < _parse_utc(tip_utc)
        if surface == "bet" and not pre_tip_ok:
            raise ValueError("Cannot publish a bet entry at or after scheduled tip-off.")
    digest = sha256_payload(payload)
    return {
        "entry_id": entry_id,
        "kind": kind,
        "surface": surface,
        "published_utc": published_utc,
        "tip_utc": tip_utc,
        "pre_tip_verified": pre_tip_ok,
        "sha256": digest,
        "payload": payload,
        "source_url": source_url,
        "settlement": None,
    }


def verify_entry_hash(entry: dict[str, Any]) -> bool:
    return sha256_payload(entry["payload"]) == entry["sha256"]


def verify_ledger(ledger: dict[str, Any]) -> dict[str, Any]:
    entries = ledger.get("entries", [])
    bad = [e["entry_id"] for e in entries if not verify_entry_hash(e)]
    post_tip_bets = [
        e["entry_id"]
        for e in entries
        if e["surface"] == "bet" and e.get("tip_utc") and not (_parse_utc(e["published_utc"]) < _parse_utc(e["tip_utc"]))
    ]
    return {
        "total_entries": len(entries),
        "valid_hashes": len(entries) - len(bad),
        "tampered_ids": bad,
        "post_tip_bet_ids": post_tip_bets,
        "ok": len(bad) == 0 and len(post_tip_bets) == 0,
    }


def settle_entry(
    entry: dict[str, Any],
    official_game: dict[str, Any],
    settled_utc: str,
    result_source: str = "nba_official",
) -> dict[str, Any]:
    """Settle a ledger entry ONLY from an official NBA final score (game_status == 3)."""
    if result_source != "nba_official":
        raise ValueError(
            f"Refusing settlement from '{result_source}'. Only 'nba_official' verified finals are allowed "
            "(Kalshi demo finalized statuses are blocked due to premature-settlement anomaly)."
        )
    if official_game.get("game_status") != 3:
        raise ValueError(
            f"Game {official_game.get('game_id')} is not final (game_status={official_game.get('game_status')}, "
            f"status='{official_game.get('status_text')}'). Refusing to settle."
        )
    if not verify_entry_hash(entry):
        raise ValueError(f"Entry {entry['entry_id']} failed SHA-256 tamper verification prior to settlement.")

    away_s = official_game["away_score"]
    home_s = official_game["home_score"]
    if away_s is None or home_s is None:
        raise ValueError("Final game is missing official score fields.")

    winner = official_game["home"] if home_s > away_s else official_game["away"]
    stamp_payload = {
        "entry_id": entry["entry_id"],
        "entry_sha256": entry["sha256"],
        "game_id": official_game["game_id"],
        "away": official_game["away"],
        "home": official_game["home"],
        "away_score": away_s,
        "home_score": home_s,
        "winner": winner,
        "settled_utc": settled_utc,
        "result_source": result_source,
    }
    entry["settlement"] = {
        **stamp_payload,
        "status": "settled_official_final",
        "source_url": official_game["source_url"],
        "stamp_sha256": sha256_payload(stamp_payload),
    }
    return entry
