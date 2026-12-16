#!/usr/bin/env python3
"""Offline checks for the static evidence dashboard; performs no network requests."""
from html.parser import HTMLParser
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["index.html", "live.html", "projection.html", "picks.html", "slate.html", "injuries.html", "strategy.html", "portfolio.html", "data.html", "suggestions.html", "review.html"]

class AuditParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.rows = []
        self.row = None
        self.in_td = False
        self.hrefs = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
            if self.row is not None and self.in_td:
                self.hrefs.append(a["href"])
        elif tag == "tr":
            self.row = {"cells": 0, "span": False}
            self.hrefs = []
        elif tag == "td" and self.row is not None:
            self.in_td = True
            self.row["cells"] += 1
            if int(a.get("colspan", "1")) > 1:
                self.row["span"] = True
    def handle_endtag(self, tag):
        if tag == "td":
            self.in_td = False
        elif tag == "tr" and self.row is not None:
            self.row["hrefs"] = self.hrefs[:]
            self.rows.append(self.row)
            self.row = None

errors = []
for name in PAGES:
    path = ROOT / name
    if not path.is_file():
        errors.append(f"Missing required page: {name}")
        continue
    parser = AuditParser()
    parser.feed(path.read_text(encoding="utf-8"))
    for href in parser.links:
        if href.startswith(("https://", "http://", "mailto:", "#")):
            continue
        target = href.split("#", 1)[0]
        if target and not (path.parent / target).exists():
            errors.append(f"{name}: broken local link {href}")
    for index, row in enumerate(parser.rows, 1):
        if row["cells"] > 1 and not row["span"] and not any(h.startswith("https://") for h in row["hrefs"]):
            errors.append(f"{name}: table row {index} has no HTTPS source link")

if errors:
    print("Site validation failed:")
    print("\n".join(f"- {error}" for error in errors))
    sys.exit(1)
print(f"Validated {len(PAGES)} pages: local links resolve and every multi-cell data row links to an HTTPS source.")
