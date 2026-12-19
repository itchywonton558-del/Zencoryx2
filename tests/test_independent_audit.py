"""Stdlib regression tests for the read-only independent PR #135/#138 audit."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True
from tools import independent_audit as audit


class ReferenceImplementationTests(unittest.TestCase):
    def test_sha256_known_vector(self):
        self.assertEqual(audit.sha256_bytes(b"abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")

    def test_step_up_bh_handles_ties(self):
        self.assertEqual(audit.reference_step_up_bh([0.01, 0.04, 0.04], 0.05), [True, True, True])
        self.assertEqual(audit.reference_step_up_bh([0.5, 0.6], 0.05), [False, False])
        self.assertEqual(audit.reference_step_up_bh([], 0.05), [])

    def test_independent_copula_reduces_to_product_at_zero_rho(self):
        value = audit.reference_bivariate_copula(0.2, 0.3, 0.0)
        self.assertAlmostEqual(value, 0.06, places=7)

    def test_price_buckets_are_disjoint_not_cumulative(self):
        series = {"X": [(0, 0.1), (3600, 0.2), (3 * 3600, 0.3), (7 * 3600, 0.4)]}
        rows = audit.reference_price_buckets(series, {"X": 8 * 3600}, (2, 6))
        self.assertEqual([row["n"] for row in rows], [1, 1])
        self.assertEqual([row["mean_price"] for row in rows], [0.4, 0.3])

    def test_reference_time_edge_down_move_and_duplicate_conflict(self):
        def tick(seconds, price):
            return {"src": "trade-print", "ticker": "KXNBAGAME-X-A", "price": price,
                    "quoted_at": f"2026-12-18T00:{seconds // 60:02}:{seconds % 60:02}Z"}
        rows = [tick(360, 0.25), tick(60, 0.30), tick(0, 0.40)]
        self.assertEqual(audit.reference_time_edge_study(rows * 2)["continuation_cents"], 5.0)
        conflict = [tick(0, 0.40), tick(0, 0.50), tick(60, 0.60)]
        self.assertEqual(audit.reference_time_edge_study(conflict)["signals"], 0)

    def test_blank_prop_stat_is_not_coerced_to_zero(self):
        rows = []
        for index in range(10):
            rows.append({"date_et": f"2026-01-{index + 1:02}", "player_id": "1", "player": "Blank Stat",
                         "team": "T", "min": "20", "pts": "" if index == 9 else "10",
                         "reb": "0", "ast": "0", "box_url": ""})
        candidates = audit.reference_prop_candidates(rows)
        self.assertFalse(any(row["stat"] == "PTS" for row in candidates))

    def test_market_join_normalises_names_but_not_strikes(self):
        screen = [{"player": "Luka Dončić", "stat": "PTS", "line": 26.0, "clears": 9}]
        market = {"ticker": "SYNTH", "title": "Luka Doncic: 26+ points"}
        self.assertEqual(len(audit.market_prop_joins([market], screen)), 1)
        market["title"] = "Luka Doncic: 25+ points"
        self.assertEqual(audit.market_prop_joins([market], screen), [])

    def test_redaction_preserves_skip_wording_but_not_assigned_secrets(self):
        raw = ("KALSHI-ACCESS-KEY: secret KALSHI_PRIVATE_KEY=othersecret "
               "AUTH_CHECK: SKIPPED (KALSHI_KEY_ID and/or KALSHI_PRIVATE_KEY not configured)")
        clean = audit.sanitise_text(raw)
        self.assertNotIn("secret", clean.replace("othersecret", ""))
        self.assertNotIn("othersecret", clean)
        self.assertIn("AUTH_CHECK: SKIPPED (KALSHI_KEY_ID and/or KALSHI_PRIVATE_KEY not configured)", clean)

    def test_drifted_inputs_are_refused(self):
        with tempfile.TemporaryDirectory(prefix="independent-audit-drift-test-") as temporary:
            root = Path(temporary)
            for relative in audit.PINNED_INPUTS:
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"drifted")
            integrity = audit.verify_integrity(root)
            self.assertFalse(integrity["ok"])
            self.assertFalse(integrity["inputs_ok"])
            current = audit.current_worktree_status(root)
            self.assertFalse(current["matches_pinned_snapshot"])
            self.assertFalse(current["historical_evidence_affected"])
            self.assertEqual(len(current["drifted_files"]), 46)
            with self.assertRaises(audit.InputDrift):
                audit.run_audit(root)


class AuditedSnapshotTests(unittest.TestCase):
    """Expensive pure reads/probes are shared; no audited file is written."""

    @classmethod
    def setUpClass(cls):
        cls.snapshot_context = audit.snapshot_workspace(ROOT)
        try:
            cls.root, cls.integrity = cls.snapshot_context.__enter__()
            cls.modules = audit.load_audited_modules(cls.root)
            cls.logs = audit.load_csv(cls.root / "nbaref/data/player_logs.csv")
            cls.props = audit.analyse_props(cls.root, cls.modules)
            cls.parlays = audit.analyse_parlays(cls.root, cls.modules, cls.props, cls.logs)
            cls.time_price = audit.analyse_time_price(cls.root, cls.modules)
            cls.time_edge = audit.analyse_time_edge(cls.root, cls.modules)
            cls.robustness = audit.analyse_robustness(cls.root, cls.modules)
            cls.paper = audit.analyse_paper(cls.root, cls.modules)
            cls.auth = audit.auth_workflow_probe(cls.root)
            cls.ui = audit.analyse_ui(cls.root)
        except Exception:
            cls.snapshot_context.__exit__(*sys.exc_info())
            raise

    @classmethod
    def tearDownClass(cls):
        cls.snapshot_context.__exit__(None, None, None)

    def test_01_pinned_integrity(self):
        integrity = audit.verify_integrity(ROOT)
        self.assertTrue(integrity["ok"])
        self.assertTrue(integrity["inputs_ok"])
        self.assertEqual(integrity["input_snapshot_commit"], audit.INPUT_SNAPSHOT_COMMIT)
        self.assertEqual(integrity["analysis_head_commit"], audit.ANALYSIS_HEAD_COMMIT)
        self.assertEqual(len(integrity["files"]), 46)
        self.assertTrue(all(row["status"] == "match" for row in integrity["files"]))
        reviewed = [row for row in integrity["commits"] if row["label"] in {"branch_base", "pr_135_merge", "pr_138_merge"}]
        self.assertTrue(all(row["ancestor_of_HEAD"] for row in reviewed))
        self.assertEqual(integrity["main_audited_changes_between_pinned_main_commits"], [])
        self.assertEqual(len(set(integrity["tape_blob_by_commit"].values())), 1)

    def test_02_prop_replication(self):
        result = self.props
        self.assertEqual(result["raw_rows"], 13954)
        self.assertEqual(result["eligible_player_stat_histories"], 441)
        self.assertEqual(result["qualifier_count"], 339)
        self.assertEqual(result["published_count"], 339)
        self.assertTrue(result["independent_equals_audited"])
        self.assertTrue(result["independent_top100_equals_published"])
        self.assertEqual(result["displayed_cells_checked"], 1000)
        self.assertEqual(result["displayed_mismatches"], [])

    def test_03_strict_over_and_exact_market_join(self):
        result = self.props
        self.assertEqual(result["strict_over"]["qualifiers_with_9_strict_clears"], 0)
        self.assertEqual(result["strict_over"]["total"], 339)
        self.assertEqual(result["strict_over"]["displayed_with_9_strict_clears"], 0)
        self.assertEqual(result["strict_over"]["displayed_total"], 100)
        join = result["market_join"]
        self.assertEqual(join["current_desk_kxnbapts_rows"], 8)
        self.assertEqual(join["current_all_qualifier_matches"], 0)
        self.assertEqual(join["current_displayed_matches"], 0)
        self.assertEqual(join["historical_board_all_qualifier_matches"], 5)
        self.assertEqual(join["historical_board_displayed_matches"], 1)
        self.assertTrue(all(not present for present in result["output_identity_fields"].values()))

    def test_04_identity_sensitivity_and_luka(self):
        identity = self.props["identity"]
        self.assertEqual(identity["name_grouped_qualifiers"], 339)
        self.assertEqual(identity["id_grouped_qualifiers"], 336)
        self.assertEqual(identity["split_name_id_count"], 18)
        self.assertEqual(identity["names_mapping_to_multiple_ids"], {})
        luka = identity["luka"]
        self.assertEqual(luka["rows_by_name"], {"Luka Dončić": 22, "Luka Doncic": 4})
        self.assertEqual(luka["inactive_rows_by_name"], {"Luka Dončić": 0, "Luka Doncic": 4})
        self.assertEqual({row["stat"]: row["line"] for row in luka["name_grouped_qualifiers"]},
                         {"PTS": 26.0, "REB": 4.0, "AST": 6.0})
        self.assertEqual(luka["id_grouped_qualifier_count"], 0)
        self.assertEqual(sum(row["min"] == "" for row in luka["last10"]), 2)

    def test_05_injury_associations_and_future_out_probe(self):
        injury = self.props["injury"]
        self.assertEqual(injury["snapshot_rows"], 154)
        self.assertEqual(injury["out_associated_qualifiers"], 7)
        self.assertEqual({(row["player"], row["stat"]) for row in injury["displayed_associations"]},
                         {("Aaron Wiggins", "AST"), ("Coby White", "REB"), ("Coby White", "AST")})
        self.assertFalse(injury["engine_reads_injury_file"])
        synthetic = injury["synthetic_future_out_screen"]
        self.assertEqual(len(synthetic), 1)
        self.assertEqual(synthetic[0]["stat"], "PTS")
        self.assertEqual(synthetic[0]["source_url"], "https://example.invalid/future")

    def test_06_parlay_selection_pricing_and_copula(self):
        result = self.parlays
        self.assertEqual(result["published_rows"], 5)
        self.assertTrue(result["selection_exact"])
        self.assertEqual(result["same_player_pts_reb_pairs"], 0)
        self.assertFalse(result["game_id_present_in_any_leg"])
        self.assertTrue(result["all_use_pooled_rho"])
        self.assertEqual(result["published_pricing"], [{"naive": 0.9025, "rho_adjusted": 0.9062, "rho": 0.2526}] * 5)
        self.assertLess(result["max_copula_absolute_difference"], 0.0000025)

    def test_07_raw_stat_correlation_reproduction(self):
        result = self.parlays["correlation_reproduction"]
        self.assertEqual(result["eligible_groups"], 288)
        self.assertEqual(result["groups_used"], 288)
        self.assertEqual(result["n"], 6510)
        self.assertEqual(result["rho_rounded_4dp"], 0.2526)
        self.assertIn("raw PTS and REB", result["transform"])
        self.assertIn("not a strike-specific binary", result["validation_limit"])

    def test_08_three_leg_adjustment_is_not_silent(self):
        self.assertEqual(self.parlays["three_leg_probe"], {"naive": 0.729, "rho_adjusted": 0.729, "rho": 0.2526})

    def test_09_time_price_replication_and_coverage(self):
        result = self.time_price
        self.assertEqual((result["series_count"], result["point_count"], result["market_count"]), (68, 10863, 167))
        self.assertEqual(result["both_timestamp_rows"], 80)
        self.assertEqual(result["close_minus_occurrence_seconds"], {"162000": 80})
        for coverage in result["coverage"].values():
            self.assertEqual(coverage["assigned_series"], 40)
            self.assertEqual(coverage["unassigned_series"], 28)
            self.assertEqual(coverage["covered_points"], 7000)
        self.assertTrue(result["occurrence_price_matches_target"])
        self.assertTrue(result["occurrence_price_matches_published"])
        self.assertTrue(result["occurrence_volatility_matches_target"])
        self.assertTrue(result["occurrence_volatility_matches_published"])

    def test_10_actual_close_changes_buckets_materially(self):
        result = self.time_price
        self.assertEqual([row["n"] for row in result["occurrence_price_buckets"]], [0, 0, 1146, 2554, 2601, 699])
        self.assertEqual([row["n"] for row in result["actual_close_price_buckets"]], [0, 0, 0, 0, 3960, 3032])

    def test_11_mixed_intervals_and_autocorr(self):
        result = self.time_price
        self.assertEqual(result["adjacent_pairs"], 10795)
        self.assertEqual(result["distinct_intervals"], 293)
        self.assertEqual(result["nonpositive_intervals"], 0)
        common = {row["seconds"]: row["count"] for row in result["most_common_intervals"]}
        self.assertEqual(common[60], 9242)
        self.assertEqual(common[3600], 447)
        self.assertEqual(result["autocorr"]["n_pairs"], 10728)
        self.assertEqual(result["autocorr"]["pooled"], -0.3123)
        self.assertEqual(result["target_autocorr_pooled"], -0.3123)
        self.assertEqual(result["published_autocorr_pooled"], -0.3123)

    def test_12_elapsed_time_invariance_counterexamples(self):
        result = self.time_price
        self.assertTrue(result["elapsed_time_probe"]["identical"])
        self.assertEqual(result["elapsed_time_probe"]["one_second"], -0.9919)
        self.assertEqual(result["elapsed_time_probe"]["one_hour"], -0.9919)
        volatility = result["volatility_elapsed_time_probe"]
        self.assertTrue(volatility["identical"])
        self.assertEqual(volatility["one_minute"][0]["n"], 11)
        self.assertEqual(volatility["one_minute"][0]["mean_abs"], 0.1)

    def test_13_time_edge_abstain_and_tape_inventory(self):
        result = self.time_edge
        expected = {"signals": 4, "paired": 2, "games": 1, "continuation_cents": -13.5, "without_best": None}
        self.assertEqual(result["reference_study"], expected)
        self.assertEqual(result["target_study"], expected)
        self.assertTrue(result["exact_match"])
        self.assertTrue(result["documented_abstain_reproduced"])
        self.assertEqual((result["tape_rows"], result["trade_prints"], result["snapshots"]), (10000, 7720, 2280))
        self.assertEqual((result["print_tickers"], result["print_event_groups"]), (40, 26))
        self.assertEqual(result["same_ticker_timestamp_conflict_groups"], 100)
        self.assertEqual(result["collector_created_time_mapping_lines"], [936])

    def test_14_forward_controlled_simulation_and_artifacts(self):
        result = self.time_edge
        trade = result["forward_valid_probe"][0]
        self.assertEqual((trade["signal"], trade["entry"], trade["exit"]), (15, 30, 330))
        self.assertEqual((trade["trend"], trade["fade"]), (3.0, -15.0))
        self.assertEqual(result["forward_wide_trade_count"], 0)
        self.assertEqual(result["forward_thin_trade_count"], 0)
        self.assertTrue(result["quote_retains_wide_thin_book"])
        self.assertTrue(result["workflow_public_get_only"])
        self.assertTrue(result["workflow_artifact_retention_days_90"])
        self.assertFalse(result["committed_forward_quotes_exist"])
        self.assertFalse(result["committed_forward_report_exist"])

    def test_15_bh_counterexample(self):
        probe = self.robustness["bh_probe"]
        self.assertEqual(probe["target"], [True, False, True])
        self.assertEqual(probe["reference_step_up"], [True, True, True])
        self.assertFalse(probe["matches_reference"])

    def test_16_critique_fails_open(self):
        result = self.robustness
        critique = result["critique_probe"]
        self.assertEqual(critique["n"], 40)
        self.assertEqual(critique["net"], 0.6)
        self.assertAlmostEqual(critique["z"], 18.973665961010276, places=12)
        self.assertTrue(critique["publishable"])
        self.assertTrue(result["multiple_testing_gate"]["pass"])
        self.assertFalse(result["critique_has_preregistration_gate"])
        self.assertFalse(result["critique_has_walk_forward_gate"])

    def test_17_hash_reproduction_is_not_timing_proof(self):
        self.assertTrue(self.robustness["frozen_hashes_match_current_specs"])
        self.assertTrue(self.robustness["build_recomputes_hashes"])
        self.assertIn("does not prove", self.robustness["hash_limit"])

    def test_18_invalid_paper_fills_are_accepted(self):
        result = self.paper
        self.assertEqual(result["zero_price_fill"]["cost"], 0.0)
        self.assertEqual(result["zero_price_yes_settlement"]["pnl"], 10.0)
        self.assertEqual(result["negative_price_fill"]["cost"], -0.5)
        self.assertEqual(result["negative_contract_fill"]["cost"], -1.0)
        self.assertEqual(result["arbitrary_side_fill"]["side"], "sideways")

    def test_19_arbitrary_and_push_settlement(self):
        self.assertEqual(self.paper["arbitrary_result_settlement"], {"result": "perhaps", "payout": 0.0, "pnl": -1.035})
        self.assertEqual(self.paper["push_settlement"], {"result": "push", "payout": 1.0, "pnl": -0.035})

    def test_20_ledger_chain_and_tamper_detection(self):
        probe = self.paper["ledger_probe"]
        self.assertTrue(probe["independent_before"]["valid"])
        self.assertTrue(probe["target_before_ok"])
        self.assertTrue(probe["independent_detects_tamper"])
        self.assertTrue(probe["target_detects_tamper"])

    def test_21_order_body_captured_without_network(self):
        result = self.paper
        self.assertEqual(result["order_capture"]["method"], "POST")
        self.assertEqual(result["order_capture"]["path"], "/portfolio/events/orders")
        self.assertEqual(result["order_capture"]["body"]["time_in_force"], "gtc")
        self.assertNotIn(result["order_capture"]["body"]["time_in_force"], result["official_time_in_force_enum"])
        self.assertIn("fully stubbed", result["order_capture_network"])
        self.assertEqual(result["order_capture"]["body"]["ticker"], "SYNTH-NO-NETWORK")

    def test_22_no_production_trading_wiring(self):
        self.assertEqual(self.paper["production_call_sites"], [])
        self.assertFalse(self.paper["workflow_contains_fill_or_settlement_calls"])
        self.assertFalse(self.paper["advertised_ledger_exists"])

    def test_23_fee_arithmetic_pass_has_explicit_limit(self):
        probe = self.paper["fee_probe"]
        self.assertTrue(probe["matches"])
        self.assertEqual(probe["target"], 0.046431)
        self.assertIn("not modeled", probe["limit"])

    def test_24_auth_skip_is_not_success_and_network_was_blocked(self):
        self.assertTrue(self.auth["extracted"])
        self.assertEqual(self.auth["returncode"], 0)
        self.assertTrue(self.auth["missing_credentials_skip_exit_zero"])
        self.assertIn("AUTH_CHECK: SKIPPED", self.auth["output"])
        self.assertTrue(self.auth["network_block_was_installed"])
        self.assertFalse(self.auth["network_block_was_triggered"])
        self.assertFalse(self.auth["credential_environment_supplied"])
        self.assertTrue(self.auth["cryptography_stubbed"])

    def test_25_ui_and_registry_gaps(self):
        result = self.ui
        self.assertEqual((result["sharp_move_count"], result["sharp_move_rows"], result["sharp_moves_with_source_url"]), (11, 11, 0))
        self.assertTrue(result["sharp_move_cause_label_unverified_in_app"])
        self.assertTrue(result["chart_uses_bucket_means"])
        self.assertFalse(result["chart_uses_raw_series"])
        self.assertEqual(result["ticker_selector_elements"], 0)
        self.assertTrue(result["live_claims_all_history"])
        self.assertTrue(result["live_claims_topic_grouping"])
        self.assertTrue(result["live_claims_resolution_tracking"])
        self.assertFalse(result["resolution_table_present"])
        self.assertFalse(result["depth_ladder_present"])
        self.assertEqual((result["props_page_render_slice"], result["published_props_rows"], result["full_qualifier_count"]), (60, 100, 339))
        self.assertTrue(result["props_page_claims_full_list"])
        self.assertTrue(result["draftkings_unverified_label"])
        self.assertIn("KXNFLGAME", result["unverified_registry_series"])
        self.assertTrue(result["registry_claims_281"])
        self.assertEqual(result["current_desk_market_rows"], 167)
        self.assertEqual((result["board_actual_topic_rows"], result["board_actual_topics"]), (1019, 44))


class EvidenceContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evidence = json.loads((ROOT / "audit/independent/evidence.json").read_text(encoding="utf-8"))
        cls.report = (ROOT / "audit/independent/report.md").read_text(encoding="utf-8")
        cls.coordination = (ROOT / "COORDINATION.md").read_text(encoding="utf-8")

    def resolve(self, pointer):
        current = self.evidence
        for part in pointer.strip("/").split("/"):
            current = current[int(part)] if isinstance(current, list) else current[part]
        return current

    def test_26_required_categories_and_unique_ids(self):
        expected = {"reproduced_defects": 17, "independent_passes": 13, "missing_evidence": 10, "unverified_official_rules": 5}
        identifiers = []
        for category, count in expected.items():
            self.assertEqual(len(self.evidence[category]), count)
            identifiers.extend(row["id"] for row in self.evidence[category])
        self.assertEqual(len(identifiers), len(set(identifiers)))

    def test_27_every_evidence_pointer_resolves(self):
        for category in ("reproduced_defects", "independent_passes", "missing_evidence", "unverified_official_rules"):
            for row in self.evidence[category]:
                with self.subTest(finding=row["id"]):
                    self.assertIsNotNone(self.resolve(row["evidence_pointer"]))

    def test_28_all_actionable_findings_have_owner_requests(self):
        requests = {row["source_finding"]: row for row in self.evidence["requested_changes"]}
        for category in ("reproduced_defects", "missing_evidence", "unverified_official_rules"):
            for row in self.evidence[category]:
                with self.subTest(finding=row["id"]):
                    self.assertTrue(row["requested_change"])
                    self.assertTrue(row["owner"])
                    self.assertIn(row["id"], requests)
                    self.assertEqual(requests[row["id"]]["owner"], row["owner"])
                    self.assertIn(f"| {row['id']} |", self.coordination)

    def test_29_snapshot_not_live_and_safety_explicit(self):
        self.assertFalse(self.evidence["audit"]["live_or_current_verification"])
        safety = self.evidence["audit"]["safety"]
        self.assertFalse(safety["credentials_read"])
        self.assertFalse(safety["orders_placed"])
        self.assertFalse(safety["network_calls_by_auditor"])
        self.assertEqual(self.evidence["audit"]["input_snapshot_commit"], audit.INPUT_SNAPSHOT_COMMIT)
        self.assertEqual(self.evidence["audit"]["analysis_head_commit"], audit.ANALYSIS_HEAD_COMMIT)
        self.assertNotIn("drifted_files", self.evidence["integrity"])
        self.assertIn("current-worktree files are not substituted", self.evidence["audit"]["input_reading"])
        self.assertIn("**Live/current verification:** **NO**", self.report)
        self.assertIn("no orders placed", self.report)

    def test_30_manual_observations_keep_unknowns_unknown(self):
        manual = self.evidence["analysis"]["manual_observations"]
        self.assertEqual(manual["actions_auth"]["outcome"], "unknown")
        self.assertEqual(manual["actions_auth"]["result"], "HTTP 403 API rate limit")
        self.assertFalse(manual["nba_box_sample"]["blanket_log_verification"])
        self.assertEqual(manual["connectors"]["objects_read"], 0)
        self.assertEqual(manual["connectors"]["objects_written"], 0)
        self.assertFalse(manual["connectors"]["credentials_validated"])

    def test_31_existing_suites_recorded_as_passing(self):
        rows = self.evidence["analysis"]["existing_tests"]
        self.assertEqual([row["tests_run"] for row in rows], [21, 5])
        self.assertTrue(all(row["status"] == "pass" and row["returncode"] == 0 for row in rows))
        self.assertTrue(all(row["network_block_installed"] and row["credential_variables_removed"] for row in rows))

    def test_32_sources_are_https_and_no_key_material_is_emitted(self):
        self.assertTrue(all(row["url"].startswith("https://") for row in self.evidence["external_sources"]))
        serialized = json.dumps(self.evidence, ensure_ascii=False)
        self.assertNotIn("-----BEGIN PRIVATE KEY-----", serialized)
        self.assertNotIn("-----BEGIN RSA PRIVATE KEY-----", serialized)
        self.assertNotRegex(serialized, r"KALSHI-ACCESS-SIGNATURE\\?\"?\s*[:=]\s*[A-Za-z0-9+/=]{8,}")

    def test_33_run_audit_is_deterministic(self):
        first = audit.run_audit(ROOT)
        second = audit.run_audit(ROOT)
        encode = lambda value: json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)
        self.assertEqual(encode(first), encode(second))
        self.assertEqual(encode(first), encode(self.evidence))

    def test_34_cli_check_is_read_only_and_accepts_committed_evidence(self):
        paths = [ROOT / "audit/independent/evidence.json", ROOT / "audit/independent/report.md"]
        before = [path.read_bytes() for path in paths]
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            result = audit.main(["--root", str(ROOT), "--check"])
        self.assertEqual(result, 0, stdout.getvalue())
        self.assertIn("evidence OK", stdout.getvalue())
        self.assertEqual(before, [path.read_bytes() for path in paths])


if __name__ == "__main__":
    unittest.main()
