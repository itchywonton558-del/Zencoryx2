#!/usr/bin/env python3
"""Read-only Kalshi DEMO credential check.

This utility makes exactly one authenticated GET request to the demo account
balance endpoint. It does not persist or print the response, does not call any
order endpoints, and reports only a success/failure status.

Required environment:
  KALSHI_API_KEY_ID  mapped from the GitHub Actions secret KALSHI_KEY_ID
  KALSHI_PRIVATE_KEY mapped from the GitHub Actions secret KALSHI_PRIVATE_KEY
"""
from __future__ import annotations

import os
import sys
from typing import Callable

from kalshi.client import DEFAULT_BASES, KalshiClient


def check_auth(
    key_id: str,
    private_key: str,
    client_factory: Callable[..., KalshiClient] = KalshiClient,
) -> bool:
    """Return whether the signed, read-only demo account request succeeds.

    Exceptions are intentionally swallowed here: API errors may contain
    response details and must never be copied into a workflow log.
    """
    if not key_id or not private_key:
        return False
    try:
        client = client_factory(
            api_key_id=key_id,
            private_key_pem=private_key,
            base_url=DEFAULT_BASES[0],
        )
        # Exactly one GET; deliberately do not inspect or serialize account data.
        client.get_balance()
        return True
    except Exception:  # noqa: BLE001 - status-only output is a security property
        return False


def main() -> int:
    ok = check_auth(
        os.environ.get("KALSHI_API_KEY_ID", ""),
        os.environ.get("KALSHI_PRIVATE_KEY", ""),
    )
    print("authentication succeeded" if ok else "authentication failed")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
