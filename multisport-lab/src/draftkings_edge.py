"""Multi-sport morning player props & DraftKings edge gate (fail-closed)."""
from __future__ import annotations

from typing import Any, Dict, List

from .math_core import (
    american_to_implied_prob,
    devig_multiplicative,
    devig_power,
    net_edge_after_fee,
    beta_binomial_shrink,
)

SPORT_UNIVERSE: List[Dict[str, Any]] = [
    {
        "sport": "NBA",
        "league": "National Basketball Association",
        "kalshi_game_series": "KXNBAGAME",
        "kalshi_demo_status": "VERIFIED (series-scoped; 33 local event JSONs, 5,217 trade prints)",
        "draftkings_live_feed": "UNAVAILABLE (no authorized API key/feed; blank by policy)",
        "official_scoreboard_url": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard",
        "official_injury_url": "https://official.nba.com/nba-injury-report/",
        "kalshi_endpoint": "https://external-api.demo.kalshi.co/trade-api/v2/events?series_ticker=KXNBAGAME&status=open&with_nested_markets=true",
        "props_published": 0,
        "gate_decision": "BLOCKED — No verified live DraftKings odds feed",
    },
    {
        "sport": "NFL",
        "league": "National Football League",
        "kalshi_game_series": "KXNFLGAME (unverified on demo)",
        "kalshi_demo_status": "NOT IN /events (only awards/retirements like KXESPYNFL, KXNFLRETIRE in generic capture)",
        "draftkings_live_feed": "UNAVAILABLE (no authorized API key/feed; blank by policy)",
        "official_scoreboard_url": "https://www.espn.com/nfl/scoreboard",
        "official_injury_url": "https://www.nfl.com/injuries/",
        "kalshi_endpoint": "https://external-api.demo.kalshi.co/trade-api/v2/series?category=Sports",
        "props_published": 0,
        "gate_decision": "BLOCKED — Missing series-verified game tickers + DK feed",
    },
    {
        "sport": "NCAAF",
        "league": "NCAA Football (Men's FBS)",
        "kalshi_game_series": "KXNCAAFGAME (unverified on demo)",
        "kalshi_demo_status": "NOT IN /events (only futures/coach-leave like KXNCAAFTFUT, KXNCAAFCOACHLEAVE)",
        "draftkings_live_feed": "UNAVAILABLE (no authorized API key/feed; blank by policy)",
        "official_scoreboard_url": "https://www.espn.com/college-football/scoreboard",
        "official_injury_url": "https://www.espn.com/college-sports/scoreboard",
        "kalshi_endpoint": "https://external-api.demo.kalshi.co/trade-api/v2/series?category=Sports",
        "props_published": 0,
        "gate_decision": "BLOCKED — Missing series-verified game tickers + DK feed",
    },
    {
        "sport": "NCAAB (M)",
        "league": "NCAA Men's Basketball (D-I)",
        "kalshi_game_series": "KXNCAAMBGAME (unverified on demo)",
        "kalshi_demo_status": "NOT IN /events (only coach-leave like KXNCAAMBCOACHLEAVE in generic capture)",
        "draftkings_live_feed": "UNAVAILABLE (no authorized API key/feed; blank by policy)",
        "official_scoreboard_url": "https://www.espn.com/mens-college-basketball/scoreboard",
        "official_injury_url": "https://www.espn.com/college-sports/scoreboard",
        "kalshi_endpoint": "https://external-api.demo.kalshi.co/trade-api/v2/series?category=Sports",
        "props_published": 0,
        "gate_decision": "BLOCKED — Missing D-I game logs + DK feed + series verify",
    },
    {
        "sport": "NCAAW (W)",
        "league": "NCAA Women's Basketball (D-I)",
        "kalshi_game_series": "KXNCAAWBGAME (unverified on demo)",
        "kalshi_demo_status": "NOT IN /events (only conf-streak/backpay like KXNCAAWBCONFSTREAK)",
        "draftkings_live_feed": "UNAVAILABLE (no authorized API key/feed; blank by policy)",
        "official_scoreboard_url": "https://www.espn.com/womens-college-basketball/scoreboard",
        "official_injury_url": "https://www.espn.com/college-sports/scoreboard",
        "kalshi_endpoint": "https://external-api.demo.kalshi.co/trade-api/v2/series?category=Sports",
        "props_published": 0,
        "gate_decision": "BLOCKED — Missing D-I game logs + DK feed + series verify",
    },
]


def evaluate_prop_candidate(
    hits_l10: int,
    games_l10: int,
    dk_over_american: float,
    dk_under_american: float,
    kalshi_ask: float,
    min_edge: float = 0.03,
    fee_coeff: float = 0.07,
    prior_mean: float = 0.55,
    prior_strength: float = 10.0,
) -> Dict[str, Any]:
    """Screen a single prop given user-supplied verified DraftKings + Kalshi inputs."""
    raw_over = american_to_implied_prob(dk_over_american)
    raw_under = american_to_implied_prob(dk_under_american)
    dv_mult = devig_multiplicative([raw_over, raw_under])[0]
    dv_pow = devig_power([raw_over, raw_under])[0]
    shrink = beta_binomial_shrink(hits_l10, games_l10, prior_mean=prior_mean, prior_strength=prior_strength)
    fee_info = net_edge_after_fee(shrink["shrunk_prob"], kalshi_ask, coeff=fee_coeff)
    edge_vs_dk = shrink["shrunk_prob"] - dv_pow
    passes = (
        games_l10 >= 10
        and fee_info["net_edge"] >= min_edge
        and edge_vs_dk >= min_edge
    )
    return {
        "dk_raw_over": round(raw_over, 6),
        "dk_raw_under": round(raw_under, 6),
        "dk_devig_mult": round(dv_mult, 6),
        "dk_devig_power": round(dv_pow, 6),
        "shrunk_stats": shrink,
        "edge_vs_dk_power": round(edge_vs_dk, 6),
        "kalshi_fee_analysis": fee_info,
        "min_edge_threshold": min_edge,
        "decision": "PASS_CANDIDATE (requires live verification)" if passes else "BLOCKED",
    }


def build_props_report() -> Dict[str, Any]:
    return {
        "surface": "PROJECTION_ONLY_GATED",
        "bet_eligible_props": 0,
        "live_draftkings_connected": False,
        "policy": (
            "Fail-closed: DraftKings odds fields stay blank/null whenever no authorized live "
            "DraftKings quote exists. No synthetic or guessed lines are ever published."
        ),
        "sports": SPORT_UNIVERSE,
        "worked_math_example_label": "SYNTHETIC FORMULA VERIFICATION ONLY (NOT A LIVE BET)",
        "worked_math_example": evaluate_prop_candidate(
            hits_l10=9,
            games_l10=10,
            dk_over_american=-135,
            dk_under_american=+110,
            kalshi_ask=0.58,
        ),
    }
