"""Ed25519 request signing for the Kalshi demo trade API.

Signature scheme (Kalshi REST Trade API, Ed25519 key type):
  payload  = timestamp + "\n" + METHOD + "\n" + path(+query) + "\n" + body
  signature = base64(ed25519_sign(private_key, payload))
Headers: KALSHI-ACCESS-KEY-ID, KALSHI-ACCESS-SIGNATURE, KALSHI-ACCESS-TIMESTAMP
Docs: https://trading-api.readme.io/reference/authentication
"""
from __future__ import annotations

import base64
import datetime as _dt

from cryptography.hazmat.primitives import serialization


def load_private_key(pem: str):
    data = pem.encode() if isinstance(pem, str) else pem
    return serialization.load_pem_private_key(data, password=None)


def sign_request(private_key, timestamp: str, method: str, path_with_query: str,
                 body: str = "") -> str:
    payload = f"{timestamp}\n{method.upper()}\n{path_with_query}\n{body}".encode()
    sig = private_key.sign(payload)
    return base64.b64encode(sig).decode()


def utc_timestamp() -> str:
    # Kalshi expects ISO-8601 UTC, e.g. 2026-12-16T12:00:00Z
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def auth_headers(key_id: str, private_key, method: str, path_with_query: str,
                 body: str = "", ts: str | None = None) -> dict:
    ts = ts or utc_timestamp()
    sig = sign_request(private_key, ts, method, path_with_query, body)
    return {
        "KALSHI-ACCESS-KEY-ID": key_id,
        "KALSHI-ACCESS-SIGNATURE": sig,
        "KALSHI-ACCESS-TIMESTAMP": ts,
    }
