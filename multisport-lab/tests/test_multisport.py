"""Stdlib unittest suite for Zencoryx2 multisport/ quantitative primitives & fail-closed gates."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

MS_ROOT = Path(__file__).resolve().parent.parent
if str(MS_ROOT) not in sys.path:
    sys.path.insert(0, str(MS_ROOT))

from src.math_core import (
    american_to_decimal,
    american_to_implied_prob,
    beta_binomial_shrink,
    build_ledger_chain,
    calibrate_elo_hca,
    correlated_parlay_prob,
    devig_additive,
    devig_multiplicative,
    devig_power,
    dual_estimator_report,
    elo_win_prob,
    evaluate_8_gates,
    haversine_miles,
    kalshi_taker_fee_dollars,
    luck_zscore,
    net_edge_after_fee,
    possessions_ppp_win_prob,
    redistribute_minutes,
    verify_ledger_chain,
    wilson_ci,
)
from src.draftkings_edge import build_props_report, evaluate_prop_candidate
from src.parlay_9of10 import build_parlay_report
from src.ncaab_origination import build_ncaab_and_ledger_report
from scripts.validate_site import validate as validate_site


class TestOddsAndDevig(unittest.TestCase):
    def test_american_conversions(self):
        self.assertAlmostEqual(american_to_decimal(-110), 1.9090909, places=5)
        self.assertAlmostEqual(american_to_decimal(150), 2.5, places=5)
        self.assertAlmostEqual(american_to_implied_prob(-200), 2 / 3, places=5)
        with self.assertRaises(ValueError):
            american_to_decimal(0)

    def test_devig_methods_sum_to_one(self):
        probs = [american_to_implied_prob(-135), american_to_implied_prob(110)]
        for fn in (devig_multiplicative, devig_additive, devig_power):
            dv = fn(probs)
            self.assertAlmostEqual(sum(dv), 1.0, places=7)
            self.assertGreater(dv[0], dv[1])

    def test_kalshi_fee_symmetry_and_net_edge(self):
        self.assertEqual(kalshi_taker_fee_dollars(0.50, 1), 0.02)
        self.assertEqual(kalshi_taker_fee_dollars(0.30, 1), kalshi_taker_fee_dollars(0.70, 1))
        ne = net_edge_after_fee(0.60, 0.50)
        self.assertFalse(ne["fee_verified"])
        self.assertAlmostEqual(ne["gross_edge"], 0.10, places=5)
        self.assertLess(ne["net_edge"], ne["gross_edge"])


class TestShrinkageAndParlays(unittest.TestCase):
    def test_wilson_and_beta_binomial_shrink_9_of_10(self):
        lo, hi = wilson_ci(9, 10)
        self.assertLess(lo, 0.65)
        self.assertGreater(hi, 0.97)
        sh = beta_binomial_shrink(9, 10, prior_mean=0.55, prior_strength=10.0)
        self.assertAlmostEqual(sh["raw_rate"], 0.90, places=6)
        self.assertAlmostEqual(sh["shrunk_prob"], 0.725, places=6)

    def test_positive_correlation_increases_parlay_prob(self):
        indep = correlated_parlay_prob([0.7, 0.7, 0.7], rho=0.0)
        corr = correlated_parlay_prob([0.7, 0.7, 0.7], rho=0.35)
        self.assertAlmostEqual(indep["naive_independent_prob"], 0.343, places=4)
        self.assertAlmostEqual(indep["correlated_prob"], 0.343, places=4)
        self.assertGreater(corr["correlated_prob"], indep["naive_independent_prob"])
        self.assertEqual(corr["naive_independent_prob"], indep["naive_independent_prob"])


class TestEstimatorsAndLedger(unittest.TestCase):
    def test_elo_hca_calibration(self):
        hca = calibrate_elo_hca(0.60)
        self.assertAlmostEqual(elo_win_prob(1500, 1500, hca), 0.60, places=5)

    def test_dual_estimator_disagreement_headline(self):
        eff = possessions_ppp_win_prob(118, 110, 112, 115, league_avg_rtg=114.0, pace=100.0)
        rep = dual_estimator_report(0.72, eff["home_win_prob"])
        self.assertAlmostEqual(rep["disagreement_headline"], abs(0.72 - eff["home_win_prob"]), places=6)

    def test_luck_zscore_and_travel(self):
        lk = luck_zscore(18, 2, 110, 108)
        self.assertFalse(lk["pass_noise_band"])
        # NYC to LA ~2450 miles
        miles = haversine_miles(40.7128, -74.0060, 34.0522, -118.2437)
        self.assertGreater(miles, 2400)
        self.assertLess(miles, 2500)

    def test_minutes_redistribution_conserves_total(self):
        rot = {f"P{i}": 24.0 for i in range(10)}
        out = redistribute_minutes(rot, ["P9"], team_total_minutes=240.0, top_n=8)
        self.assertNotIn("P9", out)
        self.assertAlmostEqual(sum(out.values()), 240.0, places=2)

    def test_ledger_tamper_detection(self):
        chain = build_ledger_chain([{"a": 1}, {"b": 2}])
        ok, err = verify_ledger_chain(chain)
        self.assertTrue(ok)
        self.assertIsNone(err)
        chain[0]["payload"]["a"] = 999
        ok2, err2 = verify_ledger_chain(chain)
        self.assertFalse(ok2)
        self.assertIsNotNone(err2)


class TestFailClosedGatesAndSite(unittest.TestCase):
    def test_8_gates_fail_closed(self):
        res = evaluate_8_gates({"prereg_hash": "abc", "n_settled": 20, "net_pnl_dollars": 10.0, "fees_verified": False})
        self.assertFalse(res["unlocked_for_bet"])
        self.assertLess(res["n_passed"], 8)

    def test_props_and_parlays_fail_closed(self):
        pr = build_props_report()
        self.assertEqual(pr["bet_eligible_props"], 0)
        self.assertFalse(pr["live_draftkings_connected"])
        cand = evaluate_prop_candidate(9, 10, -135, 110, 0.58)
        self.assertIn("decision", cand)

        pl = build_parlay_report(MS_ROOT.parent)
        self.assertEqual(pl["live_parlays_published"], 0)

    def test_ncaab_ledger_and_site_validation(self):
        nc = build_ncaab_and_ledger_report(MS_ROOT.parent)
        self.assertFalse(nc["bet_unlocked"])
        self.assertTrue(nc["ledger"]["chain_verified"])
        errs = validate_site()
        self.assertEqual(errs, [], msg=f"Site validation errors: {errs}")


if __name__ == "__main__":
    unittest.main()
