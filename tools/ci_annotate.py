"""Emit a GitHub Actions error annotation from ``data/origination/last_error.json``.

Actions step logs are frequently unreachable from the authoring sandbox, but
annotations are readable through the REST API, so failures are surfaced here as
``::error`` lines that become check-run annotations.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / "data" / "origination" / "last_error.json"


def main() -> int:
    if not PATH.exists():
        print("::error title=origination build failed::no last_error.json was written")
        return 0
    payload = json.loads(PATH.read_text(encoding="utf-8"))
    message = f"{payload.get('stage', '?')}: {payload.get('error', '')}".replace("\n", " ")[:900]
    print(f"::error file=data/origination/last_error.json,title=origination build failed::{message}")
    print(payload.get("traceback", "")[-2500:])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
