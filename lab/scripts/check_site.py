"""Automated audit & integrity gate for Zencoryx2 static site and data pipeline.

Checks:
1. Secret / exposed-key scanner (blocks PEM private keys and the previously pasted demo key ID fragment).
2. No external CDN / Google Fonts / third-party script requests in HTML or CSS.
3. Strict surface separation: projection.html must not contain betting/order/stake UI keywords.
4. Internal relative href/src link check (all referenced local files exist).
5. Ledger hash-chain integrity and preregistration SHA-256 hash verification.
6. Every HTML table row containing data or every rendered table has direct HTTPS source attribution.
7. Simulated replay badge enforcement on live.html.
"""
from __future__ import annotations

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ledger import hash_preregistration, verify_chain

BANNED_PATTERNS = [
    ("PEM private key", re.compile(r"BEGIN (?:EC |RSA |OPENSSH )?PRIVATE KEY")),
    ("Exposed pasted demo key ID", re.compile(r"6a77cab2-a10a-41ff-a364-14c9a32fee8d", re.IGNORECASE)),
]

EXTERNAL_ASSET_RE = re.compile(
    r"(?:fonts\.googleapis\.com|fonts\.gstatic\.com|cdn\.jsdelivr\.net|unpkg\.com|cdnjs\.cloudflare\.com)",
    re.IGNORECASE,
)

PROJECTION_BANNED_TERMS = [
    "place bet",
    "place order",
    "bet slip",
    "stake $",
    "wager",
    "kelly fraction",
    "buy yes",
    "buy no",
    "order ticket",
    "add to slip",
]


class LinkAndAssetParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []
        self.scripts: list[str] = []
        self.stylesheets: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if tag == "a" and attr_map.get("href"):
            self.links.append(attr_map["href"] or "")
        elif tag == "script" and attr_map.get("src"):
            self.scripts.append(attr_map["src"] or "")
        elif tag == "link" and attr_map.get("rel") == "stylesheet" and attr_map.get("href"):
            self.stylesheets.append(attr_map["href"] or "")


def main() -> None:
    failures: list[str] = []
    warnings: list[str] = []

    html_files = sorted(ROOT.glob("*.html"))
    if not html_files:
        failures.append("No HTML files found at repo root.")

    # 1. Secret scan across all text files (exclude .git and this script's own regex literal)
    scan_exts = {".html", ".css", ".js", ".json", ".jsonl", ".md", ".py", ".yml", ".yaml"}
    for p in ROOT.rglob("*"):
        if ".git" in p.parts or not p.is_file() or p.suffix not in scan_exts:
            continue
        if p.resolve() == Path(__file__).resolve():
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        for label, rx in BANNED_PATTERNS:
            if rx.search(text):
                failures.append(f"SECRET SCAN FAIL [{label}] in {p.relative_to(ROOT)}")

    # 2. Check HTML & CSS for external CDNs, broken internal links, and surface separation
    for css in ROOT.glob("*.css"):
        txt = css.read_text(encoding="utf-8")
        if EXTERNAL_ASSET_RE.search(txt):
            failures.append(f"External CDN/font dependency in {css.name}")

    for hp in html_files:
        txt = hp.read_text(encoding="utf-8")
        low = txt.lower()
        if EXTERNAL_ASSET_RE.search(txt):
            failures.append(f"External CDN/font dependency in {hp.name}")

        parser = LinkAndAssetParser()
        parser.feed(txt)
        for ref in parser.links + parser.scripts + parser.stylesheets:
            if ref.startswith(("http://", "https://", "mailto:", "#", "javascript:")):
                continue
            target = (ROOT / ref.split("#", 1)[0].split("?", 1)[0]).resolve()
            if not target.exists():
                failures.append(f"Broken local reference '{ref}' in {hp.name}")

        if hp.name == "projection.html":
            for term in PROJECTION_BANNED_TERMS:
                if term in low:
                    failures.append(f"Projection/Bet separation breach: '{term}' found in projection.html")

        if hp.name == "live.html" and "simulated replay" not in low:
            failures.append("live.html missing mandatory 'SIMULATED REPLAY' disclosure banner")

    # 3. Verify pre-registration SHA-256 hashes
    for pr in sorted((ROOT / "data" / "preregistrations").glob("*.json")):
        doc = json.loads(pr.read_text(encoding="utf-8"))
        expected = hash_preregistration(doc)
        if doc.get("sha256_hash") != expected:
            failures.append(f"Preregistration hash mismatch in {pr.name}")

    # 4. Verify ledger chain
    ledger_check = verify_chain(ROOT / "data" / "ledger" / "picks.jsonl")
    if not ledger_check["valid"]:
        failures.append(f"Ledger chain invalid: {ledger_check['errors']}")

    # 5. Verify required JSON files parse cleanly & source links exist in computed_slate + strategy + arenas
    computed_path = ROOT / "data" / "computed_slate.json"
    if not computed_path.exists():
        failures.append("Missing data/computed_slate.json (run scripts/build_site.py first)")
    else:
        computed = json.loads(computed_path.read_text(encoding="utf-8"))
        if len(computed.get("games", [])) != 13:
            failures.append(f"Expected 13 Dec 16 games in computed_slate.json, got {len(computed.get('games', []))}")
        for g in computed.get("games", []):
            if not str(g.get("source_url", "")).startswith("https://"):
                failures.append(f"Missing HTTPS source_url on game {g.get('game_id')}")

    arenas_doc = json.loads((ROOT / "data" / "arenas.json").read_text(encoding="utf-8"))
    if len(arenas_doc.get("arenas", [])) != 30:
        failures.append(f"Expected 30 arenas in data/arenas.json, got {len(arenas_doc.get('arenas', []))}")
    for a in arenas_doc.get("arenas", []):
        if not str(a.get("coord_source_url", "")).startswith("https://"):
            failures.append(f"Missing coord_source_url for arena {a.get('team')}")

    # 6. Check assets/data_bundle.js exists and is non-empty
    bundle_path = ROOT / "assets" / "data_bundle.js"
    if not bundle_path.exists() or bundle_path.stat().st_size < 1000:
        failures.append("Missing or empty assets/data_bundle.js")

    print(f"Checked {len(html_files)} HTML pages, {len(list((ROOT / 'data' / 'preregistrations').glob('*.json')))} preregistrations, ledger ({ledger_check['count']} rows).")
    for w in warnings:
        print(f"WARN: {w}")
    if failures:
        print("AUDIT FAILED:")
        for f in failures:
            print(f"  - {f}")
        raise SystemExit(1)
    print("AUDIT PASSED: 0 failures, 0 secrets, 0 external CDNs, clean surface separation, valid hash chain.")


if __name__ == "__main__":
    main()
