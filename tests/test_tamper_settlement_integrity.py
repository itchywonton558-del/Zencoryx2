"""Synthetic ledger integrity fixtures; no real game results or performance claims."""
import copy
import unittest
from unittest.mock import patch

from src import verified_data
from src.tamper_ledger import TamperEvidentLedger

FINAL = {
    'date': '2026-01-01', 'away': 'AAA', 'home': 'BBB', 'game_id': '1',
    'away_score': 100, 'home_score': 101, 'away_periods': [25, 25, 25, 25],
    'home_periods': [25, 25, 25, 26], 'periods_verified': True,
    'source': 'https://www.nba.com/game/1/box-score',
}


class SettlementIntegrity(unittest.TestCase):
    def setUp(self):
        self.ledger = TamperEvidentLedger()
        self.pick = {'pick_id': 'synthetic', 'published_at_utc': '2025-12-31T00:00:00Z',
                     'source_url': 'https://example.invalid', 'date': FINAL['date'],
                     'matchup': 'AAA @ BBB', 'game_id': '1'}
        self.ledger.seal_pick(self.pick)
        self.final = {'date': FINAL['date'], 'away': 'AAA', 'home': 'BBB',
                      'settled_at_utc': '2026-01-02T00:00:00Z'}
        self.patch = patch.object(verified_data, 'finals_index', return_value={(FINAL['date'], 'AAA', 'BBB'): copy.deepcopy(FINAL)})
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_pick_is_copied_and_stamped_settlement_can_be_verified(self):
        self.pick['matchup'] = 'other'
        before = self.ledger.verify_chain()['snapshot_hash']
        stamp = self.ledger.settle(1, self.final)
        self.assertTrue(self.ledger.verify_chain()['ok'])
        self.assertNotEqual(before, self.ledger.verify_chain()['snapshot_hash'])
        self.assertEqual(stamp['settled_at_utc'], self.final['settled_at_utc'])
        stamp['away_score'] = -1
        self.assertTrue(self.ledger.verify_chain()['ok'])

    def test_wrong_game_or_date_rejected(self):
        for key, value in [('date', 'other'), ('matchup', 'BBB @ AAA'), ('game_id', '2')]:
            pick = copy.deepcopy(self.pick)
            pick[key] = value
            ledger = TamperEvidentLedger()
            ledger.seal_pick(pick)
            with self.assertRaises(verified_data.VerificationError):
                ledger.settle(1, self.final)
            self.assertNotIn('settlement', ledger.entries[0])

    def test_every_settlement_field_is_covered_and_overwrite_refused(self):
        self.ledger.settle(1, self.final)
        with self.assertRaises(verified_data.VerificationError):
            self.ledger.settle(1, self.final)
        for key in ('away_score', 'home_periods', 'source', 'settled_at_utc'):
            ledger = TamperEvidentLedger(copy.deepcopy(self.ledger.entries))
            ledger.entries[0]['settlement'][key] = 'tampered'
            self.assertFalse(ledger.verify_chain()['ok'], key)
            with self.assertRaises(verified_data.VerificationError):
                ledger.settle(1, self.final)

    def test_sequence_and_legacy_stamp_fail_closed(self):
        ledger = TamperEvidentLedger(copy.deepcopy(self.ledger.entries))
        ledger.entries[0]['seq'] = 42
        self.assertFalse(ledger.verify_chain()['ok'])
        with self.assertRaises(ValueError):
            ledger.seal_pick(self.pick)
        ledger = TamperEvidentLedger(copy.deepcopy(self.ledger.entries))
        ledger.entries[0]['settlement'] = {'settlement_stamp_sha256': '0' * 64}
        self.assertFalse(ledger.verify_chain()['ok'])


if __name__ == '__main__':
    unittest.main()
