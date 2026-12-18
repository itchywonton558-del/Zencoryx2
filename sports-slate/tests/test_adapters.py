import json
from pathlib import Path
import unittest

from sports_slate.pipeline.adapters import (
    ParseError,
    match_key,
    parse_draftkings_props,
    parse_nba_scoreboard,
    parse_ncaa_scoreboard,
    reconcile_games,
)

FIXTURES = Path(__file__).parent / "fixtures"
URL = "https://www.ncaa.com/scoreboard/football/fbs"
TIME = "2026-12-18T23:00:00Z"


class NbaAdapterTests(unittest.TestCase):
    def setUp(self):
        self.payload = json.loads((FIXTURES / "nba_todays_scoreboard.json").read_text())

    def test_pregame_zero_is_not_a_score_or_price(self):
        games, _ = parse_nba_scoreboard(self.payload, "https://cdn.nba.com/test", TIME)
        pregame = next(game for game in games if game["game_id"] == "0022600386")
        self.assertEqual(pregame["status"], "scheduled")
        self.assertIsNone(pregame["away_score"])
        self.assertIsNone(pregame["home_score"])
        self.assertFalse(pregame["settlement_eligible"])
        self.assertEqual(pregame["start_at_utc"], "2026-12-19T00:10:00Z")

    def test_final_periods_must_sum(self):
        games, _ = parse_nba_scoreboard(self.payload, "https://cdn.nba.com/test", TIME)
        final = next(game for game in games if game["game_id"] == "0022600999")
        self.assertEqual(final["status"], "final")
        self.assertEqual(final["away_score"], 101)
        self.assertEqual(final["home_score"], 99)
        self.assertFalse(final["settlement_eligible"])
        self.assertEqual(final["verification_notes"], [])
        self.payload["scoreboard"]["games"][1]["awayTeam"]["periods"][0]["score"] = 24
        games, _ = parse_nba_scoreboard(self.payload, "https://cdn.nba.com/test", TIME)
        final = next(game for game in games if game["game_id"] == "0022600999")
        self.assertTrue(any("do not sum" in note for note in final["verification_notes"]))

    def test_unknown_layout_fails(self):
        with self.assertRaises(ParseError):
            parse_nba_scoreboard({"scoreboard": {}}, "https://cdn.nba.com/test", TIME)


class NcaaAdapterTests(unittest.TestCase):
    def test_explicit_cards_and_null_pregame_scores(self):
        html = (FIXTURES / "ncaa_scoreboard.html").read_text()
        games, flags = parse_ncaa_scoreboard(html, URL, TIME, "ncaa_football")
        self.assertEqual(flags, [])
        self.assertEqual(len(games), 2)
        final, scheduled = games
        self.assertEqual(final["game_id"], "6679719")
        self.assertEqual(final["game_date"], "2026-12-18")
        self.assertEqual(final["away_team"], "Cincinnati")
        self.assertEqual(final["home_team"], "Alabama")
        self.assertEqual((final["away_score"], final["home_score"]), (27, 37))
        self.assertEqual(final["home_rank"], 13)
        self.assertFalse(final["settlement_eligible"])
        self.assertEqual(scheduled["status"], "scheduled")
        self.assertEqual(scheduled["start_at_utc"], "2026-12-19T01:00:00Z")
        self.assertIsNone(scheduled["away_score"])

    def test_unknown_layout_fails_closed(self):
        with self.assertRaises(ParseError):
            parse_ncaa_scoreboard("<html><body>flattened scores 1 2</body></html>", URL, TIME, "ncaa_football")


class DraftKingsAdapterTests(unittest.TestCase):
    def test_numeric_embedded_outcomes_only(self):
        html = (FIXTURES / "draftkings_props.html").read_text()
        rows, report = parse_draftkings_props(
            html,
            "https://sportsbook.draftkings.com/leagues/basketball/nba?category=games&subcategory=player-props",
            TIME,
            "nba",
        )
        self.assertEqual(report["parse_status"], "parsed")
        self.assertEqual(len(rows), 2)
        over = next(row for row in rows if row["selection"] == "Over")
        self.assertEqual(over["player_name"], "Jalen Brunson")
        self.assertEqual(over["line"], 25.5)
        self.assertEqual(over["american_odds"], -110)
        self.assertTrue(over["price_complete"])
        self.assertEqual(over["verification"], "price_observed")
        self.assertIsNone(over["estimator_a"])

    def test_labels_without_prices_remain_unverified(self):
        rows, report = parse_draftkings_props(
            "<title>Player Props</title><a href='/players/basketball/example-odds-1'>Example</a><span>Points</span>",
            "https://sportsbook.draftkings.com/leagues/basketball/nba",
            TIME,
            "nba",
        )
        self.assertEqual(rows, [])
        self.assertEqual(report["parse_status"], "no_embedded_json")
        self.assertEqual(report["numeric_prices_found"], 0)
        self.assertEqual(len(report["player_prop_links"]), 1)


class ReconciliationTests(unittest.TestCase):
    def _game(self, game_id, source, away_score=101, home_score=99):
        from sports_slate.pipeline.models import new_game
        game = new_game("nba", game_id, source, TIME)
        game.update(
            game_date="2026-12-18", away_team="New York Knicks", home_team="Washington Wizards",
            status="final", away_score=away_score, home_score=home_score,
            start_at_utc="2026-12-19T00:00:00Z",
        )
        return game

    def test_unique_equal_final_is_settlement_eligible(self):
        left = self._game("a", "https://cdn.nba.com/a")
        right = self._game("b", "https://sportsbook.draftkings.com/b")
        records, flags = reconcile_games([left], [right])
        self.assertEqual(flags, [])
        self.assertTrue(records[0]["settlement_eligible"])
        self.assertTrue(records[0]["scores_equal"])

    def test_score_disagreement_never_settles(self):
        left = self._game("a", "https://cdn.nba.com/a")
        right = self._game("b", "https://sportsbook.draftkings.com/b", away_score=100)
        records, flags = reconcile_games([left], [right])
        self.assertFalse(records[0]["settlement_eligible"])
        self.assertTrue(flags)

    def test_ambiguous_match_never_settles(self):
        left = self._game("a", "https://cdn.nba.com/a")
        right1 = self._game("b", "https://sportsbook.draftkings.com/b")
        right2 = self._game("c", "https://sportsbook.draftkings.com/c")
        records, flags = reconcile_games([left], [right1, right2])
        self.assertEqual(records, [])
        self.assertTrue(flags)


if __name__ == "__main__":
    unittest.main()
