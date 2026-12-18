from datetime import datetime, timedelta, timezone
import unittest

from sports_slate.pipeline.ledger import protocol_digest
from sports_slate.pipeline.research import (
    exact_binomial_upper_tail,
    last_ten_screen,
    no_vig_probability,
    block_bootstrap,
    bonferroni_adjust,
    profit_per_unit,
    robustness_grid,
    walk_forward,
)


def synthetic_rows(count=100, won=True, lookahead=False):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = []
    for index in range(count):
        event = start + timedelta(hours=index * 2)
        available = event if lookahead else event - timedelta(hours=1)
        rows.append({
            "market_id": f"m{index}",
            "available_at": available.isoformat().replace("+00:00", "Z"),
            "event_at": event.isoformat().replace("+00:00", "Z"),
            "settled_at": (event + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "estimator_a": 0.70,
            "estimator_b": 0.72,
            "market_probability": 0.50,
            "american_odds": -110,
            "outcome": int(won),
        })
    return rows


class ResearchTests(unittest.TestCase):
    def test_no_vig_and_profit_math(self):
        self.assertAlmostEqual(no_vig_probability(-110, -110), 0.5)
        self.assertAlmostEqual(profit_per_unit(-110, True), 100 / 110)
        self.assertEqual(profit_per_unit(200, True), 2.0)
        self.assertEqual(profit_per_unit(-110, False, 0.01), -1.01)
        with self.assertRaises(ValueError):
            profit_per_unit(0, True)

    def test_last_ten_is_screen_only_with_family_control(self):
        screen = last_ten_screen({"cleared_last_10": 9, "sample_size": 10}, family_size=10)
        self.assertTrue(screen["screen_eligible"])
        self.assertFalse(screen["validated_pick"])
        self.assertFalse(screen["passes_luck_screen"])
        self.assertAlmostEqual(screen["raw_binomial_p"], 11 / 1024)
        self.assertAlmostEqual(screen["bonferroni_p"], 110 / 1024)
        ten = last_ten_screen({"cleared_last_10": 10, "sample_size": 10}, family_size=10)
        self.assertTrue(ten["passes_luck_screen"])
        self.assertFalse(ten["validated_pick"])
        self.assertEqual(exact_binomial_upper_tail(10, 10, 0.5), 1 / 1024)

    def test_bonferroni_and_deterministic_bootstrap(self):
        self.assertEqual(bonferroni_adjust([0.01, 0.02, 0.5]), [0.03, 0.06, 1.0])
        first = block_bootstrap([0.1] * 20, iterations=999, seed=7)
        second = block_bootstrap([0.1] * 20, iterations=999, seed=7)
        self.assertEqual(first, second)
        self.assertGreater(first["lower_95"], 0)
        self.assertEqual(first["one_sided_p"], 1 / 1000)

    def test_forward_evaluation_promotes_only_synthetic_persistent_edge(self):
        strategy = {
            "strategy_id": "SYNTHETIC_TEST",
            "min_edge": 0.03,
            "max_disagreement": 0.03,
            "fee_per_unit": 0.0,
            "family_size": 1,
        }
        result = walk_forward(synthetic_rows(), strategy, fold_count=5, min_train_rows=20, bootstrap_iterations=999)
        self.assertEqual(result["status"], "evaluated")
        self.assertEqual(result["bets"], 80)
        self.assertEqual(len(result["folds"]), 5)
        self.assertTrue(all(fold["train_rows_eligible"] >= 20 for fold in result["folds"]))
        self.assertTrue(result["promotion_eligible"])
        self.assertEqual(result["protocol_hash"], protocol_digest(strategy))
        losing = walk_forward(synthetic_rows(won=False), strategy, fold_count=5, min_train_rows=20, bootstrap_iterations=999)
        self.assertFalse(losing["promotion_eligible"])

    def test_lookahead_rows_are_rejected(self):
        strategy = {"strategy_id": "SYNTHETIC_TEST", "family_size": 1}
        result = walk_forward(synthetic_rows(lookahead=True), strategy, min_train_rows=20, bootstrap_iterations=999)
        self.assertEqual(result["status"], "insufficient_data")
        self.assertEqual(result["rejected_rows"], 100)
        self.assertFalse(result["promotion_eligible"])

    def test_robustness_never_invents_p_values(self):
        variants = robustness_grid({"strategy_id": "SYNTHETIC_TEST"}, [], fold_count=3)
        self.assertEqual(len(variants), 9)
        self.assertTrue(all(variant["raw_p"] is None for variant in variants))
        self.assertTrue(all(variant["bonferroni_p"] is None for variant in variants))
        self.assertTrue(all(not variant["selection_allowed"] for variant in variants))


if __name__ == "__main__":
    unittest.main()
