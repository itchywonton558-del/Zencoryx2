"""Declared research universe; candidates are probes, not verified facts.

A candidate becomes eligible only after the collector verifies Kalshi's own
``product_metadata.competition`` value. Official league feeds are similarly
recorded per fetch; a failed feed never produces a replacement value.
"""
from __future__ import annotations

from dataclasses import dataclass

DEMO_BASE = "https://external-api.demo.kalshi.co/trade-api/v2"
FEE_SCHEDULE_URL = "https://kalshi.com/docs/kalshi-fee-schedule.pdf"
DRAFTKINGS_SPORTSBOOK_URL = "https://sportsbook.draftkings.com/"


@dataclass(frozen=True)
class MarketCandidate:
    sport: str
    series: str
    kind: str
    competition: str


# Naming candidates are deliberately explicit. HTTP 200 alone is insufficient:
# collect.py requires an exact competition match from Kalshi event metadata.
MARKET_CANDIDATES = (
    MarketCandidate("NBA", "KXNBAGAME", "game_winner", "Pro Basketball (M)"),
    MarketCandidate("NBA", "KXNBAPTS", "player_prop", "Pro Basketball (M)"),
    MarketCandidate("NFL", "KXNFLGAME", "game_winner", "Pro Football"),
    MarketCandidate("NFL", "KXNFLTOTAL", "total", "Pro Football"),
    MarketCandidate("NCAA football", "KXNCAAFGAME", "game_winner", "NCAA Football"),
    MarketCandidate("NCAA football", "KXNCAAFTOTAL", "total", "NCAA Football"),
    MarketCandidate("NCAA men's basketball", "KXNCAAMBGAME", "game_winner", "NCAA Basketball (M)"),
    MarketCandidate("NCAA men's basketball", "KXNCAAMBTOTAL", "total", "NCAA Basketball (M)"),
    MarketCandidate("NCAA women's basketball", "KXNCAAWBGAME", "game_winner", "NCAA Basketball (W)"),
    MarketCandidate("NCAA women's basketball", "KXNCAAWBTOTAL", "total", "NCAA Basketball (W)"),
)

SPORT_SLUGS = {
    "NBA": "nba",
    "NFL": "nfl",
    "NCAA football": "ncaa_football",
    "NCAA men's basketball": "ncaa_mens_basketball",
    "NCAA women's basketball": "ncaa_womens_basketball",
}

OFFICIAL_FEEDS = (
    {
        "sport": "NBA",
        "kind": "schedule",
        "url": "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json",
        "parser": "nba_schedule_v2",
    },
    {
        "sport": "NBA",
        "kind": "scoreboard",
        "url": "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json",
        "parser": "nba_scoreboard",
    },
    {
        "sport": "NFL",
        "kind": "schedule",
        "url": "https://www.nfl.com/schedules/",
        "parser": "unverified_html",
    },
    {
        "sport": "NCAA football",
        "kind": "scoreboard",
        "url": "https://data.ncaa.com/casablanca/scoreboard/football/fbs/{year}/{month}/{day}/all-conf.json",
        "parser": "ncaa_casablanca",
    },
    {
        "sport": "NCAA men's basketball",
        "kind": "scoreboard",
        "url": "https://data.ncaa.com/casablanca/scoreboard/basketball-mens/d1/{year}/{month}/{day}/all-conf.json",
        "parser": "ncaa_casablanca",
    },
    {
        "sport": "NCAA women's basketball",
        "kind": "scoreboard",
        "url": "https://data.ncaa.com/casablanca/scoreboard/basketball-womens/d1/{year}/{month}/{day}/all-conf.json",
        "parser": "ncaa_casablanca",
    },
)

OFFICIAL_SOURCE_LINKS = {
    "NBA": "https://www.nba.com/schedule",
    "NFL": "https://www.nfl.com/schedules/",
    "NCAA football": "https://www.ncaa.com/scoreboard/football/fbs",
    "NCAA men's basketball": "https://www.ncaa.com/scoreboard/basketball-mens/d1",
    "NCAA women's basketball": "https://www.ncaa.com/scoreboard/basketball-womens/d1",
}
