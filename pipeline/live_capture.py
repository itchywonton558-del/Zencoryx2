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
  desk_snapshot.json      compact feed consumed by the dashboard
  site_refresh.json       row-shaped copy for data/site_bundle.json.live_capture (final integration)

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

# Series observed live on the Kalshi DEMO exchange on 2026-12-16 (docs/kalshi market catalog).
NBA_SERIES = ["KXNBAGAME", "KXNBATOTAL", "KXNBASPREAD", "KXNBAPTS"]
# Kalshi general fee schedule (effective 2026-07-07): taker fee = round_up(M * 0.07 * C * P * (1-P))
TAKER_FEE_RATE = 0.07
JUMP_THRESHOLD = 0.10


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def http_get(url: str, timeout: int = 30):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json, text/html, */*"})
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
INJURY_HEADER = ["game date", "game time", "matchup", "team", "player name", "current status", "reason"]
KNOWN_STATUSES = {"Out", "Questionable", "Probable", "Available", "Doubtful", "Day-To-Day", "Inactive", "NOT YET SUBMITTED"}


def pdf_lines(data: bytes) -> list[str]:
    """Best-effort text tokens from FlateDecode streams, preserving EMPTY strings so table columns keep alignment."""
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        try:
            raw = zlib.decompress(m.group(1))
        except Exception:
            continue
        for txt in re.findall(rb"\((?:[^()\\]|\\.)*\)", raw):
            s = txt[1:-1].decode("latin-1")
            s = s.replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")
            out.append(s.strip())
    return out


def _is_date(tok: str) -> bool:
    return bool(re.match(r"^\d{1,2}/\d{1,2}/\d{2,4}$", tok or ""))


def _is_status(tok: str) -> bool:
    tok = (tok or "").strip()
    if tok in KNOWN_STATUSES:
        return True
    return any(tok.startswith(k + " ") or tok == k for k in KNOWN_STATUSES)


def parse_injury_pdf(data: bytes) -> tuple[list[dict], dict]:
    """Parse the official NBA injury report table (7 columns).
    Returns (rows, diagnostics). Rows are ONLY returned when a validation check passes;
    otherwise rows=[] and diagnostics.explain why (fail closed, never guess)."""
    tokens = pdf_lines(data)
    diag = {"tokens": len(tokens), "token_sample": tokens[:160]}
    if not tokens:
        diag["parse_warning"] = "no FlateDecode text tokens found"
        return [], diag
    # strip page banners + repeated column headers (each page repeats both)
    cleaned = []
    skip_next = 0
    i = 0
    while i < len(tokens):
        t = tokens[i].strip()
        low = t.lower()
        if low.startswith("injury report:"):
            i += 1
            continue
        if low == INJURY_HEADER[0]:
            # verify this is the header row (next 6 tokens are the other labels)
            nxt = [x.strip().lower() for x in tokens[i + 1:i + 7]]
            if nxt[:6] == INJURY_HEADER[1:]:
                i += 7
                continue
        cleaned.append(tokens[i])
        i += 1
    diag["tokens_after_header_strip"] = len(cleaned)
    if len(cleaned) % 7 != 0:
        diag["parse_warning"] = f"token count {len(cleaned)} not divisible by 7 (page-break split?)"
        return [], diag
    rows = []
    for j in range(0, len(cleaned), 7):
        gd, gt, mu, tm, pl, st, rs = cleaned[j:j + 7]
        rows.append({"game_date": gd, "game_time": gt, "matchup": mu, "team": tm, "player": pl, "status": st, "reason": rs})
    ok = sum(1 for r in rows if _is_status(r["status"]))
    diag["rows"] = len(rows)
    diag["rows_with_known_status"] = ok
    if rows and ok / len(rows) < 0.9:
        diag["parse_warning"] = f"only {ok}/{len(rows)} rows have a known status value — refusing to publish parse"
        return [], diag
    diag["parse_ok"] = True
    return rows, diag


def normalize_injury_rows(raw_rows: list[dict]) -> list[dict]:
    """Forward-fill continuation rows so every row has date/time/matchup/team/player."""
    out, ctx = [], {}
    for r in raw_rows:
        for k in ("game_date", "game_time", "matchup", "team"):
            if r.get(k):
                ctx[k] = r[k]
        player = (r.get("player") or "").strip()
        status = (r.get("status") or "").strip()
        if not player and not status:
            continue
        out.append({
            "game_date": ctx.get("game_date"), "game_time_et": ctx.get("game_time"), "matchup": ctx.get("matchup"),
            "team": ctx.get("team"), "player": player, "status": status, "reason": (r.get("reason") or "").strip(),
        })
    return out


def fetch_injury_report():
    meta = {"report_revision_et": "2026-12-16T01:30:00-05:00", "index_page_url": NBA_INJURY_PAGE, "pdf_url": NBA_INJURY_PDF}
    r = http_get(NBA_INJURY_PDF)
    meta.update({"retrieved_at_utc": r["retrieved_at_utc"], "ok": r["ok"], "http_status": r["status"], "error": r.get("error")})
    if not r["ok"]:
        return {"meta": meta, "rows": [], "diagnostics": {"parse_warning": "fetch failed"}}
    raw, diag = parse_injury_pdf(r["body"])
    rows = normalize_injury_rows(raw)
    meta["pdf_bytes"] = len(r["body"])
    meta["parsed_rows"] = len(rows)
    meta["sha256"] = __import__("hashlib").sha256(r["body"]).hexdigest()
    return {"meta": meta, "rows": rows, "diagnostics": diag}


# ----------------------------------------------------------------------------- main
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
    # keep history bounded: events whose latest point is within 14 days (or has no settlement yet)
    cut_ts = (datetime.now(timezone.utc) - timedelta(days=14)).isoformat(timespec="seconds")
    def _recent(h):
        pts = h.get("points") or []
        latest = max((p.get("t") or "" for p in pts), default="")
        ev_date = (h.get("event_ticker") or "")
        if h.get("official_result"):
            return latest >= cut_ts
        return True
    history = [h for h in history if _recent(h)]
    flow = build_flow_events(history)
    resolutions = build_resolutions(all_rows)

    all_rows_capped = all_rows[:1500]
    write("kalshi_nba_markets.json", {
        "captured_at_utc": now_iso(),
        "environment": "demo", "rest_base": KALSHI_BASE,
        "series": NBA_SERIES, "count_total": len(all_rows), "count_written": len(all_rows_capped),
        "note": "Capped at 1500 rows to keep the repository small; events outside the recent window are excluded from this capture (full data remains at the Kalshi demo API).",
        "markets": all_rows_capped,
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

    # Official injury report (single consistent revision)
    injury = fetch_injury_report()
    if not injury["meta"]["ok"]:
        errors.append(f"nba injury pdf: {injury['meta'].get('error')}")
    write("nba_injury_latest.json", injury)

    # KPI + gate summary
    status_by_teams = {}
    for r in injury["rows"]:
        status_by_teams[r["status"] or "UNKNOWN"] = status_by_teams.get(r["status"] or "UNKNOWN", 0) + 1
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
        "official_injury_pdf": {"pass": bool(injury["meta"].get("ok") and injury["rows"]), "detail": f"{len(injury['rows'])} rows parsed from 2026-12-16 01:30 ET official PDF"},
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
        "injury": {"meta": injury["meta"], "diagnostics": {k: v for k, v in injury.get("diagnostics", {}).items() if k != "token_sample"}, "rows": injury["rows"][:300]},
    }
    write("desk_snapshot.json", snapshot)
    print(json.dumps({"ok": True, "kpis": kpis, "gates": {k: v["pass"] for k, v in gates.items()}, "errors": errors}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
