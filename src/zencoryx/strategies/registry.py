"""Strategy registry with tamper-evident pre-registration.

BEFORE its first bet, every strategy freezes a preregistration file:
signal, thresholds, universe, and the exact settlement rule. The file's
SHA-256 is recorded; any later edit changes the hash and is detectable.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Any, Callable

from ..config import DATA_DIR

PREREG_DIR = DATA_DIR / "prereg"


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      default=str)


def sha256_of_obj(obj: Any) -> str:
    return hashlib.sha256(_canonical(obj).encode()).hexdigest()


@dataclass
class StrategySpec:
    id: str
    name: str
    signal: str                 # plain-language signal definition
    thresholds: dict            # exact numeric thresholds
    universe: dict              # which markets/games qualify
    settlement_rule: str        # exact settlement rule
    legs: int = 1               # 1 = single bet, 2 = parlay/prop combo
    category: str = "single_bet"
    created_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Signal:
    strategy_id: str
    ticker: str
    side: str                   # "yes" | "no"
    price: float                # expected entry price (0..1)
    size: int                   # contracts
    edge: float | None = None
    disagreement: float | None = None
    topic: str = ""
    game_id: str = ""
    teams: list[str] = field(default_factory=list)
    legs: list[dict] = field(default_factory=list)   # for parlays/combos
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def freeze(spec: StrategySpec, prereg_dir: Path | None = None) -> dict:
    """Write the preregistration file; returns hash record. Refuses to silently
    overwrite a different spec with the same id (tamper detection)."""
    d = prereg_dir or PREREG_DIR
    d.mkdir(parents=True, exist_ok=True)
    if not spec.created_at:
        spec.created_at = dt.datetime.now(dt.timezone.utc).isoformat()
    body = spec.to_dict()
    digest = sha256_of_obj(body)
    path = d / f"{spec.id}.json"
    if path.exists():
        existing = json.loads(path.read_text())
        # Timestamps are not content: compare specs with created_at stripped.
        old_body = {k: v for k, v in (existing.get("spec") or {}).items()
                    if k != "created_at"}
        new_body = {k: v for k, v in body.items() if k != "created_at"}
        if sha256_of_obj(old_body) != sha256_of_obj(new_body):
            raise RuntimeError(
                f"PREREG TAMPER: {path} exists with different content; "
                "specs are immutable after freeze")
        return existing
    rec = {"spec": body, "sha256": digest,
           "frozen_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    path.write_text(json.dumps(rec, indent=2) + "\n")
    return rec


def verify(spec_id: str, prereg_dir: Path | None = None) -> dict:
    d = prereg_dir or PREREG_DIR
    path = d / f"{spec_id}.json"
    if not path.exists():
        return {"ok": False, "error": "not frozen"}
    rec = json.loads(path.read_text())
    digest = sha256_of_obj(rec["spec"])
    return {"ok": digest == rec["sha256"], "sha256": rec["sha256"],
            "recomputed": digest, "frozen_at": rec.get("frozen_at")}


# ------------------------------------------------------------- built-ins
def default_specs() -> list[StrategySpec]:
    return [
        StrategySpec(
            id="value_side",
            name="Value side (estimator agreement required)",
            signal=("Buy YES when blend - market_yes >= edge_min; buy NO when "
                    "market_yes - blend >= edge_min; ONLY when estimator "
                    "disagreement <= max_disagreement (both estimators must "
                    "roughly agree, otherwise pass)."),
            thresholds={"edge_min": 0.06, "max_disagreement": 0.08,
                        "price_bounds": [0.05, 0.95]},
            universe={"series": "NBA", "kinds": ["moneyline", "spread", "total"],
                      "status": "active"},
            settlement_rule=("Standard Kalshi settlement: YES pays $1 if the "
                             "market's official outcome resolves YES else $0; "
                             "entry cost = price paid; pnl = (settlement - "
                             "price) * size - Kalshi fees at settlement."),
            category="single_bet",
        ),
        StrategySpec(
            id="fade_heavy_favorite",
            name="Fade heavy favorite (NO on >= 80c favorite with model "
                 "disagreement)",
            signal=("Buy NO when market_yes >= favorite_threshold AND "
                    "blend <= market_yes - favorite_edge. Requires estimator "
                    "disagreement <= max_disagreement."),
            thresholds={"favorite_threshold": 0.80, "favorite_edge": 0.05,
                        "max_disagreement": 0.08},
            universe={"series": "NBA", "kinds": ["moneyline"],
                      "status": "active"},
            settlement_rule=("Standard Kalshi settlement on the moneyline "
                             "market; NO pays $1 if home loses."),
            category="single_bet",
        ),
        StrategySpec(
            id="disagreement_scout",
            name="Disagreement scout (pass when estimators fight)",
            signal=("Take the value side only when disagreement is LOW "
                    "(<= 0.04) and edge >= 0.08; high disagreement = no "
                    "trade. This strategy exists to prove the disagreement "
                    "gate adds selectivity."),
            thresholds={"edge_min": 0.08, "max_disagreement": 0.04},
            universe={"series": "NBA", "kinds": ["moneyline"],
                      "status": "active"},
            settlement_rule=("Standard Kalshi settlement on the moneyline "
                             "market."),
            category="single_bet",
        ),
        StrategySpec(
            id="rho_aware_parlay",
            name="Rho-aware two-leg parlay",
            signal=("Pair two legs from the same topic; price the parlay with "
                    "the measured correlation rho (Gaussian copula) and buy "
                    "only when parlay_fair_price <= market_parlay_price - "
                    "parlay_edge_min. The naive product is always printed "
                    "next to the rho price."),
            thresholds={"parlay_edge_min": 0.05, "max_rho": 0.9,
                        "min_leg_edge": 0.02},
            universe={"series": "NBA", "legs": 2,
                      "pairing": "same event or same topic"},
            settlement_rule=("Kalshi settles each leg independently at its "
                             "official outcome; parlay pays only if BOTH legs "
                             "win (product payoff $1 if both settle YES on "
                             "bought-YES legs; mixed sides handled per leg). "
                             "Fees applied per leg at settlement."),
            category="parlay",
            legs=2,
        ),
        StrategySpec(
            id="injury_rotation_prop",
            name="Injury rotation player-prop combo",
            signal=("For a player-prop market: when the official injury report "
                    "lists the player OUT/DOUBTFUL and the minutes-"
                    "redistribution model projects the replacement to lose "
                    ">= prop_line worth of production, buy the UNDER side if "
                    "its price <= prop_threshold. Requires official injury "
                    "feed + player game logs."),
            thresholds={"prop_threshold": 0.55,
                        "min_projected_drop": 1.0,
                        "require_official_feed": True},
            universe={"series": "NBA", "kinds": ["player_prop"],
                      "requires": ["injury_report", "player_gamelog"]},
            settlement_rule=("Kalshi player-prop settlement from the official "
                             "boxscore stat line (stat >= line -> OVER). "
                             "Stats from NBA official boxscore only."),
            category="player_prop_combo",
            legs=1,
        ),
    ]


def freeze_all(prereg_dir: Path | None = None) -> list[dict]:
    return [freeze(s, prereg_dir) for s in default_specs()]
