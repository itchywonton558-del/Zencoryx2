"""Offline safety tests for the read-only demo credential check."""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from tools.kalshi_auth_check import check_auth


class Provenance:
    def __init__(self, ok=True, status=200):
        self.ok = ok
        self.status = status


class StubClient:
    calls = []

    def __init__(self, **kwargs):
        self.calls.append(("init", kwargs))

    def get_balance(self):
        self.calls.append(("get_balance",))
        return ({"balance": "redacted"}, Provenance())


class AuthCheckTests(unittest.TestCase):
    def setUp(self):
        StubClient.calls = []

    @patch.dict(os.environ, {"KALSHI_KEY_ID": "id", "KALSHI_PRIVATE_KEY": "pem"}, clear=True)
    def test_only_reads_account_balance(self):
        self.assertTrue(check_auth(StubClient))
        self.assertEqual([call[0] for call in StubClient.calls], ["init", "get_balance"])

    @patch.dict(os.environ, {"KALSHI_KEY_ID": "", "KALSHI_PRIVATE_KEY": "pem"}, clear=True)
    def test_missing_credential_fails_without_client(self):
        self.assertFalse(check_auth(StubClient))
        self.assertEqual(StubClient.calls, [])


if __name__ == "__main__":
    unittest.main()
