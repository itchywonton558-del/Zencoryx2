import json
from pathlib import Path
import unittest

from sports_slate.pipeline.adapters import ParseError, match_key, reconcile_games
from sports_slate.pipeline.event_adapters import parse_draftkings_events, parse_nfl_schedule

FIXTURES = Path(__file__).parent / "fixtures"
TIME = "2026-12-18T23:00:00Z"
NFL_URL = "https://www.nfl.com/schedules/"
DK_URL = "https://sportsbook.draftkings.com/leagues/basketball/nba"


class NflEventTests(unittest.TestCase):
    def test_official_slug_final_and_explicit_timezone(self):
        games, flags = parse_nfl_schedule((FIXTURES / "nfl_schedule.html").read_text(), NFL_URL, TIME)
        self.assertEqual(len(games), 2)
        final = next(game for game in games if game["game_id"].startswith("49ers"))
        self.assertEqual(final["status"], "final")
        self.assertEqual((final["away_score"], final["home_score"]), (31, 21))
        self.assertEqual(final["game_date"], "2026-12-17")
        self.assertFalse(final["settlement_eligible"])
        scheduled = next(game for game in games if game["game_id"].startswith("seahawks"))
        self.assertEqual(scheduled["status"], "scheduled")
        self.assertEqual(scheduled["start_at_utc"], "2026-12-19T22:00:00Z")
        self.assertEqual(scheduled["week"], 15)

    def test_time_without_timezone_stays_null(self):
        html = '<a href="/games/seahawks-at-eagles-2026-reg-15">Seahawks at Eagles, Saturday, December 19th, 5:00 PM</a>'
        games, flags = parse_nfl_schedule(html, NFL_URL, TIME)
        self.assertIsNone(games[0]["start_at_utc"])
        self.assertTrue(any("timezone" in note for note in games[0]["verification_notes"]))

    def test_final_label_without_linked_scores_is_not_invented(self):
        html = '<a href="/games/49ers-at-chargers-2026-reg-15">FINAL Thursday, December 17th 13-1 2-12</a>'
        games, _ = parse_nfl_schedule(html, NFL_URL, TIME)
        self.assertEqual(games[0]["status"], "final")
        self.assertIsNone(games[0]["away_score"])
        self.assertIsNone(games[0]["home_score"])

    def test_unknown_layout_fails(self):
        with self.assertRaises(ParseError):
            parse_nfl_schedule("<html><body>No games</body></html>", NFL_URL, TIME)


class DraftKingsEventTests(unittest.TestCase):
    def test_explicit_event_and_competitor_scores(self):
        payload = {"event": {
            "id": "35206238", "name": "NY Knicks @ WAS Wizards", "startEventDate": "2026-12-19T00:10:00Z",
            "eventStatus": "FINAL", "competitors": [
                {"homeAway": "away", "score": 101}, {"homeAway": "home", "score": 99},
            ],
        }}
        games, flags = parse_draftkings_events(payload, DK_URL, TIME, "nba")
        self.assertEqual(flags, [])
        self.assertEqual(len(games), 1)
        self.assertEqual(games[0]["away_score"], 101)
        self.assertEqual(games[0]["home_score"], 99)
        self.assertEqual(games[0]["status"], "final")
        self.assertFalse(games[0]["settlement_eligible"])

    def test_pregame_and_offer_numbers_are_not_scores(self):
        payload = {"event": {
            "id": "1", "name": "NY Knicks @ WAS Wizards", "startEventDate": "2026-12-19T00:10:00Z",
            "eventStatus": "PRE", "offerCategories": [{"outcomes": [{"price": {"line": "25.5"}}]}],
        }}
        games, _ = parse_draftkings_events(payload, DK_URL, TIME, "nba")
        self.assertEqual(games[0]["status"], "scheduled")
        self.assertIsNone(games[0]["away_score"])
        self.assertIsNone(games[0]["home_score"])

    def test_conflicting_embedded_events_fail_closed(self):
        payload = {"events": [
            {"id": "1", "name": "NY Knicks @ WAS Wizards", "startEventDate": "2026-12-19T00:10:00Z"},
            {"id": "1", "name": "NY Knicks @ WAS Wizards", "startEventDate": "2026-12-19T01:10:00Z"},
        ]}
        games, flags = parse_draftkings_events(payload, DK_URL, TIME, "nba")
        self.assertEqual(games[0]["status"], "unverified")
        self.assertTrue(flags)


class TeamMatchTests(unittest.TestCase):
    def test_observed_aliases_match_but_state_is_not_collapsed(self):
        left = {"sport": "nba", "game_date": "2026-12-18", "away_team": "New York Knicks", "home_team": "Washington Wizards"}
        right = {"sport": "nba", "game_date": "2026-12-18", "away_team": "NY Knicks", "home_team": "WAS Wizards"}
        self.assertEqual(match_key(left), match_key(right))
        self.assertNotEqual(match_key({"sport": "ncaa_football", "game_date": "2026-12-18", "away_team": "Iowa", "home_team": "Iowa State"}), match_key({"sport": "ncaa_football", "game_date": "2026-12-18", "away_team": "Iowa State", "home_team": "Iowa"}))

    def test_any_start_discrepancy_blocks_settlement(self):
        from sports_slate.pipeline.models import new_game
        left = new_game("nba", "a", "https://cdn.nba.com/a", TIME)
        right = new_game("nba", "b", "https://sportsbook.draftkings.com/b", TIME)
        for game, start in ((left, "2026-12-19T00:00:00Z"), (right, "2026-12-19T00:10:00Z")):
            game.update(game_date="2026-12-18", away_team="New York Knicks", home_team="Washington Wizards", status="final", away_score=101, home_score=99, start_at_utc=start)
        right["away_team"], right["home_team"] = "NY Knicks", "WAS Wizards"
        records, flags = reconcile_games([left], [right])
        self.assertFalse(records[0]["settlement_eligible"])
        self.assertTrue(flags)


if __name__ == "__main__":
    unittest.main()
