"""Provenance registry and freshness gates for every official data feed.

Rule enforced by the pipeline: NO rebuild / NO published picks unless every
required feed passes its freshness + provenance gate. Failures are recorded
with the official source URL so they can be reviewed manually.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import dataclass, asdict, field
from typing import Any

# Registry of official sources. Every table row rendered by the site links here.
SOURCES: dict[str, dict] = {
    "schedule": {
        "name": "NBA official schedule",
        "page": "https://www.nba.com/schedule",
        "json": "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json",
        "operator": "NBA",
    },
    "standings": {
        "name": "NBA official standings",
        "page": "https://www.nba.com/standings",
        "json": "https://stats.nba.com/stats/leaguestandingsv3",
        "operator": "NBA",
    },
    "team_stats_traditional": {
        "name": "NBA team stats — traditional",
        "page": "https://www.nba.com/stats/teams/traditional",
        "json": "https://stats.nba.com/stats/teamstats",
        "operator": "NBA",
    },
    "team_stats_opponent": {
        "name": "NBA team stats — opponent",
        "page": "https://www.nba.com/stats/teams/opponent",
        "json": "https://stats.nba.com/stats/leaguedashteamstats?MeasureType=Opponent",
        "operator": "NBA",
    },
    "team_stats_advanced": {
        "name": "NBA team stats — advanced",
        "page": "https://www.nba.com/stats/teams/advanced",
        "json": "https://stats.nba.com/stats/leaguedashteamstats?MeasureType=Advanced",
        "operator": "NBA",
    },
    "injury_report": {
        "name": "NBA official injury report",
        "page": "https://official.nba.com/nba-injury-report-2026-27-season/",
        "json": "https://cdn.nba.com/static/json/liveData/injury_report/injuryReport.json",
        "operator": "NBA",
    },
    "scoreboard": {
        "name": "NBA live scoreboard (final scores)",
        "page": "https://www.nba.com/games",
        "json": "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json",
        "operator": "NBA",
    },
    "boxscore": {
        "name": "NBA official boxscore (quarter scores)",
        "page": "https://www.nba.com/games",
        "json": "https://cdn.nba.com/static/json/liveData/boxscore/boxscore_{gameId}.json",
        "operator": "NBA",
    },
    "player_gamelog": {
        "name": "NBA player game log",
        "page": "https://www.nba.com/stats/player/gamelog",
        "json": "https://stats.nba.com/stats/playergamelog",
        "operator": "NBA",
    },
    "arena_coordinates": {
        "name": "NBA arena directory (for travel-distance table)",
        "page": "https://www.nba.com/arena-guide",
        "json": "",
        "operator": "NBA",
    },
    "kalshi_markets": {
        "name": "Kalshi REST Trade API — markets",
        "page": "https://trading-api.readme.io/reference/getmarkets",
        "json": "https://external-api.demo.kalshi.co/trade-api/v2/markets",
        "operator": "Kalshi",
    },
    "kalshi_orderbook": {
        "name": "Kalshi REST Trade API — order book",
        "page": "https://trading-api.readme.io/reference/getmarketorderbook",
        "json": "https://external-api.demo.kalshi.co/trade-api/v2/markets/{ticker}/orderbook",
        "operator": "Kalshi",
    },
    "kalshi_candlesticks": {
        "name": "Kalshi REST Trade API — candlesticks",
        "page": "https://trading-api.readme.io/reference/getmarketcandlesticks",
        "json": "https://external-api.demo.kalshi.co/trade-api/v2/markets/{ticker}/candlesticks",
        "operator": "Kalshi",
    },
    "kalshi_canvas": {
        "name": "Kalshi Pro Canvas (trending events)",
        "page": "https://pro.kalshi.com/canvas",
        "json": "",
        "operator": "Kalshi",
    },
    "kalshi_leaderboard": {
        "name": "Kalshi leaderboard",
        "page": "https://kalshi.com/leaderboard",
        "json": "",
        "operator": "Kalshi",
    },
    "kalshi_fees": {
        "name": "Kalshi fee schedule",
        "page": "https://kalshi.com/fees",
        "json": "",
        "operator": "Kalshi",
    },
}

# Freshness limits (hours) per feed. Anything older fails the gate.
FRESHNESS_LIMITS_H = {
    "schedule": 26,
    "standings": 12,
    "team_stats_traditional": 26,
    "team_stats_opponent": 26,
    "team_stats_advanced": 26,
    "injury_report": 18,
    "scoreboard": 6,
    "boxscore": 26,
    "player_gamelog": 26,
    "kalshi_markets": 1,
    "kalshi_orderbook": 0.25,
    "kalshi_candlesticks": 1,
}

# Feeds required before ANY picks may be published (the "rebuild gate").
REQUIRED_FOR_PICKS = [
    "schedule", "standings", "team_stats_traditional", "team_stats_opponent",
    "team_stats_advanced", "injury_report",
]


@dataclass
class ProvenanceRecord:
    feed: str
    source_name: str
    source_page: str
    source_json: str
    retrieved_at: str
    status: str  # "ok" | "failed" | "stale"
    http_status: int | None = None
    sha256: str | None = None
    age_hours: float | None = None
    freshness_limit_h: float | None = None
    passed: bool = False
    error: str | None = None
    notes: str = ""
    payload_keys: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def sha256_of(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str).encode()
    return hashlib.sha256(raw).hexdigest()


def make_record(feed: str, payload: Any | None, retrieved_at: dt.datetime,
                http_status: int | None = None, error: str | None = None,
                notes: str = "") -> ProvenanceRecord:
    src = SOURCES.get(feed, {"name": feed, "page": "", "json": ""})
    limit = FRESHNESS_LIMITS_H.get(feed)
    if payload is None:
        return ProvenanceRecord(
            feed=feed, source_name=src["name"], source_page=src["page"],
            source_json=src["json"], retrieved_at=retrieved_at.isoformat(),
            status="failed", http_status=http_status, freshness_limit_h=limit,
            passed=False, error=error or "no payload", notes=notes)
    age = None
    passed = False
    # Age is measured from payload-provided timestamp when available.
    ts = None
    if isinstance(payload, dict):
        for k in ("retrieved_at", "date", "timestamp", "last_updated"):
            v = payload.get(k)
            if isinstance(v, str) and v:
                try:
                    ts = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
                    break
                except ValueError:
                    continue
    if ts is not None:
        age = max(0.0, (retrieved_at - ts).total_seconds() / 3600.0)
        passed = limit is None or age <= limit
    else:
        # No timestamp in payload: freshness judged at retrieval time (age 0),
        # recorded as such so reviewers know provenance depth is shallow.
        age = 0.0
        passed = True
        notes = (notes + " | " if notes else "") + "payload has no embedded timestamp; age assumed 0 at retrieval"
    status = "ok" if passed else "stale"
    return ProvenanceRecord(
        feed=feed, source_name=src["name"], source_page=src["page"],
        source_json=src["json"], retrieved_at=retrieved_at.isoformat(),
        status=status, http_status=http_status,
        sha256=sha256_of(payload), age_hours=age, freshness_limit_h=limit,
        passed=passed, notes=notes,
        payload_keys=sorted(payload.keys())[:20] if isinstance(payload, dict) else [])


def evaluate_gates(records: list[ProvenanceRecord],
                   required: list[str] | None = None) -> dict:
    """Return gate report. `required` defaults to REQUIRED_FOR_PICKS."""
    required = required if required is not None else REQUIRED_FOR_PICKS
    by_feed = {r.feed: r for r in records}
    failures = []
    for feed in required:
        r = by_feed.get(feed)
        if r is None:
            failures.append({"feed": feed, "reason": "missing — never retrieved",
                             "source": SOURCES.get(feed, {}).get("page", "")})
        elif not r.passed:
            failures.append({"feed": feed, "reason": f"{r.status}: {r.error or ''} "
                             f"age={r.age_hours}h limit={r.freshness_limit_h}h",
                             "source": r.source_page})
    return {
        "passed": not failures,
        "required": required,
        "failures": failures,
        "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "records": [r.to_dict() for r in records],
    }


def save_manifest(report: dict, path) -> None:
    p = path if hasattr(path, "write_text") else __import__("pathlib").Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(report, indent=2, default=str) + "\n")
