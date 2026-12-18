#!/usr/bin/env python3
"""Verify canonical SHA-256 for the NCAA design-only preregistration."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REG = ROOT / "preregistration.json"
HASH = ROOT / "preregistration.sha256"


def digest() -> str:
    obj = json.loads(REG.read_text(encoding="utf-8"))
    canonical = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return hashlib.sha256(canonical).hexdigest()


def verify() -> bool:
    expected = HASH.read_text(encoding="ascii").split()[0]
    return digest() == expected


if __name__ == "__main__":
    try:
        ok = verify()
    except (OSError, ValueError, IndexError) as exc:
        print(f"INVALID preregistration: {exc}", file=sys.stderr)
        raise SystemExit(1)
    print("PASS: registration hash matches" if ok else "FAIL: registration changed; create a new version/hash, never overwrite historical preregistration")
    raise SystemExit(0 if ok else 1)
