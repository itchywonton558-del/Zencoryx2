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
    where = ""
    if payload.get("file"):
        try:
            from pathlib import Path as _P

            rel = _P(payload["file"]).resolve().relative_to(_P(__file__).resolve().parents[1])
            where = f" file={rel},line={payload.get('line')},title=origination build failed ({payload.get('function')})"
        except Exception:  # noqa: BLE001 - annotation is best effort
            where = ""
    if not where:
        where = " file=data/origination/last_error.json,title=origination build failed"
    message = f"{payload.get('stage', '?')}: {payload.get('error', '')}".replace("\n", " ")[:700]
    print(f"::error{where}::{message}")
    print(payload.get("traceback", "")[-2500:])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
