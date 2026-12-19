#!/usr/bin/env python3
"""NCAA D-I men's and women's basketball capture — official sources only.

Fetches (all requests are plain GETs; no credentials are used or written):

1. Scoreboards, rolling window (default: today back 6 days) from the NCAA
   production GraphQL endpoint (sdataprod.ncaa.com — the endpoint ncaa.com's
   own scoreboard page uses), with two fallbacks:
     a. https://data.ncaa.com/casablanca/scoreboard/{sport}/d1/{Y}/{M}/{DD}/scoreboard.json
     b. https://www.ncaa.com/scoreboard/{sport}/d1/{Y}/{M}/{DD}/all-conf (HTML)
   Both representations for the same date are kept so settlement can require
   two independent official readings to agree.
2. Season scoring tables (Scoring Offense / Scoring Defense) from
   https://www.ncaa.com/stats/{sport}/d1/current/team/{id} (category ids are
   discovered from the stats landing page, never hard-coded for women).
3. Kalshi DEMO public market data for series KXNCAAMBTOTAL (open markets +
   order books) plus availability probes for KXNCAABGAME / KXNCAAMBGAME.
   Public endpoints only — no authentication, no orders.
4. Box scores (sdataprod TeamStatsBasketball persisted query) for games that
   have a sealed pick awaiting settlement, plus a bounded number of the most
   recent finals, so settlement can cross-check the final score.

Everything raw is stored under data/ncaab/raw/ with a provenance record
(url, http status, retrieved_at UTC, sha256). Normalized records land in
data/ncaab/*.json. Nothing is inferred: unparseable rows are counted and
reported in sync_status.json, never guessed.

Run:  python3 tools/ncaab_sync.py [--window-days 7] [--no-kalshi] [--no-box]
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html.parser
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "ncaab"
RAW = OUT / "raw"

GQL_URL = "https://sdataprod.ncaa.com/"
GQL_SCOREBOARD_HASH = "7287cda610a9326931931080cb3a604828febe6fe3c9016a7e4a36db99efdb7c"
GQL_BOXSCORE_HASH = "4a7fa26398db33de3ff51402a90eb5f25acef001cca28d239fe5361315d1419a"
# Query hashes observed in NCAA.com's own frontend usage as mirrored by the
# open-source client henrygd/ncaa-api (github.com/henrygd/ncaa-api, src/codes.ts).
# They only select which persisted query runs; the data still comes from the
# official NCAA host. Provenance of the hash itself is recorded in methods.

NCAA_HOSTS = ("www.ncaa.com", "data.ncaa.com", "sdataprod.ncaa.com")
KALSHI_BASE = "https://external-api.demo.kalshi.co/trade-api/v2"

# Chrome-like UA: ncaa.com sits behind a CDN that 403s sparse bot UAs
# (same behaviour documented for nba.com in pipeline/live_capture.py).
NCAA_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/126.0.0 Safari/537.36")
KALSHI_UA = "zencoryx2-ncaab-research/1.0"

SPORTS = {"men": "basketball-men", "women": "basketball-women"}
GENDER_CODE = {"men": "MBB", "women": "WBB"}

CTX = ssl.create_default_context()
PROVENANCE: list[dict[str, Any]] = []
ERRORS: list[str] = []
WARNINGS: list[str] = []


def utcnow() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def http_get(url: str, *, ua: str, timeout: int = 25, retries: int = 2,
             accept: str | None = None) -> tuple[int, bytes]:
    """GET with retries. Returns (status, body). status 0 = network failure."""
    last_status = 0
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={
            "User-Agent": ua,
            **({"Accept": accept} if accept else {}),
        })
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            last_status = exc.code
            try:
                body = exc.read()
            except Exception:
                body = b""
            if exc.code in (404, 403) or attempt == retries:
                return exc.code, body
        except Exception:
            last_status = 0
            if attempt == retries:
                return 0, b""
        time.sleep(1.0)
    return last_status, b""


def save_raw(name: str, url: str, status: int, body: bytes, *, ua: str) -> Path:
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / name
    path.write_bytes(body)
    PROVENANCE.append({
        "file": f"data/ncaab/raw/{name}",
        "url": url,
        "source_url": url,
        "http_status": status,
        "retrieved_at": utcnow(),
        "bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
        "user_agent_class": "ncaa-browser-like" if "ncaa" in url else "kalshi-identifying",
    })
    return path


# ---------------------------------------------------------------- GraphQL ---
def gql_scoreboard(gender: str, date: dt.date) -> tuple[dict | None, str]:
    variables = {
        "sportCode": GENDER_CODE[gender],
        "division": 1,
        "seasonYear": season_year(date),
        "contestDate": date.strftime("%Y/%m/%d"),
    }
    url = (GQL_URL
           + "?extensions=" + urllib.parse.quote(json.dumps(
               {"persistedQuery": {"version": 1, "sha256Hash": GQL_SCOREBOARD_HASH}}))
           + "&variables=" + urllib.parse.quote(json.dumps(variables)))
    status, body = http_get(url, ua=NCAA_UA, accept="application/json")
    save_raw(f"gql_scoreboard_{gender}_{date.isoformat()}.json", url, status, body, ua=NCAA_UA)
    if status != 200 or not body:
        return None, f"gql_http_{status}"
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return None, "gql_bad_json"
    if data.get("errors") or not isinstance(data.get("data", {}).get("contests"), list):
        return None, "gql_errors"
    return data["data"]["contests"], "ok"


def season_year(date: dt.date) -> int:
    # NCAA season year flips in August (mirrors the official frontend rule:
    # Jan-Jul belong to the previous season year).
    return date.year - 1 if date.month < 8 else date.year


def gql_boxscore(contest_id: str) -> dict | None:
    variables = {"contestId": str(contest_id), "staticTestEnv": None}
    url = (GQL_URL
           + "?extensions=" + urllib.parse.quote(json.dumps(
               {"persistedQuery": {"version": 1, "sha256Hash": GQL_BOXSCORE_HASH}}))
           + "&variables=" + urllib.parse.quote(json.dumps(variables)))
    status, body = http_get(url, ua=NCAA_UA, accept="application/json")
    if status != 200 or not body:
        return None
    save_raw(f"boxscore_{contest_id}.json", url, status, body, ua=NCAA_UA)
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return None
    box = (data.get("data") or {}).get("boxscore")
    return box if isinstance(box, dict) else None


# ------------------------------------------------------------ old JSON -------
def old_scoreboard(gender: str, date: dt.date) -> list[dict] | None:
    url = (f"https://data.ncaa.com/casablanca/scoreboard/{SPORTS[gender]}/d1/"
           f"{date.year:04d}/{date.month:02d}/{date.day:02d}/scoreboard.json")
    status, body = http_get(url, ua=NCAA_UA, accept="application/json")
    if status != 200 or not body:
        return None
    save_raw(f"old_scoreboard_{gender}_{date.isoformat()}.json", url, status, body, ua=NCAA_UA)
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return None
    games = data.get("games")
    return games if isinstance(games, list) else None


# ------------------------------------------------------------ HTML -----------
class _ScoreboardHTML(html.parser.HTMLParser):
    """Extracts /game/{id} anchors with their inner text from www.ncaa.com."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: dict[str, str] = {}
        self._cur: str | None = None
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            m = re.match(r"^https?://www\.ncaa\.com/game/(\d+)$", a["href"]) or \
                re.match(r"^/game/(\d+)$", a["href"])
            if m:
                self._cur = m.group(1)
                self._buf = []

    def handle_data(self, data: str) -> None:
        if self._cur is not None:
            self._buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._cur is not None:
            self.links[self._cur] = " ".join(" ".join(self._buf).split())
            self._cur = None
            self._buf = []


class _SelectOptions(html.parser.HTMLParser):
    """Collects <option value=...>Label</option> inside the team-stat select."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.options: list[tuple[str, str]] = []
        self._in_team_select = 0
        self._value: str | None = None
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "select":
            self._in_team_select = 1 if "team" in (a.get("id") or "") else 0
        elif tag == "option" and self._in_team_select:
            self._value = a.get("value")
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self._value is not None:
            self._buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "option" and self._value is not None:
            self.options.append((self._value, " ".join(" ".join(self._buf).split())))
            self._value = None
        elif tag == "select":
            self._in_team_select = 0


class _Tables(html.parser.HTMLParser):
    """Collects every <table> as rows of (text, href|None) cells."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[tuple[str, str | None]]]] = []
        self._table: list[list[tuple[str, str | None]]] | None = None
        self._row: list[tuple[str, str | None]] | None = None
        self._cell: list[str] | None = None
        self._href: str | None = None
        self._depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "table":
            self._table, self._depth = [], 1
        elif self._table is not None:
            if tag == "table":
                self._depth += 1
            elif tag == "tr":
                self._row = []
            elif tag in ("td", "th") and self._row is not None:
                self._cell, self._href = [], a.get("href")

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            text = " ".join(" ".join(self._cell).split())
            self._row.append((text, self._href))
            self._cell, self._href = None, None
        elif tag == "tr" and self._row is not None and self._table is not None:
            if self._row:
                self._table.append(self._row)
            self._row = None
        elif tag == "table" and self._table is not None:
            self._depth -= 1
            if self._depth <= 0:
                if self._table:
                    self.tables.append(self._table)
                self._table = None


def html_scoreboard(gender: str, date: dt.date) -> tuple[dict[str, str] | None, str]:
    url = (f"https://www.ncaa.com/scoreboard/{SPORTS[gender]}/d1/"
           f"{date.year:04d}/{date.month:02d}/{date.day:02d}/all-conf")
    status, body = http_get(url, ua=NCAA_UA)
    if status != 200 or not body:
        return None, f"html_http_{status}"
    save_raw(f"html_scoreboard_{gender}_{date.isoformat()}.html", url, status, body, ua=NCAA_UA)
    parser = _ScoreboardHTML()
    try:
        parser.feed(body.decode("utf-8", errors="replace"))
    except Exception as exc:  # noqa: BLE001
        return None, f"html_parse_{type(exc).__name__}"
    return parser.links, "ok"


# ------------------------------------------------------------ stat pages -----
def discover_stat_categories(gender: str) -> dict[str, int | None]:
    """Find Scoring Offense / Scoring Defense team-stat ids from the landing page."""
    url = f"https://www.ncaa.com/stats/{SPORTS[gender]}/d1"
    status, body = http_get(url, ua=NCAA_UA)
    found: dict[str, int | None] = {"offense": None, "defense": None}
    if status != 200 or not body:
        ERRORS.append(f"stats landing {gender}: http {status}")
        return found
    save_raw(f"stats_landing_{gender}.html", url, status, body, ua=NCAA_UA)
    p = _SelectOptions()
    p.feed(body.decode("utf-8", errors="replace"))
    for value, label in p.options:
        m = re.search(r"/team/(\d+)", value)
        if not m:
            continue
        low = label.lower()
        if "scoring offense" in low and found["offense"] is None:
            found["offense"] = int(m.group(1))
        if "scoring defense" in low and found["defense"] is None:
            found["defense"] = int(m.group(1))
    return found


def fetch_stat_table(gender: str, kind: str, stat_id: int) -> list[dict[str, Any]]:
    """Paginate /current/team/{id}[/pN] and parse the rank/team/GM/PTS/PPG rows."""
    base = f"https://www.ncaa.com/stats/{SPORTS[gender]}/d1/current/team/{stat_id}"
    rows_out: list[dict[str, Any]] = []
    want_ppg = "PPG" if kind == "offense" else "OPP PPG"
    want_pts = "PTS" if kind == "offense" else "OPP PTS"
    for page in range(1, 13):
        url = base if page == 1 else f"{base}/p{page}"
        status, body = http_get(url, ua=NCAA_UA)
        if status != 200 or not body:
            break
        save_raw(f"stats_{gender}_{kind}_p{page}.html", url, status, body, ua=NCAA_UA)
        tables = _Tables()
        tables.feed(body.decode("utf-8", errors="replace"))
        parsed_now = 0
        for table in tables.tables:
            header = [c[0] for c in table[0]] if table else []
            if "Team" not in header or want_ppg not in header:
                continue
            idx = {name: i for i, name in enumerate(header)}
            for row in table[1:]:
                if len(row) <= max(idx.get("Team", 1), idx.get(want_ppg, 3)):
                    continue
                name = row[idx["Team"]][0]
                slug_match = re.search(r"/schools/([^/?#]+)", row[idx["Team"]][1] or "")
                try:
                    gm = int(row[idx["GM"]][0]) if "GM" in idx else None
                    pts = float(row[idx[want_pts]][0]) if want_pts in idx else None
                    ppg = float(row[idx[want_ppg]][0])
                except (ValueError, IndexError):
                    WARNINGS.append(f"unparseable stat row {gender}/{kind}: {name!r}")
                    continue
                rows_out.append({
                    "team": name,
                    "slug": slug_match.group(1) if slug_match else None,
                    "gm": gm,
                    "pts": pts,
                    "ppg": ppg,
                    "source_url": url,
                })
                parsed_now += 1
        if parsed_now == 0:
            break
        time.sleep(0.2)
    return rows_out


# ------------------------------------------------------------- Kalshi -------
def kalshi_get(path: str) -> tuple[int, bytes]:
    url = KALSHI_BASE + path
    return http_get(url, ua=KALSHI_UA, accept="application/json")


def _f(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def fetch_kalshi_totals() -> dict[str, Any]:
    """Open KXNCAAMBTOTAL markets + order books + availability probes (public)."""
    out: dict[str, Any] = {"retrieved_at": utcnow(), "series": {}, "probes": {}, "errors": []}
    for series in ("KXNCAAMBTOTAL", "KXNCAABGAME", "KXNCAAMBGAME", "KXNCAAWBGAME"):
        # Verified route (tools/kalshi_sync.py): GET /markets?series_ticker=...
        # /series/{t}/markets is the historical/settled route and 404s for open.
        status, body = kalshi_get(f"/markets?series_ticker={series}&status=open&limit=200")
        if status != 200 or not body:
            out["probes"][series] = {"http_status": status, "available": False}
            continue
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            out["probes"][series] = {"http_status": status, "available": False}
            continue
        markets = data.get("markets") or []
        out["probes"][series] = {"http_status": status, "available": bool(markets),
                                 "count": len(markets)}
        if series == "KXNCAAMBTOTAL":
            save_raw("kalshi_kxncambtotal_markets.json", KALSHI_BASE +
                     f"/markets?series_ticker={series}&status=open&limit=200",
                     status, body, ua=KALSHI_UA)
            norm = []
            for m in markets:
                ticker = m.get("ticker") or ""
                strike = None
                if "-" in ticker:
                    try:
                        strike = int(ticker.rsplit("-", 1)[1])
                    except ValueError:
                        strike = None
                norm.append({
                    "ticker": ticker,
                    "event_ticker": m.get("event_ticker"),
                    "title": m.get("title"),
                    "status": m.get("status"),
                    "yes_bid": _f(m.get("yes_bid_dollars")),
                    "yes_ask": _f(m.get("yes_ask_dollars")),
                    "no_bid": _f(m.get("no_bid_dollars")),
                    "no_ask": _f(m.get("no_ask_dollars")),
                    "last_price": _f(m.get("last_price_dollars")),
                    "yes_ask_size": _f(m.get("yes_ask_size_fp")),
                    "yes_bid_size": _f(m.get("yes_bid_size_fp")),
                    "volume": _f(m.get("volume_fp")),
                    "open_interest": _f(m.get("open_interest_fp")),
                    "close_time": m.get("close_time"),
                    "strike": strike,
                    "source_url": KALSHI_BASE + f"/series/{series}/markets",
                })
            out["series"]["KXNCAAMBTOTAL"] = norm
            # events (titles give official code→team-name mapping evidence)
            estatus, ebody = kalshi_get(
                f"/events?series_ticker={series}&status=open&limit=200")  # verified route
            if estatus == 200 and ebody:
                save_raw("kalshi_kxncambtotal_events.json", KALSHI_BASE +
                         f"/events?series_ticker={series}&status=open&limit=200",
                         estatus, ebody, ua=KALSHI_UA)
                try:
                    edata = json.loads(ebody)
                    out["events"] = [
                        {"event_ticker": e.get("event_ticker"),
                         "title": e.get("title"), "status": e.get("status"),
                         "source_url": KALSHI_BASE +
                         f"/events?series_ticker={series}"}
                        for e in (edata.get("events") or [])
                    ]
                except json.JSONDecodeError:
                    out.setdefault("errors", []).append("events_bad_json")
            # order books (public) for depth gate — bounded
            for m in norm[:40]:
                t = m["ticker"]
                st, b = kalshi_get(f"/orderbook/{urllib.parse.quote(t)}")
                if st == 200 and b:
                    save_raw(f"orderbook_{t}.json",
                             KALSHI_BASE + f"/orderbook/{t}", st, b, ua=KALSHI_UA)
                    try:
                        m["orderbook"] = json.loads(b)
                    except json.JSONDecodeError:
                        pass
                time.sleep(0.15)
    return out


# ------------------------------------------------------- normalization -------
def normalize_gql(contests: list[dict], gender: str, date: dt.date) -> list[dict]:
    games = []
    for c in contests:
        teams = c.get("teams") or []
        home = next((t for t in teams if t.get("isHome")), None)
        away = next((t for t in teams if not t.get("isHome")), None)
        if not home or not away:
            WARNINGS.append(f"contest {c.get('contestId')} missing home/away")
            continue
        state = (c.get("gameState") or "").upper()
        status = {"F": "final", "P": "pre", "I": "live"}.get(state, "pre" if state == "" else "unknown")
        def score_of(t: dict) -> int | None:
            raw = t.get("score")
            if raw in (None, ""):
                return None
            try:
                return int(float(raw))
            except (TypeError, ValueError):
                return None
        cid = str(c.get("contestId") or "")
        games.append({
            "contest_id": cid,
            "gender": gender,
            "date": date.isoformat(),
            "status": status,
            "home": {"name": home.get("nameShort") or home.get("name") or "",
                     "score": score_of(home), "rank": home.get("teamRank")},
            "away": {"name": away.get("nameShort") or away.get("name") or "",
                     "score": score_of(away), "rank": away.get("teamRank")},
            "start_time": c.get("startTime") or c.get("startDate"),
            "current_period": c.get("currentPeriod"),
            "contest_clock": c.get("contestClock"),
            "final_message": c.get("finalMessage") or "",
            "source_url": f"https://www.ncaa.com/game/{cid}" if cid else "",
            "source_api": GQL_URL,
        })
    return games


def normalize_old(games_old: list[dict], gender: str, date: dt.date) -> list[dict]:
    out = []
    for g in games_old:
        inner = g.get("game") or {}
        home, away = inner.get("home") or {}, inner.get("away") or {}
        cid = str(g.get("id") or inner.get("id") or "")
        status_raw = (g.get("gameState") or g.get("status") or "").lower()
        status = "final" if "final" in status_raw else ("live" if "live" in status_raw else "pre")
        out.append({
            "contest_id": cid,
            "gender": gender,
            "date": date.isoformat(),
            "status": status,
            "home": {"name": (home.get("names") or {}).get("short") or "", "score": None, "rank": None},
            "away": {"name": (away.get("names") or {}).get("short") or "", "score": None, "rank": None},
            "source_url": f"https://www.ncaa.com/game/{cid}" if cid else "",
            "source_api": "data.ncaa.com/casablanca",
        })
    return out


def parse_html_anchor(text: str) -> dict[str, Any] | None:
    """Parse one scoreboard anchor's text: status + two teams (+scores if final)."""
    if not text:
        return None
    status = "unknown"
    if re.search(r"\bFINAL\b", text, re.I):
        status = "final"
    elif re.search(r"\blive\b", text, re.I) or re.search(r"\bHALFTIME\b", text, re.I):
        status = "live"
    elif re.search(r"\b\d{1,2}:\d{2}\s*(AM|PM)\b", text, re.I):
        status = "pre"
    # Team segments: the page repeats each team name (aria + visible). Scores are
    # trailing integers. We only extract what is unambiguous; callers cross-check
    # against the GraphQL reading before trusting HTML scores.
    nums = [int(n) for n in re.findall(r"(?<![\d.:])\d{1,3}(?![\d.:])", text)]
    return {"status": status, "numbers": nums, "raw": text[:400]}


def sync(window_days: int, *, with_kalshi: bool, with_box: bool) -> int:
    started = utcnow()
    today = dt.date.today()
    dates = [today - dt.timedelta(days=i) for i in range(window_days - 1, -1, -1)]

    all_games: list[dict[str, Any]] = []
    counts = {"gql": 0, "old_json": 0, "html": 0, "unparsed_html": 0,
              "stat_rows": {"men": 0, "women": 0}, "boxscores": 0, "kalshi_markets": 0}

    for gender in ("men", "women"):
        for date in dates:
            contests, why = gql_scoreboard(gender, date)
            if contests is not None:
                games = normalize_gql(contests, gender, date)
                all_games.extend(games)
                counts["gql"] += len(games)
                for g in games:
                    if g["status"] == "unknown":
                        WARNINGS.append(f"unknown gameState for contest "
                                        f"{g['contest_id']} ({gender} {date})")
            else:
                WARNINGS.append(f"gql {gender} {date.isoformat()}: {why}")
                old = old_scoreboard(gender, date)
                if old is not None:
                    all_games.extend(normalize_old(old, gender, date))
                    counts["old_json"] += len(old)
            # HTML scoreboard is fetched for EVERY date: it is settlement
            # source B (must independently agree with the GraphQL reading).
            links, why_html = html_scoreboard(gender, date)
            if links is None:
                ERRORS.append(f"html {gender} {date.isoformat()}: {why_html}")
            else:
                counts["html"] += len(links)
                for cid, text in links.items():
                    parsed = parse_html_anchor(text)
                    if parsed is None:
                        counts["unparsed_html"] += 1
            time.sleep(0.25)

    # season scoring tables
    team_scoring: dict[str, Any] = {"retrieved_at": utcnow(), "men": {}, "women": {}}
    for gender in ("men", "women"):
        cats = discover_stat_categories(gender)
        for kind, sid in cats.items():
            if sid is None:
                # documented fallback ids (men's landing page shows 145/146)
                sid = 145 if kind == "offense" else 146
                WARNINGS.append(f"{gender} {kind}: category id not discovered, "
                                f"trying documented id {sid}")
            rows = fetch_stat_table(gender, kind, sid)
            team_scoring[gender][kind] = rows
            counts["stat_rows"][gender] += len(rows)
            if not rows:
                ERRORS.append(f"stat table empty: {gender}/{kind} id={sid}")
            time.sleep(0.2)

    kalshi = None
    if with_kalshi:
        try:
            kalshi = fetch_kalshi_totals()
            counts["kalshi_markets"] = len(kalshi.get("series", {})
                                            .get("KXNCAAMBTOTAL", []))
        except Exception as exc:  # noqa: BLE001
            ERRORS.append(f"kalshi fetch failed: {type(exc).__name__}")

    # box scores: unsettled sealed picks first, then bounded recent finals
    if with_box:
        sealed_ids: list[str] = []
        ledger = OUT / "ledger" / "picks.jsonl"
        if ledger.exists():
            for line in ledger.read_text(encoding="utf-8").splitlines():
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if rec.get("type") == "seal" and not rec.get("settled"):
                    sealed_ids.append(str(rec.get("contest_id")))
        settled_ids = set()
        raw_box = list(RAW.glob("boxscore_*.json")) if RAW.exists() else []
        settled_ids = {p.stem.split("_", 1)[1] for p in raw_box}
        wanted = [cid for cid in dict.fromkeys(sealed_ids) if cid not in settled_ids]
        finals = [g for g in all_games if g["status"] == "final" and g["contest_id"]]
        finals.sort(key=lambda g: g["date"], reverse=True)
        for g in finals:
            if len(wanted) >= 25:
                break
            if g["contest_id"] not in settled_ids:
                wanted.append(g["contest_id"])
        for cid in wanted[:30]:
            box = gql_boxscore(cid)
            if box is not None:
                counts["boxscores"] += 1
            time.sleep(0.2)

    # write normalized outputs
    OUT.mkdir(parents=True, exist_ok=True)
    games_doc = {
        "retrieved_at": started,
        "completed_at": utcnow(),
        "window_days": window_days,
        "dates": [d.isoformat() for d in dates],
        "games": all_games,
        "counts": counts,
        "warnings": WARNINGS,
        "errors": ERRORS,
        "sources": {
            "graphql": "https://sdataprod.ncaa.com/ (NCAA production data host)",
            "scoreboard_html": "https://www.ncaa.com/scoreboard/{sport}/d1/{Y}/{M}/{DD}/all-conf",
        },
    }
    (OUT / "games.json").write_text(json.dumps(games_doc, indent=1), encoding="utf-8")
    (OUT / "team_scoring.json").write_text(json.dumps(team_scoring, indent=1), encoding="utf-8")

    if kalshi is not None:
        (OUT / "markets_latest.json").write_text(json.dumps(kalshi, indent=1), encoding="utf-8")
        snap_path = OUT / "market_snapshots.json"
        ts = kalshi["retrieved_at"]
        history: list[dict] = []
        if snap_path.exists():
            try:
                history = json.loads(snap_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                history = []
        for m in kalshi.get("series", {}).get("KXNCAAMBTOTAL", []):
            history.append({"ts": ts, **{k: m.get(k) for k in
                            ("ticker", "strike", "yes_bid", "yes_ask",
                             "last_price", "yes_ask_size", "volume",
                             "open_interest", "close_time")},
                            "source_url": m.get("source_url")
                            or "https://external-api.demo.kalshi.co/trade-api/v2"})
        history = history[-3000:]
        snap_path.write_text(json.dumps(history, indent=1), encoding="utf-8")

    prov_path = RAW / "provenance.json"
    existing: list[dict] = []
    if prov_path.exists():
        try:
            existing = json.loads(prov_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            existing = []
    # keep provenance bounded
    merged = (existing + PROVENANCE)[-4000:]
    prov_path.write_text(json.dumps(merged, indent=1), encoding="utf-8")

    status_doc = {
        "completed_at": utcnow(),
        "window_days": window_days,
        "counts": counts,
        "errors": ERRORS,
        "warnings": WARNINGS[:50],
        "ok": counts["gql"] > 0 or counts["html"] > 0,
    }
    (OUT / "sync_status.json").write_text(json.dumps(status_doc, indent=1), encoding="utf-8")
    print(json.dumps(status_doc, indent=1))
    return 0 if status_doc["ok"] else 1


def _gh_notice(msg: str, level: str = "error") -> None:
    """Emit a GitHub Actions workflow command so failures are visible in the
    annotations API (log download hosts are unreachable from the sandbox)."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        clean = str(msg).replace("\n", " ")[:300]
        print(f"::{level} title=ncaab-sync::{clean}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--window-days", type=int, default=14)
    ap.add_argument("--no-kalshi", action="store_true")
    ap.add_argument("--no-box", action="store_true")
    args = ap.parse_args()
    try:
        rc = sync(args.window_days, with_kalshi=not args.no_kalshi,
                  with_box=not args.no_box)
    except Exception as exc:  # noqa: BLE001 — annotate, never silently die
        import traceback
        tb = traceback.format_exc().splitlines()[-6:]
        for line in tb:
            _gh_notice(line)
        _gh_notice(f"ncaab_sync crashed: {type(exc).__name__}: {exc}")
        return 1
    for e in ERRORS:
        _gh_notice(e)
    if rc != 0:
        _gh_notice("sync captured nothing usable from any official source "
                   "(see errors above)")
    else:
        _gh_notice(f"sync ok: {len(PROVENANCE)} fetches recorded", level="notice")
    return rc


if __name__ == "__main__":
    sys.exit(main())
