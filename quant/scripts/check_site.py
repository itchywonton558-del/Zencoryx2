#!/usr/bin/env python3
"""Strict automated QA checker for quant/ sub-site:
- All 9 HTML pages exist
- All internal relative links/assets resolve
- Zero external CDN runtime scripts or stylesheets
- Every table row inside <tbody> carries an <a href="..."> source/link
- Zero secret patterns in quant/
- Ledger SHA-256 chain intact
"""
from __future__ import annotations

from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
QUANT = ROOT / "quant"
sys.path.insert(0, str(QUANT))
from pipeline.math_utils import verify_ledger_chain  # noqa: E402

EXPECTED_PAGES = [
    "index.html", "audit.html", "walkforward.html", "projection.html",
    "bet.html", "parlays.html", "live.html", "governance.html", "data.html",
]
SECRET_PATTERNS = [
    re.compile(r"BEGIN\s+(?:[A-Z0-9 ]+\s+)?PRIVATE\s+KEY"),
    re.compile(r"(?i)key id[ ]+[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
]


class PageInspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []
        self.ext_scripts: list[str] = []
        self.ext_styles: list[str] = []
        self.in_tbody = False
        self.in_tr = False
        self.cur_tr_has_link = False
        self.missing_row_links = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        ad = dict(attrs)
        if tag == "a" and ad.get("href"):
            self.links.append(ad["href"])
            if self.in_tr:
                self.cur_tr_has_link = True
        elif tag == "script" and ad.get("src"):
            src = ad["src"]
            if src.startswith(("http://", "https://", "//")):
                self.ext_scripts.append(src)
            else:
                self.links.append(src)
        elif tag == "link" and ad.get("href"):
            href = ad["href"]
            if ad.get("rel") == "stylesheet" and href.startswith(("http://", "https://", "//")):
                self.ext_styles.append(href)
            elif not href.startswith(("http://", "https://", "//")):
                self.links.append(href)
        elif tag == "tbody":
            self.in_tbody = True
        elif tag == "tr" and self.in_tbody:
            self.in_tr = True
            self.cur_tr_has_link = False

    def handle_endtag(self, tag: str) -> None:
        if tag == "tr" and self.in_tbody and self.in_tr:
            if not self.cur_tr_has_link:
                self.missing_row_links += 1
            self.in_tr = False
        elif tag == "tbody":
            self.in_tbody = False


def main() -> int:
    errors: list[str] = []
    for name in EXPECTED_PAGES:
        p = QUANT / name
        if not p.is_file():
            errors.append(f"Missing page: {p}")
            continue
        html_text = p.read_text(encoding="utf-8")
        ins = PageInspector()
        ins.feed(html_text)
        if ins.ext_scripts:
            errors.append(f"{name}: external CDN scripts forbidden: {ins.ext_scripts}")
        if ins.ext_styles:
            errors.append(f"{name}: external CDN stylesheets forbidden: {ins.ext_styles}")
        if ins.missing_row_links:
            errors.append(f"{name}: {ins.missing_row_links} tbody rows missing source link")
        for href in ins.links:
            if href.startswith(("http://", "https://", "#", "mailto:", "data:")):
                continue
            target = (p.parent / href.split("#", 1)[0].split("?", 1)[0]).resolve()
            if not target.exists():
                errors.append(f"{name}: broken local ref {href!r} -> {target}")

    # Secret scan across all text files in quant/
    for fp in QUANT.rglob("*"):
        if not fp.is_file() or "__pycache__" in fp.parts:
            continue
        # Don't trip on this checker script's own literal regex list
        if fp.resolve() == Path(__file__).resolve():
            continue
        try:
            txt = fp.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for pat in SECRET_PATTERNS:
            if pat.search(txt):
                errors.append(f"Secret pattern {pat.pattern!r} matched in {fp.relative_to(ROOT)}")

    # Verify SHA-256 ledger chain
    ledger_path = QUANT / "data/ledger.jsonl"
    if not ledger_path.is_file():
        errors.append("Missing quant/data/ledger.jsonl")
    else:
        entries = [json.loads(ln) for ln in ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        ver = verify_ledger_chain(entries)
        if not ver["ok"]:
            errors.append(f"Ledger tamper/break: {ver['problems']}")

    if errors:
        print("QUANT SITE CHECK FAILED:")
        for e in errors:
            print("  -", e)
        return 1
    print(f"QUANT SITE CHECK PASS: {len(EXPECTED_PAGES)} pages, 0 broken links, 0 CDN deps, 0 row-link gaps, 0 secrets, ledger OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
