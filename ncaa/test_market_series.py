import importlib.util
import unittest
from datetime import datetime, timezone
from pathlib import Path

spec = importlib.util.spec_from_file_location("market_series", Path(__file__).with_name("market_series.py"))
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)


def quote(price, time, **extra):
    row = {"sport":"basketball", "competition":"NCAA_MBB_D1", "event_id":"event", "market_id":"contract", "selection":"yes", "line":None, "odds_decimal":2.0, "event_time_utc":time, "retrieved_at_utc":time, "source_url":"https://official.example/quote", "market_rules_url":"https://official.example/rules", "status":"open", "contract_price":price, "contract_bid":max(0, price-0.01), "contract_ask":min(1, price+0.01), "bid_size":5, "ask_size":7}
    row.update(extra); return row


class MarketSeriesTests(unittest.TestCase):
    def test_x_time_y_price_and_liquidity_retained(self):
        data = module.build([quote(.40,"2026-12-18T10:00:00Z"), quote(.52,"2026-12-18T10:01:00Z")], now=datetime(2026,12,18,10,2,tzinfo=timezone.utc))
        points=data["series"][0]["points"]
        self.assertEqual([x["price"] for x in points],[.4,.52])
        self.assertEqual(points[0]["bid_size"],5)
        self.assertEqual(points[0]["time"],"2026-12-18T10:00:00Z")

    def test_detects_absolute_ten_cent_jump_and_does_not_infer_cause(self):
        result=module.build([quote(.40,"2026-12-18T10:00:00Z"),quote(.50,"2026-12-18T10:01:00Z")],now=datetime(2026,12,18,10,2,tzinfo=timezone.utc))
        jump=result["series"][0]["jumps_ge_threshold"][0]
        self.assertEqual(jump["delta"],.1)
        self.assertIsNone(jump["cause"])
        self.assertEqual(jump["cause_status"],"UNVERIFIED")

    def test_window_filters_older_prices(self):
        rows=[quote(.3,"2026-12-18T09:00:00Z"),quote(.4,"2026-12-18T10:01:00Z")]
        result=module.build(rows,now=datetime(2026,12,18,10,2,tzinfo=timezone.utc),window="minutes")
        self.assertEqual(len(result["series"][0]["points"]),1)

    def test_invalid_window_fails(self):
        with self.assertRaisesRegex(ValueError,"window must"):
            module.build([quote(.4,"2026-12-18T10:00:00Z")],window="fortnight")

    def test_invalid_quotes_fail_closed(self):
        with self.assertRaisesRegex(ValueError,"invalid observations"):
            module.build([quote(1.3,"2026-12-18T10:00:00Z")])

    def test_empty_inputs_rejected(self):
        with self.assertRaisesRegex(ValueError,"invalid observations"):
            module.build([])

if __name__ == "__main__": unittest.main()
