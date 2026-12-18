import unittest

from sports_slate.pipeline.gates import annotate_price_moves, validate_pick_candidate
from sports_slate.pipeline.ledger import protocol_digest
from sports_slate.pipeline.research import walk_forward
from test_research import synthetic_rows

TIME = "2026-12-18T23:00:00Z"


def protocol():
    value = {
        "strategy_id": "SYNTHETIC_TEST",
        "min_edge": 0.03,
        "max_disagreement": 0.03,
        "fee_per_unit": 0.0,
        "family_size": 1,
        "max_price_age_seconds": 300,
        "min_seconds_before_event": 300,
        "max_estimator_disagreement": 0.03,
        "min_edge_after_costs": 0.03,
        "max_availability_age_seconds": 21600,
        "alpha": 0.05,
        "protocol_sha256": None,
    }
    value["protocol_sha256"] = protocol_digest(value)
    return value


def candidate(proto):
    return {
        "observed_at": "2026-12-18T22:59:00Z",
        "event_start_at": "2026-12-19T00:00:00Z",
        "price_complete": True,
        "verification": "price_observed",
        "line": 25.5,
        "american_odds": -110,
        "opposite_american_odds": -110,
        "estimator_a": 0.70,
        "estimator_b": 0.72,
        "estimator_a_source": "model-a",
        "estimator_b_source": "model-b",
        "estimator_a_trained_before": "2026-12-18T00:00:00Z",
        "estimator_b_trained_before": "2026-12-18T00:00:00Z",
        "availability_status": "verified_available",
        "availability_source_url": "https://official.nba.com/nba-injury-report/",
        "availability_observed_at": "2026-12-18T22:00:00Z",
        "strategy_id": proto["strategy_id"],
        "protocol_hash": proto["protocol_sha256"],
    }


class GateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proto = protocol()
        cls.evidence = walk_forward(synthetic_rows(), cls.proto, fold_count=5, min_train_rows=20, bootstrap_iterations=999)
        assert cls.evidence["promotion_eligible"]
        # Synthetic fixture only: represents a completed review for gate testing.
        cls.evidence["robustness_review"] = {"status": "passed", "fixture": True}

    def test_complete_synthetic_candidate_passes_only_with_all_evidence(self):
        result = validate_pick_candidate(candidate(self.proto), TIME, self.proto, self.evidence)
        self.assertEqual(result["failures"], [])
        self.assertTrue(result["validated_pick"])
        self.assertFalse(result["projection_only"])
        self.assertAlmostEqual(result["market_probability_no_vig"], 0.5)
        self.assertAlmostEqual(result["conservative_estimate"], 0.70)

    def test_missing_values_fail_closed(self):
        row = candidate(self.proto)
        row["event_start_at"] = None
        row["availability_status"] = None
        row["estimator_a_source"] = row["estimator_b_source"]
        result = validate_pick_candidate(row, TIME, self.proto, self.evidence)
        self.assertFalse(result["validated_pick"])
        self.assertTrue(result["projection_only"])
        self.assertTrue(any("event_start_at" in failure for failure in result["failures"]))
        self.assertTrue(any("availability" in failure for failure in result["failures"]))
        self.assertTrue(any("independent" in failure for failure in result["failures"]))

    def test_stale_price_and_wrong_protocol_fail(self):
        row = candidate(self.proto)
        row["observed_at"] = "2026-12-18T20:00:00Z"
        row["protocol_hash"] = "0" * 64
        result = validate_pick_candidate(row, TIME, self.proto, self.evidence)
        self.assertFalse(result["validated_pick"])
        self.assertTrue(any("stale" in failure for failure in result["failures"]))
        self.assertTrue(any("protocol hash" in failure for failure in result["failures"]))

    def test_move_annotation_threshold_and_unverified_cause(self):
        ticks = [
            {"market_id": "a", "yes_price": 0.50, "observed_at": "2026-12-18T00:00:00Z", "source_url": "https://example.com/a"},
            {"market_id": "b", "yes_price": 0.20, "observed_at": "2026-12-18T00:00:30Z"},
            {"market_id": "a", "yes_price": 0.60, "observed_at": "2026-12-18T00:01:00Z", "source_url": "https://example.com/b"},
            {"market_id": "b", "yes_price": 0.29, "observed_at": "2026-12-18T00:01:30Z"},
        ]
        moves = annotate_price_moves(ticks)
        self.assertEqual(len(moves), 1)
        self.assertEqual(moves[0]["market_id"], "a")
        self.assertAlmostEqual(moves[0]["change"], 0.1)
        self.assertIsNone(moves[0]["cause"])
        self.assertFalse(moves[0]["cause_verified"])


if __name__ == "__main__":
    unittest.main()
