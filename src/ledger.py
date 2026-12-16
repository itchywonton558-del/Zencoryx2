"""Tamper-evident ledger + strategy pre-registration freeze.

- Pre-registration: a strategy file (signal, thresholds, universe, exact
  settlement rule) is hashed and FROZEN before its first bet. Any later edit
  changes the hash -> freeze violation is detected and the strategy is blocked.
- Ledger: each published pick is appended as hash = SHA256(prev_hash || canonical
  record). The hash is published BEFORE tip (committed to this repo); after
  settlement the record is revealed and the chain re-verified. Editing history
  breaks every subsequent hash.
"""
from __future__ import annotations
import json
from pathlib import Path
from .util import canonical, sha256_text, now_iso, load_json, write_json

GENESIS = "0"*64

def freeze_preregistration(strategy: dict, frozen_path: Path) -> dict:
    rec = {"strategy": strategy, "frozen_at": now_iso(), "schema": "prereg-v1"}
    rec["prereg_hash"] = sha256_text(canonical(rec))
    write_json(frozen_path, rec)
    return rec

def verify_preregistration(frozen_path: Path):
    rec = load_json(frozen_path)
    expect = sha256_text(canonical({"strategy": rec["strategy"], "frozen_at": rec["frozen_at"], "schema": rec["schema"]}))
    return {"ok": expect == rec.get("prereg_hash"), "prereg_hash": rec.get("prereg_hash"), "frozen_at": rec.get("frozen_at")}

class Ledger:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.entries = load_json(path) if self.path.exists() else []

    def _prev(self): return self.entries[-1]["entry_hash"] if self.entries else GENESIS

    def append(self, record: dict) -> dict:
        entry = {"seq": len(self.entries), "prev_hash": self._prev(),
                 "record": record, "published_at": now_iso()}
        entry["entry_hash"] = sha256_text(canonical(entry))
        self.entries.append(entry); write_json(self.path, self.entries)
        return entry

    def publish_pick(self, pick: dict):
        """Call BEFORE tip. Returns the public hash to display pre-game."""
        assert pick.get("tip_time"), "pick needs tip_time"
        return self.append({"type": "pick", **pick})

    def settle(self, seq: int, final: dict):
        """final: {winner, home_pts, away_pts, official_source_url, verified_at}.
        Settlement is only accepted with a verified official final attached."""
        assert final.get("official_source_url") and final.get("home_pts") is not None
        return self.append({"type": "settlement", "settles_seq": seq, "final": final,
                            "settled_at": now_iso()})

    def verify(self):
        prev = GENESIS
        for i, e in enumerate(self.entries):
            expect = sha256_text(canonical({"seq": e["seq"], "prev_hash": e["prev_hash"],
                                             "record": e["record"], "published_at": e["published_at"]}))
            if e["entry_hash"] != expect or e["prev_hash"] != prev or e["seq"] != i:
                return {"ok": False, "broken_at_seq": i}
            prev = e["entry_hash"]
        return {"ok": True, "entries": len(self.entries), "head_hash": prev}
