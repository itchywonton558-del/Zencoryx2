from pathlib import Path
import unittest

from sports_slate.pipeline.adapters import ParseError
from sports_slate.pipeline.html_tables import parse_ncaa_player_boxscore, period_level_game_flow

FIXTURES = Path(__file__).parent / "fixtures"


class OfficialTableTests(unittest.TestCase):
    def test_player_boxscore_preserves_unknown_team_and_starter(self):
        result = parse_ncaa_player_boxscore(
            (FIXTURES / "ncaa_boxscore.html").read_text(),
            "https://www.ncaa.com/game/6650709/boxscore",
            "2026-12-18T23:00:00Z",
        )
        self.assertEqual(len(result["players"]), 2)
        first, second = result["players"]
        self.assertEqual(first["player_name"], "Toni Bryant")
        self.assertEqual(first["points"], 6)
        self.assertEqual(first["minutes"], 14)
        self.assertEqual(second["minutes"], 3.5)
        self.assertIsNone(first["team"])
        self.assertIsNone(first["starter"])
        self.assertFalse(first["team_verified"])
        self.assertIsNone(result["rotation"]["projected_rotation"])
        self.assertEqual(result["rotation"]["sum_listed_minutes"], 17.5)

    def test_missing_headers_fail_closed(self):
        with self.assertRaises(ParseError):
            parse_ncaa_player_boxscore("<table><tr><td>Player</td><td>6</td></tr></table>", "https://www.ncaa.com/game/1", "2026-12-18T23:00:00Z")

    def test_period_flow_does_not_claim_within_period_moves(self):
        result = period_level_game_flow([20, 10, 20], [15, 15, 10])
        self.assertEqual(result["leaders_after_period"], ["away", "tied", "away"])
        self.assertEqual(result["lead_changes"], 0)
        self.assertEqual(result["final_margin_away_minus_home"], 10)
        self.assertIsNone(result["within_period_game_flow"])
        reversal = period_level_game_flow([20, 0, 0], [0, 25, 0])
        self.assertEqual(reversal["lead_changes"], 1)
        self.assertEqual(reversal["largest_home_lead"], 5)

    def test_mismatched_periods_are_rejected(self):
        with self.assertRaises(ValueError):
            period_level_game_flow([20], [10, 10])


if __name__ == "__main__":
    unittest.main()
