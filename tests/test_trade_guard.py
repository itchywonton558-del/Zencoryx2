"""Security tests for the fail-closed Kalshi demo order gate."""

import unittest

from tools.trade_guard import demo_orders_enabled


class DemoOrderGateTests(unittest.TestCase):
    def setUp(self):
        self.config = {"auto_place_demo_orders": True}
        self.authorized = {
            "ENABLE_DEMO_TRADES": "true",
            "KALSHI_API_KEY_ID": "test-id",
            "KALSHI_PRIVATE_KEY": "throwaway-test-value",
        }

    def test_all_controls_must_be_present(self):
        self.assertTrue(demo_orders_enabled(self.config, self.authorized))

    def test_config_alone_never_authorizes_orders(self):
        self.assertFalse(demo_orders_enabled(self.config, {}))

    def test_explicit_gate_is_required(self):
        env = dict(self.authorized, ENABLE_DEMO_TRADES="false")
        self.assertFalse(demo_orders_enabled(self.config, env))

    def test_both_credentials_are_required(self):
        for key in ("KALSHI_API_KEY_ID", "KALSHI_PRIVATE_KEY"):
            env = dict(self.authorized)
            env.pop(key)
            self.assertFalse(demo_orders_enabled(self.config, env))

    def test_config_can_still_disable_orders(self):
        self.assertFalse(demo_orders_enabled({"auto_place_demo_orders": False}, self.authorized))


if __name__ == "__main__":
    unittest.main()
