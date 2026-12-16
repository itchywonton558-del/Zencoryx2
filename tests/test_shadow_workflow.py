"""Regression checks for the public-only shadow forward-test gate.

These tests use stubbed data and never contact Kalshi or submit orders.
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import shadow_trader as st


class TestQuoteCaptureGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name)
        self._saved = {
            name: getattr(st, name)
            for name in ("DATA", "MAP_FILE", "TRADES_FILE", "QUOTES_FILE", "PERF_FILE")
        }
        st.DATA = self.data
        st.MAP_FILE = self.data / "kalshi_series_map.json"
        st.TRADES_FILE = self.data / "shadow_trades.json"
        st.QUOTES_FILE = self.data / "shadow_quotes.json"
        st.PERF_FILE = self.data / "shadow_performance.json"
        self.addCleanup(self._restore)

    def _restore(self):
        for name, value in self._saved.items():
            setattr(st, name, value)

    def test_complete_one_to_one_market_and_book_capture_passes(self):
        tickers = ["T1", "T2"]
        quotes = [
            {"ticker": "T1", "market_ok": True, "book_ok": True,
             "event_ticker": "E1", "status": "active"},
            {"ticker": "T2", "market_ok": True, "book_ok": True,
             "event_ticker": "E2", "status": "active"},
        ]
        self.assertEqual(st.quote_capture_problems(tickers, quotes), [])

    def test_missing_duplicate_failed_or_malformed_rows_fail(self):
        problems = st.quote_capture_problems(
            ["T1", "T2"],
            [
                {"ticker": "T1", "market_ok": True, "book_ok": True,
                 "event_ticker": "E1", "status": "active"},
                {"ticker": "T1", "market_ok": False, "book_ok": False,
                 "market_error": "HTTP 503", "book_error": "HTTP 503"},
                {"ticker": "T3", "market_ok": True, "book_ok": True,
                 "event_ticker": None, "status": None},
            ],
        )
        joined = "\n".join(problems)
        self.assertIn("missing quote rows: T2", joined)
        self.assertIn("unexpected quote rows: T3", joined)
        self.assertIn("duplicate ticker rows", joined)
        self.assertIn("T1: market request failed", joined)
        self.assertIn("T1: order-book request failed", joined)
        self.assertIn("T3: market response missing event_ticker or status", joined)

    def test_partial_public_capture_aborts_without_mutating_shadow_artifacts(self):
        st.MAP_FILE.write_text(json.dumps({"tickers": ["T1", "T2"], "events": []}))
        sentinels = {
            st.TRADES_FILE: "prior-ledger\n",
            st.QUOTES_FILE: "prior-quotes\n",
            st.PERF_FILE: "prior-report\n",
        }
        for path, value in sentinels.items():
            path.write_text(value)
        partial_quotes = [
            {"ticker": "T1", "market_ok": True, "book_ok": True,
             "event_ticker": "E1", "status": "active"},
            {"ticker": "T2", "market_ok": False, "book_ok": False,
             "market_error": "HTTP 503", "book_error": "HTTP 503"},
        ]
        output = io.StringIO()
        with patch("src.kalshi_client.KalshiDemo", return_value=object()), \
             patch.object(st, "fetch_quotes", return_value=partial_quotes), \
             contextlib.redirect_stdout(output):
            result = st.main([])

        self.assertEqual(result, 2)
        self.assertIn("::error::shadow quote capture gate failed", output.getvalue())
        self.assertIn("::error::shadow capture detail: T2: market request failed", output.getvalue())
        self.assertIn("No quote-history, trade-ledger", output.getvalue())
        for path, value in sentinels.items():
            self.assertEqual(path.read_text(), value)

    def test_empty_mapped_universe_is_nonzero(self):
        with patch("src.kalshi_client.KalshiDemo", return_value=object()), \
             patch.object(st, "build_map", return_value={"tickers": [], "events": []}), \
             contextlib.redirect_stdout(io.StringIO()):
            result = st.main(["--build-map"])
        self.assertEqual(result, 1)
        self.assertFalse(st.TRADES_FILE.exists())
        self.assertFalse(st.PERF_FILE.exists())


class TestWorkflowContract(unittest.TestCase):
    def test_capture_failure_is_not_swallowed_and_commit_follows_validation(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github/workflows/shadow-trading.yml").read_text()
        step_start = workflow.index("      - name: Map + quote + simulated trade + settle + report")
        next_step = workflow.find("\n      - name:", step_start + 1)
        capture_step = workflow[step_start: next_step if next_step >= 0 else None]
        self.assertIn("python -m src.shadow_trader --build-map", capture_step)
        self.assertIn("|| rc=$?", capture_step)
        self.assertIn("data/shadow_run_status.json", capture_step)
        self.assertNotRegex(capture_step, r"(?m)^\s*continue-on-error\s*:")

        names = re.findall(r"(?m)^      - name: (.+)$", workflow)
        self.assertLess(names.index("Map + quote + simulated trade + settle + report"),
                        names.index("Verify tamper-evident ledger chain"))
        self.assertLess(names.index("Verify tamper-evident ledger chain"),
                        names.index("Unit tests"))
        self.assertLess(names.index("Unit tests"), names.index("Commit shadow data"))
        self.assertLess(names.index("Commit shadow data"),
                        names.index("Fail the run if the strategy loop reported an error"))

        commit_step = workflow[workflow.index("      - name: Commit shadow data"):]
        self.assertIn('if [ "$shadow_exit_code" = "0" ]; then', commit_step)
        self.assertIn("Capture failed (exit $shadow_exit_code); staging diagnostics only.", commit_step)
        self.assertIn("git add data/shadow_run_status.json", commit_step)


if __name__ == "__main__":
    unittest.main()
