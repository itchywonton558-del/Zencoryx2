"""Tamper-evident SHA-256 hash-chained ledger and Final-only settlement engine."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

GENESIS_PREV_HASH = "0" * 64


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_entry_hash(seq: int, prev_hash: str, record_type: str, timestamp_utc: str, payload: dict[str, Any]) -> str:
    body = {
        "seq": seq,
        "prev_hash": prev_hash,
        "record_type": record_type,
        "timestamp_utc": timestamp_utc,
        "payload": payload,
    }
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


def hash_preregistration(doc: dict[str, Any]) -> str:
    clean = {k: v for k, v in doc.items() if k != "sha256_hash"}
    return hashlib.sha256(canonical_json(clean).encode("utf-8")).hexdigest()


def read_ledger(path: str | Path) -> list[dict[str, Any]]:
    p = Path(path)
    if not p.exists():
        return []
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def append_record(
    path: str | Path,
    record_type: str,
    payload: dict[str, Any],
    timestamp_utc: str | None = None,
) -> dict[str, Any]:
    rows = read_ledger(path)
    seq = len(rows)
    prev_hash = rows[-1]["sha256_hash"] if rows else GENESIS_PREV_HASH
    ts = timestamp_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    digest = compute_entry_hash(seq, prev_hash, record_type, ts, payload)
    entry = {
        "seq": seq,
        "prev_hash": prev_hash,
        "record_type": record_type,
        "timestamp_utc": ts,
        "payload": payload,
        "sha256_hash": digest,
    }
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(canonical_json(entry) + "\n")
    return entry


def verify_chain(path: str | Path) -> dict[str, Any]:
    rows = read_ledger(path)
    if not rows:
        return {"valid": True, "count": 0, "head_hash": GENESIS_PREV_HASH, "errors": []}
    errors: list[str] = []
    expected_prev = GENESIS_PREV_HASH
    for expected_seq, row in enumerate(rows):
        if row.get("seq") != expected_seq:
            errors.append(f"Row {expected_seq}: seq mismatch (got {row.get('seq')})")
        if row.get("prev_hash") != expected_prev:
            errors.append(f"Row {expected_seq}: prev_hash broken")
        recomputed = compute_entry_hash(
            row["seq"], row["prev_hash"], row["record_type"], row["timestamp_utc"], row["payload"]
        )
        if row.get("sha256_hash") != recomputed:
            errors.append(f"Row {expected_seq}: sha256_hash tampered")
        expected_prev = row.get("sha256_hash", "")
    return {"valid": len(errors) == 0, "count": len(rows), "head_hash": expected_prev, "errors": errors}


def can_settle_game(game: dict[str, Any]) -> tuple[bool, str]:
    """Strictly refuse settlement unless official Final status is verified."""
    if game.get("status") != "Final":
        return (False, f"status is '{game.get('status')}' (must be 'Final')")
    away_s = game.get("away_score")
    home_s = game.get("home_score")
    if away_s is None or home_s is None:
        return (False, "missing final score")
    qs = game.get("quarter_scores")
    if qs is not None:
        if sum(qs.get("away", [])) != away_s or sum(qs.get("home", [])) != home_s:
            return (False, "quarter_scores sum does not equal final score")
    return (True, "verified Final")


def settle_from_official_finals(
    ledger_path: str | Path,
    games_doc: dict[str, Any],
    timestamp_utc: str | None = None,
) -> dict[str, Any]:
    """Append settlement stamps for verified Final games not yet stamped."""
    rows = read_ledger(ledger_path)
    already_settled = {
        r["payload"].get("game_id") for r in rows if r.get("record_type") == "OFFICIAL_SETTLEMENT_STAMP"
    }
    settled: list[str] = []
    refused: list[dict[str, str]] = []
    for g in games_doc.get("games", []):
        gid = g["game_id"]
        if gid in already_settled:
            continue
        ok, reason = can_settle_game(g)
        if not ok:
            refused.append({"game_id": gid, "matchup": f"{g['away']}@{g['home']}", "reason": reason})
            continue
        winner = g["home"] if g["home_score"] > g["away_score"] else g["away"]
        append_record(
            ledger_path,
            "OFFICIAL_SETTLEMENT_STAMP",
            {
                "game_id": gid,
                "date": g["date"],
                "matchup": f"{g['away']}@{g['home']}",
                "away_score": g["away_score"],
                "home_score": g["home_score"],
                "winner": winner,
                "quarter_scores_verified": g.get("quarter_scores") is not None,
                "source_url": g["source_url"],
            },
            timestamp_utc=timestamp_utc,
        )
        settled.append(gid)
    return {"settled_game_ids": settled, "refused": refused, "chain_check": verify_chain(ledger_path)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify or settle tamper-evident ledger.")
    parser.add_argument("--ledger", default="data/ledger/picks.jsonl")
    parser.add_argument("--games", default="data/games.json")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--settle", action="store_true")
    args = parser.parse_args()
    if args.settle:
        games_doc = json.loads(Path(args.games).read_text(encoding="utf-8"))
        print(json.dumps(settle_from_official_finals(args.ledger, games_doc), indent=2))
    if args.verify or not args.settle:
        res = verify_chain(args.ledger)
        print(json.dumps(res, indent=2))
        if not res["valid"]:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
