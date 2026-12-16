"""Collect live Kalshi DEMO data for the market-efficiency lab.

Runs on a GitHub Actions runner (the authoring sandbox has no kalshi.co egress).
Public, unauthenticated endpoints only. Fail-soft: every per-market fetch records
its own status; a failed market never aborts the run and never becomes a fabricated row.

Outputs (written atomically under stratlab/data/):
  markets.json         settled + open KXNBAGAME market metadata (provenance-stamped)
  candles_hourly.json  full-life 1-hour candles for the sampled settled markets
  candles_minute.json  last-window 1-minute candles for a smaller subset
  orderbooks.json      top-of-book depth for open markets
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path

from .api import Client, DEMO_BASE, clamp_window, epoch, money

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "stratlab" / "data"

SERIES = "KXNBAGAME"
# Bounded, reproducible universe. Sample = most recent settled EVENTS (both markets each).
EVENT_SAMPLE = int(os.environ.get("STRATLAB_EVENT_SAMPLE", "100"))
MIN_MARKET_SAMPLE = int(os.environ.get("STRATLAB_MIN_SAMPLE", "50"))
MIN_WINDOW_S = int(os.environ.get("STRATLAB_MIN_WINDOW_S", str(6 * 3600)))
MAX_PAGES = int(os.environ.get("STRATLAB_MAX_PAGES", "14"))


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        json.dump(payload, f, indent=1, sort_keys=False, default=str)
    os.replace(tmp, path)


def prov(client: Client, url: str, extra: dict | None = None) -> dict:
    p = client.provenance()
    out = {"base_url": p["base_url"], "url": url, "method": "GET",
           "calls": p["calls"], "ok": p["ok"], "errors": p["errors"],
           "retrieved_at": p["retrieved_at"], "response_sha256": p["response_sha256"]}
    if extra:
        out.update(extra)
    return out


def to_points(payload: dict) -> list[list]:
    """Normalise a candlesticks payload.

    Row format: ``[ts, close, mid, yes_bid, yes_ask, mean, min, max]``.
    ``close`` is the last YES trade price; ``mid`` is the YES bid/ask midpoint;
    ``yes_bid``/``yes_ask`` are the YES quotes at the period close (needed for an
    executable NO price = 1 - yes_bid). ``None`` means the field was absent.
    """
    points: list[list] = []
    for c in payload.get("candlesticks", []) or []:
        ts = c.get("end_period_ts")
        price = c.get("price") or {}
        bid = (c.get("yes_bid") or {}).get("close_dollars")
        ask = (c.get("yes_ask") or {}).get("close_dollars")
        close = money(price.get("close_dollars"))
        if close is None:
            close = money(bid)
        if ts is None or close is None:
            continue
        b, a = money(bid), money(ask)
        mid = round((a + b) / 2, 4) if (b is not None and a is not None and a >= b) else None
        points.append([int(ts), close, mid, b, a, money(price.get("mean_dollars")),
                       money(price.get("min_dollars")), money(price.get("max_dollars"))])
    points.sort(key=lambda p: p[0])
    return points


def _ts_key(m: dict) -> int:
    return epoch(m.get("settlement_ts") or m.get("close_time") or "") or 0


def collect(out_dir: Path | None = None, *, verbose: bool = True) -> dict:
    out = out_dir or DATA
    out.mkdir(parents=True, exist_ok=True)
    client = Client(base=os.environ.get("STRATLAB_BASE", DEMO_BASE))

    status = client.exchange_status()
    if verbose:
        print(f"exchange/status http={status.status}")

    # ---- market metadata --------------------------------------------------------------
    settled = client.iter_markets(status="settled", series_ticker=SERIES, max_pages=MAX_PAGES)
    openm = client.iter_markets(status="open", series_ticker=SERIES, max_pages=MAX_PAGES)
    if verbose:
        print(f"settled={len(settled)} open={len(openm)}")

    # Group settled markets by event, most recent first.
    by_event: dict[str, list[dict]] = {}
    for m in settled:
        by_event.setdefault(m.get("event_ticker", ""), []).append(m)
    events = sorted(by_event.items(), key=lambda kv: max(_ts_key(m) for m in kv[1]), reverse=True)
    sampled_events = events[:EVENT_SAMPLE]

    markets_out = []
    for ev, ms in sampled_events:
        for m in ms:
            markets_out.append({
                "ticker": m.get("ticker"),
                "event_ticker": ev,
                "title": m.get("title"),
                "yes_sub_title": m.get("yes_sub_title"),
                "no_sub_title": m.get("no_sub_title"),
                "status": m.get("status"),
                "result": m.get("result") or "",
                "open_time": m.get("open_time"),
                "close_time": m.get("close_time"),
                "settlement_ts": m.get("settlement_ts"),
                "occurrence_datetime": m.get("occurrence_datetime"),
                "last_price_dollars": money(m.get("last_price_dollars")),
                "yes_bid_dollars": money(m.get("yes_bid_dollars")),
                "yes_ask_dollars": money(m.get("yes_ask_dollars")),
                "volume_fp": m.get("volume_fp"),
                "open_interest_fp": m.get("open_interest_fp"),
                "rules_primary": m.get("rules_primary"),
            })

    write_json(out / "markets.json", {
        "provenance": prov(client, f"{client.base}/markets?series_ticker={SERIES}",
                           {"settled_markets_fetched": len(settled),
                            "open_markets_fetched": len(openm),
                            "events_sampled": len(sampled_events)}),
        "markets": markets_out,
        "open_markets": [{"ticker": m.get("ticker"), "event_ticker": m.get("event_ticker"),
                          "title": m.get("title"), "yes_bid_dollars": money(m.get("yes_bid_dollars")),
                          "yes_ask_dollars": money(m.get("yes_ask_dollars")),
                          "last_price_dollars": money(m.get("last_price_dollars")),
                          "volume_fp": m.get("volume_fp"),
                          "open_interest_fp": m.get("open_interest_fp")}
                         for m in openm],
    })

    # ---- hourly candles over full market life ----------------------------------------
    hourly: dict[str, dict] = {}
    h_errors = []
    for ev, ms in sampled_events:
        for m in ms:
            tick = m.get("ticker")
            start = epoch(m.get("open_time")) or 0
            end = epoch(m.get("close_time") or m.get("settlement_ts")) or int(time.time())
            r = client.candlesticks(SERIES, tick, start, end, 60)
            if r.status != 200:
                h_errors.append({"ticker": tick, "status": r.status, "error": r.error})
                continue
            pts = to_points(r.body)
            if pts:
                hourly[tick] = {"event_ticker": ev, "points": pts}
    write_json(out / "candles_hourly.json", {
        "provenance": prov(client, f"{client.base}/series/{SERIES}/markets/{{ticker}}/candlesticks",
                           {"period_interval_minutes": 60,
                            "markets_requested": sum(len(ms) for _, ms in sampled_events),
                            "markets_with_points": len(hourly),
                            "errors": h_errors[:20], "error_count": len(h_errors)}),
        "series": hourly,
    })

    # ---- 1-minute candles for the last window before close ---------------------------
    minute: dict[str, dict] = {}
    m_errors = []
    # most recent markets first
    ordered = [(m.get("ticker"), ev, m) for ev, ms in sampled_events for m in ms]
    ordered = [t for t in ordered if t[0] in hourly]
    ordered.sort(key=lambda t: _ts_key(t[2]), reverse=True)
    for tick, ev, m in ordered[:MIN_MARKET_SAMPLE]:
        end = epoch(m.get("close_time") or m.get("settlement_ts")) or int(time.time())
        start = end - MIN_WINDOW_S
        r = client.candlesticks(SERIES, tick, start, end, 1)
        if r.status != 200:
            m_errors.append({"ticker": tick, "status": r.status, "error": r.error})
            continue
        pts = to_points(r.body)
        if pts:
            minute[tick] = {"event_ticker": ev, "points": pts}
    write_json(out / "candles_minute.json", {
        "provenance": prov(client, f"{client.base}/series/{SERIES}/markets/{{ticker}}/candlesticks",
                           {"period_interval_minutes": 1, "window_seconds": MIN_WINDOW_S,
                            "markets_requested": min(len(ordered), MIN_MARKET_SAMPLE),
                            "markets_with_points": len(minute),
                            "errors": m_errors[:20], "error_count": len(m_errors)}),
        "series": minute,
    })

    # ---- order books for open markets ------------------------------------------------
    books = {}
    b_errors = []
    for m in openm[:40]:
        tick = m.get("ticker")
        r = client.orderbook(tick, depth=10)
        if r.status != 200:
            b_errors.append({"ticker": tick, "status": r.status, "error": r.error})
            continue
        ob = r.body.get("orderbook_fp") or r.body.get("orderbook") or {}
        yes = [[money(p), c] for p, c in (ob.get("yes_dollars") or ob.get("yes") or [])]
        no = [[money(p), c] for p, c in (ob.get("no_dollars") or ob.get("no") or [])]
        books[tick] = {"event_ticker": m.get("event_ticker"), "yes": yes, "no": no,
                       "retrieved_at": r.retrieved_at}
    write_json(out / "orderbooks.json", {
        "provenance": prov(client, f"{client.base}/markets/{{ticker}}/orderbook",
                           {"markets_requested": min(len(openm), 40),
                            "books": len(books), "errors": b_errors[:20]}),
        "books": books,
    })

    summary = {
        "exchange_status": status.status,
        "settled_markets": len(settled),
        "open_markets": len(openm),
        "events_sampled": len(sampled_events),
        "hourly_markets": len(hourly),
        "minute_markets": len(minute),
        "books": len(books),
        "errors": len(h_errors) + len(m_errors) + len(b_errors),
        "calls": len(client.calls),
        "out_dir": str(out),
    }
    write_json(out / "collect_summary.json", {"summary": summary,
                                             "provenance": prov(client, f"{client.base}")})
    if verbose:
        print(json.dumps(summary, indent=1))
    return summary


if __name__ == "__main__":
    collect()
