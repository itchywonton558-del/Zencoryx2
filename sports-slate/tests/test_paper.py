from pathlib import Path
import tempfile
import unittest

from sports_slate.pipeline.gates import validate_pick_candidate
from sports_slate.pipeline.ledger import verify_chain
from sports_slate.pipeline.paper import reconcile_simulated_fill, settle_simulated_position, simulate_paper_fill
from sports_slate.pipeline.research import walk_forward
from test_gates import candidate, protocol, TIME
from test_research import synthetic_rows


class PaperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.ledger = Path(self.temp.name) / "ledger.jsonl"
        self.proto = protocol()
        self.proto["max_book_age_seconds"] = 60
        self.proto["min_execution_edge"] = 0.03
        # Recompute after adding paper fields so candidate/evidence hashes agree.
        from sports_slate.pipeline.ledger import protocol_digest
        self.proto["protocol_sha256"] = protocol_digest(self.proto)
        self.evidence = walk_forward(synthetic_rows(), self.proto, fold_count=5, min_train_rows=20, bootstrap_iterations=999)
        self.evidence["robustness_review"] = {"status": "passed", "fixture": True}
        self.candidate = candidate(self.proto)
        self.candidate.update({
            "execution_market_id": "KXTEST-1", "execution_side": "YES", "execution_probability": 0.70,
            "execution_mapping_verified": True, "execution_review_url": "https://example.com/review",
            "limit_price": 0.65, "max_units": 5,
        })
        self.book = {
            "market_id": "KXTEST-1", "observed_at": "2026-12-18T22:59:30Z",
            "bid": 0.60, "ask": 0.62, "bid_depth": 10, "ask_depth": 3,
            "fee_per_unit": 0.01, "source_url": "https://example.com/book",
        }

    def tearDown(self):
        self.temp.cleanup()

    def simulate(self):
        return simulate_paper_fill(
            self.candidate, self.book, TIME, self.proto, self.evidence, self.ledger,
            units=5, sealed_at="2026-12-18T22:59:45Z", fill_at="2026-12-18T22:59:50Z",
        )

    def test_pre_tip_precedes_partial_paper_fill(self):
        result = self.simulate()
        self.assertEqual(result["status"], "partial_simulated_fill")
        self.assertTrue(result["simulated"])
        self.assertEqual(result["fill"]["fill_units"], 3)
        self.assertEqual(result["fill"]["fill_price"], 0.62)
        self.assertIsNone(result["fill"]["actual_order_id"])
        state = verify_chain(self.ledger)
        self.assertTrue(state["valid"])
        self.assertEqual(state["entries"], 3)  # genesis + pre-tip + simulated fill

    def test_reconciliation_and_verified_settlement(self):
        result = self.simulate()
        report = dict(result["fill"], fees=result["fill"]["estimated_fees"])
        reconciliation = reconcile_simulated_fill(result, report)
        self.assertEqual(reconciliation["status"], "matched_simulated")
        self.assertIsNone(reconciliation["actual_performance"])
        pending = settle_simulated_position(result, {"resolution_verified": False}, self.ledger)
        self.assertEqual(pending["status"], "pending")
        resolution = {
            "game_settlement_eligible": True, "resolution_verified": True, "outcome": "YES",
            "source_url": "https://example.com/resolution", "official_review_url": "https://example.com/final",
        }
        settled = settle_simulated_position(result, resolution, self.ledger, "2026-12-18T23:30:00Z")
        self.assertEqual(settled["status"], "settled_simulated")
        self.assertIsNone(settled["actual_performance"])
        self.assertAlmostEqual(settled["simulated_profit_units"], 3 * 0.38 - 0.03)
        self.assertTrue(verify_chain(self.ledger)["valid"])

    def test_unvalidated_candidate_never_seals_or_fills(self):
        self.candidate["availability_status"] = None
        result = self.simulate()
        self.assertEqual(result["status"], "rejected")
        self.assertFalse(self.ledger.exists())

    def test_stale_or_unmapped_book_is_rejected(self):
        self.book["observed_at"] = "2026-12-18T20:00:00Z"
        self.assertEqual(self.simulate()["reason"], "stale_or_future_book")
        self.book["observed_at"] = "2026-12-18T22:59:30Z"
        self.book["market_id"] = "OTHER"
        self.assertEqual(self.simulate()["reason"], "execution market mapping mismatch")
        self.assertFalse(self.ledger.exists())


if __name__ == "__main__":
    unittest.main()
