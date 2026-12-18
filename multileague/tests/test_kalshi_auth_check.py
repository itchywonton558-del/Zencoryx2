from __future__ import annotations

import base64
import contextlib
import io
import unittest
from unittest import mock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from multileague import kalshi_auth_check as auth


class FakeResponse:
    def __init__(self, status: int):
        self.status = status


class FakeConnection:
    def __init__(self, status: int = 200):
        self.status = status
        self.calls = []
        self.closed = False
        self.host = None
        self.kwargs = None

    def request(self, method, path, headers):
        self.calls.append((method, path, headers))

    def getresponse(self):
        return FakeResponse(self.status)

    def close(self):
        self.closed = True


class AuthenticationCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.private_key = Ed25519PrivateKey.generate()
        cls.pem = cls.private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode("ascii")
        cls.env = {"KALSHI_KEY_ID": "test-key-id", "KALSHI_PRIVATE_KEY": cls.pem}

    def factory(self, connection):
        def create(host, **kwargs):
            connection.host = host
            connection.kwargs = kwargs
            return connection
        return create

    def test_http_200_is_success_and_signature_is_exact(self):
        connection = FakeConnection(200)
        succeeded = auth.check_authentication(
            self.env,
            connection_factory=self.factory(connection),
            timestamp_ms="1700000000123",
        )
        self.assertTrue(succeeded)
        self.assertTrue(connection.closed)
        self.assertEqual(connection.host, "external-api.demo.kalshi.co")
        self.assertEqual(connection.kwargs["timeout"], 20)
        self.assertEqual(len(connection.calls), 1)
        method, path, headers = connection.calls[0]
        self.assertEqual((method, path), ("GET", "/trade-api/v2/portfolio/balance"))
        self.assertEqual(headers["KALSHI-ACCESS-KEY"], "test-key-id")
        self.assertEqual(headers["KALSHI-ACCESS-TIMESTAMP"], "1700000000123")
        message = b"1700000000123GET/trade-api/v2/portfolio/balance"
        self.private_key.public_key().verify(
            base64.b64decode(headers["KALSHI-ACCESS-SIGNATURE"]), message
        )

    def test_escaped_newline_pem_is_supported(self):
        connection = FakeConnection(200)
        env = dict(self.env, KALSHI_PRIVATE_KEY=self.pem.replace("\n", "\\n"))
        self.assertTrue(auth.check_authentication(
            env, connection_factory=self.factory(connection), timestamp_ms="1"
        ))

    def test_missing_exact_secret_names_fail_closed_without_network(self):
        factory = mock.Mock()
        self.assertFalse(auth.check_authentication({}, connection_factory=factory))
        self.assertFalse(auth.check_authentication(
            {"KALSHI_API_KEY_ID": "wrong-name", "KALSHI_PRIVATE_KEY": self.pem},
            connection_factory=factory,
        ))
        factory.assert_not_called()

    def test_malformed_or_wrong_key_type_fails_closed_without_network(self):
        factory = mock.Mock()
        self.assertFalse(auth.check_authentication(
            {"KALSHI_KEY_ID": "id", "KALSHI_PRIVATE_KEY": "not-a-key"},
            connection_factory=factory,
        ))
        factory.assert_not_called()

    def test_non_200_and_redirect_are_not_success(self):
        for status in (201, 301, 302, 401, 429, 500):
            with self.subTest(status=status):
                connection = FakeConnection(status)
                self.assertFalse(auth.check_authentication(
                    self.env,
                    connection_factory=self.factory(connection),
                    timestamp_ms="1",
                ))
                self.assertEqual(len(connection.calls), 1)
                self.assertTrue(connection.closed)

    def test_network_error_is_boolean_false(self):
        def broken_factory(*args, **kwargs):
            raise OSError("synthetic network failure")
        self.assertFalse(auth.check_authentication(
            self.env, connection_factory=broken_factory, timestamp_ms="1"
        ))

    def test_main_prints_only_the_boolean(self):
        for succeeded, expected, code in ((True, "true", 0), (False, "false", 1)):
            with self.subTest(succeeded=succeeded):
                output = io.StringIO()
                with mock.patch.object(auth, "check_authentication", return_value=succeeded):
                    with contextlib.redirect_stdout(output):
                        result = auth.main()
                self.assertEqual(result, code)
                self.assertEqual(output.getvalue(), f"authentication_succeeded={expected}\n")


if __name__ == "__main__":
    unittest.main()
