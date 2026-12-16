import copy
import unittest
from research.experiment import simulate, make_ledger, verify_ledger

SPEC = dict(strategy_id='demo', created_at='2024-01-01T00:00:00Z', universe='synthetic',
            signal='mean', min_edge=.05, max_disagreement=.1, fee_per_contract=.01,
            settlement_rule='synthetic YES/NO', max_contracts_per_pick=2)
ROW = dict(ticker='SYNTHETIC', observed_at='2024-01-02T00:00:00Z', tip_at='2024-01-03T00:00:00Z',
           resolved_at='2024-01-04T00:00:00Z', estimator_1='.7', estimator_2='.6', yes_ask='.5',
           result='YES', result_source='https://example.org/result')

class ExperimentTest(unittest.TestCase):
    def test_pnl_and_ledger_tamper(self):
        picks = simulate(SPEC, [ROW])
        self.assertEqual(len(picks), 1)
        self.assertAlmostEqual(picks[0]['pnl'], .98)
        ledger = make_ledger(SPEC, picks)
        self.assertTrue(verify_ledger(SPEC, ledger))
        bad = copy.deepcopy(ledger)
        bad[0]['pick']['result'] = 'NO'
        self.assertFalse(verify_ledger(SPEC, bad))

    def test_rejects_future_observation_and_invalid_values(self):
        for changes in ({'observed_at': ROW['tip_at']}, {'yes_ask': 'nan'}, {'result': 'unknown'},
                        {'result_source': 'http://example.org'}, {'resolved_at': ROW['tip_at']}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                simulate(SPEC, [dict(ROW, **changes)])

    def test_filter_and_duplicates(self):
        self.assertEqual(simulate(SPEC, [dict(ROW, estimator_1='.1')]), [])
        with self.assertRaises(ValueError):
            simulate(SPEC, [ROW, ROW])

    def test_prereg_and_count_validation(self):
        for changes in ({'created_at': '2024-01-03T00:00:00Z'}, {'max_contracts_per_pick': True},
                        {'min_edge': -1}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                simulate(dict(SPEC, **changes), [ROW])

if __name__ == '__main__':
    unittest.main()
