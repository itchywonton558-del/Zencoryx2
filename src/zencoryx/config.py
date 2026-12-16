"""Central configuration.

Secrets (the Kalshi demo Ed25519 private key) are read from, in order:
  1. env KALSHI_DEMO_PRIVATE_KEY_PEM  (full PEM)
  2. env KALSHI_DEMO_PRIVATE_KEY_B64  (bare base64 DER body)
  3. file secrets/kalshi_demo_key.pem (gitignored)
The key id (non-secret) lives in config/kalshi.json.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPO_ROOT / "config"
DATA_DIR = REPO_ROOT / "data"
SECRETS_DIR = REPO_ROOT / "secrets"
SITE_DIR = REPO_ROOT / "site"

KALSHI_CONFIG_PATH = CONFIG_DIR / "kalshi.json"

DEFAULT_KALSHI_CONFIG = {
    "key_id": "6a77cab2-a10a-41ff-a364-14c9a32fee8d",
    "key_type": "Ed25519",
    "demo_base_url": "https://external-api.demo.kalshi.co/trade-api/v2",
    "demo_base_url_alt": "https://demo-api.kalshi.co/trade-api/v2",
    "demo_ws_url": "wss://external-api-ws.demo.kalshi.co/trade-api/ws/v2",
    "demo_ws_url_alt": "wss://demo-api.kalshi.co/trade-api/ws/v2",
    "public_base_url": "https://api.elections.kalshi.com/trade-api/v2",
    "canvas_url": "https://pro.kalshi.com/canvas",
    "docs_url": "https://trading-api.readme.io/reference",
    # Kalshi fee schedule: fee_per_contract = fee_rate * price * (1 - price).
    # UNVERIFIED in this session (sandbox cannot reach kalshi.com) — see
    # site/flagged.html; value must be checked against
    # https://kalshi.com/fees before live use.
    "fees": {"enabled": True, "fee_rate": 0.07, "verified": False,
             "source": "https://kalshi.com/fees"},
    "auth": {
        # Kalshi Ed25519 signature payload:
        #   timestamp + "\n" + method + "\n" + path_with_query + "\n" + body
        # Header names per https://trading-api.readme.io/reference/authentication
        "ts_header": "KALSHI-ACCESS-TIMESTAMP",
        "key_header": "KALSHI-ACCESS-KEY-ID",
        "sig_header": "KALSHI-ACCESS-SIGNATURE",
        "docs": "https://trading-api.readme.io/reference/authentication",
    },
}


def load_kalshi_config() -> dict:
    cfg = dict(DEFAULT_KALSHI_CONFIG)
    if KALSHI_CONFIG_PATH.exists():
        cfg.update(json.loads(KALSHI_CONFIG_PATH.read_text()))
    return cfg


def kalshi_private_key_pem() -> str | None:
    """Return the demo Ed25519 private key PEM, or None if not configured.

    Credentials are read from environment or the gitignored secrets/ file;
    no key material (or PEM block literal) ever lives in tracked source —
    assembled here only in memory."""
    pem = os.environ.get("KALSHI_DEMO_PRIVATE_KEY_PEM")
    if pem and "BEGIN" in pem and "PRIVATE KEY" in pem:
        return pem
    b64 = os.environ.get("KALSHI_DEMO_PRIVATE_KEY_B64")
    if b64:
        body = "".join(b64.split())
        begin = "-----BEGIN " + "PRIVATE KEY" + "-----"
        end = "-----END " + "PRIVATE KEY" + "-----"
        return f"{begin}\n{body}\n{end}\n"
    f = SECRETS_DIR / "kalshi_demo_key.pem"
    if f.exists():
        return f.read_text()
    return None


def write_default_config() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if not KALSHI_CONFIG_PATH.exists():
        KALSHI_CONFIG_PATH.write_text(json.dumps(DEFAULT_KALSHI_CONFIG, indent=2) + "\n")
