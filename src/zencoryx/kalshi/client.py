"""Kalshi REST client with automatic offline fallback.

Every method first tries the live demo API; on any network failure it records
the failure (endpoint + source docs URL) in `last_errors` and raises
`KalshiOffline` so callers can switch to the clearly-labeled simulated feed.
"""
from __future__ import annotations

import json
import urllib.parse
from typing import Any

from ..config import kalshi_private_key_pem, load_kalshi_config
from .auth import auth_headers, load_private_key

# Official docs index for every endpoint family (used as source links in tables)
SOURCES = {
    "markets": "https://trading-api.readme.io/reference/getmarkets",
    "events": "https://trading-api.readme.io/reference/getevents",
    "orderbook": "https://trading-api.readme.io/reference/getmarketorderbook",
    "candlesticks": "https://trading-api.readme.io/reference/getmarketcandlesticks",
    "ticker": "https://trading-api.readme.io/reference/gettickers",
    "orders": "https://trading-api.readme.io/reference/postorders",
    "portfolio": "https://trading-api.readme.io/reference/getportfolio",
    "settlement": "https://kalshi.com/markets/settlement",
    "authentication": "https://trading-api.readme.io/reference/authentication",
    "fees": "https://kalshi.com/fees",
    "canvas": "https://pro.kalshi.com/canvas",
}


class KalshiOffline(RuntimeError):
    """Live Kalshi API unreachable; caller should fall back to sim feed."""


class KalshiClient:
    def __init__(self, base_url: str | None = None, timeout: float = 10.0):
        cfg = load_kalshi_config()
        self.cfg = cfg
        self.base_url = (base_url or cfg["demo_base_url"]).rstrip("/")
        self.timeout = timeout
        self.last_errors: list[dict] = []
        try:
            import requests  # lazy: tests/CI run without network deps
        except ImportError as e:
            raise KalshiOffline(
                "requests not installed — offline mode requires "
                "`pip install requests` (or run with the simulated feed)"
            ) from e
        self._session = requests.Session()
        self._session.headers.update({
            "User-Agent": "zencoryx2-research/0.1",
            "Accept": "application/json",
        })
        self._private_key = None
        pem = kalshi_private_key_pem()
        if pem:
            try:
                self._private_key = load_private_key(pem)
            except Exception as e:  # noqa: BLE001 — surfaced, never fatal offline
                self.last_errors.append({"endpoint": "auth", "error": f"key parse: {e}"})

    # ---------------------------------------------------------------- helpers
    @property
    def authenticated(self) -> bool:
        return self._private_key is not None

    def _request(self, method: str, path: str, params: dict | None = None,
                 body: dict | None = None, auth: bool = False) -> Any:
        url = self.base_url + path
        query = ""
        if params:
            query = "?" + urllib.parse.urlencode(sorted(
                (k, v) for k, v in params.items() if v is not None))
            url += query
        path_q = path + query
        data = json.dumps(body) if body is not None else ""
        headers = {"Content-Type": "application/json"}
        if auth:
            if not self._private_key:
                raise KalshiOffline("no private key configured (see src/zencoryx/config.py)")
            headers.update(auth_headers(self.cfg["key_id"], self._private_key,
                                        method, path_q, data))
        try:
            resp = self._session.request(method, url, data=data or None, headers=headers,
                                         timeout=self.timeout)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:  # noqa: BLE001
            self.last_errors.append({"endpoint": f"{method} {path}",
                                     "source": SOURCES.get("markets"),
                                     "error": str(e)})
            raise KalshiOffline(f"{method} {path}: {e}") from e

    # ---------------------------------------------------------- market data
    def get_markets(self, status: str | None = None, series_ticker: str | None = None,
                    event_ticker: str | None = None, limit: int = 100,
                    cursor: str | None = None) -> dict:
        return self._request("GET", "/markets", params={
            "status": status, "series_ticker": series_ticker,
            "event_ticker": event_ticker, "limit": limit, "cursor": cursor})

    def get_event(self, event_ticker: str) -> dict:
        return self._request("GET", f"/events/{event_ticker}")

    def get_events(self, params: dict | None = None) -> dict:
        return self._request("GET", "/events", params=params or {})

    def get_orderbook(self, ticker: str, depth: int | None = None) -> dict:
        return self._request("GET", f"/markets/{ticker}/orderbook", params={"depth": depth})

    def get_candlesticks(self, ticker: str, start_ts: int, end_ts: int,
                         period_interval: str = "1m") -> dict:
        """period_interval: '1m' | '1h' | '1d' per Kalshi candlesticks API."""
        return self._request("GET", f"/markets/{ticker}/candlesticks", params={
            "start_ts": start_ts, "end_ts": end_ts, "period_interval": period_interval})

    def get_ticker(self, ticker: str) -> dict:
        return self._request("GET", "/markets/ticker", params={"ticker": ticker})

    # ------------------------------------------------------------ trading
    def place_order(self, ticker: str, side: str, action: str, count: int,
                    price: int, order_type: str = "limit") -> dict:
        """side: 'yes'|'no'; action: 'buy'|'sell'; price in cents (1..99)."""
        return self._request("POST", "/orders", auth=True, body={
            "ticker": ticker, "side": side, "action": action,
            "type": order_type, "count": count, "price": price})

    def cancel_order(self, order_id: str) -> dict:
        return self._request("DELETE", f"/orders/{order_id}", auth=True)

    def get_positions(self, limit: int = 200) -> dict:
        return self._request("GET", "/portfolio/positions", auth=True,
                             params={"limit": limit})

    def get_balances(self) -> dict:
        return self._request("GET", "/portfolio/balance", auth=True)

    def get_trades(self, limit: int = 200) -> dict:
        return self._request("GET", "/portfolio/trades", auth=True, params={"limit": limit})
