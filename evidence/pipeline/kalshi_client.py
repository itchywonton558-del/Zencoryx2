"""Kalshi Trade API v2 client (Ed25519 / RSA-PSS) & deterministic PaperPortfolio.

SECURITY:
- Credentials are read EXCLUSIVELY from environment variables:
    KALSHI_DEMO_KEY_ID
    KALSHI_DEMO_PRIVATE_KEY_PATH  (or KALSHI_DEMO_PRIVATE_KEY_PEM)
- Never hardcode, print, or commit a private key.
- Order placement is strictly blocked unless KALSHI_ALLOW_DEMO_ORDERS=true AND the
  base URL is a Kalshi demo host (production live trading is disallowed here).
- Signature scheme follows https://docs.kalshi.com/getting_started/api_keys:
    message = f"{timestamp_ms}{METHOD.upper()}{path_without_query}"
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

DEMO_HOSTS = {
    "demo-api.kalshi.co",
    "external-api.demo.kalshi.co",
}
PROD_READ_BASE = "https://api.elections.kalshi.com/trade-api/v2"
DEMO_DEFAULT_BASE = "https://external-api.demo.kalshi.co/trade-api/v2"
VALID_CATEGORIES = ("single", "parlay", "prop_combo", "total")


def build_sign_message(timestamp_ms: str, method: str, path: str) -> bytes:
    """Canonical Kalshi v2 signature payload (strips query string per docs)."""
    clean_path = urllib.parse.urlsplit(path).path
    return f"{timestamp_ms}{method.upper()}{clean_path}".encode("utf-8")


def sign_message_pem(message: bytes, private_key_pem: bytes) -> str:
    """Sign message using Ed25519 (via cryptography or openssl) or RSA-PSS SHA-256."""
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa

        key = serialization.load_pem_private_key(private_key_pem, password=None)
        if isinstance(key, ed25519.Ed25519PrivateKey):
            return base64.b64encode(key.sign(message)).decode("ascii")
        if isinstance(key, rsa.RSAPrivateKey):
            sig = key.sign(
                message,
                padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
                hashes.SHA256(),
            )
            return base64.b64encode(sig).decode("ascii")
        raise ValueError(f"Unsupported key type: {type(key).__name__}")
    except ImportError:
        # Stdlib fallback using openssl CLI (supports Ed25519 raw signing without digest)
        with tempfile.NamedTemporaryFile(mode="wb", delete=True) as kf, tempfile.NamedTemporaryFile(mode="wb", delete=True) as mf:
            kf.write(private_key_pem)
            kf.flush()
            mf.write(message)
            mf.flush()
            proc = subprocess.run(
                ["openssl", "pkeyutl", "-sign", "-inkey", kf.name, "-rawin", "-in", mf.name],
                capture_output=True,
                check=False,
            )
            if proc.returncode != 0:
                raise RuntimeError("Signing requires 'cryptography' or OpenSSL 3 pkeyutl -rawin.")
            return base64.b64encode(proc.stdout).decode("ascii")


def auth_headers(key_id: str, private_key_pem: bytes, method: str, path: str, timestamp_ms: str | None = None) -> dict[str, str]:
    ts = timestamp_ms or str(int(time.time() * 1000))
    sig = sign_message_pem(build_sign_message(ts, method, path), private_key_pem)
    return {
        "KALSHI-ACCESS-KEY": key_id,
        "KALSHI-ACCESS-TIMESTAMP": ts,
        "KALSHI-ACCESS-SIGNATURE": sig,
        "Content-Type": "application/json",
    }


def load_demo_credentials_from_env() -> tuple[str | None, bytes | None]:
    key_id = os.environ.get("KALSHI_DEMO_KEY_ID")
    pem_path = os.environ.get("KALSHI_DEMO_PRIVATE_KEY_PATH")
    pem_inline = os.environ.get("KALSHI_DEMO_PRIVATE_KEY_PEM")
    pem_bytes: bytes | None = None
    if pem_path and os.path.exists(pem_path):
        with open(pem_path, "rb") as f:
            pem_bytes = f.read()
    elif pem_inline:
        pem_bytes = pem_inline.replace("\\n", "\n").encode("utf-8")
    return key_id, pem_bytes


class KalshiDemoClient:
    """Thin Kalshi v2 REST client restricted to public reads + explicitly gated demo orders."""

    def __init__(self, base_url: str = DEMO_DEFAULT_BASE, timeout: float = 15.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.key_id, self.private_key_pem = load_demo_credentials_from_env()

    def _is_demo_host(self) -> bool:
        host = urllib.parse.urlsplit(self.base_url).hostname or ""
        return host in DEMO_HOSTS

    def get_public(self, endpoint: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        qs = f"?{urllib.parse.urlencode(params)}" if params else ""
        url = f"{self.base_url}{endpoint}{qs}"
        req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Zencoryx2-Research/1.0"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _require_auth(self) -> tuple[str, bytes]:
        if not self.key_id or not self.private_key_pem:
            raise RuntimeError("Missing KALSHI_DEMO_KEY_ID or KALSHI_DEMO_PRIVATE_KEY_PATH/PEM environment variable.")
        return self.key_id, self.private_key_pem

    def get_authenticated(self, endpoint: str) -> dict[str, Any]:
        key_id, pem = self._require_auth()
        url = f"{self.base_url}{endpoint}"
        full_path = urllib.parse.urlsplit(url).path
        headers = auth_headers(key_id, pem, "GET", full_path)
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def place_demo_order(
        self,
        ticker: str,
        side: str,
        action: str,
        count: int,
        yes_price_cents: int,
        client_order_id: str,
    ) -> dict[str, Any]:
        if not self._is_demo_host():
            raise PermissionError("Order placement is strictly blocked outside Kalshi demo hosts.")
        if os.environ.get("KALSHI_ALLOW_DEMO_ORDERS", "").lower() != "true":
            raise PermissionError("Demo orders disabled. Set KALSHI_ALLOW_DEMO_ORDERS=true after all validation gates pass.")
        key_id, pem = self._require_auth()
        endpoint = "/portfolio/orders"
        url = f"{self.base_url}{endpoint}"
        full_path = urllib.parse.urlsplit(url).path
        body = json.dumps(
            {
                "ticker": ticker,
                "side": side,
                "action": action,
                "type": "limit",
                "count": count,
                "yes_price": yes_price_cents,
                "client_order_id": client_order_id,
            }
        ).encode("utf-8")
        headers = auth_headers(key_id, pem, "POST", full_path)
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))


@dataclass
class PaperPortfolio:
    """Local paper-trading simulator tracking cash, fees, PnL, and trade categories."""

    starting_cash: float = 1000.0
    fee_per_contract: float = 0.01
    cash: float = field(init=False)
    realized_pnl: float = 0.0
    total_fees: float = 0.0
    positions: dict[str, dict[str, Any]] = field(default_factory=dict)
    trades: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.cash = float(self.starting_cash)

    def buy(self, ticker: str, side: str, qty: float, price: float, category: str, strategy_id: str, ts_utc: str) -> dict[str, Any]:
        if category not in VALID_CATEGORIES:
            raise ValueError(f"Invalid category '{category}'; expected one of {VALID_CATEGORIES}")
        if side not in ("yes", "no"):
            raise ValueError("side must be 'yes' or 'no'")
        if not (0.01 <= price <= 0.99) or qty <= 0:
            raise ValueError("price must be in [0.01, 0.99] and qty > 0")
        fee = round(qty * self.fee_per_contract, 4)
        cost = round(qty * price + fee, 4)
        if cost > self.cash + 1e-9:
            raise ValueError(f"Insufficient cash: need {cost}, have {self.cash}")
        self.cash = round(self.cash - cost, 4)
        self.total_fees = round(self.total_fees + fee, 4)
        pos_key = f"{ticker}:{side}"
        prev = self.positions.get(pos_key)
        if prev:
            new_qty = prev["qty"] + qty
            prev["avg_price"] = round((prev["avg_price"] * prev["qty"] + price * qty) / new_qty, 4)
            prev["qty"] = round(new_qty, 4)
        else:
            self.positions[pos_key] = {"ticker": ticker, "side": side, "qty": round(qty, 4), "avg_price": price, "category": category, "strategy_id": strategy_id}
        rec = {"ts_utc": ts_utc, "ticker": ticker, "side": side, "action": "buy", "qty": qty, "price": price, "fee": fee, "category": category, "strategy_id": strategy_id}
        self.trades.append(rec)
        return rec

    def settle(self, ticker: str, winning_side: str, ts_utc: str) -> float:
        if winning_side not in ("yes", "no"):
            raise ValueError("winning_side must be 'yes' or 'no'")
        pnl_delta = 0.0
        for side in ("yes", "no"):
            pos_key = f"{ticker}:{side}"
            pos = self.positions.pop(pos_key, None)
            if not pos:
                continue
            payout = pos["qty"] * (1.0 if side == winning_side else 0.0)
            cost_basis = pos["qty"] * pos["avg_price"]
            pnl = round(payout - cost_basis, 4)
            self.cash = round(self.cash + payout, 4)
            self.realized_pnl = round(self.realized_pnl + pnl, 4)
            pnl_delta += pnl
            self.trades.append({"ts_utc": ts_utc, "ticker": ticker, "side": side, "action": "settle", "qty": pos["qty"], "payout": payout, "pnl_ex_fee": pnl, "category": pos["category"], "strategy_id": pos["strategy_id"]})
        return round(pnl_delta, 4)

    def summary(self) -> dict[str, Any]:
        by_cat = {c: 0 for c in VALID_CATEGORIES}
        for t in self.trades:
            if t["action"] == "buy":
                by_cat[t["category"]] += 1
        return {
            "starting_cash": self.starting_cash,
            "cash": self.cash,
            "realized_pnl_ex_fee": self.realized_pnl,
            "total_fees": self.total_fees,
            "net_pnl": round(self.realized_pnl - self.total_fees, 4),
            "open_positions": len(self.positions),
            "trades_by_category": by_cat,
        }
