"""Official source registry.

URLs are public league/sportsbook pages, not credentials or private endpoints.
The rolling league URLs are intentional: the final redirected URL is recorded on
every fetch so a stale hard-coded week/date cannot silently become the slate.
"""

from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class SportSource:
    key: str
    label: str
    league: str
    schedule_url: str
    schedule_format: str
    draftkings_url: str
    prop_url: str
    official_host: str


SOURCES: Tuple[SportSource, ...] = (
    SportSource(
        key="nba",
        label="NBA",
        league="National Basketball Association",
        schedule_url="https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json",
        schedule_format="nba_json",
        draftkings_url="https://sportsbook.draftkings.com/leagues/basketball/nba",
        prop_url="https://sportsbook.draftkings.com/leagues/basketball/nba?category=games&subcategory=player-props",
        official_host="cdn.nba.com",
    ),
    SportSource(
        key="nfl",
        label="NFL",
        league="National Football League",
        schedule_url="https://www.nfl.com/schedules/",
        schedule_format="nfl_html",
        draftkings_url="https://sportsbook.draftkings.com/leagues/football/nfl",
        prop_url="https://sportsbook.draftkings.com/leagues/football/nfl?category=games&subcategory=player-props",
        official_host="www.nfl.com",
    ),
    SportSource(
        key="ncaa_football",
        label="NCAA football (FBS)",
        league="NCAA Division I FBS football",
        schedule_url="https://www.ncaa.com/scoreboard/football/fbs",
        schedule_format="ncaa_html",
        draftkings_url="https://sportsbook.draftkings.com/leagues/football/ncaaf",
        prop_url="https://sportsbook.draftkings.com/leagues/football/ncaaf?category=games&subcategory=passing",
        official_host="www.ncaa.com",
    ),
    SportSource(
        key="ncaa_mens_basketball",
        label="NCAA men’s basketball (D-I)",
        league="NCAA Division I men’s basketball",
        schedule_url="https://www.ncaa.com/scoreboard/basketball-men/d1",
        schedule_format="ncaa_html",
        draftkings_url="https://sportsbook.draftkings.com/leagues/basketball/ncaab",
        prop_url="https://sportsbook.draftkings.com/leagues/basketball/ncaab?category=games&subcategory=player-props",
        official_host="www.ncaa.com",
    ),
    SportSource(
        key="ncaa_womens_basketball",
        label="NCAA women’s basketball (D-I)",
        league="NCAA Division I women’s basketball",
        schedule_url="https://www.ncaa.com/scoreboard/basketball-women/d1",
        schedule_format="ncaa_html",
        draftkings_url="https://sportsbook.draftkings.com/leagues/basketball/wncaab",
        prop_url="https://sportsbook.draftkings.com/leagues/basketball/wncaab?category=games&subcategory=player-props",
        official_host="www.ncaa.com",
    ),
)

SOURCE_BY_KEY = {source.key: source for source in SOURCES}
SPORT_KEYS = tuple(SOURCE_BY_KEY)

ALLOWED_HOSTS = frozenset(
    {
        "cdn.nba.com",
        "www.nba.com",
        "official.nba.com",
        "ak-static.cms.nba.com",
        "www.nfl.com",
        "www.ncaa.com",
        "data.ncaa.com",
        "sportsbook.draftkings.com",
    }
)

OFFICIAL_REVIEW_LINKS = {
    "nba_schedule": "https://www.nba.com/schedule",
    "nba_injuries": "https://official.nba.com/nba-injury-report/",
    "nfl_schedule": "https://www.nfl.com/schedules/",
    "ncaa_football_scoreboard": "https://www.ncaa.com/scoreboard/football/fbs",
    "ncaa_mens_scoreboard": "https://www.ncaa.com/scoreboard/basketball-men/d1",
    "ncaa_womens_scoreboard": "https://www.ncaa.com/scoreboard/basketball-women/d1",
    "draftkings_robots": "https://sportsbook.draftkings.com/robots.txt",
    "github_actions_secrets": "https://docs.github.com/en/actions/security-guides/using-secrets-in-github-actions",
}
