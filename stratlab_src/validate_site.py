"""Validate the stratlab sub-site: internal links, external source links, no blank/NaN cells.

Usage: python3 -m stratlab_src.validate_site
"""
from __future__ import annotations

import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "stratlab"
PAGES = ["index.html", "results.html", "trades.html", "sources.html", "flagged.html"]
ALLOWED_HOSTS = re.compile(
    r"^(https?://)?(www\.)?(kalshi\.com|docs\.kalshi\.com|external-api\.demo\.kalshi\.co|"
    r"demo-api\.kalshi\.co|nba\.com|www\.nba\.com|official\.nba\.com|cdn\.nba\.com|"
    r"stats\.nba\.com|github\.com|github\.io|pro\.kalshi\.com|ak-static\.cms\.nba\.com)",
    re.I)


class P(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: list[str] = []
        self.text: list[str] = []

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k in ("href", "src") and v:
                self.links.append(v)

    def handle_data(self, data):
        self.text.append(data)


def main() -> int:
    failures: list[str] = []
    for name in PAGES:
        path = OUT / name
        if not path.exists():
            failures.append(f"{name}: missing")
            continue
        p = P()
        p.feed(path.read_text())
        for link in p.links:
            if link.startswith("#") or link.startswith("mailto:"):
                continue
            if link.startswith("http"):
                if not ALLOWED_HOSTS.match(link):
                    failures.append(f"{name}: external link host not allowed: {link}")
            else:
                target = (OUT / link.split("#")[0]).resolve()
                if not target.exists():
                    failures.append(f"{name}: broken internal link {link}")
        blob = " ".join(p.text)
        for bad in re.findall(r"\b(?:nan|NaN|undefined|Infinity)\b", blob):
            failures.append(f"{name}: suspicious cell text {bad!r}")
    if failures:
        print("STRATLAB SITE: FAIL")
        for f in failures:
            print(" -", f)
        return 1
    print(f"STRATLAB SITE: PASS ({len(PAGES)} pages)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
