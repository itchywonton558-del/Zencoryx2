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
        "series": "KXNFLGAME",
        "sport": "NFL",
        "kind": "moneyline",
        "status": "UNVERIFIED",
        "evidence": "Absent from committed dumps (data/kalshi/events.json, desk/data/markets.json); probed by engine/series_probe.py",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNFLGAME&status=open",
        "notes": "One market per team per game. Never traded until probe/snapshot shows open markets.",
    },
    {
        "series": "KXNFLTOTAL",
        "sport": "NFL",
        "kind": "total",
        "status": "UNVERIFIED",
        "evidence": "Absent from committed dumps; probed by engine/series_probe.py",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNFLTOTAL&status=open",
        "notes": "Over/under strike ladder per game.",
    },
    {
        "series": "KXNFLSPREAD",
        "sport": "NFL",
        "kind": "spread",
        "status": "UNVERIFIED",
        "evidence": "Absent from committed dumps; probed by engine/series_probe.py",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNFLSPREAD&status=open",
        "notes": "Handicap strike ladder per game.",
    },
    {
        "series": "KXNCAAFGAME",
        "sport": "NCAAF (men's college football)",
        "kind": "moneyline",
        "status": "UNVERIFIED",
        "evidence": "Absent from committed dumps; probed by engine/series_probe.py",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNCAAFGAME&status=open",
        "notes": "Ticker spelling itself was a hypothesis until the probe returned a status for it.",
    },
    {
        "series": "KXNCAAFTOTAL",
        "sport": "NCAAF (men's college football)",
        "kind": "total",
        "status": "UNVERIFIED",
        "evidence": "Absent from committed dumps; probed by engine/series_probe.py",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNCAAFTOTAL&status=open",
        "notes": "Over/under strike ladder per game.",
    },
    {
        "series": "KXNCAABGAME",
        "sport": "NCAAB (men's college basketball)",
        "kind": "moneyline",
        "status": "UNVERIFIED",
        "evidence": "Absent from committed dumps; probed by engine/series_probe.py",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNCAABGAME&status=open",
        "notes": "A 200 with zero open markets is recorded as EXISTS_NO_OPEN, never as verification.",
    },
    {
        "series": "KXNCAABTOTAL",
        "sport": "NCAAB (men's college basketball)",
        "kind": "total",
        "status": "UNVERIFIED",
        "evidence": "Absent from committed dumps; probed by engine/series_probe.py",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNCAABTOTAL&status=open",
        "notes": "Over/under strike ladder per game.",
    },
    {
        "series": "KXNCAAWGAME",
        "sport": "NCAAW (women's college basketball)",
        "kind": "moneyline",
        "status": "UNVERIFIED",
        "evidence": "Absent from committed dumps; probed by engine/series_probe.py",
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNCAAWGAME&status=open",
        "notes": "Women's college basketball; separate from NCAAW futures already in the demo dump.",
    },
]


# Sports the user asked for, mapped to the concrete series tickers under test.
# Women's college football is not a varsity NCAA sport — flagged, never
# silently dropped.
REQUESTED_SPORTS = [
    {"sport": "NBA", "series": ["KXNBAGAME", "KXNBATOTAL", "KXNBASPREAD", "KXNBAPTS"]},
    {"sport": "NFL", "series": ["KXNFLGAME", "KXNFLTOTAL", "KXNFLSPREAD"]},
    {"sport": "NCAAF men's", "series": ["KXNCAAFGAME", "KXNCAAFTOTAL"]},
    {"sport": "NCAAF women's", "series": [], "status": "NOT_A_VARSITY_SPORT"},
    {"sport": "NCAAB men's", "series": ["KXNCAABGAME", "KXNCAABTOTAL"]},
    {"sport": "NCAAW women's", "series": ["KXNCAAWGAME"]},
]

# Probe verdict -> registry status. Anything not listed keeps UNVERIFIED.
VERDICT_STATUS = {
    "EXISTS_OPEN": "VERIFIED",
    "EXISTS_NO_OPEN": "TICKER_CONFIRMED_NO_OPEN",
    "NOT_FOUND": "NOT_FOUND_ON_EXCHANGE",
}


def verified_series() -> list[str]:
    return [r["series"] for r in SERIES_REGISTRY if r["status"] == "VERIFIED"]


def registry_rows() -> list[dict]:
    return [dict(r) for r in SERIES_REGISTRY]


def apply_probe(rows: list[dict], probe: dict | None) -> list[dict]:
    """Overlay measured probe evidence onto registry rows (pure).

    Rules:
      * No probe, or a failed control, changes nothing — the registry stays at
        its committed truth. A broken probe must never upgrade a series.
      * EXISTS_OPEN -> VERIFIED, with the probe's retrieval time, market count
        and the exact URL it asked as the evidence string.
      * EXISTS_NO_OPEN / NOT_FOUND are recorded as their own statuses; they are
        facts, but they are not permission to trade.
    """
    out = [dict(r) for r in rows]
    if not probe or not probe.get("control_ok"):
        return out
    by_series = {}
    control = probe.get("control") or {}
    if control.get("series"):
        by_series[control["series"]] = control
    for row in probe.get("probes") or []:
        if row.get("series"):
            by_series[row["series"]] = row
    stamp = probe.get("generated_at") or "time unknown"
    for row in out:
        hit = by_series.get(row["series"])
        if not hit:
            continue
        verdict = hit.get("verdict")
        status = VERDICT_STATUS.get(verdict)
        if not status:
            continue
        n = hit.get("markets_returned")
        row["status"] = status
        row["evidence"] = (
            f"series_probe.py {stamp}: HTTP {hit.get('http_status')}, "
            f"{0 if n is None else n} open markets, verdict {verdict}"
        )
        row["source_url"] = hit.get("url") or row["source_url"]
        row["probe_verdict"] = verdict
        row["probe_at"] = stamp
    return out


def requested_sports(rows: list[dict]) -> list[dict]:
    """Per requested sport: its series, and the *weakest* status among them.

    The weakest-status rule is deliberate: a sport is only as verified as its
    least-verified series, so a verified moneyline can never make an
    unverified total market look tradeable.
    """
    by_series = {r["series"]: r for r in rows}
    order = ["UNVERIFIED", "UNREACHABLE", "NOT_FOUND_ON_EXCHANGE",
             "TICKER_CONFIRMED_NO_OPEN", "VERIFIED"]
    out = []
    for spec in REQUESTED_SPORTS:
        series = spec["series"]
        if not series:
            out.append({"sport": spec["sport"], "series": [], "status": spec.get("status", "UNVERIFIED")})
            continue
        statuses = [by_series.get(s, {}).get("status", "UNVERIFIED") for s in series]
        weakest = sorted(statuses, key=lambda s: order.index(s) if s in order else 0)[0]
        out.append({"sport": spec["sport"], "series": series, "status": weakest, "series_status": dict(zip(series, statuses))})
    return out
