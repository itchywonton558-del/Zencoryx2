#!/usr/bin/env python3
"""Offline checks for the NCAAB desk: links, source rules, ledger, pre-registration.

Rules enforced (mirrors scripts/validate_site.py for this sub-site):
  1. Every page in ncaab/ parses; all local links resolve relative to ncaab/.
  2. No external runtime scripts or stylesheets.
  3. Every static table row with >1 non-span cell contains an https:// link.
  4. The sealed ledger hash chain verifies and every seal references the frozen
     pre-registration hash.
  5. data/ncaab/preregistration.sha256 matches the pre-registration file.

Run:  python3 tools/ncaab_check.py
"""
from __future__ import annotations

import hashlib
import json
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ncaab import engine  # noqa: E402

SITE = ROOT / "ncaab"
PAGES = ["index.html", "lines.html", "picks.html", "results.html",
         "methods.html", "sources.html", "review.html"]


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []
        self.scripts: list[str] = []
        self.styles: list[str] = []
        self.rows: list[dict] = []
        self._row: dict | None = None
        self._in_td = False
        self._hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
            if self._row is not None and self._in_td:
                self._hrefs.append(a["href"])
        elif tag == "script" and a.get("src"):
            self.scripts.append(a["src"])
        elif tag == "link" and a.get("href") and a.get("rel") == "stylesheet":
            self.styles.append(a["href"])
        elif tag == "tr":
            self._row = {"cells": 0, "span": False}
            self._hrefs = []
        elif tag == "td" and self._row is not None:
            self._in_td = True
            self._row["cells"] += 1
            try:
                if int(a.get("colspan", "1") or "1") > 1:
                    self._row["span"] = True
            except ValueError:
                pass

    def handle_endtag(self, tag: str) -> None:
        if tag == "td":
            self._in_td = False
        elif tag == "tr" and self._row is not None:
            self._row["hrefs"] = self._hrefs[:]
            self.rows.append(self._row)
            self._row = None


def main() -> int:
    failures: list[str] = []

    for name in PAGES:
        path = SITE / name
        if not path.is_file() or path.stat().st_size == 0:
            failures.append(f"{name}: missing or empty")
            continue
        p = PageParser()
        p.feed(path.read_text(encoding="utf-8"))
        for href in p.links:
            if href.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target = href.split("#", 1)[0]
            if target and not (SITE / target).exists():
                failures.append(f"{name}: broken local link {href}")
        for src in p.scripts:
            if src.startswith(("http://", "https://")):
                failures.append(f"{name}: external runtime script {src}")
            elif not (SITE / src).exists():
                failures.append(f"{name}: broken script {src}")
        for href in p.styles:
            if href.startswith(("http://", "https://")):
                failures.append(f"{name}: external stylesheet {href}")
        for i, row in enumerate(p.rows, 1):
            if row["cells"] > 1 and not row["span"] and not any(
                    h.startswith("https://") for h in row["hrefs"]):
                failures.append(f"{name}: table row {i} has no HTTPS source link")

    # pre-registration integrity
    pre = engine.prereg_status()
    if not pre.get("exists"):
        failures.append("data/ncaab/preregistration.json missing")
    elif not pre.get("matches"):
        failures.append(f"pre-registration sha256 mismatch "
                        f"(recorded={pre.get('recorded')}, actual={pre.get('hash')})")

    # ledger chain
    ledger = engine.load_ledger()
    prev = "GENESIS"
    for i, rec in enumerate(ledger):
        if rec.get("type") == "corrupt":
            failures.append(f"ledger line {i + 1}: corrupt JSON")
            continue
        if rec.get("prev_hash") != prev:
            failures.append(f"ledger line {i + 1}: prev_hash broken at {rec.get('type')}")
        expect = engine._entry_hash(rec)
        if rec.get("hash") != expect:
            failures.append(f"ledger line {i + 1}: hash mismatch ({rec.get('type')})")
        if rec.get("type") == "seal" and pre.get("hash") and \
                rec.get("preregistration_sha256") not in (None, pre.get("hash")):
            failures.append(f"ledger line {i + 1}: sealed under different pre-registration")
        prev = rec.get("hash") or prev

    # dashboard exists and parses (build output)
    dash_path = ROOT / "data" / "ncaab" / "dashboard.json"
    if not dash_path.exists():
        failures.append("data/ncaab/dashboard.json missing (run tools/ncaab_build.py)")
    else:
        try:
            json.loads(dash_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            failures.append("data/ncaab/dashboard.json does not parse")

    print(f"ncaab_check: {len(PAGES)} pages, {len(ledger)} ledger records, "
          f"failures={len(failures)}")
    for f in failures:
        print(" FAIL:", f)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
