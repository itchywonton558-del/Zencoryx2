#!/usr/bin/env python3
"""GitHub-published Kalshi NBA market terminal (stdlib only; public endpoints).

The browser never receives credentials. A live run records provenance for every
source; an offline run only reshapes previously committed GitHub-runner snapshots.
The two modes are explicitly labelled in the output. No prices are synthesized.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://external-api.demo.kalshi.co/trade-api/v2"
FALLBACK_BASE = "https://demo-api.kalshi.co/trade-api/v2"
SERIES = ("KXNBAGAME", "KXNBASPREAD", "KXNBATOTAL", "KXNBAPTS", "KXNBAREB", "KXNBAAST", "KXNBA3PT", "KXNBAPRA", "KXNBATEAMTOTAL")
TOPICS = {"KXNBAGAME": "Game winner", "KXNBASPREAD": "Spread", "KXNBATOTAL": "Game total", "KXNBATEAMTOTAL": "Team total"}
PROP_SERIES = {"KXNBAPTS", "KXNBAREB", "KXNBAAST", "KXNBA3PT", "KXNBAPRA", "KXNBA2D", "KXNBA3D", "KXNBASTL", "KXNBABLK"}
JUMP = 0.10
MAX_HISTORY = 30000
MAX_AGE_DAYS = 14


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_time(value):
    if isinstance(value, (int, float)) and math.isfinite(value):
        return datetime.fromtimestamp(value, timezone.utc)
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except ValueError:
        return None


def iso(value):
    dt = parse_time(value)
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z") if dt else None


def number(value):
    if isinstance(value, bool) or value is None or value == "":
        return None
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (ValueError, TypeError):
        return None


def fixed(value):
    # Kalshi *_fp quantity fields are already decimal contract counts (e.g.
    # '329.60'), not integer hundredths. Prices use the separate *_dollars keys.
    n = number(value)
    return round(n, 4) if n is not None else None


def dollars(raw, key):
    if raw.get(key + "_dollars") not in (None, ""):
        return number(raw.get(key + "_dollars"))
    if raw.get(key) not in (None, ""):
        n = number(raw.get(key))
        return round(n / 100, 4) if n is not None and n > 1 else n
    return None


def size(raw, key):
    if raw.get(key + "_fp") not in (None, ""):
        return fixed(raw.get(key + "_fp"))
    if raw.get(key) not in (None, ""):
        return number(raw.get(key))
    return None


def read(path, default=None):
    path = Path(path)
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return default


def unwrap(doc):
    return doc.get("data", doc) if isinstance(doc, dict) else doc


def save(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=1, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def topic(ticker):
    series = (ticker or "").split("-", 1)[0]
    if series in TOPICS:
        return TOPICS[series]
    if series in PROP_SERIES or (series.startswith("KXNBA") and (series.endswith("PROT") or series in {"KXNBA2D", "KXNBA3D"})):
        return "Player prop"
    if series == "KXNBAWINMARGIN":
        return "Win margin"
    return "Other NBA"


def market_url(ticker):
    return BASE + "/markets/" + urllib.parse.quote(ticker, safe="-")


def event_url(ticker):
    return BASE + "/events/" + urllib.parse.quote(ticker, safe="-")


def candle_url(ticker, base=BASE):
    series = ticker.split("-", 1)[0]
    return base.rstrip("/") + "/series/" + series + "/markets/" + urllib.parse.quote(ticker, safe="-") + "/candlesticks"


def trade_url(ticker):
    return BASE + "/markets/trades?ticker=" + urllib.parse.quote(ticker, safe="-")


def kalshi_web(ticker):
    return "https://kalshi.com/markets/" + urllib.parse.quote(ticker.lower(), safe="-")


def normalize(raw, retrieved=None, source=None):
    ticker = raw.get("ticker") or ""
    if not ticker:
        return None
    status = raw.get("status") or ""
    result = raw.get("result") or raw.get("settlement_value") or ""
    if result not in ("yes", "no"):
        result = ""
    if result and status not in ("settled", "finalized"):
        status = "settled"
    return {
        "ticker": ticker, "event_ticker": raw.get("event_ticker") or "", "series_ticker": raw.get("series_ticker") or ticker.split("-", 1)[0],
        "title": raw.get("title") or "", "yes_sub_title": raw.get("yes_sub_title") or "", "no_sub_title": raw.get("no_sub_title") or "",
        "topic": topic(ticker), "status": status, "result": result,
        "yes_bid": dollars(raw, "yes_bid"), "yes_ask": dollars(raw, "yes_ask"), "no_bid": dollars(raw, "no_bid"),
        "no_ask": dollars(raw, "no_ask"), "last_price": dollars(raw, "last_price"),
        "yes_bid_size": size(raw, "yes_bid_size"), "yes_ask_size": size(raw, "yes_ask_size"),
        "volume": size(raw, "volume"), "open_interest": size(raw, "open_interest"),
        "close_time": iso(raw.get("close_time")), "settlement_ts": iso(raw.get("settlement_ts")),
        "rules_primary": raw.get("rules_primary") or "", "retrieved_at": iso(retrieved), "source_url": source or market_url(ticker),
        "market_url": kalshi_web(ticker),
    }


def event_record(raw, retrieved=None):
    ticker = raw.get("event_ticker") or raw.get("ticker") or ""
    if not ticker:
        return None
    series = raw.get("series_ticker") or ticker.split("-", 1)[0]
    return {"event_ticker": ticker, "title": raw.get("title") or "", "series_ticker": series, "topic": topic(ticker),
            "status": raw.get("status") or "", "volume": size(raw, "volume"), "open_interest": size(raw, "open_interest"),
            "close_time": iso(raw.get("close_time")), "retrieved_at": iso(retrieved), "source_url": event_url(ticker),
            "market_url": kalshi_web(ticker)}


def orderbook(payload, ticker, retrieved=None, source=None):
    book = (payload or {}).get("orderbook_fp") or (payload or {}).get("orderbook") or {}
    def levels(key, legacy):
        items = book.get(key) or book.get(legacy) or []
        explicit_dollars = bool(book.get(key))
        out = []
        for row in items:
            if not isinstance(row, (tuple, list)) or len(row) < 2:
                continue
            p, n = number(row[0]), number(row[1])
            if p is None or n is None or n <= 0:
                continue
            if explicit_dollars:
                out.append([round(p, 4), round(n, 4)])
            elif p > 1:
                out.append([round(p / 100, 4), round(n, 4)])
            else:
                out.append([round(p, 4), round(n, 4)])
        return sorted(out, key=lambda x: x[0])
    yes = levels("yes_dollars", "yes")
    no = levels("no_dollars", "no")
    return {"ticker": ticker, "yes_bids": yes, "no_bids": no, "retrieved_at": iso(retrieved),
            "source_url": source or market_url(ticker) + "/orderbook"}


def point(ticker, timestamp, price, source, kind, extra=None):
    dt = parse_time(timestamp)
    p = number(price)
    if not dt or p is None or not 0 <= p <= 1:
        return None
    out = {"t": dt.isoformat(timespec="milliseconds" if dt.microsecond else "seconds").replace("+00:00", "Z"),
           "p": round(p, 4), "s": source, "k": kind}
    if extra:
        out.update(extra)
    return out


def merge_points(history, ticker, points):
    if not points:
        return
    target = history.setdefault(ticker, [])
    key = lambda p: (p.get("t", ""), p.get("k", ""), p.get("s", ""))
    merged = {key(p): p for p in target if isinstance(p, dict) and p.get("t") and number(p.get("p")) is not None}
    for p in points:
        if p and p.get("t") and number(p.get("p")) is not None:
            merged[key(p)] = p
    target[:] = sorted(merged.values(), key=lambda p: p["t"])[-MAX_HISTORY:]


def candle_points(ticker, payload, base=BASE):
    out = []
    for c in (payload or {}).get("candlesticks", []) or []:
        if not isinstance(c, dict):
            continue
        price = c.get("price") or {}
        bid = c.get("yes_bid") or {}
        close = number(price.get("close_dollars"))
        if close is None:
            close = number(bid.get("close_dollars"))
            if close == 0:
                close = None  # an empty bid at zero is not a candle trade
        p = point(ticker, c.get("end_period_ts"), close, candle_url(ticker, base), "candle")
        if p:
            out.append(p)
    return out


def enrich_nba(markets, events):
    """Exact date/team joins to committed NBA reference data; never infer a score."""
    results = read(ROOT / "nbaref/data/results.json", {}) or {}
    schedule = read(ROOT / "nbaref/data/schedule.json", []) or []
    by_key = {}
    for row in results.get("verified", []) if isinstance(results, dict) else []:
        if row.get("verified") and row.get("date_et") and row.get("away") and row.get("home"):
            by_key[(row["date_et"], row["away"], row["home"])] = row
    schedule_by_key = {(r.get("date_et"), r.get("away"), r.get("home")): r for r in schedule if isinstance(r, dict)}
    for ticker, market in markets.items():
        m = re.fullmatch(r"KXNBAGAME-(\d{2})([A-Z]{3})(\d{2})([A-Z]{3})([A-Z]{3})-([A-Z]{3})", ticker)
        if not m:
            continue
        yy, month, dd, away, home, yes = m.groups()
        try:
            date = datetime.strptime(f"20{yy}-{month}-{dd}", "%Y-%b-%d").strftime("%Y-%m-%d")
        except ValueError:
            continue
        key = (date, away, home)
        result = by_key.get(key)
        schedule_row = schedule_by_key.get(key)
        event = events.get(market.get("event_ticker"))
        if event:
            event.setdefault("date", date)
            event.setdefault("away", away)
            event.setdefault("home", home)
        if result:
            market["nba_source_url"] = result.get("box_url")
            market["nba_game_id"] = result.get("game_id")
            market["nba_verified"] = True
            market["nba_winner"] = result.get("home") if result.get("home_score", 0) > result.get("away_score", 0) else result.get("away")
            market["nba_cross_check"] = ("match" if market.get("result") == ("yes" if market["nba_winner"] == yes else "no") else "mismatch") if market.get("result") in ("yes", "no") else "pending_exchange_result"
            if event:
                event["nba_source_url"] = result.get("box_url")
                event["nba_game_id"] = result.get("game_id")
        elif schedule_row and event:
            event["nba_game_id"] = schedule_row.get("game_id")
            event.setdefault("nba_source_url", "https://www.nba.com/schedule")


def detect_jumps(history, markets):
    jumps = []
    for ticker, points in history.items():
        # Do not compare an executed print to a candle close or quote in a way
        # that could falsely imply a single-tick move. Compare each source kind.
        for kind in ("trade-print", "candle", "quote"):
            series = sorted((p for p in points if p.get("k") == kind), key=lambda p: p["t"])
            for before, after in zip(series, series[1:]):
                delta = round(after["p"] - before["p"], 4)
                if abs(delta) + 1e-9 >= JUMP:
                    interval = (parse_time(after["t"]) - parse_time(before["t"])).total_seconds()
                    jumps.append({"ticker": ticker, "title": (markets.get(ticker) or {}).get("title") or "", "timestamp": after["t"],
                                  "from_price": before["p"], "to_price": after["p"], "delta": delta, "kind": kind,
                                  "interval_seconds": int(interval), "source_url": after.get("s") or market_url(ticker),
                                  "cause": None, "cause_status": "unverified"})
    return sorted(jumps, key=lambda j: j["timestamp"], reverse=True)[:200]


def offline_sources(history):
    markets, events, books, sources = {}, {}, {}, []
    def add(raw, stamp, source):
        row = normalize(raw, stamp, source)
        if row:
            markets[row["ticker"]] = row
            ev = row["event_ticker"]
            if ev and ev not in events:
                events[ev] = event_record({"event_ticker": ev, "series_ticker": row["series_ticker"]}, stamp)
    desk = read(ROOT / "desk/data/markets.json", {})
    if desk.get("markets"):
        sources.append({"file": "desk/data/markets.json", "url": desk.get("source") or BASE + "/markets", "retrieved_at": iso(desk.get("generated_at"))})
        for raw in desk["markets"]:
            add(raw, desk.get("generated_at"), desk.get("source") or BASE + "/markets")
            if raw.get("ticker") and isinstance(raw.get("book"), dict):
                b = raw["book"]
                books[raw["ticker"]] = {"ticker": raw["ticker"], "yes_bids": b.get("yes_bids") or [], "no_bids": b.get("no_bids") or [],
                                         "retrieved_at": iso(b.get("retrieved_at") or desk.get("generated_at")),
                                         "source_url": market_url(raw["ticker"]) + "/orderbook"}
    raw_doc = read(ROOT / "data/kalshi/markets_open.json", {})
    raw_data = unwrap(raw_doc) or {}
    if raw_data.get("markets"):
        prov = raw_doc.get("provenance", {})
        sources.append({"file": "data/kalshi/markets_open.json", "url": prov.get("url"), "retrieved_at": iso(prov.get("retrieved_at"))})
        for raw in raw_data["markets"]:
            if raw.get("ticker") and raw["ticker"] not in markets:
                add(raw, prov.get("retrieved_at"), prov.get("url") or BASE + "/markets")
    latest = read(ROOT / "data/kalshi/latest_snapshot.json", {})
    latest_data = unwrap(latest) or {}
    if latest_data.get("markets"):
        prov = latest.get("provenance", {})
        sources.append({"file": "data/kalshi/latest_snapshot.json", "url": prov.get("base_url", BASE) + "/markets", "retrieved_at": iso(latest_data.get("generated_at"))})
        for raw in latest_data["markets"]:
            if raw.get("ticker") and raw["ticker"] not in markets:
                add(raw, latest_data.get("generated_at"), latest.get("provenance", {}).get("base_url", BASE) + "/markets")
        for ev in latest_data.get("events", []):
            row = event_record(ev, latest_data.get("generated_at"))
            if row:
                events[row["event_ticker"]] = row
    mapping = read(ROOT / "data/kalshi_series_map.json", {})
    if mapping.get("events"):
        sources.append({"file": "data/kalshi_series_map.json", "url": mapping.get("source_url"), "retrieved_at": iso(mapping.get("retrieved_at"))})
        for ev in mapping["events"]:
            ticker = ev.get("event_ticker")
            if not ticker:
                continue
            row = events.get(ticker) or event_record({"event_ticker": ticker, "series_ticker": "KXNBAGAME"}, mapping.get("retrieved_at"))
            row.update({"nba_source_url": ev.get("nba_source_url"), "nba_game_id": ev.get("nba_game_id"), "date": ev.get("date"), "away": ev.get("away"), "home": ev.get("home")})
            if not row.get("title") and ev.get("away") and ev.get("home"):
                row["title"] = ev["away"] + " @ " + ev["home"]
            events[ticker] = row
    for path in sorted((ROOT / "data/kalshi").glob("orderbook_*.json")):
        doc = read(path, {})
        prov = doc.get("provenance", {})
        ticker = path.stem.removeprefix("orderbook_")
        if ticker and prov.get("status") == 200:
            books[ticker] = orderbook(unwrap(doc), ticker, prov.get("retrieved_at"), prov.get("url"))
    for path in sorted((ROOT / "data/kalshi").glob("settled_series_*.json")):
        doc = read(path, {})
        data = unwrap(doc) or {}
        prov = doc.get("provenance", {})
        if data.get("markets"):
            sources.append({"file": str(path.relative_to(ROOT)), "url": prov.get("url"), "retrieved_at": iso(prov.get("retrieved_at"))})
            for raw in sorted(data["markets"], key=lambda m: m.get("settlement_ts") or m.get("close_time") or "", reverse=True)[:20]:
                if raw.get("ticker") and raw["ticker"] not in markets:
                    add(raw, prov.get("retrieved_at"), prov.get("url") or BASE + "/markets")
    shadow = read(ROOT / "data/shadow_quotes.json", {})
    if shadow.get("quotes"):
        sources.append({"file": "data/shadow_quotes.json", "url": shadow.get("source_url"), "retrieved_at": iso(shadow.get("updated_at"))})
        for q in shadow["quotes"]:
            ticker = q.get("ticker")
            if not ticker:
                continue
            kind = "trade-print" if q.get("src") == "trade-print" else "quote"
            p = point(ticker, q.get("quoted_at"), q.get("price"), trade_url(ticker) if kind == "trade-print" else market_url(ticker), kind)
            if p:
                merge_points(history, ticker, [p])
    desk_series = read(ROOT / "desk/data/series.json", {})
    if desk_series.get("series"):
        sources.append({"file": "desk/data/series.json", "url": "https://docs.kalshi.com/api-reference/market/get-market-candlesticks", "retrieved_at": iso(desk_series.get("generated_at"))})
        for ticker, row in desk_series["series"].items():
            for entry in row.get("points", []):
                if isinstance(entry, list) and len(entry) > 1:
                    p = point(ticker, entry[0], entry[1], candle_url(ticker), "candle")
                    if p:
                        merge_points(history, ticker, [p])
    return markets, events, books, sources


class API:
    def __init__(self, base=BASE):
        self.base = base
        self.calls = []

    def call(self, path, params=None, method="GET", body=None):
        url = self.base.rstrip("/") + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"Accept": "application/json", "User-Agent": "Zencoryx2-GitHub-market-terminal/1.0"}
        data = None
        if body is not None:
            data = json.dumps(body, separators=(",", ":")).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        stamp = now()
        try:
            with urllib.request.urlopen(req, timeout=15) as response:
                raw = response.read()
                status = response.status
                payload = json.loads(raw)
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            status = exc.code
            try:
                payload = json.loads(raw)
            except (ValueError, TypeError):
                payload = {}
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            raw = b""
            status = 0
            payload = {"error": str(exc)}
        rec = {"url": url, "method": method, "status": status, "retrieved_at": stamp, "sha256": hashlib.sha256(raw).hexdigest() if raw else ""}
        self.calls.append(rec)
        time.sleep(0.12)
        return payload, rec


def game_date(ticker):
    m = re.match(r"^KXNBAGAME-(\d{2})([A-Z]{3})(\d{2})", ticker or "")
    if m:
        try:
            return datetime.strptime(f"20{m.group(1)}-{m.group(2)}-{m.group(3)}", "%Y-%b-%d").date().isoformat()
        except ValueError:
            return "9999"
    return "9999"


def live_sources(history, old):
    api = API()
    _, probe = api.call("/exchange/status")
    if probe["status"] != 200:
        api = API(FALLBACK_BASE)
        _, probe = api.call("/exchange/status")
    if probe["status"] != 200:
        return {}, {}, {}, [], api.calls, "unreachable"
    markets, events, books = {}, {}, {}
    old_markets = (old or {}).get("markets", [])
    old_tickers = {m.get("ticker") for m in old_markets if m.get("ticker")}
    for row in old_markets:
        if row.get("ticker"):
            markets[row["ticker"]] = dict(row)  # resolved markets remain visible across runs
    for ev in (old or {}).get("events", []):
        if ev.get("event_ticker"):
            events[ev["event_ticker"]] = dict(ev)
    fresh = set()
    for series in SERIES:
        cursor = None
        for _ in range(3):
            params = {"series_ticker": series, "status": "open", "limit": 200}
            if cursor:
                params["cursor"] = cursor
            data, rec = api.call("/markets", params)
            if rec["status"] != 200:
                break
            for raw in data.get("markets", []) or []:
                row = normalize(raw, rec["retrieved_at"], rec["url"])
                if row:
                    markets[row["ticker"]] = row
                    fresh.add(row["ticker"])
            next_cursor = data.get("cursor")
            if not next_cursor or next_cursor == cursor:
                break
            cursor = next_cursor
    # The demo /markets catalogue is incomplete for some game-winner events.
    # Nested events, queried for each supported status, fill those gaps.
    for series in SERIES[:3]:
        for status in ("active", "open", "unopened"):
            cursor = None
            for _ in range(3):
                params = {"series_ticker": series, "status": status, "with_nested_markets": "true", "limit": 200}
                if cursor:
                    params["cursor"] = cursor
                data, rec = api.call("/events", params)
                if rec["status"] != 200:
                    break
                for raw in data.get("events", []) or []:
                    row = event_record(raw, rec["retrieved_at"])
                    if row:
                        events[row["event_ticker"]] = row
                    for raw_market in raw.get("markets") or []:
                        raw_market = dict(raw_market)
                        raw_market.setdefault("event_ticker", raw.get("event_ticker"))
                        m = normalize(raw_market, rec["retrieved_at"], rec["url"])
                        if m:
                            markets[m["ticker"]] = m
                            fresh.add(m["ticker"])
                next_cursor = data.get("cursor")
                if not next_cursor or next_cursor == cursor:
                    break
                cursor = next_cursor
    for ticker in sorted(old_tickers):
        row = markets.get(ticker) or {}
        if not ticker.startswith("KXNBAGAME") or row.get("status") in ("settled", "finalized") or row.get("result") in ("yes", "no") or ticker in fresh:
            continue
        # Re-read known game tickers that disappeared from the open listing.
        data, rec = api.call("/markets/" + ticker)
        raw = data.get("market") if isinstance(data, dict) else None
        if rec["status"] == 200 and raw:
            markets[ticker] = normalize(raw, rec["retrieved_at"], rec["url"])
            fresh.add(ticker)
    for row in list(markets.values()):
        if row.get("event_ticker") and row["event_ticker"] not in events:
            events[row["event_ticker"]] = event_record({"event_ticker": row["event_ticker"], "series_ticker": row.get("series_ticker")}, row.get("retrieved_at"))
    active = [m for m in markets.values() if m.get("status") not in ("settled", "finalized", "closed") and m.get("result") not in ("yes", "no") and m.get("ticker") in fresh]
    games = [m for m in active if m.get("series_ticker") == "KXNBAGAME"]
    others = [m for m in active if m.get("series_ticker") != "KXNBAGAME"]
    games.sort(key=lambda m: (game_date(m.get("ticker")), -(m.get("volume") or 0), -(m.get("open_interest") or 0)))
    others.sort(key=lambda m: (-(m.get("volume") or 0), -(m.get("open_interest") or 0)))
    active = games[:20] + others[:8]
    for row in active:
        ticker = row["ticker"]
        data, rec = api.call("/markets/" + ticker + "/orderbook", {"depth": 10})
        if rec["status"] == 200:
            books[ticker] = orderbook(data, ticker, rec["retrieved_at"], rec["url"])
            yes = books[ticker]["yes_bids"]
            no = books[ticker]["no_bids"]
            if yes and row.get("yes_bid") is None:
                row["yes_bid"] = yes[-1][0]
            if no and row.get("yes_ask") is None:
                row["yes_ask"] = round(1 - no[-1][0], 4)
        if row.get("last_price") not in (None, 0):
            p = point(ticker, row.get("retrieved_at"), row["last_price"], row["source_url"], "quote")
            if p:
                merge_points(history, ticker, [p])
    end = int(datetime.now(timezone.utc).timestamp())
    for row in active[:8]:
        ticker = row["ticker"]
        series = row.get("series_ticker") or ticker.split("-", 1)[0]
        path = f"/series/{series}/markets/{ticker}/candlesticks"
        data, rec = api.call(path, {"start_ts": end - 6 * 3600, "end_ts": end, "period_interval": 1})
        if rec["status"] == 200:
            points = candle_points(ticker, data, api.base)
            if points:
                merge_points(history, ticker, points)
                continue
        data, rec = api.call(path, {"start_ts": end - 7 * 86400, "end_ts": end, "period_interval": 60})
        if rec["status"] == 200:
            merge_points(history, ticker, candle_points(ticker, data, api.base))
    return markets, events, books, [], api.calls, "live" if fresh else "historical_snapshot"


def build(output, offline=False, probe_orders=False):
    output = Path(output)
    old = read(output / "live.json", {}) or {}
    history_doc = read(output / "history.json", {}) or {}
    history = history_doc.get("points", {}) if isinstance(history_doc, dict) else {}
    history = {k: list(v) for k, v in history.items() if isinstance(v, list)}
    if offline:
        markets, events, books, sources = offline_sources(history)
        calls = []
        mode = "historical_snapshot"
    else:
        markets, events, books, sources, calls, mode = live_sources(history, old)
    if not markets and old.get("markets"):
        markets = {m["ticker"]: m for m in old["markets"] if m.get("ticker")}
        events = {e["event_ticker"]: e for e in old.get("events", []) if e.get("event_ticker")}
        books = old.get("books", {})
        sources = old.get("sources", [])
        mode = "historical_snapshot"
    if not offline:
        # Seed verified historical settlements, mappings and chart points from
        # committed GitHub snapshots. Never replace a live quote with a fallback.
        historical_markets, historical_events, historical_books, historical_sources = offline_sources(history)
        for ticker, row in historical_markets.items():
            if row.get("result") in ("yes", "no") and ticker not in markets:
                markets[ticker] = row
        for ticker, ev in historical_events.items():
            if ticker not in events:
                if any(m.get("event_ticker") == ticker and m.get("result") in ("yes", "no") for m in markets.values()):
                    events[ticker] = ev
            elif ev.get("nba_source_url"):
                events[ticker].update({k: ev[k] for k in ("nba_source_url", "nba_game_id", "date", "away", "home") if ev.get(k)})
        for ticker, book in historical_books.items():
            books.setdefault(ticker, book)
        for source in historical_sources:
            if source not in sources:
                sources.append(source)
        for ev in old.get("events", []):
            if ev.get("nba_source_url") and ev.get("event_ticker") in events:
                events[ev["event_ticker"]].update({k: ev[k] for k in ("nba_source_url", "nba_game_id", "date", "away", "home") if ev.get(k)})
        for ticker, book in old.get("books", {}).items():
            books.setdefault(ticker, book)
    enrich_nba(markets, events)
    for ticker, row in list(markets.items()):
        book = books.get(ticker) or {}
        yes = book.get("yes_bids") or []
        no = book.get("no_bids") or []
        if yes and row.get("yes_bid_size") is None:
            row["yes_bid_size"] = yes[-1][1]
        if no and row.get("yes_ask_size") is None:
            row["yes_ask_size"] = no[-1][1]
        row["no_ask_size"] = row.get("yes_bid_size")
        if row.get("yes_bid") is not None and row.get("no_ask") is None:
            row["no_ask"] = round(1 - row["yes_bid"], 4)
        if row.get("no_bid") is not None and row.get("yes_ask") is None:
            row["yes_ask"] = round(1 - row["no_bid"], 4)
    for ticker, row in list(events.items()):
        group = [m for m in markets.values() if m.get("event_ticker") == ticker]
        row["market_count"] = len(group)
        row["resolved_count"] = sum(1 for m in group if m.get("result") in ("yes", "no"))
        if not row.get("title") and group:
            row["title"] = group[0].get("title") or ""
    # Do not retain a historical quote indefinitely; retain 14 days for review.
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS)
    for ticker in list(history):
        history[ticker] = [p for p in history[ticker] if parse_time(p.get("t")) and parse_time(p["t"]) >= cutoff][-MAX_HISTORY:]
        if not history[ticker]:
            del history[ticker]
    jumps = detect_jumps(history, markets)
    stamps = [m.get("retrieved_at") for m in markets.values() if m.get("retrieved_at")]
    stamps.extend(b.get("retrieved_at") for b in books.values() if b.get("retrieved_at"))
    latest = max(stamps, key=lambda s: parse_time(s) or datetime.min.replace(tzinfo=timezone.utc), default=None)
    status = {"generated_at": now(), "mode": mode, "latest_market_retrieved_at": latest, "market_count": len(markets),
              "event_count": len(events), "book_count": len(books), "history_tickers": len(history), "jump_count": len(jumps),
              "sources": sources, "calls": calls, "order_route_probe": []}
    if probe_orders and not offline:
        api = API()
        # Empty unsigned POST cannot place an order, but identifies whether the
        # route exists (401/403) or is explicitly gone (410/404).
        for path in ("/portfolio/events/orders", "/portfolio/orders"):
            _, rec = api.call(path, method="POST", body={})
            status["order_route_probe"].append(rec)
    save(output / "history.json", {"generated_at": status["generated_at"], "points": history})
    save(output / "live.json", {"generated_at": status["generated_at"], "mode": mode, "latest_market_retrieved_at": latest,
                               "markets": sorted(markets.values(), key=lambda m: (0 if m.get("series_ticker") == "KXNBAGAME" else 1, -(m.get("volume") or 0), m.get("ticker", ""))),
                               "events": sorted(events.values(), key=lambda e: (e.get("topic", ""), e.get("event_ticker", ""))), "books": books,
                               "jumps": jumps, "sources": sources, "source_url": BASE, "history_file": "data/market-terminal/history.json"})
    save(output / "status.json", status)
    print(f"mode={mode} markets={len(markets)} events={len(events)} books={len(books)} history_tickers={len(history)} jumps={len(jumps)} latest={latest}")
    return 0 if mode == "live" or offline else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="reshape committed GitHub snapshots; never fetch or fabricate prices")
    parser.add_argument("--live", action="store_true", help="fetch public API (default; explicit for workflow logs)")
    parser.add_argument("--output", default=str(ROOT / "data/market-terminal"))
    parser.add_argument("--probe-order-routes", action="store_true", help="unsigned empty POSTs only; cannot place an order")
    args = parser.parse_args()
    return build(args.output, offline=args.offline, probe_orders=args.probe_order_routes)


if __name__ == "__main__":
    raise SystemExit(main())
