import unittest

from sports_slate.pipeline.models import (
    american_implied_probability,
    finish_prop_observation,
    new_game,
    new_prop_observation,
    parse_timestamp,
)


class ProbabilityTests(unittest.TestCase):
    def test_american_odds_conversion(self):
        cases = {100: 0.5, -100: 0.5, 200: 1 / 3, -200: 2 / 3, 110: 100 / 210, -110: 110 / 210}
        for odds, expected in cases.items():
            with self.subTest(odds=odds):
                self.assertAlmostEqual(american_implied_probability(odds), expected)

    def test_invalid_odds(self):
        for odds in (0, 99, -99, 1.5, True, None):
            with self.subTest(odds=odds), self.assertRaises(ValueError):
                american_implied_probability(odds)

    def test_timestamp_requires_timezone(self):
        with self.assertRaises(ValueError):
            parse_timestamp("2026-12-18T19:00:00")
        self.assertEqual(parse_timestamp("2026-12-18T19:00:00-05:00").isoformat(), "2026-12-19T00:00:00+00:00")


class RecordTests(unittest.TestCase):
    def test_unknown_values_stay_null(self):
        row = new_prop_observation("nba", "m1", "https://cdn.nba.com/test", "2026-12-18T00:00:00Z")
        finish_prop_observation(row)
        self.assertFalse(row["price_complete"])
        self.assertEqual(row["verification"], "unverified")
        for field in ("player_name", "line", "american_odds", "estimator_a", "cleared_last_10"):
            self.assertIsNone(row[field])

    def test_complete_price_is_not_a_validated_pick(self):
        row = new_prop_observation("nfl", "m2", "https://www.nfl.com/game", "2026-12-18T00:00:00Z")
        row.update(player_name="Example", stat="passing_yards", selection="over", line=250.5, american_odds=-110)
        finish_prop_observation(row)
        self.assertTrue(row["price_complete"])
        self.assertEqual(row["verification"], "price_observed")
        self.assertAlmostEqual(row["implied_probability"], 110 / 210)

    def test_estimator_pair_is_required(self):
        row = new_prop_observation("nba", "m3", "https://cdn.nba.com/test", "2026-12-18T00:00:00Z")
        row["estimator_a"] = 0.55
        with self.assertRaises(ValueError):
            finish_prop_observation(row)
        row["estimator_b"] = 0.5
        finish_prop_observation(row)
        self.assertAlmostEqual(row["estimator_disagreement"], 0.05)

    def test_mismatched_implied_probability_is_rejected(self):
        row = new_prop_observation("nba", "m4", "https://cdn.nba.com/test", "2026-12-18T00:00:00Z")
        row.update(american_odds=-110, implied_probability=0.5)
        with self.assertRaises(ValueError):
            finish_prop_observation(row)

    def test_pregame_game_does_not_automatically_settle(self):
        game = new_game("nba", "1", "https://cdn.nba.com/test", "2026-12-18T00:00:00Z")
        self.assertIsNone(game["away_score"])
        self.assertFalse(game["settlement_eligible"])


if __name__ == "__main__":
    unittest.main()
