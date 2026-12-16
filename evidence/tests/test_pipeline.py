"""Comprehensive offline unit tests for the evidence/ NBA & Kalshi pipeline.

Uses Python stdlib unittest exclusively (zero third-party dependencies).
No private key material is stored in this file; throwaway Ed25519 keys are
generated inside TemporaryDirectory when testing signature generation.
"""

from __future__ import annotations

import base64
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

EVIDENCE_ROOT = Path(__file__).resolve().parent.parent
if str(EVIDENCE_ROOT) not in sys.path:
    sys.path.insert(0, str(EVIDENCE_ROOT))

from pipeline.backtest import (
    benjamini_hochberg,
    bootstrap_mean_ci,
    evaluate_strategy_gates,
    permutation_pvalue_roi,
)
from pipeline.build_site import SNAPSHOT_REF_UTC, compute_dashboard
from pipeline.gates import has_blocking_failure, run_gates
from pipeline.injuries import diff_injury_reports
from pipeline.jumps import detect_price_jumps
from pipeline.kalshi_client import (
    DEMO_DEFAULT_BASE,
    PROD_READ_BASE,
    KalshiDemoClient,
    PaperPortfolio,
    auth_headers,
    build_sign_message,
    load_demo_credentials_from_env,
)
from pipeline.ledger import (
    canonical_json,
    create_ledger_entry,
    settle_entry,
    sha256_payload,
    verify_entry_hash,
    verify_ledger,
)
from pipeline.models import (
    compute_league_baselines,
    compute_pinned_hca,
    compute_team_luck,
    estimate_phi_correlation,
    fit_log_loss_weight,
    price_parlay_gaussian_copula,
    redistribute_minutes,
)
from pipeline.travel import compute_team_schedule_context, haversine_miles

DATA = EVIDENCE_ROOT / "data"


class EvidencePipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.standings = json.loads((DATA / "standings.json").read_text(encoding="utf-8"))
        cls.team_stats = json.loads((DATA / "team_stats.json").read_text(encoding="utf-8"))
        cls.arenas = json.loads((DATA / "arenas.json").read_text(encoding="utf-8"))
        cls.schedule = json.loads((DATA / "schedule.json").read_text(encoding="utf-8"))
        cls.inj_0115 = json.loads((DATA / "injuries/2026-12-16_0115ET.json").read_text(encoding="utf-8"))
        cls.inj_0130 = json.loads((DATA / "injuries/2026-12-16_0130ET.json").read_text(encoding="utf-8"))
        cls.rotations = json.loads((DATA / "rotations.json").read_text(encoding="utf-8"))
        cls.kalshi = json.loads((DATA / "kalshi_markets.json").read_text(encoding="utf-8"))
        cls.kalshi_series = json.loads((DATA / "kalshi_series.json").read_text(encoding="utf-8"))
        cls.dashboard = compute_dashboard(SNAPSHOT_REF_UTC)

    def test_gates_pass_with_zero_blocking_failures(self) -> None:
        gates = run_gates(
            self.standings,
            self.team_stats,
            self.arenas,
            self.schedule,
            self.inj_0130,
            self.kalshi,
            reference_utc=SNAPSHOT_REF_UTC,
        )
        self.assertFalse(has_blocking_failure(gates))
        ids = {g["id"]: g["status"] for g in gates}
        self.assertEqual(ids["G-CONSIST-WL"], "PASS")
        self.assertEqual(ids["G-CONSIST-LEAGUE"], "PASS")
        self.assertEqual(ids["G-SLATE-MATCH"], "PASS")
        self.assertEqual(ids["G-DEMO-SETTLE"], "WARN")
        self.assertEqual(ids["G-SCHED-LINESCORE"], "WARN")

    def test_pinned_hca_matches_measured_194_of_380(self) -> None:
        hca = compute_pinned_hca(self.standings["teams"])
        self.assertEqual(hca["home_w"], 194)
        self.assertEqual(hca["home_l"], 186)
        self.assertEqual(hca["non_neutral_games"], 380)
        self.assertEqual(hca["neutral_games"], 1)
        self.assertAlmostEqual(hca["home_win_rate"], 194 / 380, places=4)
        self.assertAlmostEqual(hca["hca_points_pinned"], 0.32, places=2)
        self.assertLess(hca["ci_low"], hca["home_win_rate"])
        self.assertGreater(hca["ci_high"], hca["home_win_rate"])

    def test_luck_z_score_flags_phi_and_synthetic_outlier(self) -> None:
        luck = compute_team_luck(self.standings["teams"], self.team_stats["teams"])
        self.assertEqual(len(luck), 30)
        self.assertTrue(luck["PHI"]["outside_noise_band"])
        self.assertGreater(luck["PHI"]["luck_z"], 1.96)
        self.assertEqual(luck["PHI"]["direction"], "lucky")

        # Synthetic extreme lucky team gets flagged outside band
        synth_st = [{"tricode": "SYN", "w": 24, "l": 1}]
        synth_ts = {"SYN": {"pts": 110.0, "opp_pts": 110.0}}
        synth_luck = compute_team_luck(synth_st, synth_ts)
        self.assertTrue(synth_luck["SYN"]["outside_noise_band"])

    def test_rest_b2b_3_in_4_and_haversine_travel(self) -> None:
        ar = self.arenas["arenas"]
        bos_cle = haversine_miles(ar["BOS"]["lat"], ar["BOS"]["lon"], ar["CLE"]["lat"], ar["CLE"]["lon"])
        self.assertTrue(540.0 < bos_cle < 570.0)
        lal_min = haversine_miles(ar["LAL"]["lat"], ar["LAL"]["lon"], ar["MIN"]["lat"], ar["MIN"]["lon"])
        self.assertTrue(1500.0 < lal_min < 1550.0)

        dec16 = [g for g in self.schedule["games"] if g["date"] == "2026-12-16"]
        self.assertEqual(len(dec16), 13)
        b2b, three_in_four = set(), set()
        for g in dec16:
            for code in (g["away"], g["home"]):
                ctx = compute_team_schedule_context(code, g["date"], g["home"], self.schedule["games"], ar)
                if ctx["is_b2b"]:
                    b2b.add(code)
                if ctx["is_3_in_4"]:
                    three_in_four.add(code)
        self.assertEqual(b2b, {"SAS", "CLE"})
        self.assertEqual(three_in_four, {"SAS", "TOR", "DET", "BOS", "BKN", "HOU", "CHI", "NOP"})

    def test_dual_estimators_disagreement_and_poss_ppp_totals(self) -> None:
        proj_surface = self.dashboard["surfaces"]["projection"]
        bet_surface = self.dashboard["surfaces"]["bet"]
        self.assertEqual(proj_surface["surface"], "projection")
        self.assertFalse(proj_surface["is_bet_recommendation"])
        self.assertEqual(proj_surface["count"], 13)
        self.assertEqual(bet_surface["surface"], "bet")
        self.assertEqual(bet_surface["picks"], [])
        self.assertEqual(bet_surface["count"], 0)
        self.assertFalse(bet_surface["safe_to_publish"])

        for g in proj_surface["games"]:
            ea, eb = g["est_a"], g["est_b"]
            self.assertAlmostEqual(g["disagreement_prob"], abs(ea["p_home"] - eb["p_home"]), places=3)
            self.assertAlmostEqual(ea["total_ppp"], ea["exp_poss"] * (ea["away_ppp"] + ea["home_ppp"]), places=0)
            self.assertIsNone(g["market_anchored_home"])  # N=0 OOS => blank
            self.assertIsNone(g["w_model_oos"])

        # League baselines sanity
        base = compute_league_baselines(self.team_stats["teams"])
        self.assertTrue(110.0 < base["avg_off_rtg"] < 118.0)
        self.assertTrue(95.0 < base["avg_pace"] < 103.0)

    def test_top8_minutes_redistribution_conserves_240_and_caps_42(self) -> None:
        inj_by_team: dict[str, list[dict]] = {}
        for e in self.inj_0130["entries"]:
            if e["date"] == "2026-12-16":
                inj_by_team.setdefault(e["team"], []).append(e)

        for code in ("LAL", "MIN", "ORL"):
            res = redistribute_minutes(code, self.rotations["teams"][code], inj_by_team.get(code, []))
            total_adj = sum(p["adj_min"] for p in res["players"]) + res["unallocated_min"]
            self.assertAlmostEqual(total_adj, 240.0, delta=0.6)
            for p in res["players"]:
                self.assertLessEqual(p["adj_min"], 42.0)
                self.assertGreaterEqual(p["adj_min"], 0.0)
            self.assertTrue(0.0 < res["top8_availability_pct"] <= 100.0)
        # ORL has heavier top-8 absences than LAL on 01:30 AM ET report
        orl = redistribute_minutes("ORL", self.rotations["teams"]["ORL"], inj_by_team["ORL"])
        lal = redistribute_minutes("LAL", self.rotations["teams"]["LAL"], inj_by_team["LAL"])
        self.assertLess(orl["top8_availability_pct"], lal["top8_availability_pct"])

    def test_gaussian_copula_parlay_and_phi_correlation(self) -> None:
        unmeasured = price_parlay_gaussian_copula(0.6, 0.5, None)
        self.assertIsNone(unmeasured["copula_prob"])
        self.assertEqual(unmeasured["status"], "rho_unmeasured")
        self.assertAlmostEqual(unmeasured["naive_product"], 0.3, places=5)

        indep = price_parlay_gaussian_copula(0.6, 0.5, 0.0)
        self.assertAlmostEqual(indep["copula_prob"], 0.3, places=5)

        pos = price_parlay_gaussian_copula(0.6, 0.5, 0.35)
        self.assertGreater(pos["copula_prob"], pos["naive_product"])
        self.assertAlmostEqual(pos["diff_vs_naive"], pos["copula_prob"] - pos["naive_product"], places=5)

        neg = price_parlay_gaussian_copula(0.6, 0.5, -0.35)
        self.assertLess(neg["copula_prob"], neg["naive_product"])

        phi_pos = estimate_phi_correlation([1, 1, 1, 0, 0, 0], [1, 1, 1, 0, 0, 0])
        self.assertEqual(phi_pos["phi"], 1.0)
        phi_zero = estimate_phi_correlation([1, 1, 0, 0], [1, 0, 1, 0])
        self.assertEqual(phi_zero["phi"], 0.0)

    def test_oos_log_loss_weight_fitter(self) -> None:
        small = fit_log_loss_weight([1, 0, 1], [0.7, 0.3, 0.6], [0.5, 0.5, 0.5])
        self.assertIsNone(small["w_model"])
        self.assertEqual(small["status"], "insufficient_oos_sample")

        y = [1, 0] * 25
        good = [0.85 if v == 1 else 0.15 for v in y]
        flat = [0.50] * 50
        fitted = fit_log_loss_weight(y, good, flat)
        self.assertEqual(fitted["status"], "fitted_oos")
        self.assertGreater(fitted["w_model"], 0.9)
        self.assertLess(fitted["blend_ll"], fitted["market_ll"])

    def test_injury_diff_pairs_spelling_typo_only(self) -> None:
        diff = diff_injury_reports(self.inj_0115, self.inj_0130)
        self.assertEqual(diff["total_substantive_changes"], 0)
        self.assertEqual(len(diff["spelling_diffs"]), 1)
        sp = diff["spelling_diffs"][0]
        self.assertEqual(sp["prev_player"], "Markovic, Bogojlub")
        self.assertEqual(sp["curr_player"], "Markovic, Bogoljub")

    def test_jump_detection_finds_five_q4_jumps(self) -> None:
        j_min = detect_price_jumps(self.kalshi_series["minutes_candles"]["points"], threshold=0.10)
        self.assertEqual(len(j_min), 5)
        deltas = [round(j["delta"], 2) for j in j_min]
        self.assertEqual(deltas, [-0.13, -0.19, 0.17, 0.17, 0.21])
        self.assertEqual(len(detect_price_jumps(self.kalshi_series["seconds_trades"]["points"], threshold=0.10)), 0)
        self.assertEqual(len(detect_price_jumps(self.kalshi_series["hours_candles"]["points"], threshold=0.10)), 0)

    def test_ledger_sha256_tamper_and_settlement_guards(self) -> None:
        ledger = self.dashboard["ledger"]
        self.assertEqual(ledger["bet_entries_count"], 0)
        self.assertEqual(len(ledger["entries"]), 17)
        check = verify_ledger(ledger)
        self.assertTrue(check["ok"])
        self.assertEqual(check["valid_hashes"], 17)

        # Canonical JSON guarantees ASCII escaping & key sorting
        c = canonical_json({"b": 1, "a": "Dončić"})
        self.assertEqual(c, '{"a":"Don\\u010di\\u0107","b":1}')

        # Post-tip bet rejected
        with self.assertRaises(ValueError):
            create_ledger_entry(
                "BET-LATE", "bet", "bet", {"pick": "BOS"},
                published_utc="2026-12-17T00:05:00Z",
                source_url="https://www.nba.com/game/was-vs-bos-0022600368",
                tip_utc="2026-12-17T00:00:00Z",
            )

        # Tamper detection
        entry = copy.deepcopy(ledger["entries"][4])
        entry["payload"]["disagreement_prob"] = 0.9999
        self.assertFalse(verify_entry_hash(entry))

        # Non-final game (DEN@POR game_status=2) refused
        fresh = copy.deepcopy(ledger["entries"][4])
        live_game = {"game_id": "0022600367", "away": "DEN", "home": "POR", "game_status": 2, "status_text": "Q4 2:45", "away_score": 115, "home_score": 103, "source_url": "https://www.nba.com/game/den-vs-por-0022600367"}
        with self.assertRaises(ValueError):
            settle_entry(fresh, live_game, "2026-12-16T07:00:00Z", result_source="nba_official")

        # Kalshi demo early-settlement refused even when game_status=3
        final_game = {"game_id": "0022600366", "away": "SAS", "home": "CLE", "game_status": 3, "status_text": "Final", "away_score": 117, "home_score": 113, "source_url": "https://www.nba.com/game/sas-vs-cle-0022600366"}
        with self.assertRaises(ValueError):
            settle_entry(fresh, final_game, "2026-12-16T07:00:00Z", result_source="kalshi_demo")

        # Official NBA final settles with stamp_sha256
        settled = settle_entry(fresh, final_game, "2026-12-16T07:00:00Z", result_source="nba_official")
        self.assertEqual(settled["settlement"]["status"], "settled_official_final")
        self.assertEqual(settled["settlement"]["winner"], "SAS")
        self.assertEqual(len(settled["settlement"]["stamp_sha256"]), 64)

    def test_kalshi_signing_guards_and_paper_portfolio(self) -> None:
        # Query string stripped from signed message
        msg = build_sign_message("1700000000000", "get", "/trade-api/v2/portfolio/orders?limit=5&ticker=ABC")
        self.assertEqual(msg, b"1700000000000GET/trade-api/v2/portfolio/orders")

        # Generate ephemeral Ed25519 key in temp dir & verify signature via openssl
        if shutil.which("openssl"):
            with tempfile.TemporaryDirectory() as td:
                priv = Path(td) / "k.pem"
                pub = Path(td) / "k.pub"
                msg_f = Path(td) / "m.bin"
                sig_f = Path(td) / "s.bin"
                subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(priv)], check=True, capture_output=True)
                subprocess.run(["openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)], check=True, capture_output=True)
                pem_bytes = priv.read_bytes()
                hdrs = auth_headers("test-key-id", pem_bytes, "GET", "/trade-api/v2/portfolio/balance", timestamp_ms="1700000000000")
                self.assertEqual(hdrs["KALSHI-ACCESS-KEY"], "test-key-id")
                sig_bytes = base64.b64decode(hdrs["KALSHI-ACCESS-SIGNATURE"])
                self.assertEqual(len(sig_bytes), 64)
                msg_f.write_bytes(b"1700000000000GET/trade-api/v2/portfolio/balance")
                sig_f.write_bytes(sig_bytes)
                ver = subprocess.run(
                    ["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", str(pub), "-rawin", "-in", str(msg_f), "-sigfile", str(sig_f)],
                    capture_output=True,
                )
                self.assertEqual(ver.returncode, 0)

                # Env-var loader reads private key path without hardcoding
                old_env = {k: os.environ.get(k) for k in ("KALSHI_DEMO_KEY_ID", "KALSHI_DEMO_PRIVATE_KEY_PATH", "KALSHI_ALLOW_DEMO_ORDERS")}
                try:
                    os.environ["KALSHI_DEMO_KEY_ID"] = "env-id"
                    os.environ["KALSHI_DEMO_PRIVATE_KEY_PATH"] = str(priv)
                    os.environ.pop("KALSHI_ALLOW_DEMO_ORDERS", None)
                    kid, loaded = load_demo_credentials_from_env()
                    self.assertEqual(kid, "env-id")
                    self.assertEqual(loaded, pem_bytes)

                    # Guard 1: KALSHI_ALLOW_DEMO_ORDERS must be 'true'
                    demo_client = KalshiDemoClient(base_url=DEMO_DEFAULT_BASE)
                    with self.assertRaises(PermissionError):
                        demo_client.place_demo_order("T", "yes", "buy", 1, 50, "cid-1")

                    # Guard 2: Production host blocked even if flag is 'true'
                    os.environ["KALSHI_ALLOW_DEMO_ORDERS"] = "true"
                    prod_client = KalshiDemoClient(base_url=PROD_READ_BASE)
                    with self.assertRaises(PermissionError):
                        prod_client.place_demo_order("T", "yes", "buy", 1, 50, "cid-2")
                finally:
                    for k, v in old_env.items():
                        if v is None:
                            os.environ.pop(k, None)
                        else:
                            os.environ[k] = v

        # PaperPortfolio accounting & category validation
        pf = PaperPortfolio(starting_cash=100.0, fee_per_contract=0.01)
        pf.buy("KXNBAGAME-X", "yes", 10, 0.40, "single", "STRAT-001", "2026-12-16T07:00:00Z")
        self.assertAlmostEqual(pf.cash, 95.90, places=4)
        pnl = pf.settle("KXNBAGAME-X", "yes", "2026-12-17T04:00:00Z")
        self.assertAlmostEqual(pnl, 6.00, places=4)
        summary = pf.summary()
        self.assertAlmostEqual(summary["net_pnl"], 5.90, places=4)
        self.assertEqual(summary["trades_by_category"]["single"], 1)
        with self.assertRaises(ValueError):
            pf.buy("KXNBAGAME-X", "yes", 1, 0.50, "invalid_cat", "STRAT-001", "2026-12-16T07:00:00Z")

    def test_backtest_gates_and_bh_fdr(self) -> None:
        prereg = self.dashboard["preregs"][0]
        empty = evaluate_strategy_gates(prereg["spec"], [], prereg["sha256"], folds_completed=0, fdr_q=None)
        self.assertFalse(empty["bet_surface_eligible"])
        self.assertEqual(empty["gates_passed"], 1)  # G1 only

        # Synthetic 150-bet winning sample passing all 6 gates
        rows = [
            {"y": 1 if i % 5 != 0 else 0, "p_model": 0.80, "p_market": 0.55, "stake": 1.0, "profit_net": 0.44 if i % 5 != 0 else -1.0, "luck_outside_band": False}
            for i in range(150)
        ]
        good = evaluate_strategy_gates(prereg["spec"], rows, prereg["sha256"], folds_completed=5, fdr_q=0.01)
        self.assertTrue(good["bet_surface_eligible"])

        # Luck-band leakage blocks G6
        rows_leak = copy.deepcopy(rows)
        rows_leak[0]["luck_outside_band"] = True
        leaked = evaluate_strategy_gates(prereg["spec"], rows_leak, prereg["sha256"], folds_completed=5, fdr_q=0.01)
        self.assertFalse(leaked["bet_surface_eligible"])
        self.assertFalse(leaked["gates"]["G6_no_luck_band_leakage"])

        bh = benjamini_hochberg([0.005, 0.04, 0.50, 0.90], alpha=0.05)
        self.assertTrue(bh[0]["reject"])
        self.assertFalse(bh[2]["reject"])
        lo, hi = bootstrap_mean_ci([0.1, 0.2, 0.3, 0.4], n_boot=100, seed=7)
        self.assertLess(lo, hi)
        pv = permutation_pvalue_roi([1.0] * 30, [0.5] * 30, n_perm=100, seed=7)
        self.assertLess(pv, 0.05)

    def test_validate_site_script_passes(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(EVIDENCE_ROOT / "scripts" / "validate_site.py")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
