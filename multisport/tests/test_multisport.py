"""Offline unit tests for the multisport engine (stdlib only)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import hypothesis, paper, props, time_price
from engine.series_registry import registry_rows, verified_series


class TestRegistry(unittest.TestCase):
    def test_nba_verified(self):
        self.assertIn("KXNBAGAME", verified_series())
        self.assertIn("KXNBAPTS", verified_series())

    def test_nfl_unverified(self):
        rows = {r["series"]: r for r in registry_rows()}
        self.assertEqual(rows["KXNFLGAME"]["status"], "UNVERIFIED")

    def test_ncaa_unverified(self):
        rows = {r["series"]: r for r in registry_rows()}
        self.assertEqual(rows["KXNCAAB"]["status"], "UNVERIFIED")
        self.assertEqual(rows["KXNCAAW"]["status"], "UNVERIFIED")

    def test_every_row_has_source(self):
        for r in registry_rows():
            self.assertTrue(r["source_url"].startswith("https://"))
            self.assertTrue(r["evidence"])


class TestTimePrice(unittest.TestCase):
    def test_sharp_moves(self):
        pts = [(1000, 0.50), (1060, 0.62), (1120, 0.61)]
        moves = time_price.sharp_moves(pts)
        self.assertEqual(len(moves), 1)
        self.assertAlmostEqual(moves[0]["delta"], 0.12)

    def test_no_move_below_threshold(self):
        pts = [(1000, 0.50), (1060, 0.55)]
        self.assertEqual(time_price.sharp_moves(pts), [])

    def test_autocorr_none_when_short(self):
        self.assertIsNone(time_price.lag1_autocorr([0.5, 0.51]))

    def test_volatility_buckets_empty(self):
        rows = time_price.volatility_by_bucket({}, {})
        self.assertTrue(all(r["n"] == 0 for r in rows))

    def test_liquidity_buckets(self):
        markets = [{"mid": 0.5, "yes_bid": 0.49, "yes_ask": 0.51, "yes_ask_size": 100.0}]
        rows = time_price.liquidity_vs_price(markets)
        band = [r for r in rows if r["price_band"] == "0.5-0.7"][0]
        self.assertEqual(band["n"], 1)
        self.assertAlmostEqual(band["mean_spread"], 0.02)


class TestProps(unittest.TestCase):
    def test_screen_9_of_10(self):
        rows = []
        for i in range(10):
            rows.append({"player": "Test Player", "team": "TST", "date_et": f"2026-12-{i+1:02d}",
                         "min": "30", "pts": "20" if i < 9 else "5", "reb": "5", "ast": "5", "box_url": "https://www.nba.com/game/x/box-score"})
        out = props.screen(rows)
        pts = [r for r in out if r["stat"] == "PTS"][0]
        self.assertEqual(pts["clears"], 9)
        self.assertEqual(pts["line"], 20.0)

    def test_screen_requires_10_games(self):
        rows = [{"player": "Short", "team": "TST", "date_et": "2026-12-01", "min": "30", "pts": "20", "reb": "5", "ast": "5", "box_url": ""} for _ in range(5)]
        self.assertEqual(props.screen(rows), [])

    def test_parlay_naive(self):
        legs = [{"hit_rate": 0.9}, {"hit_rate": 0.9}]
        p = props.parlay_price(legs, None)
        self.assertAlmostEqual(p["naive"], 0.81)
        self.assertIsNone(p["rho_adjusted"])

    def test_parlay_rho_adjusted(self):
        legs = [{"hit_rate": 0.9}, {"hit_rate": 0.9}]
        p = props.parlay_price(legs, 0.25)
        self.assertIsNotNone(p["rho_adjusted"])
        self.assertGreater(p["rho_adjusted"], p["naive"])  # positive rho lifts joint prob


class TestHypothesis(unittest.TestCase):
    def test_freeze_stable(self):
        h = hypothesis.HYPOTHESES[0]
        self.assertEqual(hypothesis.freeze(h), hypothesis.freeze(h))
        self.assertEqual(len(hypothesis.freeze(h)), 64)

    def test_critique_blocks_small_n(self):
        c = hypothesis.critique("H-TP-01", [0.1] * 5, 5)
        self.assertFalse(c["publishable"])
        self.assertFalse(c["gates"]["sample_size"]["pass"])

    def test_critique_luck_band(self):
        c = hypothesis.critique("H-TP-01", [0.1] * 40, 5, luck_outside_band=True)
        self.assertFalse(c["publishable"])

    def test_bh_correction(self):
        # One tiny p-value survives; one large does not.
        surv = hypothesis.benjamini_hochberg([0.001, 0.9], 0.05)
        self.assertTrue(surv[0])
        self.assertFalse(surv[1])


class TestPaper(unittest.TestCase):
    def test_fee(self):
        fee = paper.taker_fee(0.5, 10)
        self.assertGreater(fee, 0)
        self.assertLess(fee, 0.2)

    def test_fill_caps(self):
        fill = paper.paper_fill("TICK", "yes", 0.9, 100, "H-TP-01", {})
        self.assertLessEqual(fill["contracts"], 10)
        self.assertLessEqual(fill["notional"], 10.0 + 1e-9)

    def test_ledger_chain(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            led = paper.PaperLedger(Path(td) / "ledger.jsonl")
            led.append({"kind": "fill", "ticker": "A"})
            led.append({"kind": "fill", "ticker": "B"})
            v = led.verify()
            self.assertTrue(v["ok"])
            self.assertEqual(v["entries"], 2)

    def test_settle(self):
        fill = paper.paper_fill("TICK", "yes", 0.5, 10, "H-TP-01", {})
        s = paper.settle(fill, "yes")
        self.assertGreater(s["pnl"], 0)


if __name__ == "__main__":
    unittest.main()
