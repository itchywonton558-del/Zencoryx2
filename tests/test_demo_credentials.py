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

    def test_workflows_do_not_source_tracked_credentials(self):
        for name in ("kalshi-sync.yml", "paper-trade.yml"):
            text = (ROOT / ".github" / "workflows" / name).read_text()
            self.assertNotIn("config/kalshi_demo_credentials.env", text)
            self.assertIn("secrets.KALSHI_API_KEY_ID", text)
            self.assertIn("secrets.KALSHI_PRIVATE_KEY", text)

    def test_all_workflows_reject_tracked_or_dispatch_credentials(self):
        workflow_dir = ROOT / ".github" / "workflows"
        for path in workflow_dir.glob("*.yml"):
            text = path.read_text()
            self.assertNotIn("config/kalshi_demo_credentials.env", text, path.name)
            self.assertNotIn("inputs.kalshi_api_key_id", text, path.name)
            self.assertNotIn("inputs.kalshi_private_key", text, path.name)
        demo = (workflow_dir / "demo-trading.yml").read_text()
        self.assertIn("secrets.KALSHI_API_KEY_ID", demo)
        self.assertIn("secrets.KALSHI_PRIVATE_KEY", demo)
        self.assertNotIn("actions: write", demo)
        self.assertNotIn("gh workflow run", demo)

    def test_tracked_credential_template_has_no_key_material(self):
        path = ROOT / "config" / "kalshi_demo_credentials.env"
        if not path.exists():
            return
        values = {}
        for line in path.read_text().splitlines():
            if line and not line.lstrip().startswith("#") and "=" in line:
                name, value = line.split("=", 1)
                values[name.strip()] = value.strip().strip('"')
        self.assertFalse(values.get("KALSHI_API_KEY_ID"))
        self.assertFalse(values.get("KALSHI_PRIVATE_KEY"))


if __name__ == "__main__":
    unittest.main()
