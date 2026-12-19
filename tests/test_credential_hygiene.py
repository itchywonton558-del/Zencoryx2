"""Regression tests for fail-closed repository credential scanning."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.validate_site import SECRET_ALLOWLIST, scan_secrets


class CredentialHygieneTests(unittest.TestCase):
    def test_tracked_paths_are_not_secret_scan_exempt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "kalshi" / "test_client.py"
            target.parent.mkdir()
            # Synthetic marker only; split the token so the repo-wide scanner
            # does not mistake this test fixture for embedded key material.
            marker = "-----BEGIN " + "PRIVATE KEY-----"
            target.write_text(marker + "\nNOT-A-REAL-KEY\n")
            findings = scan_secrets(root)
            self.assertEqual(len(findings), 1)
            self.assertIn("kalshi/test_client.py", findings[0])

    def test_empty_local_env_is_the_only_allowlisted_path(self) -> None:
        self.assertEqual(SECRET_ALLOWLIST, {".env"})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local = root / ".env"
            marker = "-----BEGIN " + "PRIVATE KEY-----"
            local.write_text(marker + "\nNOT-A-REAL-KEY\n")
            self.assertEqual(scan_secrets(root), [])

    def test_tracked_credential_template_cannot_be_exempted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "config" / "kalshi_demo_credentials.env"
            target.parent.mkdir()
            marker = "-----BEGIN " + "PRIVATE KEY-----"
            target.write_text(marker + "\nNOT-A-REAL-KEY\n")
            findings = scan_secrets(root)
            self.assertEqual(len(findings), 1)
            self.assertIn("config/kalshi_demo_credentials.env", findings[0])

    def test_tracked_demo_credential_template_is_blank(self) -> None:
        config = Path(__file__).resolve().parents[1] / "config" / "kalshi_demo_credentials.env"
        raw = config.read_text(encoding="utf-8")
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
