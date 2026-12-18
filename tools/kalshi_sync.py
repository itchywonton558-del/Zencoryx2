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
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kalshi.client import DEFAULT_BASES, KalshiClient, KalshiHTTPError  # noqa: E402

OUT_DIR = os.environ.get("KALSHI_OUT_DIR", "data/kalshi")
MAX_EVENT_DETAILS = int(os.environ.get("KALSHI_MAX_EVENT_DETAILS", "20"))
MAX_MARKET_DEEP = int(os.environ.get("KALSHI_MAX_MARKET_DEEP", "40"))
SLEEP_BETWEEN_CALLS = float(os.environ.get("KALSHI_SLEEP", "0.25"))

# NBA series fetched explicitly: the global /events?status=open list is capped
# at 4,000 events and dominated by non-game NBA series (KXSTATELEG*, KXNBARETIRE,
# ...), so KXNBAGAME game-winner events were never reached and latest_snapshot
# carried zero tradeable KXNBAGAME markets (paper_trade.py H1 could never fire).
# Series-scoped /markets is the reliable route (verified: mission/pipeline/
# kalshi_live.py and the settled-series fetch below use the same parameter).
NBA_OPEN_SERIES = ("KXNBAGAME", "KXNBATOTAL", "KXNBASPREAD", "KXNBAPTS")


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


def paginate(client: KalshiClient, path: str, params: dict, list_key: str,
             max_pages: int = 10) -> tuple[list, dict]:
    """Follow Kalshi's `cursor` pagination until exhausted."""
    items: list = []
    cursor = None
    last_prov = None
    for _ in range(max_pages):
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
            break
    return items, last_prov or {}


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
    events, prov = paginate(client, "/events",
                            {"limit": 200, "status": "open"}, "events", max_pages=20)
    manifest.append(write_artifact(f"{OUT_DIR}/events.json",
                                   {"count": len(events), "events": events}, prov or {}))

    # --------------------------------------------------- open NBA series markets
    # The 4,000-event global capture above is exhausted by non-game NBA series,
    # so pull open game markets by series_ticker (same parameter the mission
    # feed and the settled-series loop below rely on).
    series_open: list[dict] = []
    for series in NBA_OPEN_SERIES:
        try:
            sms, sp = paginate(client, "/markets",
                               {"limit": 200, "status": "open",
                                "series_ticker": series}, "markets", max_pages=10)
            series_open.extend(sms)
            manifest.append(write_artifact(
                f"{OUT_DIR}/open_series_{series}.json",
                {"count": len(sms), "markets": sms}, sp or {}))
            print(f"open series {series}: {len(sms)}")
        except KalshiHTTPError as exc:
            run_errors.append(f"open series {series}: {exc}")
        time.sleep(SLEEP_BETWEEN_CALLS)
    nba_events = [e for e in events if is_nba(e)]
    nba_events.sort(key=lambda e: (-(e.get("volume") or 0), -(e.get("open_interest") or 0)))
    print(f"open events: {len(events)}; NBA events: {len(nba_events)}")

    # Event detail (includes embedded markets) for top NBA events by volume.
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
    # Collect markets: series-scoped open markets first (they carry the actual
    # game contracts), then event-embedded detail, then the global fallback.
    markets: list[dict] = []
    seen_tickers: set[str] = set()
    for m in series_open:
        t = m.get("ticker")
        if t and t not in seen_tickers:
            seen_tickers.add(t)
            markets.append(m)
    for det in details:
        for m in det.get("markets") or []:
            t = m.get("ticker")
            if t and t not in seen_tickers:
                seen_tickers.add(t)
                markets.append(m)
    if not markets and nba_events:
        mlist, mprov = paginate(client, "/markets",
                               {"limit": 200, "status": "open"}, "markets", max_pages=10)
        markets = [m for m in mlist if is_nba({"event_ticker": m.get("event_ticker", ""),
                                               "title": m.get("title", "")})] or mlist
        manifest.append(write_artifact(f"{OUT_DIR}/markets_open.json",
                                       {"count": len(markets), "markets": markets}, mprov or {}))
    def _num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return 0.0

    # Raw API market rows carry volume_fp/open_interest_fp (x100 fixed point);
    # fall back to plain volume/open_interest when a normalized row is mixed in.
    markets.sort(key=lambda m: (-_num(m.get("volume_fp") or m.get("volume")),
                                -_num(m.get("open_interest_fp") or m.get("open_interest"))))
    print(f"NBA markets collected: {len(markets)}")

    # ---- series-scoped OPEN game markets (BUGFIX, session arena/7d5520b3) ----
    # /events pagination caps at max_pages and the demo exchange serves 4,000+
    # open events, so tonight's game events (KXNBAGAME-*) sort past the cap and
    # were silently missing from the snapshot — the trading loop (H1/H5/H6) and
    # the order-path self-test saw zero game markets. series_ticker is a
    # supported /markets parameter (verified for status=settled below), so
    # fetch each game series directly and merge, dedupe by ticker.
    by_open = {m["ticker"]: m for m in markets if m.get("ticker")}
    game_event_tickers: set = set()
    for series in ("KXNBAGAME", "KXNBASPREAD", "KXNBATOTAL"):
        try:
            oms, op = paginate(client, "/markets",
                               {"limit": 200, "status": "open",
                                "series_ticker": series}, "markets", max_pages=25)
            for m in oms:
                if m.get("ticker") and m["ticker"] not in by_open:
                    by_open[m["ticker"]] = m
                if m.get("event_ticker"):
                    game_event_tickers.add(m["event_ticker"])
            manifest.append(write_artifact(
                f"{OUT_DIR}/open_series_{series}.json",
                {"count": len(oms), "markets": oms}, op or {}))
            print(f"open series {series}: {len(oms)}")
        except KalshiHTTPError as exc:
            run_errors.append(f"open series {series}: {exc}")
        time.sleep(SLEEP_BETWEEN_CALLS)
    if game_event_tickers:
        # Event details for the game events (titles + embedded markets) so the
        # snapshot's event list carries real titles instead of blanks.
        have_ev = {e.get("event_ticker") for e in nba_events}
        for et in sorted(game_event_tickers)[:MAX_EVENT_DETAILS]:
            if et in have_ev:
                continue
            try:
                data, p = client.get_event(et)
                ev = data.get("event", data)
                nba_events.append({"event_ticker": et,
                                   "title": ev.get("title"),
                                   "status": ev.get("status"),
                                   "volume": ev.get("volume"),
                                   "open_interest": ev.get("open_interest")})
                manifest.append(write_artifact(f"{OUT_DIR}/event_{et}.json",
                                               data, prov_dict(p)))
                for m in (data.get("markets") or []):
                    if m.get("ticker") and m["ticker"] not in by_open:
                        by_open[m["ticker"]] = m
            except KalshiHTTPError as exc:
                run_errors.append(f"event {et}: {exc}")
            time.sleep(SLEEP_BETWEEN_CALLS)
        markets = list(by_open.values())
        markets.sort(key=lambda m: (-(m.get("volume") or 0), -(m.get("open_interest") or 0)))
        nba_events.sort(key=lambda e: (-(e.get("volume") or 0), -(e.get("open_interest") or 0)))
        print(f"merged open game markets: NBA markets now {len(markets)}, "
              f"NBA events now {len(nba_events)}")

    # Orderbook + trade tape for the most liquid markets. Game-winner markets
    # (KXNBAGAME — the H1/H5/H6 trading universe) always come FIRST: the raw
    # volume sort buried them under hundreds of player-prop markets and the
    # snapshot ended up with zero game markets (BUGFIX session arena/7d5520b3).
    game_first = [m for m in markets if (m.get("ticker") or "").startswith("KXNBAGAME")]
    rest = [m for m in markets if not (m.get("ticker") or "").startswith("KXNBAGAME")]
    deep = (game_first[:80] + rest[:MAX_MARKET_DEEP])[:120]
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
        "settled_nba_market_count": len(nba_settled),
        "settled_with_result_count": len(settled_with_result),
        "events": [
            {"event_ticker": e.get("event_ticker"), "title": e.get("title"),
             "status": e.get("status"), "volume": e.get("volume"),
             "open_interest": e.get("open_interest"), "event_ticker_url":
                 f"https://kalshi.com/markets/{e.get('event_ticker','')}"}
            for e in nba_events[:50]
        ],
        "markets": [
            {"ticker": m.get("ticker"), "title": m.get("title"),
             "event_ticker": m.get("event_ticker"), "status": m.get("status"),
             # API fields are *_dollars (0-1 scale) / *_fp (x100 fixed point).
             "yes_bid": m.get("yes_bid_dollars"),
             "yes_ask": m.get("yes_ask_dollars"),
             "no_bid": m.get("no_bid_dollars"),
             "no_ask": m.get("no_ask_dollars"),
             "last_price": m.get("last_price_dollars"),
             # Kalshi fixed-point docs (2026-11-25): contract-quantity *_fp
             # fields are fixed-point strings with up to 2 decimals, i.e. the
             # value IS the contract count ("1.55" = 1.55 contracts). It is NOT
             # a x100 integer encoding — dividing by 100 made displayed depth
             # 100x too small and blocked H1's min_no_depth=50 gate forever.
             # Source: https://docs.kalshi.com/getting_started/fixed_point_migration
             "yes_bid_size": (float(m["yes_bid_size_fp"])
                             if m.get("yes_bid_size_fp") not in (None, "") else None),
             "yes_ask_size": (float(m["yes_ask_size_fp"])
                             if m.get("yes_ask_size_fp") not in (None, "") else None),
             # NO-ask depth == YES-bid depth (complementary books).
             "no_ask_size": (float(m["yes_bid_size_fp"])
                            if m.get("yes_bid_size_fp") not in (None, "") else None),
             "volume": (float(m["volume_fp"])
                       if m.get("volume_fp") not in (None, "") else None),
             "open_interest": (float(m["open_interest_fp"])
                              if m.get("open_interest_fp") not in (None, "") else None),
             "result": m.get("result"), "close_time": m.get("close_time"),
             "close_time_dollars_note": None}
            for m in deep
        ],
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
