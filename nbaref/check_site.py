"""Offline check of the nbaref pages: local links resolve, no external scripts/styles, and every
multi-cell table row carries an https link to an allowed official domain."""
from __future__ import annotations

import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
OFFICIAL = ("nba.com", "census.gov", "gc.ca", "canada.ca", "github.com")


class P(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.rows, self.row, self.cells, self.ext = [], [], None, 0, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
            if self.row is not None:
                self.row.append(a["href"])
        elif tag == "tr":
            self.row, self.cells = [], 0
        elif tag == "td" and self.row is not None:
            self.cells += 1
        elif tag == "script" or (tag == "link" and "stylesheet" in (a.get("rel") or "")):
            src = a.get("src") or a.get("href") or ""
            if src.startswith(("http://", "https://", "//")):
                self.ext.append(src)

    def handle_endtag(self, tag):
        if tag == "tr" and self.row is not None:
            if self.cells > 1:
                self.rows.append(self.row)
            self.row = None


def official(href: str) -> bool:
    host = urlparse(href).hostname or ""
    return href.startswith("https://") and any(host == d or host.endswith("." + d) for d in OFFICIAL)


def check(root: Path = ROOT) -> list[str]:
    errors = []
    pages = sorted(root.glob("*.html"))
    if not pages:
        return ["no nbaref pages rendered"]
    for page in pages:
        p = P()
        p.feed(page.read_text(encoding="utf-8"))
        for href in p.links:
            if href.startswith(("https://", "http://", "mailto:", "#")):
                continue
            target = (page.parent / href.split("#", 1)[0]).resolve()
            if not target.exists():
                errors.append(f"{page.name}: broken local link {href}")
        for i, row in enumerate(p.rows, 1):
            if not any(official(h) for h in row):
                errors.append(f"{page.name}: table row {i} has no https link to an official source")
        errors += [f"{page.name}: external script/style {s}" for s in p.ext]
    return errors


if __name__ == "__main__":
    errs = check()
    if errs:
        print("nbaref site check FAILED:\n" + "\n".join(f"- {x}" for x in errs[:200]))
        sys.exit(1)
    print(f"nbaref site check passed: {len(list(ROOT.glob('*.html')))} pages; every data row links to an official source.")
