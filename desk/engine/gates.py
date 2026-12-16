"""Publication gates.

The site has two surfaces and they never mix:
  * **projection** — estimates with provenance; enabled when freshness + provenance pass.
  * **bet** — picks and paper orders; enabled only when *every* gate passes, including account
    reconciliation and verified settlement data.

A gate returns a dict so the dashboard can render it directly. Nothing here decides that a strategy
is profitable; it only decides whether the system is allowed to publish a number.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from .config import (MAX_INJURY_AGE_H, MAX_MARKET_SNAPSHOT_AGE_S, MAX_SCHEDULE_AGE_H,
                     MAX_SCOREBOARD_AGE_S, MIN_BETS_FOR_PROMOTION, MIN_GAMES_FOR_BACKTEST,
                     MIN_GAMES_FOR_RATING)
from .util import age_seconds


@dataclass
class Gate:
    id: str
    label: str
    passed: bool
    detail: str
    sources: list[str] = field(default_factory=list)
    blocks: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "id": self.id, "label": self.label, "passed": self.passed, "detail": self.detail,
            "sources": self.sources, "blocks": self.blocks,
        }


def provenance_gate(meta: dict | None, *, label: str, blocks: Iterable[str]) -> Gate:
    """A record is usable only if we can point at where it came from and when."""
    if not meta:
        return Gate(f"provenance:{label}", f"Provenance: {label}", False,
                    "no source metadata recorded", [], list(blocks))
    problems = []
    if not meta.get("url"):
        problems.append("missing source URL")
    if not meta.get("retrieved_at"):
        problems.append("missing retrieval timestamp")
    status = meta.get("http_status")
    if status is None or status == 0:
        problems.append("no HTTP status (network failure)")
    elif not (200 <= int(status) < 300):
        problems.append(f"HTTP {status}")
    if not meta.get("sha256"):
        problems.append("missing content hash")
    passed = not problems
    return Gate(f"provenance:{label}", f"Provenance: {label}", passed,
                "source URL, retrieval time and hash present" if passed else "; ".join(problems),
                [meta.get("url")] if meta.get("url") else [], [] if passed else list(blocks))


def freshness_gate(meta: dict | None, *, label: str, max_age_s: float,
                   blocks: Iterable[str]) -> Gate:
    age = age_seconds((meta or {}).get("retrieved_at"))
    if age is None:
        return Gate(f"freshness:{label}", f"Freshness: {label}", False,
                    "no retrieval timestamp", [], list(blocks))
    passed = age <= max_age_s
    return Gate(f"freshness:{label}", f"Freshness: {label}", passed,
                f"age {age/60:.1f} min (limit {max_age_s/60:.0f} min)",
                [(meta or {}).get("url") or ""], [] if passed else list(blocks))


def sample_gate(n: int, minimum: int, *, label: str, blocks: Iterable[str]) -> Gate:
    passed = n >= minimum
    return Gate(f"sample:{label}", f"Sample size: {label}", passed,
                f"n={n} (minimum {minimum})", [], [] if passed else list(blocks))


def credentials_gate(has_key_id: bool, has_key: bool, *, blocks: Iterable[str]) -> Gate:
    passed = bool(has_key_id and has_key)
    return Gate("credentials:kalshi", "Kalshi demo credentials present", passed,
                "API key id and private key are available to the runner"
                if passed else
                "KALSHI_API_KEY_ID / KALSHI_PRIVATE_KEY are not configured for this runner",
                ["https://docs.kalshi.com/getting_started/api_keys"], [] if passed else list(blocks))


def reconciliation_gate(portfolio: dict | None, *, blocks: Iterable[str]) -> Gate:
    """The paper book must reconcile with the demo account before results are published."""
    if not portfolio:
        return Gate("reconciliation", "Demo account reconciliation", False,
                    "no account snapshot", [], list(blocks))
    if portfolio.get("status") != "ok":
        return Gate("reconciliation", "Demo account reconciliation", False,
                    portfolio.get("reason", "account snapshot unavailable"), [], list(blocks))
    drift = portfolio.get("cash_drift_cents")
    if drift is None:
        return Gate("reconciliation", "Demo account reconciliation", False,
                    "no demo-account snapshot: authenticated balance was never read on this runner",
                    [], list(blocks))
    passed = abs(drift) <= 1
    return Gate("reconciliation", "Demo account reconciliation", passed,
                "local paper cash equals demo balance" if passed else
                f"cash drift {drift} cents between local book and demo balance",
                [], [] if passed else list(blocks))


def settlement_gate(results: list[dict] | None, *, blocks: Iterable[str]) -> Gate:
    rows = results or []
    verified = [r for r in rows if r.get("verified")]
    passed = len(verified) > 0
    return Gate("settlement:official", "Verified official finals available", passed,
                f"{len(verified)} verified games, {len(rows) - len(verified)} unverified rows withheld",
                ["https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json"],
                [] if passed else list(blocks))


def stats_endpoint_gate(stats_meta: dict | None, *, blocks: Iterable[str]) -> Gate:
    """Team-stat endpoints are probed at runtime; a failure must block the bet surface."""
    if not stats_meta:
        return Gate("source:team-stats", "Team statistics reachable", False,
                    "no probe recorded", [], list(blocks))
    ok = bool(stats_meta.get("http_status") == 200 and not stats_meta.get("error"))
    return Gate("source:team-stats", "Team statistics reachable", ok,
                f"HTTP {stats_meta.get('http_status')} for {stats_meta.get('url','')[:90]}"
                if ok else
                f"{stats_meta.get('error') or 'unavailable'} (endpoint shape unverified)",
                [stats_meta.get("url", "")], [] if ok else list(blocks))


def evaluate_surfaces(gates: list[Gate]) -> dict:
    """Map gate results onto the two publication surfaces."""
    projection_blockers = [g for g in gates if not g.passed and
                           ("provenance" in g.id or "freshness" in g.id)]
    bet_blockers = [g for g in gates if not g.passed]
    return {
        "projection": {
            "enabled": not projection_blockers,
            "blocked_by": [g.id for g in projection_blockers],
            "rule": "estimates with provenance; no orders, no picks",
        },
        "bet": {
            "enabled": not bet_blockers,
            "blocked_by": [g.id for g in bet_blockers],
            "rule": "every gate must pass before a pick or paper order is published",
        },
        "trading_mode": "paper (Kalshi demo)" if not bet_blockers else "disabled",
    }


def default_gate_bundle(*, market_meta: dict | None, scoreboard_meta: dict | None,
                        schedule_meta: dict | None, injury_meta: dict | None,
                        stats_meta: dict | None, results: list[dict] | None,
                        portfolio: dict | None, has_key_id: bool, has_key: bool,
                        ratings_n: int, bets_n: int) -> dict:
    gates = [
        provenance_gate(market_meta, label="kalshi markets", blocks=["bet", "projection"]),
        freshness_gate(market_meta, label="kalshi markets",
                       max_age_s=MAX_MARKET_SNAPSHOT_AGE_S, blocks=["bet"]),
        provenance_gate(scoreboard_meta, label="nba scoreboard", blocks=["bet", "projection"]),
        freshness_gate(scoreboard_meta, label="nba scoreboard",
                       max_age_s=MAX_SCOREBOARD_AGE_S, blocks=["bet"]),
        provenance_gate(schedule_meta, label="nba schedule", blocks=["bet", "projection"]),
        freshness_gate(schedule_meta, label="nba schedule",
                       max_age_s=MAX_SCHEDULE_AGE_H * 3600, blocks=["bet"]),
        provenance_gate(injury_meta, label="nba injury report", blocks=["bet"]),
        freshness_gate(injury_meta, label="nba injury report",
                       max_age_s=MAX_INJURY_AGE_H * 3600, blocks=["bet"]),
        stats_endpoint_gate(stats_meta, blocks=["bet"]),
        credentials_gate(has_key_id, has_key, blocks=["bet"]),
        reconciliation_gate(portfolio, blocks=["bet"]),
        settlement_gate(results, blocks=["bet"]),
        sample_gate(ratings_n, MIN_GAMES_FOR_BACKTEST, label="team ratings",
                    blocks=["bet", "projection"]),
        sample_gate(bets_n, MIN_BETS_FOR_PROMOTION, label="resolved picks",
                    blocks=["bet"]),
    ]
    return {
        "gates": [g.as_dict() for g in gates],
        "surfaces": evaluate_surfaces(gates),
        "passed": sum(1 for g in gates if g.passed),
        "total": len(gates),
        "thresholds": {
            "min_games_for_rating": MIN_GAMES_FOR_RATING,
            "min_games_for_backtest": MIN_GAMES_FOR_BACKTEST,
            "min_bets_for_promotion": MIN_BETS_FOR_PROMOTION,
        },
    }
