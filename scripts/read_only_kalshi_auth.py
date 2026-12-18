"""Read-only Kalshi demo authentication probe. Prints success/failure only."""
from __future__ import annotations

import os
import sys


def main() -> int:
    key_id = os.environ.get("KALSHI_KEY_ID", "")
    private_key = os.environ.get("KALSHI_PRIVATE_KEY", "")
    if not key_id or not private_key:
        print("Kalshi demo authentication failed")
        return 1
    try:
        from kalshi.client import KalshiClient

        client = KalshiClient(
            api_key_id=key_id,
            private_key_pem=private_key,
            base_url="https://external-api.demo.kalshi.co/trade-api/v2",
            timeout=20,
        )
        # Signed, read-only account endpoint. No order methods are called.
        _, provenance = client.get_balance()
        if provenance.status != 200:
            print("Kalshi demo authentication failed")
            return 1
        print("Kalshi demo authentication succeeded")
        return 0
    except Exception:
        # Deliberately suppress exception details: they can contain URL or
        # response text. Credential values are never logged or persisted.
        print("Kalshi demo authentication failed")
        return 1


if __name__ == "__main__":
    sys.exit(main())
