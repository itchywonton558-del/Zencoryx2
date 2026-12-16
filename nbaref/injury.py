"""Official NBA injury report: index page -> report PDFs -> (game, team, player, status, reason) rows.

The index (https://www.nba.com/players/injury-report) lists the day's official PDFs hosted on
ak-static.cms.nba.com together with a `lastUpdated` stamp. The revision time is the time printed in
the PDF file name (ET); retrieval time is recorded separately. Text extraction uses the optional
`pypdf` package (installed by the refresh workflow); without it a report is recorded (URL, SHA-256)
but not parsed. Names are never guessed: unmatched names keep player_id = None and are flagged.
"""
from __future__ import annotations

import io
import re
from datetime import datetime

STATUSES = ("Out", "Doubtful", "Questionable", "Probable", "Available")
_TOK = r"[^\W\d_][\w'’.\-]*"  # one name token; Unicode letters (e.g. Porziņģis)
_SUFFIX = r"(?: (?:Jr\.?|Sr\.?|II|III|IV|V))"
NAME_RE = re.compile(
    r"(?<![\w'’.\-])((?:(?:da|de|van|von|del|di|la|le|dos) )?" + _TOK + _SUFFIX + r"?),"
    r" ?(" + _TOK + r"(?: " + _TOK + r")?) (" + "|".join(STATUSES) + r")\b")
FILE_RE = re.compile(r"Injury-Report_(\d{4}-\d{2}-\d{2})_(\d{2})_(\d{2})(AM|PM)\.pdf$")
HEADER_RE = re.compile(r"Injury Report: \d{2}/\d{2}/\d{2} \d{2}:\d{2} [AP]M Page \d+ of \d+"
                       r"(?: Game Date Game Time Matchup Team Player Name Current Status Reason)?")
DATE_RE = re.compile(r"\b(\d{2}/\d{2}/\d{4})\b")
TIME_RE = re.compile(r"\b(\d{2}:\d{2}) \(ET\)")
MATCHUP_RE = re.compile(r"\b[A-Z]{2,3}@[A-Z]{2,3}\b")
NYS_RE = re.compile(r"NOT YET SUBMITTED")


def revision_from_url(url: str) -> str | None:
    """'.../Injury-Report_2026-12-16_05_30PM.pdf' -> '2026-12-16 17:30 ET'."""
    m = FILE_RE.search(url or "")
    if not m:
        return None
    d, hh, mm, ap = m.groups()
    t = datetime.strptime(f"{d} {hh}:{mm}{ap}", "%Y-%m-%d %I:%M%p")
    return t.strftime("%Y-%m-%d %H:%M ET")


def revision_key(url: str) -> str | None:
    rev = revision_from_url(url)
    return rev.replace(" ET", "").replace(" ", "_").replace(":", "") if rev else None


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
    """PDF text -> rows in report order. `team_names` maps full official team name -> tricode.
    Game date/time/matchup/team carry forward exactly as printed; a team marked
    NOT YET SUBMITTED becomes one row with that status and no player."""
    t = re.sub(r"\s+", " ", text or "").strip()
    t = re.sub(r"\s+", " ", HEADER_RE.sub(" ", t))
    events = [(m.start(), m.end(), "date", m.group(1)) for m in DATE_RE.finditer(t)]
    events += [(m.start(), m.end(), "time", m.group(1)) for m in TIME_RE.finditer(t)]
    events += [(m.start(), m.end(), "matchup", m.group(0)) for m in MATCHUP_RE.finditer(t)]
    events += [(m.start(), m.end(), "nys", None) for m in NYS_RE.finditer(t)]
    if team_names:
        team_re = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(n) for n in sorted(team_names, key=len, reverse=True)) + r")(?!\w)")
        events += [(m.start(), m.end(), "team", team_names[m.group(0)]) for m in team_re.finditer(t)]
    events += [(m.start(), m.end(), "player", m) for m in NAME_RE.finditer(t)]
    events.sort(key=lambda e: (e[0], -e[1]))
    kept, last_end = [], -1
    for ev in events:
        if ev[0] >= last_end:
            kept.append(ev)
            last_end = ev[1]
    cur = {"date": None, "time": None, "matchup": None, "team": None}
    rows = []
    for i, (s, e, kind, val) in enumerate(kept):
        nxt = kept[i + 1][0] if i + 1 < len(kept) else len(t)
        if kind in cur:
            cur[kind] = val
            continue
        base = {"game_date": cur["date"], "game_time_et": cur["time"], "matchup": cur["matchup"], "team": cur["team"]}
        if kind == "nys":
            rows.append({**base, "last": None, "first": None, "status": "NOT YET SUBMITTED", "reason": ""})
        else:
            rows.append({**base, "last": val.group(1).strip(), "first": val.group(2).strip(), "status": val.group(3),
                         "reason": t[e:nxt].strip()[:160]})
    return rows


def norm(s: str) -> str:
    return re.sub(r"[^a-z]", "", (s or "").lower())


def norm_last(s: str) -> str:
    """Normalize a last name and drop generational suffixes (the PDF prints 'Jr' or 'Jr.')."""
    s = re.sub(r"\s+(jr\.?|sr\.?|ii|iii|iv|v)$", "", (s or "").strip(), flags=re.I)
    return norm(s)


def match_players(rows: list[dict], roster_index: dict) -> list[dict]:
    """roster_index: (tricode, norm_last(last), norm(first)) -> official nba.com player id."""
    out = []
    for r in rows:
        pid = None
        if r.get("last"):
            pid = roster_index.get((r["team"], norm_last(r["last"]), norm(r["first"])))
        out.append({**r, "player_id": pid})
    return out


def diff_reports(prev: list[dict], cur: list[dict]) -> list[dict]:
    """Status changes between consecutive revisions, keyed by team + printed name."""
    key = lambda r: (r.get("team"), r.get("last"), r.get("first"))
    p = {key(r): r for r in prev if r.get("last")}
    c = {key(r): r for r in cur if r.get("last")}
    out = []
    for k in sorted(set(p) | set(c), key=lambda k: tuple(x or "" for x in k)):
        a, b = p.get(k), c.get(k)
        if a and b and a["status"] == b["status"]:
            continue
        out.append({"team": k[0], "player": f"{k[2]} {k[1]}", "player_id": (b or a).get("player_id"),
                    "from": a["status"] if a else "not listed", "to": b["status"] if b else "not listed",
                    "matchup": (b or a).get("matchup"), "reason": (b or a).get("reason")})
    return out
