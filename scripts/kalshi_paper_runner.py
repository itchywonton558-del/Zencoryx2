#!/usr/bin/env python3
"""Safe Kalshi demo monitor & paper-trading CLI (env-only secrets, dry-run by default).

Never hardcode or pass private keys on the command line. Rotate any previously exposed key first:
  export KALSHI_DEMO_KEY_ID="your-new-rotated-demo-key-id"
  export KALSHI_DEMO_PRIVATE_KEY_PATH="/path/outside/repo/kalshi_demo_ed25519.pem"
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from nba_lab.kalshi_client import (  # noqa: E402
    DEMO_REST_PRIMARY,
    build_auth_headers,
    fee_table_21_rows,
    load_demo_credentials,
)


def fetch_public_nba_markets(series_ticker: str = "KXNBAGAME", limit: int = 20) -> dict:
    """Query public unauthenticated Kalshi demo market endpoint (read-only)."""
    url = f"{DEMO_REST_PRIMARY}/markets?series_ticker={series_ticker}&status=open&limit={limit}"
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Zencoryx2-NBA-Lab/0.1"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Kalshi demo monitor & paper runner (no live real-money orders).")
    parser.add_argument("--series", default="KXNBAGAME", help="Kalshi NBA series ticker (KXNBAGAME, KXNBASPREAD, KXNBATOTAL).")
    parser.add_argument("--check-auth", action="store_true", help="Verify env-var credentials and sign /portfolio/balance (read-only).")
    parser.add_argument("--print-fees", action="store_true", help="Print the verified 21-row July 7, 2026 fee table.")
    parser.add_argument("--live-public", action="store_true", help="Fetch public unauthenticated demo markets.")
    args = parser.parse_args()

    if args.print_fees:
        print(json.dumps(fee_table_21_rows(100), indent=2))
        return 0

    if args.live_public:
        data = fetch_public_nba_markets(args.series)
        print(json.dumps(data, indent=2))
        return 0

    if args.check_auth:
        creds = load_demo_credentials()
        ts_ms = str(int(time.time() * 1000))
        path = "/trade-api/v2/portfolio/balance"
        headers = build_auth_headers(ts_ms, "GET", path, creds["key_id"], creds["private_key_pem"])
        url = f"{creds['base_url']}/portfolio/balance"
        req = urllib.request.Request(url, headers={**headers, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            print(resp.read().decode("utf-8"))
        return 0

    print("Dry-run mode: pass --print-fees, --live-public, or --check-auth (requires env vars). No orders placed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
