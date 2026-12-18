import json
import tempfile
import unittest
from pathlib import Path
from robustness.audit_candles import audit


def point(t, close=0.5, bid=0.4, ask=0.6):
    return [t, close, (bid+ask)/2 if bid is not None and ask is not None else None, bid, ask, None, None, None]


class AuditTest(unittest.TestCase):
    def run_doc(self, doc):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'in.json'
            path.write_text(json.dumps(doc))
            return audit(path)

    def test_gap_crossing_and_spread(self):
        points = [point(i*60 + (60 if i >= 10 else 0)) for i in range(40)]
        points[5][1] = .7
        result = self.run_doc({'provenance': {'period_interval_minutes': 1}, 'series': {'T': {'points': points}}})
        c = result['counts']
        self.assertEqual(c['missing_periods_within_recorded_span'], 1)
        self.assertEqual(c['index_windows_with_inexact_elapsed_time'], 5)
        self.assertGreater(c['jump_signal_windows_with_inexact_elapsed_time'], 0)
        self.assertEqual(c['positive_spread_rows'], 40)

    def test_bad_intervals_and_price(self):
        with self.assertRaises(ValueError): self.run_doc({'provenance': {'period_interval_minutes': 60}, 'series': {}})
        with self.assertRaises(ValueError): self.run_doc({'provenance': {'period_interval_minutes': 1}, 'series': {'x': {'points': [point(0, 2)]}}})

    def test_duplicate_and_bad_step_are_flagged(self):
        result = self.run_doc({'provenance': {'period_interval_minutes': 1}, 'series': {'T': {'points': [point(0), point(0), point(90)]}}})
        self.assertEqual(result['counts']['invalid_time_steps'], 2)

if __name__ == '__main__': unittest.main()
