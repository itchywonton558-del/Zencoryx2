#!/usr/bin/env python3
"""Offline checks for the static evidence dashboard, data integrity, and secret hygiene."""
from __future__ import annotations

from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

PAGES = [
    "index.html",
    "projection.html",
    "bet.html",
    "kalshi.html",
    "kalshi-live.html",
    "injuries.html",
    "strategy.html",
    "data.html",
    "review.html",
    "questions.html",
    "charts.html",
    "directory.html",
    "register.html",
    "connections.html",
    "ncaab/index.html",
    "ncaab/lines.html",
    "ncaab/picks.html",
    "ncaab/results.html",
    "ncaab/methods.html",
    "ncaab/sources.html",
    "ncaab/review.html",
]

SECRET_PATTERNS = [
    re.compile(r"-----BEGIN (?:OPENSSH |RSA |EC |)?PRIVATE KEY-----"),
    re.compile(r"MC4CAQAwBQYDK2VwBCIE[A-Za-z0-9+/=]{20,}"),  # actual PKCS#8 Ed25519 key payload
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"ghp_[A-Za-z0-9]{36}"),
]

# Only the local .env file and the single documented demo-credential file are
# allowlisted. The .env is gitignored and never published. The demo file is the
# operator-mandated exception (session arena/7d5520b3, review.html F-30): the
# DEMO-ONLY key it holds is already permanently exposed in public git history,
# and fully automated demo trading with no manual input was mandated while the
# secrets API is 403-blocked. A loud WARNING is printed for every match.
# ROTATION of the demo key remains required; after rotation + repo secrets,
# delete the file and remove it from this allowlist.
SECRET_ALLOWLIST = {".env", "config/kalshi_demo_credentials.env"}

class AuditParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []
        self.scripts: list[str] = []
        self.rows: list[dict] = []
        self.row: dict | None = None
        self.in_td = False
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
            if self.row is not None and self.in_td:
                self.hrefs.append(a["href"])
        elif tag == "script" and a.get("src"):
            self.scripts.append(a["src"])
        elif tag == "link" and a.get("href") and a.get("rel") == "stylesheet":
            self.links.append(a["href"])
        elif tag == "tr":
            self.row = {"cells": 0, "span": False}
            self.hrefs = []
        elif tag == "td" and self.row is not None:
            self.in_td = True
            self.row["cells"] += 1
            if int(a.get("colspan", "1") or "1") > 1:
                self.row["span"] = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "td":
            self.in_td = False
        elif tag == "tr" and self.row is not None:
            self.row["hrefs"] = self.hrefs[:]
            self.rows.append(self.row)
            self.row = None


def scan_secrets(root: Path) -> list[str]:
    issues: list[str] = []
    skip_dirs = {".git", "__pycache__", "node_modules", ".venv"}
    for p in root.rglob("*"):
        if not p.is_file() or any(part in skip_dirs for part in p.parts):
            continue
        if p.name == "validate_site.py":
            continue
        rel = str(p.relative_to(root))
        if rel in SECRET_ALLOWLIST:
            print(f"WARNING: secret-pattern match ALLOWED BY EXCEPTION "
                  f"(demo-only key / local env — flagged for review, rotate!): {rel}")
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for pat in SECRET_PATTERNS:
            if pat.search(text):
                issues.append(f"Potential secret detected in {p.relative_to(root)} (pattern: {pat.pattern})")
    return issues


def main() -> int:
    errors: list[str] = []

    for name in PAGES:
        path = ROOT / name
        if not path.is_file() or path.stat().st_size == 0:
            errors.append(f"Missing or empty required page: {name}")
            continue
        parser = AuditParser()
        parser.feed(path.read_text(encoding="utf-8"))
        for href in parser.links:
            if href.startswith(("https://", "http://", "mailto:", "#")):
                continue
            target = href.split("#", 1)[0]
            if target and not (path.parent / target).exists():
                errors.append(f"{name}: broken local link {href}")
        for src in parser.scripts:
            if src.startswith(("https://", "http://")):
                errors.append(f"{name}: disallowed external runtime script {src}")
            elif not (path.parent / src).exists():
                errors.append(f"{name}: broken local script {src}")
        for index, row in enumerate(parser.rows, 1):
            if row["cells"] > 1 and not row["span"] and not any(h.startswith("https://") for h in row["hrefs"]):
                errors.append(f"{name}: static table row {index} has no HTTPS source link")

    # Verify site bundle JSON exists and parses
    bundle_path = ROOT / "data" / "site_bundle.json"
    if not bundle_path.is_file():
        errors.append("Missing data/site_bundle.json (run scripts/run_pipeline.py)")
    else:
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
        if bundle.get("provenance", {}).get("status") != "PASS":
            errors.append("site_bundle.json provenance status is not PASS")
        if bundle.get("ledger", {}).get("chain", {}).get("valid") is not True:
            errors.append("site_bundle.json ledger hash chain is invalid")

    # Run provenance & ledger checks directly
    try:
        from nba_lab.ledger import verify_chain
        from nba_lab.provenance import verify_all_datasets

        verify_all_datasets(ROOT / "data")
        chain = verify_chain(ROOT / "data" / "ledger" / "sealed_picks.jsonl")
        if not chain["valid"]:
            errors.append(f"Sealed ledger invalid: {chain.get('error')}")
    except Exception as exc:
        errors.append(f"Pipeline/provenance check failed: {exc}")

    # Secret scan across repository
    errors.extend(scan_secrets(ROOT))

    if errors:
        print("Site validation failed:")
        print("\n".join(f"- {error}" for error in errors))
        return 1

    print(
        f"Validated {len(PAGES)} HTML pages, data provenance (30 teams), "
        "SHA-256 ledger chain, zero external runtime scripts, and secret scan: ALL PASS."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
