"""Engine tests on SYNTHETIC fixtures (seeded). These verify the machinery only;
they are NOT evidence any strategy is profitable."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from src import models, market, features
from src.ledger import Ledger, freeze_preregistration, verify_preregistration, GENESIS
from src.paper import PaperBook
from src.backtest import evaluate, holm_correct
from src.validate import gates
from src import nba_data
import tempfile

class TestMarket(unittest.TestCase):
    def test_kalshi_fee(self):
        # 100 contracts @0.50, M=1 -> 0.07*100*0.25 = 1.75 (centi-cent rounding: cost 50.00 + 1.75 exact)
        self.assertAlmostEqual(market.kalshi_taker_fee(100, 0.50), 1.75, places=4)
        self.assertEqual(market.kalshi_taker_fee(0, 0.5), 0.0)
    def test_copula_bounds_and_rho_effect(self):
        p = market.copula_joint(0.6, 0.6, 0.0)
        self.assertAlmostEqual(p, 0.36, places=2)
        self.assertGreater(market.copula_joint(0.6, 0.6, 0.5), p)
        priced = market.price_parlay([{"name":"a","prob":0.6},{"name":"b","prob":0.6}], 0.4)
        self.assertIn("naive_product", priced); self.assertIn("rho_adjusted", priced)
    def test_measure_rho_needs_sample(self):
        self.assertIsNone(market.measure_rho([{"a":1,"b":1}])["rho"])
    def test_blend_weight(self):
        out = market.fit_market_blend_weight([0.9]*40, [0.5]*40, [1]*40)
        self.assertEqual(out["weight_model"], 1.0)

class TestModels(unittest.TestCase):
    def test_hc_insufficient(self):
        self.assertIsNone(models.pinned_home_court([], 12.0)["home_edge_pts"])
    def test_hc_pinned_from_data(self):
        finals = [{"home_pts":110,"away_pts":100}]*70 + [{"home_pts":100,"away_pts":110}]*30
        hc = models.pinned_home_court(finals, models.margin_sd(finals))
        self.assertAlmostEqual(hc["home_win_rate"], 0.7, places=3)
        self.assertGreater(hc["home_edge_pts"], 0)
    def test_estimators_missing_data(self):
        self.assertIsNone(models.estimator_a({}, {}, 3.0, 12.0))
        self.assertIsNone(models.expected_total({}, {}))
    def test_luck_z(self):
        recs = [{"team":"X","win":1,"pregame_win_prob":0.5} for _ in range(40)]
        self.assertTrue(models.luck_zscores(recs)["X"]["outside_noise_band"])
    def test_minutes_redistribution(self):
        out = models.minutes_redistribution({"A":0.4,"B":0.3,"C":0.3}, ["A"])
        self.assertAlmostEqual(sum(out["remaining_shares"].values()), 1.0, places=3)
        self.assertAlmostEqual(out["freed_share"], 0.4)

class TestFeatures(unittest.TestCase):
    def test_rest_b2b(self):
        games = [{"date":"2026-12-15","home":"BOS","away":"NYK"},{"date":"2026-12-16","home":"NYK","away":"BOS"}]
        r = features.rest_features(games, "BOS", "2026-12-16")
        self.assertEqual(r["rest_days"], 0); self.assertTrue(r["back_to_back"])
    def test_travel(self):
        self.assertGreater(features.travel_miles("BOS","LAL"), 2000)
        self.assertEqual(features.travel_miles("BOS","BOS"), 0.0)

class TestLedger(unittest.TestCase):
    def test_chain_and_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"ledger.json"; L = Ledger(p)
            e = L.publish_pick({"type":"pick","game_id":"1","tip_time":"2026-12-16T19:00:00Z","selection":"BOS"})
            self.assertTrue(Ledger(p).verify()["ok"])
            data = Ledger(p); data.entries[0]["record"]["selection"] = "NYK"
            from src.util import write_json; write_json(p, data.entries)
            self.assertFalse(Ledger(p).verify()["ok"])
    def test_prereg_freeze(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"f.json"
            freeze_preregistration({"strategy_id":"Sx","signal":"x"}, p)
            self.assertTrue(verify_preregistration(p)["ok"])

class TestPaperAndGates(unittest.TestCase):
    def test_paper_trade_and_settle(self):
        book = PaperBook(1000)
        r = book.maybe_trade({"strategy_id":"S1","category":"single","model_prob":0.8},
                             {"ticker":"T","price":0.5,"depth_contracts":1000})
        self.assertTrue(r["traded"])
        book.settle(r["trade"], True)
        self.assertGreater(book.summary()["settled"], 0)
    def test_no_edge_no_trade(self):
        book = PaperBook(1000)
        r = book.maybe_trade({"strategy_id":"S1","category":"single","model_prob":0.5},
                             {"ticker":"T","price":0.5,"depth_contracts":1000})
        self.assertFalse(r["traded"])
    def test_gates_locked_without_data(self):
        g = gates([], 0, {}, False, None)
        self.assertEqual(g["surface"], "LOCKED")
        luck = next(row for row in g["gates"] if row["gate"] == "luck_band")
        self.assertFalse(luck["pass"])
        self.assertIn("unavailable", luck["detail"])

    def test_luck_gate_requires_finite_per_team_z_scores(self):
        empty = next(row for row in gates([], 0, {}, False, None)["gates"] if row["gate"] == "luck_band")
        nonfinite = next(row for row in gates([], 0, {"BOS": {"z": None}}, False, None)["gates"] if row["gate"] == "luck_band")
        outside = next(row for row in gates([], 0, {"BOS": {"z": 2.1, "outside_noise_band": False}}, False, None)["gates"] if row["gate"] == "luck_band")
        inside = next(row for row in gates([], 0, {"BOS": {"z": 0.4, "outside_noise_band": True}}, False, None)["gates"] if row["gate"] == "luck_band")
        self.assertFalse(empty["pass"])
        self.assertFalse(nonfinite["pass"])
        self.assertFalse(outside["pass"])
        self.assertTrue(inside["pass"])
        self.assertIn("outside", outside["detail"])

class TestBacktestAndParsing(unittest.TestCase):
    def test_evaluate_synthetic(self):
        recs = [{"model_prob":0.7,"market_prob":0.6,"outcome":1,"market_price":0.6,"won":True,"contracts":10} for _ in range(40)]
        rep = evaluate(recs)
        self.assertEqual(rep["n"], 40); self.assertGreater(rep["net_pnl"], 0)
    def test_holm(self):
        adj = holm_correct([0.01, 0.5]); self.assertLessEqual(adj[0], 0.02)
    def test_pair_games(self):
        rows = [{"GAME_ID":"1","GAME_DATE":"2026-12-15","MATCHUP":"BOS vs. NYK","TEAM_ABBREVIATION":"BOS","PTS":110,"PLUS_MINUS":10},
                {"GAME_ID":"1","GAME_DATE":"2026-12-15","MATCHUP":"BOS @ NYK","TEAM_ABBREVIATION":"NYK","PTS":100,"PLUS_MINUS":-10}]
        paired = nba_data.pair_games(rows)
        self.assertEqual(paired[0]["home"], "BOS"); self.assertEqual(paired[0]["status"], "final")

if __name__ == "__main__":
    unittest.main()


class TestProvenanceGateFailClosed(unittest.TestCase):
    def test_empty_manifest_cannot_pass_provenance(self):
        report = gates([], 0, {}, False, None)
        row = next(r for r in report["gates"] if r["gate"] == "provenance")
        self.assertFalse(row["pass"])
        self.assertIn("cannot verify provenance", row["detail"])

    def test_complete_snapshot_passes_provenance(self):
        snap = {"ok": True, "source_url": "https://www.nba.com/schedule", "retrieved_at": "2026-12-16T16:00:00+00:00"}
        report = gates([snap], 0, {}, False, None)
        row = next(r for r in report["gates"] if r["gate"] == "provenance")
        self.assertTrue(row["pass"])
