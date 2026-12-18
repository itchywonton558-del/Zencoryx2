#!/usr/bin/env python3
"""Verify the local hash chain and exact registered protocol digest."""

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sports_slate.pipeline.ledger import protocol_digest, read_entries, verify_chain  # noqa: E402


def main() -> int:
    ledger = ROOT / "data" / "ledger.jsonl"
    protocol = json.loads((ROOT / "research" / "protocol.json").read_text(encoding="utf-8"))
    state = verify_chain(ledger)
    registrations = [entry for entry in read_entries(ledger) if entry.get("entry_type") == "protocol"]
    digest = protocol_digest(protocol)
    exact = len(registrations) == 1 and registrations[0]["payload"]["protocol_sha256"] == digest == protocol.get("protocol_sha256")
    result = {"chain": state, "protocol_digest": digest, "exact_protocol_registered": exact, "valid": state["valid"] and exact}
    print(json.dumps(result, indent=2))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
