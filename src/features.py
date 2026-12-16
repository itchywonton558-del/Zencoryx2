"""Schedule features: rest, back-to-back, 3-in-4, travel distance.

Rest features derive ONLY from the official schedule. Travel uses the arena
coordinate table below (APPROXIMATE venue coordinates for feature engineering;
they must be re-verified against official venue pages before any travel value
is published as a betting input — see Flagged for Review F-11).
"""
from __future__ import annotations
import math
from datetime import date

# Approximate arena coordinates (lat, lon). Source for verification:
# official team/arena pages linked from https://www.nba.com/teams
ARENAS = {
 "ATL": ("State Farm Arena", 33.7573, -84.3964), "BOS": ("TD Garden", 42.3662, -71.0621),
 "BKN": ("Barclays Center", 40.6826, -73.9754), "CHA": ("Spectrum Center", 35.2251, -80.8415),
 "CHI": ("United Center", 41.8807, -87.6742), "CLE": ("Rocket Arena", 41.4965, -81.6882),
 "DAL": ("American Airlines Center", 32.7905, -96.8103), "DEN": ("Ball Arena", 39.7487, -105.0077),
 "DET": ("Little Caesars Arena", 42.3410, -83.0553), "GSW": ("Chase Center", 37.7680, -122.3877),
 "HOU": ("Toyota Center", 29.7508, -95.3621), "IND": ("Gainbridge Fieldhouse", 39.7639, -86.1555),
 "LAC": ("Intuit Dome", 33.9457, -118.3423), "LAL": ("Crypto.com Arena", 34.0430, -118.2673),
 "MEM": ("FedExForum", 35.1386, -90.0506), "MIA": ("Kaseya Center", 25.7814, -80.1870),
 "MIL": ("Fiserv Forum", 43.0451, -87.9174), "MIN": ("Target Center", 44.9795, -93.2760),
 "NOP": ("Smoothie King Center", 29.9490, -90.0821), "NYK": ("Madison Square Garden", 40.7505, -73.9934),
 "OKC": ("Paycom Center", 35.4636, -97.5151), "ORL": ("Kia Center", 28.5392, -81.3839),
 "PHI": ("Xfinity Mobile Arena", 39.9012, -75.1720), "PHX": ("Mortgage Matchup Center", 33.4457, -112.0712),
 "POR": ("Moda Center", 45.5316, -122.6668), "SAC": ("Golden 1 Center", 38.5802, -121.4997),
 "SAS": ("Frost Bank Center", 29.4269, -98.4386), "TOR": ("Scotiabank Arena", 43.6435, -79.3791),
 "UTA": ("Delta Center", 40.7683, -111.9011), "WAS": ("Capital One Arena", 38.8981, -77.0209),
}

def haversine_miles(lat1, lon1, lat2, lon2):
    R = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2-lat1); dl = math.radians(lon2-lon1)
    a = math.sin(dphi/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*R*math.asin(math.sqrt(a))

def _d(s):
    return date.fromisoformat(str(s)[:10])

def rest_features(games, team, on_date):
    """games: paired rows {date, home, away}. Returns rest days, flags, travel miles
    since last game (0 if last game was at home / no prior game)."""
    on = _d(on_date)
    team_games = sorted([g for g in games if team in (g["home"], g["away"]) and _d(g["date"]) < on],
                        key=lambda g: g["date"])
    if not team_games:
        return {"team": team, "rest_days": None, "back_to_back": None,
                "games_last_4_days": 0, "three_in_four": False, "travel_miles_since_last": 0.0,
                "last_game_date": None, "last_opponent": None}
    last = team_games[-1]
    rest = (on - _d(last["date"])).days - 1  # full days off between games
    last4 = sum(1 for g in team_games if 0 <= (on - _d(g["date"])).days <= 3)
    cur_away = None  # venue of current game unknown here; travel computed by caller if desired
    return {"team": team, "rest_days": rest, "back_to_back": rest == 0,
            "games_last_4_days": last4, "three_in_four": (last4 + 1) >= 3 and rest <= 1,
            "travel_miles_since_last": 0.0, "last_game_date": last["date"],
            "last_opponent": last["away"] if last["home"] == team else last["home"],
            "last_venue_home": last["home"] == team}

def travel_miles(from_abbr, to_abbr):
    if from_abbr not in ARENAS or to_abbr not in ARENAS or from_abbr == to_abbr: return 0.0
    _, la1, lo1 = ARENAS[from_abbr]; _, la2, lo2 = ARENAS[to_abbr]
    return round(haversine_miles(la1, lo1, la2, lo2), 1)
