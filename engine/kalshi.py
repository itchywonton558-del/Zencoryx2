"""Kalshi demo-only public market data and optional authenticated account access."""
from __future__ import annotations

import base64
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from .common import now, number, official_url
from .http import FetchError, fetch

BASES = ["https://external-api.demo.kalshi.co/trade-api/v2", "https://demo-api.kalshi.co/trade-api/v2"]
WS = "wss://external-api-ws.demo.kalshi.co/trade-api/ws/v2"
DOCS = "https://docs.kalshi.com/getting_started/quick_start_market_data"
CANDIDATES = ["KXNBAGAME", "KXNBATOTAL", "KXNBASPREAD", "KXNBAPTS", "KXNBAREB", "KXNBAAST"]


def get(path: str, params: dict | None = None, key_id: str | None = None, key: str | None = None):
    query = "?" + urlencode(params) if params else ""
    errors = []
    for base in BASES:
        url = base + path + query
        try:
            headers = auth_headers(key_id, key, "GET", url) if key_id and key else {}
            response = fetch(url, headers=headers, timeout=12)
            return response.json(), response.url
        except (FetchError, ValueError) as exc:
            errors.append(str(exc))
    raise FetchError("; ".join(errors))


def auth_headers(key_id: str, key: str, method: str, url: str) -> dict:
    if not key_id or not key or not url.startswith(tuple(BASES)):
        raise ValueError("demo_credentials_and_demo_host_required")
    timestamp = str(int(time.time() * 1000))
    path = urlsplit(url).path
    message = (timestamp + method.upper() + path).encode()
    with tempfile.TemporaryDirectory(prefix="nba-sign-") as directory:
        key_path = Path(directory) / "key"
        key_path.write_text(key.replace("\\n", "\n"), encoding="utf-8")
        key_path.chmod(0o600)
        process = subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(key_path)], input=message, capture_output=True, check=False)
    if process.returncode:
        raise ValueError("invalid_ed25519_key")
    return {"KALSHI-ACCESS-KEY": key_id, "KALSHI-ACCESS-TIMESTAMP": timestamp, "KALSHI-ACCESS-SIGNATURE": base64.b64encode(process.stdout).decode(), "Content-Type": "application/json"}


def post(path: str, payload: dict, key_id: str, key: str):
    if not path.startswith("/portfolio/"):
        raise ValueError("demo_portfolio_endpoint_required")
    errors = []
    for base in BASES:
        url = base + path
        try:
            response = fetch(url, headers=auth_headers(key_id, key, "POST", url), method="POST", data=json.dumps(payload).encode(), timeout=12)
            return response.json(), response.url
        except FetchError as exc:
            if "HTTP 4" in str(exc):
                raise
            errors.append(str(exc))
    raise FetchError("; ".join(errors))


def series_verified(series: dict, ticker: str) -> bool:
    if not series or series.get("ticker") != ticker:
        return False
    if ticker == "KXNBAGAME":
        return series.get("category") == "Sports" and "Basketball" in (series.get("tags") or [])
    text = (series.get("title", "") + " " + " ".join(series.get("tags") or [])).lower()
    return series.get("category") == "Sports" and ("nba" in text or "pro basketball" in text)


def topic(ticker: str) -> str:
    ticker = ticker.upper()
    if "TOTAL" in ticker:
        return "Totals"
    if "SPREAD" in ticker:
        return "Spreads"
    if any(x in ticker for x in ("PTS", "REB", "AST")):
        return "Player props"
    return "Game winner"


def normalize_market(market: dict, event: dict, source: str, retrieved_at: str) -> dict:
    def price(field):
        return number(market.get(field + "_dollars", market.get(field)))
    return {"ticker": market.get("ticker"), "event_ticker": event.get("event_ticker"), "title": market.get("title") or market.get("yes_sub_title") or "", "topic": topic(event.get("series_ticker", "")), "status": market.get("status"), "result": market.get("result") if market.get("result") in ("yes", "no") else None, "last_price": price("last_price"), "yes_bid": price("yes_bid"), "yes_ask": price("yes_ask"), "no_bid": price("no_bid"), "no_ask": price("no_ask"), "yes_bid_size": number(market.get("yes_bid_size_fp")), "yes_ask_size": number(market.get("yes_ask_size_fp")), "volume": number(market.get("volume_fp")), "volume_24h": number(market.get("volume_24h_fp")), "open_interest": number(market.get("open_interest_fp")), "occurrence": market.get("occurrence_datetime"), "updated_time": market.get("updated_time"), "retrieved_at": retrieved_at, "rules_primary": market.get("rules_primary"), "rules_secondary": market.get("rules_secondary"), "source": source, "event_title": event.get("title"), "settlement_sources": event.get("settlement_sources", [])}


def collect_public(limit: int = 100) -> dict:
    result = {"retrieved_at": now(), "events": [], "markets": [], "orderbooks": {}, "series": {}, "errors": []}
    for ticker in CANDIDATES:
        try:
            data, source = get("/series/" + ticker)
            series = data.get("series", {})
            if not series_verified(series, ticker):
                result["errors"].append({"series": ticker, "status": "unverified_series", "source": source})
                continue
            result["series"][ticker] = {"title": series.get("title"), "category": series.get("category"), "source": source, "retrieved_at": now(), "fee_type": series.get("fee_type"), "fee_multiplier": series.get("fee_multiplier")}
        except (FetchError, ValueError) as exc:
            result["errors"].append({"series": ticker, "status": "unavailable", "error": str(exc)})
            continue
        for status in ("open", "closed", "settled"):
            try:
                data, source = get("/events", {"series_ticker": ticker, "status": status, "limit": limit, "with_nested_markets": "true"})
                events = data.get("events", [])
                if not isinstance(events, list):
                    raise ValueError("invalid_events")
                for event in events:
                    if event.get("series_ticker") != ticker:
                        continue
                    event_id = event.get("event_ticker")
                    if not event_id:
                        continue
                    if not any(e.get("event_ticker") == event_id for e in result["events"]):
                        result["events"].append({"event_ticker": event_id, "title": event.get("title"), "sub_title": event.get("sub_title"), "series_ticker": ticker, "topic": topic(ticker), "category": event.get("category"), "source": source, "retrieved_at": now(), "settlement_sources": event.get("settlement_sources", [])})
                    for market in event.get("markets", []):
                        if market.get("ticker") and not any(m.get("ticker") == market["ticker"] for m in result["markets"]):
                            result["markets"].append(normalize_market(market, event, source, now()))
            except (FetchError, ValueError) as exc:
                result["errors"].append({"series": ticker, "status": status, "error": str(exc)})
    for market in result["markets"][:30]:
        if market.get("status") not in ("active", "open", "initialized", "inactive"):
            continue
        try:
            data, source = get("/markets/" + market["ticker"] + "/orderbook", {"depth": 20})
            result["orderbooks"][market["ticker"]] = {"data": data, "source": source, "retrieved_at": now()}
        except (FetchError, ValueError) as exc:
            result["errors"].append({"market": market["ticker"], "status": "orderbook_unavailable", "error": str(exc)})
    return result


def account() -> dict:
    key_id, key = os.getenv("KALSHI_DEMO_KEY_ID"), os.getenv("KALSHI_DEMO_PRIVATE_KEY")
    if not key_id or not key:
        return {"status": "not_connected", "reason": "demo_secrets_absent", "source": "https://docs.kalshi.com/getting_started/quick_start_authenticated_requests"}
    data = {"status": "connected", "retrieved_at": now(), "source": BASES[0] + "/portfolio", "errors": []}
    for name, path in (("balance", "/portfolio/balance"), ("positions", "/portfolio/positions"), ("orders", "/portfolio/orders"), ("fills", "/portfolio/fills")):
        try:
            body, source = get(path, {"limit": 100} if name in ("orders", "fills", "positions") else None, key_id, key)
            data[name] = body
            data[name + "_source"] = source
        except (FetchError, ValueError) as exc:
            data["errors"].append({"endpoint": name, "error": str(exc)})
    if data["errors"]:
        data["status"] = "partial"
    return data


def sanitize_account(account_data: dict) -> dict:
    if account_data.get("status") == "not_connected":
        return account_data
    balance = account_data.get("balance", {})
    return {"status": account_data.get("status"), "retrieved_at": account_data.get("retrieved_at"), "source": account_data.get("source"), "balance_cents": number(balance.get("balance")), "portfolio_value_cents": number(balance.get("portfolio_value")), "positions": [{"ticker": p.get("ticker"), "position": p.get("position"), "market_exposure": p.get("market_exposure"), "realized_pnl": p.get("realized_pnl")} for p in account_data.get("positions", {}).get("market_positions", [])], "fills": [{"ticker": f.get("ticker"), "side": f.get("side"), "quantity": f.get("count_fp", f.get("count")), "price": f.get("yes_price_dollars", f.get("no_price_dollars")), "fee": f.get("fee_cost", f.get("fee_cost_dollars")), "created_time": f.get("created_time")} for f in account_data.get("fills", {}).get("fills", [])], "orders": [{"ticker": o.get("ticker"), "status": o.get("status"), "side": o.get("side"), "remaining": o.get("remaining_count_fp", o.get("remaining_count")), "created_time": o.get("created_time")} for o in account_data.get("orders", {}).get("orders", [])], "errors": account_data.get("errors", [])}
