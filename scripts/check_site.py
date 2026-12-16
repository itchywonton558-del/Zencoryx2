#!/usr/bin/env python3
"""Checks the built site: required pages exist, every internal link/src resolves, every page has
a title and a navigation block, and JSON data files parse. External links are listed, not fetched
(the CI sandbox may block them). Exit code 1 on any failure."""
import json
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = ["index.html", "summary.html", "kalshi.html", "projection.html", "bet.html", "strategy.html",
            "requirements.html", "ledger.html", "injuries.html", "results.html", "data.html", "sources.html",
            "questions.html", "suggestions.html", "limitations.html", "review.html", "style.css", "app.js"]


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs, self.has_nav, self.has_title = [], False, False
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag in ("a", "link") and d.get("href"):
            self.refs.append(d["href"])
        if tag == "script" and d.get("src"):
            self.refs.append(d["src"])
        if tag == "aside" and "side" in (d.get("class") or ""):
            self.has_nav = True
        if tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title and data.strip():
            self.has_title = True


def main():
    problems, external = [], set()
    for name in REQUIRED:
        if not (ROOT / name).exists():
            problems.append(f"missing required file: {name}")
    for p in ROOT.glob("*.html"):
        parser = Links()
        parser.feed(p.read_text(encoding="utf-8"))
        if not parser.has_title:
            problems.append(f"{p.name}: no <title>")
        if not parser.has_nav:
            problems.append(f"{p.name}: no navigation block")
        for ref in parser.refs:
            u = urlparse(ref)
            if u.scheme in ("http", "https", "mailto"):
                external.add(ref)
                continue
            if u.scheme or ref.startswith("#"):
                continue
            target = (ROOT / u.path).resolve()
            if not u.path or not target.exists():
                problems.append(f"{p.name}: broken internal link -> {ref}")
    for jp in (ROOT / "data").rglob("*.json"):
        try:
            json.loads(jp.read_text(encoding="utf-8"))
        except Exception as ex:
            problems.append(f"invalid JSON {jp.relative_to(ROOT)}: {ex}")
    print(f"pages checked: {len(list(ROOT.glob('*.html')))}; external links listed: {len(external)}")
    for p in problems:
        print("PROBLEM:", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
