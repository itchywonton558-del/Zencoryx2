#!/usr/bin/env python3
"""Unit tests for Zencoryx2 pipeline (pure stdlib unittest, also pytest-compatible)."""

from __future__ import annotations

import base64
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import kalshi_client  # noqa: E402
import ledger  # noqa: E402
import model  # noqa: E402
import nba_ingest  # noqa: E402
import paper_trader  # noqa: E402
import settle_ledger  # noqa: E402
import validate_gates  # noqa: E402


class TestKalshiClient(unittest.TestCase):
    def test_fee_table_matches_july_2026_pdf(self) -> None:
        # Directly verified against https://kalshi.com/docs/kalshi-fee-schedule.pdf page 3
        self.assertEqual(kalshi_client.calculate_fee(0.01, 100, "taker", "KXNBAGAME"), 0.07)
        self.assertEqual(kalshi_client.calculate_fee(0.05, 100, "taker", "KXNBAGAME"), 0.34)
        self.assertEqual(kalshi_client.calculate_fee(0.10, 100, "taker", "KXNBAGAME"), 0.63)
        self.assertEqual(kalshi_client.calculate_fee(0.25, 100, "taker", "KXNBAGAME"), 1.32)
        self.assertEqual(kalshi_client.calculate_fee(0.50, 100, "taker", "KXNBAGAME"), 1.75)
        self.assertEqual(kalshi_client.calculate_fee(0.75, 100, "taker", "KXNBAGAME"), 1.32)
        self.assertEqual(kalshi_client.calculate_fee(0.99, 100, "taker", "KXNBAGAME"), 0.07)

    def test_maker_and_kxmve_multipliers(self) -> None:
        # NBA maker M=1, KXMVE maker M=2, KXBTCY M=0
        self.assertEqual(kalshi_client.calculate_fee(0.50, 100, "maker", "KXNBAGAME"), 0.44)
        self.assertEqual(kalshi_client.calculate_fee(0.50, 100, "maker", "KXMVE"), 0.88)
        self.assertEqual(kalshi_client.calculate_fee(0.50, 100, "taker", "KXBTCY"), 0.00)
        self.assertEqual(kalshi_client.calculate_fee(0.50, 100, "maker", "DEFAULT_UNKNOWN"), 0.00)

    def test_sign_message_strips_query_string(self) -> None:
        msg = kalshi_client.build_sign_message("1700000000000", "get", "/trade-api/v2/portfolio/orders?limit=5&status=open")
        self.assertEqual(msg, "1700000000000GET/trade-api/v2/portfolio/orders")

    def test_ed25519_sign_roundtrip(self) -> None:
        # Generate ephemeral Ed25519 key pair via Node and verify signature produced by kalshi_client
        gen = subprocess.run(
            ["node", "-e", "const c=require('crypto'); const {privateKey,publicKey}=c.generateKeyPairSync('ed25519'); console.log(JSON.stringify({priv:privateKey.export({type:'pkcs8',format:'pem'}),pub:publicKey.export({type:'spki',format:'pem'})}));"],
            capture_output=True, text=True, check=True,
        )
        pair = json.loads(gen.stdout)
        msg = kalshi_client.build_sign_message("1765867000000", "GET", "/trade-api/v2/portfolio/balance?foo=bar")
        sig_b64 = kalshi_client.sign_message_pem(pair["priv"], msg)
        self.assertEqual(len(base64.b64decode(sig_b64)), 64)
        verify = subprocess.run(
            ["node", "-e", "const c=require('crypto'); const d=JSON.parse(require('fs').readFileSync(0,'utf8')); const ok=c.verify(null,Buffer.from(d.msg,'utf8'),c.createPublicKey(d.pub),Buffer.from(d.sig,'base64')); console.log(ok?'OK':'FAIL');"],
            input=json.dumps({"msg": msg, "pub": pair["pub"], "sig": sig_b64}),
            text=True, capture_output=True, check=True,
        )
        self.assertEqual(verify.stdout.strip(), "OK")

    def test_orderbook_implied_ask_and_vwap(self) -> None:
        ob = kalshi_client.summarize_orderbook({
            "yes_dollars": [["0.50", 100], ["0.49", 200]],
            "no_dollars": [["0.48", 50], ["0.47", 150]],
        })
        self.assertAlmostEqual(ob.best_yes_bid, 0.50)
        self.assertAlmostEqual(ob.best_yes_ask, 0.52)
        self.assertAlmostEqual(ob.spread, 0.02)
        vwap, filled = kalshi_client.estimate_fill_vwap([(0.52, 50), (0.53, 150)], 100)
        self.assertEqual(filled, 100)
        self.assertAlmostEqual(vwap, 0.525)


class TestQuantitativeModel(unittest.TestCase):
    def test_haversine_distance_reasonable(self) -> None:
        # SAS Frost Bank Center -> TOR Scotiabank Arena (~1,420 mi)
        d = model.haversine_miles(29.4270, -98.4375, 43.6435, -79.3791)
        self.assertGreater(d, 1350.0)
        self.assertLess(d, 1500.0)
        # Same arena = 0
        self.assertEqual(model.haversine_miles(42.3662, -71.0621, 42.3662, -71.0621), 0.0)

    def test_bivariate_copula_vs_naive(self) -> None:
        zero = model.parlay_joint_prob(0.55, 0.50, 0.0)
        pos = model.parlay_joint_prob(0.55, 0.50, 0.35)
        neg = model.parlay_joint_prob(0.55, 0.50, -0.35)
        self.assertAlmostEqual(zero["correlated_joint"], zero["naive_product"], places=3)
        self.assertGreater(pos["correlated_joint"], pos["naive_product"])
        self.assertLess(neg["correlated_joint"], neg["naive_product"])

    def test_kelly_sizing_respects_fees_and_cap(self) -> None:
        self.assertEqual(paper_trader.fractional_kelly_contracts(0.51, 0.50, 1000, 0.02), 0)
        c = paper_trader.fractional_kelly_contracts(0.62, 0.50, 1000, 0.0175, kelly_mult=0.25, max_contracts=10)
        self.assertGreater(c, 0)
        self.assertLessEqual(c, 10)

    def test_model_outputs_surface_split_and_gates(self) -> None:
        out = model.generate_model_outputs()
        self.assertEqual(out["summary_counts"]["dec16_games"], 13)
        self.assertEqual(out["summary_counts"]["bets_unlocked_count"], 0)
        self.assertTrue(out["metadata"]["surface_split_enforced"])
        for row in out["surfaces"]["projection"]:
            self.assertEqual(row["surface"], "projection")
            self.assertAlmostEqual(
                row["model_total_poss_ppp"],
                round(row["expected_possessions"] * (row["ppp_home"] + row["ppp_away"]), 2),
                places=1,
            )


class TestLedgerAndSettlement(unittest.TestCase):
    def test_ledger_detects_single_byte_tamper(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lp = Path(tmp) / "ledger.jsonl"
            ledger.append_entry({"event_type": "PRE_TIP_COMMIT", "nba_game_id": "1", "matchup": "A@B", "secondary_blended_prob_home": 0.55}, path=lp)
            ledger.append_entry({"event_type": "PRE_TIP_COMMIT", "nba_game_id": "2", "matchup": "C@D", "secondary_blended_prob_home": 0.60}, path=lp)
            self.assertTrue(ledger.verify_chain(lp)["valid"])
            # Tamper with probability
            tampered = lp.read_text(encoding="utf-8").replace("0.55", "0.56")
            lp.write_text(tampered, encoding="utf-8")
            self.assertFalse(ledger.verify_chain(lp)["valid"])

    def test_settlement_skips_pending_final(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            lp = tp / "ledger.jsonl"
            rp = tp / "roots.json"
            fp = tp / "finals.json"
            ledger.append_entry({"event_type": "PRE_TIP_COMMIT", "nba_game_id": "G1", "matchup": "A@B", "secondary_blended_prob_home": 0.60}, path=lp)
            ledger.append_entry({"event_type": "PRE_TIP_COMMIT", "nba_game_id": "G2", "matchup": "C@D", "secondary_blended_prob_home": 0.50}, path=lp)
            fp.write_text(json.dumps({
                "games": [
                    {"nba_game_id": "G1", "date": "2026-12-16", "home_score": 110, "away_score": 100, "home_q": [25, 30, 25, 30], "away_q": [20, 30, 25, 25], "status": "VERIFIED_FINAL", "source_url": "https://www.nba.com"},
                    {"nba_game_id": "G2", "date": "2026-12-16", "home_score": None, "away_score": None, "home_q": None, "away_q": None, "status": "PENDING_OFFICIAL_FINAL", "source_url": "https://www.nba.com"},
                ]
            }), encoding="utf-8")
            res = settle_ledger.settle_pending(finals_path=fp, ledger_path=lp, roots_path=rp)
            self.assertEqual(res["newly_settled"], 1)
            self.assertTrue(res["roots"]["valid"])

    def test_injury_diff_detects_status_change(self) -> None:
        prev = [{"game_date": "2026-12-15", "team": "POR", "player": "Lillard, Damian", "status": "Doubtful"}]
        curr = [
            {"game_date": "2026-12-15", "team": "POR", "player": "Lillard, Damian", "status": "Out"},
            {"game_date": "2026-12-16", "team": "BKN", "player": "Sharpe, Day'Ron", "status": "Probable"},
        ]
        diff = nba_ingest.diff_injury_entries(prev, curr)
        self.assertEqual(len(diff), 2)
        types = {d["player"]: d["change_type"] for d in diff}
        self.assertEqual(types["Lillard, Damian"], "STATUS_CHANGED")
        self.assertEqual(types["Sharpe, Day'Ron"], "ADDED")

    def test_repo_contains_zero_secrets(self) -> None:
        self.assertEqual(validate_gates.scan_for_secrets(), [])


if __name__ == "__main__":
    unittest.main()
