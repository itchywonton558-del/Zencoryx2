"""Official NBA injury report: index page -> latest PDF -> (team, player, status, reason) rows.

The index (https://www.nba.com/players/injury-report) lists the official PDFs hosted on
ak-static.cms.nba.com together with a `lastUpdated` stamp. The revision time is the time printed
in the PDF file name (ET); the retrieval time is recorded separately. PDF text extraction needs
the optional `pypdf` package; without it the report is recorded (URL, SHA-256) but not parsed.
"""
from __future__ import annotations

import io
import re
from datetime import datetime

STATUSES = ("Out", "Doubtful", "Questionable", "Probable", "Available")
_TOK = r"[^\W\d_][\w'’.\-]*"  # one name token; Unicode letters (e.g. Porziņģis)
NAME_RE = re.compile(
    r"(?<![\w'’.\-])((?:(?:da|de|van|von|del|di|la|le|dos) )?" + _TOK + r"(?: (?:Jr\.|Sr\.|II|III|IV|V))?),"
    r"[ ]?(" + _TOK + r"(?: " + _TOK + r")?)[ \t]+(" + "|".join(STATUSES) + r")\b")
FILE_RE = re.compile(r"Injury-Report_(\d{4}-\d{2}-\d{2})_(\d{2})_(\d{2})(AM|PM)\.pdf$")


def revision_from_url(url: str) -> str | None:
    """'.../Injury-Report_2026-12-16_05_30PM.pdf' -> '2026-12-16 17:30 ET'."""
    m = FILE_RE.search(url or "")
    if not m:
        return None
    d, hh, mm, ap = m.groups()
    t = datetime.strptime(f"{d} {hh}:{mm}{ap}", "%Y-%m-%d %I:%M%p")
    return t.strftime("%Y-%m-%d %H:%M ET")


def latest_report(index: dict) -> dict | None:
    reps = [r for r in index.get("reports", []) if revision_from_url(r.get("url"))]
    if not reps:
        return None
    return max(reps, key=lambda r: revision_from_url(r["url"]))


def pdf_text(data: bytes) -> str | None:
    try:
        from pypdf import PdfReader  # optional dependency, installed in the refresh workflow
    except ImportError:
        return None
    reader = PdfReader(io.BytesIO(data))
    return "\n".join((p.extract_text() or "") for p in reader.pages)


def parse_report(text: str, team_names: dict) -> list[dict]:
    """Rows in reading order. `team_names` maps full official team name -> tricode.
    The current team is the most recent full team name seen before a player row."""
    if not text:
        return []
    names = sorted(team_names, key=len, reverse=True)
    segments = [(None, text)]
    if names:
        team_re = re.compile("|".join(re.escape(n) for n in names))
        cuts = list(team_re.finditer(text))
        segments = [(None, text[: cuts[0].start()] if cuts else text)]
        for i, m in enumerate(cuts):
            end = cuts[i + 1].start() if i + 1 < len(cuts) else len(text)
            segments.append((team_names[m.group(0)], text[m.end(): end]))
    rows = []
    for team, seg in segments:
        for m in NAME_RE.finditer(seg):
            tail = seg[m.end(): m.end() + 160].split("\n")[0].strip()
            rows.append({"team": team, "last": m.group(1).strip(), "first": m.group(2).strip(),
                         "status": m.group(3), "reason": tail[:120]})
    return rows


def norm(s: str) -> str:
    return re.sub(r"[^a-z]", "", (s or "").lower())


def match_players(rows: list[dict], roster_index: dict) -> list[dict]:
    """roster_index: (tricode, norm(last), norm(first)) -> player_id from official box scores."""
    out = []
    for r in rows:
        pid = roster_index.get((r["team"], norm(r["last"]), norm(r["first"])))
        out.append({**r, "player_id": pid})
    return out
