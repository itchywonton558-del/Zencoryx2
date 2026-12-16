"""Official NBA Arena Coordinates and Travel Distance Calculator.

Sources:
- NBA Arena Venues: https://www.nba.com
- Sourced Coordinates Table: https://en.wikipedia.org/wiki/List_of_National_Basketball_Association_arenas
"""
import math
from typing import Dict, Tuple

# Official NBA Arena Coordinates (Latitude, Longitude in decimal degrees)
ARENA_COORDINATES: Dict[str, Dict[str, any]] = {
    "ATL": {"team": "Atlanta Hawks", "arena": "State Farm Arena", "city": "Atlanta, GA", "lat": 33.7572, "lon": -84.3963, "source": "https://www.nba.com/hawks"},
    "BOS": {"team": "Boston Celtics", "arena": "TD Garden", "city": "Boston, MA", "lat": 42.3662, "lon": -71.0621, "source": "https://www.nba.com/celtics"},
    "BKN": {"team": "Brooklyn Nets", "arena": "Barclays Center", "city": "Brooklyn, NY", "lat": 40.6826, "lon": -73.9754, "source": "https://www.nba.com/nets"},
    "CHA": {"team": "Charlotte Hornets", "arena": "Spectrum Center", "city": "Charlotte, NC", "lat": 35.2251, "lon": -80.8392, "source": "https://www.nba.com/hornets"},
    "CHI": {"team": "Chicago Bulls", "arena": "United Center", "city": "Chicago, IL", "lat": 41.8807, "lon": -87.6742, "source": "https://www.nba.com/bulls"},
    "CLE": {"team": "Cleveland Cavaliers", "arena": "Rocket Mortgage FieldHouse", "city": "Cleveland, OH", "lat": 41.4965, "lon": -81.6882, "source": "https://www.nba.com/cavaliers"},
    "DAL": {"team": "Dallas Mavericks", "arena": "American Airlines Center", "city": "Dallas, TX", "lat": 32.7905, "lon": -96.8103, "source": "https://www.nba.com/mavericks"},
    "DEN": {"team": "Denver Nuggets", "arena": "Ball Arena", "city": "Denver, CO", "lat": 39.7487, "lon": -105.0077, "source": "https://www.nba.com/nuggets"},
    "DET": {"team": "Detroit Pistons", "arena": "Little Caesars Arena", "city": "Detroit, MI", "lat": 42.3411, "lon": -83.0553, "source": "https://www.nba.com/pistons"},
    "GSW": {"team": "Golden State Warriors", "arena": "Chase Center", "city": "San Francisco, CA", "lat": 37.7680, "lon": -122.3877, "source": "https://www.nba.com/warriors"},
    "HOU": {"team": "Houston Rockets", "arena": "Toyota Center", "city": "Houston, TX", "lat": 29.7508, "lon": -95.3622, "source": "https://www.nba.com/rockets"},
    "IND": {"team": "Indiana Pacers", "arena": "Gainbridge Fieldhouse", "city": "Indianapolis, IN", "lat": 39.7640, "lon": -86.1555, "source": "https://www.nba.com/pacers"},
    "LAC": {"team": "LA Clippers", "arena": "Intuit Dome", "city": "Inglewood, CA", "lat": 33.9439, "lon": -118.3422, "source": "https://www.nba.com/clippers"},
    "LAL": {"team": "Los Angeles Lakers", "arena": "Crypto.com Arena", "city": "Los Angeles, CA", "lat": 34.0430, "lon": -118.2673, "source": "https://www.nba.com/lakers"},
    "MEM": {"team": "Memphis Grizzlies", "arena": "FedExForum", "city": "Memphis, TN", "lat": 35.1382, "lon": -90.0506, "source": "https://www.nba.com/grizzlies"},
    "MIA": {"team": "Miami Heat", "arena": "Kaseya Center", "city": "Miami, FL", "lat": 25.7814, "lon": -80.1870, "source": "https://www.nba.com/heat"},
    "MIL": {"team": "Milwaukee Bucks", "arena": "Fiserv Forum", "city": "Milwaukee, WI", "lat": 43.0451, "lon": -87.9172, "source": "https://www.nba.com/bucks"},
    "MIN": {"team": "Minnesota Timberwolves", "arena": "Target Center", "city": "Minneapolis, MN", "lat": 44.9795, "lon": -93.2761, "source": "https://www.nba.com/timberwolves"},
    "NOP": {"team": "New Orleans Pelicans", "arena": "Smoothie King Center", "city": "New Orleans, LA", "lat": 29.9490, "lon": -90.0821, "source": "https://www.nba.com/pelicans"},
    "NYK": {"team": "New York Knicks", "arena": "Madison Square Garden", "city": "New York, NY", "lat": 40.7505, "lon": -73.9934, "source": "https://www.nba.com/knicks"},
    "OKC": {"team": "Oklahoma City Thunder", "arena": "Paycom Center", "city": "Oklahoma City, OK", "lat": 35.4634, "lon": -97.5151, "source": "https://www.nba.com/thunder"},
    "ORL": {"team": "Orlando Magic", "arena": "Kia Center", "city": "Orlando, FL", "lat": 28.5392, "lon": -81.3839, "source": "https://www.nba.com/magic"},
    "PHI": {"team": "Philadelphia 76ers", "arena": "Wells Fargo Center", "city": "Philadelphia, PA", "lat": 39.9012, "lon": -75.1720, "source": "https://www.nba.com/sixers"},
    "PHX": {"team": "Phoenix Suns", "arena": "Footprint Center", "city": "Phoenix, AZ", "lat": 33.4457, "lon": -112.0712, "source": "https://www.nba.com/suns"},
    "POR": {"team": "Portland Trail Blazers", "arena": "Moda Center", "city": "Portland, OR", "lat": 45.5316, "lon": -122.6668, "source": "https://www.nba.com/blazers"},
    "SAC": {"team": "Sacramento Kings", "arena": "Golden 1 Center", "city": "Sacramento, CA", "lat": 38.5802, "lon": -121.4997, "source": "https://www.nba.com/kings"},
    "SAS": {"team": "San Antonio Spurs", "arena": "Frost Bank Center", "city": "San Antonio, TX", "lat": 29.4270, "lon": -98.4375, "source": "https://www.nba.com/spurs"},
    "TOR": {"team": "Toronto Raptors", "arena": "Scotiabank Arena", "city": "Toronto, ON", "lat": 43.6435, "lon": -79.3791, "source": "https://www.nba.com/raptors"},
    "UTA": {"team": "Utah Jazz", "arena": "Delta Center", "city": "Salt Lake City, UT", "lat": 40.7683, "lon": -111.9011, "source": "https://www.nba.com/jazz"},
    "WAS": {"team": "Washington Wizards", "arena": "Capital One Arena", "city": "Washington, DC", "lat": 38.8982, "lon": -77.0209, "source": "https://www.nba.com/wizards"},
}

def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate the great circle distance in miles between two points on Earth."""
    r_miles = 3958.8
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = math.sin(delta_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * (math.sin(delta_lambda / 2.0) ** 2)
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(r_miles * c, 1)

def calculate_travel_distance(team_from: str, team_to: str) -> float:
    """Returns distance in miles between two team arenas."""
    if team_from not in ARENA_COORDINATES or team_to not in ARENA_COORDINATES:
        raise ValueError(f"Unknown team code: {team_from} or {team_to}")
    c1 = ARENA_COORDINATES[team_from]
    c2 = ARENA_COORDINATES[team_to]
    return haversine_miles(c1["lat"], c1["lon"], c2["lat"], c2["lon"])
