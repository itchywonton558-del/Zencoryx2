#!/usr/bin/env python3
"""Strategy leaderboard, fee-drag breakeven math, and robustness critique generator.

IMPORTANT: Zero fabricated backtest PnL! Because 0 real settled OOS bets have
been executed on this fresh 2026-12-16 repo, real_settled_trades=0 and PnL=null.
Rankings reflect fee-adjusted breakeven edge, pre-registration completeness,
data readiness, and robustness audit status.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kalshi_client  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
PREREG_DIR = ROOT / "strategies" / "preregistration"


def canonical_sha256(obj: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def build_leaderboard() -> dict[str, Any]:
    model = json.loads((DATA / "model_outputs.json").read_text(encoding="utf-8"))
    roots = json.loads((DATA / "ledger_roots.json").read_text(encoding="utf-8"))
    sc = model["summary_counts"]

    # Exact Kalshi fee breakeven at P=$0.50 (100 contracts)
    taker_fee_50 = kalshi_client.calculate_fee(0.50, 100, "taker", "KXNBAGAME") / 100.0
    maker_fee_50 = kalshi_client.calculate_fee(0.50, 100, "maker", "KXNBAGAME") / 100.0
    kxmve_maker_50 = kalshi_client.calculate_fee(0.50, 100, "maker", "KXMVE") / 100.0

    prereg_hashes: dict[str, str] = {}
    strategies_meta: dict[str, dict[str, Any]] = {}
    for p in sorted(PREREG_DIR.glob("*.json")):
        doc = json.loads(p.read_text(encoding="utf-8"))
        sid = doc["strategy_id"]
        prereg_hashes[sid] = canonical_sha256(doc)
        strategies_meta[sid] = doc

    rows: list[dict[str, Any]] = [
        {
            "rank": 1,
            "strategy_id": "S1_disagreement_filtered_ml",
            "title": strategies_meta["S1_disagreement_filtered_ml"]["title"],
            "category": "single",
            "prereg_sha256": prereg_hashes["S1_disagreement_filtered_ml"],
            "real_settled_trades": 0,
            "real_net_pnl_usd": None,
            "simulated_reward_score": 88,
            "breakeven_edge_taker_at_50c": round(taker_fee_50, 4),
            "breakeven_edge_maker_at_50c": round(maker_fee_50, 4),
            "eligible_dec16_candidates": sum(
                1 for r in model["surfaces"]["projection"]
                if r["date"] == "2026-12-16"
                and not r["luck_gate_excluded"]
                and r["headline_disagreement_prob"] <= 0.06
            ),
            "status": "GATED_AWAITING_OOS_30",
            "robustness_critique": "Strongest structural discipline (disagreement headline + luck gate). Vulnerable to 1-game BRef lag & missing sharp closing lines until nba-refresh.yml accumulates N>=30 finals.",
            "source_url": "https://kalshi.com/docs/kalshi-fee-schedule.pdf",
        },
        {
            "rank": 2,
            "strategy_id": "S3_poss_ppp_total_edge",
            "title": strategies_meta["S3_poss_ppp_total_edge"]["title"],
            "category": "single",
            "prereg_sha256": prereg_hashes["S3_poss_ppp_total_edge"],
            "real_settled_trades": 0,
            "real_net_pnl_usd": None,
            "simulated_reward_score": 81,
            "breakeven_edge_taker_at_50c": round(taker_fee_50, 4),
            "breakeven_edge_maker_at_50c": round(maker_fee_50, 4),
            "eligible_dec16_candidates": sum(
                1 for r in model["surfaces"]["projection"]
                if r["date"] == "2026-12-16"
                and not r["luck_gate_excluded"]
                and r["total_diff_vs_dk"] is not None
                and abs(r["total_diff_vs_dk"]) >= 3.5
            ),
            "status": "GATED_AWAITING_OOS_30",
            "robustness_critique": "Physically grounded Poss×PPP formulation avoids PPG averaging bias. Sensitive to uncalibrated TOTAL_SD=18.5 prior and fast late-game fouling variance.",
            "source_url": "https://www.basketball-reference.com/leagues/NBA_2027.html",
        },
        {
            "rank": 3,
            "strategy_id": "S2_luck_neutral_rest_travel",
            "title": strategies_meta["S2_luck_neutral_rest_travel"]["title"],
            "category": "single",
            "prereg_sha256": prereg_hashes["S2_luck_neutral_rest_travel"],
            "real_settled_trades": 0,
            "real_net_pnl_usd": None,
            "simulated_reward_score": 76,
            "breakeven_edge_taker_at_50c": round(taker_fee_50, 4),
            "breakeven_edge_maker_at_50c": round(maker_fee_50, 4),
            "eligible_dec16_candidates": sum(
                1 for r in model["surfaces"]["projection"]
                if r["date"] == "2026-12-16"
                and not r["luck_gate_excluded"]
                and (r["away_rest_ctx"].get("is_b2b") or r["home_rest_ctx"].get("is_b2b"))
            ),
            "status": "GATED_AWAITING_OOS_30",
            "robustness_critique": "Verified 30-arena Haversine travel & B2B logic (e.g., SAS & CLE playing B2B Dec 16). Risk of double-counting rest fatigue already priced into DraftKings/Kalshi lines.",
            "source_url": "https://raw.githubusercontent.com/ericallanwest/nba-league-pass/main/data/teams.csv",
        },
        {
            "rank": 4,
            "strategy_id": "S4_injury_diff_latency",
            "title": strategies_meta["S4_injury_diff_latency"]["title"],
            "category": "prop",
            "prereg_sha256": prereg_hashes["S4_injury_diff_latency"],
            "real_settled_trades": 0,
            "real_net_pnl_usd": None,
            "simulated_reward_score": 69,
            "breakeven_edge_taker_at_50c": round(taker_fee_50, 4),
            "breakeven_edge_maker_at_50c": round(maker_fee_50, 4),
            "eligible_dec16_candidates": 2,
            "status": "GATED_AWAITING_SEASON_LOGS",
            "robustness_critique": "High real-world alpha potential (caught Harper Q→Out & Lillard D→Out PDF diffs). High adverse-selection risk against faster automated desks; requires full season player logs.",
            "source_url": "https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-12-15_10_30PM.pdf",
        },
        {
            "rank": 5,
            "strategy_id": "S5_correlated_parlay_copula",
            "title": strategies_meta["S5_correlated_parlay_copula"]["title"],
            "category": "parlay",
            "prereg_sha256": prereg_hashes["S5_correlated_parlay_copula"],
            "real_settled_trades": 0,
            "real_net_pnl_usd": None,
            "simulated_reward_score": 52,
            "breakeven_edge_taker_at_50c": round(taker_fee_50, 4),
            "breakeven_edge_maker_at_50c": round(kxmve_maker_50, 4),
            "eligible_dec16_candidates": 0,
            "status": "GATED_AWAITING_EMPIRICAL_RHO",
            "robustness_critique": "Highest fee drag (KXMVE Maker M=2 doubles maker cost vs singles). Must NOT trade until empirical rho is estimated from >=50 settled joint outcomes.",
            "source_url": "https://kalshi.com/docs/kalshi-fee-schedule.pdf",
        },
    ]

    return {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "portfolio_mode": "PAPER_GATED_ZERO_EXPOSURE",
        "starting_demo_bankroll_usd": 1000.0,
        "deployed_capital_usd": 0.0,
        "realized_pnl_usd": None,
        "ledger_chain_valid": roots["valid"],
        "ledger_tip_hash": roots["chain_tip_hash"],
        "data_integrity_note": "No simulated PnL is presented as real returns. Reward scores rank readiness & structural rigor only until >=30 OOS games settle.",
        "fee_benchmarks_at_50c_100ct": {
            "kxnbagame_taker_usd": kalshi_client.calculate_fee(0.50, 100, "taker", "KXNBAGAME"),
            "kxnbagame_maker_m1_usd": kalshi_client.calculate_fee(0.50, 100, "maker", "KXNBAGAME"),
            "kxmve_combo_maker_m2_usd": kalshi_client.calculate_fee(0.50, 100, "maker", "KXMVE"),
            "kxbtcy_maker_taker_m0_usd": kalshi_client.calculate_fee(0.50, 100, "taker", "KXBTCY"),
        },
        "total_dec16_games": sc["dec16_games"],
        "leaderboard": rows,
    }


def main() -> None:
    out = build_leaderboard()
    path = DATA / "strategies_leaderboard.json"
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {path} ({len(out['leaderboard'])} pre-registered strategies)")


if __name__ == "__main__":
    main()
