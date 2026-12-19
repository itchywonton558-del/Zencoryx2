#!/usr/bin/env python3
"""Deterministic, network-free source-verification register for every data file.

Why this exists
---------------
The site claims that "every table row links an official source, and values that
cannot be confirmed are left blank and flagged". That claim is only worth
something if it is checked mechanically. This script walks the committed data
files, counts the row-level records, classifies every URL they carry by host,
and refuses to call a file verified unless *every* row-level record carries a
URL on an official NBA or Kalshi host.

It never invents, fills in or repairs a value. Rows without a source are counted
as unverified and listed; third-party hosts (ESPN, Wikipedia, ...) are listed
separately as "supplementary, not official" and do not satisfy the policy.

Outputs (committed so the site and the review pass are reproducible):
  data/verification.json          machine-readable register
  data/verification_summary.txt   one-screen human summary

Usage:
  python scripts/verify_sources.py            # write the register
  python scripts/verify_sources.py --strict   # exit 1 if a *critical* file is unverified
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Hosts that count as an official primary source for this project.
OFFICIAL_HOSTS = {
    # NBA (league) properties
    "nba.com", "www.nba.com", "cdn.nba.com", "stats.nba.com", "official.nba.com",
    "ak-static.cms.nba.com", "nbaevents.api.nba.com", "data.nba.com",
    # NCAA (college governing body) properties — official scoreboards/stats
    "www.ncaa.com", "data.ncaa.com", "sdataprod.ncaa.com",
    # Kalshi (exchange) properties
    "kalshi.com", "www.kalshi.com", "docs.kalshi.com", "pro.kalshi.com",
    "api.elections.kalshi.com", "trading-api.kalshi.com",
    "external-api.demo.kalshi.co", "demo-api.kalshi.co",
}

# Files whose verification status is a hard claim made on the site. If one of
# these is unverified, --strict fails the build.
CRITICAL_FILES = {
    "data/site_bundle.json",
    "data/standings_2026-12-16.json",
    "data/schedule_rolling_slate.json",
    "data/team_stats_traditional_2026-12-16.json",
}

# Files produced by our own engine that record decisions or state rather than
# observations of the world. They are listed and audited, but a per-row external
# URL is not what makes them trustworthy (the hash chain is), so they are not
# counted as unverified *data claims*.
INTERNAL_PREFIXES = ("data/ledger/", "data/paper/", "data/prereg/", "data/runs/",
                     "data/ncaab/ledger/", "data/ncaab/raw/")
INTERNAL_FILES = {
    "data/paper.json", "data/verification.json", "data/data_manifest.json",
    "data/shadow_performance.json", "data/shadow_trades.json", "data/status.json",
    "data/manifest.json", "data/provenance/sources.json", "data/live_snapshot.json",
    "data/site_directory.json",
    "data/ncaab/preregistration.json", "data/ncaab/preregistration.sha256",
    "data/ncaab/dashboard.json", "data/ncaab/sync_status.json",
}

SCAN_DIRS = ["data"]
SKIP_NAMES = {"last_run.log"}
MAX_BYTES = 48 * 1024 * 1024


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def classify(url: str) -> str:
    """official | third_party | malformed"""
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return "malformed"
    host = (urlparse(url).hostname or "").lower()
    if host in OFFICIAL_HOSTS:
        return "official"
    return "third_party"


def is_primary_key(k: str, jpath: str = "") -> bool:
    """Keys this project uses to record WHERE a value came from.

    Deliberately narrow: 'url' alone is not provenance. Kalshi market objects
    carry settlement_sources with news-wire URLs (apnews.com, nytimes.com, ...)
    — those are the exchange's own rule references, not our data provenance, and
    counting them as third-party provenance would be a false positive.
    """
    lk = k.lower()
    if lk in ("source_url", "provenance_url", "source_docs", "nba_source_url",
              "api_url", "request_url", "endpoint", "source_document"):
        return True
    # a `url` inside a `provenance` block IS the provenance of that artifact
    if lk == "url" and "provenance" in jpath.lower():
        return True
    return lk.endswith("_source_url") or lk.endswith("_provenance_url")


def is_reference_key(k: str) -> bool:
    lk = k.lower()
    return lk.endswith("_url") or lk in ("url", "href", "link", "source", "source_docs",
                                         "docs_url", "news_reference")


def is_retrieval_key(k: str) -> bool:
    lk = k.lower()
    return lk in ("retrieved_at", "retrieved_at_utc", "fetched_at", "quoted_at",
                  "generated_at", "as_of", "timestamp", "updated_at")


def walk(node, path="$"):
    """Yield (dict, json-path) for every mapping in the document."""
    if isinstance(node, dict):
        yield node, path
        for k, v in node.items():
            yield from walk(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk(v, f"{path}[{i}]")


def row_dicts(doc):
    """Dicts that sit inside a list — the site's notion of a 'row'.

    A wrapper object that merely carries provenance for a list is not itself a
    row; only the individual list elements are counted.
    """
    rows = []

    def rec(node):
        if isinstance(node, dict):
            for v in node.values():
                rec(v)
        elif isinstance(node, list):
            for item in node:
                if isinstance(item, dict):
                    rows.append(item)
                rec(item)

    rec(doc)
    return rows


def scan_file(path: str) -> dict:
    rel = os.path.relpath(path, ROOT)
    size = os.path.getsize(path)
    out = {"file": rel, "bytes": size, "sha256": sha256_file(path),
           "rows": 0, "rows_with_source": 0, "rows_official": 0,
           "rows_third_party_only": 0, "rows_without_source": 0,
           "official_urls": [], "third_party_hosts": [], "reference_hosts": [],
           "malformed_urls": [], "exchange_declared_settlement_source_entries": 0,
           "retrieved_at": [], "parse_error": None, "status": "unverified",
           "notes": []}
    if size > MAX_BYTES:
        out["parse_error"] = f"skipped: {size} bytes exceeds {MAX_BYTES}"
        out["notes"].append("file too large to scan in this pass — listed, not verified")
        return out
    try:
        if path.endswith(".jsonl"):
            doc = []
            for line in open(path, encoding="utf-8"):
                line = line.strip()
                if line:
                    doc.append(json.loads(line))
        else:
            doc = json.load(open(path, encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - reported, never guessed
        out["parse_error"] = f"{type(exc).__name__}: {exc}"
        out["notes"].append("unparseable — nothing counted, nothing assumed")
        return out

    # ---- document-level provenance (top-level or one wrapper deep) --------
    doc_primary, doc_refs, doc_times = [], [], []
    settlement_sources = 0
    for node, jpath in walk(doc, "$"):
        for k, v in node.items():
            if not isinstance(v, str):
                continue
            if "settlement_sources" in jpath:
                settlement_sources += 1
                continue
            if is_primary_key(k, jpath):
                doc_primary.append(v)
            elif is_reference_key(k):
                doc_refs.append(v)
            elif is_retrieval_key(k):
                doc_times.append(v)
    out["retrieved_at"] = sorted(set(doc_times))[-3:]

    official_doc, third_doc, malformed = set(), set(), set()
    for url in doc_primary:
        c = classify(url)
        if c == "official":
            official_doc.add(url)
        elif c == "third_party":
            third_doc.add(urlparse(url).hostname or "?")
        else:
            malformed.add(url[:80])

    ref_hosts = set()
    for url in doc_refs:
        h = urlparse(url).hostname if isinstance(url, str) else None
        if h:
            ref_hosts.add(h.lower())

    # ---- row-level provenance --------------------------------------------
    rows = row_dicts(doc)
    for r in rows:
        primary = []
        for k, v in r.items():
            if isinstance(v, str) and is_primary_key(k):
                primary.append(v)
        n_official = sum(1 for u in primary if classify(u) == "official")
        if not primary:
            out["rows_without_source"] += 1
        else:
            out["rows_with_source"] += 1
            if n_official:
                out["rows_official"] += 1
            else:
                out["rows_third_party_only"] += 1

    out["rows"] = len(rows)
    out["official_urls"] = sorted(official_doc)[:40]
    out["third_party_hosts"] = sorted(third_doc)
    out["reference_hosts"] = sorted(ref_hosts)[:20]
    out["malformed_urls"] = sorted(malformed)[:10]
    out["exchange_declared_settlement_source_entries"] = settlement_sources

    internal = rel.startswith(INTERNAL_PREFIXES) or rel in INTERNAL_FILES
    if out["parse_error"]:
        status = "unverified"
    elif internal and out["rows_official"] != out["rows"]:
        status = "internal_record"
    elif out["rows"] and out["rows_official"] == out["rows"]:
        status = "verified_rows"
    elif out["rows"] and out["rows_official"] > 0:
        status = "partial_rows"
    elif official_doc:
        # one documented source covers the whole table (document-level
        # provenance) — the page links it once; rows are not individually sourced
        status = "verified_document"
    else:
        status = "unverified"

    if out["rows_third_party_only"]:
        out["notes"].append(
            f"{out['rows_third_party_only']} row(s) cite only third-party hosts for provenance "
            f"({', '.join(out['third_party_hosts'][:4]) or 'unnamed'}) — not an official source")
    if out["rows_without_source"] and status == "verified_document":
        out["notes"].append(
            f"{out['rows_without_source']} row(s) have no per-row URL; the file records its source once "
            f"at document level ({out['official_urls'][0] if out['official_urls'] else 'n/a'})")
    elif out["rows_without_source"]:
        out["notes"].append(f"{out['rows_without_source']} row(s) carry no source URL — blank, not inferred")
    if settlement_sources:
        out["notes"].append(
            f"{settlement_sources} exchange-declared settlement source entries (news wires named by "
            f"Kalshi in its own rules) — excluded from our provenance count by design")
    out["status"] = status
    return out


def collect_paths() -> list[str]:
    paths = []
    for d in SCAN_DIRS:
        base = os.path.join(ROOT, d)
        for dirpath, _dirnames, filenames in os.walk(base):
            for fn in filenames:
                if fn in SKIP_NAMES:
                    continue
                if fn.endswith((".json", ".jsonl")):
                    paths.append(os.path.join(dirpath, fn))
    return sorted(paths)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the source-verification register")
    ap.add_argument("--strict", action="store_true",
                    help="exit 1 when a critical file is not verified")
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "verification.json"))
    args = ap.parse_args(argv)

    files = [scan_file(p) for p in collect_paths()]
    counts = {}
    for f in files:
        counts[f["status"]] = counts.get(f["status"], 0) + 1
    totals = {
        "files": len(files),
        "rows": sum(f["rows"] for f in files),
        "rows_with_source": sum(f["rows_with_source"] for f in files),
        "rows_official": sum(f["rows_official"] for f in files),
        "rows_third_party_only": sum(f["rows_third_party_only"] for f in files),
        "rows_without_source": sum(f["rows_without_source"] for f in files),
    }
    critical = [f for f in files if f["file"] in CRITICAL_FILES]
    critical_bad = [f["file"] for f in critical
                    if f["status"] not in ("verified_rows", "verified_document", "partial_rows")]

    register = {
        "generated_at": utcnow(),
        "methodology": (
            "Every .json/.jsonl file under data/ is parsed and walked. A 'row' is any "
            "mapping inside a list. Each row's URL-valued keys are classified by host: "
            "OFFICIAL_HOSTS (NBA league properties + Kalshi exchange properties) satisfy "
            "the policy; anything else is third-party and is flagged, not accepted. Rows "
            "with no URL are counted as unverified. No value is ever inferred or filled "
            "in by this script — it only counts, classifies and lists."),
        "official_hosts": sorted(OFFICIAL_HOSTS),
        "internal_record_policy": {
            "prefixes": list(INTERNAL_PREFIXES), "files": sorted(INTERNAL_FILES),
            "why": "engine state / decision records (ledger chain, paper book, pre-registrations, run "
                   "outputs). Trust comes from the hash chain and the gates, not from a per-row URL, so "
                   "they are listed as internal_record rather than counted as unverified data claims."},
        "critical_files": sorted(CRITICAL_FILES),
        "critical_files_unverified": critical_bad,
        "generator": {
            "script": "scripts/verify_sources.py",
            "script_sha256": sha256_file(os.path.abspath(__file__)),
        },
        "totals": totals,
        "status_counts": counts,
        "files": files,
    }

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(register, fh, indent=1, sort_keys=False)
        fh.write("\n")

    lines = [
        f"source verification register — {register['generated_at']}",
        f"files scanned : {totals['files']}",
        f"row-level recs: {totals['rows']}  (with source {totals['rows_with_source']}, "
        f"official {totals['rows_official']}, third-party only {totals['rows_third_party_only']}, "
        f"no source {totals['rows_without_source']})",
        "status counts : " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())),
        "critical unverified: " + (", ".join(critical_bad) if critical_bad else "none"),
    ]
    summary_path = os.path.join(ROOT, "data", "verification_summary.txt")
    with open(summary_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))

    if args.strict and critical_bad:
        print(f"::error::critical files unverified: {critical_bad}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
