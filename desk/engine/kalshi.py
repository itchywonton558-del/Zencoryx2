"""Kalshi Trade API v2 client (demo-first).

Contracts verified against official docs during the 2026-12-16 session (see COORDINATION.md):
  * Auth: Ed25519 over ``timestamp_ms + METHOD + path_without_query``, base64 signature, headers
    ``KALSHI-ACCESS-KEY/SIGNATURE/TIMESTAMP``; 30 s timestamp tolerance.
    https://docs.kalshi.com/getting_started/api_keys
  * Demo REST base ``https://external-api.demo.kalshi.co/trade-api/v2``.
    https://docs.kalshi.com/getting_started/api_environments
  * Orders: ``POST /portfolio/events/orders`` with ``side`` in {bid, ask}, fixed-point ``count`` and
    ``price`` strings. Legacy ``/portfolio/orders`` writes were removed (410 Gone).
    https://docs.kalshi.com/api-reference/orders/create-order-v2
  * Order book: bids only, ``[price_dollars, count_fp]`` ascending, best bid last; implied YES ask =
    1 - best NO bid. https://docs.kalshi.com/getting_started/orderbook_responses
  * Candlesticks: ``GET /series/{series}/markets/{ticker}/candlesticks`` (1/60/1440-minute periods,
    seconds timestamps). https://docs.kalshi.com/api-reference/market/get-market-candlesticks

Nothing here writes secrets to disk or logs request headers.
"""
from __future__ import annotations

import base64
import time
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Iterator
from urllib.parse import urlparse

from . import http
from .config import KALSHI_ENV, KALSHI_KEY_ID, KALSHI_KEY_PEM, KALSHI_REST
from .util import count, money, now_iso


MAX_CANDLE_PERIODS = 4900  # documented hard limit is 5,000; stay under it


def clamp_window(start_ts: int, end_ts: int, period_interval: int = 1) -> tuple[int, int]:
    """Trim the start so a request never exceeds the documented period limit."""
    interval = max(1, int(period_interval))
    if (end_ts - start_ts) // interval > MAX_CANDLE_PERIODS:
        start_ts = end_ts - MAX_CANDLE_PERIODS * interval
    return int(start_ts), int(end_ts)


class KalshiError(RuntimeError):
    pass


class MissingCredentials(KalshiError):
    """Raised when an authenticated call is attempted without a key id / private key."""


class SignerUnavailable(KalshiError):
    """Raised when the `cryptography` package is not installed."""


# --------------------------------------------------------------------------------------------
# Signing
# --------------------------------------------------------------------------------------------
@dataclass
class Signer:
    key_id: str
    pem: str

    def __post_init__(self) -> None:
        try:
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        except Exception as exc:  # pragma: no cover - depends on install
            raise SignerUnavailable(
                "Ed25519 signing needs the 'cryptography' package (pip install cryptography)"
            ) from exc
        key = serialization.load_pem_private_key(self.pem.encode("utf-8"), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise KalshiError("expected an Ed25519 PKCS#8 private key")
        self._key = key

    def signature(self, method: str, url: str, timestamp_ms: str | None = None) -> tuple[str, str]:
        ts = timestamp_ms or str(int(time.time() * 1000))
        path = urlparse(url).path or "/"
        message = f"{ts}{method.upper()}{path}".encode("utf-8")
        sig = base64.b64encode(self._key.sign(message)).decode("ascii")
        return ts, sig

    def headers(self, method: str, url: str, timestamp_ms: str | None = None) -> dict[str, str]:
        ts, sig = self.signature(method, url, timestamp_ms)
        return {
            "KALSHI-ACCESS-KEY": self.key_id,
            "KALSHI-ACCESS-TIMESTAMP": ts,
            "KALSHI-ACCESS-SIGNATURE": sig,
            "Content-Type": "application/json",
        }


def signer_from_env() -> Signer:
    if not KALSHI_KEY_ID or not KALSHI_KEY_PEM:
        raise MissingCredentials(
            "KALSHI_API_KEY_ID and KALSHI_PRIVATE_KEY must be set (repository secrets in Actions)"
        )
    pem = KALSHI_KEY_PEM
    if "\\n" in pem and "BEGIN" in pem:
        pem = pem.replace("\\n", "\n")
    return Signer(KALSHI_KEY_ID, pem)


def verify_signature(signer: Signer, method: str, url: str, headers: dict[str, str]) -> bool:
    """Test helper: verify our own signature with the derived public key."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    pub = signer._key.public_key()
    assert isinstance(pub, Ed25519PublicKey)
    ts = headers["KALSHI-ACCESS-TIMESTAMP"]
    path = urlparse(url).path
    message = f"{ts}{method.upper()}{path}".encode("utf-8")
    try:
        pub.verify(base64.b64decode(headers["KALSHI-ACCESS-SIGNATURE"]), message)
        return True
    except Exception:
        return False


# --------------------------------------------------------------------------------------------
# Parsing helpers
# --------------------------------------------------------------------------------------------
def parse_orderbook(payload: dict) -> dict:
    """Normalise a ``/markets/{ticker}/orderbook`` payload into dollars and contract counts."""
    book = payload.get("orderbook_fp") or payload.get("orderbook") or {}
    yes = [[money(p), count(c)] for p, c in (book.get("yes_dollars") or book.get("yes") or [])]
    no = [[money(p), count(c)] for p, c in (book.get("no_dollars") or book.get("no") or [])]
    yes = [[p, c] for p, c in yes if p is not None and c is not None]
    no = [[p, c] for p, c in no if p is not None and c is not None]
    best_yes_bid = max((p for p, _ in yes), default=None)
    best_no_bid = max((p for p, _ in no), default=None)
    yes_ask = None if best_no_bid is None else round(1.0 - best_no_bid, 4)
    no_ask = None if best_yes_bid is None else round(1.0 - best_yes_bid, 4)
    yes_at_touch = None
    if best_yes_bid is not None:
        yes_at_touch = sum(c for p, c in yes if abs(p - best_yes_bid) < 1e-9)
    no_at_touch = None
    if best_no_bid is not None:
        no_at_touch = sum(c for p, c in no if abs(p - best_no_bid) < 1e-9)
    spread = None
    if best_yes_bid is not None and yes_ask is not None:
        spread = round(yes_ask - best_yes_bid, 4)
    return {
        "yes_bids": sorted(yes),
        "no_bids": sorted(no),
        "best_yes_bid": best_yes_bid,
        "best_yes_ask": yes_ask,
        "best_no_bid": best_no_bid,
        "best_no_ask": no_ask,
        "yes_spread": spread,
        "yes_contracts_at_touch": yes_at_touch,
        "no_contracts_at_touch": no_at_touch,
        "yes_depth_contracts": sum(c for _, c in yes),
        "no_depth_contracts": sum(c for _, c in no),
    }


def series_of(ticker: str) -> str:
    return ticker.split("-", 1)[0]


def normalize_market(raw: dict) -> dict:
    """Map a market object to the fields the dashboard consumes, keeping the source names."""
    price_ranges = raw.get("price_ranges") or []
    step = None
    if price_ranges:
        step = money(price_ranges[0].get("step"))
    yes_bid = money(raw.get("yes_bid_dollars"))
    yes_ask = money(raw.get("yes_ask_dollars"))
    spread = None
    if yes_bid is not None and yes_ask is not None and yes_ask > 0:
        spread = round(yes_ask - yes_bid, 4)
    return {
        "ticker": raw.get("ticker"),
        "event_ticker": raw.get("event_ticker"),
        "series_ticker": series_of(raw.get("ticker") or ""),
        "title": raw.get("title"),
        "yes_sub_title": raw.get("yes_sub_title"),
        "no_sub_title": raw.get("no_sub_title"),
        "status": raw.get("status"),
        "result": raw.get("result") or "",
        "open_time": raw.get("open_time"),
        "close_time": raw.get("close_time"),
        "expected_expiration_time": raw.get("expected_expiration_time"),
        "occurrence_datetime": raw.get("occurrence_datetime"),
        "settlement_ts": raw.get("settlement_ts"),
        "yes_bid": yes_bid,
        "yes_ask": yes_ask,
        "no_bid": money(raw.get("no_bid_dollars")),
        "no_ask": money(raw.get("no_ask_dollars")),
        "last_price": money(raw.get("last_price_dollars")),
        "previous_price": money(raw.get("previous_price_dollars")),
        "yes_bid_size": count(raw.get("yes_bid_size_fp")),
        "yes_ask_size": count(raw.get("yes_ask_size_fp")),
        "volume": count(raw.get("volume_fp")),
        "volume_24h": count(raw.get("volume_24h_fp")),
        "open_interest": count(raw.get("open_interest_fp")),
        "spread": spread,
        "price_step": step,
        "rules_primary": raw.get("rules_primary"),
        "rules_secondary": raw.get("rules_secondary"),
        "exchange_index": raw.get("exchange_index"),
        "updated_time": raw.get("updated_time"),
        "market_type": raw.get("market_type"),
        "strike_type": raw.get("strike_type"),
        "custom_strike": raw.get("custom_strike"),
        "mve_collection_ticker": raw.get("mve_collection_ticker"),
        "raw_updated_at": now_iso(),
    }


# --------------------------------------------------------------------------------------------
# Client
# --------------------------------------------------------------------------------------------
class KalshiClient:
    def __init__(self, *, env: str | None = None, signer: Signer | None = None,
                 min_interval_s: float = 0.12, timeout: float = 25.0) -> None:
        self.env = (env or KALSHI_ENV).lower()
        if self.env not in KALSHI_REST:
            raise KalshiError(f"unknown KALSHI_ENV {self.env!r}")
        self.base = KALSHI_REST[self.env].rstrip("/")
        self.signer = signer
        self.min_interval_s = min_interval_s
        self.timeout = timeout
        self._last_call = 0.0
        self.calls: list[dict] = []

    # -- plumbing ---------------------------------------------------------------------------
    def _throttle(self) -> None:
        delta = time.time() - self._last_call
        if delta < self.min_interval_s:
            time.sleep(self.min_interval_s - delta)
        self._last_call = time.time()

    def _url(self, path: str, params: dict | None = None) -> str:
        return http.build_url(self.base, path, params)

    def _call(self, method: str, path: str, params: dict | None = None,
              body: bytes | None = None, *, auth: bool = False,
              accept_status: tuple[int, ...] = ()) -> http.Response:
        url = self._url(path, params)
        headers: dict[str, str] = {}
        if auth:
            if self.signer is None:
                raise MissingCredentials(f"{method} {path} needs credentials")
            headers = self.signer.headers(method, url)
        self._throttle()
        resp = http.request(method, url, headers=headers, body=body, timeout=self.timeout,
                            accept_status=accept_status)
        # Record a call log without headers (never log signatures).
        self.calls.append({
            "method": method, "path": path, "status": resp.status,
            "retrieved_at": resp.retrieved_at, "elapsed_ms": resp.elapsed_ms,
            "error": resp.error,
        })
        return resp

    # -- public market data -----------------------------------------------------------------
    def exchange_status(self) -> dict:
        resp = self._call("GET", "/exchange/status")
        if not resp.ok:
            raise KalshiError(f"exchange/status failed: {resp.status} {resp.error}")
        return resp.json()

    def markets(self, *, status: str = "open", limit: int = 200, cursor: str | None = None,
                series_ticker: str | None = None) -> dict:
        params: dict[str, Any] = {"status": status, "limit": limit}
        if cursor:
            params["cursor"] = cursor
        if series_ticker:
            params["series_ticker"] = series_ticker
        resp = self._call("GET", "/markets", params)
        if not resp.ok:
            raise KalshiError(f"markets failed: {resp.status} {resp.error}")
        return resp.json()

    def iter_markets(self, *, status: str = "open", limit: int = 200,
                     max_pages: int = 6, series_ticker: str | None = None) -> Iterator[dict]:
        cursor = None
        for _ in range(max_pages):
            payload = self.markets(status=status, limit=limit, cursor=cursor,
                                   series_ticker=series_ticker)
            for m in payload.get("markets", []):
                yield m
            cursor = payload.get("cursor") or ""
            if not cursor:
                return

    def market(self, ticker: str) -> dict:
        resp = self._call("GET", f"/markets/{ticker}")
        if not resp.ok:
            raise KalshiError(f"market {ticker} failed: {resp.status} {resp.error}")
        return resp.json().get("market", {})

    def orderbook(self, ticker: str, depth: int | None = 10) -> dict:
        resp = self._call("GET", f"/markets/{ticker}/orderbook", {"depth": depth} if depth else None)
        if not resp.ok:
            raise KalshiError(f"orderbook {ticker} failed: {resp.status} {resp.error}")
        parsed = parse_orderbook(resp.json())
        parsed["ticker"] = ticker
        parsed["retrieved_at"] = resp.retrieved_at
        return parsed

    def candlesticks(self, series_ticker: str, ticker: str, start_ts: int, end_ts: int,
                     period_interval: int = 1) -> dict:
        start_ts, end_ts = clamp_window(start_ts, end_ts, period_interval)
        resp = self._call("GET", f"/series/{series_ticker}/markets/{ticker}/candlesticks",
                          {"start_ts": start_ts, "end_ts": end_ts,
                           "period_interval": period_interval})
        if not resp.ok:
            raise KalshiError(f"candlesticks {ticker} failed: {resp.status} {resp.error}")
        return resp.json()

    def events(self, **params: Any) -> dict:
        resp = self._call("GET", "/events", params)
        if not resp.ok:
            raise KalshiError(f"events failed: {resp.status} {resp.error}")
        return resp.json()

    # -- account (signed) -------------------------------------------------------------------
    def balance(self) -> dict:
        resp = self._call("GET", "/portfolio/balance", auth=True)
        if not resp.ok:
            raise KalshiError(f"balance failed: {resp.status} {resp.error}")
        payload = resp.json()
        payload["balance_dollars"] = (payload.get("balance") or 0) / 100.0
        payload["retrieved_at"] = resp.retrieved_at
        return payload

    def positions(self, **params: Any) -> dict:
        resp = self._call("GET", "/portfolio/positions", params, auth=True)
        if not resp.ok:
            raise KalshiError(f"positions failed: {resp.status} {resp.error}")
        return resp.json()

    def orders(self, **params: Any) -> dict:
        resp = self._call("GET", "/portfolio/orders", params, auth=True)
        if not resp.ok:
            raise KalshiError(f"orders failed: {resp.status} {resp.error}")
        return resp.json()

    def create_order(self, *, ticker: str, side: str, price: float, contracts: float,
                     time_in_force: str = "good_till_canceled",
                     client_order_id: str | None = None,
                     self_trade_prevention_type: str = "taker_at_cross",
                     post_only: bool = False, exchange_index: int | None = None) -> dict:
        """Submit an event-market order using the V2 shape documented on 2026-12-16."""
        if side not in ("bid", "ask"):
            raise KalshiError("side must be 'bid' or 'ask' (V2 single-book sides)")
        if not (0.0 < price < 1.0):
            raise KalshiError("price must be in (0,1) dollars")
        payload: dict[str, Any] = {
            "ticker": ticker,
            "client_order_id": client_order_id or str(uuid.uuid4()),
            "side": side,
            "count": f"{float(contracts):.2f}",
            "price": f"{float(price):.4f}",
            "time_in_force": time_in_force,
            "self_trade_prevention_type": self_trade_prevention_type,
            "post_only": post_only,
            "cancel_order_on_pause": False,
            "reduce_only": False,
            "subaccount": 0,
        }
        if exchange_index is not None:
            payload["exchange_index"] = exchange_index
        import json as _json
        body = _json.dumps(payload).encode("utf-8")
        resp = self._call("POST", "/portfolio/events/orders", body=body, auth=True)
        if not resp.ok:
            detail = ""
            try:
                detail = resp.json().get("code", "")
            except Exception:
                pass
            raise KalshiError(f"create_order {ticker} failed: {resp.status} {detail or resp.error}")
        out = resp.json()
        out["submitted_price"] = price
        out["submitted_count"] = contracts
        out["submitted_side"] = side
        out["submitted_at"] = resp.retrieved_at
        return out

    # -- discovery --------------------------------------------------------------------------
    def nba_markets(self, *, prefixes: tuple[str, ...] = ("KXNBA",), max_pages: int = 6,
                    series: tuple[str, ...] = ("KXNBAGAME",)) -> list[dict]:
        """Open markets whose ticker prefix looks like an NBA series.

        The prefix set is a *policy* filter, not an API contract: Kalshi publishes sports series
        tickers but the full list is not in the docs we read, so unknown series are skipped and
        logged rather than guessed. ``KXNBAGAME`` was observed live on 2026-12-16.
        """
        found: list[dict] = []
        seen: set[str] = set()
        # Query the series we care about directly: a generic open-market scan is dominated by
        # combinatorial markets and never reaches the game contracts that actually trade.
        for series_ticker in series:
            for raw in self.iter_markets(status="open", max_pages=max_pages,
                                         series_ticker=series_ticker):
                ticker = raw.get("ticker", "")
                if ticker and ticker not in seen:
                    seen.add(ticker)
                    found.append(normalize_market(raw))
        for raw in self.iter_markets(status="open", max_pages=max_pages):
            ticker = raw.get("ticker", "")
            if any(ticker.startswith(p) for p in prefixes) and ticker not in seen:
                seen.add(ticker)
                found.append(normalize_market(raw))
        return found
