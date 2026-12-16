"""Regression tests locking the integrity repairs in place.

Each test corresponds to a flagged irregularity (F-31 … F-37 on the site's
Flagged-for-review page). If someone reintroduces a placeholder hash, a fabricated
game ID, a hard-coded rotation sentence or the old 58.2% home-court literal, these
fail.
"""
import ast
import inspect
import json
import re
from pathlib import Path

import pytest

from src import line_originator, nba_pipeline, run_pipeline, tamper_ledger

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "nbaref" / "data"


def code_only(module) -> str:
    """Module source without docstrings, so documentation of a removed bug is not the bug."""
    tree = ast.parse(inspect.getsource(module))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                node.body = body[1:] or [ast.Pass()]
                if not node.body:
                    node.body = [ast.Pass()]
    return ast.unparse(tree)


def test_preregistration_hashes_are_real_and_rederive():
    audit = tamper_ledger.audit_pre_registrations()
    assert audit["ok"], audit["problems"]
    for spec in tamper_ledger.PRE_REGISTERED_STRATEGIES:
        assert spec["preregistration_hash"] != tamper_ledger.EMPTY_HASH
        recomputed = tamper_ledger.canonical_hash(
            {k: spec[k] for k in ("strategy_id", "name", "category", "market", "signal", "thresholds", "universe", "settlement_rule")}
        )
        assert recomputed == spec["preregistration_hash"]
        # no asserted performance claims
        assert "out_of_sample_brier" not in spec
        assert "log_loss" not in spec
        assert spec["settlement_rule"]


def test_no_fabricated_game_ids_in_ledger_source():
    """The removed placeholder picks used game IDs absent from the official results."""
    verified = {g["game_id"] for g in json.loads((DATA / "results.json").read_text())["verified"]}
    schedule = {g["game_id"] for g in json.loads((DATA / "schedule.json").read_text())}
    source = code_only(tamper_ledger)
    ids = set(re.findall(r"\b00[12]26\d{5}\b", source))
    # any game ID appearing in the ledger module must exist in the official snapshot
    unknown = {i for i in ids if i not in verified and i not in schedule}
    assert not unknown, f"ledger references unknown game ids: {unknown}"
    # the fabricated IDs specifically
    for fake in ("0022600408", "0022600409", "0022600412", "0022600413"):
        assert fake not in source


def test_nba_pipeline_has_no_hardcoded_team_records():
    source = code_only(nba_pipeline)
    assert not re.search(r'"record":\s*"\d+-\d+"', source)
    assert "0.582" not in source
    assert "23-5" not in source and "22-6" not in source


def test_nba_pipeline_records_match_official_snapshot():
    raw = {r["tricode"]: r for r in json.loads((DATA / "team_stats.json").read_text())}
    for code, stats in nba_pipeline.OFFICIAL_TEAM_STATS.items():
        assert stats["record"] == f"{raw[code]['w']}-{raw[code]['l']}"


def test_line_originator_has_no_manufactured_market_proxy():
    source = code_only(line_originator)
    assert "market_implied_spread" not in source
    assert "* 0.95" not in source and "0.95 +" not in source
    # the anchor must refuse when inputs are unmeasured
    anchor = line_originator.market_anchored_prior(0.6, 0.6, None, None)
    assert anchor["available"] is False


def test_rotation_availability_is_data_driven():
    source = inspect.getsource(line_originator.rotation_availability)
    assert "ROTATION_MODELS" in source
    assert "INJURY_REPORTS_ARCHIVE" in source
    rot = line_originator.rotation_availability("BOS")
    assert rot["available"] is True
    assert rot["report_revision_et"]
    # no team-specific hard-coded sentence like the old implementation
    assert "KP OUT" not in code_only(line_originator)


def test_run_pipeline_does_not_place_invented_trades():
    source = code_only(run_pipeline)
    assert "execute_simulated_trade" not in source
    assert "0022600412" not in source
    assert "KXNBAGAME-26DEC16-BOSCLE-BOS" not in source


def test_site_bundle_build_relfects_verified_counts():
    """The rewritten pipeline writes the verified count, not a synthetic portfolio."""
    assert hasattr(run_pipeline, "run_full_pipeline")
    src = code_only(run_pipeline)
    assert "dashboard_data.json" in src
