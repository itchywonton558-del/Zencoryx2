import json
import math
import tempfile
import unittest
from datetime import date
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nba_lab import injuries, kalshi, ledger, paper, prereg, stats, validation  # noqa: E402


class LedgerTests(unittest.TestCase):
    def test_chain_verifies_and_detects_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "l.jsonl"
            ledger.append(p, "pick", {"a": 1})
            ledger.append(p, "pick", {"a": 2})
            self.assertTrue(ledger.verify(p)["ok"])
            lines = [json.loads(x) for x in p.read_text().splitlines()]
            lines[0]["payload"]["a"] = 9
            p.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
            self.assertFalse(ledger.verify(p)["ok"])


class PreregTests(unittest.TestCase):
    def spec(self, **kw):
        s = {"strategy_id": "s1", "hypothesis": "h", "signal": "x", "thresholds": {"edge": 0.05},
             "universe": "NBA open markets", "settlement_rule": "official market result (yes/no)",
             "bet_types": ["single"], "min_oos_bets": 200, "sources": ["https://docs.kalshi.com"]}
        s.update(kw)
        return s

    def test_freeze_and_refuse_edit(self):
        with tempfile.TemporaryDirectory() as d:
            prereg.freeze(self.spec(), Path(d))
            self.assertTrue(prereg.verify_frozen(Path(d) / "s1.json"))
            with self.assertRaises(FileExistsError):
                prereg.freeze(self.spec(), Path(d))
            rec = json.loads((Path(d) / "s1.json").read_text())
            rec["spec"]["thresholds"]["edge"] = 0.01
            (Path(d) / "s1.json").write_text(json.dumps(rec))
            self.assertFalse(prereg.verify_frozen(Path(d) / "s1.json"))
            self.assertFalse(prereg.may_bet("s1", Path(d), gates_passed=True)[0])

    def test_missing_fields_rejected(self):
        self.assertTrue(prereg.validate({"strategy_id": "x"}))


try:
    import cryptography  # noqa: F401
    HAS_CRYPTO = True
except ImportError:
    HAS_CRYPTO = False


@unittest.skipUnless(HAS_CRYPTO, "cryptography not installed (install requirements.txt)")
class KalshiTests(unittest.TestCase):
    def test_pem_or_bare_der_key_loads_and_signs(self):
        # Synthetic Ed25519 key generated for the test only (not the user's key).
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        k = Ed25519PrivateKey.generate()
        der = k.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption())
        import base64
        loaded = kalshi.load_private_key(base64.b64encode(der).decode())
        self.assertEqual(kalshi.sign(loaded, "1", "GET", "/trade-api/v2/x?y=1"),
                         kalshi.sign(k, "1", "GET", "/trade-api/v2/x"))

    def test_orderbook_yes_ask_from_no_bid(self):
        resp = {"orderbook_fp": {"yes_dollars": [["0.1500", "100.00"], ["0.2000", "5.00"]],
                                 "no_dollars": [["0.7000", "30.00"], ["0.6500", "10.00"]]}}
        book = kalshi.parse_orderbook(resp)
        self.assertEqual(book["yes_bids"][0], (0.2, 5.0))
        asks = kalshi.yes_ask_levels(book)
        self.assertEqual(asks[0], (0.3, 30.0))
        liq = kalshi.liquidity_summary(book)
        self.assertEqual(liq["spread"], round(0.3 - 0.2, 4))

    def test_paper_fill_respects_depth_and_limit(self):
        book = {"yes_bids": [], "no_bids": [(0.7, 30.0), (0.65, 10.0)]}
        r = paper.simulate_buy_yes(book, size=50, limit_price=0.35, fee_per_contract=0.0)
        # yes asks: 0.30 x30 and 0.35 x10; both within limit 0.35; 50 requested -> 40 filled, 10 unfilled
        self.assertEqual(r["filled"], 40)
        self.assertEqual(r["unfilled"], 10)
        with self.assertRaises(ValueError):
            paper.simulate_buy_yes(book, 1, 0.5, fee_per_contract=None)


class StatsTests(unittest.TestCase):
    def test_luck_z(self):
        r = stats.luck_z(50, [0.5] * 100)
        self.assertEqual(r["z"], 0.0)
        self.assertFalse(r["outside_noise_band"])
        self.assertTrue(stats.luck_z(70, [0.5] * 100)["outside_noise_band"])

    def test_rest_flags(self):
        d = stats.dates_from_iso(["2026-01-01", "2026-01-02", "2026-01-04", "2026-01-05"])
        f = stats.rest_flags(d)
        self.assertTrue(f[1]["back_to_back"])
        self.assertEqual(f[2]["days_rest"], 1)
        self.assertTrue(f[3]["three_in_four"])

    def test_parlay_naive_vs_correlated(self):
        r = stats.parlay_probability(0.6, 0.6, rho=0.1)
        self.assertGreater(r["correlated_joint"], r["naive_joint"])
        self.assertIsNone(stats.parlay_probability(0.6, 0.6, None)["correlated_joint"])

    def test_total_is_possessions_times_ppp(self):
        t = stats.expected_total(100, 1.1, 1.1, 1.1, 1.1, 1.1)
        self.assertAlmostEqual(t, 220.0)

    def test_minutes_redistribution_conserves_share(self):
        roster = [{"player": f"p{i}", "minutes_share": 0.1} for i in range(10)]
        r = stats.minutes_redistribution(roster, {"p0"})
        self.assertAlmostEqual(sum(r["replacement_shares"].values()), 1.0, places=3)

    def test_blend_weight_in_range(self):
        r = stats.market_blend_weight([0.4, 0.6, 0.5, 0.7], [0.45, 0.55, 0.5, 0.65], [0, 1, 1, 1])
        self.assertTrue(0 <= r["market_weight"] <= 1)

    def test_pythag(self):
        self.assertAlmostEqual(stats.pythag_win_prob(110, 110), 0.5)

    def test_home_pin(self):
        self.assertEqual(stats.pinned_home_win_rate(60, 100), 0.6)


class ValidationTests(unittest.TestCase):
    def test_gates_fail_without_sample(self):
        r = validation.evaluate([{"ret": 0.1, "oos": True}], min_bets=200, oos_flag=True,
                                luck_ok=True, provenance_ok=True, prereg_ok=True)
        self.assertFalse(r["passed"])

    def test_bh(self):
        q = validation.benjamini_hochberg({"a": 0.01, "b": 0.04, "c": 0.5})
        self.assertLessEqual(q["a"], 0.03 + 1e-9)


class InjuryTests(unittest.TestCase):
    def test_url_pattern_matches_official(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        dt = datetime(2026, 12, 16, 0, 15, tzinfo=ZoneInfo("America/New_York"))
        self.assertEqual(injuries.report_url(dt),
                         "https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-12-16_12_15AM.pdf")

    def test_diff(self):
        d = injuries.diff_reports(["a", "b", "c"], ["a", "B", "c", "d"])
        self.assertTrue(d["changed"])
        self.assertIn("B", d["added_lines"])
        self.assertIn("b", d["removed_lines"])


if __name__ == "__main__":
    unittest.main()


class MoveTests(unittest.TestCase):
    def test_detects_only_moves_at_or_above_threshold(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("run_job", Path(__file__).resolve().parents[1] / "scripts" / "run_job.py")
        rj = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rj)
        rows = [
            {"ts": "t1", "ticker": "A", "last": 0.40},
            {"ts": "t2", "ticker": "A", "last": 0.50},   # +0.10 -> flagged
            {"ts": "t3", "ticker": "A", "last": 0.55},   # +0.05 -> not flagged
            {"ts": "t4", "ticker": "A", "last": 0.44},   # -0.11 -> flagged
        ]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.jsonl"
            p.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
            moves = rj.detect_moves(p)
        self.assertEqual([m["ts"] for m in moves], ["t2", "t4"])
        self.assertTrue(all(m["attribution"].startswith("UNATTRIBUTED") for m in moves))
