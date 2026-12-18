"""Security and behavior tests for the read-only Kalshi auth check."""
from __future__ import annotations

import contextlib
import io
import os
import unittest
from unittest.mock import patch

from kalshi.client import DEFAULT_BASES
from tools.kalshi_auth_check import check_auth, main


class FakeClient:
    def __init__(self, *, api_key_id, private_key_pem, base_url):
        self.kwargs = {
            "api_key_id": api_key_id,
            "private_key_pem": private_key_pem,
            "base_url": base_url,
        }
        self.calls = []

    def get_balance(self):
        self.calls.append(("GET", "/portfolio/balance"))
        return {"balance": 12345}, object()


class AuthCheckTests(unittest.TestCase):
    def test_success_calls_only_read_only_balance_endpoint(self):
        instances = []

        def factory(**kwargs):
            item = FakeClient(**kwargs)
            instances.append(item)
            return item

        self.assertTrue(check_auth("id", "private", factory))
        self.assertEqual(len(instances), 1)
        self.assertEqual(instances[0].calls, [("GET", "/portfolio/balance")])
        self.assertEqual(instances[0].kwargs["base_url"], DEFAULT_BASES[0])

    def test_missing_credentials_fail_before_client_creation(self):
        def forbidden_factory(**_kwargs):
            self.fail("client must not be created without both credentials")

        self.assertFalse(check_auth("", "private", forbidden_factory))
        self.assertFalse(check_auth("id", "", forbidden_factory))

    def test_request_or_client_error_is_status_only_failure(self):
        def failed_factory(**_kwargs):
            raise RuntimeError("sensitive response details")

        self.assertFalse(check_auth("id", "private", failed_factory))

    def test_main_outputs_only_authentication_status(self):
        out = io.StringIO()
        with patch.dict(os.environ, {"KALSHI_API_KEY_ID": "id", "KALSHI_PRIVATE_KEY": "secret"}), \
             patch("tools.kalshi_auth_check.check_auth", return_value=True), \
             contextlib.redirect_stdout(out):
            self.assertEqual(main(), 0)
        self.assertEqual(out.getvalue(), "authentication succeeded\n")
        self.assertNotIn("secret", out.getvalue())

    def test_main_failure_has_no_exception_details(self):
        out = io.StringIO()
        with patch.dict(os.environ, {"KALSHI_API_KEY_ID": "id", "KALSHI_PRIVATE_KEY": "secret"}), \
             patch("tools.kalshi_auth_check.check_auth", return_value=False), \
             contextlib.redirect_stdout(out):
            self.assertEqual(main(), 1)
        self.assertEqual(out.getvalue(), "authentication failed\n")


if __name__ == "__main__":
    unittest.main()
