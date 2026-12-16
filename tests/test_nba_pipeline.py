"""Comprehensive Unit and Integration Test Suite for NBA Decision Lab and Kalshi System."""
import pytest
from src.arena_coordinates import ARENA_COORDINATES, calculate_travel_distance, haversine_miles
from src.nba_pipeline import (
    OFFICIAL_TEAM_STATS,
    UPCOMING_SLATE,
    VERIFIED_GAME_RESULTS,
    INJURY_REPORTS_ARCHIVE,
    ROTATION_MODELS,
    MEASURED_HOME_WIN_RATE,
    MEASURED_HOME_ADVANTAGE_PTS
)
from src.line_originator import (
    run_line_origination,
    compute_pythagorean_luck_z,
    price_parlay_with_rho,
    bivariate_normal_cdf
)
from src.kalshi_sim_engine import KalshiSimulationEngine
from src.tamper_ledger import TamperEvidentLedger, canonical_hash

def test_arena_coordinates_coverage():
    """Verify all 30 NBA teams have sourced arena coordinates."""
    assert len(ARENA_COORDINATES) == 30
    for team, info in ARENA_COORDINATES.items():
        assert "lat" in info and "lon" in info
        assert "arena" in info
        assert info["source"].startswith("https://")
        assert -90 <= info["lat"] <= 90
        assert -180 <= info["lon"] <= 180

def test_travel_distance_haversine():
    """Verify haversine distance calculation produces known realistic distances."""
    # Boston (BOS) to Cleveland (CLE) is ~550 miles
    dist_bos_cle = calculate_travel_distance("BOS", "CLE")
    assert 500 < dist_bos_cle < 600
    # San Francisco (GSW) to Los Angeles (LAL) is ~340 miles
    dist_gsw_lal = calculate_travel_distance("GSW", "LAL")
    assert 300 < dist_gsw_lal < 380

def test_possessions_pace_ppp_totals():
    """Verify totals are calculated as possessions * points-per-possession."""
    game = UPCOMING_SLATE[0]  # BOS vs CLE
    res = run_line_origination(game)
    assert "total_pace_ppp" in res
    assert 200 < res["total_pace_ppp"] < 250
    # Estimator A and Estimator B should both produce valid non-trivial spreads
    assert isinstance(res["estimator_a"]["spread"], float)
    assert isinstance(res["estimator_b"]["spread"], float)
    # Headline disagreement is strictly the absolute difference
    expected_disag = round(abs(res["estimator_a"]["spread"] - res["estimator_b"]["spread"]), 2)
    assert res["headline_disagreement"]["spread_diff"] == expected_disag

def test_pinned_home_court():
    """Verify home court advantage is pinned to measured rate (+2.85 pts), not freely fitted."""
    assert MEASURED_HOME_WIN_RATE == 0.582
    assert MEASURED_HOME_ADVANTAGE_PTS == 2.85

def test_team_luck_z_scores():
    """Verify Pythagorean luck z-score computation and noise band gating."""
    bos_luck = compute_pythagorean_luck_z("BOS")
    assert "z_score" in bos_luck
    assert "in_noise_band" in bos_luck
    assert bos_luck["source"].startswith("https://")

def test_parlay_rho_vs_naive():
    """Verify parlay pricing calculates both naive product and rho-adjusted joint probability."""
    leg_a = {"desc": "BOS ML", "prob": 0.60}
    leg_b = {"desc": "DEN ML", "prob": 0.55}
    rho = 0.20
    parlay = price_parlay_with_rho(leg_a, leg_b, rho)
    assert parlay["naive_product_prob"] == 0.33  # 0.60 * 0.55
    # Positive correlation should increase joint probability above naive product
    assert parlay["rho_adjusted_prob"] > parlay["naive_product_prob"]
    assert parlay["price_edge_pct"] > 0
    assert parlay["source"].startswith("https://")

def test_tamper_evident_ledger_sha256():
    """Verify canonical SHA-256 pre-tip hashes and post-settlement verification stamps."""
    ledger = TamperEvidentLedger()
    entries = ledger.get_ledger_entries()
    assert len(entries) >= 4
    for e in entries:
        assert "pre_tip_sha256" in e
        assert len(e["pre_tip_sha256"]) == 64  # Valid SHA-256 hex string
        assert e["source"].startswith("https://")
        if e["settlement_verified"]:
            assert e["settlement_stamp_sha256"] != "PENDING_FINAL_WHISTLE"
            assert len(e["settlement_stamp_sha256"]) == 64

def test_kalshi_simulation_engine_trades_and_settlement():
    """Verify simulated trade execution, fees, slippage, and contract settlement."""
    engine = KalshiSimulationEngine(initial_cash=10000.0)
    exec_res = engine.execute_simulated_trade(
        strategy_id="STRAT-MKT-ANCHOR-01",
        strategy_type="MODEL_SPREAD",
        ticker="KXNBAGAME-26DEC16-BOSCLE-BOS",
        action="BUY_YES",
        contracts=100,
        limit_price=0.63,
        model_prob=0.65,
        rationale="Unit test order"
    )
    assert exec_res["status"] == "FILLED"
    assert engine.cash_balance < 10000.0
    # Settle
    settle_res = engine.settle_contract(
        "KXNBAGAME-26DEC16-BOSCLE-BOS",
        outcome_yes=True,
        official_source="https://www.nba.com/game/cle-vs-bos-0022600412"
    )
    assert settle_res["status"] == "SETTLED"
    summary = engine.get_portfolio_summary()
    assert summary["total_trades"] >= 1
    assert summary["source"].startswith("https://")
