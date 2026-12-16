"""Walk-forward backtest engine.

No look-ahead: the Elo estimator is updated with a game's result ONLY AFTER
that game's signals were generated. The first `burn_in` resolved events warm
the ratings and are excluded from PnL.

Two research requirements are implemented here with EXPANDING-WINDOW
measured losses (each event's line uses only losses from strictly prior
events):
  * estimator weights from measured out-of-sample log-loss (lower loss ->
    higher weight), and
  * the market-anchored prior: line = w*model + (1-w)*market with w set by
    measured OOS log-loss of model vs market.

Produces per-strategy: settled trades (net of fees) -> validation gates ->
vigorous critique. Works on the simulated feed offline; on live data it uses
the same code path with resolved Kalshi markets.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path
from typing import Any

from ..config import DATA_DIR
from ..kalshi.sim_feed import SimFeed, TEAMS
from ..model.combine import (log_loss, market_anchor,
                             weights_from_log_loss)
from ..model.estimators import (EloEstimator, PossessionEstimator,
                                spread_prob, total_prob)
from ..model.pipeline import _sim_strengths
from ..strategies import gates as gate_mod
from ..strategies.generate import generate
from ..strategies.registry import default_specs, verify
from ..trading.paper import PaperPortfolio

REPORTS_DIR = DATA_DIR / "runs" / "backtests"

WARM_LOSS_EVENTS = 10  # events before OOS-loss weighting/anchoring kicks in


def _hist_events(feed) -> list[dict]:
    evs = [e for e in feed.get_events(limit=2000)["events"]
           if e.get("results") is not None]
    evs.sort(key=lambda e: e.get("close_time") or 0)
    return evs


def _markets_of(feed, ev_ticker: str) -> list[dict]:
    return [m for m in feed._markets.values()
            if m.get("event_ticker") == ev_ticker]


def _entry_price(feed, ticker: str, side: str) -> float | None:
    try:
        book = feed.get_orderbook(ticker)
        if side == "yes":
            asks = book.get("yes_asks") or []
            return asks[0][0] / 100.0 if asks else None
        bids = book.get("yes_bids") or []
        return (1 - bids[0][0] / 100.0) if bids else None
    except Exception:  # noqa: BLE001
        return None


class LossBook:
    """Expanding-window measured log-loss per market kind, per estimator,
    per blended/anchored line. Every use is strictly prior-events-only."""

    def __init__(self):
        self.acc: dict[str, dict] = {}

    def _slot(self, kind: str) -> dict:
        return self.acc.setdefault(
            kind, {"la": 0.0, "lb": 0.0, "lblend": 0.0, "lm": 0.0, "n": 0})

    def n(self, kind: str) -> int:
        return self._slot(kind)["n"]

    def losses(self, kind: str) -> dict | None:
        a = self._slot(kind)
        if a["n"] < WARM_LOSS_EVENTS:
            return None
        return {"loss_a": a["la"] / a["n"], "loss_b": a["lb"] / a["n"],
                "loss_line": a["lblend"] / a["n"],
                "loss_market": a["lm"] / a["n"], "n": a["n"]}

    def update(self, kind: str, p_a: float | None, p_b: float | None,
               p_line: float | None, p_market: float, y: int) -> None:
        a = self._slot(kind)
        if p_a is not None:
            a["la"] += log_loss(p_a, y)
        if p_b is not None:
            a["lb"] += log_loss(p_b, y)
        if p_line is not None:
            a["lblend"] += log_loss(p_line, y)
        a["lm"] += log_loss(p_market, y)
        a["n"] += 1


def _tradable_line(kind: str, p_a: float | None, p_b: float | None,
                   market_p: float, book: LossBook
                   ) -> tuple[float | None, float | None, dict]:
    """Weighted blend (by measured prior OOS loss) + market-anchored prior
    (weight by measured OOS log-loss of line vs market). Returns
    (tradable_line, disagreement, diagnostics)."""
    dis = abs(p_a - p_b) if (p_a is not None and p_b is not None) else None
    if p_a is None and p_b is None:
        return None, dis, {"error": "no estimator"}
    p_blend = p_b if p_a is None else (p_a if p_b is None else
                                       0.5 * (p_a + p_b))
    diag: dict[str, Any] = {"p_estimators_blend": p_blend}
    losses = book.losses(kind)
    if losses is not None and p_a is not None and p_b is not None:
        w = weights_from_log_loss(losses["loss_a"], losses["loss_b"])
        p_blend = w["w_a"] * p_a + w["w_b"] * p_b
        diag["w_a"] = round(w["w_a"], 3)
        diag["p_estimators_blend"] = p_blend
    p_line = p_blend
    if losses is not None:
        anch = market_anchor(p_blend, market_p,
                             losses["loss_line"], losses["loss_market"])
        if anch.get("p_anchored") is not None:
            p_line = anch["p_anchored"]
            diag["anchored"] = True
            diag["w_model"] = round(anch["w_model"], 3)
    return p_line, dis, diag


def run_backtest(feed: Any | None = None, burn_in: int = 60,
                 specs=None, seed_note: str = "") -> dict:
    feed = feed or SimFeed()
    specs = specs or default_specs()
    stats = _sim_strengths()
    poss = PossessionEstimator(stats)
    elo = EloEstimator()
    events = _hist_events(feed)
    if len(events) <= burn_in + 5:
        return {"error": f"not enough resolved history ({len(events)})"}

    # measure home-win rate from the warm-up slice only (no future leakage)
    warm = events[:burn_in]
    hw = sum(1 for e in warm if e["results"].get("home_won"))
    hwr = hw / len(warm)
    elo.hca = EloEstimator(home_win_rate=hwr).hca

    book = LossBook()
    trades_by_strategy: dict[str, list[dict]] = {s.id: [] for s in specs}
    skipped_notes: dict[str, list] = {s.id: [] for s in specs}
    evaluated = 0

    for ev in events[burn_in:]:
        ev_t = ev["event_ticker"]
        parts = ev["title"].split(" at ")
        if len(parts) != 2:
            continue
        home_name, away_name = parts[1], parts[0]
        home_tri = next((t for t, n in TEAMS if n == home_name), None)
        away_tri = next((t for t, n in TEAMS if n == away_name), None)
        if not home_tri or not away_tri:
            continue

        # model probabilities BEFORE seeing this game's result
        p_elo_ml, _ = elo.predict(home_tri, away_tri)
        p_poss_ml, d_poss = poss.predict(home_tri, away_tri)
        exp_margin = d_poss.get("expected_margin")
        exp_total = d_poss.get("expected_total")

        preds: list[dict] = []
        pending_updates: list[tuple] = []  # (kind, p_a, p_b, p_line, mid, y)
        for m in _markets_of(feed, ev_t):
            kind = m.get("kind")
            mid = m.get("last_price", 50) / 100.0
            base = {"game_id": ev_t, "market_ticker": m["ticker"],
                    "market_yes_price": mid, "kind": kind,
                    "topic": m.get("topic", ""),
                    "meta": m.get("meta", {}), "mode": "simulated",
                    "home": home_tri, "visitor": away_tri}
            p_a = p_b = None
            if kind == "moneyline":
                p_a, p_b = p_elo_ml, p_poss_ml
            elif kind == "spread" and exp_margin is not None and p_elo_ml is not None:
                listed = float(m.get("meta", {}).get("margin", 0.0))
                mlc = min(max(p_elo_ml, 1e-4), 1 - 1e-4)
                margin_elo = poss.margin_scale * math.log(mlc / (1 - mlc))
                p_a = spread_prob(margin_elo, listed, poss.margin_scale)
                p_b = spread_prob(exp_margin, listed, poss.margin_scale)
            elif kind == "total" and exp_total is not None:
                line = float(m.get("meta", {}).get("line", 0.0))
                p_b = total_prob(exp_total, line)
            if p_a is None and p_b is None:
                continue
            p_line, dis, diag = _tradable_line(kind, p_a, p_b, mid, book)
            if p_line is None:
                continue
            base.update({"p_elo": p_a, "p_poss": p_b,
                         "p_blend": p_line,
                         "disagreement": dis,
                         "line_diagnostics": diag})
            preds.append(base)
            y_raw = m.get("result")
            if y_raw in ("yes", "no"):
                pending_updates.append(
                    (kind, p_a, p_b, p_line, mid, 1 if y_raw == "yes" else 0))

        # generate signals per strategy and settle them at official results
        for spec in specs:
            sigs, notes = generate(spec, preds, feed, None)
            if notes.get("reasons"):
                skipped_notes[spec.id].extend(notes["reasons"][:2])
            for s in sigs:
                if "+" in s.ticker:
                    # parlay fills at its rho-adjusted market price, not a leg
                    entry = s.price
                else:
                    entry = _entry_price(feed, s.ticker, s.side)
                    if entry is None:
                        entry = s.price
                # parlay legs
                if "+" in s.ticker:
                    legs = s.ticker.split("+")
                    results = [feed._markets.get(t, {}).get("result")
                               for t in legs]
                    if any(r is None for r in results):
                        continue
                    win = all(r == "yes" for r in results)
                else:
                    result = feed._markets.get(s.ticker, {}).get("result")
                    if result is None:
                        continue
                    win = (s.side == result)
                size = s.size
                fees = PaperPortfolio.fees_for(entry, size)
                payout = size if win else 0.0
                pnl = round(payout - entry * size - fees, 4)
                trades_by_strategy[spec.id].append({
                    "strategy_id": spec.id, "ticker": s.ticker,
                    "side": s.side, "size": size, "price": round(entry, 4),
                    "fees": fees, "pnl": pnl, "edge": s.edge,
                    "disagreement": s.disagreement, "teams": s.teams,
                    "topic": s.topic, "kind": kind_of(s, feed),
                    "event": ev_t, "win": win,
                    "ts": ev.get("close_time")})

        # walk-forward: update losses + Elo AFTER this event's evaluation
        for kind, p_a, p_b, p_line, mid, y in pending_updates:
            book.update(kind, p_a, p_b, p_line, mid, y)
        evaluated += 1
        elo.update(home_tri, away_tri, bool(ev["results"].get("home_won")))

    # ---- gates + critique per strategy
    z_table = _z_table(feed, events, poss, elo_factory=lambda: EloEstimator(
        home_win_rate=hwr))
    results = {}
    for spec in specs:
        trades = sorted(trades_by_strategy[spec.id], key=lambda t: t["ts"] or 0)
        prereg_ok = verify(spec.id)["ok"]
        rep = gate_mod.evaluate(trades, prereg_ok=prereg_ok,
                                fees_included=True, z_table=z_table,
                                params={"min_n": 20})
        rep["critique"] = gate_mod.critique(rep, spec.name)
        rep["strategy"] = spec.id
        rep["strategy_name"] = spec.name
        rep["prereg_sha256"] = verify(spec.id).get("sha256")
        rep["sample_skip_notes"] = sorted(set(
            skipped_notes[spec.id]))[:5]
        results[spec.id] = rep

    out = {
        "run_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "mode": "simulated" if getattr(feed, "_markets", None) and
        next(iter(feed._markets.values()), {}).get("simulated") else "live",
        "seed_note": seed_note,
        "n_events_total": len(events), "burn_in": burn_in,
        "n_events_evaluated": evaluated,
        "measured_home_win_rate_warmup": round(hwr, 4),
        "loss_window": {"kind": {k: v["n"] for k, v in book.acc.items()}},
        "strategies": results,
        "disclaimer": ("SIMULATED feed backtests validate the machinery; "
                       "real-market edge requires live Kalshi data."),
    }
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "latest.json").write_text(
        json.dumps(out, indent=2, default=str) + "\n")
    return out


def kind_of(sig, feed) -> str:
    m = feed._markets.get(sig.ticker.split("+")[0])
    return (m or {}).get("kind", "")


def _z_table(feed, events, poss, elo_factory) -> dict:
    """Per-team luck z-scores from walk-forward blend probs on history."""
    from ..model.luck import team_z_scores
    elo = elo_factory()
    rows = []
    warm = events[:60]
    hw = sum(1 for e in warm if e["results"].get("home_won"))
    if warm:
        elo.hca = EloEstimator(home_win_rate=hw / len(warm)).hca
    for i, ev in enumerate(events):
        parts = ev["title"].split(" at ")
        if len(parts) != 2:
            continue
        home_name, away_name = parts[1], parts[0]
        home_tri = next((t for t, n in TEAMS if n == home_name), None)
        away_tri = next((t for t, n in TEAMS if n == away_name), None)
        if not home_tri or not away_tri:
            continue
        p_elo, _ = elo.predict(home_tri, away_tri)
        p_poss, _ = poss.predict(home_tri, away_tri)
        if p_elo is None or p_poss is None:
            continue
        rows.append({"home": home_tri, "visitor": away_tri,
                     "p_home_blend": 0.5 * (p_elo + p_poss),
                     "home_won": bool(ev["results"].get("home_won"))})
        elo.update(home_tri, away_tri, bool(ev["results"].get("home_won")))
    return team_z_scores(rows)
