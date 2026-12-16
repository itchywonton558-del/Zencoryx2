"""Kalshi DEMO live poller (public endpoints only, no credentials).

Runs inside the scheduled ``refresh.yml`` workflow. For every configured NBA
series it:

  1. lists the open markets (``GET /markets?series_ticker=...&status=open``),
  2. records one price tick per market (YES mid = (yes_bid + yes_ask) / 2 when
     the book is real; a 0.00/1.00 book has no mid and is never fabricated),
  3. stores the order-book ladder (``orderbook_fp``) for the most traded
     markets, up to ``MAX_BOOKS`` per run,
  4. flags |Δ mid| >= $0.10 between consecutive ticks of the same ticker as
     CONTEXT ONLY (no cause is claimed; the UI links verified pages),
  5. tracks resolution: ``status=settled`` markets carry ``result`` yes/no and
     ``settlement_value_dollars``; the demo exchange's own result is stored
     verbatim and labelled as a DEMO result (it is not an official NBA final).

Verified payload fields (GitHub Actions runner probes, 2026-12-16, public
demo API https://external-api.demo.kalshi.co/trade-api/v2):
  * market keys: ticker, event_ticker, title, yes_sub_title, no_sub_title,
    status, result, yes_bid_dollars, yes_ask_dollars, yes_bid_size_fp,
    yes_ask_size_fp, last_price_dollars, previous_price_dollars, volume_fp,
    volume_24h_fp, open_interest_fp, open_time, close_time,
    occurrence_datetime, updated_time, rules_primary, rules_secondary
  * orderbook: {"orderbook_fp": {"yes_dollars": [[price, count], ...],
                                 "no_dollars": [[price, count], ...]}}
    ascending price; best level is the LAST element.
  * settled markets: status == "finalized", result in {"yes", "no", ""},
    settlement_value_dollars "1.0000"/"0.0000".
  * series verified live: KXNBAGAME, KXNBATOTAL, KXNBASPREAD, KXNBAPTS,
    KXNBA2H (event ticker shape ``<SERIES>-<YYMONDD><AWAY><HOME>``).

Fail-closed: a failed HTTP call writes an error record and leaves previously
stored ticks/resolutions untouched -- nothing is inferred or interpolated.
"""
from __future__ import annotations

import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from .kalshi_client import KalshiDemo
from .util import load_json, now_iso  # now_iso is used by PollClient

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

JUMP = 0.10
MAX_BOOKS = 20            # order-book calls per run (one request each)
MAX_PAGES = 3             # list pages per series (200 markets per page)
MAX_TICKS = 2000          # hard cap on stored tick rows (change-only rows are compact)
MAX_TICK_AGE_H = 24       # prune ticks older than this many hours
SETTLED_PAGES = 2         # settled pages scanned per series per run
SETTLED_LIMIT = 200
OPEN_LIMIT = 200

# Series observed live on the demo exchange (runner probe 2026-12-16T07:24Z,
# GET /markets?series_ticker=KXNBAGAME&status=open -> 64 active markets, and
# GET /events?series_ticker=<series>&status=open for the other four).
# Used ONLY when data/kalshi_series_map.json lists no series, so the poller
# is not idle on an empty map. A configured map always takes precedence.
DEFAULT_SERIES = ["KXNBAGAME"]

SOURCE_URL = "https://external-api.demo.kalshi.co/trade-api/v2"


class PollClient(KalshiDemo):
    """KalshiDemo with a browser-like User-Agent on public GETs.

    The demo edge answers plain browser agents; a bare urllib agent can be
    refused. Only the public ``_pub`` GET path is overridden -- signed
    portfolio methods are inherited untouched and are never called here.
    """
    UA = "Mozilla/5.0 (compatible; nba-decision-lab-poller/1.0; public-demo-reads-only)"

    def _pub(self, path):
        req = urllib.request.Request(self.base + path,
                                     headers={"Accept": "application/json", "User-Agent": self.UA})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return {"ok": True, "retrieved_at": now_iso(), "url": self.base + path, "data": json.loads(r.read())}
        except Exception as e:  # noqa: BLE001 -- recorded verbatim in the poll errors
            return {"ok": False, "retrieved_at": now_iso(), "url": self.base + path, "error": f"{type(e).__name__}: {e}"}


def _fl(v):
    """Parse a Kalshi fixed-point string/number to float; None when absent."""
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_market(m):
    """One demo market object -> canonical row (values unchanged, renamed)."""
    yes_bid = _fl(m.get("yes_bid_dollars"))
    yes_ask = _fl(m.get("yes_ask_dollars"))
    last = _fl(m.get("last_price_dollars"))
    mid = None
    # A 0.00 bid / 1.00 ask pair is an empty book on this exchange, not a price.
    if yes_bid is not None and yes_ask is not None and yes_bid < yes_ask and yes_ask < 1.0:
        mid = round((yes_bid + yes_ask) / 2.0, 4)
    elif yes_bid is not None and yes_ask is not None and yes_bid == yes_ask and 0.0 < yes_bid < 1.0:
        mid = round(yes_bid, 4)
    return {
        "ticker": m.get("ticker"),
        "event_ticker": m.get("event_ticker"),
        "title": m.get("title"),
        "sub_title": m.get("yes_sub_title"),
        "no_sub_title": m.get("no_sub_title"),
        "status": m.get("status"),
        "result": m.get("result") or "",
        "yes_bid": yes_bid,
        "yes_ask": yes_ask,
        "yes_bid_size": _fl(m.get("yes_bid_size_fp")),
        "yes_ask_size": _fl(m.get("yes_ask_size_fp")),
        "last": last,
        "prev": _fl(m.get("previous_price_dollars")),
        "mid": mid,
        "volume": _fl(m.get("volume_fp")),
        "volume_24h": _fl(m.get("volume_24h_fp")),
        "open_interest": _fl(m.get("open_interest_fp")),
        "open_time": m.get("open_time"),
        "close_time": m.get("close_time"),
        "occurrence_datetime": m.get("occurrence_datetime"),
        "updated_time": m.get("updated_time"),
        "rules_primary": m.get("rules_primary"),
        # Kalshi's documented demo resolution text is the only settlement claim
        # recorded here; see the module docstring.
        "settlement_value_dollars": m.get("settlement_value_dollars"),
        "settlement_ts": m.get("settlement_ts"),
        "source_url": SOURCE_URL + "/markets/" + str(m.get("ticker", "")),
    }


def parse_orderbook(result):
    """KalshiDemo.orderbook() result -> level list in dollars/contracts.

    Levels are returned best-first as [{"price": float, "contracts": float}].
    The API orders levels ascending with the best bid last.
    """
    book = (result or {}).get("book") or {}

    def levels(raw):
        out = []
        for pair in raw or []:
            if isinstance(pair, (list, tuple)) and len(pair) >= 2:
                p, c = _fl(pair[0]), _fl(pair[1])
                if p is not None and c is not None:
                    out.append({"price": p, "contracts": c})
        out.reverse()
        return out

    yes_bids = levels(book.get("yes_bids"))
    no_bids = levels(book.get("no_bids"))
    best_yes_bid = yes_bids[0]["price"] if yes_bids else None
    best_no_bid = no_bids[0]["price"] if no_bids else None
    implied_yes_ask = round(1.0 - best_no_bid, 4) if best_no_bid is not None else None
    return {
        "yes_bids": yes_bids[:10],
        "no_bids": no_bids[:10],
        "best_yes_bid": best_yes_bid,
        "best_no_bid": best_no_bid,
        "implied_yes_ask": implied_yes_ask,
        "retrieved_at": (result or {}).get("retrieved_at"),
        "source_url": (result or {}).get("url"),
    }


def detect_jumps(history, threshold=JUMP):
    """history: [{ticker, ts, mid}] -> jumps |Δmid| >= threshold between
    consecutive ticks of one ticker. CONTEXT ONLY: no cause is claimed."""
    jumps = []
    by_t = {}
    for tick in history:
        if tick.get("mid") is None:
            continue
        by_t.setdefault(tick["ticker"], []).append(tick)
    for ticker, ticks in by_t.items():
        ticks = sorted(ticks, key=lambda x: x["ts"])
        for a, b in zip(ticks, ticks[1:]):
            d = b["mid"] - a["mid"]
            if abs(d) >= threshold - 1e-9:
                jumps.append({
                    "ticker": ticker,
                    "from": a["mid"], "to": b["mid"], "delta": round(d, 4),
                    "at": b["ts"], "at_iso": b.get("iso"),
                    "basis": "yes_mid",
                    "note": ("mid-price move >= $0.10 between consecutive demo polls "
                             "-- context to verify manually; causation NOT claimed"),
                })
    return jumps


def series_from_map(cfg):
    """Series to poll: configured series/tickers first, else verified default."""
    if not isinstance(cfg, dict):
        cfg = {}
    series = [s for s in (cfg.get("series_tickers") or []) if isinstance(s, str) and s]
    for t in cfg.get("tickers") or []:
        if isinstance(t, str) and t:
            series.append(t.split("-", 1)[0])
    seen, out = set(), []
    for s in series:
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out or list(DEFAULT_SERIES)


def _get_pages(cli, path, key, limit, max_pages):
    """Fetch a cursor-paginated demo list endpoint. Returns (rows, errors)."""
    rows, errors, cursor, pages = [], [], None, 0
    sep = "&" if "?" in path else "?"
    while pages < max_pages:
        q = f"{path}{sep}limit={limit}" + (f"&cursor={cursor}" if cursor else "")
        r = cli._pub(q)
        if not r.get("ok"):
            errors.append({"url": r.get("url"), "error": r.get("error"), "retrieved_at": r.get("retrieved_at")})
            break
        data = r.get("data") or {}
        rows += data.get(key) or []
        cursor = data.get("cursor") or None
        pages += 1
        if not cursor:
            break
    return rows, errors


def fetch_open_markets(cli, series):
    rows, errors = [], []
    for s in series:
        part, errs = _get_pages(cli, f"/markets?series_ticker={s}&status=open", "markets", OPEN_LIMIT, MAX_PAGES)
        rows += part
        errors += errs
    return rows, errors


def fetch_settled(cli, series):
    rows, errors = [], []
    for s in series:
        part, errs = _get_pages(cli, f"/markets?series_ticker={s}&status=settled", "markets", SETTLED_LIMIT, SETTLED_PAGES)
        rows += part
        errors += errs
    return rows, errors


def merge_resolutions(prev, settled_markets, retrieved_at):
    """Update ticker -> Kalshi DEMO resolution from settled market rows."""
    out = dict(prev or {})
    for m in settled_markets:
        ticker = m.get("ticker")
        result = m.get("result") or ""
        if not ticker or result not in ("yes", "no"):
            continue
        out[ticker] = {
            "ticker": ticker,
            "event_ticker": m.get("event_ticker"),
            "sub_title": m.get("yes_sub_title"),
            "result": result,                       # demo exchange result as reported
            "settlement_value_dollars": m.get("settlement_value_dollars"),
            "settlement_ts": m.get("settlement_ts"),
            "status": m.get("status"),
            "close_time": m.get("close_time"),
            "observed_at": retrieved_at,
            "source": "kalshi_demo_api",
            "note": ("Kalshi DEMO exchange result stored verbatim; not an official "
                     "NBA final -- reconcile on the NBA game page before any use"),
            "source_url": SOURCE_URL + "/markets/" + ticker,
        }
    return out


def prune_ticks(history, now_epoch, max_age_h=MAX_TICK_AGE_H, max_rows=MAX_TICKS):
    cutoff = now_epoch - max_age_h * 3600
    kept = [t for t in history if t.get("ts") is not None and t["ts"] >= cutoff]
    return kept[-max_rows:]


def poll_once(cli, series):
    """One poll: open markets + order books + settled results.

    Errors are tagged with the stage that produced them: ``list`` errors mean
    the market list itself could not be read (the poll is incomplete), while
    ``book`` errors only mean one ticker's ladder was unavailable and do not
    invalidate the price rows that were fetched.
    """
    open_raw, errors = fetch_open_markets(cli, series)
    errors = [dict(e, stage="list") for e in errors]
    markets = [parse_market(m) for m in open_raw]
    # Order books only for the most traded markets to bound API calls.
    ranked = sorted(markets, key=lambda r: (r.get("volume") or 0.0), reverse=True)
    books = {}
    for row in ranked[:MAX_BOOKS]:
        r = cli.orderbook(row["ticker"])
        if r.get("ok"):
            books[row["ticker"]] = parse_orderbook(r)
        else:
            errors.append({"url": r.get("url"), "error": r.get("error"),
                           "retrieved_at": r.get("retrieved_at"), "stage": "book", "ticker": row["ticker"]})
    settled_raw, settled_errors = fetch_settled(cli, series)
    errors += [dict(e, stage="list") for e in settled_errors]
    return {
        "polled_at": now_iso(),
        "series": series,
        "markets": markets,
        "books": books,
        "settled": settled_raw,
        "errors": errors,
    }


def _write_atomic(path, obj):
    """Write JSON via a temp file + os.replace so an interrupted scheduled run
    can never leave a half-written ticks.json behind."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def main():
    map_path = DATA / "kalshi_series_map.json"
    cfg = load_json(map_path) if map_path.exists() else {}
    series = series_from_map(cfg)
    source_from_map = bool((cfg or {}).get("series_tickers") or (cfg or {}).get("tickers"))

    ticks_file = DATA / "ticks.json"
    existing = load_json(ticks_file) if ticks_file.exists() else {}
    history = existing.get("ticks") or []
    resolutions = existing.get("resolutions") or {}

    cli = PollClient()
    snap = poll_once(cli, series)
    list_errors = [e for e in snap["errors"] if e.get("stage") == "list"]
    # A poll is complete only when the market list was read without a list-level
    # error. Per-ticker order-book misses are recorded but keep the price rows.
    ok = bool(snap["markets"]) and not list_errors

    now_iso_ts = snap["polled_at"]
    now_epoch = int(datetime.now(timezone.utc).timestamp())

    # Store a tick only when the mid changed vs the last stored tick for that
    # ticker (the first observation is always stored). A price path is
    # therefore a step function of REAL observed changes -- never interpolated
    # -- and the committed file stays small. Jump detection is unaffected:
    # consecutive stored values are the consecutive distinct prices.
    last_mid = {}
    for t in history:
        if t.get("mid") is not None:
            last_mid[t["ticker"]] = t["mid"]
    new_ticks = 0
    for row in snap["markets"]:
        mid = row.get("mid")
        if mid is None or not row.get("ticker"):
            continue
        prev = last_mid.get(row["ticker"])
        if prev is not None and abs(prev - mid) < 1e-9:
            continue
        history.append({"ticker": row["ticker"], "ts": now_epoch, "mid": mid, "iso": now_iso_ts,
                        "bid": row.get("yes_bid"), "ask": row.get("yes_ask")})
        last_mid[row["ticker"]] = mid
        new_ticks += 1

    history = prune_ticks(history, now_epoch)
    resolutions = merge_resolutions(resolutions, snap["settled"], now_iso_ts)

    ticks_payload = {
        "updated_at": now_iso_ts,
        "source_url": SOURCE_URL,
        "series": series,
        "series_source": "data/kalshi_series_map.json" if source_from_map else "verified default (runner probe 2026-12-16)",
        "basis": "tick.mid = (yes_bid_dollars + yes_ask_dollars) / 2 when the demo book is real; a 0.00/1.00 book has no mid",
        "ok": ok,
        "errors": snap["errors"],
        "list_errors": len(list_errors),
        "ticks": history,
        "jumps": detect_jumps(history),
        "resolutions": resolutions,
        "latest": {r["ticker"]: r for r in snap["markets"]},
        "books": snap["books"],
    }
    _write_atomic(ticks_file, ticks_payload)

    snapshot = {
        "polled_at": now_iso_ts,
        "source_url": SOURCE_URL,
        "series": series,
        "series_source": ticks_payload["series_source"],
        "ok": ok,
        "markets_open": len(snap["markets"]),
        "books_captured": len(snap["books"]),
        "ticks_stored": len(history),
        "ticks_added": new_ticks,
        "jumps_stored": len(ticks_payload["jumps"]),
        "resolutions_stored": len(resolutions),
        "errors": snap["errors"],
        "markets": snap["markets"],
        "note": "" if ok else "Poll incomplete (see errors) -- previous ticks kept, nothing inferred.",
    }
    _write_atomic(DATA / "live_snapshot.json", snapshot)
    print(f"poll_kalshi: series={series} open={len(snap['markets'])} books={len(snap['books'])} "
          f"ticks={len(history)} jumps={len(ticks_payload['jumps'])} resolutions={len(resolutions)} errors={len(snap['errors'])}")


if __name__ == "__main__":
    main()
