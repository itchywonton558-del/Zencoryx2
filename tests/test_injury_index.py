"""Offline regression tests for official injury-report index selection.

Bug fixed here (found by live fetch of the official index on 2026-12-16):
  * ``pipeline/live_capture.py`` sorted filename time tokens lexicographically
    (``sorted({...})``), so ``12_45AM`` beat ``11_00AM`` and the "latest two"
    PDFs were the oldest of the day. It also fell back silently to a fixed
    2026-12-16 01:30 AM PDF, which is why the committed capture kept reporting
    the 01:30 revision hours after later revisions were published.
  * ``tools/nba_sync.py`` matched ``Injury-Report_[0-9-]+_[0-9]+[AP]M`` which
    matches 0 links on the real page (actual shape is
    ``Injury-Report_2026-12-16_01_30AM.pdf``), so the gate reported
    "0 PDF link(s)" every run.

All fixtures below are inert HTML strings / the committed raw page; no network
access is performed.
"""
from __future__ import annotations

import importlib.util
import re
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load(name: str, path: Path, *, stub_requests: bool = False):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    saved = None
    if stub_requests and "requests" not in sys.modules:
        # tools/nba_sync.py imports requests at module scope; these tests only
        # exercise its pure helpers, so a stub keeps them importable offline in
        # environments where requests is not installed.
        saved = types.ModuleType("requests")
        sys.modules["requests"] = saved
    try:
        spec.loader.exec_module(mod)
    finally:
        if saved is not None:
            sys.modules.pop("requests", None)
    return mod


live_capture = _load("live_capture_under_test", ROOT / "pipeline" / "live_capture.py")
nba_sync = _load("nba_sync_under_test", ROOT / "tools" / "nba_sync.py", stub_requests=True)


def _page(*tokens: str, date: str = "2026-12-16") -> str:
    links = "".join(
        f'<a href="https://ak-static.cms.nba.com/referee/injury/Injury-Report_{date}_{t}.pdf">x</a>'
        for t in tokens
    )
    return f"<html><body>{links}</body></html>"


class TestRevisionOrdering(unittest.TestCase):
    def test_minutes_are_chronological_not_lexicographic(self):
        toks = ["12_00AM", "12_45AM", "01_30AM", "02_00AM", "11_00AM", "11_45AM",
                "12_00PM", "12_15PM", "01_00PM"]
        self.assertEqual(
            sorted(toks, key=live_capture.revision_minutes),
            ["12_00AM", "12_45AM", "01_30AM", "02_00AM", "11_00AM", "11_45AM",
             "12_00PM", "12_15PM", "01_00PM"],
        )
        # the exact inversion the old code produced
        self.assertGreater(live_capture.revision_minutes("11_00AM"),
                           live_capture.revision_minutes("12_45AM"))

    def test_revision_label_is_unchanged_for_existing_contract(self):
        self.assertEqual(live_capture.revision_label("2026-12-16", "01_30AM"),
                         "2026-12-16T01:30:00 ET")
        self.assertEqual(live_capture.revision_label("2026-12-16", "12_15PM"),
                         "2026-12-16T12:15:00 ET")

    def test_select_picks_returns_two_chronologically_latest(self):
        html = _page("12_00AM", "12_30AM", "12_45AM", "01_30AM", "02_45AM",
                     "03_00AM", "11_00AM", "11_15AM")
        self.assertEqual(live_capture.select_injury_picks(html),
                         [("2026-12-16", "11_00AM"), ("2026-12-16", "11_15AM")])
        # never the 12-hour wrap tokens
        self.assertNotIn(("2026-12-16", "12_45AM"),
                         live_capture.select_injury_picks(html))

    def test_select_pays_attention_to_a_single_pm_token_after_midnight(self):
        html = _page("12_00AM", "12_45AM", "12_00PM")
        self.assertEqual(live_capture.select_injury_picks(html),
                         [("2026-12-16", "12_45AM"), ("2026-12-16", "12_00PM")])

    def test_select_picks_uses_latest_date(self):
        html = (_page("11_45PM", date="2026-12-15")
                + _page("12_00AM", "01_00AM", date="2026-12-16"))
        self.assertEqual(live_capture.select_injury_picks(html),
                         [("2026-12-16", "12_00AM"), ("2026-12-16", "01_00AM")])

    def test_select_picks_empty_page_returns_empty(self):
        self.assertEqual(live_capture.select_injury_picks("<html>no reports</html>"), [])


class TestCommittedRawPageResolution(unittest.TestCase):
    """The committed raw official page is the live evidence this bug was found on."""

    RAW = ROOT / "data" / "nba" / "raw" / "official_injury_page.html"

    @unittest.skipUnless(RAW.is_file(), "committed raw injury page not present")
    def test_raw_page_matches_and_picks_are_chronological(self):
        html = self.RAW.read_text(encoding="utf-8", errors="replace")
        picks = live_capture.select_injury_picks(html)
        self.assertTrue(picks, "expected PDF links on the saved official page")
        # 12_30AM/12_45AM are the oldest tokens of the day; they must not be
        # reported as the latest (that was the bug).
        for _date, tok in picks:
            self.assertNotIn(tok, ("12_00AM", "12_15AM", "12_30AM", "12_45AM"))
        minutes = [live_capture.revision_minutes(t) for _d, t in picks]
        self.assertEqual(minutes, sorted(minutes))

    @unittest.skipUnless(RAW.is_file(), "committed raw injury page not present")
    def test_nba_sync_regex_matches_the_real_page(self):
        html = self.RAW.read_text(encoding="utf-8", errors="replace")
        old = re.compile(r'https://ak-static\.cms\.nba\.com/referee/injury/Injury-Report_[0-9-]+_[0-9]+[AP]M\.pdf')
        self.assertEqual(len(old.findall(html)), 0, "the old regex is known to match 0 links")
        new = re.compile(
            r'https://ak-static\.cms\.nba\.com/referee/injury/Injury-Report_\d{4}-\d{2}-\d{2}_\d{2}_\d{2}[AP]M\.pdf')
        self.assertGreater(len(new.findall(html)), 0)

    def test_nba_sync_sort_key_orders_midnight_and_morning(self):
        urls = [
            "https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-12-16_12_45AM.pdf",
            "https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-12-16_01_30AM.pdf",
            "https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-12-16_11_00AM.pdf",
        ]
        self.assertEqual(sorted(urls, key=nba_sync._injury_link_sort_key), urls)

    def test_nba_sync_sort_key_handles_legacy_shape_and_unknowns(self):
        legacy = "https://ak-static.cms.nba.com/referee/injury/Injury-Report_12-15-26_6PM.pdf"
        unknown = "https://example.invalid/something.pdf"
        self.assertLess(nba_sync._injury_link_sort_key(legacy),
                        nba_sync._injury_link_sort_key(unknown))


if __name__ == "__main__":
    unittest.main()
