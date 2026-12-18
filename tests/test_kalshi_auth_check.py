"""Offline safety and signing tests for the canonical read-only auth check."""
from __future__ import annotations

import base64
import unittest
import urllib.request
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa

from tools import kalshi_auth_check as auth


class Response:
    def __init__(self, status=200):
        self.status = status
        self.closed = False

    def read(self, *args, **kwargs):
        raise AssertionError("the authentication check must not read account data")

    def close(self):
        self.closed = True


class Opener:
    def __init__(self, status=200):
        self.response = Response(status)
        self.calls = []

    def __call__(self, request, timeout):
        self.calls.append((request, timeout))
        return self.response


def pem(key) -> str:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode("ascii")


class AuthCheckTests(unittest.TestCase):
    def test_missing_credentials_fail_without_network(self):
        opener = Opener()
        self.assertFalse(auth.check_auth(env={}, opener=opener))
        self.assertEqual(opener.calls, [])

    def test_path_is_not_used_as_a_credential_file_fallback(self):
        opener = Opener()
        with patch("builtins.open", side_effect=AssertionError("file access")):
            ok = auth.check_auth(
                env={"KALSHI_KEY_ID": "id", "KALSHI_PRIVATE_KEY": "/tmp/key.pem"},
                opener=opener,
            )
        self.assertFalse(ok)
        self.assertEqual(opener.calls, [])

    def test_ed25519_signs_one_fixed_demo_balance_get(self):
        key = ed25519.Ed25519PrivateKey.generate()
        opener = Opener()
        env = {
            "KALSHI_KEY_ID": "test-key-id",
            "KALSHI_PRIVATE_KEY": pem(key),
            "KALSHI_BASE_URL": "https://example.invalid",
        }
        self.assertTrue(auth.check_auth(env=env, opener=opener, now_ms=lambda: 1700000000123))
        self.assertEqual(len(opener.calls), 1)
        request, timeout = opener.calls[0]
        self.assertEqual(request.full_url, auth.DEMO_ORIGIN + auth.BALANCE_PATH)
        self.assertEqual(request.method, "GET")
        self.assertEqual(timeout, 15)
        timestamp = request.headers["Kalshi-access-timestamp"]
        signature = base64.b64decode(request.headers["Kalshi-access-signature"])
        message = f"{timestamp}GET{auth.BALANCE_PATH}".encode()
        key.public_key().verify(signature, message)
        self.assertTrue(opener.response.closed)

    def test_rsa_pss_uses_sha256_mgf1_and_digest_length_salt(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        opener = Opener()
        self.assertTrue(
            auth.check_auth(
                env={"KALSHI_KEY_ID": "id", "KALSHI_PRIVATE_KEY": pem(key)},
                opener=opener,
                now_ms=lambda: 1700000000123,
            )
        )
        request, _ = opener.calls[0]
        timestamp = request.headers["Kalshi-access-timestamp"]
        signature = base64.b64decode(request.headers["Kalshi-access-signature"])
        message = f"{timestamp}GET{auth.BALANCE_PATH}".encode()
        key.public_key().verify(
            signature,
            message,
            padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32),
            hashes.SHA256(),
        )

    def test_raw_pkcs8_body_is_supported_without_a_file(self):
        key = ed25519.Ed25519PrivateKey.generate()
        raw = pem(key).splitlines()
        body = "".join(line for line in raw if not line.startswith("-----"))
        opener = Opener()
        self.assertTrue(
            auth.check_auth(
                env={"KALSHI_KEY_ID": "id", "KALSHI_PRIVATE_KEY": body},
                opener=opener,
            )
        )

    def test_non_200_and_network_errors_fail_closed(self):
        key = pem(ed25519.Ed25519PrivateKey.generate())
        env = {"KALSHI_KEY_ID": "id", "KALSHI_PRIVATE_KEY": key}
        self.assertFalse(auth.check_auth(env=env, opener=Opener(401)))

        def fail(*args, **kwargs):
            raise OSError("sensitive remote detail must not escape")

        self.assertFalse(auth.check_auth(env=env, opener=fail))

    def test_main_prints_only_a_boolean_token(self):
        with patch.object(auth, "check_auth", return_value=False):
            with patch("builtins.print") as output:
                self.assertEqual(auth.main(), 1)
        output.assert_called_once_with("AUTHENTICATION_FAILED")

    def test_workflow_is_dispatch_only_and_uses_exact_secret_names(self):
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github/workflows/kalshi-auth-check.yml").read_text()
        self.assertIn("workflow_dispatch:", workflow)
        self.assertNotIn("schedule:", workflow)
        self.assertNotIn("push:", workflow)
        self.assertIn("secrets.KALSHI_KEY_ID", workflow)
        self.assertIn("secrets.KALSHI_PRIVATE_KEY", workflow)
        self.assertIn("python tools/kalshi_auth_check.py", workflow)
        self.assertNotIn("config/kalshi_demo_credentials.env", workflow)
        self.assertNotIn("place_order", workflow)
        self.assertNotIn("create_order", workflow)


if __name__ == "__main__":
    unittest.main()
