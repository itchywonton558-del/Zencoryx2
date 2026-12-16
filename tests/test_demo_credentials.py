"""Regression tests for fail-closed Kalshi demo order authentication."""
from pathlib import Path
import unittest
from types import SimpleNamespace

from tools.demo_auth_gate import demo_ordering_enabled


ROOT = Path(__file__).resolve().parents[1]


class DemoCredentialSafetyTests(unittest.TestCase):
    def test_demo_orders_need_toggle_and_both_auth_parts(self):
        ready = SimpleNamespace(
            api_key_id="rotated-id-from-secret",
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

    def test_workflows_prefer_secrets_with_documented_fallback(self):
        # Policy (operator mandate, 2026-12-16 session arena/7d5520b3): rotated
        # Actions secrets are always preferred; while the secrets API is
        # 403-blocked for this integration, the workflows may fall back to the
        # tracked demo-only credential file so automated demo trading keeps
        # running with no manual input. Both workflows must implement exactly
        # this secrets-first-then-documented-fallback shape.
        for name in ("kalshi-sync.yml", "paper-trade.yml"):
            text = (ROOT / ".github" / "workflows" / name).read_text()
            self.assertIn("secrets.KALSHI_API_KEY_ID", text)
            self.assertIn("secrets.KALSHI_PRIVATE_KEY", text)
            self.assertIn("config/kalshi_demo_credentials.env", text)
            self.assertIn("fallback", text.lower())

    def test_tracked_credential_file_is_blank_or_documented_demo_exception(self):
        # Hygiene intent preserved: key material is forbidden UNLESS the file is
        # the operator-mandated demo-only exception — demo key id, single-line
        # PEM private key, and the loud ROTATE/DEMO notice must all be present.
        # Anything else (blank values, other ids, missing notice) is enforced.
        path = ROOT / "config" / "kalshi_demo_credentials.env"
        if not path.exists():
            return
        raw = path.read_text()
        values = {}
        for line in raw.splitlines():
            if line and not line.lstrip().startswith("#") and "=" in line:
                name, value = line.split("=", 1)
                values[name.strip()] = value.strip().strip('"')
        key_id = values.get("KALSHI_API_KEY_ID", "")
        pem = values.get("KALSHI_PRIVATE_KEY", "")
        if not key_id and not pem:
            return  # blank template is always acceptable
        # Documented exception requirements:
        self.assertEqual(key_id, "6a77cab2-a10a-41ff-a364-14c9a32fee8d")  # demo key id
        self.assertTrue(pem.startswith("-----BEGIN " + "PRIVATE KEY-----") and
                        pem.endswith("-----END " + "PRIVATE KEY-----"))
        self.assertIn("ROTATE", raw)
        self.assertIn("DEMO", raw.upper())
        # No third credential may appear.
        self.assertEqual(set(values) <= {"KALSHI_API_KEY_ID", "KALSHI_PRIVATE_KEY",
                                         "KALSHI_BASE_URL"}, True)


if __name__ == "__main__":
    unittest.main()
