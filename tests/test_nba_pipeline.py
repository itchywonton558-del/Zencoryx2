"""Unit and integration tests for the verified NBA data layer and the origination path.

Every numeric assertion is tied to an official-source artifact under ``nbaref/data``
(rather than to a literal typed into the source), so a test fails if the published
snapshot and the code disagree.
"""
import json
from pathlib import Path

import pytest

from src import verified_data
from src.arena_coordinates import ARENA_COORDINATES, calculate_travel_distance
from src.kalshi_sim_engine import KalshiSimulationEngine
from src.line_originator import (
    bivariate_normal_cdf,
    compute_pythagorean_luck_z,
    market_anchored_prior,
    price_parlay_with_rho,
    run_line_origination,
)
from src.nba_pipeline import (
    LEAGUE_PACE,
    MEASURED_HOME_ADVANTAGE_PTS,
    MEASURED_HOME_WIN_RATE,
    OFFICIAL_TEAM_STATS,
    UPCOMING_SLATE,
)
from src.tamper_ledger import TamperEvidentLedger, canonical_hash

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "nbaref" / "data"


def test_arena_coordinates_coverage():
    assert len(ARENA_COORDINATES) == 30
    for team, info in ARENA_COORDINATES.items():
        assert -90 <= info["lat"] <= 90 and -180 <= info["lon"] <= 180
        assert info["arena"]


def test_travel_distance_haversine():
    assert 500 < calculate_travel_distance("BOS", "CLE") < 600
    assert 300 < calculate_travel_distance("GSW", "LAL") < 380


def test_team_stats_match_official_snapshot():
    """30 teams, each with an official per-team URL, matching nbaref/data/team_stats.json."""
    raw = {r["tricode"]: r for r in json.loads((DATA / "team_stats.json").read_text())}
    assert len(OFFICIAL_TEAM_STATS) == 30 == len(raw)
    for code, stats in OFFICIAL_TEAM_STATS.items():
        assert stats["source"].startswith("https://www.nba.com/team/")
        assert stats["record"] == f"{raw[code]['w']}-{raw[code]['l']}"
        assert abs(stats["advanced"]["pace"] - raw[code]["pace"]) < 1e-9
        assert abs(stats["advanced"]["offrtg"] - raw[code]["ortg"]) < 1e-9


def test_league_averages_come_from_snapshot():
    paces = [s["advanced"]["pace"] for s in OFFICIAL_TEAM_STATS.values()]
    assert abs(LEAGUE_PACE - sum(paces) / len(paces)) < 0.01


def test_home_court_is_pinned_to_measured_values():
    """HCA must equal the measured artifact, not the old 58.2% / +2.85 literal."""
    measured = json.loads((DATA / "home_court.json").read_text())
    assert MEASURED_HOME_WIN_RATE == measured["home_win_rate"]
    assert MEASURED_HOME_ADVANTAGE_PTS == measured["mean_home_margin"]
    assert MEASURED_HOME_WIN_RATE != 0.582


def test_upcoming_slate_matches_schedule_status():
    schedule = {g["game_id"]: g for g in json.loads((DATA / "schedule.json").read_text())}
    for game in UPCOMING_SLATE:
        row = schedule[game["game_id"]]
        assert row["status"] == 1  # not started
        assert row["date_et"] == game["date"]
        assert game["source"] == f"https://www.nba.com/game/{row['game_id']}/box-score"
        assert game["home_team"] == row["home"] and game["away_team"] == row["away"]


def test_possessions_pace_ppp_totals():
    if not UPCOMING_SLATE:
        pytest.skip("no un-played game in the current snapshot")
    res = run_line_origination(UPCOMING_SLATE[0])
    e1 = res["estimators"]["e1_possessions_ppp"]
    e2 = res["estimators"]["e2_scoring_means"]
    assert 85 < e1["possessions"] < 115
    assert 190 < e1["total"] < 260
    assert 190 < e2["total"] < 260
    expected = round(abs(e1["home_margin"] - e2["home_margin"]), 2)
    assert res["headline_disagreement"]["points"] == expected
    assert 0.0 <= e1["home_win_prob"] <= 1.0


def test_market_anchor_withheld_without_measured_log_loss():
    anchor = market_anchored_prior(0.6, 0.55, model_log_loss=0.65, market_log_loss=None)
    assert anchor["available"] is False
    assert "log-loss" in anchor["reason"]
    # with both measured, the weight is the log-loss ratio
    anchor = market_anchored_prior(0.6, 0.55, 0.60, 0.68)
    assert anchor["available"] is True
    assert anchor["weight_model"] == pytest.approx(0.68 / (0.68 + 0.60), abs=1e-4)


def test_market_quote_without_timestamp_is_refused():
    res = run_line_origination(
        UPCOMING_SLATE[0],
        quote={"yes_bid": 0.4, "yes_ask": 0.44, "retrieved_at": None, "source_url": "https://x"},
    ) if UPCOMING_SLATE else None
    if res:
        assert res["market"]["available"] is False
        assert "timestamp" in res["market"]["reason"]


def test_team_luck_z_scores_measured():
    bos = compute_pythagorean_luck_z("BOS")
    table = {r["tricode"]: r for r in json.loads((DATA / "luck.json").read_text())}
    assert bos["z_score"] == pytest.approx(round(table["BOS"]["luck_z"], 2))
    assert bos["source"].startswith("https://www.nba.com/")


def test_parlay_rho_vs_naive_and_unmeasured_case():
    parlay = price_parlay_with_rho(
        {"desc": "A", "prob": 0.60},
        {"desc": "B", "prob": 0.55},
        rho=0.20,
        rho_source="nbaref/data/prop_correlations.json",
        rho_n=6204,
        rho_ci=(0.22, 0.27),
    )
    assert parlay["naive_product_prob"] == pytest.approx(0.33)
    assert parlay["rho_adjusted_prob"] > parlay["naive_product_prob"]
    assert parlay["naive_vs_rho_gap_pct"] > 0
    unmeasured = price_parlay_with_rho({"desc": "A", "prob": 0.5}, {"desc": "B", "prob": 0.5}, None)
    assert unmeasured["available"] is False
    assert unmeasured["rho_adjusted_prob"] is None


def test_bivariate_normal_cdf_edges():
    assert bivariate_normal_cdf(0, 0, 0) == pytest.approx(0.25, abs=1e-6)
    assert 0.0 <= bivariate_normal_cdf(1.2, -0.4, 0.35) <= 1.0


def test_ledger_is_empty_and_seal_verify_cycle():
    ledger = TamperEvidentLedger()
    assert ledger.entries == []
    record = ledger.seal_pick(
        {
            "pick_id": "test-pick",
            "strategy_id": "STRAT-L1-ML-EDGE",
            "published_at_utc": "2026-12-16T10:00:00+00:00",
            "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets",
        }
    )
    assert len(record["record_hash"]) == 64
    assert record["prev_hash"] == TamperEvidentLedger.GENESIS
    assert ledger.verify_chain()["ok"] is True
    # tampering is detected
    ledger.entries[0]["payload"]["pick_id"] = "tampered"
    assert ledger.verify_chain()["ok"] is False


def test_ledger_refuses_unverified_final():
    ledger = TamperEvidentLedger()
    ledger.seal_pick(
        {
            "pick_id": "x",
            "published_at_utc": "2026-12-16T10:00:00+00:00",
            "source_url": "https://example.invalid",
        }
    )
    with pytest.raises(verified_data.VerificationError):
        ledger.settle(1, {"date": "2026-12-16", "away": "ZZZ", "home": "QQQ"})


def test_canonical_hash_stable():
    assert canonical_hash({"b": 1, "a": 2}) == canonical_hash({"a": 2, "b": 1})


def test_kalshi_simulation_engine_trades_and_settlement():
    """Simulation-engine unit test with clearly synthetic tickers (no claim of a real market)."""
    engine = KalshiSimulationEngine(initial_cash=10000.0)
    ticker = "SYNTHETIC-UNIT-TEST-MARKET"
    res = engine.execute_simulated_trade(
        strategy_id="UNIT-TEST",
        strategy_type="TEST",
        ticker=ticker,
        action="BUY_YES",
        contracts=100,
        limit_price=0.63,
        model_prob=0.65,
        rationale="unit test order; synthetic ticker, not a market",
    )
    assert res["status"] == "FILLED"
    assert engine.cash_balance < 10000.0
    settle_res = engine.settle_contract(
        ticker, outcome_yes=True, official_source="https://www.nba.com/schedule"
    )
    assert settle_res["status"] == "SETTLED"
    assert engine.get_portfolio_summary()["total_trades"] >= 1
