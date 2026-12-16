"""Tamper-evident hash chain for simulated picks.

Each pick publishes an ``entry_hash`` computed from the pick alone at entry
(before settlement). Settlement appends ``settle_hash`` and the chain link.
``verify`` recomputes the whole chain, so editing any published pick after the
fact breaks verification. Canonical form is JSON with sorted keys and no
whitespace, which is byte-identical between Python and browser JS.
"""
from __future__ import annotations

import hashlib
import json

GENESIS = "0" * 64


def canonical(obj: dict) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


# Fields appended at settlement are not part of the published pick hash.
SETTLE_FIELDS = ("settled", "outcome", "pnl", "truth_source")


def entry_hash(pick: dict) -> str:
    """Hash of the pick plus its chain link, excluding hash and settlement fields."""
    body = {k: v for k, v in pick.items()
            if k not in ("entry_hash", "settle_hash", "chain_hash") + SETTLE_FIELDS}
    return _sha(canonical(body))


def make_entry(pick: dict, prev_hash: str = GENESIS) -> dict:
    e = dict(pick)
    e["prev_hash"] = prev_hash
    e["entry_hash"] = entry_hash(e)
    return e


def settle(entry: dict, outcome: str, pnl: float, truth_source: str) -> dict:
    e = dict(entry)
    e["settled"] = True
    e["outcome"] = outcome
    e["pnl"] = round(pnl, 4)
    e["truth_source"] = truth_source
    body = {k: v for k, v in e.items() if k not in ("settle_hash", "chain_hash")}
    e["settle_hash"] = _sha(canonical(body))
    e["chain_hash"] = _sha(e["prev_hash"] + e["entry_hash"] + e["settle_hash"])
    return e


def verify(entries: list[dict]) -> dict:
    problems: list[str] = []
    prev = GENESIS
    for i, e in enumerate(entries):
        if e.get("prev_hash") != prev:
            problems.append(f"entry {i}: prev_hash mismatch")
        body = {k: v for k, v in e.items()
                if k not in ("entry_hash", "settle_hash", "chain_hash") + SETTLE_FIELDS}
        if _sha(canonical(body)) != e.get("entry_hash"):
            problems.append(f"entry {i}: entry_hash mismatch")
        if e.get("settled"):
            sbody = {k: v for k, v in e.items() if k not in ("settle_hash", "chain_hash")}
            if _sha(canonical(sbody)) != e.get("settle_hash"):
                problems.append(f"entry {i}: settle_hash mismatch")
            expect = _sha(e["prev_hash"] + e["entry_hash"] + e["settle_hash"])
            if expect != e.get("chain_hash"):
                problems.append(f"entry {i}: chain_hash mismatch")
        prev = e.get("chain_hash") or e.get("entry_hash")
    return {"ok": not problems, "entries": len(entries), "problems": problems}


def build(trades: list[dict], truth_source: str) -> list[dict]:
    """Build a settled chain from paper trades (demo/simulated truth)."""
    entries: list[dict] = []
    prev = GENESIS
    for t in trades:
        pick = {"ticker": t["ticker"], "event_ticker": t["event_ticker"],
                "strategy": "H-Z1", "side": t["side"], "price": t["price"],
                "fee": t["fee"], "entry_ts": t["ts"]}
        e = make_entry(pick, prev)
        e = settle(e, "win" if t["win"] else "loss", t["pnl"], truth_source)
        entries.append(e)
        prev = e["chain_hash"]
    return entries
