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

from tools.time_edge_forward import simulate


def book(t, bid):
    return dict(t=t, ticker='A', event='E', bid=bid, ask=bid+2, bidSize=1, askSize=1)


class Forward(unittest.TestCase):
    def test_costs_and_delay(self):
        trade, = simulate([book(0, 40), book(15, 50), book(30, 51), book(330, 60)])
        self.assertEqual((trade['trend'], trade['fade']), (3, -15))

    def test_missing_exit(self):
        trade, = simulate([book(0, 50), book(15, 40), book(30, 39), book(361, 30)])
        self.assertNotIn('trend', trade)

    def test_insufficient_depth(self):
        self.assertFalse(simulate([book(0, 50), dict(book(15, 30), askSize=.5)]))
