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


class TestNbaHostHeaders(unittest.TestCase):
    """Akamai 403s sparse bot headers on nba.com hosts (observed in CI 2026-12-18)."""

    def test_nba_hosts_are_detected(self):
        self.assertTrue(live_capture._is_nba_host("https://www.nba.com/players/injury-report"))
        self.assertTrue(live_capture._is_nba_host("https://official.nba.com/nba-injury-report/"))
        self.assertTrue(live_capture._is_nba_host(
            "https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-12-16_01_30AM.pdf"))
        self.assertFalse(live_capture._is_nba_host("https://external-api.demo.kalshi.co/trade-api/v2/events"))
        self.assertFalse(live_capture._is_nba_host("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"))
        # suffix check must not match lookalike domains
        self.assertFalse(live_capture._is_nba_host("https://not-nba.com/x"))

    def test_browser_headers_are_full_set(self):
        h = live_capture.NBA_BROWSER_HEADERS
        self.assertIn("Chrome/", h["User-Agent"])
        self.assertNotIn("compatible;", h["User-Agent"])
        for key in ("Accept", "Accept-Language", "Referer", "Origin",
                    "sec-ch-ua", "Sec-Fetch-Mode"):
            self.assertIn(key, h)

    def test_http_get_sends_browser_headers_to_nba_and_bot_ua_elsewhere(self):
        sent = []
        orig = live_capture.urllib.request.urlopen

        class _Resp:
            status = 200
            def read(self):
                return b"ok"
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout=30):
            sent.append(req)
            return _Resp()

        live_capture.urllib.request.urlopen = fake_urlopen
        try:
            live_capture.http_get("https://www.nba.com/players/injury-report")
            live_capture.http_get("https://external-api.demo.kalshi.co/trade-api/v2/events")
        finally:
            live_capture.urllib.request.urlopen = orig
        nba_req = sent[0].headers
        kalshi_req = sent[1].headers
        self.assertIn("Chrome/", nba_req.get("User-agent", ""))
        self.assertNotIn("Chrome/", kalshi_req.get("User-agent", ""))


class TestCommittedIndexFallback(unittest.TestCase):
    RAW = ROOT / "data" / "nba" / "raw" / "official_injury_page.html"

    @unittest.skipUnless(RAW.is_file(), "committed raw injury page not present")
    def test_committed_index_page_yields_dated_picks(self):
        picks, mtime = live_capture.select_injury_picks_from_committed_page(self.RAW)
        self.assertTrue(picks)
        self.assertTrue(all(len(d) == 10 and "_" in t for d, t in picks))
        self.assertIsNotNone(mtime)
        # picks are chronological, never the midnight wrap tokens
        self.assertEqual([live_capture.revision_minutes(t) for _d, t in picks],
                         sorted(live_capture.revision_minutes(t) for _d, t in picks))

    def test_missing_committed_index_page_returns_empty(self):
        picks, mtime = live_capture.select_injury_picks_from_committed_page(ROOT / "does-not-exist.html")
        self.assertEqual(picks, [])
        self.assertIsNone(mtime)

    @unittest.skipUnless(RAW.is_file(), "committed raw injury page not present")
    def test_fetch_injury_reports_falls_back_to_committed_index_not_hardcoded_pdf(self):
        """When both live index URLs 403 (observed in CI), the committed raw index
        page is used and the metadata says so; only if that is also unusable does
        the hard-coded default kick in."""
        calls = []
        orig = live_capture.http_get

        def fake_http_get(url, timeout=30):
            calls.append(url)
            return {"ok": False, "status": 403, "body": b"", "url": url,
                    "retrieved_at_utc": "2026-12-18T01:15:43+00:00", "error": "HTTP 403"}

        live_capture.http_get = fake_http_get
        try:
            res = live_capture.fetch_injury_reports()
        finally:
            live_capture.http_get = orig
        meta = res["meta"]
        self.assertTrue(meta["committed_index_used"])
        self.assertFalse(meta["fallback_revision_used"])
        self.assertEqual(meta["index_page_url"], "committed:data/nba/raw/official_injury_page.html")
        self.assertEqual(len(meta["index_attempts"]), 2)
        # the PDF URLs attempted come from the committed page, not the fixed default
        attempted_pdfs = [u for u in calls if u.endswith(".pdf")]
        self.assertTrue(attempted_pdfs)
        self.assertNotIn(live_capture.INJURY_DEFAULT_REVISION[1], attempted_pdfs[0])

    def test_page_without_links_returns_empty(self):
        tmp = ROOT / ".tmp_injury_empty.html"
        try:
            tmp.write_text("<html>nothing</html>", encoding="utf-8")
            self.assertEqual(live_capture.select_injury_picks_from_committed_page(tmp), ([], None))
        finally:
            tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
