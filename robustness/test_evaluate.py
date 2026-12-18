import copy
import unittest
from robustness.evaluate import evaluate, pair_correlation


def fixture():
    return {'strategy': {'id':'example', 'signal':'example', 'universe':'example',
            'settlement_rule':'example', 'freeze_evidence_url':'https://example.org/registration',
            'frozen_at':'2026-01-01T00:00:00Z', 'test_start':'2026-01-02T00:00:00Z'},
            'observations': [{'id':'a', 'observed_at':'2026-01-02T01:00:00Z',
            'event_start':'2026-01-02T02:00:00Z', 'settled_at':'2026-01-02T05:00:00Z',
            'probability':0.7, 'baseline_probability':0.5, 'baseline_at':'2026-01-02T01:00:00Z', 'fill_price':0.4, 'fee_per_contract':0.02,
            'outcome':1, 'quote_source':'https://example.org/quote',
            'fill_source':'https://example.org/fill', 'fee_source':'https://example.org/fees', 'settlement_source':'https://example.org/final'}]}


class EvaluationTests(unittest.TestCase):
    def test_net_and_gate(self):
        result = evaluate(fixture())
        self.assertAlmostEqual(result['mean_net_pnl_per_contract'], .58)
        self.assertEqual(result['publication_gate'], 'blocked')
        self.assertEqual(result['day_cluster_bootstrap_95_percentile_mean_pnl'], [result['mean_net_pnl_per_contract']]*2)

    def test_bad_chronology_and_missing_fees_rejected(self):
        d = fixture(); d['observations'][0]['observed_at'] = d['observations'][0]['event_start']
        with self.assertRaises(ValueError): evaluate(d)
        d = fixture(); del d['observations'][0]['fee_per_contract']
        with self.assertRaises(KeyError): evaluate(d)

    def test_reject_duplicate_missing_source_and_nan(self):
        d = fixture(); d['observations'].append(copy.deepcopy(d['observations'][0]))
        with self.assertRaises(ValueError): evaluate(d)
        d = fixture(); d['observations'][0]['settlement_source'] = 'http://example.org'
        with self.assertRaises(ValueError): evaluate(d)
        d = fixture(); d['observations'][0]['probability'] = float('nan')
        with self.assertRaises(ValueError): evaluate(d)

    def test_no_future_baseline(self):
        d = fixture(); d['observations'][0]['baseline_at'] = '2026-01-02T01:01:00Z'
        with self.assertRaises(ValueError): evaluate(d)

    def test_outcomes_and_timezones(self):
        d = fixture(); d['observations'][0]['outcome'] = True
        with self.assertRaises(ValueError): evaluate(d)
        d = fixture(); d['strategy']['frozen_at'] = '2026-01-01T00:00:00'
        with self.assertRaises(ValueError): evaluate(d)

    def test_correlation(self):
        result = pair_correlation([[1,1]]*15 + [[0,0]]*15)
        self.assertAlmostEqual(result['pearson_phi'], 1)
        self.assertAlmostEqual(result['naive_product'], .25)
        self.assertAlmostEqual(result['observed_joint_rate'], .5)
        with self.assertRaises(ValueError): pair_correlation([[1,1]]*30)
        with self.assertRaises(ValueError): pair_correlation([[1,1]]*29)

if __name__ == '__main__': unittest.main()
