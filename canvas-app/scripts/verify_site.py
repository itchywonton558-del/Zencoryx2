#!/usr/bin/env python3
"""Post-build verification for GitHub Pages static bundle in dist/."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT.parent / "canvas"


def main() -> None:
    issues: list[str] = []
    if not DIST.exists():
        print("FAIL: ../canvas does not exist. Run `npm run build` inside canvas-app/ first.")
        sys.exit(1)
    index_html = DIST / "index.html"
    if not index_html.exists():
        issues.append("Missing ../canvas/index.html")
    else:
        html = index_html.read_text(encoding="utf-8")
        if "/Zencoryx2/canvas/" not in html:
            issues.append("../canvas/index.html missing expected base path /Zencoryx2/canvas/")

    assets = list((DIST / "assets").glob("*")) if (DIST / "assets").exists() else []
    if not assets:
        issues.append("No compiled assets in dist/assets/")

    bad_patterns = [
        (re.compile(r"https?://(?:localhost|127\.0\.0\.1)"), "Hardcoded localhost/127.0.0.1 URL in browser bundle"),
        (re.compile(r"BEGIN\s+(?:RSA\s+|EC\s+)?PRIVATE\s+KEY"), "Private key string leaked into dist/"),
        (re.compile(r"MC4CAQAwBQYDK2VwBCIE"), "Ed25519 ASN.1 private key leaked into dist/"),
    ]
    for path in DIST.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".html", ".js", ".css", ".json"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for pat, desc in bad_patterns:
            if pat.search(text):
                issues.append(f"{desc}: {path.relative_to(DIST)}")

    if issues:
        print("SITE VERIFICATION FAILED:")
        for i in issues:
            print(f"  - {i}")
        sys.exit(1)

    total_kb = sum(p.stat().st_size for p in DIST.rglob("*") if p.is_file()) / 1024.0
    print(f"SITE VERIFICATION PASSED: ../canvas/ ({len(assets)} assets, {total_kb:.1f} KB), base=/Zencoryx2/canvas/, 0 localhost refs, 0 secrets.")


if __name__ == "__main__":
    main()
