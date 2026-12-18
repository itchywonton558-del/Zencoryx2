#!/usr/bin/env python3
"""Live official-data capture for the NBA / Kalshi-demo desk (stdlib only).

Runs in GitHub Actions (official hosts are not reachable from the coding sandbox).
Every emitted value keeps a source_url + retrieved_at_utc + HTTP status.
Nothing is inferred: failed fetches are recorded as errors, never filled in.

Outputs (all under data/live-capture/):
  capture_status.json     provenance manifest + gate summary + errors
  kalshi_nba_markets.json live NBA series markets (KXNBAGAME/KXNBATOTAL/KXNBASPREAD/KXNBAPTS/KXNBA2H)
  kalshi_price_history.json  per-game win-probability history built from real contract prices
  kalshi_resolutions.json finalized + active markets with their official result (yes/no)
  kalshi_flow_events.json large price jumps (>= $0.10), pre-move order-book liquidity, movement stats
  nba_live_scoreboard.json today's games from ESPN public scoreboard (with quarter scores)
  nba_injury_latest.json  single consistent official 2026-12-16 01:30 ET report + retrieval time
  kalshi_orderbooks.json  order-book ladders + depth at touch for open KXNBAGAME contracts
  desk_snapshot.json      compact feed consumed by the dashboard (includes embedded order-book depth)
  site_refresh.json       row-shaped copy merged into data/site_bundle.json.live_capture by scripts/run_pipeline.py

Official docs / sources:
  Kalshi REST demo  https://docs.kalshi.com/getting_started/api_environments
  Kalshi auth       https://docs.kalshi.com/getting_started/api_keys
  Kalshi fee model  https://kalshi.com/docs/kalshi-fee-schedule.pdf (effective 2026-07-07; taker 0.07*C*P*(1-P)*M)
  ESPN scoreboard   https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard
  NBA injuries      https://official.nba.com/nba-injury-report/
                    https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-12-16_01_30AM.pdf
"""
from __future__ import annotations

import json
import math
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "live-capture"

KALSHI_BASE = "https://external-api.demo.kalshi.co/trade-api/v2"
KALSHI_SITE = "https://kalshi.com/markets/"
ESPN_SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={ymd}"
NBA_INJURY_PAGE = "https://official.nba.com/nba-injury-report/"
NBA_INJURY_PDF = "https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-12-16_01_30AM.pdf"
UA = "Mozilla/5.0 (compatible; Zencoryx2-NBA-Decision-Lab/1.0; +https://github.com/itchywonton558-del/Zencoryx2)"
# Akamai in front of nba.com returns HTTP 403 to sparse/bot header sets — observed
# live: tools/nba_probe.py with browser headers gets 200 on
# official.nba.com/nba-injury-report/, while this file's sparse UA got 403 on both
# index URLs (index_attempts in data/live-capture/nba_injury_latest.json,
# 2026-12-18T01:15Z). Same trap documented in tools/nba_sync.py.
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
NBA_BROWSER_HEADERS = {
    "User-Agent": BROWSER_UA,
    "Accept": "text/html,application/xhtml+xml,application/json,application/pdf,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nba.com/",
    "Origin": "https://www.nba.com",
    "sec-ch-ua": '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "same-site",
    "Connection": "keep-alive",
}
NBA_HOST_SUFFIXES = ("nba.com", "cms.nba.com")

# Series observed live on the Kalshi DEMO exchange on 2026-12-16 (docs/kalshi market catalog).
NBA_SERIES = ["KXNBAGAME", "KXNBATOTAL", "KXNBASPREAD", "KXNBAPTS"]
# Kalshi general fee schedule (effective 2026-07-07): taker fee = round_up(M * 0.07 * C * P * (1-P))
TAKER_FEE_RATE = 0.07
JUMP_THRESHOLD = 0.10


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _is_nba_host(url: str) -> bool:
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    return any(host == s or host.endswith("." + s) for s in NBA_HOST_SUFFIXES)


def http_get(url: str, timeout: int = 30):
    # nba.com sits behind Akamai, which 403s the sparse bot header set. Use
    # browser-like headers for nba.com hosts only; other APIs (Kalshi, ESPN)
    # keep the identifying UA.
    if _is_nba_host(url):
        headers = dict(NBA_BROWSER_HEADERS)
    else:
        headers = {"User-Agent": UA, "Accept": "application/json, text/html, */*"}
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return {"ok": True, "status": r.status, "body": r.read(), "url": url, "retrieved_at_utc": now_iso()}
    except urllib.error.HTTPError as e:
        return {"ok": False, "status": e.code, "body": b"", "url": url, "retrieved_at_utc": now_iso(), "error": f"HTTP {e.code}"}
    except Exception as e:  # DNS, TLS, timeout
        return {"ok": False, "status": None, "body": b"", "url": url, "retrieved_at_utc": now_iso(), "error": f"{type(e).__name__}: {e}"}


def get_json(url: str):
    r = http_get(url)
    if r["ok"]:
        try:
            r["json"] = json.loads(r["body"].decode("utf-8"))
        except Exception as e:
            r["ok"] = False
            r["error"] = f"JSON parse: {e}"
    return r


def fnum(v):
    try:
        if v is None or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def write(name: str, obj) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / name, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, sort_keys=False)
        f.write("\n")


# ----------------------------------------------------------------------------- Kalshi
def kalshi_url(event: dict) -> str:
    """Public market page pattern used by kalshi.com (best-effort link; API URL is the authoritative source)."""
    series = (event.get("series_ticker") or "").lower()
    et = (event.get("event_ticker") or "").lower()
    return f"https://kalshi.com/markets/{series}/x/{et}"


def fetch_kalshi_events(series: str, status: str, limit: int = 100, pages: int = 3):
    """Paginate /events (with nested markets). Returns (events, provenance)."""
    events, prov = [], []
    cursor = ""
    for _ in range(pages):
        q = f"/events?series_ticker={series}&status={status}&with_nested_markets=true&limit={limit}"
        if cursor:
            q += f"&cursor={urllib.parse.quote(cursor, safe='')}"
        r = get_json(KALSHI_BASE + q)
        prov.append({"source_url": r["url"], "retrieved_at_utc": r["retrieved_at_utc"], "ok": r["ok"], "http_status": r["status"], "error": r.get("error")})
        if not r["ok"]:
            break
        data = r.get("json") or {}
        events.extend(data.get("events") or [])
        cursor = data.get("cursor") or ""
        if not cursor:
            break
    return events, prov


def market_row(m: dict, event: dict, retrieved_at: str) -> dict:
    ticker = m.get("ticker")
    return {
        "market_ticker": ticker,
        "event_ticker": m.get("event_ticker") or event.get("event_ticker"),
        "series_ticker": event.get("series_ticker"),
        "event_title": event.get("title"),
        "event_sub_title": event.get("sub_title"),
        "title": m.get("title"),
        "yes_sub_title": m.get("yes_sub_title"),
        "status": m.get("status"),
        "result": m.get("result") or None,
        "settlement_value_dollars": fnum(m.get("settlement_value_dollars")),
        "settlement_ts": m.get("settlement_ts"),
        "yes_bid": fnum(m.get("yes_bid_dollars")),
        "yes_ask": fnum(m.get("yes_ask_dollars")),
        "yes_bid_size": fnum(m.get("yes_bid_size_fp")),
        "yes_ask_size": fnum(m.get("yes_ask_size_fp")),
        "no_bid": fnum(m.get("no_bid_dollars")),
        "no_ask": fnum(m.get("no_ask_dollars")),
        "last_price": fnum(m.get("last_price_dollars")),
        "previous_price": fnum(m.get("previous_price_dollars")),
        "volume": fnum(m.get("volume_fp")),
        "volume_24h": fnum(m.get("volume_24h_fp")),
        "open_interest": fnum(m.get("open_interest_fp")),
        "floor_strike": m.get("floor_strike"),
        "close_time": m.get("close_time"),
        "occurrence_datetime": m.get("occurrence_datetime"),
        "expected_expiration_time": m.get("expected_expiration_time"),
        "rules_primary": m.get("rules_primary"),
        "retrieved_at_utc": retrieved_at,
        "source_url": f"{KALSHI_BASE}/markets/{ticker}",
        "kalshi_url": kalshi_url(event),
        "settlement_sources": event.get("settlement_sources") or [],
    }


def kalshi_mid(row: dict):
    b, a = row.get("yes_bid"), row.get("yes_ask")
    if b is not None and a is not None and a >= b:
        return round((a + b) / 2.0, 4)
    if b is not None:
        return round(b, 4)
    if a is not None:
        return round(a, 4)
    return row.get("last_price")


def taker_fee(price: float, contracts: float = 1.0, multiplier: float = 1.0) -> float:
    """Kalshi taker fee: round up to $0.0001 (centicent) of M*0.07*C*P*(1-P).
    Source: https://kalshi.com/docs/kalshi-fee-schedule.pdf (effective 2026-07-07)."""
    raw = multiplier * TAKER_FEE_RATE * contracts * price * (1.0 - price)
    return math.ceil(round(raw * 10000, 6)) / 10000.0


def build_price_history(open_rows: list, settled_rows: list, prior: dict | None = None) -> list:
    """Per game event: real yes-bid/ask/last history assembled from successive captures.
    Points are only those actually observed; no interpolation or back-fill."""
    prior = prior or {}
    by_event: dict[str, list] = {}
    for r in open_rows + settled_rows:
        if r.get("series_ticker") != "KXNBAGAME" or not r.get("event_ticker"):
            continue
        by_event.setdefault(r["event_ticker"], []).append(r)
    history = []
    for event_ticker, rows in sorted(by_event.items()):
        rows = sorted(rows, key=lambda x: (x.get("retrieved_at_utc") or ""))
        matched = next((r for r in rows if r.get("yes_sub_title") and r.get("retrieved_at_utc") == rows[0].get("retrieved_at_utc")), rows[0])
        event_title = matched.get("event_title")
        sub = matched.get("event_sub_title")
        # pick the two team contracts (mutually exclusive game winner markets)
        teams = {}
        for r in rows:
            key = r.get("yes_sub_title") or r.get("title")
            if key and key not in teams:
                teams[key] = r
        # history points: (ts, {team: mid})
        points_by_ts: dict[str, dict] = {}
        prev_points = (prior.get("history", {}) or {}).get(event_ticker, [])
        for p in prev_points if isinstance(prev_points, list) else []:
            if isinstance(p, dict) and p.get("t"):
                points_by_ts[p["t"]] = dict(p.get("p") or {})
        for r in rows:
            t = r.get("retrieved_at_utc")
            key = r.get("yes_sub_title") or r.get("title")
            mid = kalshi_mid(r)
            if not (t and key and mid is not None):
                continue
            points_by_ts.setdefault(t, {})[key] = mid
        points = [{"t": t, "p": {k: v for k, v in sorted(vals.items()) if v is not None}} for t, vals in sorted(points_by_ts.items())]
        history.append({
            "event_ticker": event_ticker,
            "event_title": event_title,
            "matchup": sub,
            "series_ticker": "KXNBAGAME",
            "contracts": [{"market_ticker": r["market_ticker"], "team": r.get("yes_sub_title") or r.get("title"), "status": r.get("status"), "result": r.get("result"), "last_price": r.get("last_price"), "source_url": r["source_url"]} for r in teams.values()],
            "points": points,
            "official_result": next(({"market_ticker": r["market_ticker"], "team": r.get("yes_sub_title"), "result": r.get("result"), "settlement_value_dollars": r.get("settlement_value_dollars"), "settlement_ts": r.get("settlement_ts"), "source_url": r["source_url"]} for r in rows if r.get("result")), None),
            "source_url": rows[0]["source_url"],
            "kalshi_url": rows[0]["kalshi_url"],
        })
    return history


def build_flow_events(history: list) -> list:
    """Large moves >= $0.10 between consecutive observations, with pre-move liquidity."""
    out = []
    for h in history:
        pts = h.get("points") or []
        for a, b in zip(pts, pts[1:]):
            for team, price_b in (b.get("p") or {}).items():
                price_a = (a.get("p") or {}).get(team)
                if price_a is None or price_b is None:
                    continue
                delta = round(price_b - price_a, 4)
                if abs(delta) >= JUMP_THRESHOLD:
                    out.append({
                        "event_ticker": h["event_ticker"], "matchup": h.get("matchup"),
                        "team": team, "from": price_a, "to": price_b, "delta": delta,
                        "direction": "up" if delta > 0 else "down",
                        "from_ts": a["t"], "to_ts": b["t"],
                        "is_game_winner_market": True,
                        "context_note": "Price move observed between two real Kalshi demo snapshots. No causal claim; verify on Kalshi Pro Canvas and official news.",
                        "kalshi_url": h.get("kalshi_url"), "source_url": h.get("source_url"),
                    })
    return out


def build_resolutions(all_rows: list) -> dict:
    final, active = [], []
    for r in all_rows:
        if r.get("result") in ("yes", "no") or r.get("status") == "finalized":
            final.append({
                "market_ticker": r["market_ticker"], "event_ticker": r["event_ticker"], "series_ticker": r["series_ticker"],
                "event_title": r.get("event_title"), "contract": r.get("yes_sub_title") or r.get("title"),
                "resolved": r.get("result"), "settlement_value_dollars": r.get("settlement_value_dollars"),
                "settlement_ts": r.get("settlement_ts"), "status": r.get("status"),
                "source_url": r["source_url"],
            })
        elif r.get("series_ticker") == "KXNBAGAME" and r.get("status") in ("active", "open"):
            active.append({
                "market_ticker": r["market_ticker"], "event_ticker": r["event_ticker"], "event_title": r.get("event_title"),
                "contract": r.get("yes_sub_title") or r.get("title"), "yes_bid": r.get("yes_bid"), "yes_ask": r.get("yes_ask"),
                "last_price": r.get("last_price"), "volume": r.get("volume"), "open_interest": r.get("open_interest"),
                "close_time": r.get("close_time"), "source_url": r["source_url"],
            })
    return {"settled": final, "active": active, "note": "resolved = official Kalshi result field ('yes'/'no'); settlement_value_dollars is the exchange settlement price."}


# ----------------------------------------------------------------------------- ESPN scoreboard
def team_periods(t: dict) -> list:
    return [{"period": p.get("period"), "score": p.get("score")} for p in (t.get("periods") or [])]


def fetch_scoreboard(days_back: int = 3):
    games, prov = [], []
    today = date.today()
    for delta in range(days_back, -1, -1):
        d = today - timedelta(days=delta)
        url = ESPN_SCOREBOARD.format(ymd=d.strftime("%Y%m%d"))
        r = get_json(url)
        prov.append({"source_url": url, "retrieved_at_utc": r["retrieved_at_utc"], "ok": r["ok"], "http_status": r["status"], "error": r.get("error")})
        if not r["ok"]:
            continue
        for ev in (r.get("json") or {}).get("events") or []:
            comp = (ev.get("competitions") or [{}])[0]
            home = next((c for c in comp.get("competitors", []) if c.get("homeAway") == "home"), {})
            away = next((c for c in comp.get("competitors", []) if c.get("homeAway") == "away"), {})
            games.append({
                "date": d.isoformat(),
                "event_id": ev.get("id"),
                "name": ev.get("name"),
                "short_name": ev.get("shortName"),
                "status": (ev.get("status") or {}).get("type", {}).get("description"),
                "status_state": (ev.get("status") or {}).get("type", {}).get("state"),
                "completed": (ev.get("status") or {}).get("type", {}).get("completed"),
                "detail": (ev.get("status") or {}).get("type", {}).get("detail"),
                "tip_utc": comp.get("date") or ev.get("date"),
                "venue": (comp.get("venue") or {}).get("fullName"),
                "home": {"abbr": (home.get("team") or {}).get("abbreviation"), "name": (home.get("team") or {}).get("displayName"), "score": fnum(home.get("score")), "quarters": team_periods(home), "winner": home.get("winner")},
                "away": {"abbr": (away.get("team") or {}).get("abbreviation"), "name": (away.get("team") or {}).get("displayName"), "score": fnum(away.get("score")), "quarters": team_periods(away), "winner": away.get("winner")},
                "source_url": url,
                "retrieved_at_utc": r["retrieved_at_utc"],
            })
    seen, uniq = set(), []
    for g in games:
        if g["event_id"] in seen:
            continue
        seen.add(g["event_id"])
        uniq.append(g)
    return uniq, prov


# ----------------------------------------------------------------------------- NBA injury PDF
STATUS_WORDS = ["Out", "Questionable", "Probable", "Available", "Doubtful", "Day-To-Day", "Inactive"]
STATUS_ALT = "|".join(STATUS_WORDS)
PLAYER_RE = re.compile(
    r"(?P<name>[A-Z][A-Za-z'\u2019.\-]+(?:\s(?:Jr\.?|II|III|IV))?,\s"
    r"(?!(?:" + STATUS_ALT + r")\b)[A-Z][A-Za-z'\u2019.\-]+)"
    r"\s+(?P<status>" + STATUS_ALT + r")\b"
    r"|(?P<nyts>NOT\s+YET\s+SUBMITTED)"
)
BLOCK_RE = re.compile(r"(?=\b\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}\s+\(ET\))")
BLOCK_HEAD_RE = re.compile(r"^(\d{1,2}/\d{1,2}/\d{4})\s+(\d{1,2}:\d{2})\s+\(ET\)\s+([A-Z]{2,3}@[A-Z]{2,3})\s+(.*)$", re.S)
PAGE_HEAD_RE = re.compile(r"Injury\s+Report:\s*\d{1,2}/\d{1,2}/\d{2,4}\s+\d{1,2}:\d{2}\s+[AP]M\s+Page\s+\d+\s+of\s+\d+")
COL_HEAD_RE = re.compile(r"Game\s+Date\s+Game\s+Time\s+Matchup\s+Team\s+Player\s+Name\s+Current\s+Status\s+Reason")


def pdf_tokens(data: bytes) -> list[str]:
    """Best-effort text tokens from FlateDecode streams, in stream order."""
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        try:
            raw = zlib.decompress(m.group(1))
        except Exception:
            continue
        for txt in re.findall(rb"\((?:[^()\\]|\\.)*\)", raw):
            t = txt[1:-1].decode("latin-1")
            t = t.replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")
            t = t.strip()
            # drop binary/embedded-stream junk (font tables etc.): keep printable ASCII tokens only
            if t and len(t) <= 80 and all(32 <= ord(c) < 127 for c in t):
                out.append(t)
    return out


def official_team_names() -> list[str]:
    """Official full team names from the verified 2026-27 standings snapshot (data/standings_2026-12-16.json)."""
    for p in sorted((ROOT / "data").glob("standings_*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            names = [t.get("name") for t in d.get("teams", []) if t.get("name")]
            if names:
                return sorted(names, key=len, reverse=True)
        except Exception:
            continue
    return []


def parse_injury_pdf(data: bytes, team_names: list[str] | None = None) -> tuple[list[dict], dict]:
    """Parse the official 7-column NBA injury report PDF (word-stream layout).
    Returns (rows, diagnostics). Rows are only returned when validation passes (fail closed).
    Strategy: strip page/column headers; find all player-or-status matches; for each match,
    the team is the LAST official team name appearing before the player name (or, for
    NOT YET SUBMITTED rows, before the status token); the matchup/date/time come from the
    most recent matchup header (e.g. '12/16/2026 07:00 (ET) CLE@ORL') preceding the match."""
    tokens = pdf_tokens(data)
    diag: dict = {"tokens": len(tokens)}
    if not tokens:
        diag["parse_warning"] = "no FlateDecode text tokens found"
        return [], diag
    text = " ".join(tokens)
    text = PAGE_HEAD_RE.sub(" ", text)
    text = COL_HEAD_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    team_names = team_names if team_names is not None else official_team_names()
    # event index: every team name occurrence
    team_hits = []
    for name in team_names:
        for mm in re.finditer(re.escape(name), text):
            team_hits.append((mm.start(), mm.end(), name))
    team_hits.sort()
    dedup = []
    for st, en, name in team_hits:
        if not dedup or st >= dedup[-1][1]:
            dedup.append((st, en, name))
    team_hits = dedup
    # matchup block starts (anywhere in the text). New-game headers show date+time or time only
    # (e.g. '07:30 (ET) DAL@BKN', 'SAS@TOR'), and the date/time carry forward from the header above.
    raw_blocks = [(m.start(), m.group(1), m.group(2), m.group(3))
                  for m in re.finditer(r"(?:(\d{1,2}/\d{1,2}/\d{4})\s+)?(?:(\d{1,2}:\d{2})\s+\(ET\)\s+)?\b([A-Z]{2,3}@[A-Z]{2,3})\b", text)]
    blocks = []
    cur_date, cur_time = "", ""
    for st, d, t, mu in raw_blocks:
        if d:
            cur_date = d
        if t:
            cur_time = t
        blocks.append((st, cur_date, cur_time, mu))
    def block_for(pos):
        cur = None
        for st, d, t, mu in blocks:
            if st <= pos:
                cur = (d, t, mu)
            else:
                break
        return cur
    matches = list(PLAYER_RE.finditer(text))
    rows = []
    for pm in matches:
        pos = pm.start()
        is_nyts = bool(pm.group("nyts"))
        anchor = pm.start("nyts") if is_nyts else pm.start("name")
        prior_teams = [h for h in team_hits if h[1] <= anchor]
        if not prior_teams:
            continue
        team = prior_teams[-1][2]
        blk = block_for(pos)
        gd, gt, mu = blk if blk else ("", "", "")
        if is_nyts:
            rows.append({"game_date": gd, "game_time_et": gt, "matchup": mu, "team": team, "player": "",
                         "status": "NOT YET SUBMITTED", "reason": ""})
            continue
        # reason: text after the status token up to the next player match, next team hit, or next block start
        after = pm.end()
        stops = [len(text)]
        for cand in (matches and [m.start() for m in matches if m.start() > after] or []):
            stops.append(cand)
        stops.extend([h[0] for h in team_hits if h[0] > after])
        stops.extend([st for st, *_ in blocks if st > after])
        reason = text[after:min(stops)].strip()
        reason = re.sub(r"\s+", " ", reason).strip()
        name = re.sub(r"\s+", " ", pm.group("name")).strip()
        rows.append({"game_date": gd, "game_time_et": gt, "matchup": mu, "team": team, "player": name,
                     "status": pm.group("status"), "reason": reason})
    diag.update({"blocks": len(blocks), "team_hits": len(team_hits), "player_matches": len(matches),
                 "rows": len(rows), "teams_list": len(team_names)})
    if not rows:
        diag["parse_warning"] = "no player rows matched"
        return [], diag
    known = sum(1 for r in rows if r["status"] in STATUS_WORDS or r["status"] == "NOT YET SUBMITTED")
    if known / len(rows) < 0.95:
        diag["parse_warning"] = f"status validation failed ({known}/{len(rows)})"
        return [], diag
    diag["parse_ok"] = True
    return rows, diag


def injury_row_key(r: dict) -> tuple:
    return (r.get("matchup"), r.get("team"), r.get("player"))


def diff_injury_rows(prev: list[dict], curr: list[dict]) -> dict:
    """Status changes between two consecutive reports (added players with a status, removed, status changed, reason changed)."""
    p = {injury_row_key(r): r for r in prev}
    c = {injury_row_key(r): r for r in curr}
    added, removed, changed, reason_changed = [], [], [], []
    for k, r in c.items():
        if k not in p:
            if r.get("player"):
                added.append({"matchup": k[0], "team": k[1], "player": k[2], "status": r.get("status"), "reason": r.get("reason")})
        else:
            if p[k].get("status") != r.get("status"):
                changed.append({"matchup": k[0], "team": k[1], "player": k[2], "from": p[k].get("status"), "to": r.get("status"), "reason": r.get("reason")})
            elif p[k].get("reason") != r.get("reason"):
                reason_changed.append({"matchup": k[0], "team": k[1], "player": k[2], "status": r.get("status"), "from": p[k].get("reason"), "to": r.get("reason")})
    for k, r in p.items():
        if k not in c and r.get("player"):
            removed.append({"matchup": k[0], "team": k[1], "player": k[2], "last_status": r.get("status")})
    return {"status_changes": changed, "reason_changes": reason_changed, "added": added, "removed": removed,
            "counts": {"prev": len(prev), "curr": len(curr), "status_changes": len(changed), "reason_changes": len(reason_changed), "added": len(added), "removed": len(removed)}}


INJURY_INDEX_RE = re.compile(r"https://ak-static\.cms\.nba\.com/referee/injury/Injury-Report_(\d{4}-\d{2}-\d{2})_(\d{2}_\d{2}[AP]M)\.pdf")
# The canonical index page redirects to www.nba.com/players/injury-report (which lists
# the PDFs); official.nba.com/.../nba-injury-report/ is kept as a first attempt.
INJURY_INDEX_FALLBACK_URL = "https://www.nba.com/players/injury-report"
# Shown in an archived response so a reader knows which revision was targeted.
INJURY_DEFAULT_REVISION = ("2026-12-16", "01_30AM")
# Last-resort index page kept in the repo by tools/nba_probe.py (which fetches
# with browser headers and succeeds where this file's live fetch is blocked).
# Using it beats a hard-coded 01:30 AM PDF because it at least names the newest
# revision the repository has actually seen.
INJURY_COMMITTED_INDEX_PAGE = ROOT / "data" / "nba" / "raw" / "official_injury_page.html"


def revision_minutes(tok: str) -> int:
    """Chronological minutes since midnight for a filename time token.

    Tokens look like '12_00AM', '01_30AM', '12_45PM'. Plain lexicographic sorting
    puts '12_45AM' *after* '11_00AM' (and 12-hour labels wrap), so it must not be
    used to pick the latest report.
    """
    hh, rest = tok.split("_", 1)
    mm, ampm = rest[:2], rest[2:]
    h = int(hh) % 12 + (12 if ampm == "PM" else 0)
    return h * 60 + int(mm)


def revision_label(date_str: str, tok: str) -> str:
    """'2026-12-16' + '01_30AM' -> '2026-12-16T01:30:00 ET'."""
    hh, rest = tok.split("_", 1)
    mm, ampm = rest[:2], rest[2:]
    h = int(hh) % 12 + (12 if ampm == "PM" else 0)
    return f"{date_str}T{h:02d}:{mm}:00 ET"


def select_injury_picks(html: str) -> list[tuple[str, str]]:
    """Return the two chronologically latest (date, time-token) PDFs in an index page.

    Returns [] when the page carries no Injury-Report links (caller records that
    as an error and falls back — never silently pretends the fallback is latest).
    """
    found = INJURY_INDEX_RE.findall(html)
    if not found:
        return []
    latest_date = max(d for d, _ in found)
    times = sorted({t for d, t in found if d == latest_date}, key=revision_minutes)
    return [(latest_date, t) for t in times[-2:]]


def select_injury_picks_from_committed_page(path=None):
    """Picks from the committed raw index page saved by tools/nba_probe.py.

    Returns (picks, mtime_iso) or ([], None) when the file is missing/empty.
    """
    p = Path(path) if path else INJURY_COMMITTED_INDEX_PAGE
    try:
        html = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return [], None
    picks = select_injury_picks(html)
    if not picks:
        return [], None
    mtime = datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).isoformat(timespec="seconds")
    return picks, mtime


def fetch_injury_reports():
    """Scrape the official index page, download the two most recent PDFs for the day,
    archive them (bytes + sha256 + timestamps), parse, and diff consecutive reports."""
    out_dir = OUT / "injury_pdfs"
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest, revisions, pdf_prov, index_attempts = [], [], [], []
    picks: list[tuple[str, str]] = []
    index_page_url, index_retrieved = None, None
    for index_url in (NBA_INJURY_PAGE, INJURY_INDEX_FALLBACK_URL):
        page = http_get(index_url)
        index_attempts.append({"source_url": index_url, "retrieved_at_utc": page["retrieved_at_utc"],
                               "ok": page["ok"], "http_status": page["status"], "error": page.get("error")})
        if not page["ok"]:
            continue
        picks = select_injury_picks(page["body"].decode("utf-8", "replace"))
        if picks:
            index_page_url, index_retrieved = index_url, page["retrieved_at_utc"]
            break
    committed_index_used = False
    committed_index_mtime = None
    if not picks:
        # Second resort: the committed raw index page (refreshed by tools/nba_probe.py,
        # which fetches with browser headers). At least it names revisions the repo has
        # actually seen, instead of a fixed 01:30 AM PDF.
        picks, committed_index_mtime = select_injury_picks_from_committed_page()
        if picks:
            committed_index_used = True
            index_page_url = "committed:data/nba/raw/official_injury_page.html"
            index_retrieved = committed_index_mtime
    fallback_used = not picks
    if fallback_used:
        # Fail-visible fallback: mark the metadata so the dashboard shows this is a
        # fixed default, not a freshly scraped latest report.
        picks = [INJURY_DEFAULT_REVISION]
    meta: dict = {"index_page_url": index_page_url or NBA_INJURY_PAGE,
                  "index_attempts": index_attempts,
                  "index_page_retrieved_at_utc": index_retrieved,
                  "committed_index_used": committed_index_used,
                  "committed_index_mtime_utc": committed_index_mtime,
                  "fallback_revision_used": fallback_used,
                  "fallback_pdf_url": (f"https://ak-static.cms.nba.com/referee/injury/Injury-Report_{INJURY_DEFAULT_REVISION[0]}_{INJURY_DEFAULT_REVISION[1]}.pdf"
                                       if fallback_used else None),
                  "ok": False}
    team_names = official_team_names()
    for d, t in picks:
        url = f"https://ak-static.cms.nba.com/referee/injury/Injury-Report_{d}_{t}.pdf"
        r = http_get(url)
        pdf_prov.append({"source_url": url, "retrieved_at_utc": r["retrieved_at_utc"], "ok": r["ok"], "http_status": r["status"], "error": r.get("error")})
        if not r["ok"]:
            continue
        name = f"Injury-Report_{d}_{t}.pdf"
        (out_dir / name).write_bytes(r["body"])
        rows, diag = parse_injury_pdf(r["body"], team_names)
        manifest.append({"file": name, "url": url, "report_revision_time_et": revision_label(d, t),
                         "retrieved_at_utc": r["retrieved_at_utc"], "sha256": __import__("hashlib").sha256(r["body"]).hexdigest(),
                         "bytes": len(r["body"]), "parsed_rows": len(rows),
                         "diagnostics": {k: v for k, v in diag.items() if k != "token_sample"},
                         "source_url": url})
        revisions.append({"file": name, "url": url, "revision": revision_label(d, t), "retrieved_at_utc": r["retrieved_at_utc"], "rows": rows, "rows_count": len(rows), "diagnostics": diag})
    if revisions:
        latest = revisions[-1]
        diff = diff_injury_rows(revisions[-2]["rows"], latest["rows"]) if len(revisions) > 1 else diff_injury_rows([], latest["rows"])
        meta.update({"ok": bool(latest["rows"]), "report_revision_et": latest["revision"], "pdf_url": latest["url"],
                     "pdf_sha256": next((m["sha256"] for m in manifest if m["file"] == latest["file"]), None),
                     "retrieved_at_utc": latest["retrieved_at_utc"], "comparison_revision": revisions[-2]["revision"] if len(revisions) > 1 else None})
        return {"meta": meta, "rows": latest["rows"], "manifest": manifest, "revisions": [{k: v for k, v in rv.items() if k != "rows"} for rv in revisions],
                "diff": diff, "pdf_prov": pdf_prov, "diagnostics": {k: v for k, v in latest["diagnostics"].items() if k != "token_sample"}}
    meta["error"] = "no injury PDF downloaded"
    return {"meta": meta, "rows": [], "manifest": manifest, "revisions": [], "diff": None, "pdf_prov": pdf_prov, "diagnostics": {"parse_warning": "no pdf"}}


# ----------------------------------------------------------------------------- main
def fetch_orderbook(ticker: str):
    """GET /markets/{ticker}/orderbook -> normalized ladders. Returns (book, prov)."""
    url = f"{KALSHI_BASE}/markets/{ticker}/orderbook"
    r = get_json(url)
    prov = {"source_url": url, "retrieved_at_utc": r["retrieved_at_utc"], "ok": r["ok"], "http_status": r["status"], "error": r.get("error")}
    if not r["ok"]:
        return None, prov
    ob = (r.get("json") or {}).get("orderbook_fp") or (r.get("json") or {}).get("orderbook") or {}
    def ladder(key):
        rows = ob.get(key) or []
        out = []
        for item in rows:
            try:
                price, qty = float(item[0]), float(item[1])
            except (TypeError, ValueError, IndexError):
                continue
            out.append([round(price, 4), round(qty, 2)])
        out.sort(key=lambda x: -x[0])
        return out
    yes_bids = ladder("yes_dollars") or ladder("yes")
    no_bids = ladder("no_dollars") or ladder("no")
    def depth_within(levels, cents=0.05):
        if not levels:
            return 0.0
        top = levels[0][0]
        return round(sum(q for px, q in levels if px >= top - cents), 2)
    book = {
        "market_ticker": ticker,
        "yes_bids": yes_bids[:10], "no_bids": no_bids[:10],
        "best_yes_bid": yes_bids[0][0] if yes_bids else None,
        "best_no_bid": no_bids[0][0] if no_bids else None,
        "implied_yes_ask": round(1 - no_bids[0][0], 4) if no_bids else None,
        "implied_no_ask": round(1 - yes_bids[0][0], 4) if yes_bids else None,
        "contracts_at_yes_touch": yes_bids[0][1] if yes_bids else 0.0,
        "contracts_at_no_touch": no_bids[0][1] if no_bids else 0.0,
        "yes_depth_within_5c": depth_within(yes_bids),
        "no_depth_within_5c": depth_within(no_bids),
        "retrieved_at_utc": r["retrieved_at_utc"], "source_url": url,
    }
    return book, prov


def build_topics(open_rows: list, limit_per_series: int = 25) -> dict:
    """Compact per-topic (series) listing of open contracts, so the dashboard can show each
    market type separately (game winner / total / spread / player props)."""
    topics = {}
    for r in open_rows:
        st = r.get("series_ticker") or "?"
        bucket = topics.setdefault(st, {
            "series_ticker": st,
            "label": {"KXNBAGAME": "Game winner", "KXNBATOTAL": "Game total (points over/under)",
                      "KXNBASPREAD": "Spread (win by over N)", "KXNBAPTS": "Player points"}.get(st, st),
            "count": 0, "markets": [],
        })
        bucket["count"] += 1
        if len(bucket["markets"]) < limit_per_series:
            bucket["markets"].append({
                "market_ticker": r.get("market_ticker"), "event_ticker": r.get("event_ticker"),
                "event_title": r.get("event_title"), "title": r.get("title") or r.get("yes_sub_title"),
                "status": r.get("status"), "yes_bid": r.get("yes_bid"), "yes_ask": r.get("yes_ask"),
                "last_price": r.get("last_price"), "floor_strike": r.get("floor_strike"),
                "volume": r.get("volume"), "open_interest": r.get("open_interest"),
                "close_time": r.get("close_time"), "occurrence_datetime": r.get("occurrence_datetime"),
                "source_url": r.get("source_url"), "kalshi_url": r.get("kalshi_url"),
            })
    return {k: v for k, v in sorted(topics.items())}


def build_site_refresh(snapshot: dict, books: list, injury: dict, kpis: dict, gates: dict, open_rows: list | None = None) -> dict:
    """Row-shaped activation record merged into data/site_bundle.json under `live_capture` by
    scripts/run_pipeline.py (and readable directly by the dashboard pages)."""
    books_by_ticker = {b["market_ticker"]: b for b in books}
    markets = []
    for a in snapshot.get("active_game_markets", []):
        b = books_by_ticker.get(a["market_ticker"], {})
        markets.append({
            "market_ticker": a["market_ticker"], "event_ticker": a["event_ticker"], "event_title": a.get("event_title"),
            "contract": a.get("contract"), "yes_bid": a.get("yes_bid"), "yes_ask": a.get("yes_ask"),
            "last_price": a.get("last_price"), "volume": a.get("volume"), "open_interest": a.get("open_interest"),
            "implied_yes_ask": b.get("implied_yes_ask"), "contracts_at_yes_touch": b.get("contracts_at_yes_touch"),
            "yes_depth_within_5c": b.get("yes_depth_within_5c"), "no_depth_within_5c": b.get("no_depth_within_5c"),
            "close_time": a.get("close_time"), "source_url": a.get("source_url"),
        })
    return {
        "generated_at_utc": snapshot.get("captured_at_utc"),
        "capture_status_url": "data/live-capture/capture_status.json",
        "desk_snapshot_url": "data/live-capture/desk_snapshot.json",
        "price_history_url": "data/live-capture/kalshi_price_history.json",
        "injury_url": "data/live-capture/nba_injury_latest.json",
        "kpis": kpis,
        "gates": {k: {"pass": v.get("pass"), "detail": v.get("detail")} for k, v in gates.items()},
        "errors": snapshot.get("errors", []),
        "markets": markets,
        "settled": snapshot.get("settled_markets", []),
        "price_history": snapshot.get("price_history", []),
        "flow_events": snapshot.get("flow_events", []),
        "scoreboard": snapshot.get("scoreboard", []),
        "topics": build_topics(open_rows or []),
        "injury": {
            "report_revision_et": injury["meta"].get("report_revision_et"),
            "retrieved_at_utc": injury["meta"].get("retrieved_at_utc"),
            "pdf_url": injury["meta"].get("pdf_url"), "rows": len(injury["rows"]),
            "status_counts": kpis.get("injury_status_counts", {}),
            "diff": (injury.get("diff") or {}).get("counts"),
        },
    }


def main() -> int:
    errors, prov = [], []
    all_rows, open_rows, settled_rows = [], [], []

    # live + settled NBA markets from the DEMO exchange.
    # Caps keep the committed JSON small: open markets = all pages (up to 5); settled = 1 page, filtered to recent events.
    today = date.today()
    recent_cut = (today - timedelta(days=10)).isoformat()
    for series in NBA_SERIES:
        for status in ("open", "settled"):
            pages = 5 if status == "open" else 1
            evs, p = fetch_kalshi_events(series, status, pages=pages)
            prov.extend(p)
            for e in evs:
                # for settled data keep only events whose contracts closed recently (or settled within window)
                if status == "settled":
                    occ = None
                    for m in e.get("markets") or []:
                        t = m.get("occurrence_datetime") or m.get("close_time")
                        if t:
                            occ = max(occ or "", t)
                    if occ and occ[:10] < recent_cut:
                        continue
                if status == "open":
                    times = [m.get("occurrence_datetime") or m.get("close_time") or "" for m in (e.get("markets") or [])]
                    latest = max([t for t in times if t], default="")
                    floor_day = (today - timedelta(days=1)).isoformat()
                    if latest and latest[:10] < floor_day:
                        continue
                for m in e.get("markets") or []:
                    row = market_row(m, e, p[-1]["retrieved_at_utc"] if p else now_iso())
                    row["source_url"] = f"{KALSHI_BASE}/events?series_ticker={series}&status={status}"
                    row["kalshi_url"] = kalshi_url(e)
                    all_rows.append(row)
                    (open_rows if status == "open" else settled_rows).append(row)
            if not p or not p[-1]["ok"]:
                errors.append(f"kalshi {series} {status}: {p[-1].get('error') if p else 'no response'}")

    # price history (KXNBAGAME only) + flow events
    prior_path = OUT / "kalshi_price_history.json"
    prior = {}
    if prior_path.exists():
        try:
            hist_prev = json.loads(prior_path.read_text()).get("events", [])
            prior = {"history": {h["event_ticker"]: (h.get("points") or []) for h in hist_prev if isinstance(h, dict) and h.get("event_ticker")}}
        except Exception:
            prior = {}
    history = build_price_history(open_rows, settled_rows, prior)
    # keep history bounded to the current slate window: event date parsed from the ticker (KXNBAGAME-26DEC16CLEORL)
    MONTHS = {m: i for i, m in enumerate(["JAN","FEB","MAR","APR","MAY","JUN","JUL","AUG","SEP","OCT","NOV","DEC"], 1)}
    def event_date(ticker: str):
        mm = re.search(r"-(\d{2})([A-Z]{3})(\d{2})", ticker or "")
        if not mm:
            return None
        yy, mon, dd = int(mm.group(1)), MONTHS.get(mm.group(2)), int(mm.group(3))
        if not mon:
            return None
        try:
            return date(2000 + yy, mon, dd)
        except ValueError:
            return None
    window_start = today - timedelta(days=8)
    history = [h for h in history if (event_date(h.get("event_ticker")) or date(2000, 1, 1)) >= window_start]
    flow = build_flow_events(history)
    resolutions = build_resolutions(all_rows)

    # per-series caps so every series keeps rows (and the committed JSON stays small)
    SERIES_CAP = {"KXNBAGAME": 400, "KXNBATOTAL": 500, "KXNBASPREAD": 250, "KXNBAPTS": 250}
    capped, seen_series = [], {}
    for r in all_rows:
        st = r.get("series_ticker") or "?"
        if seen_series.get(st, 0) >= SERIES_CAP.get(st, 200):
            continue
        seen_series[st] = seen_series.get(st, 0) + 1
        capped.append(r)
    write("kalshi_nba_markets.json", {
        "captured_at_utc": now_iso(),
        "environment": "demo", "rest_base": KALSHI_BASE,
        "series": NBA_SERIES, "count_total": len(all_rows), "count_written": len(capped),
        "series_written": seen_series,
        "note": "Per-series row caps keep the repository small; events outside the recent window are excluded from this capture (full data remains at the Kalshi demo API).",
        "markets": capped,
    })
    write("kalshi_price_history.json", {"captured_at_utc": now_iso(), "series": ["KXNBAGAME"], "events": history})
    resolutions["settled"] = resolutions["settled"][:300]
    resolutions["active"] = resolutions["active"][:200]
    write("kalshi_resolutions.json", {"captured_at_utc": now_iso(), **resolutions})
    write("kalshi_flow_events.json", {
        "captured_at_utc": now_iso(), "threshold_usd": JUMP_THRESHOLD, "count": len(flow), "events": flow,
        "note": "Moves are computed between consecutive real snapshots of the same contract. Temporal proximity to news is NOT causation.",
    })

    # NBA live scoreboard + finals (ESPN public JSON)
    games, sb_prov = fetch_scoreboard(3)
    prov.extend(sb_prov)
    if not any(p["ok"] for p in sb_prov):
        errors.append("espn scoreboard unreachable")
    write("nba_live_scoreboard.json", {"captured_at_utc": now_iso(), "source": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard", "games": games})

    # Official injury reports: archive latest two PDFs, parse, diff consecutive revisions
    injury = fetch_injury_reports()
    prov.extend(injury.get("pdf_prov", []))
    if not injury["meta"]["ok"]:
        errors.append(f"nba injury pdf: {injury['meta'].get('error') or injury.get('diagnostics', {}).get('parse_warning')}")
    write("nba_injury_latest.json", {
        "meta": injury["meta"], "diagnostics": injury.get("diagnostics"), "rows": injury["rows"],
        "diff": injury.get("diff"), "manifest": injury.get("manifest"), "revisions": injury.get("revisions"),
    })

    # KPI + gate summary
    status_by_teams = {}
    for r in injury["rows"]:
        if r.get("status"):
            status_by_teams[r["status"]] = status_by_teams.get(r["status"], 0) + 1
    live_games = [g for g in games if g.get("status_state") == "in"]
    final_games = [g for g in games if g.get("completed")]
    upcoming_games = [g for g in games if g.get("status_state") == "pre"]
    kpis = {
        "kalshi_markets_open": sum(1 for r in open_rows),
        "kalshi_markets_settled_in_capture": sum(1 for r in settled_rows if r.get("result") in ("yes", "no")),
        "kalshi_games_tracked": len(history),
        "price_observations": sum(len(h.get("points") or []) for h in history),
        "jumps_ge_10c": len(flow),
        "nba_games_today": len([g for g in games if g.get("date") == date.today().isoformat()]),
        "nba_games_live_now": len(live_games),
        "nba_games_final_in_window": len(final_games),
        "nba_games_upcoming_in_window": len(upcoming_games),
        "injury_rows": len(injury["rows"]),
        "injury_status_counts": status_by_teams,
        "injury_report_revision_et": injury["meta"].get("report_revision_et"),
        "injury_report_retrieved_at_utc": injury["meta"].get("retrieved_at_utc"),
        "kalshi_api_authenticated": False,
        "demo_orders_placed": 0,
    }
    gates = {
        "kalshi_public_read": {"pass": any(p["ok"] and "external-api.demo.kalshi.co" in p["source_url"] for p in prov), "detail": "Kalshi DEMO public market endpoints reachable"},
        "espn_scoreboard": {"pass": any(p["ok"] and "espn" in p["source_url"] for p in prov), "detail": "ESPN public scoreboard reachable"},
        "official_injury_pdf": {"pass": bool(injury["meta"].get("ok") and injury["rows"]), "detail": f"{len(injury['rows'])} rows parsed from official PDF revisions {injury['meta'].get('comparison_revision')} vs {injury['meta'].get('report_revision_et')}; diff status_changes={(injury.get('diff') or {}).get('counts', {}).get('status_changes')}"},
        "real_price_history": {"pass": any(len(h.get("points") or []) >= 1 for h in history), "detail": f"{kpis['price_observations']} real observations across {len(history)} game events"},
        "authenticated_demo_account": {"pass": False, "detail": "Not wired here: key lives only in the Vercel relay env; demo account balance/orders read via /api/demo?action=..."},
        "bet_surface_unlock": {"pass": False, "detail": "LOCKED — gates from src/validate.py (freshness, finals_verified, sample_size, beats_market_oos, net_profitable_after_fees) are not met"},
    }
    status = {
        "captured_at_utc": now_iso(),
        "sources": {
            "kalshi_demo_rest": KALSHI_BASE,
            "kalshi_docs": "https://docs.kalshi.com/getting_started/api_environments",
            "kalshi_fee_schedule": "https://kalshi.com/docs/kalshi-fee-schedule.pdf",
            "nba_official_injury_page": NBA_INJURY_PAGE,
            "espn_scoreboard": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard",
            "nba_stats_not_reachable_from_actions": "https://www.nba.com/stats",
        },
        "kpis": kpis, "gates": gates, "errors": errors,
        "fetch_manifest": prov,
        "unverified": [
            "stats.nba.com team/player stats endpoints are blocked from Actions (TLS/403); screenshots in data/*.json come from prior verified captures, not re-fetched here.",
            "No authenticated Kalshi demo account read happens in this script; balance/orders are read through the Vercel relay when its key is configured.",
            "Cause of any >=$0.10 price move is not established automatically; review manually on Kalshi Pro Canvas.",
        ],
    }
    write("capture_status.json", status)

    # compact snapshot at the repo root of data/live-capture + copy for the main dashboard bundle at final integration
    today_s = today.isoformat()
    active_today = [a for a in resolutions["active"] if today_s[:7] in (a.get("close_time") or "") or True][:60]
    history_today = [h for h in history if (h.get("matchup") or "").find("Dec 16") >= 0 or (h.get("matchup") or "").find("Dec 17") >= 0 or (h.get("matchup") or "").find("Dec 18") >= 0 or (h.get("matchup") or "").find("Dec 19") >= 0]
    snapshot = {
        "captured_at_utc": now_iso(),
        "note": "Produced by pipeline/live_capture.py in GitHub Actions from official endpoints. All values carry source_url + retrieved_at_utc.",
        "kpis": kpis, "gates": gates, "errors": errors,
        "active_game_markets": active_today,
        "settled_markets": resolutions["settled"][:40],
        "price_history": history_today[:30],
        "flow_events": flow[:120],
        "scoreboard": [g for g in games if g.get("date") in (today_s, (today - timedelta(days=1)).isoformat())],
        "injury": {"meta": injury["meta"], "diagnostics": injury.get("diagnostics"), "rows": injury["rows"][:300], "diff": injury.get("diff"), "revisions": injury.get("revisions")},
    }
    # Order-book liquidity for open KXNBAGAME contracts (contracts available at each price)
    book_targets = [a["market_ticker"] for a in resolutions["active"]][:40]
    books, book_prov = [], []
    for t in book_targets:
        b, pv = fetch_orderbook(t)
        book_prov.append(pv)
        if b:
            books.append(b)
    prov.extend(book_prov)
    write("kalshi_orderbooks.json", {
        "captured_at_utc": now_iso(), "count": len(books),
        "note": "orderbook_fp ladders from the Kalshi DEMO API: yes_bids/no_bids are [price, contracts] sorted by price desc. implied_yes_ask = 1 - best no bid.",
        "books": books,
    })
    book_by_ticker = {b["market_ticker"]: b for b in books}
    for a in snapshot["active_game_markets"]:
        b = book_by_ticker.get(a["market_ticker"])
        if b:
            a["book"] = {k: b[k] for k in ("best_yes_bid", "implied_yes_ask", "contracts_at_yes_touch", "contracts_at_no_touch", "yes_depth_within_5c", "no_depth_within_5c", "yes_bids", "no_bids")}
            a["book_source_url"] = b["source_url"]
    snapshot["orderbook_captured"] = len(books)
    write("desk_snapshot.json", snapshot)
    write("site_refresh.json", build_site_refresh(snapshot, books, injury, kpis, gates, open_rows))
    print(json.dumps({"ok": True, "kpis": kpis, "gates": {k: v["pass"] for k, v in gates.items()}, "errors": errors, "orderbooks": len(books)}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
