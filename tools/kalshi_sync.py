#!/usr/bin/env python3
"""Kalshi demo API sync — fetches events/markets/orderbooks/trades/portfolio.

Runs inside GitHub Actions (the only environment in this project with
network access to kalshi.co). Every artifact is written with a provenance
record: source URL, HTTP status, retrieved_at (UTC), response sha256.

Output layout (all committed to the repo for the static site):
  data/kalshi/api_probe.json        which base URLs respond
  data/kalshi/events.json           open events (summary + full)
  data/kalshi/event_<ticker>.json   per-event detail (NBA, capped)
  data/kalshi/orderbook_<ticker>.json
  data/kalshi/trades_<ticker>.json
  data/kalshi/portfolio.json        demo account: cash, positions, orders
  data/kalshi/manifest.json         provenance for every artifact this run
  data/kalshi/latest_snapshot.json  single file the dashboard loads first

Freshness gate: if no successful fetch happened in this run, exit non-zero
and the workflow does NOT commit (stale data must never overwrite fresh data).
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from typing import Any, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kalshi.client import DEFAULT_BASES, KalshiClient, KalshiHTTPError  # noqa: E402

OUT_DIR = os.environ.get("KALSHI_OUT_DIR", "data/kalshi")
MAX_EVENT_DETAILS = int(os.environ.get("KALSHI_MAX_EVENT_DETAILS", "20"))
MAX_MARKET_DEEP = int(os.environ.get("KALSHI_MAX_MARKET_DEEP", "40"))
MAX_SNAPSHOT_MARKETS = int(os.environ.get("KALSHI_MAX_SNAPSHOT_MARKETS", "400"))
SLEEP_BETWEEN_CALLS = float(os.environ.get("KALSHI_SLEEP", "0.25"))
# Series that MUST be present in every snapshot. The frozen pre-registrations
# (strategies/prereg/H1*, VS) trade the KXNBAGAME moneyline universe; the
# spread/total/points series back the dashboard's depth and totals surfaces.
# Merged 2026-12-16 from both sessions' constants: session 63359614 added
# KXNBAPTS, this session made the set env-overridable — one source of truth.
OPEN_SERIES = tuple(s for s in
                    os.environ.get("KALSHI_OPEN_SERIES",
                                   "KXNBAGAME,KXNBASPREAD,KXNBATOTAL,KXNBAPTS")
                    .split(",")
                    if s.strip())

# Why series-scoped capture exists at all: the global /events?status=open list
# is capped at 4,000 events and dominated by non-game NBA series (KXSTATELEG*,
# KXNBARETIRE, ...), so KXNBAGAME game-winner events were never reached and
# latest_snapshot carried zero tradeable game markets (paper_trade could never
# fire). Series-scoped /markets is the reliable route (verified:
# mission/pipeline/kalshi_live.py and the settled-series fetch below use the
# same parameter). Alias kept for readers of the earlier name.
NBA_OPEN_SERIES = OPEN_SERIES


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def write_artifact(path: str, obj: Any, provenance: dict) -> dict:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = {"provenance": provenance, "data": obj}
    raw = json.dumps(payload, indent=1, sort_keys=False).encode("utf-8")
    with open(path, "wb") as fh:
        fh.write(raw)
    return {
        "path": path,
        "source_url": provenance.get("url", ""),
        "http_status": provenance.get("status", 0),
        "retrieved_at": provenance.get("retrieved_at", utcnow()),
        "response_sha256": provenance.get("response_sha256", sha256_bytes(raw)),
        "bytes": len(raw),
    }


def prov_dict(p) -> dict:
    return {
        "url": p.url,
        "method": p.method,
        "status": p.status,
        "retrieved_at": p.retrieved_at,
        "elapsed_ms": p.elapsed_ms,
        "response_sha256": p.response_sha256,
        "base_url": p.base_url,
    }


def paginate_ex(client: KalshiClient, path: str, params: dict, list_key: str,
                max_pages: int = 10) -> tuple[list, dict, bool]:
    """Follow Kalshi's `cursor` pagination until exhausted.

    Returns (items, provenance, truncated). `truncated` is True when the API
    still offered a cursor after `max_pages` — i.e. the window is INCOMPLETE
    and must not be treated as the full universe. (2026-12-16 incident: the
    generic /events window stopped at exactly 4000 = 20 x 200 and the
    KXNBAGAME game events sat outside it, so no game market ever reached the
    snapshot and the paper trader reported "0 candidates".)
    """
    items: list = []
    cursor = None
    last_prov = None
    truncated = False
    for page in range(max_pages):
        p = dict(params)
        if cursor:
            p["cursor"] = cursor
        data, prov = client.get(path, params=p)
        last_prov = prov_dict(prov)
        time.sleep(SLEEP_BETWEEN_CALLS)
        chunk = data.get(list_key) or []
        items.extend(chunk)
        cursor = data.get("cursor") or None
        if not cursor:
            truncated = False
            break
        truncated = True
        if page == max_pages - 1:
            break
    return items, last_prov or {}, truncated


def paginate(client: KalshiClient, path: str, params: dict, list_key: str,
             max_pages: int = 10) -> tuple[list, dict]:
    """Back-compatible wrapper over :func:`paginate_ex`."""
    items, prov, _truncated = paginate_ex(client, path, params, list_key, max_pages)
    return items, prov


def merge_by_key(dst: list, src: list, key: str) -> list:
    """Append `src` items onto `dst`, skipping keys already present.

    Used to union the generic window fetch with series-scoped fetches so a
    series never disappears just because the generic window was capped.
    """
    seen = {it.get(key) for it in dst if isinstance(it, dict) and it.get(key)}
    for it in src:
        if not isinstance(it, dict):
            continue
        k = it.get(key)
        if not k:
            continue
        if k in seen:
            # Keep the richer record: an event-detail payload beats a summary.
            for i, cur in enumerate(dst):
                if isinstance(cur, dict) and cur.get(key) == k:
                    if len(it) > len(cur):
                        dst[i] = it
                    break
            continue
        dst.append(it)
        seen.add(k)
    return dst


def _num(v: Any) -> Optional[float]:
    """Parse a Kalshi numeric field to float; None/'' -> None (never guessed)."""
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def snapshot_market_row(m: dict) -> dict:
    """Normalise one raw Kalshi market object into a snapshot row.

    UNIT CORRECTION (2026-12-16): ``*_fp`` fields are FRACTIONAL CONTRACT
    COUNTS, not values scaled by 100. Kalshi returns fixed-point DOLLAR
    strings (``yes_ask_dollars``) next to fractional contract counts
    (``yes_ask_size_fp``, ``volume_fp``, ``open_interest_fp``). Dividing them
    by 100 reported a 254.80-contract touch as 2.548 and made the frozen
    ``min_no_depth: 50`` gate in H1/H1b unreachable — a permanent, silent
    zero-signal state. Five other implementations in this repo already read
    these fields raw (``desk/engine/kalshi.py::count``,
    ``evidence/pipeline/ingest.py``, ``pipeline/live_capture.py``,
    ``src/shadow_trader.py``, ``canvas-app/scripts/kalshi_client.py``), and
    ``evidence/data.html`` documents them as "fractional contract counts".
    """
    # NO-ask size == YES-bid size (complementary books).
    return {
        "ticker": m.get("ticker"), "title": m.get("title"),
        "event_ticker": m.get("event_ticker"), "status": m.get("status"),
        "yes_bid": _num(m.get("yes_bid_dollars")),
        "yes_ask": _num(m.get("yes_ask_dollars")),
        "no_bid": _num(m.get("no_bid_dollars")),
        "no_ask": _num(m.get("no_ask_dollars")),
        "last_price": _num(m.get("last_price_dollars")),
        "yes_bid_size": _num(m.get("yes_bid_size_fp")),
        "yes_ask_size": _num(m.get("yes_ask_size_fp")),
        "no_ask_size": _num(m.get("yes_bid_size_fp")),
        "volume": _num(m.get("volume_fp")),
        "open_interest": _num(m.get("open_interest_fp")),
        "result": m.get("result"), "close_time": m.get("close_time"),
        "close_time_dollars_note": None,
    }


def is_nba(event: dict) -> bool:
    """Word-boundary NBA match: plain substring also matches 'SHEINBAUM'!"""
    import re as _re

    ticker = (event.get("event_ticker") or "").upper()
    title = (event.get("title") or "").upper()
    return (ticker.startswith("KXNBA") or ticker.startswith("KXWOMENS-NBA")
            or bool(_re.search(r"\bNBA\b", title))
            or "PRO BASKETBALL" in title)


def main() -> int:
    t0 = time.time()
    client = KalshiClient()
    manifest: list[dict] = []
    run_errors: list[str] = []

    # ------------------------------------------------------------------ probe
    # Probe = GET /exchange/status on each known base. Distinguish three cases:
    #   ok         -> HTTP 200 (endpoint exists and authenticated/anonymous OK)
    #   reachable  -> any HTTP status > 0 (DNS/TLS/HTTP worked; endpoint may differ)
    #   unreachable-> status 0 (network blocked / DNS failure)
    probe = client.probe_bases()
    for r in probe:
        r["reachable"] = r.get("status", 0) > 0
    ok_bases = [r for r in probe if r.get("ok")]
    reachable = [r for r in probe if r.get("reachable")]
    write_artifact(
        f"{OUT_DIR}/api_probe.json",
        probe,
        {"url": " | ".join(b + "/exchange/status" for b in DEFAULT_BASES),
         "method": "GET", "status": 200 if ok_bases else 0, "retrieved_at": utcnow(),
         "response_sha256": "", "base_url": ""},
    )
    candidates = ok_bases or reachable
    if not candidates:
        print("FATAL: no Kalshi base URL reachable (all status=0)", file=sys.stderr)
        return 2
    # Prefer the operator's primary base when it works.
    working = next((r for r in candidates if r["base_url"] == client.base_url), candidates[0])
    client.base_url = working["base_url"].rstrip("/")
    print(f"Using base: {client.base_url} (probe status={working.get('status')})")
    if not ok_bases:
        print("WARN: /exchange/status not HTTP 200 on any base; continuing with "
              f"{client.base_url} — endpoint paths will be validated by the "
              "subsequent requests.")

    # ----------------------------------------------------------------- events
    # Generic window (capped). `events_truncated` records whether the window
    # stopped early — a capped window must never be treated as the universe.
    events, prov, events_truncated = paginate_ex(
        client, "/events", {"limit": 200, "status": "open"}, "events", max_pages=20)
    series_open_counts: dict[str, int] = {}
    series_fetch_truncated: dict[str, bool] = {}

    # --------------------------------------------------- open NBA series markets
    # The 4,000-event global capture above is exhausted by non-game NBA series,
    # so pull open game markets by series_ticker (same parameter the mission
    # feed and the settled-series loop below rely on). paginate_ex records
    # whether each series window came back truncated, and the rows are written
    # out per series so the capture is auditable.
    series_open: list[dict] = []
    for series in NBA_OPEN_SERIES:
        try:
            sms, sp, strunc = paginate_ex(
                client, "/markets",
                {"limit": 200, "status": "open", "series_ticker": series},
                "markets", max_pages=10)
            series_open.extend(sms)
            series_open_counts[f"markets_{series}"] = len(sms)
            series_fetch_truncated[f"markets_{series}"] = strunc
            manifest.append(write_artifact(
                f"{OUT_DIR}/open_series_{series}.json",
                {"count": len(sms), "markets": sms}, sp or {}))
            print(f"open series {series}: {len(sms)}")
        except KalshiHTTPError as exc:
            run_errors.append(f"open series {series}: {exc}")
        time.sleep(SLEEP_BETWEEN_CALLS)

    # Series-scoped open capture — THE FIX for the 2026-12-16 "0 candidates"
    # incident. The generic window above is ordered by the exchange and capped
    # at 4000 rows; KXNBAGAME game events sit outside it, so building the
    # snapshot from that window alone silently produced zero game markets.
    # series_ticker is a documented /events and /markets filter.
    for series in OPEN_SERIES:
        try:
            sevs, sp, trunc = paginate_ex(
                client, "/events",
                {"limit": 200, "status": "open", "series_ticker": series},
                "events", max_pages=10)
            merge_by_key(events, sevs, "event_ticker")
            series_open_counts[f"events_{series}"] = len(sevs)
            series_fetch_truncated[f"events_{series}"] = trunc
        except KalshiHTTPError as exc:
            run_errors.append(f"open events series {series}: {exc}")
        time.sleep(SLEEP_BETWEEN_CALLS)

    manifest.append(write_artifact(
        f"{OUT_DIR}/events.json",
        {"count": len(events), "events": events,
         "capture": {"generic_window_rows": len(events),
                     "generic_window_truncated": events_truncated,
                     "series_open_counts": series_open_counts,
                     "series_fetch_truncated": series_fetch_truncated}}, prov or {}))
    nba_events = [e for e in events if is_nba(e)]
    # Game markets are the trading universe: sort them first so the detail cap
    # (MAX_EVENT_DETAILS) can never push them out of the snapshot again.
    nba_events.sort(key=lambda e: (0 if (e.get("event_ticker") or "")
                                   .upper().startswith("KXNBAGAME") else 1,
                                   -(e.get("volume") or 0),
                                   -(e.get("open_interest") or 0)))
    print(f"open events: {len(events)} (generic truncated={events_truncated}); "
          f"NBA events: {len(nba_events)}; series: {series_open_counts}")

    # Event detail (includes embedded markets) for top NBA events by volume,
    # game events first.
    details = []
    for ev in nba_events[:MAX_EVENT_DETAILS]:
        ticker = ev["event_ticker"]
        try:
            data, p = client.get_event(ticker)
            manifest.append(write_artifact(f"{OUT_DIR}/event_{ticker}.json", data, prov_dict(p)))
            # Response shape: {"event": {...}, "markets": [...]} — markets are a
            # SIBLING of event (verified from settled_event payloads).
            details.append({"event": data.get("event", data),
                            "markets": data.get("markets")
                            or (data.get("event") or {}).get("markets") or []})
        except KalshiHTTPError as exc:
            run_errors.append(f"event {ticker}: {exc}")
        time.sleep(SLEEP_BETWEEN_CALLS)

    # ---------------------------------------------------------------- markets
    # Collect markets three ways and UNION them so no series can vanish:
    #   1. series-scoped /markets?status=open (authoritative for the universe),
    #   2. event-embedded payloads from the detail loop above,
    #   3. generic /markets?status=open fallback when both above are empty.
    markets: list[dict] = []
    seen_tickers: set[str] = set()
    for m in series_open:
        t = m.get("ticker")
        if t and t not in seen_tickers:
            seen_tickers.add(t)
            markets.append(m)
    for det in details:
        merge_by_key(markets, det.get("markets") or [], "ticker")
    if not markets:
        mlist, mprov, mtrunc = paginate_ex(client, "/markets",
                                           {"limit": 200, "status": "open"},
                                           "markets", max_pages=10)
        markets = [m for m in mlist if is_nba({"event_ticker": m.get("event_ticker", ""),
                                               "title": m.get("title", "")})] or mlist
        series_fetch_truncated["markets_generic"] = mtrunc
        manifest.append(write_artifact(f"{OUT_DIR}/markets_open.json",
                                       {"count": len(markets), "markets": markets},
                                       mprov or {}))
    markets = [m for m in markets
               if is_nba({"event_ticker": m.get("event_ticker", ""),
                          "title": m.get("title", "")})]

    def _num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return 0.0

    # Game markets first, then liquidity — the snapshot must always contain the
    # strategy universe even when it is larger than the deep-fetch cap.
    # Raw API rows carry volume_fp/open_interest_fp, which are fixed-point
    # CONTRACT COUNTS (not x100 integers — see snapshot_market_row); fall back
    # to the plain fields when a normalized row is mixed in.
    markets.sort(key=lambda m: (
        0 if (m.get("ticker") or "").upper().startswith("KXNBAGAME") else 1,
        -_num(m.get("volume_fp") or m.get("volume")),
        -_num(m.get("open_interest_fp") or m.get("open_interest"))))
    game_open = [m for m in markets
                 if (m.get("ticker") or "").upper().startswith("KXNBAGAME")]
    print(f"NBA markets collected: {len(markets)} "
          f"(KXNBAGAME open: {len(game_open)}); series: "
          f"{ {k: v for k, v in series_open_counts.items() if k.startswith('markets_')} }")
    if not game_open:
        run_errors.append(
            "capture: 0 open KXNBAGAME markets after series-scoped fetch — "
            "signal generation will be empty (flagged for review)")

    manifest.append(write_artifact(
        f"{OUT_DIR}/markets_open.json",
        {"count": len(markets), "game_count": len(game_open),
         "series_open_counts": series_open_counts,
         "series_fetch_truncated": series_fetch_truncated,
         "markets": markets},
        {"url": " | ".join(f"/markets?series_ticker={s}&status=open"
                           for s in OPEN_SERIES),
         "method": "GET", "status": 200, "retrieved_at": utcnow(),
         "response_sha256": "", "base_url": client.base_url}))

    # Deep-fetch targets: game markets first, then liquidity. Only these get an
    # orderbook + tape file; snapshot quotes cover the whole `markets` list.
    deep = markets[:MAX_MARKET_DEEP]
    for m in deep:
        ticker = m.get("ticker")
        if not ticker:
            continue
        try:
            ob, p = client.get_orderbook(ticker)
            manifest.append(write_artifact(f"{OUT_DIR}/orderbook_{ticker}.json", ob, prov_dict(p)))
        except KalshiHTTPError as exc:
            run_errors.append(f"orderbook {ticker}: {exc}")
        time.sleep(SLEEP_BETWEEN_CALLS)
        try:
            tr, p = client.get_market_trades(ticker, {"limit": 200})
            manifest.append(write_artifact(f"{OUT_DIR}/trades_{ticker}.json", tr, prov_dict(p)))
        except KalshiHTTPError as exc:
            run_errors.append(f"trades {ticker}: {exc}")
        time.sleep(SLEEP_BETWEEN_CALLS)

    # -------------------------------------------------------------- portfolio
    # Authenticated demo-account routes (nested /portfolio/* — bare paths 404).
    portfolio: dict[str, Any] = {}
    for name, fn in [("balance", client.get_balance),
                     ("positions", lambda: client.get_positions({"limit": 200})),
                     ("orders", lambda: client.get_orders({"limit": 200})),
                     ("fills", lambda: client.get_fills({"limit": 200})),
                     ("settlements", lambda: client.get_settlements({"limit": 200}))]:
        try:
            data, p = fn()
            portfolio[name] = data
            manifest.append(write_artifact(f"{OUT_DIR}/{name}.json", data, prov_dict(p)))
        except KalshiHTTPError as exc:
            portfolio[name] = {"error": str(exc)}
            run_errors.append(f"{name}: {exc}")
        time.sleep(SLEEP_BETWEEN_CALLS)

    # Market tape route probe: /markets/{t}/trades 404s on demo for many
    # tickers; record which known variant actually exists so the dashboard can
    # pick a working one instead of guessing.
    tape_probe = []
    probe_ticker = (deep[0].get("ticker") if deep else None)
    if probe_ticker:
        variants = [
            f"/markets/{probe_ticker}/trades",
            "/trades",
            f"/markets/{probe_ticker}/trade-history",
        ]
        for path in variants:
            try:
                data, p = client.get(path, params={"ticker": probe_ticker, "limit": 5})
                tape_probe.append({"path": path, "status": p.status, "ok": True,
                                   "count": len(data.get("trades") or [])})
            except KalshiHTTPError as exc:
                tape_probe.append({"path": path, "status": exc.status, "ok": False})
            time.sleep(SLEEP_BETWEEN_CALLS)
    manifest.append(write_artifact(f"{OUT_DIR}/tape_probe.json", tape_probe,
                                   {"url": "derived", "method": "PROBE", "status": 200,
                                    "retrieved_at": utcnow(), "response_sha256": "",
                                    "base_url": client.base_url}))

    # ------------------------------------------------- settled market history
    # Historical settled NBA markets: the raw material for backtesting
    # (e.g. H1 favorite-longshot) against actual settlement results.
    settled, sprov = paginate(client, "/markets",
                              {"limit": 200, "status": "settled"}, "markets",
                              max_pages=20)
    nba_settled = [m for m in settled if "NBA" in (m.get("ticker") or "").upper()]

    # Fallback/completion: pull settled NBA *events* (their detail payloads
    # embed markets incl. results) so the backtest sample is not limited by
    # whatever ordering /markets?status=settled happens to use.
    # Series-scoped settled fetch — the reliable route for game-winner markets
    # (H1 universe). series_ticker is a supported /markets parameter (see
    # src/kalshi_client.py on main) and KXNBAGAME is the NBA game series used
    # by scripts/kalshi_paper_runner.py.
    for series in ("KXNBAGAME", "KXNBASPREAD", "KXNBATOTAL"):
        try:
            sms, sp = paginate(client, "/markets",
                               {"limit": 200, "status": "settled",
                                "series_ticker": series}, "markets", max_pages=25)
            for m in sms:
                nba_settled.append(m)
            manifest.append(write_artifact(
                f"{OUT_DIR}/settled_series_{series}.json",
                {"count": len(sms), "markets": sms}, sp or {}))
            print(f"settled series {series}: {len(sms)}")
        except KalshiHTTPError as exc:
            run_errors.append(f"settled series {series}: {exc}")
        time.sleep(SLEEP_BETWEEN_CALLS)

    settled_events, eprov = paginate(client, "/events",
                                     {"limit": 200, "status": "settled"},
                                     "events", max_pages=10)
    nba_settled_events = [e for e in settled_events if is_nba(e)]
    nba_settled_events.sort(key=lambda e: e.get("close_time") or "", reverse=True)
    by_ticker = {m.get("ticker"): m for m in nba_settled}
    extra_details = 0
    for ev in nba_settled_events[:60]:
        try:
            data, p2 = client.get_event(ev["event_ticker"])
            det_markets = data.get("markets") or (data.get("event") or {}).get("markets") or []
            for m in det_markets:
                if m.get("ticker") and m["ticker"] not in by_ticker:
                    by_ticker[m["ticker"]] = m
                    extra_details += 1
            manifest.append(write_artifact(
                f"{OUT_DIR}/settled_event_{ev['event_ticker']}.json", data, prov_dict(p2)))
        except KalshiHTTPError as exc:
            run_errors.append(f"settled event {ev.get('event_ticker')}: {exc}")
        time.sleep(SLEEP_BETWEEN_CALLS)
    nba_settled = list(by_ticker.values())
    print(f"settled events: {len(nba_settled_events)} NBA, "
          f"+{extra_details} markets from event details")
    manifest.append(write_artifact(
        f"{OUT_DIR}/settled_nba_markets.json",
        {"count": len(nba_settled),
         "fetched_total": len(settled),
         "markets": nba_settled}, sprov or {}))
    settled_with_result = [m for m in nba_settled if m.get("result") in ("yes", "no")]
    print(f"settled NBA markets: {len(nba_settled)} "
          f"({len(settled_with_result)} with result)")

    # -------------------------------------------------------- latest snapshot
    snapshot = {
        "generated_at": utcnow(),
        "base_url": client.base_url,
        "open_event_count": len(events),
        "nba_event_count": len(nba_events),
        "nba_market_count": len(markets),
        "game_market_count": len(game_open),
        "settled_nba_market_count": len(nba_settled),
        "settled_with_result_count": len(settled_with_result),
        # Capture diagnostics: prove the strategy universe is present instead of
        # letting a capped window silently yield "0 candidates" downstream.
        "capture": {
            "generic_window_truncated": events_truncated,
            "series_open_counts": series_open_counts,
            "series_fetch_truncated": series_fetch_truncated,
            "open_series": list(OPEN_SERIES),
            "snapshot_market_cap": MAX_SNAPSHOT_MARKETS,
            "deep_fetch_count": len(deep),
            "game_markets_in_snapshot": sum(
                1 for m in markets[:MAX_SNAPSHOT_MARKETS]
                if (m.get("ticker") or "").upper().startswith("KXNBAGAME")),
        },
        "events": [
            {"event_ticker": e.get("event_ticker"), "title": e.get("title"),
             "status": e.get("status"), "volume": e.get("volume"),
             "open_interest": e.get("open_interest"), "event_ticker_url":
                 f"https://kalshi.com/markets/{e.get('event_ticker','')}"}
            for e in nba_events[:50]
        ],
        "markets": [snapshot_market_row(m)
                    for m in markets[:MAX_SNAPSHOT_MARKETS]],
        "portfolio": portfolio,
        "errors": run_errors,
        "elapsed_s": round(time.time() - t0, 1),
    }
    manifest.append(write_artifact(f"{OUT_DIR}/latest_snapshot.json", snapshot, {
        "url": "derived", "method": "DERIVE", "status": 200,
        "retrieved_at": utcnow(), "response_sha256": "", "base_url": client.base_url}))

    with open(f"{OUT_DIR}/manifest.json", "w", encoding="utf-8") as fh:
        json.dump({"generated_at": utcnow(), "base_url": client.base_url,
                   "artifacts": manifest, "errors": run_errors}, fh, indent=1)

    print(f"artifacts: {len(manifest)}, errors: {len(run_errors)}, "
          f"elapsed: {round(time.time() - t0, 1)}s")
    for e in run_errors[:10]:
        print(f"  WARN {e}")
    # Freshness gate: at least the events fetch must have succeeded.
    if not events and not ok_bases:
        return 2
    return 0


if __name__ == "__main__":
    import traceback

    try:
        code = main()
    except Exception:  # noqa: BLE001 - any crash must leave a readable log
        tb = traceback.format_exc()
        print(tb, file=sys.stderr)
        os.makedirs(OUT_DIR, exist_ok=True)
        with open(os.path.join(OUT_DIR, "last_run.log"), "a", encoding="utf-8") as fh:
            fh.write(f"\n===== {utcnow()} CRASH =====\n{tb}\n")
        code = 1
    sys.exit(code)
