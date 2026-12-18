"""Read-only Kalshi DEMO authentication check.

Official endpoint: https://external-api.demo.kalshi.co/trade-api/v2
Official signing reference: https://docs.kalshi.com/getting_started/api_keys

The only network operation is a signed GET of /portfolio/balance on the exact
Demo HTTPS host. This module has no order function and does not follow
redirects. Credentials come only from KALSHI_KEY_ID and KALSHI_PRIVATE_KEY.
The process output is one boolean; response bodies and account values are
never printed or persisted.
"""

from __future__ import annotations

import base64
import http.client
import os
import ssl
import sys
import time
from typing import Mapping

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

DEMO_HOST = "external-api.demo.kalshi.co"
API_PATH = "/trade-api/v2/portfolio/balance"
SIGNING_PATH = API_PATH
KEY_ID_ENV = "KALSHI_KEY_ID"
PRIVATE_KEY_ENV = "KALSHI_PRIVATE_KEY"
RESPONSE_TIMEOUT_SECONDS = 20


def load_ed25519_private_key(secret: str) -> Ed25519PrivateKey:
    """Load a PEM Ed25519 key without writing it to disk or logging it."""
    if not secret:
        raise ValueError("missing private key")
    # Actions secrets can preserve a PEM as literal backslash-n sequences.
    pem = secret.strip().replace("\\n", "\n")
    key = serialization.load_pem_private_key(pem.encode("utf-8"), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("key is not Ed25519")
    return key


def signed_get_headers(key_id: str, private_key: Ed25519PrivateKey, timestamp_ms: str) -> dict[str, str]:
    """Sign timestamp_ms + GET + path, with no query string or request body."""
    message = f"{timestamp_ms}GET{SIGNING_PATH}".encode("ascii")
    signature = base64.b64encode(private_key.sign(message)).decode("ascii")
    return {
        "Accept": "application/json",
        "KALSHI-ACCESS-KEY": key_id,
        "KALSHI-ACCESS-TIMESTAMP": timestamp_ms,
        "KALSHI-ACCESS-SIGNATURE": signature,
    }


def check_authentication(
    environ: Mapping[str, str] | None = None,
    connection_factory=http.client.HTTPSConnection,
    timestamp_ms: str | None = None,
) -> bool:
    """Return True only for HTTP 200 from the signed Demo balance GET.

    All failures collapse to False deliberately: credential material, response
    bodies, account data, and diagnostic details must not enter run logs.
    ``http.client`` does not automatically follow redirects, so credentials
    cannot be forwarded to another host by a redirect response.
    """
    env = os.environ if environ is None else environ
    key_id = env.get(KEY_ID_ENV, "")
    private_key_secret = env.get(PRIVATE_KEY_ENV, "")
    if not key_id or not private_key_secret:
        return False

    connection = None
    try:
        private_key = load_ed25519_private_key(private_key_secret)
        timestamp = timestamp_ms or str(time.time_ns() // 1_000_000)
        headers = signed_get_headers(key_id, private_key, timestamp)
        connection = connection_factory(
            DEMO_HOST,
            timeout=RESPONSE_TIMEOUT_SECONDS,
            context=ssl.create_default_context(),
        )
        connection.request("GET", API_PATH, headers=headers)
        response = connection.getresponse()
        # Do not read or retain the account response body.
        return response.status == 200
    except Exception:
        return False
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass


def main() -> int:
    succeeded = check_authentication()
    sys.stdout.write(f"authentication_succeeded={'true' if succeeded else 'false'}\n")
    return 0 if succeeded else 1


if __name__ == "__main__":
    raise SystemExit(main())
