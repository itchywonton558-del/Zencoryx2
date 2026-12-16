"""Mechanical checks for the ``origination/`` site. Exits non-zero on any failure.

Checks
------
1. every page in :data:`tools.origination_site.NAV` exists;
2. every internal link (``href="*.html"``, ``href="data/..."``) resolves;
3. no third-party scripts / no ``<script src="http...``;
4. every page carries at least one official source link and the "UNVERIFIED" rule;
5. every ``https://www.nba.com/game/<id>/box-score`` link resolves to a game id that
   exists in the official schedule (no fabricated fixtures);
6. the pre-registration audit passes and the ledger chain verifies;
7. the JSON bundle's gate block exists and reports why anything is blocked.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import verified_data  # noqa: E402
from src.tamper_ledger import TamperEvidentLedger, audit_pre_registrations  # noqa: E402
from tools import origination_site as site  # noqa: E402

SITE = ROOT / "origination"
DATA = ROOT / "data" / "origination"


def check() -> dict:
    errors: list[str] = []
    warnings: list[str] = []

    pages = [name for name, _ in site.NAV]
    for name in pages + ["style.css", "app.js"]:
        if not (SITE / name).exists():
            errors.append(f"missing page: origination/{name}")

    for name in pages:
        path = SITE / name
        if not path.exists():
            continue
        html = path.read_text(encoding="utf-8")
        if "UNVERIFIED" not in html:
            errors.append(f"{name}: missing the UNVERIFIED convention")
        if not re.search(r'href="https://(www\.nba\.com|docs\.kalshi\.com|official\.nba\.com|csrc\.nist\.gov|external-api\.demo\.kalshi\.co|github\.com)', html):
            errors.append(f"{name}: no official source link")
        if re.search(r'<script[^>]+src="https?://', html):
            errors.append(f"{name}: loads a third-party script")
        for href in re.findall(r'href="([^"#][^"]*)"', html):
            if href.startswith(("http://", "https://", "mailto:")):
                continue
            target = (SITE / href.split("#")[0]).resolve()
            if not target.exists():
                errors.append(f"{name}: broken internal link {href}")

    # fixture links must exist in the official schedule
    schedule = {g["game_id"] for g in verified_data.schedule()}
    for name in pages:
        path = SITE / name
        if not path.exists():
            continue
        for gid in re.findall(r"nba\.com/game/(\d{10})/box-score", path.read_text(encoding="utf-8")):
            if gid not in schedule:
                errors.append(f"{name}: fixture link to unknown game id {gid}")

    audit = audit_pre_registrations()
    if not audit["ok"]:
        errors.append(f"pre-registration audit failed: {audit['problems']}")

    ledger = TamperEvidentLedger.load(DATA / "ledger.json")
    chain = ledger.verify_chain()
    if not chain["ok"]:
        errors.append(f"ledger chain broken at {chain.get('broken_at')}")

    for required in ("bundle.json", "lines.json", "picks.json", "leaderboard.json", "board.json", "gates.json"):
        if not (DATA / required).exists():
            errors.append(f"missing data/origination/{required}")

    gates_path = DATA / "gates.json"
    if gates_path.exists():
        gates = json.loads(gates_path.read_text(encoding="utf-8"))
        for g in gates.get("gates", []):
            if not g["pass"]:
                warnings.append(f"gate closed: {g['gate']} — {g['detail']}")

    return {"errors": errors, "warnings": warnings, "pages": len(pages), "ledger_entries": chain["count"]}


def main() -> int:
    result = check()
    for w in result["warnings"]:
        print(f"WARN  {w}")
    for e in result["errors"]:
        print(f"ERROR {e}")
    print(
        f"checked {result['pages']} pages · ledger {result['ledger_entries']} entries · "
        f"{len(result['errors'])} errors · {len(result['warnings'])} warnings"
    )
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
