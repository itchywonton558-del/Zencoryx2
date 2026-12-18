import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("game_log_validator", Path(__file__).with_name("validate_game_logs.py"))
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)


def row(**updates):
    r = {"competition":"NCAA_MBB_D1", "season":"2026-27", "game_id":"official-game-id", "game_date":"2026-12-17", "team_id":"team-1", "opponent_id":"team-2", "player_id":"stable-player-id", "player_name_as_published":"Example", "source_url":"https://official.example/boxscore", "retrieved_at_utc":"2026-12-18T01:00:00Z", "statistics":{"minutes":32,"points":18,"rebounds":7,"assists":4}, "source_record_sha256":None}
    r.update(updates); return r


class GameLogTests(unittest.TestCase):
    def test_valid_row(self): self.assertEqual(module.validate([row()]), [])
    def test_empty_rejected(self): self.assertTrue(any("empty" in e for e in module.validate([])))
    def test_missing_stable_player_id(self):
        r=row(); del r["player_id"]; self.assertTrue(any("player_id" in e for e in module.validate([r])))
    def test_non_https_source(self): self.assertTrue(any("HTTPS" in e for e in module.validate([row(source_url="http://example.org")])))
    def test_duplicate_game_player(self): self.assertTrue(any("duplicate" in e for e in module.validate([row(),row()])))
    def test_reject_team_as_own_opponent(self): self.assertTrue(any("must differ" in e for e in module.validate([row(opponent_id="team-1")])))
    def test_missing_stats_not_assumed_zero(self): self.assertTrue(any("at least one" in e for e in module.validate([row(statistics={})])))
    def test_requires_timezone(self): self.assertTrue(any("timezone" in e for e in module.validate([row(retrieved_at_utc="2026-12-18T01:00:00")])))
    def test_unknown_field_fails_closed(self): self.assertTrue(any("unknown field" in e for e in module.validate([row(fake_stat=99)])))

if __name__ == "__main__": unittest.main()
