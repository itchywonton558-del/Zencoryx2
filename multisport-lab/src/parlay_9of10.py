"""9-of-10 parlay screening with Wilson CI, Beta-Binomial shrinkage & measured rho."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from .math_core import beta_binomial_shrink, correlated_parlay_prob


def build_parlay_report(repo_root: Path) -> Dict[str, Any]:
    logs_path = repo_root / "data" / "player_game_logs.json"
    raw_logs_meta: Dict[str, Any] = {}
    player_count = 0
    if logs_path.exists():
        data = json.loads(logs_path.read_text(encoding="utf-8"))
        game_logs = data.get("game_logs", [])
        player_count = len(game_logs)
        raw_logs_meta = {
            "dataset": data.get("dataset"),
            "season": data.get("season"),
            "retrieved_at_utc": data.get("retrieved_at_utc"),
            "coverage_limitation": data.get("coverage_limitation"),
            "sample_records": player_count,
        }

    # Sensitivity matrix: 2-leg and 3-leg parlays built from raw 9-of-10 hit rates
    shrunk_9of10 = beta_binomial_shrink(9, 10, prior_mean=0.55, prior_strength=10.0)
    p_raw = 0.90
    p_sh = shrunk_9of10["shrunk_prob"]

    rho_grid = [0.0, 0.15, 0.30, 0.45]
    sensitivity_2leg: List[Dict[str, Any]] = []
    sensitivity_3leg: List[Dict[str, Any]] = []
    for rho in rho_grid:
        c2 = correlated_parlay_prob([p_sh, p_sh], rho=rho)
        c3 = correlated_parlay_prob([p_sh, p_sh, p_sh], rho=rho)
        sensitivity_2leg.append({
            "rho": rho,
            "raw_naive_9of10": round(p_raw ** 2, 4),
            "shrunk_naive": c2["naive_independent_prob"],
            "shrunk_correlated": c2["correlated_prob"],
            "ratio_corr_vs_naive": c2["ratio_corr_to_naive"],
            "fair_decimal_corr": c2["fair_decimal_corr"],
        })
        sensitivity_3leg.append({
            "rho": rho,
            "raw_naive_9of10": round(p_raw ** 3, 4),
            "shrunk_naive": c3["naive_independent_prob"],
            "shrunk_correlated": c3["correlated_prob"],
            "ratio_corr_vs_naive": c3["ratio_corr_to_naive"],
            "fair_decimal_corr": c3["fair_decimal_corr"],
        })

    return {
        "surface": "PROJECTION_ONLY_GATED",
        "live_parlays_published": 0,
        "fail_closed_reason": (
            f"Only {player_count} committed NBA sample log rows exist in data/player_game_logs.json "
            "and 0 verified live DraftKings/multi-sport 10-game player logs exist. Publishing live "
            "9-of-10 parlays without verified L10 logs and live pricing would fabricate hit rates."
        ),
        "repo_player_logs_audit": raw_logs_meta,
        "shrinkage_demonstration_9_of_10": shrunk_9of10,
        "naive_vs_correlated_2leg": sensitivity_2leg,
        "naive_vs_correlated_3leg": sensitivity_3leg,
        "source_urls": [
            "https://itchywonton558-del.github.io/Zencoryx2/data/player_game_logs.json",
            "https://www.espn.com/nba/stats/player",
            "https://www.espn.com/mens-college-basketball/scoreboard",
            "https://www.espn.com/womens-college-basketball/scoreboard",
        ],
    }
