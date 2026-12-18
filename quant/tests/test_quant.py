"""Stdlib unittest suite for Zencoryx2 quant/ pipeline, safety guards, and generated artifacts."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
QUANT = ROOT / "quant"
sys.path.insert(0, str(QUANT))

from pipeline.demo_executor import build_sign_message, evaluate_order_guard, verify_demo_base_url  # noqa: E402
from pipeline.math_utils import (  # noqa: E402
    GENESIS_HASH,
    brier_score,
    build_ledger_entry,
    date_block_bootstrap,
    frechet_bounds,
    gaussian_copula_joint,
    haversine_miles,
    holm_bonferroni,
    kalshi_maker_fee,
    kalshi_taker_fee,
    log_loss,
    verify_ledger_chain,
    wilson_ci,
)


class TestMathUtils(unittest.TestCase):
    def test_kalshi_fees_exact_rounding(self) -> None:
        self.assertEqual(kalshi_taker_fee(0.50, 1.0, 1.0), 0.0175)
        self.assertEqual(kalshi_taker_fee(0.50, 1.0, 2.0), 0.0350)
        self.assertEqual(kalshi_maker_fee(0.50, 1.0, 1.0), 0.0044)
        self.assertEqual(kalshi_taker_fee(0.0, 10.0), 0.0)
        self.assertEqual(kalshi_taker_fee(1.0, 10.0), 0.0)
        # 0.07 * 0.15 * 0.85 = 0.008925 -> rounds UP to 0.0090
        self.assertEqual(kalshi_taker_fee(0.15, 1.0, 1.0), 0.0090)

    def test_wilson_and_haversine(self) -> None:
        lo, hi = wilson_ci(194, 381)
        self.assertIsNotNone(lo)
        self.assertTrue(0.45 < lo < 0.5092 < hi < 0.57)
        # NYC to LAX ~ 2,446 statute miles
        d = haversine_miles(40.7505, -73.9934, 34.0430, -118.2673)
        self.assertTrue(2400 < d < 2500)

    def test_gaussian_copula_and_frechet_bounds(self) -> None:
        self.assertAlmostEqual(gaussian_copula_joint(0.5, 0.5, 0.0), 0.25, places=6)
        self.assertAlmostEqual(gaussian_copula_joint(0.4, 0.6, 0.0), 0.24, places=6)
        pos_joint = gaussian_copula_joint(0.5, 0.5, 0.6834)
        neg_joint = gaussian_copula_joint(0.5, 0.5, -0.50)
        lo, hi = frechet_bounds(0.5, 0.5)
        self.assertTrue(0.25 < pos_joint < hi)
        self.assertTrue(lo < neg_joint < 0.25)

    def test_holm_and_scores(self) -> None:
        adj = holm_bonferroni([0.04, 0.001, 0.20])
        self.assertEqual(adj[1], 0.003)
        self.assertEqual(adj[0], 0.08)
        self.assertEqual(adj[2], 0.20)
        self.assertAlmostEqual(brier_score([0.5, 0.5], [1, 0]), 0.25, places=6)
        self.assertAlmostEqual(log_loss([0.5, 0.5], [1, 0]), 0.693147, places=5)

    def test_date_block_bootstrap_deterministic(self) -> None:
        data = {"2026-12-01": [0.05, 0.02], "2026-12-02": [0.01, 0.03], "2026-12-03": [-0.01, 0.04]}
        r1 = date_block_bootstrap(data, lambda xs: sum(xs) / len(xs), rounds=300, seed=42)
        r2 = date_block_bootstrap(data, lambda xs: sum(xs) / len(xs), rounds=300, seed=42)
        self.assertEqual(r1, r2)

    def test_ledger_integrity_and_tamper_detection(self) -> None:
        e0 = build_ledger_entry(GENESIS_HASH, 0, "PREREG", "2026-12-16T00:00:00Z", {"id": "Q-H1"})
        e1 = build_ledger_entry(e0["entry_hash"], 1, "SEAL", "2026-12-16T01:00:00Z", {"p": 0.52})
        self.assertTrue(verify_ledger_chain([e0, e1])["ok"])
        tampered = dict(e1)
        tampered["payload"] = {"p": 0.99}
        self.assertFalse(verify_ledger_chain([e0, tampered])["ok"])


class TestDemoExecutorGuards(unittest.TestCase):
    def test_signing_message_strips_query_and_prefixes(self) -> None:
        msg = build_sign_message("1700000000000", "get", "/portfolio/orders?limit=5", "")
        self.assertEqual(msg, b"1700000000000GET/trade-api/v2/portfolio/orders")

    def test_rejects_production_host(self) -> None:
        with self.assertRaises(ValueError):
            verify_demo_base_url("https://api.elections.kalshi.com/trade-api/v2")
        self.assertTrue(verify_demo_base_url("https://external-api.demo.kalshi.co/trade-api/v2").startswith("https://"))

    def test_fail_closed_locked_surface_and_caps(self) -> None:
        res = evaluate_order_guard(
            ticker="KXNBAGAME-26DEC16WASBOS-BOS",
            side="yes",
            count=25,
            limit_price_dollars=0.80,
            strategy_id="Q-H1",
            gate_status={"bet_surface": "LOCKED"},
            execute_demo=True,
            env={},
        )
        self.assertFalse(res.allowed)
        self.assertGreaterEqual(len(res.reasons), 4)

    def test_dry_run_never_places_even_when_unlocked(self) -> None:
        res = evaluate_order_guard(
            ticker="KXNBAGAME-26DEC16WASBOS-BOS",
            side="yes",
            count=1,
            limit_price_dollars=0.40,
            strategy_id="Q-H1",
            gate_status={"bet_surface": "UNLOCKED"},
            execute_demo=False,
            env={"ALLOW_DEMO_TRADES": "1", "KALSHI_DEMO_KEY_ID": "abc", "KALSHI_DEMO_PRIVATE_KEY_PEM": "xyz"},
        )
        self.assertFalse(res.allowed)
        self.assertEqual(res.mode, "dry_run")


class TestGeneratedArtifacts(unittest.TestCase):
    def test_forensic_official_reconciliation(self) -> None:
        audit = json.loads((QUANT / "data/forensic_audit.json").read_text())
        s = audit["summary"]
        official_games = len(json.loads((ROOT / "nbaref/data/results.json").read_text())["verified"])
        self.assertEqual(s["matched_games_vs_official"], official_games)
        self.assertEqual(s["matched_markets_vs_official"], 2 * official_games)
        self.assertEqual(s["winner_mismatches_vs_official"], 0)
        self.assertGreaterEqual(s["premature_settlement_games"], 3)

    def test_walkforward_beats_baseline_and_stays_locked(self) -> None:
        wf = json.loads((QUANT / "data/walkforward.json").read_text())
        self.assertGreaterEqual(wf["oos_sample"]["games"], 300)
        ll_base = wf["model_table"][1]["log_loss"]
        ll_e1 = wf["model_table"][2]["log_loss"]
        ll_e2 = wf["model_table"][3]["log_loss"]
        self.assertLess(ll_e1, ll_base)
        self.assertLess(ll_e2, ll_base)
        gates = json.loads((QUANT / "data/gates.json").read_text())
        self.assertEqual(gates["bet_surface"], "LOCKED")
        self.assertTrue(gates["ledger_verify"]["ok"])

    def test_rotations_reconcile_240_and_phi_refused(self) -> None:
        slate = json.loads((QUANT / "data/slate_projections.json").read_text())
        self.assertEqual(len(slate["projections_dec16"]), 13)
        for r in slate["rotation_redistribution"]:
            self.assertAlmostEqual(r["total_proj_min"], 240.0, places=1)
        phi_rows = [x for x in slate["projections_dec17_18"] if "PHI" in x["matchup"]]
        self.assertTrue(phi_rows and all(x["luck_band_refused"] for x in phi_rows))

    def test_site_check_passes(self) -> None:
        proc = subprocess.run([sys.executable, str(QUANT / "scripts/check_site.py")], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
