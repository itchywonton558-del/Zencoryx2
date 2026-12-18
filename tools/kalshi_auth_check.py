#!/usr/bin/env python3
"""Read-only Kalshi DEMO credential check. Emits only a success/failure token."""
from __future__ import annotations

import os
import sys

DEFAULT_BASE_URL = "https://external-api.demo.kalshi.co/trade-api/v2"


def check_auth(client_factory=None) -> bool:
    key_id = os.environ.get("KALSHI_KEY_ID", "")
    private_key = os.environ.get("KALSHI_PRIVATE_KEY", "")
    if not key_id or not private_key:
        return False
    try:
        if client_factory is None:
            from kalshi.client import KalshiClient

            client_factory = KalshiClient
        client = client_factory(
            api_key_id=key_id,
            private_key_pem=private_key,
            base_url=os.environ.get("KALSHI_BASE_URL", DEFAULT_BASE_URL),
            timeout=20,
        )
        # Authenticated account read only. No order or write endpoint is called.
        _, provenance = client.get_balance()
        return bool(provenance.ok and 200 <= provenance.status < 300)
    except Exception:
        # Deliberately suppress exception details: they may contain remote
        # response material. The user-facing report is only the boolean result.
        return False


if __name__ == "__main__":
    ok = check_auth()
    print("AUTHENTICATION_SUCCEEDED" if ok else "AUTHENTICATION_FAILED")
    sys.exit(0 if ok else 1)
