"""Regression + behaviour tests for the automated paper trader and the
Kalshi sync helpers it depends on.

These cover the 2026-12-16 incidents this session fixed:

1. ``paginate_ex`` must report when a window was TRUNCATED (the generic
   /events window stopped at exactly 4000 rows and hid every KXNBAGAME
   event, so the snapshot carried zero game markets).
2. ``merge_by_key`` must union series-scoped fetches with the generic
   window without dropping or duplicating a series.
3. ``evaluate_longshot`` must execute BOTH frozen favourite-longshot
   pre-registrations (H1 and H1b), gate on >= 2h to close, apply H4
   disagreement sizing, charge the Kalshi taker fee where the frozen file
   says "net of fee", and publish per-stage counts so a zero-signal run is
   diagnosable.
4. ``SETTLEABLE_STATUSES`` must include every status that represents a real
   position — ``order_placed`` was missing, so a placed demo order was never
   settled.

No network access: ``estimate_game`` is monkeypatched and the sync client is
a stub.
"""

from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import kalshi_sync as ks            # noqa: E402
from tools import paper_trade as pt            # noqa: E402


def _iso(delta_hours: float) -> str:
    t = datetime.now(timezone.utc) + timedelta(hours=delta_hours)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


H1_PREREG = {
    "id": "H1",
    "thresholds": {"longshot_max_yes_price": 0.12, "min_edge_vs_model_cents": 3,
                   "max_estimator_disagreement_pp": 8, "min_no_depth": 50},
    "signal": {"condition": "YES ask <= 0.12 (longshot) and market has >= 2h "
                            "to close and top-of-book NO depth >= 50 contracts",
               "size_contracts": 5},
    "_file": "strategies/prereg/H1_fav_longshot.json",
}

H1B_PREREG = {
    "id": "H1b",
    "thresholds": {"longshot_max_yes_price": 0.15, "min_edge_vs_model_cents": 3,
                   "max_estimator_disagreement_pp": 8, "min_no_depth": 50},
    "signal": {"condition": "YES ask <= 0.15 AND estimators agree "
                            "(disagreement <= 8pp) AND model edge >= 3c net of "
                            "fee AND NO-ask depth >= 50 AND >= 2h to close",
               "size_contracts": 5},
    "_file": "strategies/prereg/H1b_fav_longshot_015_forward.json",
}


def _market(ticker: str, yes_ask=0.10, no_ask=0.90, depth=100.0,
            close_in_hours=10.0, result="") -> dict:
    return {"ticker": ticker, "yes_ask": yes_ask, "no_ask": no_ask,
            "no_ask_size": depth, "close_time": _iso(close_in_hours),
            "result": result}


def _fake_estimate(p_fair: float, disagreement_pp: float):
    def _est(home, away, results=None):
        return {"home": home, "away": away,
                "E1": {"available": True, "p": p_fair},
                "E2": {"available": True, "p": p_fair},
                "disagreement_pp": disagreement_pp,
                "blend": {"p": p_fair, "weight": "test-double"},
                "headline": f"estimator disagreement {disagreement_pp}pp"}
    return _est


class HoursToCloseTest(unittest.TestCase):
    def test_fail_closed_on_missing_or_garbage(self):
        self.assertIsNone(pt.hours_to_close(None))
        self.assertIsNone(pt.hours_to_close(""))
        self.assertIsNone(pt.hours_to_close("not-a-timestamp"))
        # An unknown close time can never satisfy ">= 2h to close".
        self.assertFalse(
            (pt.hours_to_close(None) or 0.0) >= pt.MIN_HOURS_TO_CLOSE)

    def test_measurable_windows(self):
        self.assertGreater(pt.hours_to_close(_iso(10)), 9.0)
        self.assertLess(pt.hours_to_close(_iso(0.5)), 1.0)
        # Already closed -> negative, also fails the >= 2h gate.
        self.assertLess(pt.hours_to_close(_iso(-1)), 0.0)


class H4SizingTest(unittest.TestCase):
    """Frozen H4: <=4pp full, 4-8pp half (floor 2), >8pp no trade."""

    def test_full_half_none(self):
        self.assertEqual(pt.h4_size(3.0, 5), 5)
        self.assertEqual(pt.h4_size(4.0, 5), 5)
        self.assertEqual(pt.h4_size(6.0, 5), 2)
        self.assertEqual(pt.h4_size(8.0, 5), 2)
        self.assertEqual(pt.h4_size(8.5, 5), 0)

    def test_floor_of_two_and_unknown_is_zero(self):
        self.assertEqual(pt.h4_size(7.0, 5), 2)
        self.assertEqual(pt.h4_size(7.0, 3), 2)   # floor, not 3//2 == 1
        self.assertEqual(pt.h4_size(None, 5), 0)


class EvaluateLongshotTest(unittest.TestCase):
    def setUp(self):
        self._real = pt.estimate_game

    def tearDown(self):
        pt.estimate_game = self._real

    def _eval(self, prereg, markets, p_fair, disagreement_pp):
        pt.estimate_game = _fake_estimate(p_fair, disagreement_pp)
        return pt.evaluate_longshot(prereg["id"], prereg, markets, [])

    def test_signal_emitted_with_all_gates_recorded(self):
        markets = [_market("KXNBAGAME-26DEC16CLEORL-CLE")]
        sigs, stages = self._eval(H1_PREREG, markets, p_fair=0.04,
                                  disagreement_pp=3.0)
        self.assertEqual(len(sigs), 1)
        s = sigs[0]
        self.assertEqual(s["strategy"], "H1")
        self.assertEqual(s["side"], "no")
        self.assertEqual(s["count"], 5)              # 3pp <= 4pp -> full size
        self.assertEqual(s["price_cents"], 90)
        self.assertEqual(stages["signal"], 1)
        self.assertEqual(stages["universe_markets"], 1)
        self.assertGreater(s["edge_cents"], 0)
        self.assertAlmostEqual(s["edge_gross_cents"], s["edge_cents"], places=6)
        self.assertTrue(s["prereg_file"].endswith("H1_fav_longshot.json"))
        self.assertGreaterEqual(s["hours_to_close"], pt.MIN_HOURS_TO_CLOSE)

    def test_h4_half_size_at_moderate_disagreement(self):
        markets = [_market("KXNBAGAME-26DEC16CLEORL-CLE")]
        sigs, _ = self._eval(H1_PREREG, markets, p_fair=0.04,
                             disagreement_pp=6.0)
        self.assertEqual(len(sigs), 1)
        self.assertEqual(sigs[0]["count"], 2)
        self.assertIn("half-floor", sigs[0]["h4_size_note"])

    def test_non_game_and_settled_markets_are_excluded(self):
        markets = [
            _market("KXNBARETIRE-SCURRY30-2627", yes_ask=0.05, no_ask=0.95),
            _market("KXNBAGAME-26DEC15DENPOR-DEN", result="yes"),
            _market("KXNBAGAME-26DEC16CLEORL-CLE"),
        ]
        sigs, stages = self._eval(H1_PREREG, markets, p_fair=0.04,
                                  disagreement_pp=3.0)
        self.assertEqual(len(sigs), 1)
        self.assertEqual(stages["not_game_series"], 1)
        self.assertEqual(stages["already_settled"], 1)

    def test_fail_closed_when_close_time_unknown(self):
        m = _market("KXNBAGAME-26DEC16CLEORL-CLE")
        m["close_time"] = None
        sigs, stages = self._eval(H1_PREREG, [m], p_fair=0.04,
                                  disagreement_pp=3.0)
        self.assertEqual(sigs, [])
        self.assertEqual(stages["close_time_unknown"], 1)

    def test_fail_closed_under_two_hours_to_close(self):
        m = _market("KXNBAGAME-26DEC16CLEORL-CLE", close_in_hours=1.0)
        sigs, stages = self._eval(H1_PREREG, [m], p_fair=0.04,
                                  disagreement_pp=3.0)
        self.assertEqual(sigs, [])
        self.assertEqual(stages["under_2h_to_close"], 1)

    def test_threshold_and_depth_gates_counted(self):
        markets = [
            _market("KXNBAGAME-26DEC16CLEORL-CLE", yes_ask=0.30, no_ask=0.70),
            _market("KXNBAGAME-26DEC16BOSWAS-BOS", depth=10.0),
            _market("KXNBAGAME-26DEC16BOSWAS-NYK", yes_ask=None),
        ]
        sigs, stages = self._eval(H1_PREREG, markets, p_fair=0.04,
                                  disagreement_pp=3.0)
        self.assertEqual(sigs, [])
        self.assertEqual(stages["above_longshot_max"], 1)
        self.assertEqual(stages["no_depth_below_min"], 1)
        self.assertEqual(stages["missing_yes_ask"], 1)

    def test_disagreement_gate_blocks_trade(self):
        markets = [_market("KXNBAGAME-26DEC16CLEORL-CLE")]
        sigs, stages = self._eval(H1_PREREG, markets, p_fair=0.04,
                                  disagreement_pp=9.0)
        self.assertEqual(sigs, [])
        self.assertEqual(stages["disagreement_above_max"], 1)

    def test_h1b_charges_fee_h1_does_not(self):
        """H1b's frozen text says edge must be >= 3c NET of fee; H1's does not.

        At no_ask=0.90 the per-contract taker fee is 0.63c, so a 3.5c gross
        edge clears H1 but must fail H1b.
        """
        markets = [_market("KXNBAGAME-26DEC16CLEORL-CLE", yes_ask=0.10,
                           no_ask=0.90)]
        h1_sigs, _ = self._eval(H1_PREREG, markets, p_fair=0.065,
                                disagreement_pp=3.0)
        h1b_sigs, _ = self._eval(H1B_PREREG, markets, p_fair=0.065,
                                 disagreement_pp=3.0)
        self.assertEqual(len(h1_sigs), 1)
        self.assertAlmostEqual(h1_sigs[0]["edge_cents"], 3.5, places=6)
        self.assertFalse(h1_sigs[0]["edge_is_net_of_fee"])
        self.assertEqual(h1b_sigs, [])

        # A wide enough gross edge clears both, and H1b records the fee.
        h1_sigs, _ = self._eval(H1_PREREG, markets, p_fair=0.04,
                                disagreement_pp=3.0)
        h1b_sigs, _ = self._eval(H1B_PREREG, markets, p_fair=0.04,
                                 disagreement_pp=3.0)
        self.assertEqual(len(h1b_sigs), 1)
        s = h1b_sigs[0]
        self.assertTrue(s["edge_is_net_of_fee"])
        self.assertLess(s["edge_net_of_fee_cents"], s["edge_gross_cents"])
        self.assertGreater(s["fee_per_contract_cents"], 0)
        # net = gross - fee, to the cent.
        self.assertAlmostEqual(s["edge_net_of_fee_cents"],
                               s["edge_gross_cents"] - s["fee_per_contract_cents"],
                               places=3)


class StatusAccountingTest(unittest.TestCase):
    def test_every_position_status_is_settleable(self):
        """Regression: `order_placed` used to be missing, so placed demo
        orders were counted as open equity but never settled."""
        for status in ("order_placed", "simulated_fill", "open",
                       "pending_official"):
            self.assertIn(status, pt.SETTLEABLE_STATUSES)
            self.assertIn(status, pt.POSITION_STATUSES)

    def test_non_positions_are_excluded_from_equity(self):
        for status in ("order_failed", "recorded_not_placed (auto_place off)"):
            self.assertIn(status, pt.NON_POSITION_STATUSES)
            self.assertNotIn(status, pt.SETTLEABLE_STATUSES)


class SyncCaptureTest(unittest.TestCase):
    def test_merge_by_key_unions_without_duplicates(self):
        dst = [{"ticker": "A", "x": 1}, {"ticker": "B", "x": 2}]
        src = [{"ticker": "B", "x": 2, "extra": True}, {"ticker": "C"}]
        out = ks.merge_by_key(dst, src, "ticker")
        self.assertEqual([m["ticker"] for m in out], ["A", "B", "C"])
        # The richer record for an existing key wins.
        self.assertTrue(out[1]["extra"])

    def test_merge_by_key_ignores_keyless_entries(self):
        out = ks.merge_by_key([{"ticker": "A"}], [{"no_key": 1}, None, "junk"],
                              "ticker")
        self.assertEqual(len(out), 1)

    class _Prov:
        url = "stub://x"
        method = "GET"
        status = 200
        retrieved_at = "2026-12-16T00:00:00Z"
        elapsed_ms = 1
        response_sha256 = ""
        base_url = "stub://x"

    class _Client:
        def __init__(self, pages):
            self._pages = list(pages)
            self.calls = 0

        def get(self, path, params=None):
            self.calls += 1
            i = min(self.calls - 1, len(self._pages) - 1)
            return self._pages[i], SyncCaptureTest._Prov()

    def test_paginate_ex_reports_complete_window(self):
        client = self._Client([{"events": [1], "cursor": None}])
        items, _prov, truncated = ks.paginate_ex(client, "/events", {}, "events")
        self.assertEqual(items, [1])
        self.assertFalse(truncated)
        self.assertEqual(client.calls, 1)

    def test_paginate_ex_flags_truncated_window(self):
        # Exactly the incident shape: still a cursor after max_pages.
        client = self._Client([{"events": [1], "cursor": "more"}])
        items, _prov, truncated = ks.paginate_ex(client, "/events", {}, "events",
                                                 max_pages=1)
        self.assertEqual(items, [1])
        self.assertTrue(truncated)

    def test_paginate_ex_stops_when_exhausted_midway(self):
        client = self._Client([{"events": [1], "cursor": "c"},
                               {"events": [2], "cursor": None}])
        items, _prov, truncated = ks.paginate_ex(client, "/events", {}, "events",
                                                 max_pages=10)
        self.assertEqual(items, [1, 2])
        self.assertFalse(truncated)
        self.assertEqual(client.calls, 2)

    def test_open_series_defaults_to_the_strategy_universe(self):
        self.assertIn("KXNBAGAME", ks.OPEN_SERIES)

    def test_snapshot_row_keeps_fractional_contract_counts(self):
        """`*_fp` is a fractional CONTRACT COUNT, not a value scaled by 100.

        Dividing by 100 made a 254.80-contract touch read as 2.548, so the
        frozen H1/H1b `min_no_depth: 50` gate could never pass.
        """
        raw = {"ticker": "T", "yes_bid_size_fp": 254.80,
               "yes_ask_size_fp": 96.98, "volume_fp": 29974.00,
               "open_interest_fp": 1087.67, "yes_ask_dollars": "0.4000",
               "no_ask_dollars": "0.6100", "result": "", "close_time": "x"}
        row = ks.snapshot_market_row(raw)
        self.assertEqual(row["yes_bid_size"], 254.80)
        self.assertEqual(row["no_ask_size"], 254.80)   # NO ask == YES bid
        self.assertEqual(row["yes_ask_size"], 96.98)
        self.assertEqual(row["volume"], 29974.00)
        self.assertEqual(row["open_interest"], 1087.67)
        self.assertAlmostEqual(row["yes_ask"], 0.4)
        self.assertAlmostEqual(row["no_ask"], 0.61)

    def test_snapshot_row_leaves_unconfirmed_values_blank(self):
        row = ks.snapshot_market_row({"ticker": "T", "yes_ask_dollars": None,
                                      "no_ask_dollars": "",
                                      "volume_fp": "not-a-number"})
        self.assertIsNone(row["yes_ask"])
        self.assertIsNone(row["no_ask"])
        self.assertIsNone(row["volume"])


class LongshotSignalsDiagTest(unittest.TestCase):
    """`longshot_signals` must explain a zero-signal run stage by stage."""

    def setUp(self):
        self._real = pt.estimate_game
        # Hermetic freshness: these tests assert signal LOGIC, not the age of
        # whatever results feed happens to be checked out.
        self._real_results_age = pt.NBA_RESULTS_MAX_AGE_H
        self._real_snap_age = pt.KALSHI_SNAPSHOT_MAX_AGE_MIN
        pt.NBA_RESULTS_MAX_AGE_H = 10 ** 9
        pt.KALSHI_SNAPSHOT_MAX_AGE_MIN = 10 ** 9

    def tearDown(self):
        pt.estimate_game = self._real
        pt.NBA_RESULTS_MAX_AGE_H = self._real_results_age
        pt.KALSHI_SNAPSHOT_MAX_AGE_MIN = self._real_snap_age

    def test_empty_universe_is_flagged_not_silent(self):
        pt.estimate_game = _fake_estimate(0.5, 5.0)
        snapshot = {"generated_at": pt.utcnow(),
                    "markets": [_market("KXNBARETIRE-SCURRY30-2627")]}
        prunes = {"H1": H1_PREREG, "H1b": H1B_PREREG}
        signals, diag = pt.longshot_signals(prunes, [], snapshot)
        self.assertEqual(signals, [])
        self.assertIn("universe_empty_no_game_markets", diag["blocked_reasons"])
        gates = {g["gate"]: g for g in diag["gates"]}
        self.assertFalse(gates["universe_present"]["pass"])
        self.assertIn("STRATEGY UNIVERSE EMPTY",
                      gates["universe_present"]["detail"])
        # Both frozen strategies are reported, and so are the two that cannot
        # be evaluated — nothing preregistered is silently dropped.
        self.assertIn("H1", diag["strategy_status"])
        self.assertIn("H1b", diag["strategy_status"])
        self.assertIn("H2", diag["strategy_status"])
        self.assertIn("H3", diag["strategy_status"])
        self.assertFalse(diag["strategy_status"]["H2"]["evaluable"])
        self.assertFalse(diag["strategy_status"]["H3"]["evaluable"])

    def test_present_universe_produces_signals_for_both_frozen_strategies(self):
        pt.estimate_game = _fake_estimate(0.04, 3.0)
        snapshot = {"generated_at": pt.utcnow(),
                    "markets": [_market("KXNBAGAME-26DEC16CLEORL-CLE")]}
        prunes = {"H1": H1_PREREG, "H1b": H1B_PREREG}
        signals, diag = pt.longshot_signals(prunes, [], snapshot)
        self.assertEqual(len(signals), 2)
        self.assertEqual({s["strategy"] for s in signals}, {"H1", "H1b"})
        self.assertNotIn("universe_empty_no_game_markets",
                         diag["blocked_reasons"])
        gates = {g["gate"]: g for g in diag["gates"]}
        self.assertTrue(gates["universe_present"]["pass"])
        self.assertTrue(gates["prereg_frozen_H1"]["pass"])
        self.assertTrue(gates["prereg_frozen_H1b"]["pass"])
        self.assertEqual(diag["strategy_stages"]["H1"]["signal"], 1)
        self.assertEqual(diag["strategy_stages"]["H1b"]["signal"], 1)

    def test_missing_prereg_is_reported_not_ignored(self):
        pt.estimate_game = _fake_estimate(0.04, 3.0)
        snapshot = {"generated_at": pt.utcnow(),
                    "markets": [_market("KXNBAGAME-26DEC16CLEORL-CLE")]}
        signals, diag = pt.longshot_signals({"H1": H1_PREREG}, [], snapshot)
        self.assertEqual(len(signals), 1)
        self.assertIn("prereg_H1b_missing_or_tampered", diag["blocked_reasons"])


if __name__ == "__main__":
    unittest.main()
