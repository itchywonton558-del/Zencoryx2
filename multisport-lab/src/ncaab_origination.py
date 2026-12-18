"""NCAAB Men's & NCAAW Women's origination model, frozen pre-regs & skill leaderboard."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from .math_core import (
    calibrate_elo_hca,
    dual_estimator_report,
    elo_win_prob,
    evaluate_8_gates,
    luck_zscore,
    possessions_ppp_win_prob,
    preregistration_hash,
    redistribute_minutes,
    build_ledger_chain,
    verify_ledger_chain,
)


def _prereg_specs() -> List[Dict[str, Any]]:
    specs = [
        {
            "strategy_id": "MS-S1",
            "name": "Dual-Estimator Disagreement Singles",
            "universe": "NBA / NCAAB (M) / NCAAW (W) game moneylines",
            "signal": "Enter only when |p_Elo - p_Eff| <= 0.06 AND |blend - market_ask - fee| >= 0.04",
            "estimator_pin": "Elo HCA pinned to trailing measured home-win rate; Possessions x PPP",
            "luck_filter": "Exclude teams with |Pythagorean luck z| > 2.0",
            "settlement_rule": "Official league final score / Kalshi resolution == yes|no",
            "frozen_at_utc": "2026-12-18T00:00:00Z",
            "reward_tier_rule": "Tier A only if all 8 validation gates pass",
        },
        {
            "strategy_id": "MS-S2",
            "name": "Luck-Stripped Noise-Band Fade",
            "universe": "NBA & NCAAB (M) over-performing favorites (|z| > 2.0)",
            "signal": "Fade teams winning >2.0 sigma above Pythagorean expectation when ask >= model + fee + 0.03",
            "estimator_pin": "Pythagorean exponent 13.91 (NBA) / 11.5 (NCAAB placeholder pending fit)",
            "luck_filter": "Requires >= 12 games played before z-score eligibility",
            "settlement_rule": "Official league final score / Kalshi resolution",
            "frozen_at_utc": "2026-12-18T00:00:00Z",
            "reward_tier_rule": "Tier B if n >= 100 settled, net PnL > 0, luck-stripped residual > 0",
        },
        {
            "strategy_id": "MS-S3",
            "name": "Shrunk 9-of-10 Same-Slate Correlated Parlay",
            "universe": "Verified L10 player props across NBA/NFL/NCAAF/NCAAB/NCAAW",
            "signal": "Beta-Binomial shrunk prob (prior 0.55, k=10) priced via Gaussian copula rho vs naive",
            "estimator_pin": "Measured empirical rho required (n >= 30 overlapping games per pair)",
            "luck_filter": "Reject legs whose Wilson 95% CI lower bound <= market implied prob",
            "settlement_rule": "Official box score + DraftKings settlement rules",
            "frozen_at_utc": "2026-12-18T00:00:00Z",
            "reward_tier_rule": "Blocked until live DK feed + verified L10 logs exist",
        },
        {
            "strategy_id": "MS-S4",
            "name": "Injury Minutes-Redistribution Prop",
            "universe": "NBA & NCAAB games within 60m of verified official injury PDF revision",
            "signal": "Redistribute OUT player minutes across active top-8 rotation conserving 240/200 min",
            "estimator_pin": "Revision timestamp + retrieval timestamp both logged before tip",
            "luck_filter": "No attribution without timestamped official PDF artifact",
            "settlement_rule": "Official box score + verified closing line",
            "frozen_at_utc": "2026-12-18T00:00:00Z",
            "reward_tier_rule": "Research-only until n >= 100 post-revision settled props",
        },
    ]
    out: List[Dict[str, Any]] = []
    for sp in specs:
        h = preregistration_hash(sp)
        out.append({**sp, "prereg_sha256": h})
    return out


def build_ncaab_and_ledger_report(repo_root: Path) -> Dict[str, Any]:
    preregs = _prereg_specs()

    # Use REAL committed NBA advanced stats from data/team_stats_advanced_2026-12-16.json
    # strictly for estimator calibration verification (no fabricated college ratings!)
    adv_path = repo_root / "data" / "team_stats_advanced_2026-12-16.json"
    real_nba_dual_checks: List[Dict[str, Any]] = []
    if adv_path.exists():
        adv = json.loads(adv_path.read_text(encoding="utf-8"))
        teams = adv.get("teams", [])
        # Measure league avg off_rtg directly from committed file
        league_avg = sum(float(t.get("off_rtg", 114.0)) for t in teams) / max(1, len(teams))
        hca_elo = calibrate_elo_hca(0.57)  # documented baseline placeholder until trailing home% measured
        by_abbr = {t["abbr"]: t for t in teams if "abbr" in t}
        pairs = [("SAS", "CLE"), ("DEN", "POR"), ("BOS", "WAS"), ("LAC", "CHA")]
        for home_ab, away_ab in pairs:
            ht = by_abbr.get(home_ab)
            at = by_abbr.get(away_ab)
            if not ht or not at:
                continue
            # Simple net-rating proxy -> Elo anchor (1500 + 30 * net_rtg)
            elo_h = 1500.0 + 30.0 * float(ht.get("net_rtg", 0.0))
            elo_a = 1500.0 + 30.0 * float(at.get("net_rtg", 0.0))
            p_elo = elo_win_prob(elo_h, elo_a, hca_elo=hca_elo)
            eff = possessions_ppp_win_prob(
                home_off_rtg=float(ht.get("off_rtg", league_avg)),
                home_def_rtg=float(ht.get("def_rtg", league_avg)),
                away_off_rtg=float(at.get("off_rtg", league_avg)),
                away_def_rtg=float(at.get("def_rtg", league_avg)),
                league_avg_rtg=league_avg,
                pace=float(ht.get("pace", 99.0) + at.get("pace", 99.0)) * 0.5,
            )
            dual = dual_estimator_report(p_elo, eff["home_win_prob"])
            # Luck check using off_rtg/def_rtg ratio as proxy when exact PF/PA omitted
            lk_h = luck_zscore(
                int(ht.get("w", 1)),
                int(ht.get("l", 1)),
                float(ht.get("off_rtg", 110.0)),
                float(ht.get("def_rtg", 110.0)),
            )
            real_nba_dual_checks.append({
                "matchup": f"{away_ab} @ {home_ab}",
                "home_record": f"{ht.get('w')}-{ht.get('l')}",
                "away_record": f"{at.get('w')}-{at.get('l')}",
                "dual": dual,
                "expected_margin": eff["expected_margin"],
                "home_luck_z": lk_h["luck_z"],
                "home_pass_luck_band": lk_h["pass_noise_band"],
                "source_url": adv.get("source_url", "https://www.nba.com/stats"),
                "retrieved_at_utc": adv.get("retrieved_at_utc"),
            })

    # Conservation-checked rotation redistribution example (strictly labeled unit demonstration)
    sample_rotation = {
        "Starter_1": 34.0, "Starter_2": 32.0, "Starter_3": 30.0, "Starter_4": 28.0,
        "Starter_5": 26.0, "Bench_6": 22.0, "Bench_7": 18.0, "Bench_8": 16.0,
        "Bench_9": 14.0, "Bench_10": 10.0, "Out_Player": 10.0,
    }
    redist = redistribute_minutes(sample_rotation, ["Out_Player"], team_total_minutes=240.0, top_n=8)

    # 8-gate evaluation for each strategy (all fail-closed: 0 settled bets under frozen rules)
    leaderboard: List[Dict[str, Any]] = []
    for sp in preregs:
        gate_eval = evaluate_8_gates({
            "prereg_hash": sp["prereg_sha256"],
            "n_settled": 0,
            "net_pnl_dollars": 0.0,
            "fees_verified": False,
            "z_score": 0.0,
            "luck_stripped_edge": 0.0,
            "avg_clv": None,
            "bootstrap_ci_lo": None,
            "live_dk_verified": False,
            "max_dd_pct": 0.0,
        })
        leaderboard.append({
            "strategy_id": sp["strategy_id"],
            "name": sp["name"],
            "prereg_sha256": sp["prereg_sha256"],
            "n_settled": 0,
            "reward_tier": "NONE (GATED)",
            "gates_passed": f"{gate_eval['n_passed']}/{gate_eval['n_total']}",
            "status": gate_eval["status"],
            "gate_detail": gate_eval,
        })

    # Build SHA-256 tamper-evident ledger chain anchored by the 4 frozen pre-registrations
    ledger_records = [
        {
            "event_type": "PREREGISTRATION_FROZEN",
            "strategy_id": sp["strategy_id"],
            "prereg_sha256": sp["prereg_sha256"],
            "frozen_at_utc": sp["frozen_at_utc"],
            "universe": sp["universe"],
            "source_url": "https://itchywonton558-del.github.io/Zencoryx2/multisport-lab/ledger.html",
        }
        for sp in preregs
    ]
    chain = build_ledger_chain(ledger_records)
    chain_ok, chain_err = verify_ledger_chain(chain)

    return {
        "surface": "PROJECTION_AND_PREREGISTRATION",
        "bet_unlocked": False,
        "ncaab_womens_data_status": (
            "SCHEMA_READY_DATA_GAP: ESPN scoreboards verified reachable for 2026-12-18 "
            "(Grambling vs #6 Duke, Mount St. Mary's vs #21 Nebraska, Holy Cross vs #23 Texas A&M), "
            "but historical D-I team efficiency, pace, arena coordinates, and game-level Kalshi demo "
            "series tickers are NOT yet ingested. No synthetic college Elo ratings are fabricated."
        ),
        "verified_espn_urls": [
            "https://www.espn.com/mens-college-basketball/scoreboard",
            "https://www.espn.com/womens-college-basketball/scoreboard",
            "https://www.espn.com/college-football/scoreboard",
            "https://www.espn.com/nfl/scoreboard",
        ],
        "preregs": preregs,
        "leaderboard": leaderboard,
        "nba_dual_estimator_calibration_checks": real_nba_dual_checks,
        "minutes_redistribution_demo": {
            "label": "UNIT TEST CONSERVING 240.0 TEAM MINUTES (NOT A LIVE PROJECTION)",
            "out_players": ["Out_Player"],
            "total_minutes_after": round(sum(redist.values()), 2),
            "top_5_after": dict(list(redist.items())[:5]),
        },
        "ledger": {
            "entry_count": len(chain),
            "chain_verified": chain_ok,
            "chain_error": chain_err,
            "genesis_hash": "0" * 64,
            "tip_hash": chain[-1]["entry_hash"] if chain else "0" * 64,
            "entries": chain,
        },
    }
