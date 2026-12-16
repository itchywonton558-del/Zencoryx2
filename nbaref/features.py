"""Situational features from the official schedule: rest, back-to-back, 3-in-4, 4-in-6, travel.

Venue coordinates come from official government gazetteers, matched by the venue city/state
that the official NBA schedule prints for each game:
  * U.S. Census Bureau Gazetteer (places; county subdivisions for New York City boroughs)
  * Natural Resources Canada, Canadian Geographical Names Database (Toronto)
Coordinates are city internal points, not arena rooftops; legs are great-circle miles.
A venue that cannot be matched exactly gets blank coordinates and a flag; nothing is guessed.
"""
from __future__ import annotations

import csv
import io
import json
import math
import zipfile
from datetime import date

from .parse import COUNTS_FOR_FATIGUE

CENSUS_PLACES_URL = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_Gaz_place_national.zip"
CENSUS_COUSUB_URL = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_Gaz_cousubs_national.zip"
CENSUS_DOC_URL = "https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html"
NRCAN_URL = "https://geogratis.gc.ca/services/geoname/en/geonames.json?q={q}&concise=CITY"
NRCAN_DOC_URL = "https://natural-resources.canada.ca/earth-sciences/geography/download-geographical-names-data/9245"
PLACE_SUFFIXES = (" city", " city (balance)", " town", " village", " municipality", " CDP")
COUSUB_SUFFIXES = (" borough",)
CA_PROVINCE_CODES = {"ON": "35", "QC": "24", "BC": "59", "AB": "48", "MB": "46"}


def read_gazetteer(zip_bytes: bytes) -> dict:
    """Census Gazetteer zip -> {(USPS, NAME): row} using the file's own column names."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        name = next(n for n in z.namelist() if n.endswith(".txt"))
        text = z.read(name).decode("latin-1")
    reader = csv.reader(io.StringIO(text), delimiter="\t")
    header = [h.strip() for h in next(reader)]
    out = {}
    for row in reader:
        rec = {h: (v.strip() if isinstance(v, str) else v) for h, v in zip(header, row)}
        out[(rec.get("USPS"), rec.get("NAME"))] = rec
    return out


def match_us_city(city: str, state: str, places: dict, cousubs: dict) -> dict | None:
    for suf in PLACE_SUFFIXES:
        rec = places.get((state, f"{city}{suf}"))
        if rec:
            return {"name": rec["NAME"], "geoid": rec.get("GEOID"), "lat": float(rec["INTPTLAT"]),
                    "lon": float(rec["INTPTLONG"]), "source": "U.S. Census Bureau 2024 Gazetteer (places)",
                    "source_url": CENSUS_PLACES_URL}
    for suf in COUSUB_SUFFIXES:
        rec = cousubs.get((state, f"{city}{suf}"))
        if rec:
            return {"name": rec["NAME"], "geoid": rec.get("GEOID"), "lat": float(rec["INTPTLAT"]),
                    "lon": float(rec["INTPTLONG"]), "source": "U.S. Census Bureau 2024 Gazetteer (county subdivisions)",
                    "source_url": CENSUS_COUSUB_URL}
    return None


def match_ca_city(city: str, province: str, payload: dict) -> dict | None:
    """NRCan geonames JSON -> the single populated-place record named exactly `city` in `province`."""
    code = CA_PROVINCE_CODES.get(province)
    hits = []
    for it in (payload or {}).get("items", []):
        concise = (it.get("concise") or {}).get("code")
        prov = (it.get("province") or {}).get("code")
        official = (it.get("status") or {}).get("code") == "official"
        if it.get("name") == city and concise == "CITY" and official and (code is None or prov == code):
            hits.append(it)
    if len(hits) != 1:
        return None
    it = hits[0]
    return {"name": f"{it.get('name')} ({it.get('id')})", "geoid": it.get("id"), "lat": float(it["latitude"]),
            "lon": float(it["longitude"]), "source": "Natural Resources Canada — Canadian Geographical Names Database",
            "source_url": f"https://geogratis.gc.ca/services/geoname/en/geonames/{it.get('id')}"}


def haversine_miles(lat1, lon1, lat2, lon2) -> float:
    r = 3958.7613  # mean Earth radius, miles (IUGG)
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def venue_key(g: dict) -> tuple:
    return (g.get("arena_city"), g.get("arena_state"))


def team_sequences(games: list[dict]) -> dict:
    """team tricode -> chronologically ordered competitive games (preseason/All-Star excluded)."""
    seq = {}
    for g in games:
        if str(g["game_id"])[:3] not in COUNTS_FOR_FATIGUE or g.get("postponed") == "Y":
            continue
        for side in ("home", "away"):
            seq.setdefault(g[side], []).append(g)
    for t in seq:
        seq[t].sort(key=lambda g: (g.get("datetime_utc") or "", g["game_id"]))
    return seq


def rest_rows(games: list[dict], coords: dict) -> list[dict]:
    """One row per (game, team): rest days, B2B, 3-in-4, 4-in-6, travel miles since previous game."""
    rows = []
    for team, seq in team_sequences(games).items():
        dates = [date.fromisoformat(g["date_et"]) for g in seq]
        for i, g in enumerate(seq):
            d = dates[i]
            prev = seq[i - 1] if i else None
            rest = (d - dates[i - 1]).days - 1 if i else None
            in4 = sum(1 for x in dates[: i + 1] if 0 <= (d - x).days <= 3)
            in6 = sum(1 for x in dates[: i + 1] if 0 <= (d - x).days <= 5)
            miles = None
            if prev is not None:
                a, b = coords.get(venue_key(prev)), coords.get(venue_key(g))
                if venue_key(prev) == venue_key(g):
                    miles = 0.0
                elif a and b:
                    miles = round(haversine_miles(a["lat"], a["lon"], b["lat"], b["lon"]), 1)
            last7 = [x for j, x in enumerate(seq[: i + 1]) if (d - dates[j]).days <= 6]
            rows.append({
                "game_id": g["game_id"], "date_et": g["date_et"], "team": team,
                "opponent": g["away"] if g["home"] == team else g["home"],
                "venue": "neutral" if g.get("is_neutral") else ("home" if g["home"] == team else "away"),
                "arena_city": g.get("arena_city"), "arena_state": g.get("arena_state"), "status": g.get("status"),
                "rest_days": rest, "back_to_back": (rest == 0) if rest is not None else None,
                "games_in_4_days": in4, "three_in_four": in4 >= 3, "games_in_6_days": in6, "four_in_six": in6 >= 4,
                "prev_game_id": prev["game_id"] if prev else None,
                "prev_city": prev.get("arena_city") if prev else None,
                "travel_miles": miles, "games_last_7_days": len(last7),
            })
    rows.sort(key=lambda r: (r["date_et"], r["game_id"], r["team"]))
    return rows


def coords_table(games: list[dict], places: dict | None, cousubs: dict | None, ca_payloads: dict) -> tuple[dict, list]:
    """Unique venue cities in the schedule -> sourced coordinates; unmatched venues are flagged."""
    coords, flags = {}, []
    for key in sorted({venue_key(g) for g in games if g.get("arena_city")}, key=lambda k: (k[1] or "", k[0] or "")):
        city, st = key
        rec = None
        if st in CA_PROVINCE_CODES:
            rec = match_ca_city(city, st, ca_payloads.get(city) or {})
        elif places is not None:
            rec = match_us_city(city, st, places, cousubs or {})
        if rec:
            coords[key] = rec
        else:
            flags.append({"area": "venue coordinates", "item": f"{city}, {st}",
                          "issue": "no exact official gazetteer match; coordinates left blank and travel legs to/from this venue are blank",
                          "source_url": CENSUS_DOC_URL if st not in CA_PROVINCE_CODES else NRCAN_DOC_URL})
    return coords, flags


def dump_coords(coords: dict) -> list[dict]:
    return [{"arena_city": k[0], "arena_state": k[1], **v} for k, v in coords.items()]


def load_coords(rows: list[dict]) -> dict:
    return {(r["arena_city"], r["arena_state"]): r for r in rows}


if __name__ == "__main__":  # tiny manual check
    print(json.dumps({"bos_to_lal_miles": round(haversine_miles(42.3601, -71.0589, 34.0522, -118.2437), 1)}))
