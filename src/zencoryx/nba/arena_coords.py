"""Sourced arena-coordinate table for travel-distance features.

Policy: coordinates are left BLANK until they can be confirmed against an
official/published source. The travel feature is disabled automatically while
coordinates are blank, and the table is published on the Flagged for Review
page. Never infer or fill in a coordinate.
"""
from __future__ import annotations

# team tricode -> {arena, source page, lat, lon, verified}
# lat/lon blank (None) until verified against a cited source.
_ARENA_PAGES = {
    "ATL": ("State Farm Arena", "https://www.nba.com/hawks/arena-guide"),
    "BOS": ("TD Garden", "https://www.nba.com/celtics/arena-guide"),
    "BKN": ("Barclays Center", "https://www.nba.com/nets/arena-guide"),
    "CHA": ("Spectrum Center", "https://www.nba.com/hornets/arena-guide"),
    "CHI": ("United Center", "https://www.nba.com/bulls/arena-guide"),
    "CLE": ("Rocket Mortgage FieldHouse", "https://www.nba.com/cavaliers/arena-guide"),
    "DAL": ("American Airlines Center", "https://www.nba.com/mavericks/arena-guide"),
    "DEN": ("Ball Arena", "https://www.nba.com/nuggets/arena-guide"),
    "DET": ("Little Caesars Arena", "https://www.nba.com/pistons/arena-guide"),
    "GSW": ("Chase Center", "https://www.nba.com/warriors/arena-guide"),
    "HOU": ("Toyota Center", "https://www.nba.com/rockets/arena-guide"),
    "IND": ("Gainbridge Fieldhouse", "https://www.nba.com/pacers/arena-guide"),
    "LAC": ("Intuit Dome", "https://www.nba.com/clippers/arena-guide"),
    "LAL": ("Crypto.com Arena", "https://www.nba.com/lakers/arena-guide"),
    "MEM": ("FedExForum", "https://www.nba.com/grizzlies/arena-guide"),
    "MIA": ("Kaseya Center", "https://www.nba.com/heat/arena-guide"),
    "MIL": ("Fiserv Forum", "https://www.nba.com/bucks/arena-guide"),
    "MIN": ("Target Center", "https://www.nba.com/timberwolves/arena-guide"),
    "NOP": ("Smoothie King Center", "https://www.nba.com/pelicans/arena-guide"),
    "NYK": ("Madison Square Garden", "https://www.nba.com/knicks/arena-guide"),
    "OKC": ("Paycom Center", "https://www.nba.com/thunder/arena-guide"),
    "ORL": ("Kia Center", "https://www.nba.com/magic/arena-guide"),
    "PHI": ("Wells Fargo Center", "https://www.nba.com/sixers/arena-guide"),
    "PHX": ("Footprint Center", "https://www.nba.com/suns/arena-guide"),
    "POR": ("Moda Center", "https://www.nba.com/blazers/arena-guide"),
    "SAC": ("Golden 1 Center", "https://www.nba.com/kings/arena-guide"),
    "SAS": ("Frost Bank Center", "https://www.nba.com/spurs/arena-guide"),
    "TOR": ("Scotiabank Arena", "https://www.nba.com/raptors/arena-guide"),
    "UTA": ("Delta Center", "https://www.nba.com/jazz/arena-guide"),
    "WAS": ("Capital One Arena", "https://www.nba.com/wizards/arena-guide"),
}


def arena_table() -> list[dict]:
    """Rows for the site table. lat/lon None = blank + flagged (unverified)."""
    rows = []
    for team, (arena, source) in sorted(_ARENA_PAGES.items()):
        rows.append({
            "team": team,
            "arena": arena,
            "lat": None,   # BLANK until verified from an official source
            "lon": None,   # BLANK until verified from an official source
            "source": source,
            "verified": False,
            "flag": "UNVERIFIED — coordinates not yet confirmed; "
                    "travel-distance feature disabled",
        })
    return rows


def travel_available() -> bool:
    return all(r["lat"] is not None for r in arena_table())


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    from math import asin, cos, radians, sin, sqrt
    r = 6371.0
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * \
        sin(dlon / 2) ** 2
    return 2 * r * asin(sqrt(a))
