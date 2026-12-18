"""Regression tests for fail-closed Kalshi demo order authentication."""
from pathlib import Path
import unittest
from types import SimpleNamespace

from tools.demo_auth_gate import demo_ordering_enabled


ROOT = Path(__file__).resolve().parents[1]


class DemoCredentialSafetyTests(unittest.TestCase):
    def test_demo_orders_need_toggle_and_both_auth_parts(self):
        ready = SimpleNamespace(
            api_key_id="test-id-from-secret",
            private_key=object(),
            base_url="https://external-api.demo.kalshi.co/trade-api/v2",
        )
        no_key_id = SimpleNamespace(
            api_key_id="", private_key=object(), base_url=ready.base_url
        )
        no_private_key = SimpleNamespace(
            api_key_id=ready.api_key_id, private_key=None, base_url=ready.base_url
        )
        production = SimpleNamespace(
            api_key_id=ready.api_key_id,
            private_key=object(),
            base_url="https://api.elections.kalshi.com/trade-api/v2",
        )
        http_demo = SimpleNamespace(
            api_key_id=ready.api_key_id,
            private_key=object(),
            base_url="http://external-api.demo.kalshi.co/trade-api/v2",
        )

        self.assertTrue(demo_ordering_enabled(True, ready))
        self.assertFalse(demo_ordering_enabled(False, ready))
        self.assertFalse(demo_ordering_enabled(True, no_key_id))
        self.assertFalse(demo_ordering_enabled(True, no_private_key))
        self.assertFalse(demo_ordering_enabled(True, production))
        self.assertFalse(demo_ordering_enabled(True, http_demo))

    def test_workflows_use_actions_secrets_without_file_fallback(self):
        for name in ("kalshi-sync.yml", "paper-trade.yml"):
            text = (ROOT / ".github" / "workflows" / name).read_text()
            self.assertIn("secrets.KALSHI_KEY_ID", text)
            self.assertIn("secrets.KALSHI_PRIVATE_KEY", text)
            self.assertNotIn("secrets.KALSHI_API_KEY_ID", text)
            self.assertNotIn("config/kalshi_demo_credentials.env", text)
            self.assertNotIn(". config/kalshi_demo_credentials.env", text)

    def test_tracked_credential_template_is_blank(self):
        path = ROOT / "config" / "kalshi_demo_credentials.env"
        raw = path.read_text()
        values = {}
        for line in raw.splitlines():
            if line and not line.lstrip().startswith("#") and "=" in line:
                name, value = line.split("=", 1)
                values[name.strip()] = value.strip().strip('"')
        self.assertEqual(values.get("KALSHI_API_KEY_ID", ""), "")
        self.assertEqual(values.get("KALSHI_PRIVATE_KEY", ""), "")
        self.assertNotIn("-----BEGIN " + "PRIVATE KEY-----", raw)


if __name__ == "__main__":
    unittest.main()
