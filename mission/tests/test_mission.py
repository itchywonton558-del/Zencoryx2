"""Mission pipeline tests (stdlib unittest; no network, no secrets)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve()
MISSION = HERE.parents[1]
ROOT = MISSION.parent
sys.path.insert(0, str(MISSION / "pipeline"))

import build as mission_build  # noqa: E402
import kalshi_live  # noqa: E402


ARENAS = {
    "BOS": {"lat": 42.366303, "lon": -71.062228},
    "WAS": {"lat": 38.898056, "lon": -77.020833},
    "NYK": {"lat": 40.7505, "lon": -73.9934},
}
GAMES = [
    {"game_id": "g1", "date": "2026-12-14", "away": "WAS", "home": "BOS"},
    {"game_id": "g2", "date": "2026-12-15", "away": "BOS", "home": "NYK"},
    {"game_id": "g3", "date": "2026-12-16", "away": "WAS", "home": "BOS"},
]


class TestMathAndFeatures(unittest.TestCase):
    def test_fee_formula_taker(self):
        self.assertAlmostEqual(mission_build.fee_dollars(0.50, 100), 1.75, places=6)
        self.assertEqual(mission_build.fee_dollars(0.50, 0), 0.0)
        self.assertEqual(mission_build.fee_dollars(1.0, 10), 0.0)

    def test_haversine_same_and_far(self):
        self.assertAlmostEqual(mission_build.haversine_miles(42.36, -71.06, 42.36, -71.06), 0.0, places=6)
        self.assertGreater(mission_build.haversine_miles(42.36, -71.06, 38.89, -77.02), 350)

    def test_rest_b2b_and_travel_recomputed(self):
        # WAS played Dec 14 (@BOS) then Dec 16 (@BOS): 1 rest day, no travel.
        rt = mission_build.rest_travel(GAMES, ARENAS, "2026-12-16", "WAS", "BOS")
        self.assertEqual(rt["rest_days"], 1)
        self.assertFalse(rt["is_b2b"])
        self.assertEqual(rt["travel_miles"], 0.0)
        # BOS played Dec 15 (@NYK) then Dec 16 (@BOS): back-to-back, travel NYK->BOS.
        rt2 = mission_build.rest_travel(GAMES, ARENAS, "2026-12-16", "BOS", "BOS")
        self.assertTrue(rt2["is_b2b"])
        self.assertGreater(rt2["travel_miles"], 150)
        self.assertEqual(rt2["travel_from_arena_team"], "NYK")

    def test_jumps_threshold_and_resolution_exclusion(self):
        pts = {"T-1": [(1000, 0.50), (1060, 0.62), (1120, 0.63), (5000, 0.96), (5060, 0.0)]}
        jumps = mission_build.detect_jumps(pts)
        self.assertEqual(len(jumps), 1)
        self.assertAlmostEqual(jumps[0]["delta"], 0.12)
        self.assertEqual(jumps[0]["cause"], "UNVERIFIED")

    def test_parse_game_ticker_with_known_teams(self):
        teams = {"WAS", "BOS", "LAL", "DEN"}
        self.assertEqual(mission_build.parse_game_ticker("KXNBAGAME-26DEC16WASBOS-BOS", teams),
                         ("WAS", "BOS", "BOS"))

    def test_settle_win_loss_void_math(self):
        trade = {"contracts": 10, "price": 0.40, "fee_usd": 0.168, "side": "YES"}
        win = mission_build.settle_trade(trade, "yes")
        self.assertAlmostEqual(win["pnl_usd"], 10 * 0.6 - 0.168, places=6)
        loss = mission_build.settle_trade(trade, "no")
        self.assertAlmostEqual(loss["pnl_usd"], -(10 * 0.4) - 0.168, places=6)
        void = mission_build.settle_trade(trade, "no_result")
        self.assertEqual(void["status"], "VOID")
        self.assertIsNone(mission_build.settle_trade(trade, ""))


class TestGatesAndSignals(unittest.TestCase):
    def _trade(self, strat, status, pnl):
        return {"strategy": strat, "status": status, "pnl_usd": pnl, "fee_usd": 0.1,
                "stake_usd": 1.0, "signal_id": f"{strat}-{pnl}-{status}"}

    def test_gates_refuse_without_sample(self):
        gates = mission_build.evaluate_gates([], {"min_settled_trades": 10, "min_abs_z": 2.0})
        self.assertEqual(gates, {})

    def test_gates_refuse_lucky_small_sample(self):
        trades = [self._trade("M3_MODEL_VS_MARKET", "SETTLED_WIN", 5.0) for _ in range(3)]
        out = mission_build.evaluate_gates(trades, {"min_settled_trades": 10, "min_abs_z": 2.0})
        g = out["M3_MODEL_VS_MARKET"]
        self.assertFalse(g["publishable"])
        self.assertTrue(any("n_settled" in r for r in g["refusal_reasons"]))

    def test_gates_accept_only_with_n_z_and_profit(self):
        trades = [self._trade("M3_MODEL_VS_MARKET", "SETTLED_WIN", 4.0 if i % 4 else 1.0) for i in range(12)]
        out = mission_build.evaluate_gates(trades, {"min_settled_trades": 10, "min_abs_z": 2.0})
        g = out["M3_MODEL_VS_MARKET"]
        self.assertGreater(g["net_pnl_usd"], 0)
        self.assertGreater(abs(g["z_score"]), 2.0)
        self.assertTrue(g["publishable"])

    def test_signal_id_is_stable_across_quote_refreshes(self):
        first = mission_build.make_trade("M2_DEPTH_IMBALANCE", "KXNBAGAME-26DEC16WASBOS-BOS",
                                         "YES", 0.50, "2026-12-16T10:00:00Z")
        later = mission_build.make_trade("M2_DEPTH_IMBALANCE", "KXNBAGAME-26DEC16WASBOS-BOS",
                                         "YES", 0.48, "2026-12-16T10:30:00Z")
        self.assertEqual(first["signal_id"], later["signal_id"])
        self.assertNotEqual(first["quote_ts"], later["quote_ts"])

    def test_m3_blocked_by_luck_band(self):
        markets = [{"ticker": "KXNBAGAME-26DEC16PHIWAS-PHI", "series_ticker": "KXNBAGAME",
                    "yes_bid": 0.60, "yes_ask": 0.62, "no_bid": 0.38, "no_ask": 0.40, "mid": 0.61,
                    "yes_bid_size": 10, "yes_ask_size": 10, "updated_time": "2026-12-16T00:00:00Z"}]
        projections = [{"date": "2026-12-16", "away": "WAS", "home": "PHI", "matchup": "WAS@PHI",
                        "blend": {"home_win_prob": 0.85},
                        "rotation_availability": {"away": {"status": "0 Out"}, "home": {"status": "0 Out"}}}]
        luck = {"PHI": {"luck_z": 2.06}, "WAS": {"luck_z": 0.5}}  # PHI outside noise band
        prereg = mission_build.load_json(mission_build.PREREG)
        trades = mission_build.generate_signals(markets, {}, projections, luck, prereg)
        self.assertEqual([t for t in trades if t["strategy"] == "M3_MODEL_VS_MARKET"], [])


class TestLedger(unittest.TestCase):
    def test_fold_collapses_legacy_open_duplicates_without_mutating_chain(self):
        base = {"strategy": "M3_MODEL_VS_MARKET", "ticker": "KXNBAGAME-26DEC16WASBOS-BOS",
                "side": "YES", "status": "OPEN", "contracts": 20, "stake_usd": 10.0,
                "pnl_usd": None, "settled_at": None}
        first = dict(base, signal_id="legacy|one|10:00", quote_ts="10:00")
        duplicate = dict(base, signal_id="legacy|two|10:30", quote_ts="10:30")
        entries = []
        for seq, payload in enumerate((first, duplicate), start=1):
            prev = entries[-1]["entry_hash"] if entries else "0" * 64
            body = {"seq": seq, "prev_hash": prev, "kind": "paper_trade", "payload": payload}
            entries.append(dict(body, entry_hash=mission_build.sha256_hex(body)))
        original_hashes = [e["entry_hash"] for e in entries]
        folded, attempts = mission_build.fold_trades(entries)
        self.assertEqual(len(folded), 1)
        self.assertEqual(folded[0]["signal_id"], first["signal_id"])
        self.assertEqual(folded[0]["legacy_duplicate_count_collapsed"], 1)
        self.assertEqual(attempts, [])
        self.assertEqual([e["entry_hash"] for e in entries], original_hashes)
        self.assertTrue(mission_build.verify_ledger(entries)["ok"])

    def test_append_idempotent_and_tamper_detected(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "ledger.jsonl"
            trade = {"signal_id": "M1|T|YES", "strategy": "M1_JUMP_FADE"}
            self.assertEqual(mission_build.append_entries(path, [("paper_trade", trade)]), 1)
            self.assertEqual(mission_build.append_entries(path, [("paper_trade", trade)]), 0)
            entries = mission_build.read_ledger(path)
            self.assertTrue(mission_build.verify_ledger(entries)["ok"])
            entries[0]["payload"]["strategy"] = "TAMPERED"
            self.assertFalse(mission_build.verify_ledger(entries)["ok"])


class TestKalshiLiveSafety(unittest.TestCase):
    def test_no_credentials_no_order(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("KALSHI")}
        old = os.environ.copy()
        try:
            os.environ.clear(); os.environ.update(env)
            reason = kalshi_live.demo_gate_reason()
            self.assertIn("secrets_missing", reason)
        finally:
            os.environ.clear(); os.environ.update(old)

    def test_normalize_pem_bare_der(self):
        pem = kalshi_live.normalize_pem("aGVsbG8gd29ybGQ=")
        self.assertTrue(pem.startswith("-----BEGIN "))
        self.assertIn("aGVsbG8gd29ybGQ=", pem.replace("\n", ""))


class TestRealDashboardIntegration(unittest.TestCase):
    def test_dashboard_from_committed_snapshots(self):
        d = mission_build.build_dashboard(root=ROOT, persist=False)
        # Data-flow invariants, not data-pinned constants: rolling-slate refreshes
        # legitimately change these counts (the old ==13/==5/==10/==13 pins broke
        # CI on every data commit with no product regression behind them).
        self.assertGreaterEqual(d["counts"]["markets"], 60)
        self.assertGreaterEqual(d["counts"]["projections"], 1)
        self.assertGreaterEqual(d["counts"]["verified_finals"], 1)
        open_keys = [(t["strategy"], t["ticker"]) for t in d["portfolio_paper"]["open_trades"]]
        self.assertEqual(len(open_keys), len(set(open_keys)), "open portfolio violates frozen position cap")
        # counts must agree with the portfolio view they summarize
        self.assertEqual(d["counts"]["paper_open"], len(open_keys))
        self.assertGreaterEqual(d["counts"]["paper_open"] + d["counts"]["paper_settled"], 1)
        collapsed = sum(t.get("legacy_duplicate_count_collapsed", 0)
                        for t in d["portfolio_paper"]["open_trades"])
        self.assertEqual(d["counts"]["paper_legacy_open_duplicates_collapsed"], collapsed)
        self.assertGreaterEqual(collapsed, 0)
        for m in d["markets"]:
            self.assertTrue(m.get("source_url"), m.get("ticker"))
            self.assertTrue(m.get("topic"))
        for j in d["jumps"]:
            self.assertGreaterEqual(abs(j["delta"]), 0.10 - 1e-9)
            self.assertEqual(j["cause"], "UNVERIFIED")
        self.assertTrue(d["meta"]["ledger_verify"]["ok"])
        self.assertEqual(d["meta"]["preregistration_sha256"],
                         mission_build.sha256_hex(mission_build.load_json(mission_build.PREREG)))
        # Gates must be internally consistent: publishable requires n>=10 & net>0 & |z|>=2.
        for g in d["strategy_gates"].values():
            if g["publishable"]:
                self.assertGreaterEqual(g["n_settled"], 10)
                self.assertGreater(g["net_pnl_usd"], 0)
                self.assertGreaterEqual(abs(g["z_score"]), 2.0)
        # Minutes model must sum to 240 where claimed.
        for scen in (d["minutes_redistribution"] or {}).values():
            if isinstance(scen, dict) and scen.get("sums_to_240"):
                self.assertAlmostEqual(scen["projected_total_check"], 240.0, delta=0.5)
        # Injury banner carries revision + retrieval times.
        self.assertTrue(d["injury_banner"]["report_revision_et"])
        self.assertTrue(d["injury_banner"]["retrieved_at_utc"])

    def test_no_secret_material_in_mission_tree(self):
        marker = "BEGIN " + "PRIVATE KEY"
        chat_prefix = "MC4CAQAwBQYDK2VwBCIE" + "IP2Rm1"  # assembled: scanner must not match itself
        offenders = []
        for p in MISSION.rglob("*"):
            if p.is_file() and p.suffix in {".py", ".html", ".js", ".json", ".md", ".yml", ".jsonl", ".css"}:
                text = p.read_text(encoding="utf-8", errors="ignore")
                if marker in text or chat_prefix in text:
                    offenders.append(str(p.relative_to(ROOT)))
        self.assertEqual(offenders, [])

    def test_html_is_relative_and_self_contained(self):
        html = (MISSION / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="style.css"', html)
        self.assertIn('src="app.js"', html)
        self.assertNotIn("localhost", html)
        self.assertNotIn("127.0.0.1", html)
        self.assertNotIn('<script src="http', html)
        self.assertIn("Bet surface", html)
        self.assertIn("Projection surface", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
