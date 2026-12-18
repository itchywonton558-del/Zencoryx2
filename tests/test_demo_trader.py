"""Unit tests for tools/demo_trader.py (Kalshi DEMO execution engine).

Runs under both `python -m unittest discover -s tests` and `pytest tests -q`.
Stdlib + cryptography only at import time: tests that need the signed HTTP
client (`requests`) are skipped when it is not installed, so the minimal CI
environment (cryptography + pytest) stays green.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools import demo_trader as dt  # noqa: E402

HAS_REQUESTS = importlib.util.find_spec("requests") is not None


def _iso_in(hours: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def make_quote(**kw):
    q = {
        "ticker": "KXNBAGAME-26DEC16CLEORL-CLE",
        "event_ticker": "KXNBAGAME-26DEC16CLEORL",
        "quoted_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "market_ok": True,
        "book_ok": True,
        "status": "active",
        "result": "",
        "yes_bid": 0.40,
        "yes_ask": 0.42,
        "no_bid": 0.58,
        "no_ask": 0.60,
        "yes_ask_size": 100.0,
        "yes_bid_size": 100.0,
        "close_time": _iso_in(8),
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2",
        "book": {"yes_bids": [["0.40", "30"]], "no_bids": [["0.58", "30"]],
                 "no_asks": [["0.60", "60"]], "yes_asks": [["0.42", "40"]]},
    }
    q.update(kw)
    return q


def make_meta():
    return {"ticker": "KXNBAGAME-26DEC16CLEORL-CLE", "team": "CLE", "role": "away",
            "event_ticker": "KXNBAGAME-26DEC16CLEORL", "date": "2026-12-16",
            "away": "CLE", "home": "ORL", "nba_game_id": "0022600xxx",
            "nba_source_url": "https://www.nba.com/schedule"}


class LedgerChainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig = dt.LEDGER_PATH
        dt.LEDGER_PATH = os.path.join(self.tmp.name, "ledger.jsonl")

    def tearDown(self):
        dt.LEDGER_PATH = self.orig
        self.tmp.cleanup()

    def test_chain_roundtrip_and_tamper_detection(self):
        dt.ledger_append("pick_pre_tip", {"pick_id": "A", "ticker": "T1"})
        dt.ledger_append("settlement", {"pick_id": "A", "pnl_cents": 120})
        rows = dt.read_jsonl(dt.LEDGER_PATH)
        self.assertEqual(len(rows), 2)
        ok, problems = dt.ledger_chain_ok(rows)
        self.assertTrue(ok, problems)
        # tamper with a settled PnL -> hash mismatch
        rows[1]["pnl_cents"] = 999999
        ok, problems = dt.ledger_chain_ok(rows)
        self.assertFalse(ok)
        self.assertTrue(problems)
        # broken link (drop first entry) -> link mismatch
        ok, _ = dt.ledger_chain_ok(rows[1:])
        self.assertFalse(ok)

    def test_prev_hash_links_entries(self):
        dt.ledger_append("pick_pre_tip", {"pick_id": "A"})
        h2 = dt.ledger_append("order_result", {"pick_id": "A", "route": "v2"})
        rows = dt.read_jsonl(dt.LEDGER_PATH)
        self.assertEqual(rows[1]["prev_hash"], rows[0]["entry_hash"])
        self.assertEqual(rows[1]["entry_hash"], h2)


class OrderPayloadTests(unittest.TestCase):
    def test_v2_yes_side_is_bid_at_entry_price(self):
        p = dt.order_payload_v2("TICK-A", "yes", 0.42, 5, "CID1")
        self.assertEqual(p["side"], "bid")
        self.assertEqual(p["price"], "0.4200")
        self.assertEqual(p["count"], "5.00")
        self.assertEqual(p["client_order_id"], "CID1")
        self.assertEqual(p["ticker"], "TICK-A")

    def test_v2_no_side_is_ask_at_complement_price(self):
        # buying NO at 0.60 == selling YES at 0.40
        p = dt.order_payload_v2("TICK-A", "no", 0.60, 3, "CID2")
        self.assertEqual(p["side"], "ask")
        self.assertEqual(p["price"], "0.4000")

    def test_legacy_payload_uses_cents_and_yes_no(self):
        p = dt.order_payload_legacy("TICK-A", "no", 0.60, 3, "CID3")
        self.assertEqual(p["action"], "buy")
        self.assertEqual(p["side"], "no")
        self.assertEqual(p["price"], 60)
        self.assertEqual(p["count"], 3)
        self.assertEqual(p["type"], "limit")

    def test_extract_order_id_shapes(self):
        self.assertEqual(dt.extract_order_id({"order_id": "o1"}), "o1")
        self.assertEqual(dt.extract_order_id({"order": {"order_id": "o2"}}), "o2")
        self.assertIsNone(dt.extract_order_id({}))
        self.assertIsNone(dt.extract_order_id(None))


class H1bTests(unittest.TestCase):
    def test_edge_formula(self):
        # fair NO = 1 - 0.70 = 0.30; ask 0.25; fee 0.01 -> edge 0.04
        self.assertAlmostEqual(dt.h1b_edge(0.70, 0.25, 0.01), 0.04, places=6)

    def _run(self, quote, est):
        return dt.h1b_signals(
            {quote["ticker"]: quote}, [make_meta()],
            est_fn=lambda home, away, results=None: est, results=[])

    def test_passes_all_gates(self):
        # away CLE: p_home 0.85 -> p_side(away) 0.15 -> fair NO 0.85;
        # no_ask = 1 - yes_bid 0.40 = 0.60, fee ~0.0168 -> edge ~0.23 >= 0.03
        est = {"disagreement_pp": 3.0, "blend": {"p": 0.85},
               "E1": {"p": 0.86}, "E2": {"p": 0.84}}
        q = make_quote(yes_ask=0.15, yes_bid=0.40)
        sigs = self._run(q, est)
        self.assertEqual(len(sigs), 1)
        s = sigs[0]
        self.assertEqual(s["strategy_id"], "H1B_FAV_LONGSHOT_015")
        self.assertEqual(s["side"], "no")
        self.assertGreaterEqual(s["detail"]["edge_net_of_fee"], 0.03)
        self.assertLessEqual(s["detail"]["estimator_disagreement_pp"], 8.0)

    def test_rejects_yes_ask_above_threshold(self):
        est = {"disagreement_pp": 1.0, "blend": {"p": 0.85},
               "E1": {"p": 0.8}, "E2": {"p": 0.9}}
        q = make_quote(yes_ask=0.16, yes_bid=0.40)
        self.assertEqual(self._run(q, est), [])

    def test_rejects_large_disagreement(self):
        est = {"disagreement_pp": 9.5, "blend": {"p": 0.85},
               "E1": {"p": 0.8}, "E2": {"p": 0.9}}
        q = make_quote(yes_ask=0.15, yes_bid=0.40)
        self.assertEqual(self._run(q, est), [])

    def test_rejects_thin_no_depth(self):
        est = {"disagreement_pp": 1.0, "blend": {"p": 0.85},
               "E1": {"p": 0.8}, "E2": {"p": 0.9}}
        book = {"yes_bids": [["0.40", "30"]], "no_bids": [["0.58", "30"]],
                "no_asks": [["0.60", "10"]], "yes_asks": [["0.42", "40"]]}
        q = make_quote(yes_ask=0.15, yes_bid=0.40, book=book)
        self.assertEqual(self._run(q, est), [])

    def test_rejects_less_than_two_hours_to_close(self):
        est = {"disagreement_pp": 1.0, "blend": {"p": 0.85},
               "E1": {"p": 0.8}, "E2": {"p": 0.9}}
        q = make_quote(yes_ask=0.15, yes_bid=0.40, close_time=_iso_in(1))
        self.assertEqual(self._run(q, est), [])

    def test_rejects_small_edge(self):
        est = {"disagreement_pp": 1.0, "blend": {"p": 0.50},
               "E1": {"p": 0.5}, "E2": {"p": 0.5}}
        # p_side(away) = 0.50 -> fair NO 0.50; no_ask 0.60 -> negative edge
        q = make_quote(yes_ask=0.15, yes_bid=0.40)
        self.assertEqual(self._run(q, est), [])


class PreregTests(unittest.TestCase):
    def test_register_hashes_verify(self):
        ok, problems = dt.verify_preregs()
        self.assertTrue(ok, problems)

    def test_h1b_fails_closed_on_hash_mismatch(self):
        reg_path = ROOT / "strategies" / "prereg" / "REGISTER.json"
        reg = json.loads(reg_path.read_text())
        target = "strategies/prereg/H1b_fav_longshot_015_forward.json"
        for e in reg["entries"]:
            if e["file"] == target:
                e["sha256"] = "0" * 64
                break
        else:
            self.fail("H1b entry missing from REGISTER.json")
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump(reg, tmp)
        tmp.close()
        orig_load = dt.load_json
        try:

            def fake_load(path, default=None):
                if str(path).endswith("REGISTER.json"):
                    with open(tmp.name, encoding="utf-8") as fh:
                        return json.load(fh)
                return orig_load(path, default)

            dt.load_json = fake_load
            ok, problems = dt.verify_preregs()
            self.assertFalse(ok)
            self.assertTrue(any("hash mismatch" in p for p in problems))
        finally:
            dt.load_json = orig_load
            os.unlink(tmp.name)


class GateTests(unittest.TestCase):
    def setUp(self):
        self.cfg = {"auto_place": True, "max_per_trade": 5,
                    "max_exposure_cents": 5000, "max_trades_per_run": 3,
                    "mode": "demo"}

    def _sig(self, side="yes"):
        return {"strategy_id": "SK1_JUMP_FADE",
                "ticker": "KXNBAGAME-26DEC16CLEORL-CLE",
                "side": side, "model_prob": 0.60,
                "detail": {"delta": -0.12}}

    def test_passes_and_sizes_within_caps(self):
        q = make_quote()
        trade, reason = dt.size_and_gate(self._sig(), q, [], self.cfg,
                                         equity_cents=100000, prereg_ok=True)
        self.assertEqual(reason, "")
        self.assertIsNotNone(trade)
        self.assertLessEqual(trade["contracts"], 5)
        self.assertGreater(trade["ev_at_entry"], 0)
        self.assertEqual(trade["cost_cents"],
                         int(round((trade["contracts"] * 0.42
                                   + trade["fee_estimate"]) * 100)))

    def test_rejects_stale_quote(self):
        q = make_quote(quoted_at="2026-12-15T00:00:00Z")
        trade, reason = dt.size_and_gate(self._sig(), q, [], self.cfg,
                                         equity_cents=100000, prereg_ok=True)
        self.assertIsNone(trade)
        self.assertEqual(reason, "stale_quote")

    def test_rejects_duplicate_open_pick(self):
        q = make_quote()
        trades = [{"ticker": "KXNBAGAME-26DEC16CLEORL-CLE",
                   "strategy_id": "SK1_JUMP_FADE", "status": "order_placed",
                   "cost_cents": 210}]
        trade, reason = dt.size_and_gate(self._sig(), q, trades, self.cfg,
                                         equity_cents=100000, prereg_ok=True)
        self.assertIsNone(trade)
        self.assertEqual(reason, "open_position_exists")

    def test_rejects_when_prereg_unverified_for_h1b(self):
        q = make_quote()
        sig = self._sig()
        sig["strategy_id"] = "H1B_FAV_LONGSHOT_015"
        trade, reason = dt.size_and_gate(sig, q, [], self.cfg,
                                         equity_cents=100000, prereg_ok=False)
        self.assertIsNone(trade)
        self.assertEqual(reason, "prereg_hash_not_verified")

    def test_rejects_when_exposure_cap_would_breach(self):
        q = make_quote()  # entry ~0.42, EV positive
        trades = [{"ticker": "OTHER", "strategy_id": "SK2_DEPTH_IMBALANCE",
                   "status": "order_placed", "cost_cents": 4990}]
        trade, reason = dt.size_and_gate(self._sig(), q, trades, self.cfg,
                                         equity_cents=100000, prereg_ok=True)
        self.assertIsNone(trade)
        self.assertEqual(reason, "max_open_exposure")

    def test_rejects_non_positive_ev(self):
        q = make_quote()
        sig = self._sig()
        sig["model_prob"] = 0.05  # far below price -> EV negative
        trade, reason = dt.size_and_gate(sig, q, [], self.cfg,
                                         equity_cents=100000, prereg_ok=True)
        self.assertIsNone(trade)
        self.assertEqual(reason, "non_positive_ev_after_fees")


class FillAndMathTests(unittest.TestCase):
    def test_sum_fills_matches_by_order_id(self):
        fills = [
            {"order_id": "o1", "count_fp": "3.00",
             "yes_price_dollars": "0.4200", "fee_cost": "0.0084"},
            {"order_id": "o1", "count_fp": "2.00",
             "yes_price_dollars": "0.4200", "fee_cost": "0.0056"},
            {"order_id": "o2", "count_fp": "9.00",
             "yes_price_dollars": "0.9000", "fee_cost": "0.9000"},
        ]
        out = dt._sum_fills(fills, "o1")
        self.assertEqual(out["count"], 5.0)
        self.assertAlmostEqual(out["yes_cost"], 5 * 0.42, places=6)
        self.assertAlmostEqual(out["fees"], 0.014, places=6)

    def test_zscore_positive_when_beating_null(self):
        trades = [
            {"pnl_cents": 60, "cost_cents": 42, "entry_price": 0.42,
             "actual_fees": 0.01},
            {"pnl_cents": 60, "cost_cents": 42, "entry_price": 0.42,
             "actual_fees": 0.01},
        ]
        z = dt._zscore(trades)
        self.assertIsNotNone(z)
        self.assertGreater(z, 0)

    def test_zscore_none_without_settled(self):
        self.assertIsNone(dt._zscore([{"pnl_cents": None}]))


class SafetyGuardTests(unittest.TestCase):
    def test_guard_refuses_non_demo_host(self):
        with self.assertRaises(SystemExit):
            dt.guard_demo_base("https://api.elections.kalshi.com/trade-api/v2")

    def test_guard_accepts_both_demo_bases(self):
        dt.guard_demo_base("https://external-api.demo.kalshi.co/trade-api/v2")
        dt.guard_demo_base("https://demo-api.kalshi.co/trade-api/v2")

    def test_config_caps_loaded(self):
        cfg = dt.load_config()
        self.assertIn("max_per_trade", cfg)
        self.assertIn("max_exposure_cents", cfg)
        self.assertGreaterEqual(cfg["max_per_trade"], 1)


class CrosscheckTests(unittest.TestCase):
    def test_nba_crosscheck_agrees_and_disagrees(self):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump({"verified": [{
            "verified": True, "date_et": "2026-12-16",
            "away": "CLE", "home": "ORL",
            "away_score": 110, "home_score": 100,
            "home_periods": [25, 25, 25, 25],
            "away_periods": [30, 25, 25, 30],
            "box_url": "https://www.nba.com/games/2026-12-16/CLE-ORL",
        }]}, tmp)
        tmp.close()
        orig = dt.NBAREF_RESULTS
        try:
            dt.NBAREF_RESULTS = tmp.name
            pick_yes_cle = {"ticker": "KXNBAGAME-26DEC16CLEORL-CLE", "side": "yes",
                            "event_ticker": "KXNBAGAME-26DEC16CLEORL"}
            cross = dt._nba_crosscheck(pick_yes_cle)
            self.assertIsNotNone(cross)
            self.assertTrue(cross["agrees"])
            self.assertEqual(cross["winner"], "CLE")
            pick_no_cle = dict(pick_yes_cle, side="no")
            cross2 = dt._nba_crosscheck(pick_no_cle)
            self.assertFalse(cross2["agrees"])
        finally:
            dt.NBAREF_RESULTS = orig
            os.unlink(tmp.name)

    def test_crosscheck_returns_none_without_join(self):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump({"verified": []}, tmp)
        tmp.close()
        orig = dt.NBAREF_RESULTS
        try:
            dt.NBAREF_RESULTS = tmp.name
            self.assertIsNone(dt._nba_crosscheck(
                {"ticker": "KXNBAGAME-26DEC16CLEORL-CLE", "side": "yes"}))
        finally:
            dt.NBAREF_RESULTS = orig
            os.unlink(tmp.name)


class MoneyParseTests(unittest.TestCase):
    def test_prefers_dollars_string_field(self):
        val, src = dt.parse_account_money(
            {"balance": 256435, "balance_dollars": "2564.3508"}, "balance")
        self.assertAlmostEqual(val, 2564.3508, places=4)
        self.assertEqual(src, "balance_dollars")

    def test_integer_without_dollars_field_is_cents(self):
        val, src = dt.parse_account_money({"balance": 256435}, "balance")
        self.assertAlmostEqual(val, 2564.35, places=4)
        self.assertEqual(src, "raw_cents")

    def test_decimal_value_is_dollars(self):
        val, src = dt.parse_account_money({"balance": 2564.35}, "balance")
        self.assertAlmostEqual(val, 2564.35, places=4)
        self.assertEqual(src, "raw_dollars")

    def test_absent_and_unparseable(self):
        self.assertEqual(dt.parse_account_money({}, "balance"), (None, "absent"))
        self.assertEqual(dt.parse_account_money({"balance": "n/a"}, "balance"),
                         (None, "unparseable"))

    def test_portfolio_value_shape(self):
        val, src = dt.parse_account_money(
            {"portfolio_value": 545, "portfolio_value_dollars": "5.4500"},
            "portfolio_value")
        self.assertAlmostEqual(val, 5.45, places=4)
        self.assertEqual(src, "portfolio_value_dollars")


class OrphanCancelTests(unittest.TestCase):
    def test_cancels_only_open_selftest_orders(self):
        class FakeClient:
            def __init__(self):
                self.cancelled = []

            def get_orders(self, params=None):
                return ({"orders": [
                    {"order_id": "o1", "client_order_id": "DB8-SELF-abc",
                     "status": "resting"},
                    {"order_id": "o2", "client_order_id": "DB8-SELF-done",
                     "status": "canceled"},
                    {"order_id": "o3", "client_order_id": "STRATEGY-PICK",
                     "status": "resting"},
                ]}, None)

            def cancel_order(self, oid):
                self.cancelled.append(oid)

                class P:
                    status = 200
                    url = "https://example/DELETE"
                return ({}, P())

        orig = dt.SELFTEST_PATH
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            dt.SELFTEST_PATH = os.path.join(tmp, "self_test.json")
            try:
                cli = FakeClient()
                out = dt.cancel_orphan_selftests(cli)
                self.assertEqual(cli.cancelled, ["o1"])  # only open DB8-SELF-*
                self.assertEqual(len(out), 1)
                self.assertTrue(out[0]["cancelled"])
                snap = json.load(open(dt.SELFTEST_PATH))
                self.assertEqual(snap["orphan_cancels"][0]["order_id"], "o1")
            finally:
                dt.SELFTEST_PATH = orig

    def test_no_selftest_orders_means_no_writes(self):
        class FakeClient:
            def get_orders(self, params=None):
                return ({"orders": [{"order_id": "x",
                                     "client_order_id": "OTHER",
                                     "status": "resting"}]}, None)

            def cancel_order(self, oid):
                raise AssertionError("must not cancel non-self-test orders")

        orig = dt.SELFTEST_PATH
        dt.SELFTEST_PATH = "/nonexistent/never-written.json"
        try:
            self.assertEqual(dt.cancel_orphan_selftests(FakeClient()), [])
        finally:
            dt.SELFTEST_PATH = orig


class RetryTests(unittest.TestCase):
    def test_retries_transient_then_succeeds(self):
        calls = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] < 3:
                err = RuntimeError("429 too_many_requests")
                err.status = 429
                raise err
            return "ok"

        self.assertEqual(dt.retry_transient(flaky, attempts=3, base_delay=0),
                         "ok")
        self.assertEqual(calls["n"], 3)

    def test_auth_failure_raises_immediately(self):
        calls = {"n": 0}

        def unauthorized():
            calls["n"] += 1
            err = RuntimeError("401")
            err.status = 401
            raise err

        with self.assertRaises(RuntimeError):
            dt.retry_transient(unauthorized, attempts=3, base_delay=0)
        self.assertEqual(calls["n"], 1)  # no retry on auth verdicts

    def test_exhausted_attempts_raise_last_error(self):
        def always_429():
            err = RuntimeError("429")
            err.status = 429
            raise err

        with self.assertRaises(RuntimeError):
            dt.retry_transient(always_429, attempts=2, base_delay=0)


class EventParseTests(unittest.TestCase):
    def test_parse_event_ticker(self):
        out = dt.parse_event_ticker("KXNBAGAME-26DEC16CLEORL")
        self.assertEqual(out, {"event_ticker": "KXNBAGAME-26DEC16CLEORL",
                               "date": "2026-12-16", "away": "CLE", "home": "ORL"})

    def test_parse_rejects_garbage(self):
        self.assertIsNone(dt.parse_event_ticker("KXNBAOTHER-1"))
        self.assertIsNone(dt.parse_event_ticker(""))


@unittest.skipUnless(HAS_REQUESTS, "requests not installed in this CI env")
class SubmitOrderFallbackTests(unittest.TestCase):
    """Route fallback: only exercised where kalshi.client can be imported."""

    def setUp(self):
        # submit_order persists route discoveries — never into the repo.
        self.orig_save_route = dt.save_route
        dt.save_route = lambda *a, **k: None

    def tearDown(self):
        dt.save_route = self.orig_save_route

    def test_falls_back_from_v2_to_legacy_on_410(self):
        from kalshi.client import KalshiHTTPError

        class _FakeProv:
            status = 200
            retrieved_at = "2026-12-16T00:00:00Z"
            response_sha256 = "x"

        class FakeClient:
            def __init__(self):
                self.calls = []

            def request(self, method, path, json_body=None, **kw):
                self.calls.append((method, path))
                if path == "/portfolio/events/orders":
                    raise KalshiHTTPError(410, "gone", "u", "POST")
                return ({"order": {"order_id": "oid-legacy"}}, _FakeProv())

        client = FakeClient()
        route, resp, prov = dt.submit_order(client, "v2", "TICK", "yes",
                                            0.42, 1, "CID")
        self.assertEqual(route, "legacy")
        self.assertEqual(dt.extract_order_id(resp), "oid-legacy")
        self.assertEqual(client.calls[0][1], "/portfolio/events/orders")
        self.assertEqual(client.calls[1][1], "/portfolio/orders")

    def test_non_route_error_does_not_fall_back(self):
        from kalshi.client import KalshiHTTPError

        class FakeClient:
            def __init__(self):
                self.calls = []

            def request(self, method, path, json_body=None, **kw):
                self.calls.append(path)
                raise KalshiHTTPError(402, "insufficient", "u", "POST")

        client = FakeClient()
        with self.assertRaises(KalshiHTTPError):
            dt.submit_order(client, "legacy", "TICK", "yes", 0.42, 1, "CID")
        # 402 is not a route-shape error: exactly one attempt
        self.assertEqual(len(client.calls), 1)


if __name__ == "__main__":
    unittest.main()
