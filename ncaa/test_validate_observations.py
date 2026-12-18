import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("validate_observations", Path(__file__).with_name("validate_observations.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def row(**overrides):
    value = {
        "sport": "basketball", "competition": "NCAA_MBB_D1", "event_id": "opaque-source-id",
        "market_id": "opaque-market-id", "player_id": "stable-id", "player_name": "Example",
        "selection": "over", "line": 18.5, "odds_decimal": 1.91,
        "event_time_utc": "2026-12-19T01:00:00Z", "retrieved_at_utc": "2026-12-19T01:00:01Z",
        "source_url": "https://official.example/market", "market_rules_url": "https://official.example/rules",
        "bookmaker": "example", "bid": 1.85, "ask": 1.91, "available_size": 12,
        "status": "open", "raw_record_sha256": None,
    }
    value.update(overrides)
    return value


class ObservationValidationTests(unittest.TestCase):
    def test_valid_row(self):
        self.assertEqual(module.validate([row()]), [])

    def test_empty_snapshot_rejected(self):
        self.assertTrue(any("empty snapshot" in e for e in module.validate([])))

    def test_missing_source_rejected(self):
        r = row(); del r["source_url"]
        self.assertTrue(any("source_url: missing" in e for e in module.validate([r])))

    def test_timezone_required(self):
        self.assertTrue(any("timezone offset required" in e for e in module.validate([row(event_time_utc="2026-12-19T02:00:00")])))

    def test_retrieval_must_not_precede_quote(self):
        self.assertTrue(any("retrieved_at precedes quote event_time" in e for e in module.validate([row(retrieved_at_utc="2026-12-19T00:59:00Z")])))

    def test_no_inferred_unsupported_competition(self):
        self.assertTrue(any("unsupported/unverified" in e for e in module.validate([row(competition="NCAA_FCS")])))

    def test_sport_must_match_competition(self):
        self.assertTrue(any("inconsistent" in e for e in module.validate([row(sport="football")])))

    def test_decimal_odds_reject_invalid(self):
        self.assertTrue(any("must be numeric and > 1" in e for e in module.validate([row(odds_decimal=1)])))

    def test_non_https_source_rejected(self):
        self.assertTrue(any("absolute HTTPS" in e for e in module.validate([row(source_url="http://example.com")])))

    def test_duplicate_observation_rejected(self):
        self.assertTrue(any("duplicate market" in e for e in module.validate([row(), row()])))

    def test_unknown_fields_fail_closed(self):
        self.assertTrue(any("unknown field" in e for e in module.validate([row(model_pick="YES")])))

    def test_corrupt_hash_rejected(self):
        self.assertTrue(any("expected lowercase SHA-256" in e for e in module.validate([row(raw_record_sha256="abc")])))


if __name__ == "__main__":
    unittest.main()
