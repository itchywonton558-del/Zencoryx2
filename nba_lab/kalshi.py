"""Kalshi Trade API client (demo by default). Signing follows the documented scheme:
message = timestamp_ms + METHOD + path (no query string), signed with the key's algorithm
(Ed25519 signs the message directly; RSA uses PSS/SHA-256). Headers: KALSHI-ACCESS-KEY,
KALSHI-ACCESS-TIMESTAMP, KALSHI-ACCESS-SIGNATURE (base64).

Sources (fetched 2026-12-16):
- https://docs.kalshi.com/getting_started/quick_start_authenticated_requests
- https://docs.kalshi.com/getting_started/demo_env
- https://docs.kalshi.com/api-reference/market/get-market
- https://docs.kalshi.com/api-reference/market/get-market-orderbook

Secrets are read from environment variables only (KALSHI_API_KEY_ID, KALSHI_PRIVATE_KEY).
Nothing here writes a key to disk.
"""
import base64
import os
import time
from urllib.parse import urlparse

DEMO_BASE = "https://external-api.demo.kalshi.co/trade-api/v2"
DEMO_BASE_ALT = "https://demo-api.kalshi.co/trade-api/v2"


def load_private_key(raw: str):
    """Accept a PEM block or a bare base64 PKCS#8 DER body (the form pasted by the user)."""
    from cryptography.hazmat.primitives import serialization
    text = raw.strip()
    if "BEGIN" not in text:
        body = "".join(text.split())
        lines = [body[i:i + 64] for i in range(0, len(body), 64)]
        text = "-----BEGIN PRIVATE KEY-----\n" + "\n".join(lines) + "\n-----END PRIVATE KEY-----\n"
    return serialization.load_pem_private_key(text.encode("utf-8"), password=None)


def sign(private_key, timestamp_ms: str, method: str, path: str) -> str:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    msg = f"{timestamp_ms}{method}{path.split('?')[0]}".encode("utf-8")
    if isinstance(private_key, Ed25519PrivateKey):
        sig = private_key.sign(msg)
    else:
        sig = private_key.sign(msg, padding.PSS(mgf=padding.MGF1(hashes.SHA256()),
                                                salt_length=padding.PSS.DIGEST_LENGTH), hashes.SHA256())
    return base64.b64encode(sig).decode("utf-8")


def auth_headers(key_id: str, private_key, method: str, base_url: str, endpoint: str) -> dict:
    ts = str(int(time.time() * 1000))
    sign_path = urlparse(base_url + endpoint).path
    return {"KALSHI-ACCESS-KEY": key_id, "KALSHI-ACCESS-TIMESTAMP": ts,
            "KALSHI-ACCESS-SIGNATURE": sign(private_key, ts, method, sign_path)}


class KalshiClient:
    def __init__(self, base_url=DEMO_BASE, key_id=None, private_key=None, timeout=20):
        import requests
        self.requests = requests
        self.base_url = base_url.rstrip("/")
        self.key_id = key_id
        self.private_key = private_key
        self.timeout = timeout

    def get(self, endpoint: str, params: dict | None = None, auth: bool = False):
        headers = {}
        if auth:
            if not (self.key_id and self.private_key):
                raise RuntimeError("authenticated call requested without credentials")
            headers = auth_headers(self.key_id, self.private_key, "GET", self.base_url, endpoint)
        r = self.requests.get(self.base_url + endpoint, params=params or {}, headers=headers,
                              timeout=self.timeout)
        r.raise_for_status()
        return r.json()

    def list_markets(self, status="open", limit=200, cursor=None):
        # Listing response schema not yet verified against docs: callers must check 'markets' key.
        params = {"status": status, "limit": limit}
        if cursor:
            params["cursor"] = cursor
        return self.get("/markets", params)

    def get_market(self, ticker: str):
        return self.get(f"/markets/{ticker}").get("market", {})

    def get_orderbook(self, ticker: str, depth: int = 10):
        return self.get(f"/markets/{ticker}/orderbook", {"depth": depth})


def parse_orderbook(resp: dict) -> dict:
    """Return yes_bids and no_bids as [(price, qty)] sorted best-first.

    Docs: levels are sorted ascending (best bid last). A yes bid at X equals a no ask at 1-X.
    """
    book = resp.get("orderbook_fp", {})
    def conv(levels):
        out = [(float(p), float(q)) for p, q in levels]
        return sorted(out, key=lambda t: -t[0])
    yes = conv(book.get("yes_dollars", []))
    no = conv(book.get("no_dollars", []))
    return {"yes_bids": yes, "no_bids": no}


def yes_ask_levels(book: dict):
    """Yes buyers pay 1 - no_bid price. Returns [(ask_price, qty)] best (lowest) first."""
    return sorted(((round(1 - p, 4), q) for p, q in book["no_bids"]), key=lambda t: t[0])


def liquidity_summary(book: dict) -> dict:
    asks = yes_ask_levels(book)
    best_bid = book["yes_bids"][0][0] if book["yes_bids"] else None
    best_ask = asks[0][0] if asks else None
    return {
        "best_yes_bid": best_bid,
        "best_yes_ask": best_ask,
        "spread": round(best_ask - best_bid, 4) if best_bid is not None and best_ask is not None else None,
        "yes_bid_depth": [{"price": p, "contracts": q} for p, q in book["yes_bids"][:10]],
        "yes_ask_depth": [{"price": p, "contracts": q} for p, q in asks[:10]],
    }


def credentials_from_env():
    key_id = os.environ.get("KALSHI_API_KEY_ID")
    raw = os.environ.get("KALSHI_PRIVATE_KEY")
    if not key_id or not raw:
        return None, None
    return key_id, load_private_key(raw)
