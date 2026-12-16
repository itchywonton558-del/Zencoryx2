"""Strategy registry, pre-registration freezing, and signal generation.

Every strategy is frozen *before* its first simulated bet. The freeze file records the signal, the
thresholds, the universe, the decision time and the exact settlement rule, plus a code version. A
strategy whose freeze file does not match its current definition is blocked rather than silently
updated.

Strategy IDs are stable. Signals are pure functions of published data so a reviewer can recompute
them from the same inputs.
"""
from __future__ import annotations

import json
from typing import Iterable

from .config import (KELLY_CAP, MAX_SPREAD_CENTS, MAX_STAKE_CENTS, MIN_DEPTH_CONTRACTS, MIN_EDGE,
                     PREREG, STAKE_FRACTION)
from .fees import kelly_fraction, net_edge
from .util import now_iso, read_json, sha256_obj, write_json

CODE_VERSION = "2026.12.16-1"

SETTLEMENT_RULES = {
    "game_winner": ("Resolves YES if the named team wins the game as determined by the official NBA "
                    "final score (gameStatus==3). Postponed/cancelled games void the pick."),
    "total_points": ("Resolves YES if the combined official final score is strictly greater than the "
                     "listed threshold; pushes void."),
    "parlay": ("Resolves YES only if every leg resolves YES under its own official settlement rule; "
               "a void leg voids the parlay."),
}

STRATEGY_SPECS: list[dict] = [
    {
        "id": "S1-market-anchored-game",
        "name": "Market-anchored game winner",
        "hypothesis": ("A two-estimator projection blended with the executable price at a weight "
                       "measured by out-of-sample log-loss beats the price alone on held-out slates."),
        "signal": "blend(p_estimator_A, p_estimator_B, executable_implied) where blend weight is fitted on prior folds",
        "thresholds": {"min_edge": MIN_EDGE, "max_spread_cents": MAX_SPREAD_CENTS,
                       "min_depth_contracts": MIN_DEPTH_CONTRACTS},
        "universe": "KXNBAGAME markets on the rolling slate, moneyline legs only",
        "settlement_rule": SETTLEMENT_RULES["game_winner"],
        "decision_time": "T-60 minutes to tip, using only data retrieved before that time",
        "kind": "game_winner",
    },
    {
        "id": "S2-injury-minutes-shock",
        "name": "Injury minutes redistribution",
        "hypothesis": ("Explicit top-8 minute redistribution plus replacement efficiency forecasts "
                       "the game better than a model without availability features, after the "
                       "injury report is published."),
        "signal": "delta_points from Rotation.redistribute() applied to the pinned-HCA projection",
        "thresholds": {"min_abs_delta_points": 2.0, "min_edge": MIN_EDGE,
                       "requires": "verified injury rows"},
        "universe": "games whose injury report changed since the previous report",
        "settlement_rule": SETTLEMENT_RULES["game_winner"],
        "decision_time": "after the latest injury report, before tip",
        "kind": "injury",
    },
    {
        "id": "S3-rest-schedule-spot",
        "name": "Rest, back-to-back and 3-in-4",
        "hypothesis": ("Rest disadvantage computed from the official schedule predicts a margin "
                       "adjustment the market under-prices."),
        "signal": "rest_days, back_to_back, three_in_four computed from official schedule timestamps",
        "thresholds": {"rest_gap_days": 1, "min_edge": MIN_EDGE,
                       "travel": "requires a sourced arena-coordinate table (not loaded)"},
        "universe": "slate games where one side is on a back-to-back and the other is not",
        "settlement_rule": SETTLEMENT_RULES["game_winner"],
        "decision_time": "after the official schedule is refreshed, before tip",
        "kind": "rest",
    },
    {
        "id": "S4-total-possessions",
        "name": "Possessions x points-per-possession total",
        "hypothesis": ("A total built from predicted possessions and per-possession efficiency is "
                       "better calibrated than an average of team scoring averages."),
        "signal": "possessions x (home_ppp + away_ppp), opponent-adjusted",
        "thresholds": {"min_edge": MIN_EDGE, "min_possessions_history": 20},
        "universe": "KXNBATOTAL markets (series subject to verification)",
        "settlement_rule": SETTLEMENT_RULES["total_points"],
        "decision_time": "T-60 minutes to tip",
        "kind": "total",
    },
    {
        "id": "S5-parlay-measured-rho",
        "name": "Correlated parlay pricing",
        "hypothesis": ("Pricing combos with a measured correlation beats pricing them as independent, "
                       "and the measured rho is stable enough to quote."),
        "signal": "tetrachoric rho from joint leg outcomes, applied to the bivariate joint probability",
        "thresholds": {"min_joint_table": 30, "min_edge": MIN_EDGE},
        "universe": "two-leg combos of same-game moneyline and total markets",
        "settlement_rule": SETTLEMENT_RULES["parlay"],
        "decision_time": "T-60 minutes to tip",
        "kind": "parlay",
    },
    {
        "id": "S6-fade-luck",
        "name": "Fade luck-driven teams",
        "hypothesis": ("Teams whose win total exceeds expectation by more than the noise band are "
                       "overpriced by the market on subsequent games."),
        "signal": "team luck z-score from published probabilities; trade against out-of-band teams",
        "thresholds": {"luck_band_z": 2.0, "min_edge": MIN_EDGE},
        "universe": "games where exactly one side is outside the luck band",
        "settlement_rule": SETTLEMENT_RULES["game_winner"],
        "decision_time": "T-60 minutes to tip",
        "kind": "luck",
    },
]


def spec_by_id(strategy_id: str) -> dict | None:
    for spec in STRATEGY_SPECS:
        if spec["id"] == strategy_id:
            return spec
    return None


# --------------------------------------------------------------------------------------------
# Pre-registration
# --------------------------------------------------------------------------------------------
def freeze_document(spec: dict, *, model_version: str = CODE_VERSION) -> dict:
    return {
        "strategy_id": spec["id"],
        "name": spec["name"],
        "hypothesis": spec["hypothesis"],
        "signal": spec["signal"],
        "thresholds": spec["thresholds"],
        "universe": spec["universe"],
        "settlement_rule": spec["settlement_rule"],
        "decision_time": spec["decision_time"],
        "model_version": model_version,
        "frozen_at": now_iso(),
        "notes": "Frozen before the first simulated bet. Any change requires a new strategy id.",
    }


def preregister(spec: dict, *, force_new: bool = False) -> dict:
    """Write the freeze file if absent; refuse to rewrite a different document."""
    path = PREREG / f"{spec['id']}.json"
    doc = freeze_document(spec)
    doc["hash"] = sha256_obj({k: v for k, v in doc.items() if k not in ("frozen_at", "hash")})
    if path.exists() and not force_new:
        existing = read_json(path) or {}
        if existing.get("hash") == doc["hash"]:
            return {"strategy_id": spec["id"], "status": "already frozen",
                    "path": str(path.relative_to(PREREG.parent.parent)),
                    "hash": existing["hash"], "frozen_at": existing.get("frozen_at")}
        return {"strategy_id": spec["id"], "status": "BLOCKED: definition changed after freeze",
                "path": str(path.relative_to(PREREG.parent.parent)),
                "existing_hash": existing.get("hash"), "new_hash": doc["hash"]}
    write_json(path, doc)
    return {"strategy_id": spec["id"], "status": "frozen",
            "path": str(path.relative_to(PREREG.parent.parent)),
            "hash": doc["hash"], "frozen_at": doc["frozen_at"]}


def preregistration_status(spec: dict) -> dict:
    path = PREREG / f"{spec['id']}.json"
    if not path.exists():
        return {"frozen": False, "hash": None}
    existing = read_json(path) or {}
    current = freeze_document(spec)
    current_hash = sha256_obj({k: v for k, v in current.items() if k not in ("frozen_at", "hash")})
    return {"frozen": True, "hash": existing.get("hash"), "matches_code": existing.get("hash") == current_hash,
            "frozen_at": existing.get("frozen_at"), "settlement_rule": existing.get("settlement_rule")}


# --------------------------------------------------------------------------------------------
# Signal generation
# --------------------------------------------------------------------------------------------
def stake_for(p: float, price: float, bankroll_cents: float) -> int:
    frac = kelly_fraction(p, price, cap=KELLY_CAP)
    cents = int(round(bankroll_cents * min(frac, STAKE_FRACTION * 5)))
    return max(0, min(MAX_STAKE_CENTS, cents))


def candidate_from_market(*, strategy_id: str, market: dict, model_prob: float,
                          market_prob: float, bankroll_cents: int, team: str | None,
                          game_id: str | None, decision_time: str) -> dict | None:
    """Turn a model/price pair into a candidate pick, applying the shared liquidity filters."""
    if market_prob is None or model_prob is None:
        return None
    yes_price = market.get("yes_ask") or market.get("last_price")
    if yes_price is None or not (0.01 <= yes_price <= 0.99):
        return None
    spread_cents = (market.get("spread") or 0) * 100
    depth = market.get("yes_ask_size") or 0
    if spread_cents > MAX_SPREAD_CENTS:
        return {"blocked": True, "reason": f"spread {spread_cents:.0f}c wider than {MAX_SPREAD_CENTS}c",
                "market": market.get("ticker")}
    if depth < MIN_DEPTH_CONTRACTS:
        return {"blocked": True, "reason": f"only {depth:.0f} contracts at the touch",
                "market": market.get("ticker")}
    edge = model_prob - yes_price
    side = "yes" if edge >= 0 else "no"
    trade_price = yes_price if side == "yes" else round(1.0 - yes_price, 4)
    trade_prob = model_prob if side == "yes" else 1.0 - model_prob
    trade_edge = net_edge(trade_prob, trade_price)
    if abs(edge) < MIN_EDGE or trade_edge <= 0:
        return None
    stake = stake_for(trade_prob, trade_price, bankroll_cents)
    if stake <= 0:
        return None
    return {
        "pick_id": f"{strategy_id}:{market.get('ticker')}:{decision_time}",
        "strategy_id": strategy_id,
        "market_ticker": market.get("ticker"),
        "event_ticker": market.get("event_ticker"),
        "title": market.get("title"),
        "side": side,
        "entry_price": trade_price,
        "contracts": round(stake / max(trade_price, 0.01), 2),
        "stake_cents": stake,
        "model_probability": round(trade_prob, 4),
        "market_probability": round(trade_prob - trade_edge if trade_edge else trade_prob, 4),
        "edge": round(trade_edge, 4),
        "team": team,
        "game_id": game_id,
        "decision_time": decision_time,
        "spread_cents": round(spread_cents, 2),
        "depth_contracts": depth,
        "kelly_fraction": round(kelly_fraction(trade_prob, trade_price, cap=KELLY_CAP), 4),
    }


def generated_picks(context: dict) -> dict:
    """Build candidates for every strategy from a project context.

    The context is produced by the pipeline and contains only published data. Strategies whose
    inputs are missing return an explicit ``missing_inputs`` entry rather than an empty silent list.
    """
    projections = context.get("projections") or []
    markets_by_event = context.get("markets_by_event") or {}
    luck = context.get("luck") or {}
    bankroll = context.get("bankroll_cents", 0) or 0
    decision_time = context.get("decision_time") or now_iso()
    out: dict[str, dict] = {}

    from .luck import teams_outside_band
    out_of_band = set(teams_outside_band(luck))

    for spec in STRATEGY_SPECS:
        sid = spec["id"]
        picks: list[dict] = []
        blocked: list[dict] = []
        missing: list[str] = []
        for proj in projections:
            event = proj.get("event_ticker")
            markets = markets_by_event.get(event, []) if event else []
            if not markets:
                missing.append("market mapping for event")
                continue
            if spec["kind"] == "game_winner":
                market = _pick_team_market(markets, proj.get("team_tricode") or proj.get("home"))
                if not market:
                    continue
                cand = candidate_from_market(
                    strategy_id=sid, market=market, model_prob=proj.get("home_win_prob"),
                    market_prob=market.get("implied_prob"), bankroll_cents=bankroll,
                    team=proj.get("home"), game_id=proj.get("game_id"),
                    decision_time=decision_time)
                _collect(cand, picks, blocked)
            elif spec["kind"] == "injury":
                if not proj.get("injury_adjusted"):
                    missing.append("verified injury rows")
                    continue
                market = _pick_team_market(markets, proj.get("home"))
                if not market:
                    continue
                cand = candidate_from_market(
                    strategy_id=sid, market=market, model_prob=proj.get("injury_win_prob"),
                    market_prob=market.get("implied_prob"), bankroll_cents=bankroll,
                    team=proj.get("home"), game_id=proj.get("game_id"),
                    decision_time=decision_time)
                _collect(cand, picks, blocked)
            elif spec["kind"] == "rest":
                if not proj.get("rest_angle"):
                    missing.append("rest/schedule edge on this slate")
                    continue
                market = _pick_team_market(markets, proj.get("rest_favored"))
                if not market:
                    continue
                cand = candidate_from_market(
                    strategy_id=sid, market=market, model_prob=proj.get("rest_win_prob"),
                    market_prob=market.get("implied_prob"), bankroll_cents=bankroll,
                    team=proj.get("rest_favored"), game_id=proj.get("game_id"),
                    decision_time=decision_time)
                _collect(cand, picks, blocked)
            elif spec["kind"] == "total":
                market = _pick_total_market(markets)
                if not market:
                    missing.append("total market mapping")
                    continue
                cand = candidate_from_market(
                    strategy_id=sid, market=market, model_prob=proj.get("total_over_prob"),
                    market_prob=market.get("implied_prob"), bankroll_cents=bankroll,
                    team=None, game_id=proj.get("game_id"), decision_time=decision_time)
                _collect(cand, picks, blocked)
            elif spec["kind"] == "luck":
                if not out_of_band:
                    missing.append("teams outside the luck noise band")
                    continue
                side_team = None
                if proj.get("home") in out_of_band:
                    side_team = proj.get("away")
                elif proj.get("away") in out_of_band:
                    side_team = proj.get("home")
                if not side_team:
                    continue
                market = _pick_team_market(markets, side_team)
                if not market:
                    continue
                prob = proj.get("home_win_prob") if side_team == proj.get("home") \
                    else (1 - (proj.get("home_win_prob") or 0.5))
                cand = candidate_from_market(
                    strategy_id=sid, market=market, model_prob=prob,
                    market_prob=market.get("implied_prob"), bankroll_cents=bankroll,
                    team=side_team, game_id=proj.get("game_id"), decision_time=decision_time)
                _collect(cand, picks, blocked)
        if spec["kind"] == "parlay":
            missing.append("combo markets priced with measured rho")
        out[sid] = {
            "strategy_id": sid,
            "name": spec["name"],
            "picks": picks,
            "blocked_candidates": blocked,
            "missing_inputs": sorted(set(missing)),
            "generated_at": now_iso(),
        }
    return out


def _collect(cand: dict | None, picks: list, blocked: list) -> None:
    if not cand:
        return
    if cand.get("blocked"):
        blocked.append(cand)
    else:
        picks.append(cand)


def _pick_team_market(markets: Iterable[dict], team: str | None) -> dict | None:
    if not team:
        return None
    for m in markets:
        hay = " ".join(str(m.get(k) or "") for k in ("title", "yes_sub_title", "no_sub_title"))
        if team.lower() in hay.lower():
            return m
    return None


def _pick_total_market(markets: Iterable[dict]) -> dict | None:
    for m in markets:
        hay = f"{m.get('series_ticker','')} {m.get('title','')}".lower()
        if "total" in hay:
            return m
    return None


def build_strategy_board(*, gates_by_strategy: dict | None = None,
                         evidence_by_strategy: dict | None = None) -> dict:
    gates_by_strategy = gates_by_strategy or {}
    evidence_by_strategy = evidence_by_strategy or {}
    rows = []
    for spec in STRATEGY_SPECS:
        pre = preregistration_status(spec)
        gates = gates_by_strategy.get(spec["id"], [])
        evidence = evidence_by_strategy.get(spec["id"], {})
        rows.append({
            "id": spec["id"],
            "name": spec["name"],
            "hypothesis": spec["hypothesis"],
            "signal": spec["signal"],
            "thresholds": spec["thresholds"],
            "universe": spec["universe"],
            "settlement_rule": spec["settlement_rule"],
            "decision_time": spec["decision_time"],
            "preregistration": pre,
            "gates": gates,
            "evidence": evidence,
            "status": _status(pre, gates, evidence),
        })
    return {
        "strategies": rows,
        "generated_at": now_iso(),
        "code_version": CODE_VERSION,
        "note": ("Status reflects gates only. No strategy is claimed to be profitable; the leaderboard "
                 "ranks resolved, net-of-fee results with bootstrap intervals."),
    }


def _status(pre: dict, gates: list, evidence: dict) -> str:
    if not pre.get("frozen"):
        return "not pre-registered"
    if pre.get("matches_code") is False:
        return "blocked: definition changed after freeze"
    if any(not g.get("passed", False) for g in gates) or not gates:
        return "blocked by gates"
    if not evidence.get("n_bets"):
        return "awaiting resolved bets"
    return "eligible for leaderboard"
