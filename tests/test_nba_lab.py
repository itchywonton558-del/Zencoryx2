"""Comprehensive stdlib unittest suite for NBA Decision Lab (runs offline with zero external deps)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from nba_lab.features import compute_team_luck_table, haversine_miles  # noqa: E402
from nba_lab.injury_diff import diff_snapshots  # noqa: E402
from nba_lab.kalshi_client import (  # noqa: E402
    build_signing_message,
    detect_price_jumps,
    evaluate_validation_gates,
    fee_table_21_rows,
    load_demo_credentials,
    maker_fee_usd,
    orderbook_yes_ask_from_no_bids,
    simulate_paper_trades,
    taker_fee_usd,
)
from nba_lab.ledger import (  # noqa: E402
    append_sealed_record,
    settle_from_official_finals,
    verify_chain,
)
from nba_lab.models import (  # noqa: E402
    combine_estimators,
    compute_league_baselines,
    estimator_a_possessions_ppp,
    estimator_b_eb_boxscore,
    fit_market_anchor_weight,
    measure_pinned_hca,
    price_parlay_rho_vs_naive,
    redistribute_minutes,
)
from nba_lab.provenance import ProvenanceError, load_json, verify_all_datasets, verify_game_results  # noqa: E402


class TestProvenanceAndFeatures(unittest.TestCase):
    def test_full_dataset_provenance_passes(self) -> None:
        res = verify_all_datasets(ROOT / "data")
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(res["teams_verified"], 30)
        self.assertEqual(res["results"]["verified_finals"], 5)
        self.assertEqual(res["results"]["unsettled_rows"], 1)

    def test_freshness_gate_fails_on_stale_snapshot(self) -> None:
        future_now = datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc)
        with self.assertRaises(ProvenanceError):
            verify_all_datasets(ROOT / "data", max_age_hours=24.0, now_utc=future_now)

    def test_game_results_rejects_quarter_mismatch_and_unsettled_final(self) -> None:
        bad_q = {
            "retrieved_at_utc": "2026-12-16T06:50:00Z",
            "games": [{
                "game_id": "X1", "status": "FINAL", "verified_final": True,
                "final_away": 100, "final_home": 102,
                "quarters_away": [25, 25, 25, 20], "quarters_home": [25, 25, 25, 27],
                "source_url": "https://www.nba.com/game/x1",
            }],
        }
        with self.assertRaises(ProvenanceError):
            verify_game_results(bad_q)

        bad_live = {
            "retrieved_at_utc": "2026-12-16T06:50:00Z",
            "games": [{
                "game_id": "X2", "status": "IN_PROGRESS", "verified_final": False,
                "final_away": 115, "final_home": 103,
                "source_url": "https://www.nba.com/game/x2",
            }],
        }
        with self.assertRaises(ProvenanceError):
            verify_game_results(bad_live)

    def test_haversine_arena_distances(self) -> None:
        arenas = {a["abbr"]: a for a in load_json(ROOT / "data" / "arenas.json")["arenas"]}
        bos, lal, lac = arenas["BOS"], arenas["LAL"], arenas["LAC"]
        self.assertAlmostEqual(haversine_miles(bos["lat"], bos["lon"], bos["lat"], bos["lon"]), 0.0, places=5)
        bos_lal = haversine_miles(bos["lat"], bos["lon"], lal["lat"], lal["lon"])
        self.assertTrue(2580.0 < bos_lal < 2610.0, f"BOS-LAL unexpected distance: {bos_lal}")
        lal_lac = haversine_miles(lal["lat"], lal["lon"], lac["lat"], lac["lon"])
        self.assertTrue(6.0 < lal_lac < 12.0, f"Crypto-Intuit unexpected distance: {lal_lac}")

    def test_luck_z_score_flags_philadelphia(self) -> None:
        st = load_json(ROOT / "data" / "standings_2026-12-16.json")["teams"]
        tr = load_json(ROOT / "data" / "team_stats_traditional_2026-12-16.json")["teams"]
        op = load_json(ROOT / "data" / "team_stats_opponent_2026-12-16.json")["teams"]
        luck = {r["abbr"]: r for r in compute_team_luck_table(st, tr, op, z_band=1.65)}
        self.assertTrue(luck["PHI"]["outside_noise_band"])
        self.assertFalse(luck["PHI"]["strategy_eligible"])
        self.assertGreater(luck["PHI"]["luck_z"], 1.65)
        self.assertEqual(luck["PHI"]["direction"], "OVERPERFORMING")


class TestInjuryDiffAndModels(unittest.TestCase):
    def test_injury_diff_catches_typo_and_status_flip(self) -> None:
        prev = {
            "report_revision_et": "2026-12-16T00:00:00-05:00",
            "entries": [
                {"date": "2026-12-16", "matchup": "MIL@HOU", "team": "MIL", "player": "Markovic, Bogojlub", "status": "Out", "reason": "G League"},
                {"date": "2026-12-16", "matchup": "LAL@MIN", "team": "LAL", "player": "Doncic, Luka", "status": "Questionable", "reason": "Calf"},
            ],
        }
        curr = {
            "report_revision_et": "2026-12-16T01:15:00-05:00",
            "entries": [
                {"date": "2026-12-16", "matchup": "MIL@HOU", "team": "MIL", "player": "Markovic, Bogoljub", "status": "Out", "reason": "G League"},
                {"date": "2026-12-16", "matchup": "LAL@MIN", "team": "LAL", "player": "Doncic, Luka", "status": "Out", "reason": "Calf"},
            ],
        }
        d = diff_snapshots(prev, curr)
        self.assertEqual(len(d["name_corrections"]), 1)
        self.assertEqual(d["name_corrections"][0]["to_player"], "Markovic, Bogoljub")
        self.assertEqual(d["total_status_changes"], 1)
        self.assertEqual(d["participation_status_changes"][0]["to_status"], "Out")

    def test_pinned_hca_and_independent_estimators(self) -> None:
        st = load_json(ROOT / "data" / "standings_2026-12-16.json")["teams"]
        tr = {t["abbr"]: t for t in load_json(ROOT / "data" / "team_stats_traditional_2026-12-16.json")["teams"]}
        op = {t["abbr"]: t for t in load_json(ROOT / "data" / "team_stats_opponent_2026-12-16.json")["teams"]}
        ad = {t["abbr"]: t for t in load_json(ROOT / "data" / "team_stats_advanced_2026-12-16.json")["teams"]}
        hca = measure_pinned_hca(st)
        self.assertAlmostEqual(hca["measured_home_win_rate"], 194 / 380, places=4)
        base = compute_league_baselines(list(tr.values()), list(op.values()), list(ad.values()))
        ea = estimator_a_possessions_ppp(ad["BOS"], ad["WAS"], base["league_pace"], base["league_ortg"], hca["pinned_hca_pts"])
        eb = estimator_b_eb_boxscore(tr["BOS"], op["BOS"], tr["WAS"], op["WAS"], base["league_pts_per_game"], hca["pinned_hca_pts"])
        combo = combine_estimators(ea, eb)
        self.assertIn("headline_disagreement", combo)
        self.assertAlmostEqual(combo["blend"]["total"], 0.5 * (ea["total"] + eb["total"]), places=2)
        self.assertGreater(ea["projected_possessions"], 90.0)

    def test_minutes_redistribution_preserves_240_and_caps(self) -> None:
        roster = [{"player": f"P{i}", "baseline_min": m} for i, m in enumerate([35, 34, 33, 30, 28, 22, 18, 16, 14, 10])]
        res = redistribute_minutes(roster, {"P0"}, max_player_min=38.5)
        self.assertAlmostEqual(res["total_projected_minutes"], 240.0, delta=0.1)
        for p in res["players"]:
            if p["tier"] == "top8":
                self.assertLessEqual(p["projected_min"], 38.51)

    def test_parlay_rho_vs_naive_and_kxmve_fees(self) -> None:
        indep = price_parlay_rho_vs_naive(0.55, 0.55, 0.0)
        pos = price_parlay_rho_vs_naive(0.55, 0.55, 0.35)
        neg = price_parlay_rho_vs_naive(0.55, 0.55, -0.35)
        self.assertAlmostEqual(indep["correlated_prob_rho"], indep["naive_independence_prob"], places=4)
        self.assertGreater(pos["correlated_prob_rho"], indep["correlated_prob_rho"])
        self.assertLess(neg["correlated_prob_rho"], indep["correlated_prob_rho"])
        self.assertGreater(pos["kxmve_taker_fee_usd_per_contract"], pos["kxmve_maker_fee_usd_per_contract"])

    def test_market_anchor_logloss_solver(self) -> None:
        y = [1, 0, 1, 1, 0, 0, 1, 0, 1, 0]
        m = [0.75, 0.35, 0.65, 0.80, 0.30, 0.40, 0.70, 0.25, 0.60, 0.30]
        mk = [0.55, 0.45, 0.60, 0.55, 0.45, 0.40, 0.55, 0.45, 0.50, 0.45]
        fit = fit_market_anchor_weight(y, m, mk)
        self.assertLessEqual(fit["blended_logloss"], min(fit["model_logloss"], fit["market_logloss"]) + 1e-6)


class TestLedgerAndKalshi(unittest.TestCase):
    def test_ledger_chain_tamper_pretip_and_settlement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sealed = Path(tmp) / "sealed.jsonl"
            settled = Path(tmp) / "settled.jsonl"
            # Pre-tip violation raises
            with self.assertRaises(ValueError):
                append_sealed_record(sealed, {
                    "game_id": "G1", "matchup": "A@B", "surface": "projection",
                    "published_at_utc": "2026-12-17T01:00:00Z", "tip_utc": "2026-12-17T00:00:00Z",
                })
            rec1 = append_sealed_record(sealed, {
                "game_id": "0022600366", "matchup": "SAS@CLE", "surface": "projection",
                "published_at_utc": "2026-12-15T23:00:00Z", "tip_utc": "2026-12-16T01:00:00Z",
                "blend_total": 231.0, "blend_home_margin": -2.0,
            })
            append_sealed_record(sealed, {
                "game_id": "0022600367", "matchup": "DEN@POR", "surface": "projection",
                "published_at_utc": "2026-12-16T02:00:00Z", "tip_utc": "2026-12-16T04:00:00Z",
                "blend_total": 226.0, "blend_home_margin": -4.0,
            })
            self.assertTrue(verify_chain(sealed)["valid"])
            # Settle against real results: SAS@CLE final settles, DEN@POR live skipped!
            results = load_json(ROOT / "data" / "game_results.json")["games"]
            s = settle_from_official_finals(sealed, settled, results, settled_at_utc="2026-12-16T07:00:00Z")
            self.assertEqual(s["newly_settled"], 1)
            self.assertEqual(s["skipped_unfinal"], 1)

            # Tamper 1 byte -> verify_chain MUST fail!
            raw = sealed.read_text(encoding="utf-8")
            tampered = raw.replace("231", "232", 1)
            self.assertNotEqual(raw, tampered)
            sealed.write_text(tampered, encoding="utf-8")
            self.assertFalse(verify_chain(sealed)["valid"])
            with self.assertRaises(ValueError):
                settle_from_official_finals(sealed, settled, results)
            self.assertIn("record_hash", rec1)

    def test_kalshi_21_row_fee_table_matches_july_2026_schedule(self) -> None:
        rows = fee_table_21_rows(100)
        self.assertEqual(len(rows), 21)
        by_p = {r["price"]: r for r in rows}
        self.assertEqual(by_p[0.01]["std_taker_m1_cent"], 0.07)
        self.assertEqual(by_p[0.50]["std_taker_m1_cent"], 1.75)
        self.assertEqual(by_p[0.50]["kxmve_taker_m2_cent"], 3.50)
        self.assertEqual(by_p[0.50]["kxmve_maker_m1_cent"], 0.44)
        self.assertEqual(by_p[0.50]["std_maker_m0"], 0.0)
        self.assertEqual(by_p[0.99]["std_taker_m1_cent"], 0.07)
        self.assertAlmostEqual(taker_fee_usd(1, 0.50, multiplier=2, centicent=True), 0.035, places=4)
        self.assertAlmostEqual(maker_fee_usd(1, 0.50, multiplier=1, centicent=True), 0.0044, places=4)

    def test_kalshi_signing_message_and_env_only_creds(self) -> None:
        msg = build_signing_message("1765867200000", "get", "/trade-api/v2/portfolio/orders?limit=5")
        self.assertEqual(msg, b"1765867200000GET/trade-api/v2/portfolio/orders")
        # Ensure load_demo_credentials fails closed when env vars are unset
        import os
        saved = {k: os.environ.pop(k, None) for k in ("KALSHI_DEMO_KEY_ID", "KALSHI_DEMO_PRIVATE_KEY_PATH", "KALSHI_DEMO_PRIVATE_KEY_PEM")}
        try:
            with self.assertRaises(EnvironmentError):
                load_demo_credentials()
        finally:
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v

    def test_kalshi_jump_detector_and_orderbook_ask(self) -> None:
        pts = [
            {"timestamp": "2026-12-16T01:00:00Z", "price": 0.52},
            {"timestamp": "2026-12-16T01:05:00Z", "price": 0.55},
            {"timestamp": "2026-12-16T01:06:00Z", "price": 0.43, "annotation": "Star ruled Out", "source_url": "https://www.nba.com/players/injury-report"},
            {"timestamp": "2026-12-16T01:10:00Z", "price": 0.53},
        ]
        jumps = detect_price_jumps(pts, threshold=0.10)
        self.assertEqual(len(jumps), 2)
        self.assertEqual(jumps[0]["direction"], "DOWN")
        self.assertTrue(jumps[0]["verified_source"])
        self.assertEqual(jumps[1]["direction"], "UP")
        self.assertFalse(jumps[1]["verified_source"])
        self.assertEqual(orderbook_yes_ask_from_no_bids([(0.44, 50), (0.47, 120), (0.41, 10)]), 0.53)

    def test_paper_simulator_and_validation_gates(self) -> None:
        trades = [
            {"contracts": 20, "entry_price": 0.50, "resolved_yes": True},
            {"contracts": 20, "entry_price": 0.50, "resolved_yes": True},
            {"contracts": 20, "entry_price": 0.50, "resolved_yes": True},
            {"contracts": 20, "entry_price": 0.50, "resolved_yes": False},
            {"contracts": 20, "entry_price": 0.50, "resolved_yes": False},
        ]
        sim = simulate_paper_trades(trades, initial_bankroll=1000.0, taker_multiplier=1)
        self.assertEqual(sim["n_trades"], 5)
        self.assertFalse(sim["robust_positive_ex_top3"])  # Removing top 3 wins leaves only 2 losses!
        gate = evaluate_validation_gates(sim, min_trades=100)
        self.assertFalse(gate["eligible_for_bet_surface"])
        self.assertIn("min_sample_size", gate["failed_gates"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
