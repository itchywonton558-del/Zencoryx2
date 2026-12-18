"""Kalshi DEMO client for the multi-sport lab (stdlib only).

Public GETs need no key. Signed calls (balance / orders) require
KALSHI_KEY_ID + KALSHI_PRIVATE_KEY from the environment (GitHub Actions
secrets). This module never prints, logs, or writes credential values.

Auth (verified against https://docs.kalshi.com/getting_started/api_keys):
  Ed25519 over ``timestamp_ms + METHOD + path_without_query``, base64
  signature, headers KALSHI-ACCESS-KEY / KALSHI-ACCESS-TIMESTAMP /
  KALSHI-ACCESS-SIGNATURE.

Demo base: https://external-api.demo.kalshi.co/trade-api/v2
  (https://docs.kalshi.com/getting_started/api_environments)

Orders: POST /portfolio/events/orders with side in {bid, ask} and
fixed-point count/price strings.
  (https://docs.kalshi.com/api-reference/orders/create-order-v2)
"""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = (os.environ.get("KALSHI_BASE_URL") or "https://external-api.demo.kalshi.co").rstrip("/")
API = "/trade-api/v2"


def now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def http_json(method: str, path_with_query: str, body=None, headers=None, timeout: int = 25):
    url = BASE + API + path_with_query
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/json")
    if data:
        req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", "ignore") or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "ignore") if e.fp else ""
        try:
            payload = json.loads(raw)
        except Exception:
            payload = {"raw": raw[:500]}
        return e.code, payload
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return 0, {"error": f"{type(e).__name__}: {e}"[:300]}


def normalize_pem(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    s = s.replace("\\n", "\n")
    if "BEGIN" in s:
        return s if s.endswith("\n") else s + "\n"
    b64 = "".join(s.split())
    lines = [b64[i : i + 64] for i in range(0, len(b64), 64)]
    hdr = "-----BEGIN " + "PRIVATE KEY-----"
    ftr = "-----END " + "PRIVATE KEY-----"
    return hdr + "\n" + "\n".join(lines) + "\n" + ftr + "\n"


def credentials() -> tuple[str, str]:
    key_id = os.environ.get("KALSHI_KEY_ID") or os.environ.get("KALSHI_DEMO_KEY_ID") or ""
    pem = normalize_pem(os.environ.get("KALSHI_PRIVATE_KEY") or os.environ.get("KALSHI_DEMO_PRIVATE_KEY") or "")
    return key_id.strip(), pem


def has_credentials() -> bool:
    k, p = credentials()
    return bool(k and p)


def signed_headers(method: str, path_with_query: str) -> dict:
    key_id, pem = credentials()
    if not key_id or not pem:
        raise RuntimeError("credentials missing")
    try:
        from cryptography.hazmat.primitives.serialization import load_pem_private_key
    except ImportError as exc:
        raise RuntimeError("cryptography package not installed") from exc
    ts = str(int(time.time() * 1000))
    sign_path = API + path_with_query.split("?")[0]
    message = f"{ts}{method.upper()}{sign_path}".encode("utf-8")
    key = load_pem_private_key(pem.encode(), password=None)
    sig = key.sign(message)
    return {
        "KALSHI-ACCESS-KEY": key_id,
        "KALSHI-ACCESS-TIMESTAMP": ts,
        "KALSHI-ACCESS-SIGNATURE": base64.b64encode(sig).decode(),
    }


def get_markets(series_ticker: str, status: str = "open", limit: int = 100):
    qs = urllib.parse.urlencode({"series_ticker": series_ticker, "status": status, "limit": limit})
    return http_json("GET", f"/markets?{qs}")


def get_orderbook(ticker: str):
    return http_json("GET", f"/markets/{urllib.parse.quote(ticker)}/orderbook")


def get_candlesticks(series_ticker: str, ticker: str, start_ts: int, end_ts: int, period_interval: int = 1):
    qs = urllib.parse.urlencode(
        {"start_ts": start_ts, "end_ts": end_ts, "period_interval": period_interval}
    )
    return http_json(
        "GET",
        f"/series/{urllib.parse.quote(series_ticker)}/markets/{urllib.parse.quote(ticker)}/candlesticks?{qs}",
    )


def get_balance():
    """Read-only authenticated check. Never places an order."""
    headers = signed_headers("GET", "/portfolio/balance")
    return http_json("GET", "/portfolio/balance", headers=headers)


def place_order(ticker: str, side: str, count: str, price: str, client_order_id: str):
    """Place a capped demo order. Caller enforces caps; this sends one order."""
    body = {
        "ticker": ticker,
        "side": side,
        "count": count,
        "price": price,
        "time_in_force": "gtc",
        "self_trade_prevention_type": "taker_at_cross",
        "post_only": False,
        "client_order_id": client_order_id,
    }
    headers = signed_headers("POST", "/portfolio/events/orders")
    return http_json("POST", "/portfolio/events/orders", body=body, headers=headers)
