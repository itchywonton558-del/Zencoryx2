"""Public multi-sport price+time capture (read-only, unauthenticated).

Purpose
-------
The lab needs price *and* time for every sport the exchange actually lists.
Until now only NBA had committed candlestick history. `series_probe.py`
proved (2026-12-19T00:07Z, control `KXNBAGAME` = EXISTS_OPEN) that the demo
exchange also serves open markets for:

    KXNFLGAME (70 open) · KXNFLTOTAL (200) · KXNFLSPREAD (200)
    KXNCAAFGAME (74) · KXNCAAFTOTAL (200)

This module turns that discovery into data: for each series with open
markets it fetches the market book and 1-minute candlestick closes, and
writes one JSON file per series under `multisport/data/captures/`.

Guarantees
----------
  * GET only, public routes, no key, no signature, no order endpoint.
  * Nothing is interpolated: a candlestick without `end_period_ts` or
    `price.close_dollars` is skipped, never filled.
  * Every HTTP attempt is recorded with its status so an empty result is
    distinguishable from a failed request.
  * Bounded work: at most `MAX_MARKETS_PER_SERIES` tickers per series and a
    fixed lookback window, so a scheduled run cannot fan out.

Sources
-------
  https://docs.kalshi.com/api-reference/market/get-markets
  https://docs.kalshi.com/api-reference/market/get-market-candlesticks
  https://external-api.demo.kalshi.co/trade-api/v2
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
CAPTURES = DATA / "captures"
PROBE = DATA / "series_probe.json"
DEFAULT_BASE = "https://external-api.demo.kalshi.co/trade-api/v2"
MAX_MARKETS_PER_SERIES = 5
LOOKBACK_HOURS = 24
PERIOD_MINUTES = 1
TIMEOUT = 25


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _dollars(v):
    """Parse Kalshi fixed-point dollar strings; None when absent (never 0-filled)."""
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# Demo exchange throttles bursts (flagged F-32: HTTP 429 too_many_requests).
REQUEST_GAP = 1.0            # seconds between consecutive public GETs
RETRY_STATUSES = (429, 500, 502, 503, 504)
MAX_ATTEMPTS = 3
BACKOFF = (2.0, 5.0, 10.0)


def _sleep(seconds: float) -> None:  # indirection so tests never sleep
    if seconds > 0:
        time.sleep(seconds)


def get_json(url: str, timeout: int = TIMEOUT, attempts: int = MAX_ATTEMPTS,
             gap: float = REQUEST_GAP) -> tuple[int | None, dict, str | None]:
    """GET public JSON with polite pacing and bounded retries on 429/5xx.

    Returns (status, payload, error). A throttled series is reported as its
    real HTTP status — never as "no markets exist".
    """
    _sleep(gap)
    last_status: int | None = None
    last_error: str | None = None
    for attempt in range(attempts):
        req = urllib.request.Request(
            url,
            headers={"Accept": "application/json",
                     "User-Agent": "zencoryx-multisport-capture/1 (+paper research, no auth)"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", "replace")
                status = resp.status
            try:
                return status, json.loads(body), None
            except Exception as exc:
                return status, {}, f"JSONDecodeError: {exc}"
        except urllib.error.HTTPError as exc:
            last_status, last_error = exc.code, None
            if exc.code not in RETRY_STATUSES or attempt == attempts - 1:
                return exc.code, {}, None
            _sleep(BACKOFF[min(attempt, len(BACKOFF) - 1)])
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt == attempts - 1:
                return None, {}, last_error
            _sleep(BACKOFF[min(attempt, len(BACKOFF) - 1)])
    return last_status, {}, last_error


def opens_series(probe: dict) -> list[str]:
    """Series the probe measured as EXISTS_OPEN, control first. Pure."""
    out = []
    control = probe.get("control") or {}
    if control.get("verdict") == "EXISTS_OPEN" and control.get("series"):
        out.append(control["series"])
    for row in probe.get("probes") or []:
        if row.get("verdict") == "EXISTS_OPEN" and row.get("series") and row["series"] not in out:
            out.append(row["series"])
    return out


def parse_market(raw: dict) -> dict:
    """Normalise one market payload. Missing fields stay None."""
    bid, ask = _dollars(raw.get("yes_bid_dollars")), _dollars(raw.get("yes_ask_dollars"))
    return {
        "ticker": raw.get("ticker"),
        "series_ticker": raw.get("series_ticker"),
        "title": raw.get("title"),
        "status": raw.get("status"),
        "yes_bid": bid,
        "yes_ask": ask,
        "no_bid": _dollars(raw.get("no_bid_dollars")),
        "no_ask": _dollars(raw.get("no_ask_dollars")),
        "mid": round((bid + ask) / 2, 4) if bid is not None and ask is not None else None,
        "yes_bid_size": _dollars(raw.get("yes_bid_size_fp")),
        "yes_ask_size": _dollars(raw.get("yes_ask_size_fp")),
        "volume": _dollars(raw.get("volume_fp")),
        "volume_24h": _dollars(raw.get("volume_24h_fp")),
        "open_interest": _dollars(raw.get("open_interest_fp")),
        "close_time": raw.get("close_time"),
        "updated_time": raw.get("updated_time"),
    }


def parse_candles(payload: dict) -> list[list[int | float]]:
    """[[epoch_seconds, close_price], ...] sorted, gaps preserved. Pure."""
    pts: list[list[int | float]] = []
    for c in payload.get("candlesticks") or []:
        if not isinstance(c, dict):
            continue
        ts = c.get("end_period_ts")
        close = _dollars((c.get("price") or {}).get("close_dollars"))
        if ts is None or close is None:
            continue  # never interpolate a missing print
        pts.append([int(ts), close])
    pts.sort(key=lambda r: r[0])
    return pts


def capture_series(base: str, series: str, lookback_hours: int = LOOKBACK_HOURS,
                   max_markets: int = MAX_MARKETS_PER_SERIES,
                   period: int = PERIOD_MINUTES, timeout: int = TIMEOUT) -> dict:
    url = f"{base.rstrip('/')}/markets?" + urllib.parse.urlencode(
        {"series_ticker": series, "status": "open", "limit": 200})
    status, payload, err = get_json(url, timeout)
    markets = [parse_market(m) for m in (payload.get("markets") or []) if isinstance(m, dict)]
    markets = [m for m in markets if m.get("ticker")]
    # Rank by 24h volume then open interest; None sorts last, never treated as 0-volume alpha.
    ranked = sorted(markets, key=lambda m: (m.get("volume_24h") or -1, m.get("open_interest") or -1), reverse=True)
    end_ts = int(time.time())
    start_ts = end_ts - lookback_hours * 3600
    points: dict[str, list] = {}
    feed = []
    for m in ranked[:max_markets]:
        q = urllib.parse.urlencode({"start_ts": start_ts, "end_ts": end_ts, "period_interval": period})
        c_url = f"{base.rstrip('/')}/series/{series}/markets/{m['ticker']}/candlesticks?{q}"
        c_status, c_payload, c_err = get_json(c_url, timeout)
        pts = parse_candles(c_payload) if c_status == 200 else []
        if pts:
            points[m["ticker"]] = pts
        feed.append({"ticker": m["ticker"], "http_status": c_status,
                     "points": len(pts), "error": c_err, "url": c_url,
                     "state": "MEASURED" if pts else ("THROTTLED" if c_status in RETRY_STATUSES else "NO_PRINTS")})
    return {
        "series": series,
        "retrieved_at": now_iso(),
        "base_url": base,
        "authenticated": False,
        "orders_placed": 0,
        "window": {"start_ts": start_ts, "end_ts": end_ts,
                   "lookback_hours": lookback_hours, "period_minutes": period},
        "markets_http_status": status,
        "markets_error": err,
        "markets_count": len(markets),
        "markets": markets,
        "series_points": points,
        "candlestick_feed": feed,
        "points_total": sum(len(v) for v in points.values()),
        "throttled_tickers": sum(1 for f in feed if f.get("state") == "THROTTLED"),
    }


def summarize_capture(cap: dict) -> dict:
    """Compact per-series row for dashboard.json (pure)."""
    pts = cap.get("series_points") or {}
    all_ts = [p[0] for v in pts.values() for p in v]
    return {
        "series": cap.get("series"),
        "retrieved_at": cap.get("retrieved_at"),
        "market_count": cap.get("markets_count"),
        "tickers_with_history": len(pts),
        "points": cap.get("points_total"),
        "first_ts": min(all_ts) if all_ts else None,
        "last_ts": max(all_ts) if all_ts else None,
        "markets_http_status": cap.get("markets_http_status"),
        "throttled_tickers": cap.get("throttled_tickers"),
        "state": (
            "MEASURED" if cap.get("points_total")
            else ("THROTTLED_HTTP_%s" % cap.get("markets_http_status")
                  if cap.get("markets_http_status") in RETRY_STATUSES
                  else "NO_HISTORY")
        ),
    }


def run(base: str = DEFAULT_BASE, lookback_hours: int = LOOKBACK_HOURS,
        max_markets: int = MAX_MARKETS_PER_SERIES, period: int = PERIOD_MINUTES) -> dict:
    probe = {}
    try:
        probe = json.loads(PROBE.read_text(encoding="utf-8"))
    except Exception:
        probe = {}
    series_list = opens_series(probe) or ["KXNBAGAME"]
    CAPTURES.mkdir(parents=True, exist_ok=True)
    rows = []
    for series in series_list:
        cap = capture_series(base, series, lookback_hours, max_markets, period)
        (CAPTURES / f"{series}.json").write_text(json.dumps(cap, separators=(",", ":")), encoding="utf-8")
        rows.append(summarize_capture(cap))
    index = {"generated_at": now_iso(), "base_url": base, "series": rows,
             "lookback_hours": lookback_hours, "period_minutes": period,
             "max_markets_per_series": max_markets}
    (CAPTURES / "index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    return index


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Capture public Kalshi price+time by series (read-only).")
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--lookback-hours", type=int, default=LOOKBACK_HOURS)
    ap.add_argument("--max-markets", type=int, default=MAX_MARKETS_PER_SERIES)
    ap.add_argument("--period", type=int, default=PERIOD_MINUTES)
    args = ap.parse_args(argv)
    index = run(args.base, args.lookback_hours, args.max_markets, args.period)
    for r in index["series"]:
        print(f"{r['series']:16} markets={r['market_count']:>4} tickers={r['tickers_with_history']:>3} points={r['points']}")
    total = sum(r["points"] or 0 for r in index["series"])
    print(f"captured {total} points across {len(index['series'])} series -> {CAPTURES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
