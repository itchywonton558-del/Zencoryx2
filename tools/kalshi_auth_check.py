#!/usr/bin/env python3
"""Fail-closed, read-only Kalshi DEMO authentication check.

Exactly one signed ``GET /trade-api/v2/portfolio/balance`` is attempted when
both required environment variables are present. The response body is never
read, logged, or persisted. No credential file, path fallback, base-URL
override, order method, or account-data output is supported.

Official signing reference:
https://docs.kalshi.com/getting_started/api_keys
"""
from __future__ import annotations

import base64
import os
import sys
import time
import urllib.request
from typing import Callable, Mapping

DEMO_ORIGIN = "https://external-api.demo.kalshi.co"
BALANCE_PATH = "/trade-api/v2/portfolio/balance"
REQUIRED_ENV = ("KALSHI_KEY_ID", "KALSHI_PRIVATE_KEY")


def _private_key_pem(raw: str) -> bytes:
    """Return PEM bytes without ever interpreting the input as a file path."""
    value = raw.strip().replace("\\n", "\n")
    if not value:
        raise ValueError("empty private key")
    if "-----BEGIN" not in value:
        # GitHub secrets sometimes contain only the PKCS#8 base64 body.
        body = "".join(value.split())
        value = "\n".join(
            ["-----BEGIN PRIVATE KEY-----"]
            + [body[i : i + 64] for i in range(0, len(body), 64)]
            + ["-----END PRIVATE KEY-----"]
        )
    return (value.rstrip() + "\n").encode("utf-8")


def _signature(private_key, message: bytes) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa

    if isinstance(private_key, ed25519.Ed25519PrivateKey):
        return private_key.sign(message)
    if isinstance(private_key, rsa.RSAPrivateKey):
        algorithm = hashes.SHA256()
        return private_key.sign(
            message,
            padding.PSS(
                mgf=padding.MGF1(algorithm),
                salt_length=algorithm.digest_size,
            ),
            algorithm,
        )
    raise ValueError("unsupported private key type")


def check_auth(
    *,
    env: Mapping[str, str] | None = None,
    opener: Callable | None = None,
    now_ms: Callable[[], int] | None = None,
) -> bool:
    """Return only the authentication boolean; suppress all remote details."""
    values = os.environ if env is None else env
    key_id = values.get("KALSHI_KEY_ID", "").strip()
    raw_key = values.get("KALSHI_PRIVATE_KEY", "").strip()
    if not key_id or not raw_key:
        return False

    response = None
    try:
        from cryptography.hazmat.primitives.serialization import load_pem_private_key

        private_key = load_pem_private_key(_private_key_pem(raw_key), password=None)
        timestamp = str((now_ms or (lambda: time.time_ns() // 1_000_000))())
        message = f"{timestamp}GET{BALANCE_PATH}".encode("utf-8")
        request = urllib.request.Request(
            DEMO_ORIGIN + BALANCE_PATH,
            headers={
                "KALSHI-ACCESS-KEY": key_id,
                "KALSHI-ACCESS-TIMESTAMP": timestamp,
                "KALSHI-ACCESS-SIGNATURE": base64.b64encode(
                    _signature(private_key, message)
                ).decode("ascii"),
                "Accept": "application/json",
            },
            method="GET",
        )
        response = (opener or urllib.request.urlopen)(request, timeout=15)
        return response.status == 200
    except Exception:
        # Exception text can contain URLs, response bodies, or key material.
        return False
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:
                pass


def main() -> int:
    ok = check_auth()
    print("AUTHENTICATION_SUCCEEDED" if ok else "AUTHENTICATION_FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
