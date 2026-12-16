"""Fail-closed Kalshi DEMO API v2 Ed25519 client & guarded order executor.

Safety invariants:
1. Credentials load strictly from environment variables:
   - KALSHI_DEMO_KEY_ID (or KALSHI_KEY_ID)
   - KALSHI_DEMO_PRIVATE_KEY_PEM (or KALSHI_PRIVATE_KEY)
   No key material is ever hardcoded, logged, or persisted to disk.
2. Signing follows the verified Kalshi Trade API v2 spec:
   message = f"{timestamp_ms}{METHOD.upper()}{path_without_query}{body}"
   Official docs: https://docs.kalshi.com/getting_started/api_keys
3. Order placement is DOUBLE-GATED and defaults to dry-run:
   - Requires mode="execute_demo"
   - Requires ALLOW_DEMO_TRADES == "1"
   - Requires gate_status["bet_surface"] == "UNLOCKED" (all validation gates passing)
   - Requires base URL restricted to *.demo.kalshi.co (never production real-money host!)
   - Enforces max contracts per order & max notional USD cap.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import os
import time
from typing import Any, Mapping
from urllib.parse import urlparse

DEMO_HOSTS = {"external-api.demo.kalshi.co", "demo-api.kalshi.co"}
DEFAULT_DEMO_BASE = "https://external-api.demo.kalshi.co/trade-api/v2"
API_PREFIX = "/trade-api/v2"
MAX_CONTRACTS_PER_ORDER = 10
MAX_NOTIONAL_USD_PER_ORDER = 10.00


def build_sign_message(timestamp_ms: str, method: str, path_with_query: str, body: str = "") -> bytes:
    """Construct the exact Kalshi v2 signing payload (excludes query string)."""
    raw_path = path_with_query.split("?", 1)[0]
    if not raw_path.startswith(API_PREFIX):
        raw_path = API_PREFIX + ("" if raw_path.startswith("/") else "/") + raw_path
    return f"{timestamp_ms}{method.upper()}{raw_path}{body}".encode("utf-8")


def normalize_pem(raw: str) -> str:
    s = (raw or "").strip().replace("\\n", "\n")
    if not s:
        return ""
    if "BEGIN" in s:
        return s if s.endswith("\n") else s + "\n"
    b64 = "".join(s.split())
    lines = [b64[i:i + 64] for i in range(0, len(b64), 64)]
    hdr = "-----BEGIN " + "PRIVATE KEY-----"
    ftr = "-----END " + "PRIVATE KEY-----"
    return "\n".join([hdr, *lines, ftr, ""])


def sign_with_ed25519_key(private_key: Any, message: bytes) -> str:
    """Return base64-encoded Ed25519 signature (works with cryptography Ed25519PrivateKey)."""
    sig = private_key.sign(message)
    return base64.b64encode(sig).decode("ascii")


def verify_demo_base_url(base_url: str) -> str:
    parsed = urlparse(base_url)
    if parsed.scheme != "https" or parsed.hostname not in DEMO_HOSTS:
        raise ValueError(
            f"Refusing non-demo Kalshi host {base_url!r}; allowed demo hosts: {sorted(DEMO_HOSTS)}"
        )
    return base_url.rstrip("/")


@dataclass(frozen=True)
class ExecutionCheck:
    allowed: bool
    mode: str
    reasons: list[str]
    request_preview: dict[str, Any]


def evaluate_order_guard(
    *,
    ticker: str,
    side: str,
    count: int,
    limit_price_dollars: float,
    strategy_id: str,
    gate_status: Mapping[str, Any],
    execute_demo: bool = False,
    env: Mapping[str, str] | None = None,
    base_url: str = DEFAULT_DEMO_BASE,
) -> ExecutionCheck:
    """Evaluate every safety invariant before sending (or dry-running) a Kalshi demo order."""
    environ = env if env is not None else os.environ
    reasons: list[str] = []

    try:
        checked_base = verify_demo_base_url(base_url)
    except ValueError as exc:
        reasons.append(str(exc))
        checked_base = ""

    if side not in ("yes", "no"):
        reasons.append(f"invalid side {side!r}; must be 'yes' or 'no'")
    if not ticker or not ticker.startswith("KXNBA"):
        reasons.append(f"ticker {ticker!r} outside NBA KXNBA* universe")
    if count <= 0 or count > MAX_CONTRACTS_PER_ORDER:
        reasons.append(f"count {count} outside [1, {MAX_CONTRACTS_PER_ORDER}] cap")
    if not (0.01 <= limit_price_dollars <= 0.99):
        reasons.append(f"limit price {limit_price_dollars} outside [0.01, 0.99]")
    notional = count * limit_price_dollars
    if notional > MAX_NOTIONAL_USD_PER_ORDER:
        reasons.append(f"notional ${notional:.2f} exceeds ${MAX_NOTIONAL_USD_PER_ORDER:.2f} cap")

    bet_surface = str(gate_status.get("bet_surface", "LOCKED")).upper()
    if bet_surface != "UNLOCKED":
        reasons.append(f"bet_surface is {bet_surface} (requires UNLOCKED after passing validation gates)")

    key_id = environ.get("KALSHI_DEMO_KEY_ID") or environ.get("KALSHI_KEY_ID") or ""
    pem = environ.get("KALSHI_DEMO_PRIVATE_KEY_PEM") or environ.get("KALSHI_PRIVATE_KEY") or ""
    allow_flag = environ.get("ALLOW_DEMO_TRADES", "0")

    if execute_demo:
        if allow_flag != "1":
            reasons.append("ALLOW_DEMO_TRADES is not '1'")
        if not key_id or not pem:
            reasons.append("Missing KALSHI_DEMO_KEY_ID / KALSHI_DEMO_PRIVATE_KEY_PEM in environment")

    client_order_id = f"zc-quant-{strategy_id}-{ticker}-{side}-{int(time.time())}"
    body = {
        "ticker": ticker,
        "action": "buy",
        "side": side,
        "type": "limit",
        "count": count,
        "client_order_id": client_order_id,
    }
    if side == "yes":
        body["yes_price_dollars"] = f"{limit_price_dollars:.4f}"
    else:
        body["no_price_dollars"] = f"{limit_price_dollars:.4f}"

    return ExecutionCheck(
        allowed=execute_demo and len(reasons) == 0,
        mode="execute_demo" if execute_demo else "dry_run",
        reasons=reasons,
        request_preview={
            "method": "POST",
            "url": f"{checked_base}/portfolio/orders" if checked_base else "",
            "body": body,
            "notional_usd": round(notional, 4),
            "docs_url": "https://docs.kalshi.com/api-reference/orders/create-order-v2",
        },
    )


def format_headers(key_id: str, private_key: Any, method: str, path_with_query: str, body: str = "") -> dict[str, str]:
    ts = str(int(time.time() * 1000))
    msg = build_sign_message(ts, method, path_with_query, body)
    return {
        "KALSHI-ACCESS-KEY": key_id,
        "KALSHI-ACCESS-TIMESTAMP": ts,
        "KALSHI-ACCESS-SIGNATURE": sign_with_ed25519_key(private_key, msg),
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


def cli_main() -> int:
    """Default safe CLI entry: emits a dry-run guard check report JSON (never sends an order)."""
    sample = evaluate_order_guard(
        ticker="KXNBAGAME-26DEC16WASBOS-BOS",
        side="yes",
        count=1,
        limit_price_dollars=0.50,
        strategy_id="Q-H1",
        gate_status={"bet_surface": "LOCKED"},
        execute_demo=False,
    )
    print(json.dumps({
        "allowed": sample.allowed,
        "mode": sample.mode,
        "reasons": sample.reasons,
        "request_preview": sample.request_preview,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(cli_main())
