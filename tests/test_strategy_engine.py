import json
import sys
import tempfile
from datetime import datetime, timedelta
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research"))
import strategy_engine as engine


SPEC = {
    "strategy_id": "synthetic-example-v1",
    "signal": "synthetic-only test signal",
    "thresholds": {"min_yes_edge": 0.05},
    "universe": ["SYNTH-YES"],
    "settlement_rule": "Synthetic test label only; not an exchange settlement rule.",
    "decision_time": "2026-01-01T00:00:00Z",
    "registered_at_utc": "2025-12-31T23:59:00Z",
    "holdout_start_utc": "2026-01-03T00:00:00Z",
    "max_contracts_per_event": 1,
    "max_quote_age_seconds": 3600,
}


def row(event_id, decided, outcome, p=0.8, ask=60):
    decision = datetime.fromisoformat(decided.replace("Z", "+00:00"))
    quote_time = (decision - timedelta(minutes=5)).isoformat().replace("+00:00", "Z")
    retrieved_time = (decision - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
    return {
        "event_id": event_id,
        "contract_ticker": "SYNTH-YES",
        "strategy_id": "synthetic-example-v1",
        "decided_at_utc": decided,
        "market_quote_at_utc": quote_time,
        "market_source_retrieved_at_utc": retrieved_time,
        "market_source_url": "https://demo-api.kalshi.co/trade-api/v2/markets/SYNTH-YES",
        "settled_at_utc": "2026-01-04T00:00:00Z",
        "outcome_verified_at_utc": "2026-01-04T00:05:00Z",
        "outcome_source_url": "https://www.nba.com/stats",
        "market_yes_ask_cents": ask,
        "model_yes_probability": p,
        "outcome": outcome,
    }


class StrategyEngineTests(unittest.TestCase):
    def test_holdout_only_simulation_and_scores(self):
        rows = [
            row("train", "2026-01-02T12:00:00Z", "no"),
            row("holdout-win", "2026-01-03T12:00:00Z", "yes"),
            row("holdout-loss", "2026-01-03T13:00:00Z", "no", p=0.9, ask=80),
        ]
        result = engine.evaluate(SPEC, rows, fee_cents_per_contract=2)
        self.assertEqual(result["observations_total"], 3)
        self.assertEqual(result["observations_holdout"], 2)
        self.assertEqual(result["paper_simulation"]["trade_count"], 2)
        # First net +38 cents (100 - 60 - 2); second net -82 cents.
        self.assertEqual(result["paper_simulation"]["net_pnl_cents"], -44)
        self.assertAlmostEqual(result["holdout_model_scores"]["brier"], 0.425)
        self.assertEqual(result["status"], "research_only_no_live_execution")
        self.assertEqual(result["publication_gate"]["status"], "blocked")

    def test_rejects_lookahead_settlement_and_duplicate_rows(self):
        future_label = row("future", "2026-01-03T12:00:00Z", "yes")
        future_label["settled_at_utc"] = "2026-01-03T11:00:00Z"
        with self.assertRaisesRegex(engine.DataError, "settlement must occur after decision"):
            engine.validate_rows([future_label], SPEC)
        duplicate = row("same", "2026-01-03T12:00:00Z", "yes")
        with self.assertRaisesRegex(engine.DataError, "duplicate"):
            engine.validate_rows([duplicate, duplicate], SPEC)

    def test_rejects_stale_quote_and_nonofficial_source_hosts(self):
        observation = row("stale", "2026-01-03T12:00:00Z", "yes")
        observation["market_quote_at_utc"] = "2026-01-03T10:00:00Z"
        observation["market_source_retrieved_at_utc"] = "2026-01-03T10:05:00Z"
        with self.assertRaisesRegex(engine.DataError, "exceeds frozen max_quote_age_seconds"):
            engine.validate_rows([observation], SPEC)
        observation = row("host", "2026-01-03T12:00:00Z", "yes")
        observation["market_source_url"] = "https://kalshi.co.attacker.invalid/market"
        with self.assertRaisesRegex(engine.DataError, "allowed official source domain"):
            engine.validate_rows([observation], SPEC)

    def test_rejects_timezone_naive_price_invalid_and_universe_mismatch(self):
        observation = row("a", "2026-01-03T12:00:00Z", "yes")
        observation["decided_at_utc"] = "2026-01-03T12:00:00"
        with self.assertRaisesRegex(engine.DataError, "UTC timezone"):
            engine.validate_rows([observation], SPEC)
        observation = row("b", "2026-01-03T12:00:00Z", "yes", ask=100)
        with self.assertRaisesRegex(engine.DataError, "integer from 1 through 99"):
            engine.validate_rows([observation], SPEC)
        observation = row("c", "2026-01-03T12:00:00Z", "yes")
        observation["contract_ticker"] = "NOT-IN-UNIVERSE"
        with self.assertRaisesRegex(engine.DataError, "outside frozen universe"):
            engine.validate_rows([observation], SPEC)

    def test_pre_registration_is_create_only_and_hash_checked(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "frozen.json"
            digest = engine.freeze_spec(SPEC, path)
            self.assertEqual(engine.load_frozen(path)[1], digest)
            with self.assertRaisesRegex(engine.DataError, "refusing to overwrite"):
                engine.freeze_spec(SPEC, path)
            document = json.loads(path.read_text())
            document["spec"]["signal"] = "changed after registration"
            path.write_text(json.dumps(document))
            with self.assertRaisesRegex(engine.DataError, "hash mismatch"):
                engine.load_frozen(path)

    def test_rejects_post_decision_registration_and_missing_fee(self):
        bad_spec = dict(SPEC)
        bad_spec["registered_at_utc"] = "2026-01-02T00:00:00Z"
        with self.assertRaisesRegex(engine.DataError, "strictly before"):
            engine.validate_spec(bad_spec)
        with self.assertRaises(engine.DataError):
            engine.evaluate(SPEC, [row("x", "2026-01-03T12:00:00Z", "yes")], float("nan"))

    def test_hash_chained_ledger_detects_edit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            first = engine.append_ledger(path, "published_pick_hash", "2026-01-03T00:00:00Z", {"pick_sha256": "abc"})
            second = engine.append_ledger(path, "settlement", "2026-01-04T00:00:00Z", {"result": "yes"})
            count, tip = engine.verify_ledger(path)
            self.assertEqual(count, 2)
            self.assertEqual(tip, second)
            self.assertNotEqual(first, second)
            lines = path.read_text().splitlines()
            entry = json.loads(lines[0])
            entry["payload"]["pick_sha256"] = "edited"
            lines[0] = json.dumps(entry)
            path.write_text("\n".join(lines) + "\n")
            with self.assertRaisesRegex(engine.DataError, "hash mismatch"):
                engine.verify_ledger(path)


if __name__ == "__main__":
    unittest.main()
