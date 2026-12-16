"""Prediction pipeline: official data -> two estimators -> disagreement headline.

Modes:
  * "official" — built from data/nba/*.json produced by NbaCollector. Used
    only when provenance gates pass; otherwise predictions are marked
    unverified and NOT publishable as verified.
  * "simulated" — synthetic team strengths seeded deterministically, clearly
    labeled, used for offline end-to-end testing of the machinery.

Every output row carries {"mode": "official"|"simulated"}.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import random
from pathlib import Path
from typing import Any

from ..config import DATA_DIR
from ..kalshi.sim_feed import SIM_HOME_WIN_RATE, TEAMS
from .combine import blend_estimators, market_anchor
from .estimators import EloEstimator, PossessionEstimator
from .features import team_schedule_features
from .luck import team_z_scores
from .minutes import minutes_shares, production_impact


def _load(name: str) -> dict | None:
    p = DATA_DIR / "nba" / name
    if p.exists():
        return json.loads(p.read_text())
    return None


def measured_home_win_rate(results: dict | None) -> float | None:
    """Measured from VERIFIED finals only (schedule+boxscore agree)."""
    if not results:
        return None
    finals = results.get("verified_finals") or []
    if not finals:
        return None
    hw = sum(1 for g in finals
             if (g.get("home_score") or 0) > (g.get("visitor_score") or 0))
    n = len(finals)
    if n < 10:
        return None  # too small to pin a prior on
    return hw / n


def _elo_from_finals(finals: list[dict], home_win_rate: float
                     ) -> EloEstimator:
    est = EloEstimator(home_win_rate=home_win_rate)
    for g in sorted(finals, key=lambda x: str(x.get("date"))):
        if g.get("home_score") is None or g.get("visitor_score") is None:
            continue
        est.update(g["home"], g["visitor"],
                   g["home_score"] > g["visitor_score"])
    return est


def _team_stats_map(team_stats: dict | None) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not team_stats:
        return out
    adv = team_stats.get("pages", {}).get("advanced", {}).get("rows", [])
    for row in adv:
        tri = row.get("teamabbreviation") or row.get("teamname")
        if not tri:
            continue
        out[tri] = {
            "ortg": row.get("off_rating"),
            "drtg": row.get("def_rating"),
            "pace": row.get("pace"),
        }
    return {k: v for k, v in out.items()
            if v["ortg"] is not None and v["drtg"] is not None}


def build_official() -> dict[str, Any]:
    results = _load("results.json")
    schedule = _load("schedule.json")
    team_stats = _load("team_stats.json")
    injuries = _load("injuries.json")

    hwr = measured_home_win_rate(results)
    elo = _elo_from_finals((results or {}).get("verified_finals") or [], hwr) \
        if hwr else EloEstimator(home_win_rate=None)
    poss = PossessionEstimator(_team_stats_map(team_stats))

    upcoming = [g for g in (schedule or {}).get("games", [])
                if str(g.get("status")) == "1"]
    rows = []
    for g in upcoming:
        pred = GameRow(g["game_id"], g["home"], g["visitor"])
        p_elo, d_elo = elo.predict(g["home"], g["visitor"])
        p_poss, d_poss = poss.predict(g["home"], g["visitor"])
        comb = blend_estimators(p_elo, p_poss, None, None)
        pred.p_elo, pred.p_poss = p_elo, p_poss
        pred.disagreement = comb["disagreement"]
        pred.p_blend = comb["p_blend"]
        pred.headline = comb["headline"]
        pred.estimator_notes = [n for n in (d_elo.get("error"),
                                            d_poss.get("error")) if n]
        # features from official schedule
        feats = {}
        for side, team in (("home", g["home"]), ("visitor", g["visitor"])):
            tf = team_schedule_features(schedule.get("games", []), team)
            tf = [f for f in tf if f["game_id"] != g["game_id"]]
            if tf:
                last = tf[-1]
                feats[side] = {"rest_days": last["rest_days"],
                               "b2b": last["b2b"],
                               "games_in_4": last["games_in_4"],
                               "travel_km": last["travel_km"]}
        pred.features = feats
        rows.append(pred.to_dict())
    return {"mode": "official", "built_at": dt.datetime.now(
        dt.timezone.utc).isoformat(),
        "measured_home_win_rate": hwr,
        "n_upcoming": len(upcoming),
        "n_verified_finals": len((results or {}).get("verified_finals") or []),
        "injuries_available": injuries is not None,
        "rows": rows}


class GameRow:
    def __init__(self, game_id: str, home: str, visitor: str):
        self.game_id, self.home, self.visitor = game_id, home, visitor
        self.p_elo = self.p_poss = self.p_blend = self.disagreement = None
        self.headline = ""
        self.estimator_notes: list[str] = []
        self.features: dict = {}

    def to_dict(self) -> dict:
        return {"game_id": self.game_id, "home": self.home,
                "visitor": self.visitor, "p_elo": self.p_elo,
                "p_poss": self.p_poss, "p_blend": self.p_blend,
                "disagreement": self.disagreement,
                "headline": self.headline,
                "notes": self.estimator_notes, "features": self.features}


# ----------------------------------------------------------- simulated mode
def _sim_strengths() -> dict[str, dict]:
    """Shared simulated strengths (same table the sim feed generates
    outcomes from — the model reads 'official stats', the feed generates
    results; both clearly labeled simulated)."""
    from ..sim_universe import strengths
    return strengths()


def build_simulated(feed) -> dict[str, Any]:
    """Predictions over the simulated feed's active markets. Clearly labeled."""
    # measured home-win rate from the sim feed's RESOLVED history
    events = feed.get_events(limit=500)["events"]
    hist = [e for e in events if e.get("results") is not None]
    if hist:
        hw = sum(1 for e in hist if e["results"].get("home_won"))
        hwr = hw / len(hist)
    else:
        hwr = SIM_HOME_WIN_RATE  # seed value, labeled simulated
    stats = _sim_strengths()
    elo = EloEstimator(home_win_rate=hwr)
    # warm up Elo on resolved history titles like "Away at Home"
    for e in hist:
        parts = e["title"].split(" at ")
        if len(parts) == 2:
            away_name, home_name = parts
            home_tri = next((t for t, n in TEAMS if n == home_name), None)
            away_tri = next((t for t, n in TEAMS if n == away_name), None)
            if home_tri and away_tri:
                elo.update(home_tri, away_tri, bool(e["results"]["home_won"]))
    poss = PossessionEstimator(stats)

    from .estimators import spread_prob, total_prob

    markets = feed.get_markets(status="active", limit=500)["markets"]
    rows = []
    for m in markets:
        kind = m.get("kind")
        topic = m.get("topic", "")
        market_p = (m["yes_bid"] + m["yes_ask"]) / 200.0
        base = {
            "game_id": m["event_ticker"], "market_ticker": m["ticker"],
            "market_yes_price": market_p, "kind": kind, "topic": topic,
            "meta": m.get("meta", {}), "features": {},
            "mode": "simulated",
            # honest provenance: model projection is simulated either way;
            # the MARKET price is live Kalshi demo data when feed is official
            "market_data": ("kalshi-demo-live"
                            if not getattr(feed, "simulated", True)
                            else "simulated-feed"),
        }
        if kind == "player_prop":
            # Model cannot price props without game logs — publish the market
            # row with model fields None so strategies honestly refuse.
            base.update({"home": None, "visitor": None, "p_elo": None,
                         "p_poss": None, "p_blend": None,
                         "disagreement": None,
                         "notes": ["player prop: no minutes projection yet"]})
            rows.append(base)
            continue
        codes = topic.split("/")[-1].split("@")
        if len(codes) != 2 or not all(c in dict(TEAMS) for c in codes):
            continue
        away_tri, home_tri = codes[0], codes[1]
        base.update({"home": home_tri, "visitor": away_tri})
        p_elo_ml, d_elo = elo.predict(home_tri, away_tri)
        p_poss_ml, d_poss = poss.predict(home_tri, away_tri)
        notes = [n for n in (d_elo.get("error"), d_poss.get("error")) if n]

        if kind == "moneyline":
            comb = blend_estimators(p_elo_ml, p_poss_ml, None, None)
            base.update({"p_elo": p_elo_ml, "p_poss": p_poss_ml,
                         "p_blend": comb["p_blend"],
                         "disagreement": comb["disagreement"],
                         "headline": comb["headline"]})
        elif kind == "spread":
            listed = float(m.get("meta", {}).get("margin", 0.0))
            exp_margin = d_poss.get("expected_margin")
            if p_elo_ml is None or exp_margin is None:
                base.update({"p_elo": None, "p_poss": None, "p_blend": None,
                             "disagreement": None, "notes": notes})
                rows.append(base)
                continue
            # second independent cover estimate: Elo win prob -> margin scale
            import math as _m
            ml_clamped = min(max(p_elo_ml, 1e-4), 1 - 1e-4)
            margin_elo = poss.margin_scale * _m.log(ml_clamped / (1 - ml_clamped))
            p_spread_elo = spread_prob(margin_elo, listed, poss.margin_scale)
            p_spread_poss = spread_prob(exp_margin, listed, poss.margin_scale)
            comb = blend_estimators(p_spread_elo, p_spread_poss, None, None)
            base.update({"p_elo": p_spread_elo, "p_poss": p_spread_poss,
                         "p_blend": comb["p_blend"],
                         "disagreement": comb["disagreement"],
                         "headline": comb["headline"], "notes": notes})
        elif kind == "total":
            line = float(m.get("meta", {}).get("line", 0.0))
            exp_total = d_poss.get("expected_total")
            if exp_total is None:
                base.update({"p_elo": None, "p_poss": None, "p_blend": None,
                             "disagreement": None, "notes": notes})
                rows.append(base)
                continue
            p_over = total_prob(exp_total, line)
            base.update({"p_elo": None, "p_poss": p_over, "p_blend": p_over,
                         "disagreement": None,
                         "headline": "single estimator (possessions x PPP) — "
                                     "second totals estimator NOT implemented",
                         "notes": notes + [
                             "totals: single estimator only; flagged — a "
                             "second independent totals estimator is required "
                             "before disagreement can be published"]})
        else:
            continue
        base["edge_blend_vs_market"] = (
            base["p_blend"] - market_p) if base.get("p_blend") is not None else None
        rows.append(base)
    return {"mode": "simulated",
            "built_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "measured_home_win_rate": round(hwr, 4),
            "n_upcoming": len(rows),
            "n_verified_finals": len(hist),
            "injuries_available": False,
            "market_data": ("kalshi-demo-live"
                            if not getattr(feed, "simulated", True)
                            else "simulated-feed"),
            "rows": rows}


def build(feed=None) -> dict[str, Any]:
    """Auto: official data when present, else simulated feed (labeled)."""
    official = build_official()
    if official["rows"]:
        official["mode"] = "official-unverified" if official[
            "measured_home_win_rate"] is None else "official"
        return official
    if feed is None:
        from ..kalshi.sim_feed import SimFeed
        feed = SimFeed()
    return build_simulated(feed)


def luck_table(predictions: list[dict], finals: list[dict]) -> dict:
    """Merge model probs with finals -> per-team luck z-scores."""
    by_game = {}
    for p in predictions:
        by_game[p["game_id"]] = {"home": p["home"], "visitor": p["visitor"],
                                 "p_home_blend": p.get("p_blend")}
    merged = []
    for f in finals:
        row = by_game.get(str(f.get("game_id")))
        if not row or f.get("home_score") is None:
            continue
        row = dict(row)
        row["home_won"] = f["home_score"] > f["visitor_score"]
        merged.append(row)
    return team_z_scores(merged)
