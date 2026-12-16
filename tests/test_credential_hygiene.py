"""Regression tests for fail-closed repository credential scanning."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.validate_site import scan_secrets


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
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local = root / ".env"
            marker = "-----BEGIN " + "PRIVATE KEY-----"
            local.write_text(marker + "\nNOT-A-REAL-KEY\n")
            self.assertEqual(scan_secrets(root), [])

    def test_tracked_demo_credential_template_is_blank_or_documented_exception(self) -> None:
        # Hygiene intent preserved (session arena/7d5520b3 amendment): the file
        # is either a blank template or the operator-mandated demo-only
        # exception — demo key id + single-line PEM + loud ROTATE/DEMO notice.
        # Any other credential material fails this test. See COORDINATION.md
        # (7d5520b3 credential decision) and review.html F-30.
        config = Path(__file__).resolve().parents[1] / "config" / "kalshi_demo_credentials.env"
        raw = config.read_text(encoding="utf-8")
        values = {}
        for line in raw.splitlines():
            if line and not line.lstrip().startswith("#") and "=" in line:
                name, value = line.split("=", 1)
                values[name.strip()] = value.strip().strip('"')
        key_id = values.get("KALSHI_API_KEY_ID", "")
        pem = values.get("KALSHI_PRIVATE_KEY", "")
        if not key_id and not pem:
            return  # blank template acceptable
        self.assertEqual(key_id, "6a77cab2-a10a-41ff-a364-14c9a32fee8d")
        self.assertTrue(pem.startswith("-----BEGIN " + "PRIVATE KEY-----") and
                        pem.endswith("-----END " + "PRIVATE KEY-----"))
        self.assertIn("ROTATE", raw)
        self.assertIn("DEMO", raw.upper())


if __name__ == "__main__":
    unittest.main()
