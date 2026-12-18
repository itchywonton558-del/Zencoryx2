"""Verified Kalshi series registry for the multi-sport time-price lab.

Every entry states HOW it was verified. A series is VERIFIED only when a
committed snapshot in this repo contains live markets for it with a source
URL. Anything else is UNVERIFIED and must not be traded or published as
live. Never invent a ticker: if it is not in a snapshot, it is not here as
VERIFIED.

Verification evidence (committed, reproducible):
  * KXNBAGAME / KXNBATOTAL / KXNBASPREAD / KXNBAPTS — data/origination/board.json
    (1019 live demo quotes, retrieved 2026-12-17T03:21Z, source
    https://external-api.demo.kalshi.co/trade-api/v2/markets) and
    desk/data/markets.json (281 open NBA contracts, 2026-12-18T23:41Z).
  * KXNFLGAME — mentioned in evidence/ (2 events sampled 2026-12-16) but
    ABSENT from data/kalshi/latest_snapshot.json open events (4000 events
    scanned 2026-12-18) and from desk/data/markets.json. Status: UNVERIFIED
    for live trading until a fresh fetch returns open markets.
  * NCAAF / NCAAB game series — NOT FOUND in any committed snapshot.
    data/kalshi/events.json (4000 events) contains only KXNCAAFCOACHLEAVE,
    KXNCAAFTFUT, KXNCAAMBCOACHLEAVE, KXNCAAWBCONFSTREAK (coach/futures, not
    game markets). Status: UNVERIFIED — framework is ready, markets are not
    confirmed to exist on Kalshi demo.

Sources:
  https://docs.kalshi.com/api-reference/market/get-markets
  https://external-api.demo.kalshi.co/trade-api/v2/markets
"""
from __future__ import annotations

SERIES_REGISTRY = [
    {
        "series": "KXNBAGAME",
        "sport": "NBA",
        "kind": "moneyline",
        "status": "VERIFIED",
        "evidence": "data/origination/board.json (NBA/* topics) + desk/data/markets.json",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=open",
        "notes": "Two markets per game (one per team). Settlement: official NBA final.",
    },
    {
        "series": "KXNBATOTAL",
        "sport": "NBA",
        "kind": "total",
        "status": "VERIFIED",
        "evidence": "data/origination/board.json: 435 markets under KXNBATOTAL",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBATOTAL&status=open",
        "notes": "Over/under strikes per game. Settlement: official box-score total vs strike.",
    },
    {
        "series": "KXNBASPREAD",
        "sport": "NBA",
        "kind": "spread",
        "status": "VERIFIED",
        "evidence": "data/origination/board.json: 250 markets under KXNBASPREAD",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBASPREAD&status=open",
        "notes": "Spread strikes per game. Settlement: official final margin vs strike.",
    },
    {
        "series": "KXNBAPTS",
        "sport": "NBA",
        "kind": "player_points_prop",
        "status": "VERIFIED",
        "evidence": "data/origination/board.json: 250 markets under KXNBAPTS (e.g. KXNBAPTS-26DEC16GSWIND-INDPSIAKAM43-15)",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAPTS&status=open",
        "notes": "Player points-over strikes. Settlement: official box-score PTS vs strike. This is the Kalshi-native prop surface for the 9/10 screener.",
    },
    {
        "series": "KXNFLGAME",
        "sport": "NFL",
        "kind": "moneyline",
        "status": "UNVERIFIED",
        "evidence": "evidence/ sampled 2 events 2026-12-16; ABSENT from data/kalshi/latest_snapshot.json (4000 events) and desk/data/markets.json open markets",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNFLGAME&status=open",
        "notes": "Do NOT trade until a fresh fetch returns open markets. Framework ready; live confirmation pending.",
    },
    {
        "series": "KXNFLTOTAL",
        "sport": "NFL",
        "kind": "total",
        "status": "UNVERIFIED",
        "evidence": "No committed snapshot contains KXNFLTOTAL markets",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNFLTOTAL&status=open",
        "notes": "Ticker shape UNVERIFIED. Do not assume it exists.",
    },
    {
        "series": "KXNFLSPREAD",
        "sport": "NFL",
        "kind": "spread",
        "status": "UNVERIFIED",
        "evidence": "No committed snapshot contains KXNFLSPREAD markets",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNFLSPREAD&status=open",
        "notes": "Ticker shape UNVERIFIED. Do not assume it exists.",
    },
    {
        "series": "KXNCAAF",
        "sport": "NCAAF (men's college football)",
        "kind": "moneyline",
        "status": "UNVERIFIED",
        "evidence": "data/kalshi/events.json contains only KXNCAAFCOACHLEAVE / KXNCAAFTFUT (coach/futures), no game markets",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNCAAF&status=open",
        "notes": "No game-market series confirmed. Women's NCAAF does not exist as a varsity sport; any 'women's college football' request is flagged UNVERIFIED in review.",
    },
    {
        "series": "KXNCAAB",
        "sport": "NCAAB (men's college basketball)",
        "kind": "moneyline",
        "status": "UNVERIFIED",
        "evidence": "data/kalshi/events.json contains only KXNCAAMBCOACHLEAVE (coach), no game markets",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNCAAB&status=open",
        "notes": "No game-market series confirmed on Kalshi demo. Framework ready; live confirmation pending.",
    },
    {
        "series": "KXNCAAW",
        "sport": "NCAAW (women's college basketball)",
        "kind": "moneyline",
        "status": "UNVERIFIED",
        "evidence": "data/kalshi/events.json contains only KXNCAAWBCONFSTREAK (streak futures), no game markets",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNCAAW&status=open",
        "notes": "No game-market series confirmed on Kalshi demo. Framework ready; live confirmation pending.",
    },
]

# Sports the user asked for, mapped to registry status. Women's college
# football is not a varsity NCAA sport — flagged, never silently dropped.
REQUESTED_SPORTS = [
    {"sport": "NBA", "series": ["KXNBAGAME", "KXNBATOTAL", "KXNBASPREAD", "KXNBAPTS"], "status": "VERIFIED"},
    {"sport": "NFL", "series": ["KXNFLGAME", "KXNFLTOTAL", "KXNFLSPREAD"], "status": "UNVERIFIED"},
    {"sport": "NCAAF men's", "series": ["KXNCAAF"], "status": "UNVERIFIED"},
    {"sport": "NCAAF women's", "series": [], "status": "NOT_A_VARSITY_SPORT"},
    {"sport": "NCAAB men's", "series": ["KXNCAAB"], "status": "UNVERIFIED"},
    {"sport": "NCAAW women's", "series": ["KXNCAAW"], "status": "UNVERIFIED"},
]


def verified_series() -> list[str]:
    return [r["series"] for r in SERIES_REGISTRY if r["status"] == "VERIFIED"]


def registry_rows() -> list[dict]:
    return [dict(r) for r in SERIES_REGISTRY]
