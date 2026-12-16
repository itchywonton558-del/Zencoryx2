#!/usr/bin/env python3
"""Offline checks for the static evidence dashboard; performs no network requests."""
from html.parser import HTMLParser
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_PAGES = [
    "index.html",
    "projection.html",
    "strategy.html",
    "data.html",
    "review.html",
]


class AuditParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []
        self.rows: list[dict] = []
        self.row: dict | None = None
        self.in_td = False
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            href = a["href"]
            self.links.append(href)
            if self.row is not None and self.in_td:
                self.hrefs.append(href)
        elif tag == "tr":
            self.row = {"cells": 0, "span": False}
            self.hrefs = []
        elif tag == "td" and self.row is not None:
            self.in_td = True
            self.row["cells"] += 1
            if int(a.get("colspan") or "1") > 1:
                self.row["span"] = True
        elif tag in ("link", "script"):
            ref = a.get("href") if tag == "link" else a.get("src")
            if ref and not ref.startswith(("https://", "http://", "data:")):
                self.links.append(ref)

    def handle_endtag(self, tag: str) -> None:
        if tag == "td":
            self.in_td = False
        elif tag == "tr" and self.row is not None:
            self.row["hrefs"] = self.hrefs[:]
            self.rows.append(self.row)
            self.row = None


def main() -> int:
    errors: list[str] = []
    for name in REQUIRED_PAGES:
        if not (ROOT / name).is_file():
            errors.append(f"Missing required page: {name}")

    pages = sorted(p.name for p in ROOT.glob("*.html") if p.is_file())
    total_rows = 0
    for name in pages:
        path = ROOT / name
        parser = AuditParser()
        parser.feed(path.read_text(encoding="utf-8"))
        for href in parser.links:
            if href.startswith(("https://", "http://", "mailto:", "#")):
                continue
            target = href.split("#", 1)[0].split("?", 1)[0]
            if target and not (path.parent / target).exists():
                errors.append(f"{name}: broken local link {href}")
        for index, row in enumerate(parser.rows, 1):
            if row["cells"] > 1 and not row["span"]:
                total_rows += 1
                if not any(h.startswith("https://") for h in row["hrefs"]):
                    errors.append(f"{name}: table row {index} has no HTTPS source link")

    if errors:
        print("Site validation failed:")
        print("\n".join(f"- {error}" for error in errors))
        return 1
    print(
        f"Validated {len(pages)} root HTML pages ({total_rows} data rows): "
        "all required pages present, local links/assets resolve, and every multi-cell data row links to an HTTPS source."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
