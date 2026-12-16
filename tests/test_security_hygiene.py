"""Regression tests for fail-closed, secrets-only Kalshi authentication."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from scripts.validate_site import scan_secrets

ROOT = Path(__file__).resolve().parents[1]


class CredentialHygieneTests(unittest.TestCase):
    def test_local_credential_artifact_is_not_tracked_or_present(self) -> None:
        self.assertFalse((ROOT / "config/kalshi_demo_credentials.env").exists())

    def test_current_kalshi_config_has_no_account_identifier(self) -> None:
        config = json.loads((ROOT / "config/kalshi.json").read_text(encoding="utf-8"))
        self.assertEqual(config.get("key_id"), "")

    def test_workflows_use_actions_secrets_not_checked_in_file(self) -> None:
        for name in ("kalshi-sync.yml", "paper-trade.yml"):
            text = (ROOT / ".github/workflows" / name).read_text(encoding="utf-8")
            self.assertNotIn("config/kalshi_demo_credentials.env", text)
            self.assertIn("secrets.KALSHI_API_KEY_ID", text)
            self.assertIn("secrets.KALSHI_PRIVATE_KEY", text)
        paper = (ROOT / ".github/workflows/paper-trade.yml").read_text(encoding="utf-8")
        self.assertIn("Demo orders skipped", paper)
        self.assertIn("Order-path self-test skipped", paper)

    def test_secret_scanner_has_no_credential_allowlist(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            marker = "-----" + "BEGIN " + "PRIVATE KEY" + "-----"
            target = root / "nested" / "validate_site.py"
            target.parent.mkdir()
            target.write_text(marker + "\nredacted fixture\n", encoding="utf-8")
            issues = scan_secrets(root)
        self.assertTrue(issues)
        self.assertIn("nested/validate_site.py", issues[0])


if __name__ == "__main__":
    unittest.main()
