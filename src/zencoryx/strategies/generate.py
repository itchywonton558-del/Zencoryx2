"""Signal generation for the frozen strategies (see registry.py)."""
from __future__ import annotations

from typing import Any

from .registry import Signal, StrategySpec


def _size(thresholds: dict) -> int:
    return int(thresholds.get("size_contracts", 10))


def _valid_price(p: float, bounds: list[float]) -> bool:
    return bounds[0] <= p <= bounds[1]


def generate(spec: StrategySpec, predictions: list[dict],
             feed: Any, injuries: dict | None = None) -> tuple[list[Signal], dict]:
    """Returns (signals, notes). Notes always explain what was skipped and why
    — no silent failures."""
    notes: dict[str, Any] = {"strategy": spec.id, "skipped": 0, "reasons": []}
    gen = {
        "value_side": _value_side,
        "disagreement_scout": _value_side,
        "fade_heavy_favorite": _fade_favorite,
        "rho_aware_parlay": _rho_parlay,
        "injury_rotation_prop": _injury_prop,
    }.get(spec.id)
    if gen is None:
        notes["reasons"].append("no generator registered")
        return [], notes
    sigs = gen(spec, predictions, feed, injuries, notes)
    notes["generated"] = len(sigs)
    return sigs, notes


def _value_side(spec, preds, feed, injuries, notes) -> list[Signal]:
    t = spec.thresholds
    bounds = t.get("price_bounds", [0.05, 0.95])
    out = []
    for r in preds:
        if r.get("kind") and r["kind"] not in spec.universe.get("kinds", [r.get("kind")]):
            continue
        blend, mkt = r.get("p_blend"), r.get("market_yes_price")
        dis = r.get("disagreement")
        if blend is None or mkt is None or dis is None:
            notes["skipped"] += 1
            continue
        if dis > t["max_disagreement"]:
            notes["skipped"] += 1
            notes["reasons"].append(f"disagreement {dis:.3f} > gate")
            continue
        edge = blend - mkt
        if abs(edge) < t["edge_min"]:
            notes["skipped"] += 1
            continue
        side = "yes" if edge > 0 else "no"
        price = mkt if side == "yes" else 1 - mkt
        if r.get("market_flip"):
            # model line is home-perspective; convert to the ACTUAL side
            # listed on the Kalshi market (YES = visitor wins when flipped)
            side = "no" if side == "yes" else "yes"
        if not _valid_price(price, bounds):
            notes["skipped"] += 1
            continue
        out.append(Signal(
            strategy_id=spec.id, ticker=r.get("market_ticker", ""),
            side=side, price=price, size=_size(t), edge=round(edge, 4),
            disagreement=round(dis, 4), topic=r.get("topic", ""),
            game_id=r.get("game_id", ""),
            teams=[r.get("home"), r.get("visitor")],
            meta={"mode": r.get("mode", "simulated"),
                  "p_blend": blend, "market_yes": mkt}))
    return out


def _fade_favorite(spec, preds, feed, injuries, notes) -> list[Signal]:
    t = spec.thresholds
    out = []
    for r in preds:
        blend, mkt = r.get("p_blend"), r.get("market_yes_price")
        dis = r.get("disagreement")
        if blend is None or mkt is None or dis is None:
            notes["skipped"] += 1
            continue
        if mkt < t["favorite_threshold"]:
            notes["skipped"] += 1
            continue
        if dis > t["max_disagreement"]:
            notes["skipped"] += 1
            continue
        if blend > mkt - t["favorite_edge"]:
            notes["skipped"] += 1
            continue
        actual = "yes" if r.get("market_flip") else "no"
        out.append(Signal(
            strategy_id=spec.id, ticker=r.get("market_ticker", ""),
            side=actual, price=round(1 - mkt, 4), size=_size(t),
            edge=round(blend - mkt, 4), disagreement=round(dis, 4),
            topic=r.get("topic", ""), game_id=r.get("game_id", ""),
            teams=[r.get("home"), r.get("visitor")],
            meta={"mode": r.get("mode", "simulated"),
                  "reason": "favorite priced above model"}))
    return out


def _rho_parlay(spec, preds, feed, injuries, notes) -> list[Signal]:
    from .correlation import measured_rho, parlay_prices
    t = spec.thresholds
    by_topic: dict[str, list[dict]] = {}
    for r in preds:
        if r.get("p_blend") is None or r.get("market_yes_price") is None:
            continue
        by_topic.setdefault(r.get("topic", ""), []).append(r)
    out = []
    min_hist = int(t.get("min_joint_history", 30))
    for topic, rows in by_topic.items():
        if len(rows) < 2:
            continue
        # choose the two strongest single-leg edges
        rows = sorted(rows, key=lambda r: -abs(
            r["p_blend"] - r["market_yes_price"]))[:2]
        if len(rows) < 2:
            continue
        legs = []
        for r in rows:
            edge = r["p_blend"] - r["market_yes_price"]
            if abs(edge) < t.get("min_leg_edge", 0.02):
                legs = []
                break
            legs.append(r)
        if len(legs) != 2:
            notes["skipped"] += 1
            continue
        if any(l.get("market_flip") for l in legs):
            notes["skipped"] += 1
            notes["reasons"].append(
                "parlay leg has flipped market semantics — not traded "
                "until verified")
            continue
        rho, n_joint, rho_note = measured_rho(
            feed, legs[0].get("kind") or "", legs[1].get("kind") or "")
        if rho is None:
            notes["skipped"] += 1
            notes["reasons"].append(
                f"rho unmeasured for {topic}: {rho_note} (need >= {min_hist} "
                "joint resolved outcomes; NO trade without measured rho)")
            continue
        p1 = legs[0]["p_blend"]
        p2 = legs[1]["p_blend"]
        m1 = legs[0]["market_yes_price"]
        m2 = legs[1]["market_yes_price"]
        fair_model = parlay_prices(p1, p2, rho)
        fair_market = parlay_prices(m1, m2, rho)
        naive = m1 * m2
        # Buy the parlay at the market's rho price when the model's rho price
        # (value) exceeds it: edge = value - cost.
        edge = fair_model - fair_market
        if edge < t["parlay_edge_min"]:
            notes["skipped"] += 1
            continue
        teams = sorted({x for x in (legs[0].get("home"), legs[0].get("visitor"),
                                    legs[1].get("home"), legs[1].get("visitor"))
                        if x})
        out.append(Signal(
            strategy_id=spec.id,
            ticker=f"{legs[0].get('market_ticker')}+{legs[1].get('market_ticker')}",
            side="yes", price=round(fair_market, 4), size=_size(t),
            edge=round(edge, 4), disagreement=None, topic=topic,
            game_id=legs[0].get("game_id", ""),
            teams=teams,
            legs=[{"ticker": l.get("market_ticker"), "p_model": l["p_blend"],
                   "market": l["market_yes_price"]} for l in legs],
            meta={"rho": round(rho, 4), "n_joint_history": n_joint,
                  "naive_product": round(naive, 4),
                  "rho_fair_model": round(fair_model, 4),
                  "rho_fair_market": round(fair_market, 4),
                  "mode": legs[0].get("mode", "simulated")}))
    return out


def _injury_prop(spec, preds, feed, injuries, notes) -> list[Signal]:
    if not injuries or not injuries.get("rows"):
        notes["skipped"] += 1
        notes["reasons"].append(
            "official injury feed unavailable — strategy requires "
            "injury_report + player_gamelog; no trade (never guessed)")
        return []
    out_rows = [r for r in injuries["rows"]
                if str(r.get("status", "")).lower() in ("out", "doubtful")]
    prop_rows = [r for r in preds if r.get("kind") == "player_prop"]
    t = spec.thresholds
    out = []
    for r in prop_rows:
        # meta.stat exists on sim props; match by team of an OUT player
        stat = (r.get("meta") or {}).get("stat") or (r.get("topic") or "").split("/")[-1].lower()
        out_players = [x for x in out_rows
                       if x.get("team") and x.get("team") in (r.get("home"), r.get("visitor"))]
        if not out_players:
            notes["skipped"] += 1
            continue
        blend, mkt = r.get("p_blend"), r.get("market_yes_price")
        if blend is None or mkt is None:
            notes["skipped"] += 1
            continue
        # project production drop via minutes model when game logs exist
        drop = r.get("projected_drop")
        if drop is None:
            notes["skipped"] += 1
            notes["reasons"].append(
                "no minutes-redistribution projection for this prop "
                "(player game logs needed); no trade")
            continue
        if drop < t["min_projected_drop"]:
            notes["skipped"] += 1
            continue
        under_price = 1 - mkt if mkt > 0.5 else mkt
        side = "no" if mkt > 0.5 else "yes"  # buy the UNDER side
        if under_price > t["prop_threshold"]:
            notes["skipped"] += 1
            continue
        out.append(Signal(
            strategy_id=spec.id, ticker=r.get("market_ticker", ""),
            side=side, price=round(under_price, 4), size=_size(t),
            edge=round(blend - mkt, 4), topic=r.get("topic", ""),
            game_id=r.get("game_id", ""),
            teams=[r.get("home"), r.get("visitor")],
            meta={"stat": stat,
                  "out_players": [x.get("player") for x in out_players],
                  "mode": r.get("mode", "simulated")}))
    return out
