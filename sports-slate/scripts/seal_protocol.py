#!/usr/bin/env python3
"""Seal the exact local protocol before any live backtest is run."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sports_slate.pipeline.ledger import protocol_digest, seal_protocol, verify_chain  # noqa: E402
from sports_slate.pipeline.models import utc_now  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, default=ROOT / "research" / "protocol.json")
    parser.add_argument("--ledger", type=Path, default=ROOT / "data" / "ledger.jsonl")
    parser.add_argument("--sealed-at", help="ISO timestamp; defaults to current UTC")
    args = parser.parse_args()
    protocol = json.loads(args.protocol.read_text(encoding="utf-8"))
    if protocol.get("status") != "preregistered_before_local_live_backtest":
        raise ValueError("unexpected protocol status; refusing to seal")
    digest = protocol_digest(protocol)
    sealed_at = args.sealed_at or utc_now()
    entry = seal_protocol(args.ledger, protocol, sealed_at)
    if entry["payload"]["protocol_sha256"] != digest:
        raise ValueError("sealed digest mismatch")
    protocol["protocol_sha256"] = digest
    args.protocol.write_text(json.dumps(protocol, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    state = verify_chain(args.ledger)
    if not state["valid"]:
        raise ValueError(state["error"])
    print(json.dumps({"sealed": True, "protocol_sha256": digest, "entry_hash": entry["entry_hash"], "chain": state}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
