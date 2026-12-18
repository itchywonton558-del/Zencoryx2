"""Regression tests for the generated all-pages site directory.

Covers:
  * deterministic rebuild (--check / build() stability)
  * every published HTML page appears exactly once in data/site_directory.json
  * organic reachability excludes directory.html as a bridge (the metric that
    documents the navigation gap this page repairs)
  * directory.html is registered in the site validators
  * data/site_directory.json is registered as an internal source-register file
  * every directory table row carries an https GitHub blob source link

Stdlib only — no network.
"""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import build_directory  # noqa: E402


class SiteDirectoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html_text, cls.data = build_directory.build()
        cls.json_path = ROOT / "data" / "site_directory.json"
        cls.html_path = ROOT / "directory.html"
        cls.committed_json = (
            json.loads(cls.json_path.read_text(encoding="utf-8"))
            if cls.json_path.is_file()
            else None
        )
        cls.committed_html = (
            cls.html_path.read_text(encoding="utf-8") if cls.html_path.is_file() else None
        )

    def test_committed_outputs_match_rebuild(self) -> None:
        """CI gate: committed directory.html / site_directory.json are current."""
        self.assertIsNotNone(self.committed_json, "data/site_directory.json missing")
        self.assertIsNotNone(self.committed_html, "directory.html missing")
        expected_json = json.dumps(self.data, indent=1, ensure_ascii=False) + "\n"
        self.assertEqual(
            self.committed_json,
            json.loads(expected_json),
            "data/site_directory.json is out of date — run python3 tools/build_directory.py",
        )
        self.assertEqual(
            self.committed_html,
            self.html_text,
            "directory.html is out of date — run python3 tools/build_directory.py",
        )

    def test_build_is_deterministic(self) -> None:
        html2, data2 = build_directory.build()
        self.assertEqual(self.html_text, html2)
        self.assertEqual(self.data, data2)

    def test_every_published_page_appears_once(self) -> None:
        pages, _excluded = build_directory.scan_html_files()
        rows = self.data["pages"]
        paths = [r["path"] for r in rows]
        self.assertEqual(len(paths), len(set(paths)), "duplicate page rows")
        self.assertEqual(sorted(paths), sorted(pages))
        self.assertEqual(self.data["counts"]["published_pages"], len(rows))

    def test_counts_consistent(self) -> None:
        c = self.data["counts"]
        pages = self.data["pages"]
        self.assertEqual(c["published_pages"], len(pages))
        self.assertEqual(
            c["reachable_from_index"],
            sum(1 for p in pages if p["reachable_from_index"]),
        )
        self.assertEqual(
            c["unreachable_from_index"],
            len(self.data["unreachable_from_index"]),
        )
        self.assertEqual(
            c["unreachable_from_index"],
            sum(1 for p in pages if not p["reachable_from_index"]),
        )

    def test_organic_unreachable_excludes_directory_bridge(self) -> None:
        """directory.html must not inflate organic reachability."""
        # directory.html itself is linked from index (reachable) but is not a bridge
        dir_rows = [p for p in self.data["pages"] if p["path"] == "directory.html"]
        self.assertEqual(len(dir_rows), 1)
        # Known organic orphans that motivated this page must still be measured
        unreach = set(self.data["unreachable_from_index"])
        for expected in (
            "dashboard.html",
            "desk/live.html",
            "lab/index.html",
            "stratlab/index.html",
        ):
            self.assertIn(expected, unreach, f"expected organic orphan {expected}")
        # The directory itself must not appear as an organic orphan once linked
        self.assertNotIn("directory.html", unreach)
        # directory must not be used as a bridge: even though index links it,
        # pages only reachable through it stay in unreachable
        self.assertTrue(dir_rows[0]["linked_directly_from_index"])
        self.assertTrue(dir_rows[0]["reachable_from_index"])

    def test_no_backup_or_nonsite_paths(self) -> None:
        for p in self.data["pages"]:
            self.assertFalse(
                p["path"].startswith("data/"),
                f"raw data path listed as site page: {p['path']}",
            )
            self.assertFalse(p["path"].startswith("site/"))
            self.assertFalse(p["path"].startswith("canvas-app/"))
            self.assertFalse(".arena-backup" in p["path"])

    def test_every_page_row_has_github_blob(self) -> None:
        for p in self.data["pages"]:
            self.assertTrue(
                p.get("github_blob", "").startswith(
                    "https://github.com/itchywonton558-del/Zencoryx2/blob/main/"
                ),
                f"missing/invalid source link for {p['path']}",
            )

    def test_directory_html_rows_carry_source_links(self) -> None:
        """Every multi-cell page table row in directory.html links its source file."""
        html = self.html_text
        blob = "https://github.com/itchywonton558-del/Zencoryx2/blob/main/"
        # Count page-table rows: those with a src-link class
        rows = re.findall(r"<tr>.*?</tr>", html, flags=re.S)
        page_rows = [r for r in rows if "src-link" in r and "sha256" in r or ("src-link" in r and "digest omitted" in r)]
        # At least one source-linked row per published page path appears in HTML
        for p in self.data["pages"]:
            self.assertIn(
                p["path"],
                html,
                f"page {p['path']} missing from directory.html",
            )
            self.assertIn(blob + p["path"], html, f"no blob link for {p['path']}")
        self.assertGreaterEqual(len(page_rows), self.data["counts"]["published_pages"] - 1)

    def test_directory_registered_in_validators(self) -> None:
        check_site = (ROOT / "tools" / "check_site.py").read_text(encoding="utf-8")
        self.assertIn('"directory.html"', check_site)
        validate_site = (ROOT / "scripts" / "validate_site.py").read_text(encoding="utf-8")
        self.assertIn('"directory.html"', validate_site)

    def test_site_directory_json_is_internal_for_source_register(self) -> None:
        verify = (ROOT / "scripts" / "verify_sources.py").read_text(encoding="utf-8")
        self.assertIn('"data/site_directory.json"', verify)

    def test_index_links_directory(self) -> None:
        index = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="directory.html"', index)
        self.assertIn("Site Directory", index)

    def test_generator_has_no_timestamp(self) -> None:
        """Output must be a pure function of repo contents (CI drift check)."""
        self.assertTrue(self.data["generator"]["deterministic"])
        self.assertNotIn("generated_at", self.data)
        self.assertNotIn("generated_at", self.data["generator"])


if __name__ == "__main__":
    unittest.main()
