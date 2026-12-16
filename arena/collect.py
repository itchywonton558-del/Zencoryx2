#!/usr/bin/env python3
"""Archive timestamped official NBA injury PDFs and compute consecutive text diffs.

No credentials or private material are required. URLs are allowlisted. Optional PDF
text extraction requires pypdf; binary archival and SHA-256 work with stdlib alone.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import difflib
import hashlib
from html import unescape
import json
from pathlib import Path
import re
import urllib.request

INDEX = "https://www.nba.com/players/injury-report"
PDF = re.compile(r"https://ak-static\.cms\.nba\.com/referee/injury/Injury-Report_[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{2}_[0-9]{2}(?:AM|PM)\.pdf")
REVISION = re.compile(r"Injury-Report_(\d{4}-\d{2}-\d{2})_(\d{2})_(\d{2})(AM|PM)\.pdf")
STATUS = re.compile(r"\b(Out|Doubtful|Questionable|Probable|Available|NOT YET SUBMITTED)\b", re.I)


def read(url: str, timeout: int) -> bytes:
    if not (url == INDEX or PDF.fullmatch(url)):
        raise ValueError(f"URL is not an allowlisted NBA official endpoint: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; NBA research audit)", "Accept": "*/*"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}: {url}")
        return response.read()


def links(html: str) -> list[str]:
    return sorted(set(PDF.findall(unescape(html))), key=revision)


def revision(url: str) -> str:
    match = REVISION.search(url)
    if not match:
        raise ValueError(f"Unrecognized NBA revision: {url}")
    date, hh, mm, period = match.groups()
    hour = int(hh) % 12 + (12 if period == "PM" else 0)
    return f"{date}T{hour:02}:{mm}:00-05:00"


def extract(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError("Install pypdf (e.g. pypdf==5.9.0) to compute PDF text diffs") from exc
    reader = PdfReader(str(path))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def normalized(text: str) -> list[str]:
    result = []
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if not line or line.startswith("Injury Report:") or line in {"Game Date", "Game Time", "Matchup", "Team", "Player Name", "Current Status", "Reason"}:
            continue
        result.append(line)
    return result


def compare(old: list[str], new: list[str]) -> dict[str, list[str]]:
    added, removed = [], []
    for item in difflib.ndiff(old, new):
        if item.startswith("+ "):
            added.append(item[2:])
        elif item.startswith("- "):
            removed.append(item[2:])
    return {"added": added, "removed": removed, "status_lines_changed": [x for x in added + removed if STATUS.search(x)]}


def collect(output: Path, timeout: int, index: str = INDEX) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    urls = links(read(index, timeout).decode("utf-8", errors="replace"))
    if not urls:
        raise RuntimeError("NBA index returned no timestamped injury PDF links; refusing empty archive")
    archive = []
    for url in urls:
        filename = url.rsplit("/", 1)[-1]
        path = output / filename
        raw = read(url, timeout)
        if not raw.startswith(b"%PDF-"):
            raise RuntimeError(f"Response is not a PDF: {url}")
        path.write_bytes(raw)
        archive.append({"url": url, "filename": filename, "revision_et": revision(url), "retrieved_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)})
    manifest = {"index_url": index, "archive": archive, "pdf_count": len(archive)}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    try:
        extracted = [normalized(extract(output / item["filename"])) for item in archive]
    except RuntimeError as exc:
        manifest["diff_status"] = str(exc)
        (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        return manifest
    diffs = [{"from": left["url"], "to": right["url"], **compare(before, after)} for left, right, before, after in zip(archive, archive[1:], extracted, extracted[1:])]
    (output / "diff.json").write_text(json.dumps({"method": "normalized pypdf text; not a player-identity canonicalizer", "diffs": diffs}, indent=2) + "\n", encoding="utf-8")
    manifest["diff_status"] = "normalized PDF text diffs written"
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent / "archive")
    parser.add_argument("--timeout", type=int, default=15)
    args = parser.parse_args()
    try:
        print(json.dumps(collect(args.output, args.timeout), indent=2))
        return 0
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"NBA archive failed closed: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
