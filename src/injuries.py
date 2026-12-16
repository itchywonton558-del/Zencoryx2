"""Official NBA injury reports: archive every PDF, diff consecutive reports.

Source page (verified 2026-12-16): https://official.nba.com/nba-injury-report/
PDFs are served from ak-static.cms.nba.com/referee/injury/Injury-Report_<date>_<time>.pdf
Reports are published every 15 minutes on game days. The report revision time is
encoded in the filename; retrieval time is recorded separately. Both are shown
in the site banner. PDF text extraction is best-effort (stdlib zlib stream
inflation); the raw PDF + SHA256 are always retained so parsing can be re-run.
"""
from __future__ import annotations
import re, zlib
from datetime import datetime, timezone
from pathlib import Path
from .util import http_get, sha256_bytes, now_iso

INJURY_PAGE = "https://official.nba.com/nba-injury-report/"
PDF_RE = re.compile(r"https://ak-static\.cms\.nba\.com/referee/injury/Injury-Report_([0-9-]+)_([0-9]+[AP]M)\.pdf")

def report_time_from_name(date_str: str, time_str: str):
    """'2026-12-16' + '12:00AM' style token -> ISO (ET wall-clock, labelled as such)."""
    t = time_str.replace("_", ":") if ":" not in time_str else time_str
    for fmt in ("%Y-%m-%d %I:%M%p", "%Y-%m-%d %I%p"):
        try:
            dt = datetime.strptime(f"{date_str} {t}", fmt)
            return dt.strftime("%Y-%m-%d %H:%M ET")
        except ValueError:
            continue
    return f"{date_str} {time_str} ET (unparsed)"

def discover_reports(date_str: str):
    """Candidate report URLs for a date: scrape the official page, plus the
    deterministic 15-minute grid as fallback (only URLs that fetch 200 count)."""
    urls = set()
    page = http_get(INJURY_PAGE)
    if page.ok and page.body:
        for d, t in PDF_RE.findall(page.body.decode("utf-8", "replace")):
            if d == date_str: urls.add((d, t))
    for h in range(1, 13):
        for suffix in ("AM", "PM"):
            for m in (0, 15, 30, 45):
                urls.add((date_str, f"{h:02d}_{m:02d}{suffix}"))
    return sorted(urls)

def pdf_url(date_str, time_str):
    return f"https://ak-static.cms.nba.com/referee/injury/Injury-Report_{date_str}_{time_str}.pdf"

def extract_pdf_text(data: bytes) -> str:
    """Best-effort text from FlateDecode streams; '' if unparsable (raw kept)."""
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        try: raw = zlib.decompress(m.group(1))
        except Exception: continue
        for txt in re.findall(rb"\((?:[^()\\]|\\.)*\)", raw):
            s = txt[1:-1].decode("latin-1").replace("\\(", "(").replace("\\)", ")")
            out.append(s)
    return " ".join(out)

STATUSES = ("Out", "Questionable", "Probable", "Available", "Doubtful", "Day-To-Day", "Inactive")

def parse_mentions(text: str):
    """Extract (nearby) status mentions. Heuristic, labelled low-confidence in UI.
    Keeps engine honest: raw PDF is the evidence, this is navigation only."""
    mentions = []
    for st in STATUSES:
        for m in re.finditer(re.escape(st), text):
            ctx = text[max(0, m.start()-60):m.start()]
            mentions.append({"status": st, "context": ctx.strip()[-60:]})
    return mentions

def fetch_day(date_str: str, archive_dir: Path):
    """Download every reachable report for the date; store PDFs + manifest."""
    archive_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    for d, t in discover_reports(date_str):
        url = pdf_url(d, t)
        r = http_get(url, timeout=20)
        if not r.ok: continue
        name = f"Injury-Report_{d}_{t}.pdf"
        (archive_dir / name).write_bytes(r.body)
        text = extract_pdf_text(r.body)
        manifest.append({
            "file": name, "url": url, "sha256": sha256_bytes(r.body),
            "report_revision_time": report_time_from_name(d, t),
            "retrieved_at": r.retrieved_at, "bytes": len(r.body),
            "text_chars": len(text), "mentions": parse_mentions(text)[:50],
        })
    return manifest

def diff_reports(prev: list, curr: list):
    """Status changes between consecutive report manifests (by player context)."""
    def keyset(m):
        return {(x["status"], x["context"][-30:]) for x in m.get("mentions", [])}
    changes = []
    prev_by_file = {m["file"]: m for m in prev}
    for m in curr:
        p = prev_by_file.get(m["file"])
        if not p: continue
        added = keyset(m) - keyset(p); removed = keyset(p) - keyset(m)
        if added or removed:
            changes.append({"file": m["file"], "revision": m["report_revision_time"],
                            "added_mentions": sorted(a[0] for a in added),
                            "removed_mentions": sorted(r[0] for r in removed)})
    return changes
