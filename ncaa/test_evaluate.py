import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("ncaa_evaluate", Path(__file__).with_name("evaluate.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def sample(i=0, **overrides):
    d = {
        "strategy_id": "TEST", "competition": "NCAA_MBB_D1", "event_id": f"event-{i}",
        "game_date": f"2026-12-{(i % 20) + 1:02d}",
        "forecast_at_utc": "2026-12-01T10:00:00Z", "settled_at_utc": "2026-12-01T14:00:00Z",
        "source_url": "https://official.example/result", "model_probability": 0.6,
        "market_probability": 0.5, "offered_decimal_odds": 2.0, "fee_per_unit": 0.01, "outcome": i % 2,
    }
    d.update(overrides)
    return d


class EvaluationTests(unittest.TestCase):
    def test_small_fixture_returns_insufficient_not_profit_claim(self):
        result = module.evaluate([sample(i) for i in range(12)], min_clusters=10, min_selections=20, bootstrap_reps=100)
        self.assertEqual(result["status"], "INSUFFICIENT_EVIDENCE")
        self.assertFalse(result["profit_gate_pass"])
        self.assertEqual(result["selected_selections"], 12)

    def test_calibration_metrics_match_market_on_equal_probabilities(self):
        result = module.evaluate([sample(i, model_probability=0.5, market_probability=0.5) for i in range(10)], min_clusters=20, min_selections=2, bootstrap_reps=100)
        self.assertAlmostEqual(result["model_brier"], result["market_brier"])
        self.assertAlmostEqual(result["model_log_loss"], result["market_log_loss"])

    def test_rejects_missing_sources(self):
        d = sample(); d.pop("source_url")
        with self.assertRaisesRegex(ValueError, "missing fields"):
            module.evaluate([d])

    def test_rejects_naive_timestamp(self):
        with self.assertRaisesRegex(ValueError, "timezone"):
            module.evaluate([sample(forecast_at_utc="2026-12-01T10:00:00")])

    def test_rejects_future_settlement_relative_to_forecast(self):
        with self.assertRaisesRegex(ValueError, "settlement must occur after forecast"):
            module.evaluate([sample(settled_at_utc="2026-12-01T09:00:00Z")])

    def test_rejects_invalid_probability(self):
        with self.assertRaisesRegex(ValueError, "probability"):
            module.evaluate([sample(model_probability=1.1)])

    def test_empty_dataset_rejected(self):
        with self.assertRaisesRegex(ValueError, "non-empty"):
            module.evaluate([])

    def test_cluster_bootstrap_is_deterministic(self):
        rows = [sample(i) for i in range(20)]
        a = module.evaluate(rows, min_clusters=30, min_selections=5, bootstrap_reps=100, seed=7)
        b = module.evaluate(rows, min_clusters=30, min_selections=5, bootstrap_reps=100, seed=7)
        self.assertEqual(a["cluster_bootstrap_95pct_roi_interval"], b["cluster_bootstrap_95pct_roi_interval"])


if __name__ == "__main__":
    unittest.main()
