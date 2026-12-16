"""Offline coverage for public Kalshi client pacing and rate-limit handling."""
from __future__ import annotations

import io
import unittest
import urllib.error
from email.message import Message
from unittest.mock import patch

from src import kalshi_client as kc


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()


class TestPublicRequestPacing(unittest.TestCase):
    def _http_error(self, status, retry_after=None):
        headers = Message()
        if retry_after is not None:
            headers["Retry-After"] = str(retry_after)
        return urllib.error.HTTPError(
            "https://external-api.demo.kalshi.co/trade-api/v2/markets",
            status,
            "response error",
            headers,
            io.BytesIO(b""),
        )

    def test_retries_429_and_respects_retry_after(self):
        client = kc.KalshiDemo()
        response = FakeResponse(b'{"markets": []}')
        with patch.object(client, "_wait_for_public_slot"), \
             patch.object(kc.urllib.request, "urlopen",
                          side_effect=[self._http_error(429, "1.5"), response]) as request, \
             patch.object(kc.time, "sleep") as sleep:
            result = client._pub("/markets")

        self.assertTrue(result["ok"])
        self.assertEqual(result["attempts"], 2)
        self.assertEqual(request.call_count, 2)
        sleep.assert_called_once_with(1.5)

    def test_retries_transient_server_error_with_bounded_exponential_backoff(self):
        client = kc.KalshiDemo()
        response = FakeResponse(b'{"market": {}}')
        with patch.object(client, "_wait_for_public_slot"), \
             patch.object(kc.urllib.request, "urlopen",
                          side_effect=[self._http_error(503), response]) as request, \
             patch.object(kc.time, "sleep") as sleep:
            result = client._pub("/markets/T1")

        self.assertTrue(result["ok"])
        self.assertEqual(result["attempts"], 2)
        self.assertEqual(request.call_count, 2)
        sleep.assert_called_once_with(1.0)

    def test_exhausts_bounded_429_retries_without_reporting_success(self):
        client = kc.KalshiDemo()
        errors = [self._http_error(429) for _ in range(kc.PUBLIC_MAX_RETRIES + 1)]
        with patch.object(client, "_wait_for_public_slot"), \
             patch.object(kc.urllib.request, "urlopen", side_effect=errors) as request, \
             patch.object(kc.time, "sleep") as sleep:
            result = client._pub("/markets")

        self.assertFalse(result["ok"])
        self.assertEqual(result["attempts"], kc.PUBLIC_MAX_RETRIES + 1)
        self.assertEqual(request.call_count, kc.PUBLIC_MAX_RETRIES + 1)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1.0, 2.0, 4.0])

    def test_does_not_retry_non_transient_404(self):
        client = kc.KalshiDemo()
        error = self._http_error(404)
        with patch.object(client, "_wait_for_public_slot"), \
             patch.object(kc.urllib.request, "urlopen", side_effect=error) as request, \
             patch.object(kc.time, "sleep") as sleep:
            result = client._pub("/markets/missing")

        self.assertFalse(result["ok"])
        self.assertEqual(result["attempts"], 1)
        self.assertIn("HTTP Error 404", result["error"])
        request.assert_called_once()
        sleep.assert_not_called()

    def test_long_retry_after_fails_closed_without_retrying_early(self):
        client = kc.KalshiDemo()
        error = self._http_error(429, "31")
        with patch.object(client, "_wait_for_public_slot"), \
             patch.object(kc.urllib.request, "urlopen", side_effect=error) as request, \
             patch.object(kc.time, "sleep") as sleep:
            result = client._pub("/markets")

        self.assertFalse(result["ok"])
        self.assertEqual(result["attempts"], 1)
        self.assertIn("exceeds local retry cap", result["error"])
        request.assert_called_once()
        sleep.assert_not_called()

    def test_consecutive_calls_are_spaced(self):
        client = kc.KalshiDemo()
        with patch.object(kc.time, "monotonic", side_effect=[10.0, 10.1]), \
             patch.object(kc.time, "sleep") as sleep:
            client._wait_for_public_slot()
            client._wait_for_public_slot()

        sleep.assert_called_once()
        self.assertAlmostEqual(sleep.call_args.args[0], 0.15)
        self.assertAlmostEqual(client._last_public_request_at, 10.25)

    def test_retry_after_parser_accepts_seconds_and_rejects_invalid_values(self):
        self.assertEqual(kc._retry_after_seconds("2.5"), 2.5)
        self.assertIsNone(kc._retry_after_seconds("not-a-date"))


if __name__ == "__main__":
    unittest.main()
