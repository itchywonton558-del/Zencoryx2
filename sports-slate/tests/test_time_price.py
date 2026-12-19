import unittest

from sports_slate.pipeline.time_price import normalize_series, summarize_series


def tick(market, time, price, bid=None, ask=None, bid_depth=None, ask_depth=None, close="2026-12-18T01:00:00Z"):
    return {
        "market_id": market, "observed_at": f"2026-12-18T{time}Z", "yes_price": price,
        "bid": bid, "ask": ask, "bid_depth": bid_depth, "ask_depth": ask_depth,
        "event_start_at": close, "source_url": "https://example.com/book",
    }


class TimePriceTests(unittest.TestCase):
    def test_book_liquidity_and_move_summary(self):
        rows = [
            tick("m", "00:00:00", 0.50, 0.49, 0.51, 10, 20),
            tick("m", "00:15:00", 0.60, 0.59, 0.61, 15, 25),
            tick("m", "00:30:00", 0.45, 0.44, 0.46, 20, 30),
        ]
        result = summarize_series(rows)
        market = result["markets"][0]
        self.assertEqual(result["observations"], 3)
        self.assertAlmostEqual(market["time_weighted_spread"], 0.02)
        self.assertAlmostEqual(market["mean_total_depth"], 40)
        self.assertEqual(len(market["moves"]), 2)
        self.assertTrue(all(move["cause"] is None for move in market["moves"]))
        self.assertTrue(market["first_observed_not_verified_origination"])
        self.assertIn("price_lag1_autocorrelation", market)
        self.assertIn("return_lag1_autocorrelation", market)

    def test_crossed_and_conflicting_duplicate_books_are_flagged(self):
        rows = [
            tick("m", "00:00:00", 0.50, 0.52, 0.51),
            tick("m", "00:00:00", 0.70, 0.69, 0.71),
            tick("m", "00:00:00", 0.70, 0.69, 0.71),
            tick("m", "00:00:00", 0.80, 0.79, 0.81),
        ]
        normalized, flags = normalize_series(rows)
        self.assertEqual(len(normalized), 1)
        reasons = [flag["reason"] for flag in flags]
        self.assertIn("crossed_book", reasons)
        self.assertIn("conflicting duplicate market timestamp", reasons)
        self.assertIn("identical duplicate removed", reasons)

    def test_invalid_prices_never_enter_series(self):
        normalized, flags = normalize_series([tick("m", "00:00:00", 1.2), tick("m", "bad", 0.5)])
        self.assertEqual(normalized, [])
        self.assertEqual(len(flags), 2)


if __name__ == "__main__":
    unittest.main()
