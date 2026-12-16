"""Offline tests for every module that can be verified without network access.

Run with:  python3 -m unittest discover -s tests -v
The signing tests skip themselves when `cryptography` is not installed.
"""
from __future__ import annotations

import json
import math
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from engine import backtest, config, fees, gates, kalshi, ledger, models, nba, paper, parlay
from engine import settle, site_data, strategies
from engine import luck as luckmod
from engine.util import normal_ppf, sha256_obj

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOTS = ROOT / "data" / "snapshots"
FIXTURES = SNAPSHOTS / "fixtures"   # immutable: the ingestion snapshot cache rotates


class TestFees(unittest.TestCase):
    def test_taker_formula_single_contract(self):
        self.assertEqual(fees.trade_fee_dollars("0.50", 1), Decimal("0.017500"))
        self.assertEqual(fees.trade_fee_dollars("0.30", 1), Decimal("0.014700"))
        self.assertEqual(fees.trade_fee_dollars("0.33", 1), Decimal("0.015477"))

    def test_taker_scales_with_contracts(self):
        self.assertEqual(fees.trade_fee_dollars("0.50", 100), Decimal("1.750000"))

    def test_maker_is_quarter_of_taker(self):
        self.assertEqual(fees.trade_fee_dollars("0.50", 100, role="maker"), Decimal("0.437500"))

    def test_fee_is_not_charged_below_one_contract(self):
        self.assertEqual(fees.trade_fee_dollars("0.50", 0), Decimal("0"))

    def test_breakeven_and_edge(self):
        self.assertGreater(fees.breakeven_probability(0.50), 0.50)
        self.assertGreater(fees.net_edge(0.60, 0.50), 0)
        self.assertLess(fees.net_edge(0.45, 0.50), 0)

    def test_kelly_is_capped(self):
        self.assertLessEqual(fees.kelly_fraction(0.99, 0.10, cap=0.25), 0.25)
        self.assertEqual(fees.kelly_fraction(0.10, 0.90), 0.0)


class TestKalshiParsing(unittest.TestCase):
    def setUp(self):
        self.book = json.loads((FIXTURES / "orderbook.json").read_text())
        self.markets = json.loads((FIXTURES / "markets.json").read_text())

    def test_orderbook_best_prices(self):
        parsed = kalshi.parse_orderbook(self.book)
        self.assertEqual(parsed["best_yes_bid"], 0.13)
        self.assertEqual(parsed["best_no_bid"], 0.85)
        self.assertAlmostEqual(parsed["best_yes_ask"], 0.15, places=6)
        self.assertAlmostEqual(parsed["yes_spread"], 0.02, places=6)
        self.assertEqual(parsed["yes_contracts_at_touch"], 561.88)

    def test_orderbook_handles_empty_book(self):
        parsed = kalshi.parse_orderbook({"orderbook_fp": {"yes_dollars": [], "no_dollars": []}})
        self.assertIsNone(parsed["best_yes_bid"])
        self.assertIsNone(parsed["best_yes_ask"])
        self.assertEqual(parsed["yes_depth_contracts"], 0)

    def test_normalize_market_fields(self):
        row = kalshi.normalize_market(self.markets["markets"][0])
        self.assertEqual(row["ticker"], "KXNBAGAME-26DEC16SACOKC-OKC")
        self.assertEqual(row["series_ticker"], "KXNBAGAME")
        self.assertEqual(row["yes_bid"], 0.85)
        self.assertEqual(row["yes_ask"], 0.86)
        self.assertEqual(row["volume"], 2930.81)
        self.assertEqual(row["open_interest"], 417.79)
        self.assertAlmostEqual(row["spread"], 0.01, places=6)

    def test_market_row_marks_implied_probability(self):
        row = site_data.market_row(kalshi.normalize_market(self.markets["markets"][1]))
        self.assertAlmostEqual(row["implied_probability"], 0.14, places=6)
        self.assertEqual(row["no_bid"], 0.85)


class TestSigning(unittest.TestCase):
    def test_signature_round_trip_and_query_stripping(self):
        try:
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        except Exception:
            self.skipTest("cryptography not installed")
        key = Ed25519PrivateKey.generate()
        pem = key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption()).decode()
        signer = kalshi.Signer("key-id", pem)
        url = "https://external-api.demo.kalshi.co/trade-api/v2/portfolio/orders?limit=5"
        headers = signer.headers("GET", url, timestamp_ms="1700000000000")
        self.assertEqual(headers["KALSHI-ACCESS-KEY"], "key-id")
        self.assertTrue(kalshi.verify_signature(signer, "GET", url, headers))
        # A different timestamp must not verify against the same signature.
        tampered = dict(headers)
        tampered["KALSHI-ACCESS-TIMESTAMP"] = "1700000000001"
        self.assertFalse(kalshi.verify_signature(signer, "GET", url, tampered))

    def test_missing_credentials_raise(self):
        with self.assertRaises(kalshi.MissingCredentials):
            kalshi.KalshiClient().balance()

    def test_order_rejects_bad_side_and_price(self):
        client = kalshi.KalshiClient()
        with self.assertRaises(kalshi.KalshiError):
            client.create_order(ticker="X", side="yes", price=0.5, contracts=1)
        with self.assertRaises(kalshi.KalshiError):
            client.create_order(ticker="X", side="bid", price=1.5, contracts=1)


class TestNBAFeed(unittest.TestCase):
    def setUp(self):
        self.raw = json.loads((FIXTURES / "scoreboard.json").read_text())
        self.board = nba.parse_scoreboard(self.raw)

    def test_parse_scoreboard(self):
        self.assertEqual(self.board["game_date"], "2026-12-15")
        self.assertEqual(len(self.board["games"]), 2)
        final = [g for g in self.board["games"] if g["is_final"]][0]
        self.assertEqual(final["home"]["tricode"], "CLE")
        self.assertEqual(final["away"]["score"], 117)
        self.assertEqual(len(final["away"]["periods"]), 4)

    def test_final_game_verifies(self):
        final = [g for g in self.board["games"] if g["is_final"]][0]
        ok, problems = nba.verify_final_game(final)
        self.assertTrue(ok, problems)
        row = nba.result_row(final)
        self.assertEqual(row["away_team"], "SAS")
        self.assertEqual(sum(row["home_quarters"]), row["home_score"])
        self.assertFalse(row["home_win"])

    def test_live_game_is_not_settleable(self):
        live = [g for g in self.board["games"] if not g["is_final"]][0]
        ok, problems = nba.verify_final_game(live)
        self.assertFalse(ok)
        self.assertIn("status is not Final (gameStatus != 3)", problems)
        self.assertIsNone(nba.result_row(live))

    def test_quarter_mismatch_is_rejected(self):
        broken = json.loads(json.dumps(self.raw["scoreboard"]["games"][1]))
        broken["homeTeam"]["score"] = 114  # quarters still sum to 113
        parsed = nba.parse_scoreboard({"scoreboard": {"gameDate": "2026-12-15", "games": [broken]}})
        ok, problems = nba.verify_final_game(parsed["games"][0])
        self.assertFalse(ok)
        self.assertTrue(any("quarter scores sum" in p for p in problems))

    def test_injury_link_regex(self):
        html = ('<a href="https://ak-static.cms.nba.com/referee/injury/'
                'Injury-Report_2026-12-16_01_30AM.pdf">report</a>')
        match = nba.INJURY_LINK_RE.search(html)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "2026-12-16")
        self.assertEqual(match.group(4), "AM")

    def test_injury_diff_detects_status_change(self):
        prev = [{"team": "LAL", "status": "Questionable", "player": "Player A"}]
        cur = [{"team": "LAL", "status": "Out", "player": "Player A"},
               {"team": "BOS", "status": "Available", "player": "Player B"}]
        changes = nba.diff_injury_rows(prev, cur)
        kinds = {c["type"] for c in changes}
        self.assertIn("status_change", kinds)
        self.assertIn("appeared", kinds)

    def test_parse_result_sets_handles_both_shapes(self):
        classic = {"resultSets": [{"name": "x", "headers": ["A"], "rowSet": [[1]]}]}
        modern = {"resultSet": {"name": "x", "headers": ["A"], "rows": [[1]]}}
        self.assertEqual(nba.parse_result_sets(classic)[0]["rows"], [[1]])
        self.assertEqual(nba.parse_result_sets(modern)[0]["rows"], [[1]])


class TestSettlement(unittest.TestCase):
    def test_ticker_parse(self):
        parsed = settle.parse_event_ticker("KXNBAGAME-26DEC16SACOKC-OKC")
        self.assertEqual(parsed["date"], "2026-12-16")
        self.assertEqual(parsed["away"], "SAC")
        self.assertEqual(parsed["home"], "OKC")
        self.assertEqual(parsed["side"], "OKC")

    def test_unknown_ticker_returns_none(self):
        self.assertIsNone(settle.parse_event_ticker("KXHIGHNY-24JAN01-T60"))

    def test_resolution_yes_and_no(self):
        results = [{"game_id": "0022600369", "date": "2026-12-16", "away_team": "SAC",
                    "home_team": "OKC", "home_score": 120, "away_score": 110,
                    "home_quarters": [30, 30, 30, 30], "away_quarters": [28, 28, 27, 27],
                    "source": "test"}]
        yes = settle.resolve_market_settlement(
            {"ticker": "KXNBAGAME-26DEC16SACOKC-OKC", "event_ticker": "KXNBAGAME-26DEC16SACOKC"},
            results)
        self.assertEqual(yes["result"], "yes")
        self.assertTrue(yes["verified"])
        no = settle.resolve_market_settlement(
            {"ticker": "KXNBAGAME-26DEC16SACOKC-SAC", "event_ticker": "KXNBAGAME-26DEC16SACOKC"},
            results)
        self.assertEqual(no["result"], "no")

    def test_missing_result_is_not_guessed(self):
        out = settle.resolve_market_settlement(
            {"ticker": "KXNBAGAME-26DEC16SACOKC-OKC", "event_ticker": "KXNBAGAME-26DEC16SACOKC"}, [])
        self.assertIsNone(out["result"])
        self.assertFalse(out["verified"])


class TestModels(unittest.TestCase):
    def _league(self, home_wins=18, games=40):
        teams = ["AAA", "BBB", "CCC", "DDD"]
        rows = []
        for i in range(games):
            home, away = teams[i % 4], teams[(i + 1) % 4]
            home_score = 112 if (i % 5 < (home_wins / games) * 5) or i % 2 == 0 else 100
            away_score = 104
            rows.append({"game_id": f"g{i}", "date": f"2026-11-{(i % 28) + 1:02d}",
                         "home": home, "away": away,
                         "home_score": home_score, "away_score": away_score})
        return rows

    def test_pinned_hca_uses_measured_rate(self):
        rows = self._league()
        out = models.pinned_hca_points(rows)
        self.assertIsNotNone(out["hca_points"])
        self.assertAlmostEqual(
            out["hca_points"], config.HCA_SIGMA_POINTS * normal_ppf(out["home_win_rate"]), places=2)
        self.assertGreater(out["hca_points"], 0)

    def test_small_sample_refuses_hca(self):
        out = models.pinned_hca_points(self._league(games=4))
        self.assertIsNone(out["hca_points"])

    def test_component_and_margin_models_disagree_by_a_number(self):
        rows = self._league()
        hca = models.pinned_hca_points(rows)["hca_points"]
        a = models.fit_component(rows, hca)
        b = models.fit_margin(rows, hca)
        pa = a.project("AAA", "BBB")
        pb = b.project("AAA", "BBB")
        self.assertGreaterEqual(a.residual_sd, 4.0)
        self.assertTrue(0.0 < pa["home_win_prob"] < 1.0)
        self.assertIsNotNone(pb["margin"])
        self.assertGreaterEqual(abs(pa["home_win_prob"] - pb["home_win_prob"]), 0.0)

    def test_total_is_possessions_times_ppp(self):
        out = models.project_total_from_possessions(100, 1.10, 1.05)
        self.assertAlmostEqual(out["total"], 100 * 2.15, places=6)

    def test_minutes_redistribution_keeps_shares(self):
        rot = models.Rotation(team="AAA", players=[
            {"player": "Star", "minute_share": 0.15, "impact_per_min": 0.6},
            {"player": "Starter", "minute_share": 0.13, "impact_per_min": 0.35},
            {"player": "Bench", "minute_share": 0.08, "impact_per_min": 0.1},
        ])
        before = sum(p["minute_share"] for p in rot.players)
        out = rot.redistribute(["Star"])
        after = sum(out["new_shares"].values())
        self.assertAlmostEqual(after, before, places=3)
        self.assertLess(out["delta_points"], 0)
        self.assertAlmostEqual(out["delta_points"], -0.6 * 36 * 0.15, places=1)

    def test_blend_weight_is_measured(self):
        pairs = [(0.7, 0.55, 1)] * 30 + [(0.3, 0.45, 0)] * 30
        out = models.best_blend_weight(pairs)
        self.assertGreater(out["weight"], 0.5)
        self.assertEqual(out["n"], 60)


class TestLuck(unittest.TestCase):
    def test_z_score_and_band(self):
        games = [{"game_id": f"g{i}", "home": "AAA", "away": "BBB",
                  "home_score": 110, "away_score": 100} for i in range(40)]
        probs = {f"g{i}": 0.5 for i in range(40)}
        out = luckmod.team_luck(games, probs, band=2.0)
        aaa = [r for r in out["teams"] if r["team"] == "AAA"][0]
        self.assertGreater(aaa["luck_z"], 2.0)
        self.assertFalse(aaa["inside_noise_band"])
        self.assertIn("AAA", luckmod.teams_outside_band(out))

    def test_strategy_leaning_on_out_of_band_team_is_refused(self):
        luck = {"teams": [{"team": "AAA", "inside_noise_band": False,
                           "luck_z": 3.0}]}
        picks = [{"home": "AAA", "away": "BBB"}] * 3
        out = luckmod.leans_on_outside_band(picks, luck)
        self.assertTrue(out["blocked"])


class TestParlay(unittest.TestCase):
    def test_independence_matches_product(self):
        self.assertAlmostEqual(parlay.joint_probability(0.6, 0.6, 0.0), 0.36, places=3)

    def test_positive_rho_raises_joint_probability(self):
        low = parlay.joint_probability(0.6, 0.6, -0.3)
        high = parlay.joint_probability(0.6, 0.6, 0.5)
        self.assertLess(low, 0.36)
        self.assertGreater(high, 0.36)

    def test_tetrachoric_needs_sample(self):
        out = parlay.tetrachoric_rho(5, 2, 3, 4)
        self.assertIsNone(out["rho"])
        self.assertEqual(out["method"], "insufficient joint sample")

    def test_tetrachoric_positive_dependence(self):
        out = parlay.tetrachoric_rho(40, 10, 10, 40)
        self.assertGreater(out["rho"], 0)

    def test_price_combo_prints_both_numbers(self):
        legs = [{"prob": 0.6}, {"prob": 0.6}]
        out = parlay.price_combo(legs, rho=0.5)
        self.assertAlmostEqual(out["naive_probability"], 0.36, places=3)
        self.assertGreater(out["rho_adjusted_probability"], out["naive_probability"])
        out2 = parlay.price_combo(legs, rho=None)
        self.assertIsNone(out2["rho_adjusted_probability"])


class TestLedger(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "ledger.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def _pick(self, pid="p1"):
        return {"pick_id": pid, "strategy_id": "S1", "market_ticker": "KXNBAGAME-X-OKC",
                "side": "yes", "entry_price": 0.5, "contracts": 10, "model_probability": 0.6,
                "market_probability": 0.5, "edge": 0.1, "decision_time": "2026-12-16T00:00:00Z",
                "game_id": "0022600366", "settlement_rule": "official final"}

    def test_publish_and_settle_chain(self):
        ledger.publish_pick(self.path, self._pick("p1"))
        ledger.publish_pick(self.path, self._pick("p2"))
        ledger.settle_pick(self.path, pick_id="p1", result="yes",
                           official_score={"home_score": 120, "away_score": 110})
        entries = ledger.load_chain(self.path)
        report = ledger.verify_chain(entries)
        self.assertTrue(report["ok"], report["problems"])
        self.assertEqual(report["entries"], 3)
        state = ledger.pick_state(entries)
        self.assertEqual(state["p1"]["settlement"]["result"], "yes")
        self.assertIsNone(state["p2"]["settlement"])
        self.assertTrue(ledger.pre_tip_check(entries, "p1")["ok"])

    def test_tampering_is_detected(self):
        ledger.publish_pick(self.path, self._pick("p1"))
        ledger.publish_pick(self.path, self._pick("p2"))
        entries = ledger.load_chain(self.path)
        entries[0]["record"]["entry_price"] = 0.01
        report = ledger.verify_chain(entries)
        self.assertFalse(report["ok"])
        self.assertTrue(any("hash mismatch" in p["problem"] for p in report["problems"]))

    def test_pick_without_settlement_rule_is_refused(self):
        pick = self._pick()
        pick["settlement_rule"] = None
        with self.assertRaises(ValueError):
            ledger.publish_pick(self.path, pick)


class TestBacktest(unittest.TestCase):
    def test_log_loss_known_values(self):
        self.assertAlmostEqual(backtest.log_loss([(0.5, 1), (0.5, 0)]), math.log(2), places=6)
        self.assertLess(backtest.log_loss([(0.9, 1), (0.9, 1)]),
                        backtest.log_loss([(0.5, 1), (0.5, 1)]))

    def test_calibration_bins(self):
        rows = backtest.calibration([(0.05, 0)] * 5 + [(0.95, 1)] * 5, bins=10)
        self.assertEqual(len(rows), 2)

    def test_auc_perfect_and_random(self):
        self.assertEqual(backtest.auc([(0.9, 1), (0.1, 0)]), 1.0)
        self.assertEqual(backtest.auc([(0.5, 1), (0.5, 0)]), 0.5)

    def test_max_drawdown(self):
        self.assertAlmostEqual(backtest.max_drawdown([100, 120, 60, 80]), -0.5, places=6)

    def test_benjamini_hochberg(self):
        out = backtest.benjamini_hochberg([("a", 0.001), ("b", 0.4), ("c", 0.9)])
        self.assertTrue(out[0]["reject_null"])
        self.assertFalse(out[-1]["reject_null"])

    def test_evaluate_predictions_flags_beating_market(self):
        rows = [{"ts": f"2026-12-{i:02d}", "p_model": 0.8, "p_market": 0.5,
                 "outcome": 1, "price": 0.5} for i in range(1, 21)]
        out = backtest.evaluate_predictions(rows)
        self.assertTrue(out["beats_market"])
        self.assertGreater(out["trading"]["net_pnl"], 0)

    def test_promotion_requires_evidence(self):
        metrics = {"n_bets": 5, "beats_market": True,
                   "trading": {"net_pnl": 10, "bootstrap": {"low": 1}, "p_value_vs_coinflip": 0.01}}
        out = backtest.promote_or_reject(metrics, min_bets=100)
        self.assertFalse(out["promote"])


class TestGates(unittest.TestCase):
    def test_provenance_requires_hash_and_status(self):
        good = {"url": "u", "retrieved_at": "2026-12-16T00:00:00Z", "http_status": 200, "sha256": "x"}
        self.assertTrue(gates.provenance_gate(good, label="t", blocks=[]).passed)
        bad = {"url": "u", "retrieved_at": None, "http_status": 0, "sha256": None}
        gate = gates.provenance_gate(bad, label="t", blocks=["bet"])
        self.assertFalse(gate.passed)
        self.assertIn("bet", gate.blocks)

    def test_surfaces_stay_closed_when_a_gate_fails(self):
        gs = [gates.Gate("provenance:x", "x", True, "", [], []),
              gates.Gate("credentials:kalshi", "c", False, "missing", [], ["bet"])]
        surfaces = gates.evaluate_surfaces(gs)
        self.assertTrue(surfaces["projection"]["enabled"])
        self.assertFalse(surfaces["bet"]["enabled"])

    def test_reconciliation_needs_zero_drift(self):
        self.assertFalse(gates.reconciliation_gate({"status": "ok", "cash_drift_cents": 5}, blocks=[]).passed)
        self.assertTrue(gates.reconciliation_gate({"status": "ok", "cash_drift_cents": 0}, blocks=[]).passed)


class TestPaper(unittest.TestCase):
    def _pick(self, ticker="T1", side="yes"):
        return {"pick_id": f"S1:{ticker}", "strategy_id": "S1", "market_ticker": ticker,
                "side": side, "entry_price": 0.4, "contracts": 10, "model_probability": 0.6,
                "market_probability": 0.4, "edge": 0.2, "event_ticker": "E1", "team": "AAA"}

    def test_plan_orders_respects_caps(self):
        state = paper.new_state(starting_cash_cents=10_000)
        intents = paper.plan_orders([self._pick("T1"), self._pick("T2")], state, max_open=1)
        self.assertTrue(intents[0].approved)
        self.assertFalse(intents[1].approved)

    def test_duplicate_ticker_rejected(self):
        state = paper.new_state()
        state["positions"]["T1"] = {"side": "yes", "contracts": 1, "avg_price": 0.5}
        intents = paper.plan_orders([self._pick("T1")], state)
        self.assertFalse(intents[0].approved)

    def test_quote_broker_fill_and_settlement_pnl(self):
        state = paper.new_state(starting_cash_cents=10_000)
        broker = paper.QuoteBroker({"T1": {"yes_ask": 0.4, "yes_bid": 0.38,
                                           "retrieved_at": "2026-12-16T00:00:00Z",
                                           "source": "test"}})
        intents = paper.plan_orders([self._pick()], state)
        out = paper.execute_intents(state, intents, broker)
        self.assertEqual(out["filled"], 1)
        pos = state["positions"]["T1"]
        self.assertEqual(pos["contracts"], 10)
        self.assertAlmostEqual(pos["cost_cents"], 400, places=2)
        settled = paper.settle_state(state, {"T1": {"result": "yes", "verified": True,
                                                    "source": "test", "game_id": "g"}})
        self.assertEqual(settled["count"], 1)
        self.assertEqual(state["positions"], {})
        self.assertGreater(state["realized_pnl_cents"], 0)
        perf = paper.performance(state)
        self.assertEqual(perf["resolved_trades"], 1)
        self.assertEqual(perf["by_execution"][paper.QuoteBroker.name]["n"], 1)

    def test_losing_settlement_reduces_cash(self):
        state = paper.new_state(starting_cash_cents=10_000)
        broker = paper.QuoteBroker({"T1": {"yes_ask": 0.4}})
        paper.execute_intents(state, paper.plan_orders([self._pick()], state), broker)
        paper.settle_state(state, {"T1": {"result": "no", "verified": True}})
        self.assertLess(state["cash_cents"], 10_000)

    def test_unverified_result_does_not_settle(self):
        state = paper.new_state()
        state["positions"]["T1"] = {"side": "yes", "contracts": 1, "avg_price": 0.5,
                                    "cost_cents": 50, "strategy_id": "S1"}
        paper.settle_state(state, {"T1": {"result": "yes", "verified": False}})
        self.assertIn("T1", state["positions"])

    def test_reconciliation_detects_drift(self):
        state = paper.new_state(starting_cash_cents=100_00)
        out = paper.reconcile_with_account(state, {"balance_dollars": 999.0})
        self.assertEqual(out["status"], "blocked")
        self.assertNotEqual(out["drift_cents"], 0)


class TestStrategyRegistry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig = strategies.PREREG
        strategies.PREREG = Path(self.tmp.name)

    def tearDown(self):
        strategies.PREREG = self.orig
        self.tmp.cleanup()

    def test_every_spec_has_settlement_rule(self):
        for spec in strategies.STRATEGY_SPECS:
            self.assertTrue(spec.get("settlement_rule"))
            self.assertTrue(spec.get("thresholds"))

    def test_freeze_is_stable_and_change_is_blocked(self):
        spec = strategies.STRATEGY_SPECS[0]
        first = strategies.preregister(spec)
        self.assertEqual(first["status"], "frozen")
        second = strategies.preregister(spec)
        self.assertEqual(second["status"], "already frozen")
        changed = dict(spec)
        changed["thresholds"] = {**spec["thresholds"], "min_edge": 0.99}
        third = strategies.preregister(changed)
        self.assertTrue(third["status"].startswith("BLOCKED"))

    def test_status_reports_match(self):
        spec = strategies.STRATEGY_SPECS[1]
        strategies.preregister(spec)
        status = strategies.preregistration_status(spec)
        self.assertTrue(status["frozen"])
        self.assertTrue(status["matches_code"])

    def test_signal_generation_reports_missing_inputs(self):
        out = strategies.generated_picks({"projections": [], "markets_by_event": {}, "luck": {}})
        self.assertEqual(set(out), {s["id"] for s in strategies.STRATEGY_SPECS})
        self.assertTrue(any(out[s]["missing_inputs"] for s in out))

    def test_candidate_respects_spread_and_depth(self):
        market = {"ticker": "T", "yes_ask": 0.4, "spread": 0.2, "yes_ask_size": 500}
        out = strategies.candidate_from_market(strategy_id="S1", market=market, model_prob=0.6,
                                              market_prob=0.4, bankroll_cents=100_00,
                                              team="AAA", game_id="g", decision_time="t")
        self.assertTrue(out["blocked"])
        thin = {"ticker": "T", "yes_ask": 0.4, "spread": 0.01, "yes_ask_size": 1}
        out2 = strategies.candidate_from_market(strategy_id="S1", market=thin, model_prob=0.6,
                                               market_prob=0.4, bankroll_cents=100_00,
                                               team="AAA", game_id="g", decision_time="t")
        self.assertTrue(out2["blocked"])


class TestSiteData(unittest.TestCase):
    def test_series_upsert_dedupes_and_sorts(self):
        series = {}
        site_data.upsert_series(series, "T", [[100, 0.5, 0.5], [200, 0.6, 0.6]])
        site_data.upsert_series(series, "T", [[200, 0.62, 0.62], [300, 0.7, 0.7]])
        points = series["T"]["points"]
        self.assertEqual([p[0] for p in points], [100, 200, 300])
        self.assertEqual(points[1][1], 0.62)

    def test_jump_detection_threshold(self):
        series = {"T": {"points": [[1, 0.50], [2, 0.55], [3, 0.66], [4, 0.54]]}}
        jumps = site_data.detect_jumps(series, threshold=0.10)
        self.assertEqual(len(jumps), 2)
        self.assertEqual(jumps[0]["direction"] if jumps[0]["ts"] == 3 else jumps[1]["direction"], "up")

    def test_manifest_and_bundles_on_empty_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = site_data.manifest(Path(tmp))
            self.assertEqual(out["files"], [])


class TestConfigIntegrity(unittest.TestCase):
    def test_every_source_register_row_has_url_and_date(self):
        for row in config.SOURCE_REGISTER:
            self.assertTrue(row["url"].startswith("http"))
            self.assertTrue(row["checked"])
            self.assertTrue(row["official"])

    def test_policy_thresholds_are_sane(self):
        self.assertLess(config.MIN_EDGE, 1)
        self.assertGreater(config.MAX_STAKE_CENTS, 0)
        self.assertGreater(config.MIN_BETS_FOR_PROMOTION, 0)
        self.assertEqual(config.KALSHI_REST["demo"],
                         "https://external-api.demo.kalshi.co/trade-api/v2")

    def test_no_private_key_material_in_repo(self):
        forbidden = "PRIVATE" + " KEY"
        for path in ROOT.rglob("*"):
            if path.is_dir() or ".git" in path.parts or path.name.endswith(".pyc"):
                continue
            if path.suffix.lower() in {".pdf", ".png", ".jpg", ".whl"}:
                continue
            try:
                text = path.read_text(errors="ignore")
            except Exception:
                continue
            self.assertNotIn(forbidden, text, f"private key material found in {path}")


class TestFailurePublishing(unittest.TestCase):
    """A failing stage must leave evidence behind, never the previous green record."""

    def test_series_bundle_unwraps_any_depth(self):
        from engine import site_data
        row = {"points": [[1, 0.5], [2, 0.6]], "updated_at": "t"}
        bare = {"KXTEST-A": row}
        one = {"series": bare, "note": "x"}
        two = {"series": one, "note": "y"}
        for payload in (bare, one, two):
            self.assertEqual(site_data.unwrap_series(payload), bare)
        self.assertEqual(site_data.unwrap_series({"note": "x"}), {})
        self.assertEqual(site_data.unwrap_series(None), {})

    def test_detect_jumps_accepts_wrapped_and_junk_payloads(self):
        from engine import site_data
        wrapped = {"series": {"KXTEST-A": {"points": [[1, 0.50], [2, 0.62]]}}, "note": "site bundle"}
        jumps = site_data.detect_jumps(wrapped)
        self.assertEqual(len(jumps), 1)
        self.assertAlmostEqual(jumps[0]["delta"], 0.12, places=6)
        self.assertEqual(jumps[0]["direction"], "up")
        self.assertEqual(site_data.detect_jumps({"junk": "string", "rows": [1, 2]}), [])
        self.assertEqual(site_data.detect_jumps({}), [])

    def test_record_stage_failure_writes_last_error_and_runlog(self):
        import tempfile
        from unittest import mock
        from engine import cli
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            with mock.patch.object(cli, "DATA", data), \
                    mock.patch.object(cli, "RUNLOG", data / "runlog.json"):
                try:
                    raise ValueError("boom")
                except ValueError as exc:
                    cli._record_stage_failure("ingest", exc)
            err = json.loads((data / "last_error.json").read_text())
            self.assertEqual(err["stage"], "ingest")
            self.assertIn("boom", err["message"])
            self.assertIn("ValueError", err["traceback"])
            log = json.loads((data / "runlog.json").read_text())
            self.assertFalse(log["runs"][0]["ok"])
            status = json.loads((data / "status.json").read_text())
            self.assertEqual(status["last_error"]["stage"], "ingest")

    def test_injury_table_parser_reads_the_verified_layout(self):
        from engine.nba import parse_injury_text
        fixture = (
            "12/16/2026 07:00 (ET) CLE@ORL Cleveland Cavaliers  NOT YET SUBMITTED\n"
            "12/16/2026 07:00 (ET) CLE@ORL Orlando Magic Banchero, Paolo Out Injury/Illness - Right High Ankle Sprain\n"
            "GSW@IND Golden State Warriors Porzingis, Kristaps Out Not With Team\n"
            "GSW@IND Indiana Pacers Haliburton, Tyrese Questionable Injury/Illness - Right Calf Tightness\n"
            "Jackson, Quenton Out Injury/Illness - Left 5th Metatarsal Fracture\n"
            "BKN@TOR Toronto Raptors Jackson-Davis, Trayce Out G League - On Assignment\n"
            "WAS@BOS Boston Celtics White, Derrick Doubtful Rest\n"
        )
        rows = parse_injury_text(fixture)
        self.assertEqual(len(rows), 7)
        by_player = {r["player"]: r for r in rows if r["player"]}
        self.assertEqual(by_player["Banchero, Paolo"]["team"], "ORL")
        self.assertEqual(by_player["Banchero, Paolo"]["status"], "Out")
        self.assertIn("Ankle Sprain", by_player["Banchero, Paolo"]["reason"])
        self.assertEqual(by_player["Porzingis, Kristaps"]["reason"], "Not With Team")
        self.assertEqual(by_player["Jackson-Davis, Trayce"]["team"], "TOR")
        self.assertEqual(by_player["White, Derrick"]["reason"], "Rest")
        carried = by_player["Jackson, Quenton"]
        self.assertTrue(carried["team_inferred"], "a row with no team cell must be marked carried")
        self.assertEqual(rows[0]["status"], "Not Submitted")
        self.assertFalse(any(r["verified"] for r in rows), "machine rows are never verified")

    def test_candle_window_is_clamped_not_rejected(self):
        from engine import kalshi
        start, end = 1_000_000, 1_000_000 + 60 * 60 * 24 * 30   # 30 days of 1-minute candles
        s2, e2 = kalshi.clamp_window(start, end, 1)
        self.assertEqual(e2, end)
        self.assertLessEqual((e2 - s2) // 1, kalshi.MAX_CANDLE_PERIODS)
        short = kalshi.clamp_window(end - 600, end, 1)
        self.assertEqual(short, (end - 600, end), "a legal window must be left alone")

    def test_injury_state_tolerates_a_missing_or_partial_file(self):
        import tempfile
        from unittest import mock
        from engine import cli
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "injuries.json"
            path.write_text(json.dumps({"parse_error": "no pypdf", "note": "legacy shape"}))
            with mock.patch.object(cli, "INJURIES", path):
                state = cli.injury_state()
            self.assertEqual(state["reports"], [])
            self.assertEqual(state["latest_parse"], [])
            self.assertEqual(state["changes"], [])
            path.write_text("{not json")
            with mock.patch.object(cli, "INJURIES", path):
                self.assertEqual(cli.injury_state()["reports"], [])

    def test_injury_links_parsed_from_escaped_and_json_html(self):
        from engine import config, nba
        html = ('<a href="https:\/\/ak-static.cms.nba.com\/referee\/injury\/'
                'Injury-Report_2026-12-16_12_00AM.pdf">x</a>'
                '{"pdf":"https://ak-static.cms.nba.com/referee/injury/'
                'Injury-Report_2026-12-15_05_30PM.pdf"}')
        names = [m.group(0) for m in nba.INJURY_LINK_RE.finditer(html)]
        self.assertEqual(len(names), 2)
        m = nba.INJURY_LINK_RE.finditer(html).__next__()
        url = (f"{config.NBA_INJURY_PDF_HOST}/Injury-Report_{m.group(1)}_"
               f"{m.group(2)}_{m.group(3)}{m.group(4).upper()}.pdf")
        self.assertEqual(url, "https://ak-static.cms.nba.com/referee/injury/"
                               "Injury-Report_2026-12-16_12_00AM.pdf")

    def test_http_retries_a_403_under_a_different_profile(self):
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from engine import http as httpmod

        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                ua = self.headers.get("User-Agent", "")
                seen.append(ua)
                if len(seen) == 1:
                    self.send_response(403)
                    self.end_headers()
                    self.wfile.write(b"denied")
                else:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b'{"ok": true}')

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            resp = httpmod.get(f"http://127.0.0.1:{port}/x", retries=1, timeout=5)
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.attempts, 2)
        self.assertNotEqual(seen[0], seen[1], "second attempt must use a different user agent")

    def test_http_reports_attempts_and_never_raises(self):
        from engine import http
        resp = http.get("https://example.invalid/never", retries=1, timeout=2)
        self.assertEqual(resp.status, 0)
        self.assertIsNotNone(resp.error)
        self.assertGreaterEqual(resp.attempts, 1)


if __name__ == "__main__":
    unittest.main()
