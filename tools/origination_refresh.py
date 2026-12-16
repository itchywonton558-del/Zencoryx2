"""Normalise / fetch Kalshi demo quotes for the origination engine (public data only).

Two modes
---------
``--from-capture``
    Normalise the committed Actions capture in ``data/live-capture/`` into
    ``data/origination/market_quotes.json``. Used by the authoring sandbox (which
    has no outbound network) and by unit tests. The capture's own
    ``captured_at_utc``, REST base URL and per-market source URLs are preserved.

default (network)
    Fetch open NBA markets + order books straight from the Kalshi **demo** REST
    API (``https://external-api.demo.kalshi.co/trade-api/v2``) using only public
    endpoints — no API key, no authentication, no orders. Appends a price snapshot
    to ``data/origination/price_history.json`` and records pre-tip closings for
    calibration once markets settle.

Nothing here can place an order: only ``GET /markets`` and ``GET /markets/{t}/orderbook``
are called.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "origination"
QUOTES_PATH = OUT_DIR / "market_quotes.json"
HISTORY_PATH = OUT_DIR / "price_history.json"
CLOSINGS_PATH = OUT_DIR / "market_closings.json"
CAPTURE_DIR = ROOT / "data" / "live-capture"
DEMO_BASE = "https://external-api.demo.kalshi.co/trade-api/v2"
SERIES = ["KXNBAGAME", "KXNBATOTAL"]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _dollars(value: Any) -> Optional[float]:
    """Coerce a Kalshi fixed-point field to dollars."""
    if value is None:
        return None
    try:
        return round(float(value), 4)
    except (TypeError, ValueError):
        return None


def _price(market: Dict[str, Any], field: str) -> Optional[float]:
    """Read a price from either the ``*_dollars`` shape or the integer-cents shape.

    The demo API serves both across endpoints/versions: ``yes_bid_dollars: "0.40"``
    or ``yes_bid: 40``. Values greater than 1.5 in the non-dollar field are cents.
    """
    direct = _dollars(market.get(f"{field}_dollars"))
    if direct is not None:
        return direct
    raw = _dollars(market.get(field))
    if raw is None:
        return None
    return round(raw / 100.0, 4) if raw > 1.5 else raw


def normalise_from_capture() -> Dict[str, Any]:
    markets_path = CAPTURE_DIR / "kalshi_nba_markets.json"
    books_path = CAPTURE_DIR / "kalshi_orderbooks.json"
    if not markets_path.exists():
        raise SystemExit("data/live-capture/kalshi_nba_markets.json missing; run the live-capture job first")
    markets = json.loads(markets_path.read_text(encoding="utf-8"))
    books: Dict[str, Any] = {}
    if books_path.exists():
        book_payload = json.loads(books_path.read_text(encoding="utf-8"))
        for b in book_payload.get("books", []):
            books[b["market_ticker"]] = b
    captured_at = markets.get("captured_at_utc")
    quotes: List[Dict[str, Any]] = []
    for m in markets.get("markets", []):
        ticker = m.get("market_ticker")
        if not ticker:
            continue
        book = books.get(ticker, {})
        quotes.append(
            {
                "market_ticker": ticker,
                "event_ticker": m.get("event_ticker"),
                "series": m.get("series_ticker") or (m.get("event_ticker") or "").split("-")[0],
                "title": m.get("title"),
                "yes_sub_title": m.get("yes_sub_title"),
                "status": m.get("status"),
                "result": m.get("result"),
                "yes_bid": _dollars(m.get("yes_bid")),
                "yes_ask": _dollars(m.get("yes_ask")),
                "last_price": _dollars(m.get("last_price")),
                "volume": _dollars(m.get("volume")),
                "open_interest": _dollars(m.get("open_interest")),
                "close_time": m.get("close_time"),
                "floor_strike": m.get("floor_strike"),
                "contracts_at_yes_touch": _dollars(book.get("contracts_at_yes_touch"))
                or _dollars(m.get("yes_bid_size")),
                "yes_depth_within_5c": book.get("yes_depth_within_5c"),
                "no_depth_within_5c": book.get("no_depth_within_5c"),
                "retrieved_at": book.get("retrieved_at_utc") or captured_at,
                "source_url": book.get("source_url")
                or f"{DEMO_BASE}/markets/{ticker}",
                "capture_file": "data/live-capture/kalshi_nba_markets.json",
            }
        )
    return {
        "generated_at": _now(),
        "captured_at": captured_at,
        "source": "Kalshi demo REST (public endpoints) via data/live-capture",
        "rest_base": markets.get("rest_base") or DEMO_BASE,
        "mode": "from-capture",
        "capture_provenance": {
            "path": "data/live-capture/kalshi_nba_markets.json",
            "sha256": _sha256(markets_path),
            "captured_at_utc": captured_at,
            "orderbook_path": "data/live-capture/kalshi_orderbooks.json" if books_path.exists() else None,
        },
        "count": len(quotes),
        "quotes": quotes,
    }


def fetch_live(max_books: int = 60) -> Dict[str, Any]:
    """Live public fetch, seeded with the repository's committed capture.

    The demo exchange's event listing covers roughly 31 upcoming games (Dec 19–24 at
    the time of writing) and no longer exposes moneyline markets for the games
    tipping tonight, while the repository's ``probe.yml`` capture — same public
    endpoints, refreshed every few minutes — does. Seeding with that capture keeps
    tonight's slate priced, with per-row ``retrieved_at`` and ``source_url`` intact so
    the freshness gate still decides eligibility on real timestamps.
    """
    import requests  # imported lazily so the sandbox path needs no network stack

    session = requests.Session()
    session.headers.update({"User-Agent": "zencoryx2-origination/1.0 (research; public data)"})
    quotes: List[Dict[str, Any]] = []
    fetched_at = _now()
    seen: set = set()
    position: Dict[str, int] = {}
    seeded = 0
    try:
        captured = normalise_from_capture()
        for q in captured.get("quotes", []):
            if (q.get("status") or "").lower() in {"settled", "finalized", "closed"}:
                continue
            if q.get("market_ticker") and q["market_ticker"] not in seen:
                seen.add(q["market_ticker"])
                position[q["market_ticker"]] = len(quotes)
                quotes.append(q)
        seeded = len(quotes)
    except SystemExit:  # no capture on disk; live-only
        seeded = 0
    sources: List[str] = []

    def _collect(market: Dict[str, Any], series: str) -> bool:
        ticker = market.get("ticker")
        if not ticker:
            return False
        if (market.get("status") or "").lower() in {"settled", "finalized", "closed"}:
            return False
        if ticker in seen:
            # a live row supersedes the seeded capture row for the same contract
            existing = quotes[position[ticker]]
            if existing.get("capture_file") == "live fetch":
                return False
        else:
            seen.add(ticker)
        quote = (
            {
                "market_ticker": ticker,
                "event_ticker": market.get("event_ticker"),
                "series": market.get("series_ticker") or series,
                "title": market.get("title"),
                "yes_sub_title": market.get("yes_sub_title"),
                "status": market.get("status"),
                "result": market.get("result"),
                "yes_bid": _price(market, "yes_bid"),
                "yes_ask": _price(market, "yes_ask"),
                "last_price": _price(market, "last_price"),
                "volume": _dollars(market.get("volume_fp") or market.get("volume")),
                "open_interest": _dollars(market.get("open_interest_fp") or market.get("open_interest")),
                "close_time": market.get("close_time"),
                "floor_strike": market.get("floor_strike"),
                "retrieved_at": fetched_at,
                "source_url": f"{DEMO_BASE}/markets/{ticker}",
                "capture_file": "live fetch",
            }
        )
        if ticker in position:
            if quotes[position[ticker]].get("capture_file") == "live fetch":
                return False
            quotes[position[ticker]] = quote
            return True
        position[ticker] = len(quotes)
        quotes.append(quote)
        return True

    # Route 1 (authoritative): /events with nested markets. Plain /markets?series_ticker=
    # only returns a slice of the catalogue on the demo API — measured 439 rows across
    # 44 events, missing every moneyline market for the games tipping tonight.
    event_rows = 0
    route_counts: List[str] = []
    for series in SERIES:
        before_series = len(quotes)
        # Every status is queried: a series can return *some* markets under "active"
        # while the games tipping tonight sit under "open"/"unopened", so stopping at
        # the first non-empty status silently hides the live slate.
        for status in ("active", "open", "unopened"):
            added = 0
            cursor = None
            pages = 0
            while pages < 10:
                params = {
                    "series_ticker": series,
                    "status": status,
                    "with_nested_markets": "true",
                    "limit": 200,
                }
                if cursor:
                    params["cursor"] = cursor
                try:
                    r = session.get(f"{DEMO_BASE}/events", params=params, timeout=30)
                    if r.status_code != 200:
                        break
                    body = r.json() or {}
                except Exception:  # noqa: BLE001 - recorded via coverage, never fatal
                    break
                events = body.get("events") or []
                if not events:
                    break
                for ev in events:
                    for market in ev.get("markets") or []:
                        market.setdefault("event_ticker", ev.get("event_ticker"))
                        if _collect(market, series):
                            event_rows += 1
                            added += 1
                cursor = body.get("cursor")
                pages += 1
                if not cursor:
                    break
            route_counts.append(f"{series}/{status}: {added} rows")
    if event_rows:
        sources.append(f"{DEMO_BASE}/events?series_ticker=<series>&with_nested_markets=true")

    # Route 2 (fallback): plain series listing, used only when route 1 returned nothing.
    if not quotes:
        for series in SERIES:
            cursor = None
            for _ in range(10):
                params = {"series_ticker": series, "limit": 1000}
                if cursor:
                    params["cursor"] = cursor
                try:
                    r = session.get(f"{DEMO_BASE}/markets", params=params, timeout=30)
                    r.raise_for_status()
                    body = r.json() or {}
                except Exception:  # noqa: BLE001
                    break
                for market in body.get("markets") or []:
                    _collect(market, series)
                cursor = body.get("cursor")
                if not cursor:
                    break
        if quotes:
            sources.append(f"{DEMO_BASE}/markets?series_ticker=<series>")

    game_quotes = [q for q in quotes if q["series"] == "KXNBAGAME"]
    # nearest games first, so the slate that is actually about to tip gets order books
    game_quotes.sort(key=lambda q: (q.get("close_time") or "9999", -(_dollars(q.get("volume")) or 0.0)))
    for q in game_quotes[:max_books]:
        try:
            r = session.get(
                f"{DEMO_BASE}/markets/{q['market_ticker']}/orderbook", timeout=30
            )
            if r.status_code != 200:
                continue
            book = (r.json() or {}).get("orderbook_fp") or {}
            yes = [[float(p), float(c)] for p, c in (book.get("yes_dollars") or book.get("yes") or [])]
            no = [[float(p), float(c)] for p, c in (book.get("no_dollars") or book.get("no") or [])]
            yes.sort(key=lambda x: -(_dollars(x[0]) or 0.0))
            no.sort(key=lambda x: -(_dollars(x[0]) or 0.0))
            best_yes = yes[0][0] if yes else None
            best_no = no[0][0] if no else None
            q["yes_bid"] = best_yes
            q["yes_ask"] = round(1 - best_no, 4) if best_no is not None else q.get("yes_ask")
            q["contracts_at_yes_touch"] = yes[0][1] if yes else None
            q["yes_depth_within_5c"] = round(
                sum(c for p, c in yes if best_yes is not None and best_yes - p <= 0.05), 2
            ) if yes else None
            q["no_depth_within_5c"] = round(
                sum(c for p, c in no if best_no is not None and best_no - p <= 0.05), 2
            ) if no else None
            q["retrieved_at"] = _now()
            q["source_url"] = f"{DEMO_BASE}/markets/{q['market_ticker']}/orderbook"
        except Exception as exc:  # noqa: BLE001 - recorded, never fatal
            q["orderbook_error"] = str(exc)[:200]

    return {
        "generated_at": _now(),
        "captured_at": fetched_at,
        "source": "Kalshi demo REST (public endpoints, live fetch)",
        "endpoints": sources or [f"{DEMO_BASE}/markets"],
        "route_counts": route_counts,
        "rest_base": DEMO_BASE,
        "mode": "live",
        "count": len(quotes),
        "quotes": quotes,
    }



def _merge_candle_series(points: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Merge the committed Kalshi candlestick series (``desk/data/series.json``).

    The desk refresh job already archives real minute candles from
    ``GET /series/{series}/markets/{ticker}/candlesticks``. Re-using them gives the
    live board a real price path from the first build, instead of waiting for the
    second snapshot. Provenance is recorded per point.
    """
    path = ROOT / "desk" / "data" / "series.json"
    if not path.exists():
        return points
    payload = json.loads(path.read_text(encoding="utf-8"))
    seen = {(p["market_ticker"], p["t"]) for p in points}
    added = 0
    for ticker, row in (payload.get("series") or {}).items():
        for pt in row.get("points") or []:
            try:
                ts = int(pt[0])
                close = pt[1]
            except (TypeError, IndexError, ValueError):
                continue
            if close is None:
                continue
            iso = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")
            if (ticker, iso) in seen:
                continue
            points.append(
                {
                    "t": iso,
                    "market_ticker": ticker,
                    "event_ticker": "-".join(ticker.split("-")[:2]),
                    "price": float(close),
                    "source": "https://docs.kalshi.com/api-reference/market/get-market-candlesticks",
                    "capture_file": "desk/data/series.json",
                }
            )
            seen.add((ticker, iso))
            added += 1
    points.sort(key=lambda p: p["t"])
    print(json.dumps({"candle_series_merged": added, "candle_source": "desk/data/series.json"}))
    return points


def append_history(quotes: Dict[str, Any]) -> Dict[str, Any]:
    """Append one price point per market to the rolling history and record closings."""
    history: Dict[str, Any] = {"points": [], "source": "origination refresh snapshots"}
    if HISTORY_PATH.exists():
        history = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        history.pop("mode", None)
    points = history.get("points", [])
    t = quotes.get("captured_at") or quotes.get("generated_at")
    seen = {(p.get("market_ticker"), p.get("t")) for p in points}
    added = 0
    for q in quotes.get("quotes", []):
        price = q.get("last_price")
        if price is None and q.get("yes_bid") is not None and q.get("yes_ask") is not None:
            price = round((float(q["yes_bid"]) + float(q["yes_ask"])) / 2, 4)
        if price is None or not q.get("market_ticker"):
            continue
        key = (q["market_ticker"], t)
        if key in seen:
            continue
        points.append(
            {
                "t": t,
                "market_ticker": q["market_ticker"],
                "event_ticker": q.get("event_ticker"),
                "price": float(price),
                "source": q.get("source_url"),
            }
        )
        seen.add(key)
        added += 1
    points = _merge_candle_series(points)
    history["points"] = points[-60000:]
    history["updated_at"] = _now()
    history["count"] = len(history["points"])
    HISTORY_PATH.write_text(json.dumps(history, indent=1) + "\n", encoding="utf-8")

    closings: Dict[str, Any] = {"closings": {}, "calibration": {}}
    if CLOSINGS_PATH.exists():
        closings = json.loads(CLOSINGS_PATH.read_text(encoding="utf-8"))
    for q in quotes.get("quotes", []):
        if q.get("series") != "KXNBAGAME":
            continue
        if q.get("yes_bid") is None or q.get("yes_ask") is None:
            continue
        closings.setdefault("closings", {})[q["market_ticker"]] = {
            "market_prob": round((float(q["yes_bid"]) + float(q["yes_ask"])) / 2, 4),
            "retrieved_at": q.get("retrieved_at"),
            "source": q.get("source_url"),
            "event_ticker": q.get("event_ticker"),
            "team": q.get("yes_sub_title"),
            "result": q.get("result"),
        }
    closings["updated_at"] = _now()
    closings["count"] = len(closings["closings"])
    CLOSINGS_PATH.write_text(json.dumps(closings, indent=1) + "\n", encoding="utf-8")
    return {"points_appended": added, "history_points": len(history["points"]), "closings": closings["count"]}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--from-capture", action="store_true", help="normalise the committed Actions capture")
    ap.add_argument("--max-books", type=int, default=60)
    ap.add_argument("--no-history", action="store_true")
    args = ap.parse_args(argv)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        quotes = normalise_from_capture() if args.from_capture else fetch_live(args.max_books)
    except Exception as exc:  # noqa: BLE001
        if args.from_capture:
            raise
        print(f"live fetch failed ({exc}); falling back to committed capture", file=sys.stderr)
        quotes = normalise_from_capture()
        quotes["fallback_reason"] = str(exc)[:300]
    QUOTES_PATH.write_text(json.dumps(quotes, indent=1) + "\n", encoding="utf-8")
    stats = {"quotes": quotes["count"], "mode": quotes["mode"]}
    if not args.no_history:
        stats.update(append_history(quotes))
    print(json.dumps(stats, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
