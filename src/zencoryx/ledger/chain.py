"""Tamper-evident pick ledger (hash chain).

Lifecycle:
  1. publish  — append pick BEFORE tip time; its hash is published (stored in
     data/ledger/published_hashes.json and printed for external notarization).
  2. settle   — after official resolution, append settlement stamp.
  3. verify   — recompute the whole chain; any edit breaks every later hash.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any

from ..config import DATA_DIR

LEDGER_DIR = DATA_DIR / "ledger"
CHAIN_PATH = LEDGER_DIR / "chain.jsonl"
PUBLISHED_PATH = LEDGER_DIR / "published_hashes.json"


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      default=str)


def _hash(entry: dict) -> str:
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(_canonical(body).encode()).hexdigest()


class Ledger:
    def __init__(self, chain_path: Path | None = None,
                 published_path: Path | None = None):
        self.chain_path = chain_path or CHAIN_PATH
        self.published_path = published_path or PUBLISHED_PATH
        self.entries: list[dict] = []
        if self.chain_path.exists():
            self.entries = [json.loads(l) for l in
                            self.chain_path.read_text().splitlines() if l.strip()]

    def _prev_hash(self) -> str:
        return self.entries[-1]["hash"] if self.entries else "GENESIS"

    def publish_pick(self, pick: dict) -> dict:
        """Append a pick (called BEFORE tip). Returns entry with its hash —
        the hash must be published before the event starts.

        The pick is deep-copied so later caller-side mutation (e.g. attaching
        the returned hash) can never corrupt the chained entry."""
        import copy
        entry = {
            "seq": len(self.entries),
            "type": "pick",
            "published_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "prev_hash": self._prev_hash(),
            "pick": copy.deepcopy(pick),
        }
        entry["hash"] = _hash(entry)
        self.entries.append(entry)
        self._flush()
        # record published hash
        pub = {}
        if self.published_path.exists():
            pub = json.loads(self.published_path.read_text())
        pub[pick.get("id", entry["hash"][:16])] = {
            "hash": entry["hash"], "seq": entry["seq"],
            "published_at": entry["published_at"],
            "tip_time": pick.get("tip_time"),
        }
        self.published_path.parent.mkdir(parents=True, exist_ok=True)
        self.published_path.write_text(json.dumps(pub, indent=2) + "\n")
        return entry

    def settle_pick(self, pick_id: str, outcome: dict) -> dict:
        """Append settlement stamp after official resolution."""
        entry = {
            "seq": len(self.entries),
            "type": "settlement",
            "settled_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "prev_hash": self._prev_hash(),
            "pick_id": pick_id,
            "outcome": outcome,
        }
        entry["hash"] = _hash(entry)
        self.entries.append(entry)
        self._flush()
        return entry

    def _flush(self) -> None:
        self.chain_path.parent.mkdir(parents=True, exist_ok=True)
        self.chain_path.write_text(
            "\n".join(_canonical(e) for e in self.entries) + "\n")

    def verify(self) -> dict:
        prev = "GENESIS"
        problems = []
        for i, e in enumerate(self.entries):
            if e.get("prev_hash") != prev:
                problems.append(f"entry {i}: prev_hash mismatch")
            if _hash(e) != e.get("hash"):
                problems.append(f"entry {i}: content hash mismatch (TAMPERED)")
            prev = e.get("hash")
        # published hashes must still match chain
        if self.published_path.exists():
            pub = json.loads(self.published_path.read_text())
            by_seq = {e["seq"]: e for e in self.entries}
            for pid, rec in pub.items():
                e = by_seq.get(rec["seq"])
                if e is None or e["hash"] != rec["hash"]:
                    problems.append(
                        f"published pick {pid}: hash no longer matches chain")
        return {"ok": not problems, "n_entries": len(self.entries),
                "problems": problems,
                "tip": self.entries[-1]["hash"] if self.entries else None}
