"""Official Kalshi demo feed adapter.

`get_feed()` historically returned the raw `KalshiClient` in live-demo mode,
but every consumer (prediction pipeline, market matcher, backtest, settle,
trade) expects the SimFeed interface. This adapter exposes that exact
interface backed by real Kalshi demo data:

  * get_events / get_event        -> sim-shaped event dicts (results=None:
    official events are not resolved here — no invented outcomes)
  * get_markets                   -> sim-shaped market dicts with `kind`
    (ticker-pattern moneyline / keyword classify) and `topic`
    (away@home, the pipeline's documented convention)
  * get_orderbook / candlesticks  -> unwrapped to the sim's flat shape
  * _markets                      -> ticker -> market dict incl. `result`
    for REAL settlement when Kalshi resolves a market (no `simulated` key,
    so the backtest labels these runs "live")
  * place_order/balances/positions -> passthrough (unsigned without a key)

Only markets whose kind can be determined without guessing are exposed;
moneyline markets are emitted for the HOME team only (the model prices
home-win probability; the away market is its complement).
"""
from __future__ import annotations

import re
from typing import Any

from ..market_match import classify_kind, tri_from_name
from .client import KalshiClient

_ML_TEAM_SUFFIX = re.compile(r"^[A-Z]{3}$")


class OfficialFeed:
    """SimFeed-compatible view over the live Kalshi demo API."""

    simulated = False

    def __init__(self, client: KalshiClient | None = None):
        self.client = client or KalshiClient()
        self.last_errors: list[dict] = []
        events_payload: dict = {}
        markets_payload: dict = {}
        try:
            events_payload = self.client.get_events(
                {"series_ticker": "KXNBAGAME", "status": "open", "limit": 200})
        except Exception as e:  # noqa: BLE001 — degrade to markets-only view
            self.last_errors.append({"endpoint": "GET /events", "error": str(e)})
        try:
            markets_payload = self.client.get_markets(limit=500)
        except Exception as e:  # noqa: BLE001
            self.last_errors.append({"endpoint": "GET /markets", "error": str(e)})
        self._events: dict[str, dict] = {}
        for e in events_payload.get("events") or []:
            t = e.get("ticker")
            if t:
                self._events[t] = self._shape_event(e)
        self._markets: dict[str, dict] = {}
        for m in markets_payload.get("markets") or []:
            shaped = self._shape_market(m)
            if shaped:
                self._markets[shaped["ticker"]] = shaped

    # ------------------------------------------------------------- shaping
    @staticmethod
    def _shape_event(e: dict) -> dict:
        return {
            "event_ticker": e.get("ticker"),
            "title": e.get("title") or "",
            "series_ticker": e.get("series_ticker") or "KXNBAGAME",
            "status": e.get("status") or "open",
            "event_type": e.get("event_type") or "single_game",
            "category": e.get("category") or "basketball",
            "sub_category": e.get("sub_category") or "nba",
            "open_time": e.get("open_time"),
            "close_time": e.get("close_time"),
            "results": None,  # official events: never invented here
            "official": True,
        }

    def _shape_market(self, m: dict) -> dict | None:
        ticker = m.get("ticker") or ""
        et = m.get("event_ticker") or ""
        ev = self._events.get(et, {})
        title = ev.get("title", "")
        # kind: KXNBAGAME game tickers embed a date segment (e.g. -26DEC16)
        # that trips the spread regex, so game events are classified by their
        # suffix only: a bare 3-letter team = per-team moneyline; anything
        # else is skipped (never guessed — spread/total tickers get added
        # here once observed in the live feed). Non-game events go through
        # the keyword classifier on the title (no ticker: titles are clean).
        if et.startswith("KXNBAGAME-"):
            suffix = ticker.rsplit("-", 1)[-1]
            kind = "moneyline" if _ML_TEAM_SUFFIX.match(suffix) else None
        else:
            kind = classify_kind(title)
        if kind is None:
            return None  # never guess an unclassifiable market
        # moneyline: emit the HOME team's market only (model prices home win)
        away = home = None
        if " at " in title:
            a, h = title.split(" at ", 1)
            away, home = tri_from_name(a), tri_from_name(h)
        if kind == "moneyline":
            suffix = ticker.rsplit("-", 1)[-1]
            if not home or suffix != home:
                return None  # away-side complement: not model-priced
        topic = f"{et}/{away}@{home}" if away and home else f"{et}/"
        out = dict(m)
        out["kind"] = kind
        out["topic"] = topic
        out.setdefault("meta", {})
        # honest prices: skip markets without a quoted two-sided book
        if out.get("yes_bid") is None or out.get("yes_ask") is None:
            return None
        return out

    # -------------------------------------------------- SimFeed interface
    def get_events(self, limit: int = 50) -> dict:
        return {"events": list(self._events.values())[:limit],
                "official": True,
                "source": "Kalshi demo API (official market data)"}

    def get_event(self, event_ticker: str) -> dict:
        ev = self._events.get(event_ticker)
        if not ev:
            raise KeyError(event_ticker)
        ev = dict(ev)
        ev["markets"] = [m for m in self._markets.values()
                         if m.get("event_ticker") == event_ticker]
        return ev

    def get_markets(self, status: str | None = None, series_ticker: str | None = None,
                    event_ticker: str | None = None, limit: int = 100,
                    cursor: str | None = None) -> dict:
        rows = list(self._markets.values())
        if status and status != "resolved":
            rows = [m for m in rows
                    if m.get("status", "active") == "active" and not m.get("result")]
        if status == "resolved":
            rows = [m for m in rows if m.get("result")]
        if event_ticker:
            rows = [m for m in rows if m.get("event_ticker") == event_ticker]
        rows.sort(key=lambda m: -(m.get("volume") or 0))
        return {"markets": rows[:limit], "official": True,
                "source": "Kalshi demo API (official market data)"}

    def get_orderbook(self, ticker: str, depth: int | None = None) -> dict:
        book = self.client.get_orderbook(ticker)
        if isinstance(book, dict) and "orderbook" in book:
            book = dict(book["orderbook"])
        book = dict(book or {})
        for side in ("yes_bids", "yes_asks"):
            if depth and isinstance(book.get(side), list):
                book[side] = book[side][:depth]
        book["ticker"] = ticker
        return book

    def get_candlesticks(self, ticker: str, start_ts: int, end_ts: int,
                         period_interval: str = "1m") -> dict:
        return self.client.get_candlesticks(ticker, start_ts, end_ts,
                                            period_interval)

    # passthroughs used by trade/report
    def place_order(self, *a: Any, **kw: Any) -> Any:
        return self.client.place_order(*a, **kw)

    def get_balances(self) -> Any:
        return self.client.get_balances()

    def get_positions(self, limit: int = 200) -> Any:
        return self.client.get_positions(limit=limit)

    @property
    def authenticated(self) -> bool:
        return self.client.authenticated
