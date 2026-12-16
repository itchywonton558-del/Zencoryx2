"""Injury report archive: store every retrieved PDF with its retrieval time and sha256,
extract its text, and diff consecutive reports to detect status changes.

Official source: https://official.nba.com/nba-injury-report-2025-26-season/ (rules and links)
PDF pattern (as linked from that page): https://ak-static.cms.nba.com/referee/injury/Injury-Report_YYYY-MM-DD_HH_MMAM.pdf
"""
import difflib
import io
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .canon import sha256_hex, utc_now_iso

PDF_BASE = "https://ak-static.cms.nba.com/referee/injury/"
ET = ZoneInfo("America/New_York")
REPORT_NAME = re.compile(r"Injury-Report_(\d{4}-\d{2}-\d{2})_(\d{2})_(\d{2})(AM|PM)\.pdf$")


def report_url(et_dt: datetime) -> str:
    """Build the PDF URL for a 15-minute slot in Eastern Time (matches the official naming)."""
    hour12 = et_dt.hour % 12 or 12
    ampm = "AM" if et_dt.hour < 12 else "PM"
    return f"{PDF_BASE}Injury-Report_{et_dt:%Y-%m-%d}_{hour12:02d}_{et_dt.minute:02d}{ampm}.pdf"


def candidate_urls(now_utc: datetime, lookback_minutes: int = 120) -> list:
    now_et = now_utc.astimezone(ET).replace(second=0, microsecond=0)
    now_et = now_et - timedelta(minutes=now_et.minute % 15)
    return [report_url(now_et - timedelta(minutes=15 * i)) for i in range(lookback_minutes // 15 + 1)]


def extract_text(pdf_bytes: bytes) -> list:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(pdf_bytes))
    lines = []
    for page in reader.pages:
        for ln in (page.extract_text() or "").splitlines():
            ln = " ".join(ln.split())
            if ln:
                lines.append(ln)
    return lines


def diff_reports(prev_lines: list, new_lines: list) -> dict:
    sm = difflib.SequenceMatcher(a=prev_lines, b=new_lines, autojunk=False)
    added, removed = [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag in ("replace", "delete"):
            removed += prev_lines[i1:i2]
        if tag in ("replace", "insert"):
            added += new_lines[j1:j2]
    return {"changed": bool(added or removed), "added_lines": added[:200], "removed_lines": removed[:200],
            "n_added": len(added), "n_removed": len(removed)}


def archive(index_path: Path, raw_dir: Path, url: str, pdf_bytes: bytes, retrieved_at: str) -> dict:
    """Append an index row. The PDF bytes go to raw_dir (gitignored; kept as workflow artifacts)."""
    index_path = Path(index_path)
    rows = [json.loads(x) for x in index_path.read_text().splitlines() if x.strip()] if index_path.exists() else []
    if rows and rows[-1]["sha256"] == sha256_hex(pdf_bytes):
        return {"stored": False, "reason": "identical to previous retrieval"}
    m = REPORT_NAME.search(url)
    revision = None
    if m:
        d, hh, mm, ap = m.groups()
        revision = f"{d} {hh}:{mm} {ap} ET (report time from file name)"
    raw_dir.mkdir(parents=True, exist_ok=True)
    name = url.rsplit("/", 1)[-1]
    (raw_dir / name).write_bytes(pdf_bytes)
    lines = extract_text(pdf_bytes)
    diff = diff_reports(rows[-1]["lines"], lines) if rows else {"changed": None, "note": "first archived report"}
    row = {"url": url, "report_revision_label": revision, "retrieved_at_utc": retrieved_at,
           "sha256": sha256_hex(pdf_bytes), "bytes": len(pdf_bytes), "lines": lines, "diff_vs_previous": diff}
    with open(index_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {"stored": True, "row": {k: v for k, v in row.items() if k != "lines"}}


def freshness_banner(rows: list, now_iso: str | None = None) -> dict:
    """Injuries page banner data: latest revision time and retrieval time."""
    if not rows:
        return {"latest_revision": None, "latest_retrieval": None, "status": "no official report archived yet"}
    last = rows[-1]
    return {"latest_revision": last.get("report_revision_label"), "latest_retrieval": last["retrieved_at_utc"],
            "status": "ok", "checked_at": now_iso or utc_now_iso()}
