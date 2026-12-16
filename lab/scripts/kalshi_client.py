"""Kalshi Trade API v2 client (Demo & Prod) with env-var-only signing.

Security guarantees:
- NEVER stores, logs, or accepts hardcoded private keys in source code.
- Reads credentials exclusively from environment variables:
  KALSHI_KEY_ID, KALSHI_PRIVATE_KEY_PATH or KALSHI_PRIVATE_KEY_PEM.
- Pre-sign message strictly follows Kalshi docs:
  timestamp_ms + HTTP_METHOD_UPPER + full_path_without_query
- Detects key algorithm (Ed25519 vs RSA-PSS SHA-256) from parsed key object.
- Market orderbook normalization follows Kalshi's reciprocal bid-only schema
  (`orderbook_fp.yes_dollars` / `no_dollars`): a YES bid at p implies NO ask at 1 - p.
"""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

DEMO_REST_BASE = "https://external-api.demo.kalshi.co/trade-api/v2"
DEMO_REST_ALT = "https://demo-api.kalshi.co/trade-api/v2"
DEMO_WS_BASE = "wss://external-api-ws.demo.kalshi.co/trade-api/ws/v2"
DEMO_USER_WS_BASE = "wss://user-ws.demo.kalshi.co/trade-api/ws/v2"
PROD_REST_BASE = "https://external-api.kalshi.com/trade-api/v2"
VALID_CANDLESTICK_INTERVALS = (1, 60, 1440)


def build_presign_text(timestamp_ms: str | int, method: str, path_or_url: str) -> str:
    """Build exact Kalshi pre-sign string: timestamp + METHOD + path_without_query."""
    parsed = urllib.parse.urlparse(path_or_url)
    path = parsed.path or path_or_url
    if "?" in path:
        path = path.split("?", 1)[0]
    if not path.startswith("/"):
        path = "/" + path
    return f"{timestamp_ms}{method.upper()}{path}"


def sign_presign_text(presign_text: str, private_key_pem: bytes) -> str:
    """Sign pre-sign text with Ed25519 or RSA-PSS SHA-256; return base64 signature.

    Requires optional `cryptography` package; fails closed if absent.
    """
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa
    except ImportError as exc:
        raise RuntimeError(
            "The 'cryptography' package is required for authenticated Kalshi signing. "
            "Install it in a secure runtime environment; never sign in browser JS."
        ) from exc

    key = serialization.load_pem_private_key(private_key_pem, password=None)
    payload = presign_text.encode("utf-8")
    if isinstance(key, ed25519.Ed25519PrivateKey):
        sig = key.sign(payload)
    elif isinstance(key, rsa.RSAPrivateKey):
        sig = key.sign(
            payload,
            padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
            hashes.SHA256(),
        )
    else:
        raise TypeError(f"Unsupported private key type: {type(key).__name__}")
    return base64.b64encode(sig).decode("ascii")


def normalize_orderbook_fp(orderbook_fp: dict[str, Any]) -> dict[str, Any]:
    """Convert Kalshi bid-only `orderbook_fp` into YES bids, implied YES asks, and NO bids.

    Kalshi returns ascending bid arrays (best bid last) in dollars (0.00 - 1.00).
    A NO bid at q dollars is economically equivalent to a YES ask at (1.00 - q) dollars.
    """
    def _parse_side(rows: list[list[Any]] | None) -> list[dict[str, float]]:
        out: list[dict[str, float]] = []
        for row in rows or []:
            if len(row) < 2:
                continue
            price = round(float(row[0]), 4)
            qty = float(row[1])
            out.append({"price": price, "quantity": qty})
        out.sort(key=lambda r: r["price"], reverse=True)
        return out

    yes_bids = _parse_side(orderbook_fp.get("yes_dollars"))
    no_bids = _parse_side(orderbook_fp.get("no_dollars"))
    yes_asks = sorted(
        [{"price": round(1.0 - r["price"], 4), "quantity": r["quantity"]} for r in no_bids],
        key=lambda r: r["price"],
    )
    best_bid = yes_bids[0]["price"] if yes_bids else None
    best_ask = yes_asks[0]["price"] if yes_asks else None
    mid = round((best_bid + best_ask) / 2.0, 4) if (best_bid is not None and best_ask is not None) else None
    spread = round(best_ask - best_bid, 4) if (best_bid is not None and best_ask is not None) else None
    return {
        "yes_bids": yes_bids,
        "yes_asks_implied": yes_asks,
        "no_bids": no_bids,
        "best_yes_bid": best_bid,
        "best_yes_ask": best_ask,
        "mid": mid,
        "spread": spread,
        "total_yes_bid_depth": round(sum(r["quantity"] for r in yes_bids), 2),
        "total_yes_ask_depth": round(sum(r["quantity"] for r in yes_asks), 2),
    }


class KalshiClient:
    """Minimal Kalshi v2 REST client (defaults to Demo environment, read-only public calls)."""

    def __init__(
        self,
        base_url: str = DEMO_REST_BASE,
        key_id: str | None = None,
        private_key_pem: bytes | None = None,
        timeout: int = 15,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.key_id = key_id if key_id is not None else os.environ.get("KALSHI_KEY_ID")
        if private_key_pem is not None:
            self._private_key_pem: bytes | None = private_key_pem
        else:
            pem_env = os.environ.get("KALSHI_PRIVATE_KEY_PEM")
            pem_path = os.environ.get("KALSHI_PRIVATE_KEY_PATH")
            if pem_env:
                self._private_key_pem = pem_env.encode("utf-8")
            elif pem_path and Path(pem_path).is_file():
                self._private_key_pem = Path(pem_path).read_bytes()
            else:
                self._private_key_pem = None

    def auth_headers(self, method: str, endpoint_path: str, timestamp_ms: int | None = None) -> dict[str, str]:
        if not self.key_id or not self._private_key_pem:
            raise RuntimeError(
                "Missing KALSHI_KEY_ID or KALSHI_PRIVATE_KEY_PEM/PATH environment variables. "
                "Never commit credentials to the repository."
            )
        ts = str(timestamp_ms if timestamp_ms is not None else int(time.time() * 1000))
        base_path = urllib.parse.urlparse(self.base_url).path.rstrip("/")
        full_path = endpoint_path if endpoint_path.startswith(base_path) else f"{base_path}/{endpoint_path.lstrip('/')}"
        presign = build_presign_text(ts, method, full_path)
        sig = sign_presign_text(presign, self._private_key_pem)
        return {
            "KALSHI-ACCESS-KEY": self.key_id,
            "KALSHI-ACCESS-TIMESTAMP": ts,
            "KALSHI-ACCESS-SIGNATURE": sig,
        }

    def _get(self, path: str, params: dict[str, Any] | None = None, auth: bool = False) -> dict[str, Any]:
        qs = f"?{urllib.parse.urlencode(params)}" if params else ""
        url = f"{self.base_url}/{path.lstrip('/')}{qs}"
        headers = {"Accept": "application/json"}
        if auth:
            headers.update(self.auth_headers("GET", f"/{path.lstrip('/')}{qs}"))
        req = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def get_markets(self, series_ticker: str = "KXNBAGAME", status: str = "open", limit: int = 100) -> dict[str, Any]:
        """Fetch markets using single valid status filter (Kalshi does not accept status=all)."""
        return self._get("markets", {"series_ticker": series_ticker, "status": status, "limit": limit})

    def get_orderbook(self, ticker: str, depth: int = 100) -> dict[str, Any]:
        if depth != 0 and not (1 <= depth <= 100):
            raise ValueError("Kalshi orderbook depth must be 0 or 1..100.")
        raw = self._get(f"markets/{urllib.parse.quote(ticker)}/orderbook", {"depth": depth})
        if "orderbook_fp" in raw:
            raw["normalized"] = normalize_orderbook_fp(raw["orderbook_fp"])
        return raw

    def get_candlesticks(
        self,
        series_ticker: str,
        market_ticker: str,
        start_ts: int,
        end_ts: int,
        period_interval: int = 1,
    ) -> dict[str, Any]:
        if period_interval not in VALID_CANDLESTICK_INTERVALS:
            raise ValueError(f"period_interval must be one of {VALID_CANDLESTICK_INTERVALS}")
        path = f"series/{urllib.parse.quote(series_ticker)}/markets/{urllib.parse.quote(market_ticker)}/candlesticks"
        return self._get(path, {"start_ts": start_ts, "end_ts": end_ts, "period_interval": period_interval})
