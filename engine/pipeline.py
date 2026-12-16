"""Orchestrates official collection, gated projections, and demo-only paper tracking."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

from . import kalshi, nba
from .common import DATA, ROOT, age_seconds, digest, now, read_json, write_json
from .ledger import load, save, settle, verify
from .model import average, disagreement, estimator_a, estimator_b, home_win_rate, leaderboard, rest_features, strategy_gate, travel_distance
from .paper import reconcile


def empty_state():
    return {"schema": 1, "generated_at": None, "mode": "demo-only", "sources": {}, "schedule": [], "stats": {}, "standings": [], "injuries": {"reports": [], "latest": None, "changes": []}, "results": [], "markets": [], "events": [], "orderbooks": {}, "history": {}, "projections": [], "picks": [], "strategies": [], "portfolio": {"status": "not_connected", "source": "https://docs.kalshi.com/getting_started/quick_start_authenticated_requests"}, "ledger": {"schema": 1, "entries": []}, "gates": {"projection": False, "bet": False}, "issues": []}


def load_state(path=DATA / "state.json"):
    return read_json(path, empty_state())


def fresh(source, max_age):
    return bool(source and source.get("status") == "verified" and age_seconds(source.get("retrieved_at")) is not None and age_seconds(source.get("retrieved_at")) <= max_age)


def strategies():
    return [read_json(path, {}) for path in sorted((DATA / "strategies").glob("*.json"))]


def project(state):
    state["projections"] = []
    sources = state.get("sources", {})
    gates = {"schedule": fresh(sources.get("schedule"), 21600), "standings": fresh(sources.get("standings"), 21600), "traditional": fresh(sources.get("traditional"), 21600), "opponent": fresh(sources.get("opponent"), 21600), "advanced": fresh(sources.get("advanced"), 21600), "injuries": fresh(sources.get("injuries"), 1800), "player_logs": bool(state.get("player_logs"))}
    state["gates"]["projection"] = all(gates.values())
    state["gates"]["projection_checks"] = gates
    if not state["gates"]["projection"]:
        return state
    stats = state.get("stats", {})
    advanced = {str(r["id"]): r for r in stats.get("advanced", [])}
    league = {"pace": average([r.get("pace") for r in advanced.values()]), "rating": average([r.get("off_rating") for r in advanced.values()]), "points_per_possession": average([r.get("off_rating") for r in advanced.values()]) / 100 if average([r.get("off_rating") for r in advanced.values()]) else None}
    home = home_win_rate(state.get("results", []))
    for game in state.get("schedule", []):
        if game.get("status") != "scheduled":
            continue
        a = estimator_a(advanced.get(str(game["home"]["id"]), {}), advanced.get(str(game["away"]["id"]), {}), league)
        b = estimator_b(state.get("player_team_recent", {}).get(str(game["home"]["id"]), []), state.get("player_team_recent", {}).get(str(game["away"]["id"]), []), league)
        if not a or not b or home.get("games", 0) < 30:
            continue
        state["projections"].append({"game_id": game["id"], "date": game["date"], "home": game["home"]["name"], "away": game["away"]["name"], "a": a, "b": b, "disagreement": disagreement(a, b), "home_win_rate": home, "rest": {"home": rest_features(state["schedule"], game["home"]["id"], game["date"]), "away": rest_features(state["schedule"], game["away"]["id"], game["date"])}, "travel": {"home": travel_distance(state["schedule"], game["home"]["id"], game["date"], state.get("arenas", {})), "away": travel_distance(state["schedule"], game["away"]["id"], game["date"], state.get("arenas", {}))}, "sources": [nba.SCHEDULE, nba.STATS["traditional"], nba.STATS["opponent"], nba.STATS["advanced"], nba.INJURIES]})
    return state


def refresh_history(state, markets):
    history = state.setdefault("history", {})
    for market in markets:
        ticker = market.get("ticker")
        price = market.get("last_price")
        if not ticker or price is None:
            continue
        points = history.setdefault(ticker, [])
        point = {"time": market.get("retrieved_at") or now(), "price": price, "source": market.get("source")}
        if not points or points[-1].get("time") != point["time"]:
            points.append(point)
        history[ticker] = points[-2000:]
    return state


def collect(root=DATA):
    state = load_state(root / "state.json")
    season = nba.season_for()
    state["generated_at"] = now()
    state["season"] = season
    schedule = nba.collect_schedule(season)
    state["sources"]["schedule"] = {k: v for k, v in schedule.items() if k != "games"}
    if schedule.get("status") == "verified":
        state["schedule"] = schedule["games"]
    standings = nba.collect_standings(season)
    state["sources"]["standings"] = {k: v for k, v in standings.items() if k != "rows"}
    if standings.get("status") == "verified":
        state["standings"] = standings["rows"]
    stats = nba.collect_stats(season)
    for kind, record in stats.items():
        state["sources"][kind] = {k: v for k, v in record.items() if k != "rows"}
        if record.get("status") == "verified":
            state.setdefault("stats", {})[kind] = record["rows"]
    injuries = nba.collect_injuries(root)
    state["injuries"] = injuries
    state["sources"]["injuries"] = {k: v for k, v in injuries.items() if k not in ("reports", "latest", "changes")}
    old_results = read_json(root / "results.json", [])
    results, errors = nba.collect_results(old_results, state.get("schedule", []))
    state["results"] = results
    write_json(root / "results.json", results)
    if errors:
        state.setdefault("issues", []).extend(errors)
    public = kalshi.collect_public()
    state["sources"]["kalshi_public"] = {"status": "verified" if public.get("events") else "unavailable", "source": kalshi.BASES[0] + "/events", "retrieved_at": public.get("retrieved_at"), "errors": public.get("errors", [])}
    if public.get("events"):
        state["events"] = public["events"]
        state["markets"] = public["markets"]
        state["orderbooks"] = public["orderbooks"]
        refresh_history(state, public["markets"])
    state["strategies"] = strategies()
    for strategy in state["strategies"]:
        strategy["gate"] = strategy_gate(strategy, strategy.get("evidence", {}))
    state["leaderboard"] = leaderboard(state["strategies"])
    state["gates"]["bet"] = any(s.get("gate", {}).get("passed") for s in state["strategies"])
    state["ledger"] = load(root / "ledger.json")
    state["ledger_verification"] = verify(state["ledger"])
    state["portfolio"] = kalshi.sanitize_account(kalshi.account())
    if state["portfolio"].get("status") == "connected":
        state["portfolio"]["reconciliation"] = reconcile(state["portfolio"].get("positions", []), state["portfolio"].get("fills", []))
    state["arenas"] = read_json(root / "arena_coordinates.json", {})
    project(state)
    state["issues"] = (state.get("issues", []) + public.get("errors", []))[-100:]
    write_json(root / "state.json", state)
    return state


def settle_ledger(root=DATA):
    ledger = load(root / "ledger.json")
    results = {r["id"]: r for r in read_json(root / "results.json", []) if r.get("verified")}
    for entry in list(ledger.get("entries", [])):
        if entry.get("type") != "seal":
            continue
        pick = entry.get("pick", {})
        if not pick.get("game_id") or pick["game_id"] not in results:
            continue
        if any(e.get("type") == "settlement" and e.get("pick_id") == pick["id"] for e in ledger["entries"]):
            continue
        settle(ledger, pick["id"], results[pick["game_id"]])
    save(root / "ledger.json", ledger)
    return ledger
