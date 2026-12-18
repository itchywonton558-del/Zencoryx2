import unittest
from tools.time_edge import study


def tick(seconds, price):
    return dict(src='trade-print', ticker='KXNBAGAME-X-A', price=price,
                quoted_at=f'2026-12-18T00:{seconds//60:02}:{seconds%60:02}Z')


class Study(unittest.TestCase):
    def test_down(self):
        rows = [tick(360, .25), tick(60, .30), tick(0, .40)]
        self.assertEqual(study(rows * 2)['continuation_cents'], 5)

    def test_missing(self):
        rows = [tick(0, .4), tick(1, .5), tick(300, .6), tick(362, .7)]
        self.assertIsNone(study(rows)['continuation_cents'])
        self.assertEqual(study(rows + [tick(1, .6)])['signals'], 0)
