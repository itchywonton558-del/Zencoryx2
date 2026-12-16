#!/usr/bin/env python3
"""Kalshi API v2 client, Ed25519/RSA request signer, and July 7, 2026 fee calculator.

Security policy:
- NEVER hardcode API keys or private keys in source files.
- Load strictly from environment variables:
    KALSHI_API_KEY_ID
    KALSHI_PRIVATE_KEY (PEM string, supports escaped \\n)
    KALSHI_PRIVATE_KEY_PATH (path to chmod-600 PEM file)
"""

from __future__ import annotations

import base64
import json
import math
import os
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

DEMO_REST_PRIMARY = "https://external-api.demo.kalshi.co/trade-api/v2"
DEMO_REST_ALT = "https://demo-api.kalshi.co/trade-api/v2"
DEMO_WS_PRIMARY = "wss://external-api-ws.demo.kalshi.co/trade-api/ws/v2"
DEMO_WS_ALT = "wss://demo-api.kalshi.co/trade-api/ws/v2"
PROD_REST_READONLY = "https://external-api.kalshi.com/trade-api/v2"

# Verified from https://kalshi.com/docs/kalshi-fee-schedule.pdf (effective July 7, 2026)
SERIES_MULTIPLIERS: dict[str, tuple[int, int]] = {
    # series_prefix: (maker_multiplier, taker_multiplier)
    "KXNBA": (1, 1),
    "KXNBAGAME": (1, 1),
    "KXNBASPREAD": (1, 1),
    "KXNBATOTAL": (1, 1),
    "KXNBATEAMTOTAL": (1, 1),
    "KXNBAEAST": (1, 1),
    "KXNBAWEST": (1, 1),
    "KXNBAMVP": (1, 1),
    "KXNBAROY": (1, 1),
    "KXMVE": (2, 1),  # Combos (excluding uncorrelated NFL combos): maker M=2, taker M=1
    "KXBTCY": (0, 0),
    "KXETHY": (0, 0),
    "KXFEDDECISION": (1, 1),
}


def get_fee_multipliers(series_ticker: str) -> tuple[int, int]:
    """Return (maker_multiplier, taker_multiplier) per July 7, 2026 fee schedule."""
    key = series_ticker.upper().split("-", 1)[0]
    if key in SERIES_MULTIPLIERS:
        return SERIES_MULTIPLIERS[key]
    return (0, 1)  # Default: maker=0, taker=1


def round_up(value: float, increment: float = 0.01) -> float:
    """Ceiling round to given dollar increment ($0.01 whole cent or $0.0001 centicent)."""
    if value <= 0.0:
        return 0.0
    eps = 1e-12
    steps = math.ceil((value - eps) / increment)
    decimals = 4 if increment < 0.001 else 2
    return round(steps * increment, decimals)


def calculate_fee(
    price: float,
    contracts: int,
    role: str = "taker",
    series_ticker: str = "KXNBAGAME",
    multiplier_override: int | None = None,
    centicent: bool = False,
) -> float:
    """Compute Kalshi trading fee in USD using the July 7, 2026 formula.

    Taker: round_up(M * 0.07 * C * P * (1 - P))
    Maker: round_up(M * 0.0175 * C * P * (1 - P))
    """
    if not (0.0 < price < 1.0):
        raise ValueError(f"price must be in (0, 1), got {price}")
    if contracts < 0:
        raise ValueError(f"contracts must be >= 0, got {contracts}")
    if contracts == 0:
        return 0.0

    maker_m, taker_m = get_fee_multipliers(series_ticker)
    if role == "taker":
        m = taker_m if multiplier_override is None else multiplier_override
        rate = 0.07
    elif role == "maker":
        m = maker_m if multiplier_override is None else multiplier_override
        rate = 0.0175
    else:
        raise ValueError(f"role must be 'taker' or 'maker', got {role!r}")

    if m == 0:
        return 0.0

    raw = m * rate * contracts * price * (1.0 - price)
    increment = 0.0001 if centicent else 0.01
    return round_up(raw, increment=increment)


def build_sign_message(timestamp_ms: str, method: str, path: str) -> str:
    """Build Kalshi pre-sign message: timestamp_ms + METHOD + path_without_query."""
    parsed = urllib.parse.urlsplit(path)
    clean_path = parsed.path
    if not clean_path.startswith("/"):
        clean_path = "/" + clean_path
    return f"{timestamp_ms}{method.upper()}{clean_path}"


def load_private_key_pem() -> str | None:
    """Load private key PEM strictly from environment or file path."""
    inline = os.environ.get("KALSHI_PRIVATE_KEY", "").strip()
    if inline:
        return inline.replace("\\n", "\n")
    key_path = os.environ.get("KALSHI_PRIVATE_KEY_PATH", "").strip()
    if key_path and os.path.isfile(key_path):
        with open(key_path, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    return None


def sign_message_pem(private_key_pem: str, message: str) -> str:
    """Sign message using Ed25519 (or RSA-PSS SHA-256).

    Prefers Python `cryptography`; falls back cleanly to Node.js built-in crypto
    so unit tests and signing work even without third-party pip wheels.
    """
    msg_bytes = message.encode("utf-8")
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        priv = serialization.load_pem_private_key(private_key_pem.encode("utf-8"), password=None)
        if isinstance(priv, Ed25519PrivateKey):
            sig = priv.sign(msg_bytes)
        else:
            sig = priv.sign(
                msg_bytes,
                padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
                hashes.SHA256(),
            )
        return base64.b64encode(sig).decode("ascii")
    except ImportError:
        pass

    node_bin = shutil.which("node")
    if node_bin:
        js = (
            "const c=require('crypto');"
            "let d='';process.stdin.on('data',x=>d+=x);"
            "process.stdin.on('end',()=>{"
            "const {pem,msg}=JSON.parse(d);"
            "const k=c.createPrivateKey(pem);"
            "if(k.asymmetricKeyType==='ed25519'){"
            "process.stdout.write(c.sign(null,Buffer.from(msg,'utf8'),k).toString('base64'));"
            "}else{"
            "const s=c.sign('sha256',Buffer.from(msg,'utf8'),{key:k,padding:c.constants.RSA_PKCS1_PSS_PADDING,saltLength:c.constants.RSA_PSS_SALTLEN_DIGEST});"
            "process.stdout.write(s.toString('base64'));"
            "}});"
        )
        proc = subprocess.run(
            [node_bin, "-e", js],
            input=json.dumps({"pem": private_key_pem, "msg": message}),
            text=True,
            capture_output=True,
            check=True,
        )
        return proc.stdout.strip()

    openssl_bin = shutil.which("openssl")
    if openssl_bin:
        with tempfile.NamedTemporaryFile("w", delete=False) as kf, tempfile.NamedTemporaryFile("wb", delete=False) as mf:
            kf.write(private_key_pem)
            mf.write(msg_bytes)
            kpath, mpath = kf.name, mf.name
        try:
            proc = subprocess.run(
                [openssl_bin, "pkeyutl", "-sign", "-inkey", kpath, "-rawin", "-in", mpath],
                capture_output=True,
                check=True,
            )
            return base64.b64encode(proc.stdout).decode("ascii")
        finally:
            os.unlink(kpath)
            os.unlink(mpath)

    raise RuntimeError("No Ed25519 signing backend available (install `cryptography` or Node.js).")


@dataclass
class OrderbookSummary:
    best_yes_bid: float | None
    best_no_bid: float | None
    best_yes_ask: float | None
    spread: float | None
    mid: float | None
    yes_bid_depth: int
    no_bid_depth: int


def summarize_orderbook(orderbook_fp: dict[str, Any]) -> OrderbookSummary:
    """Parse Kalshi orderbook bids-only format (YES ask = 1 - best NO bid)."""
    yes_levels = [(float(p), int(round(float(q)))) for p, q in orderbook_fp.get("yes_dollars", [])]
    no_levels = [(float(p), int(round(float(q)))) for p, q in orderbook_fp.get("no_dollars", [])]

    yes_levels.sort(key=lambda x: x[0], reverse=True)
    no_levels.sort(key=lambda x: x[0], reverse=True)

    best_yes_bid = yes_levels[0][0] if yes_levels else None
    best_no_bid = no_levels[0][0] if no_levels else None
    best_yes_ask = round(1.0 - best_no_bid, 4) if best_no_bid is not None else None

    spread = None
    mid = None
    if best_yes_bid is not None and best_yes_ask is not None:
        spread = round(best_yes_ask - best_yes_bid, 4)
        mid = round((best_yes_ask + best_yes_bid) / 2.0, 4)

    return OrderbookSummary(
        best_yes_bid=best_yes_bid,
        best_no_bid=best_no_bid,
        best_yes_ask=best_yes_ask,
        spread=spread,
        mid=mid,
        yes_bid_depth=sum(q for _, q in yes_levels),
        no_bid_depth=sum(q for _, q in no_levels),
    )


def estimate_fill_vwap(ask_levels: list[tuple[float, int]], contracts: int) -> tuple[float | None, int]:
    """Walk ask ladder [(price, qty), ...] ascending; return (vwap, filled_qty)."""
    remaining = contracts
    notional = 0.0
    filled = 0
    for price, qty in sorted(ask_levels, key=lambda x: x[0]):
        take = min(remaining, qty)
        if take <= 0:
            continue
        notional += take * price
        filled += take
        remaining -= take
        if remaining == 0:
            break
    if filled == 0:
        return (None, 0)
    return (round(notional / filled, 4), filled)


class KalshiDemoClient:
    """Minimal authenticated REST client for Kalshi Demo API v2."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key_id: str | None = None,
        private_key_pem: str | None = None,
        timeout: int = 15,
    ) -> None:
        self.base_url = (base_url or os.environ.get("KALSHI_BASE_URL") or DEMO_REST_PRIMARY).rstrip("/")
        self.api_key_id = api_key_id if api_key_id is not None else os.environ.get("KALSHI_API_KEY_ID", "").strip()
        self.private_key_pem = private_key_pem if private_key_pem is not None else load_private_key_pem()
        self.timeout = timeout

    @property
    def has_credentials(self) -> bool:
        return bool(self.api_key_id and self.private_key_pem)

    def auth_headers(self, method: str, path_with_query: str, timestamp_ms: str | None = None) -> dict[str, str]:
        if not self.has_credentials:
            raise RuntimeError("Missing KALSHI_API_KEY_ID or KALSHI_PRIVATE_KEY / KALSHI_PRIVATE_KEY_PATH.")
        ts = timestamp_ms or str(int(time.time() * 1000))
        # Ensure full path starting at /trade-api/v2
        base_path = urllib.parse.urlsplit(self.base_url).path.rstrip("/")
        full_path = path_with_query if path_with_query.startswith("/trade-api/") else f"{base_path}{path_with_query}"
        msg = build_sign_message(ts, method, full_path)
        sig = sign_message_pem(self.private_key_pem or "", msg)
        return {
            "KALSHI-ACCESS-KEY": self.api_key_id,
            "KALSHI-ACCESS-TIMESTAMP": ts,
            "KALSHI-ACCESS-SIGNATURE": sig,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def request(self, method: str, endpoint: str, body: dict[str, Any] | None = None, auth: bool = False) -> dict[str, Any]:
        url = f"{self.base_url}{endpoint}"
        headers = {"Accept": "application/json"}
        data: bytes | None = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if auth:
            headers.update(self.auth_headers(method, endpoint))
        req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Kalshi HTTP {exc.code} on {method} {endpoint}: {err_body}") from exc

    def get_markets(self, series_ticker: str = "KXNBAGAME", status: str = "open", limit: int = 100) -> dict[str, Any]:
        qs = urllib.parse.urlencode({"series_ticker": series_ticker, "status": status, "limit": limit})
        return self.request("GET", f"/markets?{qs}", auth=False)

    def get_orderbook(self, ticker: str, depth: int = 10) -> dict[str, Any]:
        return self.request("GET", f"/markets/{ticker}/orderbook?depth={depth}", auth=False)

    def get_balance(self) -> dict[str, Any]:
        return self.request("GET", "/portfolio/balance", auth=True)

    def get_positions(self) -> dict[str, Any]:
        return self.request("GET", "/portfolio/positions", auth=True)

    def create_demo_order(
        self,
        ticker: str,
        side: str,
        action: str,
        count: int,
        price_dollars: float,
        client_order_id: str,
    ) -> dict[str, Any]:
        """Safety check: refuse live orders unless KALSHI_ENABLE_DEMO_TRADING=true and demo host."""
        if "demo" not in self.base_url.lower():
            raise RuntimeError(f"Refusing order on non-demo host: {self.base_url}")
        if os.environ.get("KALSHI_ENABLE_DEMO_TRADING", "false").lower() != "true":
            raise RuntimeError("Demo order placement disabled (set KALSHI_ENABLE_DEMO_TRADING=true).")
        max_contracts = int(os.environ.get("KALSHI_MAX_ORDER_CONTRACTS", "10"))
        if count > max_contracts:
            raise RuntimeError(f"Order size {count} exceeds KALSHI_MAX_ORDER_CONTRACTS={max_contracts}.")
        payload = {
            "ticker": ticker,
            "action": action,
            "side": side,
            "count": count,
            "type": "limit",
            "yes_price_dollars": f"{price_dollars:.4f}" if side == "yes" else None,
            "no_price_dollars": f"{price_dollars:.4f}" if side == "no" else None,
            "client_order_id": client_order_id,
        }
        payload = {k: v for k, v in payload.items() if v is not None}
        return self.request("POST", "/portfolio/orders", body=payload, auth=True)


if __name__ == "__main__":
    print("Kalshi Fee Schedule Verification (July 7, 2026 PDF, C=100, whole-cent):")
    for p in (0.10, 0.25, 0.50, 0.75, 0.90):
        tk = calculate_fee(p, 100, "taker", "KXNBAGAME")
        mk = calculate_fee(p, 100, "maker", "KXNBAGAME")
        mv = calculate_fee(p, 100, "maker", "KXMVE")
        print(f"  P=${p:.2f}: Taker=${tk:.2f} | NBA Maker(M=1)=${mk:.2f} | KXMVE Maker(M=2)=${mv:.2f}")
