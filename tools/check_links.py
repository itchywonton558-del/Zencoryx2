#!/usr/bin/env python3
"""Verify the built site: internal links resolve, external links are
official http(s), every data-table row carries a source link (or is an
explicit no-data row), and no build markers remain.

Usage: python tools/check_links.py
Exit code 0 = clean; 1 = problems (printed).
"""
from __future__ import annotations

import html as htmlmod
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "zencoryx"

# domains every external link must belong to (official sources only)
ALLOWED = {
    "nba.com", "www.nba.com", "official.nba.com", "cdn.nba.com",
    "stats.nba.com",
    "kalshi.com", "www.kalshi.com", "trade.kalshi.com",
    "pro.kalshi.com", "demo.kalshi.co", "external-api.demo.kalshi.co",
    "demo-api.kalshi.co", "external-api-ws.demo.kalshi.co",
    "api.elections.kalshi.com",
    "trading-api.readme.io", "docs.kalshi.com", "docs.github.com",
    "github.com", "itchywonton558-del.github.io",
    "vercel.com", "supabase.com", "linear.app", "notion.so",
    "www.notion.so",
    "docs.google.com", "sheets.google.com",
}

ROW_RE = re.compile(r"<tr>(.*?)</tr>", re.S)
A_RE = re.compile(r'<a\s+[^>]*href="([^"]+)"', re.I)
TABLE_RE = re.compile(r'<table class="data">(.*?)</table>', re.S)


def check() -> list[str]:
    problems: list[str] = []
    if not DIST.exists():
        return ["dist/ missing — run tools/build_zencoryx_site.py first"]
    pages = sorted(DIST.glob("*.html"))
    if not pages:
        return ["no pages in dist/"]
    files = {p.name for p in pages}

    for page in pages:
        text = page.read_text()
        if "<!--BUILD:" in text:
            problems.append(f"{page.name}: unresolved build marker")
        # internal links
        for href in A_RE.findall(text):
            if href.startswith("#"):
                continue
            if href.startswith(("http://", "https://")):
                host = urlparse(href).netloc
                if host and host not in ALLOWED:
                    problems.append(
                        f"{page.name}: external link not on official "
                        f"allowlist: {href}")
                if href.startswith("http://"):
                    problems.append(
                        f"{page.name}: non-https link: {href}")
                continue
            target = href.split("#")[0].split("?")[0]
            if target and not (DIST / target).exists():
                problems.append(
                    f"{page.name}: broken internal link: {href}")
        # every data row needs a source link or an explicit no-data cell
        for tbl in TABLE_RE.findall(text):
            body = tbl.split("</thead>", 1)[-1]
            for row in ROW_RE.findall(body):
                if ("No data" in row or "muted\">—" in row
                        or "no official source" in row):
                    continue
                if not A_RE.search(row) and "<a " not in row:
                    # allow rows that are pure KPI/definition tables? No —
                    # the rule is strict for .data tables.
                    snippet = htmlmod.unescape(re.sub("<[^>]+>", " ", row))
                    snippet = " ".join(snippet.split())[:90]
                    problems.append(
                        f"{page.name}: row without source link: {snippet}")
    return problems


def main() -> int:
    probs = check()
    if probs:
        print(f"{len(probs)} problem(s):")
        for p in probs:
            print(" -", p)
        return 1
    n = len(list(DIST.glob('*.html')))
    print(f"OK: {n} pages, all internal links resolve, external links "
          f"on official allowlist, every data row source-linked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
