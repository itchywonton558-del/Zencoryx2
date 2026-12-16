#!/usr/bin/env python3
"""Tamper-evident SHA-256 hash-chained ledger for pre-tip commitments & settlements."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
LEDGER_PATH = DATA / "ledger.jsonl"
ROOTS_PATH = DATA / "ledger_roots.json"
GENESIS_HASH = "0" * 64


def canonical_json(obj: dict[str, Any]) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_entries(path: Path = LEDGER_PATH) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    entries: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            entries.append(json.loads(line))
    return entries


def append_entry(payload: dict[str, Any], path: Path = LEDGER_PATH) -> dict[str, Any]:
    existing = read_entries(path)
    prev_hash = existing[-1]["entry_hash"] if existing else GENESIS_HASH
    seq = len(existing) + 1
    body = {
        "seq": seq,
        "prev_hash": prev_hash,
        "recorded_at_utc": payload.get("recorded_at_utc")
        or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        **payload,
    }
    entry_hash = sha256_hex(canonical_json(body))
    record = {**body, "entry_hash": entry_hash}
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(canonical_json(record) + "\n")
    return record


def verify_chain(path: Path = LEDGER_PATH) -> dict[str, Any]:
    entries = read_entries(path)
    expected_prev = GENESIS_HASH
    errors: list[str] = []
    for idx, rec in enumerate(entries, start=1):
        claimed_hash = rec.get("entry_hash", "")
        body = {k: v for k, v in rec.items() if k != "entry_hash"}
        recomputed = sha256_hex(canonical_json(body))
        if rec.get("seq") != idx:
            errors.append(f"seq mismatch at row {idx}: got {rec.get('seq')}")
        if rec.get("prev_hash") != expected_prev:
            errors.append(f"prev_hash break at seq {idx}")
        if claimed_hash != recomputed:
            errors.append(f"entry_hash tamper detected at seq {idx}")
        expected_prev = claimed_hash
    return {
        "valid": len(errors) == 0,
        "entry_count": len(entries),
        "chain_tip_hash": expected_prev if entries else GENESIS_HASH,
        "errors": errors,
        "verified_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def write_roots(path: Path = LEDGER_PATH, roots_path: Path = ROOTS_PATH) -> dict[str, Any]:
    v = verify_chain(path)
    entries = read_entries(path)
    pre_tip = sum(1 for e in entries if e.get("event_type") == "PRE_TIP_COMMIT")
    settled = sum(1 for e in entries if e.get("event_type") == "SETTLEMENT")
    retro = sum(1 for e in entries if e.get("event_type") == "RETROSPECTIVE_CASE_STUDY")
    summary = {
        **v,
        "pre_tip_commitments": pre_tip,
        "settlements": settled,
        "retrospective_case_studies": retro,
        "last_settlement_stamp_utc": next(
            (e.get("recorded_at_utc") for e in reversed(entries) if e.get("event_type") == "SETTLEMENT"),
            None,
        ),
    }
    roots_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def seed_pre_tip_commitments() -> None:
    """Seed tamper-evident pre-tip commitments for Dec 16 slate projections (stake=$0, Bet gated)."""
    model_path = DATA / "model_outputs.json"
    model = json.loads(model_path.read_text(encoding="utf-8"))
    if LEDGER_PATH.exists():
        LEDGER_PATH.unlink()

    ts = "2026-12-16T06:58:00Z"  # Strictly before Dec 16 7:00 PM ET (2026-12-17T00:00Z) tips!

    # One explicitly labeled retrospective settled case study (never disguised as pre-tip!)
    append_entry({
        "recorded_at_utc": ts,
        "event_type": "RETROSPECTIVE_CASE_STUDY",
        "surface": "projection",
        "nba_game_id": "0022600355",
        "date": "2026-12-14",
        "matchup": "BKN@DET",
        "kalshi_ticker": "KXNBAGAME-26DEC14BKNDET-DET",
        "pregame_kalshi_prob_det": 0.75,
        "official_final": "BKN 108, DET 106",
        "quarter_scores": {"BKN": [22, 30, 25, 31], "DET": [28, 24, 29, 25]},
        "outcome": "NO",
        "stake_usd": 0.0,
        "note": "Retrospective upset audit (NOT a pre-tip commitment). Illustrates -$0.75 settlement drop.",
        "source_url": "https://www.cbssports.com/nba/gametracker/boxscore/NBA_20261214_BKN@DET/",
    })

    for row in model["surfaces"]["projection"]:
        if row["date"] != "2026-12-16":
            continue
        append_entry({
            "recorded_at_utc": ts,
            "event_type": "PRE_TIP_COMMIT",
            "surface": "projection",
            "bet_surface_status": row["bet_surface_status"],
            "nba_game_id": row["nba_game_id"],
            "date": row["date"],
            "tip_et": row["tip_et"],
            "matchup": row["matchup"],
            "kalshi_event_ticker": row["kalshi_event_ticker"],
            "headline_disagreement_prob": row["headline_disagreement_prob"],
            "est_a_prob_home": row["est_a_efficiency_prob_home"],
            "est_b_prob_home": row["est_b_srs_prob_home"],
            "secondary_blended_prob_home": row["secondary_blended_prob_home"],
            "model_total_poss_ppp": row["model_total_poss_ppp"],
            "dk_home_spread": row["dk_home_spread"],
            "dk_total": row["dk_total"],
            "luck_gate_excluded": row["luck_gate_excluded"],
            "stake_usd": 0.0,
            "source_url": row["source_url"],
        })

    roots = write_roots()
    print(f"Seeded {roots['entry_count']} ledger entries | valid={roots['valid']} | tip={roots['chain_tip_hash'][:16]}...")


if __name__ == "__main__":
    seed_pre_tip_commitments()
