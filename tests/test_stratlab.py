"""Tests for the stratlab market-efficiency lab (stdlib unittest only)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from stratlab_src import backtest, build_site, collect, fees, gates, ledger, report
from stratlab_src.hypotheses import HYPOTHESES, registry, verify


def candle(ts, close, bid=None, ask=None):
    return {"end_period_ts": ts, "price": {"close_dollars": str(close),
                                           "mean_dollars": str(close),
                                           "min_dollars": str(close),
                                           "max_dollars": str(close)},
            "yes_bid": {"close_dollars": None if bid is None else str(bid)},
            "yes_ask": {"close_dollars": None if ask is None else str(ask)}}


class TestApi(unittest.TestCase):
    def test_clamp_window(self):
        from stratlab_src.api import clamp_window
        self.assertEqual(clamp_window(0, 60, 1), (0, 60))
        s, e = clamp_window(0, 10_000_000, 60)
        self.assertLessEqual((e - s) // 60, 4900)

    def test_money(self):
        from stratlab_src.api import money
        self.assertEqual(money("0.5600"), 0.56)
        self.assertIsNone(money(None))
        self.assertIsNone(money(""))


class TestCollect(unittest.TestCase):
    def test_to_points_shape(self):
        payload = {"candlesticks": [candle(100, 0.2, 0.19, 0.21), candle(200, 0.3, 0.29, 0.31)]}
        pts = collect.to_points(payload)
        self.assertEqual(len(pts), 2)
        self.assertEqual(pts[0], [100, 0.2, 0.2, 0.19, 0.21, 0.2, 0.2, 0.2])
        self.assertEqual(pts[1][3], 0.29)

    def test_to_points_skips_missing(self):
        payload = {"candlesticks": [{"end_period_ts": 1, "price": {}, "yes_bid": {}, "yes_ask": {}}]}
        self.assertEqual(collect.to_points(payload), [])


class TestFees(unittest.TestCase):
    def test_taker_fee_known(self):
        # 0.07 * 1 * 0.5 * 0.5 = 0.0175 -> ceil to 0.02
        self.assertEqual(fees.taker_fee_dollars(1, 0.5), 0.02)
        # 0.07 * 10 * 0.2 * 0.8 = 0.112 -> 0.12
        self.assertEqual(fees.taker_fee_dollars(10, 0.2), 0.12)
        self.assertEqual(fees.taker_fee_dollars(0, 0.5), 0.0)


class TestHypotheses(unittest.TestCase):
    def test_frozen_and_verifiable(self):
        reg = registry()
        self.assertTrue(reg["all_frozen"])
        for h in HYPOTHESES.values():
            self.assertTrue(verify(h))
            self.assertEqual(len(h["sha256"]), 64)

    def test_tamper_breaks_hash(self):
        h = dict(HYPOTHESES["H-Z1"])
        h["thresholds"] = dict(h["thresholds"], t0_max_mid=0.5)
        self.assertFalse(verify(h))


class TestGates(unittest.TestCase):
    def test_brier(self):
        self.assertAlmostEqual(gates.brier([0.5, 0.5], [1, 0]), 0.25)
        self.assertIsNone(gates.brier([], []))

    def test_binom_z(self):
        z = gates.binom_z(60, 100, 0.5)
        self.assertAlmostEqual(z, 2.0, places=3)
        self.assertIsNone(gates.binom_z(1, 0, 0.5))

    def test_wilson_ci(self):
        lo, hi = gates.binom_ci(60, 100)
        self.assertLess(lo, 0.6)
        self.assertGreater(hi, 0.6)

    def test_bootstrap_ci_reproducible(self):
        vals = [0.01 * (i % 7) for i in range(40)]
        a = gates.bootstrap_mean_ci(vals)
        b = gates.bootstrap_mean_ci(vals)
        self.assertEqual(a, b)
        self.assertLess(a[0], a[1])

    def test_time_split_no_shuffle(self):
        x = list(range(10))
        tr, te = gates.time_split(x, 0.7)
        self.assertEqual(tr, [0, 1, 2, 3, 4, 5, 6])
        self.assertEqual(te, [7, 8, 9])

    def test_bonferroni(self):
        self.assertAlmostEqual(gates.bonferroni(0.05, 4), 0.0125)

    def test_luck_z(self):
        self.assertIsNone(gates.luck_z([1.0]))
        z = gates.luck_z([1, -1, 1, -1, 1, -1])
        self.assertAlmostEqual(z, 0.0, places=3)

    def test_critique_rejects_bad_roi(self):
        c = gates.critique("x", n=50, net_roi=-0.01, z=1.0, oos_roi=-0.02,
                           gross_roi=0.0, min_n=30)
        self.assertEqual(c["status"], "rejected")
        self.assertIn("net_roi", c["failed"])

    def test_critique_insufficient(self):
        c = gates.critique("x", n=5, net_roi=None, z=None, oos_roi=None,
                           gross_roi=None, min_n=30)
        self.assertEqual(c["status"], "insufficient_data")


class TestLedger(unittest.TestCase):
    def test_chain_roundtrip(self):
        trades = [{"ticker": "T1", "event_ticker": "E1", "ts": 1, "side": "NO",
                   "price": 0.8, "fee": 0.01, "pnl": 0.19, "win": 1},
                  {"ticker": "T2", "event_ticker": "E2", "ts": 2, "side": "YES",
                   "price": 0.5, "fee": 0.02, "pnl": -0.52, "win": 0}]
        entries = ledger.build(trades, "kalshi_demo_market_result")
        v = ledger.verify(entries)
        self.assertTrue(v["ok"], v)
        self.assertEqual(v["entries"], 2)

    def test_tamper_detected(self):
        entries = ledger.build([{"ticker": "T1", "event_ticker": "E1", "ts": 1,
                                 "side": "NO", "price": 0.8, "fee": 0.01,
                                 "pnl": 0.19, "win": 1}], "truth")
        entries[0]["price"] = 0.1
        v = ledger.verify(entries)
        self.assertFalse(v["ok"])

    def test_entry_hash_excludes_self(self):
        pick = {"ticker": "T", "price": 0.5}
        e = ledger.make_entry(pick)
        self.assertEqual(e["entry_hash"], ledger.entry_hash(e))


class TestBacktest(unittest.TestCase):
    def _write(self, d: Path, markets, hourly, minute):
        (d / "markets.json").write_text(json.dumps({"markets": markets}))
        (d / "candles_hourly.json").write_text(json.dumps({"series": hourly}))
        (d / "candles_minute.json").write_text(json.dumps({"series": minute}))
        return d

    def test_hz1_longshot_bucket(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            markets = [{"ticker": "M1", "event_ticker": "E1", "result": "no"},
                       {"ticker": "M2", "event_ticker": "E2", "result": "no"}]
            hourly = {
                "M1": {"event_ticker": "E1", "points": [[100, 0.10, 0.10, 0.09, 0.11, 0.1, 0.1, 0.1],
                                                       [200, 0.10, 0.10, 0.09, 0.11, 0.1, 0.1, 0.1]]},
                "M2": {"event_ticker": "E2", "points": [[100, 0.12, 0.12, 0.11, 0.13, 0.12, 0.12, 0.12],
                                                       [200, 0.12, 0.12, 0.11, 0.13, 0.12, 0.12, 0.12]]},
            }
            self._write(d, markets, hourly, {})
            out = backtest.hz1(backtest.load(d))
            self.assertEqual(out["stats"]["n"], 2)
            self.assertEqual(out["stats"]["win_rate"], 1.0)
            self.assertGreater(out["stats"]["net_roi"], 0)
            self.assertEqual(out["trades"][0]["side"], "NO")

    def test_hz2_continuation(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            closes = [0.5] * 70
            # a +0.12 jump then continuation up
            closes[10] = 0.62
            for i in range(11, 70):
                closes[i] = 0.62 + 0.002 * (i - 10)
            pts = [[100 + i, closes[i], closes[i], closes[i] - 0.01, closes[i] + 0.01,
                    closes[i], closes[i], closes[i]] for i in range(70)]
            markets = [{"ticker": "M1", "event_ticker": "E1", "result": "yes"}]
            self._write(d, markets, {}, {"M1": {"event_ticker": "E1", "points": pts}})
            out = backtest.hz2(backtest.load(d))
            self.assertGreaterEqual(out["n"], 1)
            self.assertGreater(out["rate"], 0.5)

    def test_hz4_calibration(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            markets, hourly = [], {}
            # 30 markets at mid 0.5 that settle exactly as priced -> calibrated
            for i in range(30):
                t = f"M{i}"
                markets.append({"ticker": t, "event_ticker": f"E{i}",
                                "result": "yes" if i % 2 else "no"})
                hourly[t] = {"event_ticker": f"E{i}",
                             "points": [[1, 0.5, 0.5, 0.4, 0.6, 0.5, 0.5, 0.5]]}
            self._write(d, markets, hourly, {})
            out = backtest.hz4(backtest.load(d))
            self.assertEqual(out["n"], 30)
            self.assertFalse(out["any_survives"])
            self.assertEqual(out["critique"]["status"], "pass")

    def test_hz5_forward_underdog(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            markets, hourly = [], {}
            for i in range(10):
                t = f"M{i}"
                markets.append({"ticker": t, "event_ticker": f"E{i}", "result": "yes"})
                hourly[t] = {"event_ticker": f"E{i}",
                             "points": [[1, 0.2, 0.2, 0.1, 0.3, 0.2, 0.2, 0.2]]}
            self._write(d, markets, hourly, {})
            out = backtest.hz5(backtest.load(d))
            self.assertEqual(out["stats"]["n"], 10)
            self.assertEqual(out["stats"]["win_rate"], 1.0)
            self.assertTrue(out["hypothesis"]["thresholds"]["forward_only"])

    def test_hz3_brier(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            markets = [{"ticker": "M1", "event_ticker": "E1", "result": "yes"},
                       {"ticker": "M2", "event_ticker": "E2", "result": "no"}]
            hourly = {
                "M1": {"event_ticker": "E1", "points": [[1, 0.6, 0.6, 0.5, 0.7, 0.6, 0.6, 0.6],
                                                       [2, 0.9, 0.9, 0.8, 1.0, 0.9, 0.9, 0.9]]},
                "M2": {"event_ticker": "E2", "points": [[1, 0.4, 0.4, 0.3, 0.5, 0.4, 0.4, 0.4],
                                                       [2, 0.1, 0.1, 0.0, 0.2, 0.1, 0.1, 0.1]]},
            }
            self._write(d, markets, hourly, {})
            out = backtest.hz3(backtest.load(d))
            self.assertEqual(out["n"], 2)
            self.assertLessEqual(out["brier_final"], out["brier_t0"])


class TestReportAndSite(unittest.TestCase):
    def test_report_and_site(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            markets = [{"ticker": "M1", "event_ticker": "E1", "result": "no"}]
            hourly = {"M1": {"event_ticker": "E1",
                             "points": [[1, 0.10, 0.10, 0.09, 0.11, 0.1, 0.1, 0.1]]}}
            (d / "markets.json").write_text(json.dumps({"markets": markets}))
            (d / "candles_hourly.json").write_text(json.dumps({"series": hourly}))
            (d / "candles_minute.json").write_text(json.dumps({"series": {}}))
            rep = report.build(d)
            self.assertIn("H-Z1", rep["results"])
            self.assertTrue(rep["ledger"]["verify"]["ok"])
            out = Path(td) / "site"
            built = build_site.build(d, out)
            self.assertEqual(len(built["pages"]), 5)
            for name in built["pages"]:
                html_str = (out / name).read_text()
                self.assertIn("stratlab", html_str)
            self.assertIn("entry_hash", (out / "trades.html").read_text())


if __name__ == "__main__":
    unittest.main()
