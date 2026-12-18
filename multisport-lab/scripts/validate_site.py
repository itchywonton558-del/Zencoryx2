"""Strict validator for Zencoryx2 multisport/ static site & JSON artifacts."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import List

MS_ROOT = Path(__file__).resolve().parent.parent
EXPECTED_PAGES = [
    "index.html",
    "projection.html",
    "bet.html",
    "props.html",
    "parlays.html",
    "ncaab.html",
    "timeprice.html",
    "live.html",
    "ledger.html",
    "review.html",
    "questions.html",
    "suggestions.html",
    "limitations.html",
]

HREF_RE = re.compile(r'href="([^"]+)"')
SRC_RE = re.compile(r'src="([^"]+)"')
CDN_BAD = ("fonts.googleapis.com", "cdn.jsdelivr.net", "unpkg.com", "cdnjs.cloudflare.com")


def validate() -> List[str]:
    errors: List[str] = []

    for page in EXPECTED_PAGES:
        p = MS_ROOT / page
        if not p.exists():
            errors.append(f"Missing required page: {page}")
            continue
        text = p.read_text(encoding="utf-8")

        # 1. Zero external CDNs
        for bad in CDN_BAD:
            if bad in text:
                errors.append(f"{page}: forbidden external CDN reference '{bad}'")

        # 2. Strict projection vs bet surface metadata separation
        if page == "projection.html" and 'content="banner-proj"' not in text:
            errors.append("projection.html missing projection surface metadata tag")
        if page == "bet.html" and 'content="banner-bet"' not in text:
            errors.append("bet.html missing locked bet surface metadata tag")

        # 3. Verify all relative local links exist
        for ref in HREF_RE.findall(text) + SRC_RE.findall(text):
            if ref.startswith(("http://", "https://", "mailto:", "#", "${")):
                continue
            target = (MS_ROOT / ref.split("#")[0]).resolve()
            if not target.exists():
                errors.append(f"{page}: broken local link -> {ref}")

    # 4. Validate JSON bundle & fail-closed invariants
    bundle_path = MS_ROOT / "data" / "multisport_bundle.json"
    if not bundle_path.exists():
        errors.append("Missing data/multisport_bundle.json")
    else:
        b = json.loads(bundle_path.read_text(encoding="utf-8"))
        if b["props"]["bet_eligible_props"] != 0:
            errors.append("Fail-closed violation: props.bet_eligible_props must be 0 without live DK feed")
        if b["parlays"]["live_parlays_published"] != 0:
            errors.append("Fail-closed violation: parlays.live_parlays_published must be 0 without verified L10 logs")
        if b["ncaab"]["bet_unlocked"]:
            errors.append("Fail-closed violation: ncaab.bet_unlocked must be False")
        if not b["ncaab"]["ledger"]["chain_verified"]:
            errors.append("SHA-256 ledger chain failed verification")
        if b["timeprice"]["supabase_snapshot"]["table_counts"]["z7_ticks"] != 776711:
            errors.append("Unexpected z7_ticks count in snapshot")

    return errors


if __name__ == "__main__":
    errs = validate()
    if errs:
        print("VALIDATION FAILED:")
        for e in errs:
            print("  -", e)
        sys.exit(1)
    print(f"OK: {len(EXPECTED_PAGES)} multisport pages + JSON bundle passed all checks.")
