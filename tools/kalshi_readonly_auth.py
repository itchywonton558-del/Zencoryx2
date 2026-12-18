"""One read-only demo balance check. Never log secrets or response details.

https://docs.kalshi.com/getting_started/api_environments
https://docs.kalshi.com/getting_started/api_keys
https://docs.kalshi.com/api-reference/portfolio/get-balance
"""
import base64
import json
import os
import time
import urllib.request

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

HOST = "https://external-api.demo.kalshi.co"
PATH = "/trade-api/v2/portfolio/balance"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def check(key_id, pem, opener=None, now=None):
    if not key_id or not pem:
        return False
    try:
        key = serialization.load_pem_private_key(pem.encode(), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            return False
        timestamp = str(int((time.time() if now is None else now) * 1000))
        signature = base64.b64encode(key.sign(f"{timestamp}GET{PATH}".encode())).decode()
        request = urllib.request.Request(HOST + PATH, method="GET", headers={
            "KALSHI-ACCESS-KEY": key_id,
            "KALSHI-ACCESS-TIMESTAMP": timestamp,
            "KALSHI-ACCESS-SIGNATURE": signature,
        })
        client = opener or urllib.request.build_opener(NoRedirect())
        with client.open(request, timeout=15) as response:
            if response.status != 200:
                return False
            body = json.loads(response.read(65536))
            return isinstance(body, dict) and type(body.get("balance")) is int
    except Exception:
        # Network, parsing, or credential errors are intentionally indistinguishable.
        return False


def main():
    ok = check(os.environ.get("KALSHI_KEY_ID", ""), os.environ.get("KALSHI_PRIVATE_KEY", ""))
    print("Authentication succeeded." if ok else "Authentication did not succeed.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
