"""Central configuration. Every constant here is tied to a source recorded in COORDINATION.md.

Values that are *policy* (limits, thresholds) are marked POLICY. Values that are *facts* about an
external system (URLs, path shapes) are marked SOURCE and must have an official link in SOURCE_REGISTER.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SNAPSHOTS = DATA / "snapshots"
PREREG = DATA / "preregistrations"
INJURY_PDFS = DATA / "injuries"

# --------------------------------------------------------------------------------------------
# Kalshi. SOURCE: https://docs.kalshi.com/getting_started/api_environments
# --------------------------------------------------------------------------------------------
KALSHI_ENV = os.environ.get("KALSHI_ENV", "demo").strip().lower()
KALSHI_REST = {
    "demo": "https://external-api.demo.kalshi.co/trade-api/v2",
    "prod": "https://external-api.kalshi.com/trade-api/v2",
}
KALSHI_WS = {
    "demo": "wss://external-api-ws.demo.kalshi.co/trade-api/ws/v2",
    "prod": "wss://external-api-ws.kalshi.com/trade-api/ws/v2",
}
# SOURCE: https://kalshi.com/docs/kalshi-fee-schedule.pdf (effective 2026-07-07)
FEE_TAKER_COEF = 0.07
FEE_MAKER_COEF = 0.0175
FEE_PRICE_MULTIPLIER = 1

KALSHI_KEY_ID = os.environ.get("KALSHI_API_KEY_ID", "").strip()
KALSHI_KEY_PEM = os.environ.get("KALSHI_PRIVATE_KEY", "").strip()
KALSHI_FEE_WAIVED_SERIES: tuple[str, ...] = ()  # POLICY: add series that Kalshi publishes as fee-free

# --------------------------------------------------------------------------------------------
# NBA official feeds. Each URL was fetched successfully during the 2026-12-16 session and the
# payload's own `meta.request` field was checked against the NBA media-ops origin.
# --------------------------------------------------------------------------------------------
NBA_SCOREBOARD = "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json"
NBA_SCHEDULE = "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json"
NBA_INJURY_PAGE = "https://www.nba.com/players/injury-report"
NBA_INJURY_PDF_HOST = "https://ak-static.cms.nba.com/referee/injury"
NBA_STATS_TEAM = "https://stats.nba.com/stats/leaguedashteamstats"
NBA_STATS_PLAYER_GAMELOG = "https://stats.nba.com/stats/playergamelogs"
NBA_SEASON = os.environ.get("NBA_SEASON", "2026-27")
NBA_SEASON_TYPE = "Regular Season"

# --------------------------------------------------------------------------------------------
# POLICY: freshness / provenance gates
# --------------------------------------------------------------------------------------------
MAX_MARKET_SNAPSHOT_AGE_S = 30 * 60
MAX_SCOREBOARD_AGE_S = 15 * 60
MAX_SCHEDULE_AGE_H = 36
MAX_INJURY_AGE_H = 12
MIN_GAMES_FOR_RATING = 8
MIN_GAMES_FOR_BACKTEST = 40
MIN_BETS_FOR_PROMOTION = 100
LUCK_BAND_Z = 2.0
HCA_SIGMA_POINTS = 12.0  # POLICY: margin sd used to convert measured home-win rate to points

# --------------------------------------------------------------------------------------------
# POLICY: paper-trading risk envelope (demo account only, never production)
# --------------------------------------------------------------------------------------------
ENABLE_PAPER_TRADING = os.environ.get("ENABLE_PAPER_TRADING", "0") == "1"
STAKE_FRACTION = 0.02          # fraction of bankroll risked per pick at full confidence
MAX_STAKE_CENTS = 500          # hard cap per order
MAX_OPEN_POSITIONS = 12
MIN_EDGE = 0.03                # model prob minus executable price
MAX_SPREAD_CENTS = 6           # skip books wider than this
MIN_DEPTH_CONTRACTS = 20       # require this much size at the touch
KELLY_CAP = 0.25               # fractional Kelly

# --------------------------------------------------------------------------------------------
# SOURCE_REGISTER is rendered on sources.html. Keep entries to pages actually opened this session
# or fetched by the pipeline, so a reviewer can re-check each row.
# --------------------------------------------------------------------------------------------
SOURCE_REGISTER = [
    {
        "id": "kalshi-environments",
        "title": "Kalshi API Environments and Endpoints",
        "url": "https://docs.kalshi.com/getting_started/api_environments",
        "used_for": "Demo REST/WS base URLs",
        "checked": "2026-12-16",
        "official": True,
    },
    {
        "id": "kalshi-auth",
        "title": "Kalshi API Keys (Ed25519 signing, headers, 30s timestamp window)",
        "url": "https://docs.kalshi.com/getting_started/api_keys",
        "used_for": "Request signing implementation",
        "checked": "2026-12-16",
        "official": True,
    },
    {
        "id": "kalshi-quickstart-auth",
        "title": "Kalshi Quick Start: Authenticated Requests",
        "url": "https://docs.kalshi.com/getting_started/quick_start_authenticated_requests",
        "used_for": "Pre-sign string, balance endpoint, error codes",
        "checked": "2026-12-16",
        "official": True,
    },
    {
        "id": "kalshi-create-order-v2",
        "title": "Kalshi Create Order (V2)",
        "url": "https://docs.kalshi.com/api-reference/orders/create-order-v2",
        "used_for": "Order payload shape; legacy /portfolio/orders writes return 410",
        "checked": "2026-12-16",
        "official": True,
    },
    {
        "id": "kalshi-orderbook",
        "title": "Kalshi Orderbook Responses",
        "url": "https://docs.kalshi.com/getting_started/orderbook_responses",
        "used_for": "Bid-only book, implied ask = 1 - opposite best bid, depth arithmetic",
        "checked": "2026-12-16",
        "official": True,
    },
    {
        "id": "kalshi-markets",
        "title": "Kalshi Get Markets",
        "url": "https://docs.kalshi.com/api-reference/market/get-markets",
        "used_for": "Market fields, status filters, cursor paging",
        "checked": "2026-12-16",
        "official": True,
    },
    {
        "id": "kalshi-fee-schedule",
        "title": "Kalshi Fee Schedule (PDF, effective 2026-07-07)",
        "url": "https://kalshi.com/docs/kalshi-fee-schedule.pdf",
        "used_for": "Taker 0.07 and maker 0.0175 fee coefficients",
        "checked": "2026-12-16",
        "official": True,
    },
    {
        "id": "kalshi-fee-page",
        "title": "Kalshi Fee Schedule (HTML)",
        "url": "https://kalshi.com/fee-schedule",
        "used_for": "Series-level fee multipliers and maker-fee table",
        "checked": "2026-12-16",
        "official": True,
    },
    {
        "id": "kalshi-fee-rounding",
        "title": "Kalshi Fee Rounding",
        "url": "https://docs.kalshi.com/getting_started/fee_rounding",
        "used_for": "Fee precision and balance rounding behaviour",
        "checked": "2026-12-16",
        "official": True,
    },
    {
        "id": "kalshi-canvas",
        "title": "Kalshi Pro Canvas",
        "url": "https://pro.kalshi.com/canvas",
        "used_for": "Trend context only; behind login, not scraped, marked unverified",
        "checked": "2026-12-16",
        "official": True,
    },
    {
        "id": "nba-scoreboard",
        "title": "NBA official live scoreboard JSON",
        "url": NBA_SCOREBOARD,
        "used_for": "Live/final scores, per-quarter scores, game status",
        "checked": "2026-12-16",
        "official": True,
    },
    {
        "id": "nba-schedule",
        "title": "NBA official season schedule JSON (2026-27)",
        "url": NBA_SCHEDULE,
        "used_for": "Slate, tip times, arena, rest/travel inputs",
        "checked": "2026-12-16",
        "official": True,
    },
    {
        "id": "nba-injury",
        "title": "NBA Official Injury Report",
        "url": NBA_INJURY_PAGE,
        "used_for": "Report cadence and PDF links (ak-static.cms.nba.com)",
        "checked": "2026-12-16",
        "official": True,
    },
    {
        "id": "nba-stats",
        "title": "NBA Stats (team traditional/advanced/opponent, player game logs)",
        "url": "https://www.nba.com/stats",
        "used_for": "Model inputs; endpoint availability probed per run",
        "checked": "2026-12-16",
        "official": True,
    },
    {
        "id": "pages-docs",
        "title": "GitHub Pages documentation",
        "url": "https://docs.github.com/en/pages",
        "used_for": "Publishing model (legacy build from main)",
        "checked": "2026-12-16",
        "official": True,
    },
]

POLICY_NOTES = {
    "surfaces": "The projection surface publishes estimates with sources. The bet surface stays "
                "disabled until every gate in data/status.json passes. They are never mixed.",
    "settlement": "A market is settled only from the official final score (gameStatus==3) with "
                  "quarter scores that sum to the final total; otherwise it is left open and flagged.",
    "ledger": "Each pick is hashed with the previous entry hash before tip and re-verified after "
              "settlement. A chain mismatch invalidates every later entry.",
    "luck": "Teams outside the luck noise band (|z| <= 2.0) may not be the sole basis of a published "
            "strategy; such strategies are refused, not down-weighted.",
    "estimators": "Two independent estimators are published separately; their disagreement is the "
                  "headline confidence signal and the blend is shown underneath.",
}
