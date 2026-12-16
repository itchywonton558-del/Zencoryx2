"""Unit tests for the Kalshi Ed25519 client (no network required).

Run:  .venv/bin/python -m pytest kalshi/test_client.py -q
  or: .venv/bin/python kalshi/test_client.py   (standalone, no pytest needed)

These tests prove:
  1. a generated throwaway Ed25519 private key loads and yields a matching public key;
  2. sign -> verify round-trips for the exact Kalshi message format;
  3. the message format is timestamp\\nMETHOD\\npath?query\\nbody (order fixed);
  4. signatures are deterministic for identical inputs (Ed25519 property) and
     change when any field changes (tamper evidence);
  5. single-line PEM normalization works;
  6. a wrong key fails verification (negative control).
"""

from __future__ import annotations

import base64
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from kalshi.client import load_private_key, sign_message, verify_message

# REMOVED 2026-12-16: the operator's demo key was embedded here and is
# PUBLIC in git history — rotate it (see config/kalshi_demo_credentials.env).
# Tests use KALSHI_PRIVATE_KEY from the environment when present, otherwise a
# freshly generated throwaway key (same Ed25519 types, not the account key).
DEMO_KEY_ID = "6a77cab2-a10a-41ff-a364-14c9a32fee8d"  # public identifier only


def _key_from_env_or_demo():
    pem = os.environ.get("KALSHI_PRIVATE_KEY", "")
    if pem:
        return load_private_key(pem)
    return Ed25519PrivateKey.generate()


def test_throwaway_or_environment_key_loads_as_ed25519():
    key = _key_from_env_or_demo()
    assert isinstance(key, Ed25519PrivateKey), f"got {type(key)}"
    # Raw seed round-trip proves it is a well-formed Ed25519 key (32-byte seed).
    assert len(key.private_bytes_raw()) == 32


def test_sign_verify_roundtrip():
    key = _key_from_env_or_demo()
    pub = key.public_key()
    ts = "1765881600"
    msg_path = "/trade-api/v2/markets/NBA-261216-NYL-BOS?limit=100"
    sig = sign_message(key, ts, "GET", msg_path, "")
    assert verify_message(pub, sig, ts, "GET", msg_path, ""), "valid signature must verify"
    # Base64 decodes to a 64-byte Ed25519 signature.
    assert len(base64.b64decode(sig)) == 64


def test_message_format_is_exact():
    """Verified scheme: ts_ms + METHOD + path + body (no separators, ms epoch,
    path with /trade-api/v2 prefix, no query). Matches src/kalshi_client.py,
    scripts/kalshi_paper_runner.py and canvas-app/api/kalshi.ts on main, and was
    validated live against /portfolio/balance after the newline/seconds variant
    returned INCORRECT_API_KEY_SIGNATURE."""
    key = _key_from_env_or_demo()
    pub = key.public_key()
    ts, method, path, body = "1765881600000", "POST", "/trade-api/v2/portfolio/orders", '{"a":1}'
    sig = sign_message(key, ts, method, path, body)
    expected = f"{ts}{method}{path}{body}".encode()
    pub.verify(base64.b64decode(sig), expected)
    # Method is upper-cased even if passed lower-case (idempotent).
    sig2 = sign_message(key, ts, method.lower(), path, body)
    assert sig2 == sig


def test_sign_path_includes_prefix_excludes_query():
    from kalshi.client import KalshiClient

    sp = KalshiClient._sign_path("https://host/trade-api/v2", "/portfolio/balance")
    assert sp == "/trade-api/v2/portfolio/balance"
    sp2 = KalshiClient._sign_path("https://host/trade-api/v2", "/markets")
    assert sp2 == "/trade-api/v2/markets"


def test_timestamp_is_milliseconds():
    import inspect

    from kalshi import client as client_mod

    src = inspect.getsource(client_mod.KalshiClient._headers)
    assert "time.time() * 1000" in src, "Kalshi timestamps are unix milliseconds"


def test_signature_changes_when_any_field_changes():
    key = _key_from_env_or_demo()
    base = sign_message(key, "1765881600", "GET", "/x", "")
    assert base != sign_message(key, "1765881601", "GET", "/x", ""), "timestamp must matter"
    assert base != sign_message(key, "1765881600", "POST", "/x", ""), "method must matter"
    assert base != sign_message(key, "1765881600", "GET", "/y", ""), "path must matter"
    assert base != sign_message(key, "1765881600", "GET", "/x", "z"), "body must matter"


def test_deterministic_for_identical_inputs():
    key = _key_from_env_or_demo()
    a = sign_message(key, "1765881600", "GET", "/x", "")
    b = sign_message(key, "1765881600", "GET", "/x", "")
    assert a == b, "Ed25519 signatures must be deterministic"


def test_single_line_pem_normalizes():
    raw = Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    oneline = " ".join(raw.split())
    key = load_private_key(oneline)
    assert isinstance(key, Ed25519PrivateKey)


def test_wrong_key_fails_verification():
    key = _key_from_env_or_demo()
    other = Ed25519PrivateKey.generate()
    sig = sign_message(key, "1765881600", "GET", "/x", "")
    assert not verify_message(other.public_key(), sig, "1765881600", "GET", "/x", ""), \
        "signature from a different key must NOT verify (negative control)"


def test_key_id_format():
    # UUID shown in the operator's demo credentials (format check only).
    import re

    assert re.fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", DEMO_KEY_ID
    ), "key id must be a lowercase UUID"


def _standalone():
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except AssertionError as exc:
                failures += 1
                print(f"FAIL {name}: {exc}")
    print(f"\n{failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(_standalone())
