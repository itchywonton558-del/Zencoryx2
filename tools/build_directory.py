#!/usr/bin/env python3
"""Build directory.html + data/site_directory.json — the all-pages site directory.

Why this exists
---------------
The repository publishes ~20 root pages and ten sub-sites, but measured on
2026-12-16 only 79 of 107 published HTML pages could be reached by following
links from index.html: every desk/*, lab/*, stratlab/* page and the root
dashboard.html had no inbound link from the entry page, and no page anywhere
listed the whole site.

This script walks the repository, finds every published HTML page, reads each
page's OWN metadata (<title>, first <h1>, meta description, meta-refresh
redirect) and writes:

  data/site_directory.json   machine-readable index of every published page
  directory.html             human-readable directory, grouped by section

It never invents a description: a page without a meta description gets a blank
Description cell and is counted as "no meta description". It never fetches
anything. Output is a pure function of the repository contents — there is no
generated_at timestamp — so CI can rebuild it and fail on any drift:

  python3 tools/build_directory.py            # write files
  python3 tools/build_directory.py --check    # exit 1 if committed files differ

Excluded from the published-page list (listed on the page with the reason):
  data/**        raw captured official pages saved verbatim (provenance artifacts)
  site/**        source templates consumed by tools/build_zencoryx_site.py
  canvas-app/**  Vite source workspace (the built bundle in canvas/ is listed)

Every table row carries an https GitHub blob link to the file the row's
metadata was read from, so row provenance is checkable.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import posixpath
import re
import sys
from collections import deque
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse, urlunparse

ROOT = Path(__file__).resolve().parents[1]
OUT_HTML = ROOT / "directory.html"
OUT_JSON = ROOT / "data" / "site_directory.json"
REPO_SLUG = "itchywonton558-del/Zencoryx2"
BLOB = f"https://github.com/{REPO_SLUG}/blob/main/"

SKIP_DIR_PARTS = {".git", "node_modules", ".venv", "__pycache__", "dist", "build", ".mypy_cache", ".pytest_cache"}
# Session backup / scratch directories are never published pages.
SKIP_DIR_PREFIXES = (".arena-backup",)

# Path prefixes that hold .html files which are NOT published site pages.
# The reason string is printed verbatim on the page and stored in the JSON.
NON_SITE_PREFIXES = {
    "data/": "raw captured official page saved verbatim as a provenance artifact (not a site page)",
    "site/": "source template consumed by tools/build_zencoryx_site.py to build zencoryx/ (not served as a page)",
    "canvas-app/": "Vite source workspace for canvas/; the built bundle in canvas/ is listed below",
}

# Files this script writes. Their on-disk bytes/sha256 cannot be embedded in their
# own output without breaking determinism (the hash of the file depends on the hash
# written into the file). For these rows the digest fields are omitted, not guessed.
GENERATED_OUTPUTS = {"directory.html"}

# Official-source hosts (NBA league properties + Kalshi exchange properties).
# Only used to classify links found inside a section's own README/entry page;
# nothing is fetched.
OFFICIAL_HOSTS = {
    "nba.com", "www.nba.com", "cdn.nba.com", "stats.nba.com", "official.nba.com",
    "ak-static.cms.nba.com", "nbaevents.api.nba.com", "data.nba.com",
    "kalshi.com", "www.kalshi.com", "docs.kalshi.com", "pro.kalshi.com",
    "kalshi.co", "external-api.demo.kalshi.co", "demo-api.kalshi.co",
    "api.elections.kalshi.com", "trading-api.kalshi.com",
}

SECTION_TITLES = {
    "root": "Root dashboard — NBA Decision Lab",
    "canvas": "canvas/ — Kalshi Pro Canvas-style terminal (built React bundle)",
    "desk": "desk/ — evidence-first desk (14-page provenance dashboard)",
    "evidence": "evidence/ — evidence-first dashboard (11 pages)",
    "lab": "lab/ — verified 2026-12-16 snapshot lab (9 pages)",
    "mission": "mission/ — canonical live NBA × Kalshi dashboard & paper ledger",
    "nbaref": "nbaref/ — official NBA reference data & situational features",
    "origination": "origination/ — origination desk (lines, gates, sealed ledger)",
    "quant": "quant/ — forensic audit, walk-forward backtest, parlay lab",
    "stratlab": "stratlab/ — Kalshi NBA market-efficiency lab",
    "zencoryx": "zencoryx/ — NBA line origination & Kalshi paper trading (built output)",
}

# The reading path shown at the top of the page. Paths are verified to exist
# before being rendered; a missing one is skipped (never rendered dead).
START_HERE = [
    ("index.html", "Executive summary — what is known, what is not, and the gates"),
    ("projection.html", "Projection surface (safe to publish): two estimators, disagreement first"),
    ("bet.html", "Bet surface (gated) and the tamper-evident SHA-256 ledger"),
    ("live.html", "Live markets: prices, liquidity depth, ≥$0.10 moves"),
    ("mission/index.html", "Mission live dashboard: canonical cross-section view"),
    ("verification.html", "Verified Data: which committed file rows carry an official source"),
    ("review.html", "Flagged for Review, tool limitations and decision roadmap"),
    ("directory.html", "This directory — every published page in one place"),
]


def esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class PageMeta(HTMLParser):
    """Extract a page's own metadata. Never alters or fills in values."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.headings: list[str] = []
        self.meta_desc = ""
        self.redirect = ""
        self.hrefs: list[str] = []
        self._in_title = False
        self._in_h1 = 0
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag == "title":
            self._in_title = True
        elif tag == "h1":
            self._in_h1 += 1
            self._buf = []
        elif tag == "meta":
            if (d.get("name") or "").lower() == "description":
                self.meta_desc = (d.get("content") or "").strip()
            if (d.get("http-equiv") or "").lower() == "refresh":
                m = re.search(r"url\s*=\s*['\"]?([^'\"\s;]+)", d.get("content") or "", re.I)
                if m:
                    self.redirect = m.group(1)
        elif tag == "a" and d.get("href"):
            self.hrefs.append(d["href"])

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag == "h1" and self._in_h1:
            self._in_h1 = 0
            text = " ".join("".join(self._buf).split())
            if text:
                self.headings.append(text)

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._in_h1:
            self._buf.append(data)


def scan_html_files() -> tuple[list[str], list[dict]]:
    """Return (published page paths, excluded html records), both sorted."""
    pages: list[str] = []
    excluded: list[dict] = []
    for path in sorted(ROOT.rglob("*.html")):
        rel = path.relative_to(ROOT).as_posix()
        parts = rel.split("/")
        if any(part in SKIP_DIR_PARTS for part in parts):
            continue
        if any(part.startswith(prefix) for part in parts for prefix in SKIP_DIR_PREFIXES):
            continue
        reason = next((r for pfx, r in NON_SITE_PREFIXES.items() if rel.startswith(pfx)), None)
        if reason:
            excluded.append({"path": rel, "reason": reason})
            continue
        pages.append(rel)
    return pages, excluded


def read_meta(rel: str) -> tuple[PageMeta, bytes]:
    raw = (ROOT / rel).read_bytes()
    parser = PageMeta()
    parser.feed(raw.decode("utf-8", errors="replace"))
    parser.close()
    return parser, raw


def resolve_href(href: str, base_dir: str, page_set: set[str]) -> str | None:
    """Resolve a relative href inside a published page to a published page path."""
    if not href or href.startswith(("http://", "https://", "mailto:", "javascript:", "data:", "tel:", "#")):
        return None
    target = href.split("#", 1)[0].split("?", 1)[0].strip()
    if not target:
        return None
    if target.startswith("/Zencoryx2/"):
        cand = posixpath.normpath(target[len("/Zencoryx2/"):])
    elif target.startswith("/"):
        return None  # absolute path outside this project site: not resolvable here
    else:
        cand = posixpath.normpath(posixpath.join(base_dir, target)) if base_dir else posixpath.normpath(target)
    if cand.startswith(".."):
        return None
    if cand in page_set:
        return cand
    if (cand + "/index.html") in page_set:
        return cand + "/index.html"
    if cand.endswith("/") and (cand + "index.html") in page_set:
        return cand + "index.html"
    return None


def reachability(
    page_set: set[str],
    hrefs_by_page: dict[str, list[str]],
    block_expansion: frozenset[str] = frozenset({"directory.html"}),
) -> set[str]:
    """Pages reachable from index.html without expanding through `block_expansion`.

    The all-pages directory repairs navigation. Organic reachability must be
    measured without treating directory.html as a bridge — otherwise the gap
    vanishes the moment the directory is published and the metric stops
    describing the defect it exists to document.
    """
    if "index.html" not in page_set:
        return set()
    seen = {"index.html"}
    queue = deque(["index.html"])
    while queue:
        cur = queue.popleft()
        base = posixpath.dirname(cur)
        for href in hrefs_by_page.get(cur, []):
            nxt = resolve_href(href, base, page_set)
            if not nxt or nxt in seen:
                continue
            seen.add(nxt)
            # Reachable (listed) but not a bridge for the organic metric.
            if nxt not in block_expansion:
                queue.append(nxt)
    return seen


def official_sources_for(section: str, section_pages: list[str]) -> tuple[list[str], str]:
    """Official-host URLs found in the section's own README (or entry page).

    Mechanical, not curated: the URLs are extracted from the file named in the
    second return value (relative path), so the page can say where they came
    from. Nothing is fetched.
    """
    candidates = []
    readme = Path("README.md") if section == "root" else Path(section) / "README.md"
    if (ROOT / readme).is_file():
        candidates.append(readme.as_posix())
    entry = "index.html" if section == "root" else f"{section}/index.html"
    if entry in section_pages:
        candidates.append(entry)
    found: set[str] = set()
    origin = ""
    for rel in candidates:
        text = (ROOT / rel).read_text(encoding="utf-8", errors="replace")
        for url in re.findall(r"https?://[^\s\)\]\"'<>`]+", text):
            url = url.rstrip(".,;:")
            host = (urlparse(url).hostname or "").lower()
            if host in OFFICIAL_HOSTS:
                found.add(urlunparse(urlparse(url)._replace(fragment="")))
        if found:
            origin = rel
            break
    return sorted(found)[:8], origin


def build() -> tuple[str, dict]:
    pages, excluded = scan_html_files()
    page_set = set(pages)
    metas: dict[str, PageMeta] = {}
    raws: dict[str, bytes] = {}
    for rel in pages:
        parser, raw = read_meta(rel)
        metas[rel] = parser
        raws[rel] = raw

    hrefs_by_page = {rel: metas[rel].hrefs for rel in pages}
    reachable = reachability(page_set, hrefs_by_page)

    sections: dict[str, list[str]] = {"root": []}
    for rel in pages:
        if "/" in rel:
            sections.setdefault(rel.split("/", 1)[0], []).append(rel)
        else:
            sections["root"].append(rel)

    def direct_links(target: str) -> bool:
        for href in hrefs_by_page.get("index.html", []):
            if resolve_href(href, "", {target}) == target:
                return True
        return False

    page_rows = []
    for rel in pages:
        meta = metas[rel]
        section = "root" if "/" not in rel else rel.split("/", 1)[0]
        page_rows.append({
            "path": rel,
            "section": section,
            "title": " ".join(meta.title.split()),
            "heading": meta.headings[0] if meta.headings else "",
            "description": meta.meta_desc,
            "redirect_to": meta.redirect,
            "bytes": (None if rel in GENERATED_OUTPUTS else len(raws[rel])),
            "sha256": ("" if rel in GENERATED_OUTPUTS else sha256_bytes(raws[rel])),
            "sha256_note": (
                "self-referential generated file; bytes/sha256 omitted so the build stays deterministic"
                if rel in GENERATED_OUTPUTS else ""
            ),
            "github_blob": BLOB + rel,
            "reachable_from_index": rel in reachable,
            "linked_directly_from_index": direct_links(rel),
        })

    section_rows = []
    for key in ["root"] + sorted(k for k in sections if k != "root"):
        spages = sections[key]
        sources, origin = official_sources_for(key, spages)
        readme = "README.md" if key == "root" else f"{key}/README.md"
        readme_rel = readme if (ROOT / readme).is_file() else ""
        section_rows.append({
            "key": key,
            "title": SECTION_TITLES.get(key, key),
            "entry": "index.html" if key == "root" else f"{key}/index.html",
            "pages": len(spages),
            "readme": readme_rel,
            "readme_blob": (BLOB + readme_rel) if readme_rel else "",
            "documented_sources": sources,
            "documented_sources_from": origin,
            "linked_directly_from_index": any(p["linked_directly_from_index"] for p in page_rows if p["section"] == key),
        })

    unreachable = [p["path"] for p in page_rows if not p["reachable_from_index"]]
    not_direct = [p["path"] for p in page_rows if not p["linked_directly_from_index"]]
    no_desc = [p["path"] for p in page_rows if not p["description"]]
    redirects = [{"path": p["path"], "to": p["redirect_to"]} for p in page_rows if p["redirect_to"]]

    data = {
        "generator": {
            "script": "tools/build_directory.py",
            "script_sha256": sha256_bytes(Path(__file__).resolve().read_bytes()),
            "deterministic": True,
            "note": "No timestamp is stored: the output is a pure function of the repository contents.",
        },
        "methodology": (
            "Every *.html file in the repository is scanned, excluding build/vendor directories "
            "(node_modules, .venv, dist, build) and three non-site prefixes (data/, site/, canvas-app/), "
            "which are listed with their reason. Per-page title, heading, description and redirect are "
            "read from the page itself; a page without a meta description gets a blank Description cell "
            "and is counted, never filled in. Reachability is a breadth-first walk of page-to-page links "
            "starting at index.html, excluding directory.html as a bridge so the metric still measures "
            "the organic navigation gap this page repairs."
        ),
        "counts": {
            "published_pages": len(page_rows),
            "sections": len(section_rows),
            "reachable_from_index": sum(1 for p in page_rows if p["reachable_from_index"]),
            "unreachable_from_index": len(unreachable),
            "linked_directly_from_index": sum(1 for p in page_rows if p["linked_directly_from_index"]),
            "not_linked_directly_from_index": len(not_direct),
            "excluded_html_files": len(excluded),
            "pages_without_meta_description": len(no_desc),
            "redirect_pages": len(redirects),
        },
        "sections": section_rows,
        "pages": page_rows,
        "unreachable_from_index": unreachable,
        "not_linked_directly_from_index": not_direct,
        "pages_without_meta_description": no_desc,
        "redirects": redirects,
        "excluded_html": excluded,
    }

    html_text = render_html(data)
    return html_text, data


def render_html(data: dict) -> str:
    c = data["counts"]
    pages_by_section: dict[str, list[dict]] = {}
    for row in data["pages"]:
        pages_by_section.setdefault(row["section"], []).append(row)

    nav = (
        '        <a href="index.html">Overview</a>\n'
        '        <a href="projection.html" class="nav-proj">Projection Surface</a>\n'
        '        <a href="bet.html" class="nav-bet">Bet Surface (Gated)</a>\n'
        '        <a href="kalshi.html">Kalshi Demo</a><a href="charts.html">Live Charts</a>\n'
        '        <a href="injuries.html">Injuries &amp; Logs</a>\n'
        '        <a href="strategy.html">Strategy Lab</a><a href="leaderboard.html">Leaderboard</a>\n'
        '        <a href="data.html">Data &amp; Arenas</a>\n'
        '        <a href="nbaref/index.html">NBA Reference</a><a href="questions.html">Questions &amp; Answers</a>'
        '<a href="mission/index.html">Mission Live Dashboard</a><a href="demo/index.html">Demo Execution</a>'
        '<a href="quant/index.html">Quant Lab</a><a href="origination/index.html">Origination Desk</a>'
        '<a href="verification.html">Verified Data</a><a href="directory.html" class="active">Site Directory</a>'
        '<a href="review.html">Flagged &amp; Review</a><a href="register.html">Register</a>'
        '<a href="connections.html">Connections</a><a href="terminal/index.html">NBA Decision Terminal</a></nav>'
    )

    out: list[str] = []
    w = out.append
    w('<!DOCTYPE html>\n<html lang="en">\n<head>\n  <meta charset="utf-8" />\n')
    w('  <meta name="viewport" content="width=device-width, initial-scale=1" />\n')
    w('  <meta name="description" content="Site directory — every published page of the NBA Decision Lab site, grouped by section, with each page\'s own title and heading and an https link to its source file." />\n')
    w('  <title>Site Directory — every page · NBA Decision Lab</title>\n')
    w('  <link rel="stylesheet" href="style.css" />\n</head>\n<body>\n')
    w('  <header class="topbar">\n    <div class="topbar-inner">\n')
    w('      <a class="brand" href="index.html"><span class="brand-dot"></span>NBA Decision Lab</a>\n')
    w('      <nav class="nav" aria-label="Primary">\n' + nav + '\n    </div>\n  </header>\n\n')
    w('  <main class="container">\n')
    w('    <div class="page-header">\n      <div>\n')
    w('        <h1>Site Directory — every published page in one place</h1>\n')
    w('        <p class="subtitle">\n')
    w('          Generated by <code>tools/build_directory.py</code> from the repository contents. Each row is one published HTML page:\n')
    w('          its title and heading are read from the page itself, its Description is the page\'s own meta description (left blank when the page has none),\n')
    w('          and the Source column is an https link to the file the row was read from. Nothing is invented and nothing is fetched.\n')
    w('        </p>\n      </div>\n')
    w('      <div style="display:flex;gap:0.4rem;flex-wrap:wrap">\n')
    w('        <span class="badge badge-neutral">Deterministic build</span>\n')
    w('        <span class="badge badge-proj">No network access</span>\n')
    w('      </div>\n    </div>\n\n')

    unreachable_n = c["unreachable_from_index"]
    if unreachable_n:
        w('    <div class="banner banner-warn"><strong>Measured gap:</strong> '
          f'{unreachable_n} of {c["published_pages"]} published pages cannot be reached by following links from '
          '<a href="index.html">index.html</a> without using this directory as a bridge. They are listed below; '
          'this page is the repair. The count is recomputed on every build — it is a measurement, not a fixed claim.</div>\n\n')

    w('    <div class="grid grid-4" id="kpi-grid">\n')
    for label, value, note in (
        ("Published HTML pages", c["published_pages"], "root pages + all sub-sites; raw captures and templates excluded"),
        ("Sections", c["sections"], "root dashboard + sub-sites"),
        ("Reachable from index.html", c["reachable_from_index"], "breadth-first walk of page-to-page links"),
        ("Not reachable from index.html", c["unreachable_from_index"], "listed in full at the bottom of this page"),
    ):
        w('      <div class="card">\n')
        w(f'        <div class="kpi-label">{esc(label)}</div>\n')
        w(f'        <div class="kpi-value">{esc(value)}</div>\n')
        w(f'        <div class="kpi-note">{esc(note)}</div>\n')
        w('      </div>\n')
    w('    </div>\n\n')

    # Start here list
    w('    <section class="panel" id="start-here">\n')
    w('      <h2>Start here — reading path</h2>\n')
    w('      <p class="panel-desc">A short path through the site for a trading decision. Projection and bet surfaces are separate pages and never mixed.</p>\n')
    w('      <ol class="clean">\n')
    page_paths = {p["path"] for p in data["pages"]}
    for href, text in START_HERE:
        if href not in page_paths:
            continue
        w(f'        <li><a href="{esc(href)}">{esc(href)}</a> — {esc(text)}</li>\n')
    w('      </ol>\n    </section>\n\n')

    # Sections table
    w('    <section class="panel" id="sections">\n')
    w('      <h2>Sections at a glance</h2>\n')
    w('      <p class="panel-desc">One row per section. "Documented official sources" are https links on official NBA or Kalshi hosts found in that section\'s own README (or entry page) — extracted mechanically, not curated, and not re-fetched.</p>\n')
    w('      <div class="table-wrap">\n        <table>\n          <thead>\n')
    w('            <tr><th>Section</th><th>Entry page</th><th>Pages</th><th>Documented official sources (from the section\'s own docs)</th><th>Linked directly from index.html</th></tr>\n')
    w('          </thead>\n          <tbody>\n')
    for s in data["sections"]:
        name = esc(s["title"])
        if s["readme_blob"]:
            name_cell = f'<a href="{esc(s["readme_blob"])}" target="_blank" rel="noopener">{name}</a>'
        else:
            name_cell = f'{name} <a class="src-link" href="{esc(s["readme_blob"] or BLOB + s["entry"])}" target="_blank" rel="noopener">source file ↗</a>'
        entry = f'<a href="{esc(s["entry"])}">{esc(s["entry"])}</a>' if s["entry"] in page_paths else esc(s["entry"])
        if s["documented_sources"]:
            srcs = " · ".join(
                f'<a class="src-link" href="{esc(u)}" target="_blank" rel="noopener">{esc((urlparse(u).hostname or "") + (urlparse(u).path or ""))}</a>'
                for u in s["documented_sources"]
            )
            src_cell = srcs + f'<br><span class="subtext">from <code>{esc(s["documented_sources_from"])}</code></span>'
        else:
            src_cell = f'<span class="subtext">none documented on official hosts in the section\'s own docs</span> <a class="src-link" href="{esc(s["readme_blob"] or BLOB + s["entry"])}" target="_blank" rel="noopener">README ↗</a>'
        linked = '<span class="badge badge-proj">Yes</span>' if s["linked_directly_from_index"] else '<span class="badge badge-warn">No — via this directory</span>'
        w(f'            <tr><td>{name_cell}</td><td>{entry}</td><td>{s["pages"]}</td><td>{src_cell}</td><td>{linked}</td></tr>\n')
    w('          </tbody>\n        </table>\n      </div>\n    </section>\n\n')

    # Per-section tables
    for s in data["sections"]:
        rows = pages_by_section.get(s["key"], [])
        if not rows:
            continue
        w(f'    <section class="panel" id="sec-{esc(s["key"])}">\n')
        w(f'      <h2>{esc(s["title"])}</h2>\n')
        meta_bits = [f'{len(rows)} page' + ("s" if len(rows) != 1 else "")]
        if s["readme_blob"]:
            meta_bits.append(f'<a href="{esc(s["readme_blob"])}" target="_blank" rel="noopener">README ↗</a>')
        meta_bits.append(f'<a href="{BLOB}{esc(s["key"])}" target="_blank" rel="noopener">folder on GitHub ↗</a>' if s["key"] != "root" else f'<a href="{BLOB}" target="_blank" rel="noopener">repository root ↗</a>')
        w('      <p class="panel-desc">' + " · ".join(meta_bits) + '</p>\n')
        w('      <div class="table-wrap">\n        <table>\n          <thead>\n')
        w('            <tr><th>Page</th><th>Title (from the page)</th><th>Heading (first h1)</th><th>Description (meta description)</th><th>Source file</th></tr>\n')
        w('          </thead>\n          <tbody>\n')
        for r in rows:
            page_cell = f'<a href="{esc(r["path"])}">{esc(r["path"])}</a>'
            if r["redirect_to"]:
                page_cell += f' <span class="badge badge-neutral">redirect → {esc(r["redirect_to"])}</span>'
            if not r["reachable_from_index"]:
                page_cell += ' <span class="badge badge-warn">not reachable from index.html</span>'
            title_cell = esc(r["title"]) if r["title"] else '<span class="subtext">no title element</span>'
            heading_cell = esc(r["heading"]) if r["heading"] else '<span class="subtext">no h1 on page</span>'
            desc_cell = esc(r["description"]) if r["description"] else '<span class="subtext">blank — page has no meta description</span>'
            if r.get("sha256"):
                digest_line = f'<span class="subtext mono">sha256 {esc(r["sha256"][:12])}… · {r["bytes"]} B</span>'
            else:
                digest_line = f'<span class="subtext">{esc(r.get("sha256_note") or "digest omitted")}</span>'
            src_cell = (f'<a class="src-link" href="{esc(r["github_blob"])}" target="_blank" rel="noopener">'
                        f'{esc(r["path"])} ↗</a><br>{digest_line}')
            w(f'            <tr><td>{page_cell}</td><td>{title_cell}</td><td>{heading_cell}</td><td>{desc_cell}</td><td>{src_cell}</td></tr>\n')
        w('          </tbody>\n        </table>\n      </div>\n    </section>\n\n')

    # Unreachable list
    if data["unreachable_from_index"]:
        w('    <section class="panel" id="unreachable">\n')
        w('      <h2>Pages not reachable from index.html</h2>\n')
        w('      <p class="panel-desc">Measured by walking page-to-page links from <a href="index.html">index.html</a>. '
          'Each page below is still published; it is simply not linked from the entry page chain. '
          'Every row links to the page and to its source file.</p>\n')
        w('      <div class="table-wrap">\n        <table>\n          <thead>\n')
        w('            <tr><th>Page</th><th>Title</th><th>Section</th><th>Source file</th></tr>\n')
        w('          </thead>\n          <tbody>\n')
        meta_by_path = {p["path"]: p for p in data["pages"]}
        for path in data["unreachable_from_index"]:
            r = meta_by_path[path]
            title_cell = esc(r["title"]) if r["title"] else '<span class="subtext">no title element</span>'
            w(f'            <tr><td><a href="{esc(path)}">{esc(path)}</a></td>'
              f'<td>{title_cell}</td>'
              f'<td>{esc(r["section"])}</td>'
              f'<td><a class="src-link" href="{esc(r["github_blob"])}" target="_blank" rel="noopener">source ↗</a></td></tr>\n')
        w('          </tbody>\n        </table>\n      </div>\n    </section>\n\n')

    # Excluded html
    w('    <section class="panel" id="excluded">\n')
    w('      <h2>HTML files not listed as site pages</h2>\n')
    w('      <p class="panel-desc">These files end in <code>.html</code> but are not site pages (raw captured pages kept verbatim as provenance artifacts, build templates, or an app source workspace). They are listed here so nothing is hidden.</p>\n')
    w('      <div class="table-wrap">\n        <table>\n          <thead>\n')
    w('            <tr><th>File</th><th>Why it is not a site page</th><th>Source file</th></tr>\n')
    w('          </thead>\n          <tbody>\n')
    for e in data["excluded_html"]:
        w(f'            <tr><td><code>{esc(e["path"])}</code></td><td>{esc(e["reason"])}</td>'
          f'<td><a class="src-link" href="{esc(BLOB + e["path"])}" target="_blank" rel="noopener">source ↗</a></td></tr>\n')
    w('          </tbody>\n        </table>\n      </div>\n    </section>\n\n')

    w('    <section class="panel" id="about">\n')
    w('      <h2>How to rebuild this page</h2>\n')
    w('      <pre class="small" style="overflow-x:auto;background:var(--surface-alt);padding:0.75rem;border-radius:8px">'
      'python3 tools/build_directory.py           # writes directory.html + data/site_directory.json\n'
      'python3 tools/build_directory.py --check   # exit 1 if the committed files differ from a rebuild</pre>\n')
    w(f'      <p class="small">Counts on this build: published pages {c["published_pages"]} · sections {c["sections"]} · '
      f'reachable from index.html {c["reachable_from_index"]} · not reachable {c["unreachable_from_index"]} · '
      f'linked directly from index.html {c["linked_directly_from_index"]} · pages without a meta description {c["pages_without_meta_description"]} · '
      f'redirect pages {c["redirect_pages"]} · excluded HTML files {c["excluded_html_files"]}.</p>\n')
    w('      <p class="small">Generator SHA-256: <code>' + esc(data["generator"]["script_sha256"]) + '</code> · '
      'machine-readable copy: <a href="data/site_directory.json">data/site_directory.json</a> · '
      'nothing on this page was fetched; every value was read from the file in the Source column.</p>\n')
    w('    </section>\n\n')

    w('    <footer class="small">\n')
    w('      Research dashboard · Paper/demo only · Every row links its source file. ·\n')
    w('      <a href="index.html">Overview</a> · <a href="verification.html">Verified Data</a> ·\n')
    w('      <a href="review.html">Flagged &amp; Review</a> · <a href="COORDINATION.md">Coordination log</a>\n')
    w('    </footer>\n  </main>\n</body>\n</html>\n')
    return "".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the all-pages site directory")
    ap.add_argument("--check", action="store_true", help="fail if committed outputs differ from a rebuild")
    args = ap.parse_args(argv)

    html_text, data = build()
    json_text = json.dumps(data, indent=1, ensure_ascii=False) + "\n"

    if args.check:
        problems = []
        if not OUT_HTML.is_file() or OUT_HTML.read_text(encoding="utf-8") != html_text:
            problems.append("directory.html is out of date — run python3 tools/build_directory.py")
        if not OUT_JSON.is_file() or OUT_JSON.read_text(encoding="utf-8") != json_text:
            problems.append("data/site_directory.json is out of date — run python3 tools/build_directory.py")
        if problems:
            for p in problems:
                print("::error::" + p)
            return 1
        print(f"directory up to date: {data['counts']['published_pages']} published pages, "
              f"{data['counts']['reachable_from_index']} reachable from index.html, "
              f"{data['counts']['unreachable_from_index']} not reachable")
        return 0

    OUT_HTML.write_text(html_text, encoding="utf-8")
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json_text, encoding="utf-8")
    print(f"wrote directory.html ({len(html_text)} bytes) and data/site_directory.json")
    print(f"published pages: {data['counts']['published_pages']} · sections: {data['counts']['sections']} · "
          f"reachable from index.html: {data['counts']['reachable_from_index']} · "
          f"not reachable: {data['counts']['unreachable_from_index']} · "
          f"linked directly from index.html: {data['counts']['linked_directly_from_index']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
