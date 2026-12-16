"""Comprehensive unittest/pytest-compatible test suite for Zencoryx2 NBA Decision Lab."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.detect_jumps import detect_price_jumps
from scripts.features import (
    compute_measured_hca,
    compute_team_luck_z,
    haversine_miles,
    redistribute_minutes,
    wilson_ci,
)
from scripts.kalshi_client import build_presign_text, normalize_orderbook_fp
from scripts.ledger import append_record, can_settle_game, settle_from_official_finals, verify_chain
from scripts.models import estimate_game, evaluate_bet_gates, price_parlay
from scripts.nba_ingest import diff_injury_snapshots, parse_injury_markdown_rows


class TestKalshiClient(unittest.TestCase):
    def test_presign_strips_query_string(self) -> None:
        text = build_presign_text(1703123456789, "get", "/trade-api/v2/portfolio/orders?limit=5&status=resting")
        self.assertEqual(text, "1703123456789GET/trade-api/v2/portfolio/orders")

    def test_orderbook_fp_reciprocal(self) -> None:
        ob = normalize_orderbook_fp(
            {
                "yes_dollars": [["0.48", "100"], ["0.50", "250"]],
                "no_dollars": [["0.45", "120"], ["0.47", "300"]],
            }
        )
        self.assertEqual(ob["best_yes_bid"], 0.50)
        # NO bid 0.47 implies YES ask 0.53
        self.assertEqual(ob["best_yes_ask"], 0.53)
        self.assertAlmostEqual(ob["spread"], 0.03, places=4)
        self.assertAlmostEqual(ob["mid"], 0.515, places=4)


class TestInjuryIngest(unittest.TestCase):
    def test_continuation_rows_merged_across_page_break(self) -> None:
        md = """
| Game Date | Game Time | Matchup | Team | Player Name | Current Status | Reason |
|---|---|---|---|---|---|---|
| 12/16/2026 | 07:30 (ET) | SAS@TOR | Toronto Raptors | Murray-Boyles, Collin | Questionable | Injury/Illness - Left Shin / Tibia |
| Contusion |
| 12/16/2026 | 07:00 (ET) | CLE@ORL | Cleveland Cavaliers | | | NOT YET SUBMITTED |
"""
        rows = parse_injury_markdown_rows(md)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["team"], "TOR")
        self.assertIn("Contusion", rows[0]["reason"] or "")
        self.assertEqual(rows[1]["status"], "NOT YET SUBMITTED")

    def test_diff_detects_champagnie_spelling_drift(self) -> None:
        prev = {
            "revision_time_et": "prev",
            "entries": [{"game_date": "2026-12-16", "matchup": "WAS@BOS", "team": "WAS", "player": "Champagnie, Justin", "status": "Out"}],
        }
        curr = {
            "revision_time_et": "curr",
            "entries": [{"game_date": "2026-12-16", "matchup": "WAS@BOS", "team": "WAS", "player": "Champagne, Justin", "status": "Out"}],
        }
        diff = diff_injury_snapshots(prev, curr)
        self.assertEqual(len(diff["spelling_anomalies"]), 1)
        self.assertEqual(len(diff["added_players"]), 0)
        self.assertEqual(len(diff["removed_players"]), 0)


class TestFeaturesAndModels(unittest.TestCase):
    def test_haversine_sanity_bos_to_lal(self) -> None:
        # TD Garden to Crypto.com Arena ~ 2,596 mi
        d = haversine_miles(42.366303, -71.062228, 34.043056, -118.267222)
        self.assertTrue(2550 <= d <= 2650, f"Unexpected distance: {d}")

    def test_measured_hca_and_wilson_ci(self) -> None:
        lo, hi = wilson_ci(60, 100)
        self.assertTrue(0.49 < lo < 0.60 < hi < 0.70)
        teams = json.loads((ROOT / "data" / "team_stats.json").read_text(encoding="utf-8"))["teams"]
        hca = compute_measured_hca(teams)
        self.assertTrue(0.45 < hca["measured_home_win_rate"] < 0.70)
        self.assertGreater(hca["total_home_games"], 300)

    def test_luck_z_score_flags_outlier(self) -> None:
        outlier = {"team": "TEST", "gp": 30, "w": 24, "pts": 110.0, "opp_pts": 115.0}
        res = compute_team_luck_z(outlier)
        self.assertTrue(res["outside_noise_band"])
        self.assertGreater(res["luck_z"], 1.96)

    def test_minutes_redistribution_sums_to_240(self) -> None:
        pl = json.loads((ROOT / "data" / "player_logs.json").read_text(encoding="utf-8"))
        out = redistribute_minutes(pl["bos_roster_traditional"]["players"], {"Derrick White"})
        self.assertAlmostEqual(out["projected_minutes_sum"], 240.0, delta=0.5)
        self.assertGreater(out["absent_minutes_pool"], 25.0)

    def test_two_estimators_and_parlay_rho_null(self) -> None:
        teams = {t["team"]: t for t in json.loads((ROOT / "data" / "team_stats.json").read_text(encoding="utf-8"))["teams"]}
        res = estimate_game(
            teams["WAS"], teams["BOS"], 114.5, 99.5, 2.0, {"is_b2b": False, "travel_miles": 400}, {"is_b2b": False, "travel_miles": 0}
        )
        self.assertGreater(res["estimator_a_efficiency"]["home_win_prob"], 0.70)
        self.assertGreater(res["estimator_b_scoring_record"]["home_win_prob"], 0.70)
        self.assertIn(res["disagreement_headline"]["signal_band"], ("LOW", "MEDIUM", "HIGH"))
        p_null = price_parlay(0.6, 0.7, rho=None)
        self.assertIsNone(p_null["measured_rho"])
        self.assertAlmostEqual(p_null["naive_product"], 0.42, places=4)
        p_pos = price_parlay(0.6, 0.7, rho=0.5)
        self.assertGreater(p_pos["rho_adjusted_prob"], p_pos["naive_product"])

    def test_bet_gate_fails_closed(self) -> None:
        gate = evaluate_bet_gates(False, False, True, True, has_live_kalshi_quote=False, has_oos_log_loss=False, key_rotated=False)
        self.assertFalse(gate["allowed"])
        self.assertEqual(gate["status"], "BLOCKED")
        self.assertGreaterEqual(len(gate["blockers"]), 3)


class TestLedgerAndJumps(unittest.TestCase):
    def test_ledger_detects_tampering(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "ledger.jsonl"
            append_record(lp, "GENESIS", {"a": 1}, "2026-12-16T00:00:00Z")
            append_record(lp, "STAMP", {"b": 2}, "2026-12-16T00:01:00Z")
            self.assertTrue(verify_chain(lp)["valid"])
            # Tamper payload byte
            tampered = lp.read_text(encoding="utf-8").replace('"b":2', '"b":9')
            lp.write_text(tampered, encoding="utf-8")
            self.assertFalse(verify_chain(lp)["valid"])

    def test_settlement_refuses_in_progress_and_bad_quarters(self) -> None:
        in_prog = {"game_id": "0022600367", "away": "DEN", "home": "POR", "status": "in_progress", "away_score": 115, "home_score": 103}
        ok, reason = can_settle_game(in_prog)
        self.assertFalse(ok)
        self.assertIn("in_progress", reason)

        bad_q = {
            "game_id": "BAD",
            "away": "SAS",
            "home": "CLE",
            "status": "Final",
            "away_score": 117,
            "home_score": 113,
            "quarter_scores": {"away": [34, 31, 24, 38], "home": [34, 25, 28, 26]},
        }
        ok2, _ = can_settle_game(bad_q)
        self.assertFalse(ok2)

        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "ledger.jsonl"
            games_doc = json.loads((ROOT / "data" / "games.json").read_text(encoding="utf-8"))
            res = settle_from_official_finals(lp, games_doc, "2026-12-16T07:00:00Z")
            self.assertNotIn("0022600367", res["settled_game_ids"])
            self.assertIn("0022600366", res["settled_game_ids"])
            self.assertEqual(len(res["refused"]), 1)

    def test_jump_detector_marks_context_only(self) -> None:
        pts = [{"ts": 100, "price": 0.50}, {"ts": 200, "price": 0.62}, {"ts": 300, "price": 0.60}]
        ev = [{"ts": 210, "title": "Injury update", "source_url": "https://www.nba.com/players/injury-report"}]
        jumps = detect_price_jumps(pts, threshold=0.10, context_events=ev, match_window_seconds=60)
        self.assertEqual(len(jumps), 1)
        self.assertAlmostEqual(jumps[0]["delta"], 0.12, places=4)
        self.assertEqual(jumps[0]["context"][0]["relation"], "context_only_not_causation")


if __name__ == "__main__":
    unittest.main()
