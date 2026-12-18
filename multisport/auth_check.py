"""Read-only Kalshi DEMO authentication check (CI only).

Reads KALSHI_KEY_ID + KALSHI_PRIVATE_KEY from the environment (GitHub
Actions secrets). Performs ONE signed GET /portfolio/balance and reports
only whether authentication succeeded. Places NO orders. Never prints,
saves, or commits secret values.

Exit codes: 0 = authenticated, 1 = credentials missing, 2 = auth failed,
3 = unreachable (network). The workflow maps these to step outcomes.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from engine import kalshi_client


def main() -> int:
    if not kalshi_client.has_credentials():
        print("AUTH_CHECK: credentials missing (KALSHI_KEY_ID / KALSHI_PRIVATE_KEY not set)")
        return 1
    try:
        status, payload = kalshi_client.get_balance()
    except Exception as exc:  # signing errors, missing cryptography, etc.
        print(f"AUTH_CHECK: failed ({type(exc).__name__})")
        return 2
    if status == 0:
        print("AUTH_CHECK: unreachable (network error)")
        return 3
    if status == 200:
        # Report only success + non-sensitive shape (balance field name only).
        keys = sorted((payload or {}).keys())
        print(f"AUTH_CHECK: succeeded (HTTP 200, response keys: {keys})")
        return 0
    print(f"AUTH_CHECK: failed (HTTP {status})")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
