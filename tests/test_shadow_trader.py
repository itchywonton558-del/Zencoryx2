"""Tests for src/shadow_trader.py (simulated strategy-test loop).

Everything runs offline on synthetic quotes: no network, no credentials.
"""
from __future__ import annotations
import json, tempfile, unittest
from pathlib import Path
from datetime import datetime, timezone, timedelta

from src import shadow_trader as st
from src.util import now_iso


class FakeCLI:
    """Minimal stand-in for KalshiDemo used by build_map."""
    def __init__(self, events):
        self._events = events
        self.url = "https://external-api.demo.kalshi.co/trade-api/v2/events?fake=1"

    def _pub(self, path):
        return {"ok": True, "url": self.url,
                "data": {"events": self._events}}


class ShadowTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name)
        # rebind module file constants into the temp dir
        self._saved = {k: getattr(st, k) for k in
                       ("DATA", "MAP_FILE", "TRADES_FILE", "QUOTES_FILE", "PERF_FILE")}
        st.DATA = self.data
        st.MAP_FILE = self.data / "kalshi_series_map.json"
        st.TRADES_FILE = self.data / "shadow_trades.json"
        st.QUOTES_FILE = self.data / "shadow_quotes.json"
        st.PERF_FILE = self.data / "shadow_performance.json"
        self.addCleanup(self._restore)

    def _restore(self):
        for k, v in self._saved.items():
            setattr(st, k, v)

    def fresh_book(self, balance=1000.0):
        return {"starting_balance": balance, "balance": balance, "trades": [],
                "chain_head": None, "attempts": {}}


class TestMap(ShadowTestCase):
    def test_build_map_joins_and_skips(self):
        events = [
            {"event_ticker": "KXNBAGAME-26DEC16SACOKC"},   # joins
            {"event_ticker": "KXNBAGAME-26DEC20XXXXXX"},   # no schedule row -> skipped
            {"event_ticker": "WEIRD-123"},                 # pattern -> skipped
        ]
        (self.data / "schedule_rolling_slate.json").write_text(json.dumps({
            "season": "2026-27", "source_url": "https://www.nba.com/schedule",
            "retrieved_at_utc": "2026-12-16T06:50:00Z",
            "games": [{"date": "2026-12-16", "away": "SAC", "home": "OKC",
                       "status": "SCHEDULED",
                       "source_url": "https://www.nba.com/game/sac-vs-okc-0022600378",
                       "game_id": "0022600378"}],
        }))
        out = st.build_map(FakeCLI(events))
        self.assertEqual(out["tickers"],
                         ["KXNBAGAME-26DEC16SACOKC-SAC", "KXNBAGAME-26DEC16SACOKC-OKC"])
        self.assertEqual(len(out["events"]), 1)
        self.assertEqual(len(out["skipped_events"]), 2)
        self.assertEqual(out["events"][0]["nba_source_url"],
                         "https://www.nba.com/game/sac-vs-okc-0022600378")
        self.assertTrue(st.MAP_FILE.exists())


class TestSignals(ShadowTestCase):
    def _quote(self, **kw):
        base = {"ticker": "T1", "quoted_at": now_iso(), "market_ok": True,
                "book_ok": True, "status": "active", "result": "",
                "event_ticker": "KXNBAGAME-26DEC16SACOKC",
                "title": "Sacramento wins",
                "yes_bid": 0.50, "yes_ask": 0.52, "source_url": "x"}
        base.update(kw)
        return base

    def test_sk1_jump_down_buys_yes_when_oversold(self):
        hist = [{"ticker": "T1", "price": 0.30, "quoted_at": "a"},
                {"ticker": "T1", "price": 0.18, "quoted_at": "b"}]  # -0.12 jump
        sigs = st.signal_sk1({"T1": self._quote(yes_ask=0.19, yes_bid=0.18)}, hist)
        self.assertEqual(len(sigs), 1)
        s = sigs[0]
        self.assertEqual(s["side"], "yes")
        self.assertAlmostEqual(s["model_prob"], 0.19 + 0.04, places=4)

    def test_sk1_no_jump_no_signal(self):
        hist = [{"ticker": "T1", "price": 0.30, "quoted_at": "a"},
                {"ticker": "T1", "price": 0.28, "quoted_at": "b"}]  # -0.02
        self.assertEqual(st.signal_sk1({"T1": self._quote()}, hist), [])

    def test_sk1_requires_fresh_extreme_price(self):
        # jump down but price not extreme (ask 0.50 > 0.20) -> no signal
        hist = [{"ticker": "T1", "price": 0.65, "quoted_at": "a"},
                {"ticker": "T1", "price": 0.50, "quoted_at": "b"}]
        self.assertEqual(st.signal_sk1({"T1": self._quote(yes_ask=0.50)}, hist), [])

    def test_sk2_depth_imbalance(self):
        book = {"yes_bids": [[0.51, 100], [0.50, 100], [0.49, 100]],
                "no_bids": [[0.47, 10], [0.46, 10], [0.45, 10]]}
        sigs = st.signal_sk2({"T1": self._quote(book=book)})
        self.assertEqual(len(sigs), 1)
        self.assertEqual(sigs[0]["side"], "yes")
        self.assertGreater(sigs[0]["detail"]["imbalance"], 0.35)

    def test_sk2_balanced_book_no_signal(self):
        book = {"yes_bids": [[0.51, 50]], "no_bids": [[0.47, 50]]}
        self.assertEqual(st.signal_sk2({"T1": self._quote(book=book)}), [])

    def test_sk3_idle_without_projections(self):
        self.assertEqual(st.signal_sk3({"T1": self._quote()}), [])

    def test_sk3_trades_when_model_beats_market(self):
        (self.data / "projections.json").write_text(json.dumps({
            "rows": [{
                "date": "2026-12-16", "away": "SAC", "home": "OKC",
                "estimator_a": {"win_prob_home": 0.72},
                "estimator_b": {"win_prob_home": 0.70},
                "disagreement_prob": 0.02,
            }]}))
        # market says OKC yes at 0.60 -> model 0.71 -> edge 0.11 >= 0.05
        q = self._quote(ticker="KXNBAGAME-26DEC16SACOKC-OKC", yes_ask=0.60, yes_bid=0.58)
        sigs = st.signal_sk3({q["ticker"]: q})
        self.assertEqual(len(sigs), 1)
        self.assertEqual(sigs[0]["side"], "yes")
        self.assertAlmostEqual(sigs[0]["model_prob"], 0.71, places=4)

    def test_sk3_no_edge_no_signal(self):
        (self.data / "projections.json").write_text(json.dumps({
            "rows": [{"date": "2026-12-16", "away": "SAC", "home": "OKC",
                      "estimator_a": {"win_prob_home": 0.55},
                      "estimator_b": {"win_prob_home": 0.55}}]}))
        q = self._quote(ticker="KXNBAGAME-26DEC16SACOKC-OKC", yes_ask=0.54, yes_bid=0.52)
        # yes edge = 0.55 - 0.54 = 0.01 < 0.05; no price = 0.48, p_no = 0.45 -> 0.45-0.48 < 0
        self.assertEqual(st.signal_sk3({q["ticker"]: q}), [])



    def test_sk4_longshot_extreme_yes(self):
        q = self._quote(yes_ask=0.09, yes_bid=0.08)
        sigs = st.signal_sk4({"T1": q})
        self.assertEqual(len(sigs), 1)
        self.assertEqual(sigs[0]["side"], "yes")
        self.assertAlmostEqual(sigs[0]["model_prob"], 0.12, places=4)

    def test_sk4_longshot_extreme_no(self):
        q = self._quote(yes_bid=0.93, yes_ask=0.95)   # no_ask = 0.07
        sigs = st.signal_sk4({"T1": q})
        self.assertEqual(len(sigs), 1)
        self.assertEqual(sigs[0]["side"], "no")
        self.assertAlmostEqual(sigs[0]["model_prob"], 0.10, places=4)

    def test_sk4_ignores_mid_prices(self):
        self.assertEqual(st.signal_sk4({"T1": self._quote(yes_ask=0.55, yes_bid=0.53)}), [])


class TestSK5FavLongshot(ShadowTestCase):
    """SK5 = forward arm of the measured favourite-longshot bias."""

    FUTURE = (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat().replace("+00:00", "Z")
    SOON = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat().replace("+00:00", "Z")

    def _quote(self, **kw):
        base = {"ticker": "KXNBAGAME-26DEC16SACOKC-SAC", "quoted_at": now_iso(),
                "market_ok": True, "book_ok": True, "status": "active", "result": "",
                "event_ticker": "KXNBAGAME-26DEC16SACOKC", "title": "Sacramento wins",
                "yes_bid": 0.11, "yes_ask": 0.13,        # YES is the longshot
                "close_time": self.FUTURE,
                "book": {"yes_bids": [[0.11, 40]], "no_bids": [[0.87, 40]]},
                "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets/T"}
        base.update(kw)
        return base

    def test_buys_favourite_when_yes_is_longshot(self):
        sigs = st.signal_sk5({"T1": self._quote()})
        self.assertEqual(len(sigs), 1)
        self.assertEqual(sigs[0]["side"], "no")            # NO is the favourite side
        self.assertAlmostEqual(sigs[0]["model_prob"], 0.9709, places=4)
        # favourite price = 1 - yes_bid = 0.89, inside the frozen <= 0.93 cap
        self.assertAlmostEqual(sigs[0]["detail"]["fav_price"], 0.89, places=4)
        self.assertEqual(sigs[0]["detail"]["longshot_side"], "yes")

    def test_buys_favourite_when_no_is_longshot(self):
        sigs = st.signal_sk5({"T1": self._quote(yes_bid=0.87, yes_ask=0.89)})
        self.assertEqual(len(sigs), 1)
        self.assertEqual(sigs[0]["side"], "yes")
        self.assertAlmostEqual(sigs[0]["detail"]["fav_price"], 0.89, places=4)

    def test_blocks_inside_two_hour_window(self):
        # pre-tip discipline: no entry inside the last 2h before close
        self.assertEqual(st.signal_sk5({"T1": self._quote(close_time=self.SOON)}), [])

    def test_blocks_missing_close_time(self):
        self.assertEqual(st.signal_sk5({"T1": self._quote(close_time=None)}), [])

    def test_blocks_when_favourite_too_expensive(self):
        # longshot at 0.05 implies a 0.95 favourite, above the frozen 0.93 cap
        q = self._quote(yes_bid=0.04, yes_ask=0.05)
        self.assertEqual(st.signal_sk5({"T1": q}), [])

    def test_blocks_mid_priced_market(self):
        self.assertEqual(st.signal_sk5({"T1": self._quote(yes_bid=0.45, yes_ask=0.47)}), [])

    def test_executes_one_contract_only_and_records_settlement_rule(self):
        book = self.fresh_book()
        q = self._quote()
        sigs = st.signal_sk5({"T1": q})
        placed = st.execute(book, sigs, {"T1": q}, book["attempts"])
        self.assertEqual(len(placed), 1)
        t = placed[0]
        self.assertEqual(t["strategy_id"], "SK5_FAV_LONGSHOT_CALIBRATION")
        self.assertEqual(t["contracts"], 1)                 # frozen max_contracts
        self.assertEqual(t["side"], "no")
        self.assertTrue(t["settlement_rule"].startswith("Kalshi market result"))
        self.assertGreater(t["ev_at_entry"], 0)
        self.assertEqual(len(t["entry_hash"]), 64)
        self.assertTrue(st.verify_chain(book)["ok"])

    def test_open_position_cap_is_enforced(self):
        book = self.fresh_book()
        cap = st.STRATEGIES["SK5_FAV_LONGSHOT_CALIBRATION"]["thresholds"]["max_open_positions"]
        for i in range(cap + 2):
            # distinct events: the per-event dedupe (SK5-ADD-01) is a separate rule
            ev = f"KXNBAGAME-26DEC16E{i:02d}XXX"
            t = ev + "-XXX"
            q = self._quote(ticker=t, event_ticker=ev)
            sigs = st.signal_sk5({t: q})
            st.execute(book, sigs, {t: q}, book["attempts"])
        opens = [x for x in book["trades"] if x["status"] == "open"]
        self.assertEqual(len(opens), cap)
        self.assertIn("max_open_positions_reached",
                      book["attempts"]["SK5_FAV_LONGSHOT_CALIBRATION"]["rejected"])


class TestExecution(ShadowTestCase):
    def _quote(self, **kw):
        base = {"ticker": "T1", "quoted_at": now_iso(), "market_ok": True,
                "book_ok": True, "status": "active", "result": "",
                "event_ticker": "KXNBAGAME-26DEC16SACOKC",
                "yes_bid": 0.40, "yes_ask": 0.42,
                "book": {"yes_bids": [[0.41, 500]], "no_bids": [[0.57, 500]]},
                "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets/T1"}
        base.update(kw)
        return base

    def test_positive_ev_trade_is_recorded_with_fee(self):
        book = self.fresh_book()
        q = self._quote()
        sig = {"strategy_id": "SK1_JUMP_FADE", "ticker": "T1", "side": "yes",
               "model_prob": 0.60, "detail": {}}
        placed = st.execute(book, [sig], {"T1": q}, book["attempts"])
        self.assertEqual(len(placed), 1)
        t = placed[0]
        self.assertEqual(t["category"], "single")
        self.assertEqual(t["mode"], "shadow-simulated")
        self.assertGreater(t["fee"], 0)
        self.assertGreater(t["ev_at_entry"], 0)
        self.assertEqual(book["balance"], round(1000.0 - t["cost"], 4))
        self.assertEqual(t["prev_hash"], "genesis")
        self.assertEqual(len(t["entry_hash"]), 64)

    def test_rejects_non_positive_ev(self):
        book = self.fresh_book()
        q = self._quote()
        sig = {"strategy_id": "SK1_JUMP_FADE", "ticker": "T1", "side": "yes",
               "model_prob": 0.42, "detail": {}}  # == price, EV negative after fees
        placed = st.execute(book, [sig], {"T1": q}, book["attempts"])
        self.assertEqual(placed, [])
        self.assertEqual(book["attempts"]["SK1_JUMP_FADE"]["rejected"],
                         {"non_positive_ev_after_fees": 1})

    def test_rejects_stale_quote(self):
        book = self.fresh_book()
        q = self._quote(quoted_at="2026-12-16T00:00:00+00:00")  # hours old
        sig = {"strategy_id": "SK1_JUMP_FADE", "ticker": "T1", "side": "yes",
               "model_prob": 0.60, "detail": {}}
        placed = st.execute(book, [sig], {"T1": q}, book["attempts"])
        self.assertEqual(placed, [])
        self.assertIn("stale_quote", book["attempts"]["SK1_JUMP_FADE"]["rejected"])

    def test_rejects_duplicate_open_position(self):
        book = self.fresh_book()
        q = self._quote()
        sig = {"strategy_id": "SK1_JUMP_FADE", "ticker": "T1", "side": "yes",
               "model_prob": 0.60, "detail": {}}
        st.execute(book, [sig], {"T1": q}, book["attempts"])
        placed = st.execute(book, [sig], {"T1": q}, book["attempts"])
        self.assertEqual(placed, [])
        self.assertEqual(len(book["trades"]), 1)


class TestSettlement(ShadowTestCase):
    def _open_trade(self, book, side="yes"):
        q = {"ticker": "KXNBAGAME-26DEC16SACOKC-OKC", "market_ok": True,
             "quoted_at": now_iso(), "status": "active", "result": "",
             "yes_bid": 0.70, "yes_ask": 0.72, "source_url": "src",
             "book": {"yes_bids": [[0.69, 300]], "no_bids": [[0.31, 300]]}}
        sig = {"strategy_id": "SK2_DEPTH_IMBALANCE", "ticker": q["ticker"],
               "side": side, "model_prob": 0.75 if side == "yes" else 0.40,
               "detail": {}}
        st.execute(book, [sig], {q["ticker"]: q}, book["attempts"])
        return q

    def test_settles_yes_win_and_cross_checks_nba_final(self):
        book = self.fresh_book()
        self._open_trade(book, side="yes")
        # exchange says YES (OKC won) and NBA verified final agrees
        (self.data / "game_results.json").write_text(json.dumps({
            "games": [{"away": "SAC", "home": "OKC", "status": "FINAL",
                       "verified_final": True, "final_away": 108, "final_home": 121,
                       "source_url": "https://www.nba.com/game/sac-vs-okc-0022600378",
                       "game_id": "0022600378"}]}))
        q = {"ticker": "KXNBAGAME-26DEC16SACOKC-OKC", "market_ok": True,
             "status": "final", "result": "yes", "yes_bid": 0.99, "yes_ask": 1.0,
             "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets/X"}
        evs = [{"event_ticker": "KXNBAGAME-26DEC16SACOKC", "away": "SAC", "home": "OKC",
                "markets": [{"ticker": "KXNBAGAME-26DEC16SACOKC-SAC", "team": "SAC"},
                            {"ticker": "KXNBAGAME-26DEC16SACOKC-OKC", "team": "OKC"}]}]
        n = st.settle_all(book, {q["ticker"]: q}, evs)
        self.assertEqual(n, 1)
        t = book["trades"][0]
        self.assertEqual(t["status"], "settled")
        self.assertEqual(t["settlement"]["pnl"],
                         round(t["contracts"] * 1.0 - t["cost"], 4))
        self.assertTrue(t["settlement"]["nba_cross_check"]["agrees_with_exchange"])
        v = st.verify_chain(book)
        self.assertTrue(v["ok"], v["problems"])

    def test_settles_no_result_paying_no_side(self):
        book = self.fresh_book()
        self._open_trade(book, side="no")
        q = {"ticker": "KXNBAGAME-26DEC16SACOKC-OKC", "market_ok": True,
             "status": "final", "result": "no", "source_url": "s"}
        n = st.settle_all(book, {q["ticker"]: q}, [])
        self.assertEqual(n, 1)
        t = book["trades"][0]
        # side=no, exchange result=no -> win
        self.assertGreater(t["settlement"]["pnl"], 0)
        self.assertEqual(book["balance"],
                         round(1000.0 - t["cost"] + t["contracts"], 4))

    def test_no_settlement_without_explicit_result(self):
        book = self.fresh_book()
        self._open_trade(book)
        q = {"ticker": "KXNBAGAME-26DEC16SACOKC-OKC", "market_ok": True,
             "status": "final", "result": "", "source_url": "s"}
        self.assertEqual(st.settle_all(book, {q["ticker"]: q}, []), 0)
        self.assertEqual(book["trades"][0]["status"], "open")


class TestTradePrints(ShadowTestCase):
    def test_merge_dedupes_by_trade_id_and_caps(self):
        hist = [{"ticker": "T1", "price": 0.50, "quoted_at": "2026-12-16T07:00:00Z",
                 "src": "snapshot"}]
        prints = [
            {"ticker": "T1", "price": 0.51, "quoted_at": "2026-12-16T07:01:00Z",
             "id": "a1", "src": "trade-print"},
            {"ticker": "T1", "price": 0.52, "quoted_at": "2026-12-16T07:02:00Z",
             "id": "a2", "src": "trade-print"},
        ]
        merged, n_new, n_dup = st.merge_trade_prints(hist, prints)
        self.assertEqual((n_new, n_dup), (2, 0))
        self.assertEqual(len(merged), 3)
        # same prints again -> all duplicates, snapshot kept
        merged2, n_new2, n_dup2 = st.merge_trade_prints(merged, prints)
        self.assertEqual((n_new2, n_dup2), (0, 2))
        self.assertEqual(len(merged2), 3)
        # ordering by quoted_at
        self.assertEqual([m["price"] for m in merged2], [0.50, 0.51, 0.52])

    def test_sk1_uses_chronologically_last_pair(self):
        # history stored out of order (interleaved appends) -> must sort
        hist = [
            {"ticker": "T1", "price": 0.30, "quoted_at": "2026-12-16T07:10:00Z"},
            {"ticker": "T1", "price": 0.17, "quoted_at": "2026-12-16T07:20:00Z"},
            {"ticker": "T1", "price": 0.35, "quoted_at": "2026-12-16T07:05:00Z"},
        ]
        q = {"ticker": "T1", "quoted_at": now_iso(), "market_ok": True,
             "status": "active", "yes_bid": 0.17, "yes_ask": 0.18}
        sigs = st.signal_sk1({"T1": q}, hist)
        # last pair chronologically is 0.30 -> 0.17 = -0.13 jump, ask 0.18 <= 0.20
        self.assertEqual(len(sigs), 1)
        self.assertEqual(sigs[0]["side"], "yes")

    def test_sk2_imbalance_helper(self):
        self.assertIsNone(st._sk2_imbalance({"book_ok": False}))
        q = {"book_ok": True, "book": {"yes_bids": [[0.5, 90]], "no_bids": [[0.5, 10]]}}
        self.assertAlmostEqual(st._sk2_imbalance(q), 0.8)


class TestLedger(ShadowTestCase):
    def test_chain_verifies_then_detects_tampering(self):
        book = self.fresh_book()
        q = {"ticker": "T1", "quoted_at": now_iso(), "market_ok": True,
             "book_ok": True, "status": "active", "result": "",
             "yes_bid": 0.40, "yes_ask": 0.42,
             "book": {"yes_bids": [[0.41, 500]], "no_bids": [[0.57, 500]]},
             "source_url": "s"}
        sig = {"strategy_id": "SK1_JUMP_FADE", "ticker": "T1", "side": "yes",
               "model_prob": 0.60, "detail": {}}
        st.execute(book, [sig], {"T1": q}, book["attempts"])
        self.assertTrue(st.verify_chain(book)["ok"])
        # tamper with a pre-settlement field
        book["trades"][0]["entry_price"] = 0.01
        v = st.verify_chain(book)
        self.assertFalse(v["ok"])
        self.assertTrue(any("entry_hash" in p for p in v["problems"]))

    def test_settlement_tamper_detected(self):
        book = self.fresh_book()
        book["trades"].append({"ticker": "T", "status": "open", "side": "yes",
                               "contracts": 10, "cost": 5.0, "fee": 0.1})
        st.append_trade(book, book["trades"].pop())  # normalize through helper
        t = book["trades"][0]
        st.settle_trade(book, t, True, {"settled_at": now_iso(), "exchange_result": "yes"})
        self.assertTrue(st.verify_chain(book)["ok"])
        t["settlement"]["pnl"] = 999999
        self.assertFalse(st.verify_chain(book)["ok"])


class TestReport(ShadowTestCase):
    def test_gates_block_premature_publishing(self):
        book = self.fresh_book()
        for i in range(3):
            t = {"strategy_id": "SK1_JUMP_FADE", "category": "single",
                 "ticker": f"T{i}", "contracts": 10, "entry_price": 0.50,
                 "fee": 0.1, "cost": 5.0, "status": "open",
                 "side": "yes", "model_prob": 0.55, "entry_at": now_iso()}
            st.append_trade(book, t)
            book["balance"] = round(book["balance"] - t["cost"], 4)
            st.settle_trade(book, t, True,
                            {"settled_at": f"2026-12-16T0{i}:00:00Z",
                             "exchange_result": "yes"})
        rep = st.build_report(book)
        sk = rep["by_strategy"]["SK1_JUMP_FADE"]
        self.assertEqual(sk["settled"], 3)
        self.assertFalse(sk["publishable"])          # n < 10
        self.assertFalse(sk["gates"]["min_10_settled"])
        self.assertEqual(rep["settled_trades"], 3)
        self.assertEqual(rep["total_pnl"], 3 * (10 - 5.0))
        self.assertTrue(any("insufficient" in f or "below publishable" in f
                            for f in rep["flags"]))
        self.assertTrue(rep["ledger_verify"]["ok"], rep["ledger_verify"])


if __name__ == "__main__":
    unittest.main()


class TestSK5Addendum01(ShadowTestCase):
    """SK5-ADD-01: one open position per event (two game tickers are one outcome)."""

    FUTURE = (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat().replace("+00:00", "Z")

    def _q(self, ticker, event, yes_bid, yes_ask):
        return {"ticker": ticker, "quoted_at": now_iso(), "market_ok": True,
                "book_ok": True, "status": "active", "result": "",
                "event_ticker": event, "title": ticker, "close_time": self.FUTURE,
                "yes_bid": yes_bid, "yes_ask": yes_ask,
                "book": {"yes_bids": [[yes_bid, 30]], "no_bids": [[round(1 - yes_ask, 4), 30]]},
                "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets/" + ticker}

    def test_second_ticker_of_same_event_is_rejected(self):
        book = self.fresh_book()
        ev = "KXNBAGAME-26DEC16MILHOU"
        qs = {
            ev + "-MIL": self._q(ev + "-MIL", ev, 0.10, 0.12),   # YES longshot -> buy NO (HOU wins)
            ev + "-HOU": self._q(ev + "-HOU", ev, 0.88, 0.90),   # NO longshot -> buy YES (HOU wins)
        }
        sigs = st.signal_sk5(qs)
        self.assertEqual(len(sigs), 2)          # the signal layer sees both sides
        placed = st.execute(book, sigs, qs, book["attempts"])
        self.assertEqual(len(placed), 1)        # the execution layer opens ONE
        self.assertIn("event_already_open",
                      book["attempts"]["SK5_FAV_LONGSHOT_CALIBRATION"]["rejected"])
        self.assertEqual(placed[0]["rule_version"], "SK5-ADD-01")
        self.assertTrue(st.verify_chain(book)["ok"])

    def test_different_events_still_both_open(self):
        book = self.fresh_book()
        e1, e2 = "KXNBAGAME-26DEC16MILHOU", "KXNBAGAME-26DEC16SACOKC"
        qs = {e1 + "-MIL": self._q(e1 + "-MIL", e1, 0.10, 0.12),
              e2 + "-SAC": self._q(e2 + "-SAC", e2, 0.11, 0.13)}
        placed = st.execute(book, st.signal_sk5(qs), qs, book["attempts"])
        self.assertEqual(len(placed), 2)
