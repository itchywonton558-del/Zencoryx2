#!/usr/bin/env python3
"""Offline consistency and link checks for the additive official-source audit."""
from __future__ import annotations

from datetime import datetime
from html.parser import HTMLParser
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
PAGES = ("audit.html", "portfolio.html", "review.html")
OFFICIAL = {"nba.com", "www.nba.com", "cdn.nba.com", "statsdmz.nba.com", "ak-static.cms.nba.com", "kalshi.com", "docs.kalshi.com", "external-api.kalshi.com", "api.elections.kalshi.com", "external-api.demo.kalshi.co", "demo-api.kalshi.co"}


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []
        self.scripts: list[str] = []
        self.ids: set[str] = set()
        self.duplicate_ids: list[str] = []
        self.rows: list[dict] = []
        self.row: dict | None = None
        self.in_td = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            if a["id"] in self.ids:
                self.duplicate_ids.append(a["id"])
            self.ids.add(a["id"])
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
            if self.row is not None and self.in_td:
                self.row["links"].append(a["href"])
        if tag == "script" and a.get("src"):
            self.scripts.append(a["src"])
        if tag == "link" and a.get("rel") == "stylesheet" and a.get("href"):
            self.links.append(a["href"])
        if tag == "tr":
            self.row = {"cells": 0, "span": False, "links": []}
        if tag == "td" and self.row is not None:
            self.in_td = True
            self.row["cells"] += 1
            if int(a.get("colspan", "1") or "1") > 1:
                self.row["span"] = True

    def handle_endtag(self, tag):
        if tag == "td":
            self.in_td = False
        if tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None


def official(url: str) -> bool:
    parsed = urlsplit(url)
    return parsed.scheme == "https" and parsed.hostname in OFFICIAL


def main() -> int:
    errors: list[str] = []
    data = json.loads((ROOT / "audit" / "observations.json").read_text())
    datetime.fromisoformat(data["checked_at_utc"].replace("Z", "+00:00"))
    if set(data["review_flags"]) != {"F-12", "F-13", "F-20", "F-21", "F-22"}:
        errors.append("review flag IDs must be distinct from upstream F-15/F-16/F-17")
    for source in data["sources"]:
        if not official(source["url"]) or source["checked"] is not True:
            errors.append(f"invalid source: {source['id']}")
    seen = set()
    for row in data["finals"]:
        if row["game_id"] in seen:
            errors.append(f"duplicate final: {row['game_id']}")
        seen.add(row["game_id"])
        if row["status"] != "FINAL" or row["nba_game_status"] != 3 or row["verified"] is not True:
            errors.append(f"unverified final: {row['game_id']}")
        if len(row["quarters_away"]) != 4 or len(row["quarters_home"]) != 4 or sum(row["quarters_away"]) != row["final_away"] or sum(row["quarters_home"]) != row["final_home"]:
            errors.append(f"quarter sum mismatch: {row['game_id']}")
        if not official(row["source_url"]) or not official(row["page_url"]):
            errors.append(f"invalid final source: {row['game_id']}")
    schedule = data["schedule_dec16"]
    if len(schedule) != 13 or len({r["game_id"] for r in schedule}) != 13:
        errors.append("Dec 16 schedule must contain 13 unique games")
    for row in schedule:
        if row["date"] != "2026-12-16" or not official(row["source_url"]):
            errors.append(f"invalid schedule row: {row['game_id']}")
    for row in data["id_mismatches"]:
        if row["official_date"] != "2026-12-21" or row["stored_date"] != "2026-12-16" or not official(row["source_url"]) or not official(row["schedule_url"]):
            errors.append(f"invalid mismatch: {row['game_id']}")
    revisions = data["injury_name_revisions"]
    if [r["report_et"] for r in revisions] != sorted(r["report_et"] for r in revisions):
        errors.append("injury revisions not sorted")
    for row in revisions:
        if row["status"] != "Out" or not official(row["source_url"]):
            errors.append(f"invalid injury revision: {row['report_et']}")
    for row in data["limitations"]:
        if row["value"] is not None or row["status"] != "Flagged for Review" or not official(row["source_url"]):
            errors.append(f"invalid limitation: {row['id']}")

    parsed = {}
    for name in PAGES:
        path = ROOT / name
        page = Page(); page.feed(path.read_text()); parsed[name] = page
        if page.duplicate_ids:
            errors.append(f"{name}: duplicate IDs {page.duplicate_ids}")
        for href in page.links:
            if href.startswith(("https://", "http://", "mailto:")):
                continue
            target, _, anchor = href.partition("#")
            if target and not (ROOT / target).exists():
                errors.append(f"{name}: broken local link {href}")
            if anchor and (target or name) in PAGES:
                destination = parsed.get(target or name)
                if destination is None and (ROOT / (target or name)).exists():
                    destination = Page(); destination.feed((ROOT / (target or name)).read_text())
                if destination and anchor not in destination.ids:
                    errors.append(f"{name}: broken anchor {href}")
        for script in page.scripts:
            if script.startswith(("http://", "https://")) or not (ROOT / script).exists():
                errors.append(f"{name}: invalid script {script}")
        for index, row in enumerate(page.rows, 1):
            if row["cells"] > 1 and not row["span"] and not any(h.startswith("https://") for h in row["links"]):
                errors.append(f"{name}: table row {index} has no HTTPS source")
    audit = parsed["audit.html"]
    for row in data["finals"] + data["schedule_dec16"] + data["id_mismatches"] + data["injury_name_revisions"]:
        if row["source_url"] not in audit.links:
            errors.append(f"audit.html: missing source link {row['source_url']}")
    if not {"f12", "f13", "f20", "f21", "f22"}.issubset(parsed["review.html"].ids):
        errors.append("review.html: missing flagged anchors")
    if not {"paper-seed", "paper-ledger", "paper-account", "trade-rows"}.issubset(parsed["portfolio.html"].ids):
        errors.append("portfolio.html: missing paper/account elements")
    if errors:
        print("Audit validation failed:", file=sys.stderr)
        print("\n".join(f"- {error}" for error in errors), file=sys.stderr)
        return 1
    print(f"Audit checks passed: {len(PAGES)} pages, {len(schedule)} schedule rows, {len(data['finals'])} verified finals, {len(revisions)} injury revisions.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
