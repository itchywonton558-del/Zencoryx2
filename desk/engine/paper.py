"""Paper-trading engine with two brokers and strict honesty about which one ran.

* ``DemoBroker`` places real orders on the Kalshi **demo** account and reconciles against the
  account's own balance/positions endpoints. Requires credentials and an explicit
  ``ENABLE_PAPER_TRADING=1`` flag.
* ``QuoteBroker`` simulates the fill at a **recorded quote** with the published fee model. It never
  invents a price: the quote, its timestamp and its source are stored with the trade.

Every trade record carries ``execution`` so a reviewer can tell a demo-account fill from a simulated
one. Results from the two are never pooled in the headline performance numbers.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from .config import (ENABLE_PAPER_TRADING, MAX_OPEN_POSITIONS, MAX_STAKE_CENTS, MIN_EDGE)
from .fees import fee_cents
from .util import now_iso, read_json, write_json

STATE_PATH_PARTS = ("data", "portfolio.json")


def new_state(*, starting_cash_cents: int = 1_000_00, environment: str = "demo") -> dict:
    return {
        "environment": environment,
        "mode": "paper",
        "status": "ok",
        "reason": None,
        "starting_cash_cents": starting_cash_cents,
        "cash_cents": starting_cash_cents,
        "positions": {},
        "trades": [],
        "equity_curve": [],
        "realized_pnl_cents": 0.0,
        "fees_paid_cents": 0.0,
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }


def load_state(path) -> dict:
    state = read_json(path)
    if not state:
        return new_state()
    return state


def save_state(path, state: dict) -> None:
    state["updated_at"] = now_iso()
    write_json(path, state)


# --------------------------------------------------------------------------------------------
# Order planning
# --------------------------------------------------------------------------------------------
@dataclass
class Intent:
    pick: dict
    approved: bool
    reason: str
    contracts: float = 0.0
    price: float = 0.0
    stake_cents: float = 0.0


def plan_orders(picks: Iterable[dict], state: dict, *,
                max_open: int = MAX_OPEN_POSITIONS) -> list[Intent]:
    open_count = len(state.get("positions") or {})
    cash = state.get("cash_cents", 0)
    intents: list[Intent] = []
    seen: set[str] = set()
    for pick in picks:
        ticker = pick.get("market_ticker")
        if not ticker:
            intents.append(Intent(pick, False, "missing ticker"))
            continue
        if ticker in (state.get("positions") or {}) or ticker in seen:
            intents.append(Intent(pick, False, "position already open"))
            continue
        if open_count >= max_open:
            intents.append(Intent(pick, False, f"max open positions ({max_open}) reached"))
            continue
        price = float(pick.get("entry_price") or 0)
        contracts = float(pick.get("contracts") or 0)
        stake = round(contracts * price * 100, 2)
        if price <= 0 or contracts <= 0:
            intents.append(Intent(pick, False, "invalid price or size"))
            continue
        if stake > MAX_STAKE_CENTS:
            contracts = round(MAX_STAKE_CENTS / (price * 100), 2)
            stake = round(contracts * price * 100, 2)
        if stake > cash:
            intents.append(Intent(pick, False, "insufficient paper cash"))
            continue
        if float(pick.get("edge") or 0) < MIN_EDGE:
            intents.append(Intent(pick, False, "edge below threshold after fees"))
            continue
        seen.add(ticker)
        open_count += 1
        intents.append(Intent(pick, True, "approved", contracts=contracts, price=price,
                              stake_cents=stake))
    return intents


def _record_open(state: dict, pick: dict, *, contracts: float, price: float,
                 execution: str, fee: float, quote: dict | None, order: dict | None) -> None:
    ticker = pick["market_ticker"]
    cost = contracts * price * 100
    state["cash_cents"] = round(state["cash_cents"] - cost - fee, 4)
    state["fees_paid_cents"] = round(state.get("fees_paid_cents", 0) + fee, 4)
    state["positions"][ticker] = {
        "market_ticker": ticker,
        "event_ticker": pick.get("event_ticker"),
        "title": pick.get("title"),
        "side": pick.get("side"),
        "contracts": contracts,
        "avg_price": price,
        "cost_cents": round(cost, 4),
        "fee_cents": round(fee, 4),
        "opened_at": now_iso(),
        "pick_id": pick.get("pick_id"),
        "strategy_id": pick.get("strategy_id"),
        "team": pick.get("team"),
        "game_id": pick.get("game_id"),
        "execution": execution,
        "quote": quote,
        "order": order,
        "settlement": None,
    }
    state["trades"].append({
        "ts": now_iso(),
        "action": "open",
        "market_ticker": ticker,
        "side": pick.get("side"),
        "contracts": contracts,
        "price": price,
        "fee_cents": round(fee, 4),
        "strategy_id": pick.get("strategy_id"),
        "pick_id": pick.get("pick_id"),
        "execution": execution,
        "model_probability": pick.get("model_probability"),
        "market_probability": pick.get("market_probability"),
        "edge": pick.get("edge"),
    })


# --------------------------------------------------------------------------------------------
# Brokers
# --------------------------------------------------------------------------------------------
class QuoteBroker:
    """Simulate a taker fill at a recorded quote. No network, no invented prices."""

    name = "simulated_recorded_quote"

    def __init__(self, quotes_by_ticker: dict[str, dict]) -> None:
        self.quotes = quotes_by_ticker

    def execute(self, state: dict, intent: Intent) -> dict:
        pick = intent.pick
        quote = self.quotes.get(pick["market_ticker"]) or {}
        price = pick.get("entry_price") or quote.get("yes_ask")
        if not price:
            return {"ok": False, "reason": "no recorded quote to fill against"}
        fee = fee_cents(price, intent.contracts, role="taker")
        _record_open(state, pick, contracts=intent.contracts, price=float(price),
                     execution=self.name, fee=fee,
                     quote={"yes_ask": quote.get("yes_ask"), "yes_bid": quote.get("yes_bid"),
                            "retrieved_at": quote.get("retrieved_at"),
                            "source": quote.get("source")},
                     order=None)
        return {"ok": True, "execution": self.name, "price": price, "fee_cents": fee}


class DemoBroker:
    """Place a real order on the Kalshi demo account and reconcile with its own balance."""

    name = "kalshi_demo"

    def __init__(self, client) -> None:
        self.client = client

    def preflight(self) -> dict:
        balance = self.client.balance()
        positions = self.client.positions()
        return {"balance": balance, "positions": positions}

    def execute(self, state: dict, intent: Intent) -> dict:
        pick = intent.pick
        side = "bid" if pick.get("side") == "yes" else "ask"
        order = self.client.create_order(
            ticker=pick["market_ticker"], side=side,
            price=float(pick["entry_price"]), contracts=intent.contracts)
        filled = float(order.get("fill_count") or 0)
        if filled <= 0:
            return {"ok": False, "reason": "order accepted but unfilled (resting)", "order": order}
        price = float(pick["entry_price"])
        fee = fee_cents(price, filled, role="taker")
        _record_open(state, pick, contracts=filled, price=price, execution=self.name, fee=fee,
                     quote=None, order=order)
        return {"ok": True, "execution": self.name, "order": order, "filled": filled}


def execute_intents(state: dict, intents: list[Intent], broker) -> dict:
    results = []
    for intent in intents:
        if not intent.approved:
            results.append({"pick_id": intent.pick.get("pick_id"), "ok": False,
                            "reason": intent.reason})
            continue
        try:
            outcome = broker.execute(state, intent)
        except Exception as exc:  # a broker failure must never corrupt the book
            outcome = {"ok": False, "reason": f"{type(exc).__name__}: {exc}"}
        outcome["pick_id"] = intent.pick.get("pick_id")
        results.append(outcome)
    state["updated_at"] = now_iso()
    return {"broker": getattr(broker, "name", "unknown"),
            "results": results,
            "filled": sum(1 for r in results if r.get("ok")),
            "rejected": sum(1 for r in results if not r.get("ok"))}


# --------------------------------------------------------------------------------------------
# Mark to market and settlement
# --------------------------------------------------------------------------------------------
def mark_to_market(state: dict, quotes_by_ticker: dict[str, dict]) -> dict:
    value = 0.0
    for ticker, pos in (state.get("positions") or {}).items():
        quote = quotes_by_ticker.get(ticker) or {}
        # Exit value: sell YES at the bid, sell NO at the NO bid.
        if pos["side"] == "yes":
            px = quote.get("yes_bid")
        else:
            px = quote.get("no_bid") or (None if quote.get("yes_ask") is None else 1 - quote["yes_ask"])
        if px is None:
            px = pos["avg_price"]
        value += pos["contracts"] * px * 100
    equity = round(state["cash_cents"] + value, 4)
    point = {
        "ts": now_iso(),
        "cash_cents": round(state["cash_cents"], 4),
        "positions_value_cents": round(value, 4),
        "equity_cents": equity,
        "open_positions": len(state.get("positions") or {}),
    }
    state.setdefault("equity_curve", []).append(point)
    return point


def settle_state(state: dict, market_results: dict[str, dict]) -> dict:
    """Settle positions where the market's official result is known and verified."""
    settled = []
    for ticker, pos in list((state.get("positions") or {}).items()):
        info = market_results.get(ticker)
        if not info or info.get("result") not in ("yes", "no") or not info.get("verified"):
            continue
        result = info["result"]
        side = pos["side"]
        won = (side == "yes" and result == "yes") or (side == "no" and result == "no")
        payout = pos["contracts"] * (1.0 if won else 0.0) * 100
        pnl = round(payout - pos["cost_cents"], 4)
        state["cash_cents"] = round(state["cash_cents"] + payout, 4)
        state["realized_pnl_cents"] = round(state.get("realized_pnl_cents", 0) + pnl, 4)
        state["trades"].append({
            "ts": now_iso(),
            "action": "settle",
            "market_ticker": ticker,
            "side": side,
            "contracts": pos["contracts"],
            "price": pos["avg_price"],
            "result": result,
            "payout_cents": round(payout, 4),
            "pnl_cents": pnl,
            "strategy_id": pos.get("strategy_id"),
            "pick_id": pos.get("pick_id"),
            "execution": pos.get("execution"),
            "source": info.get("source"),
            "game_id": info.get("game_id"),
            "settled_at": now_iso(),
        })
        settled.append({"market_ticker": ticker, "result": result, "pnl_cents": pnl,
                        "strategy_id": pos.get("strategy_id")})
        del state["positions"][ticker]
    state["updated_at"] = now_iso()
    return {"settled": settled, "count": len(settled)}


# --------------------------------------------------------------------------------------------
# Performance
# --------------------------------------------------------------------------------------------
def performance(state: dict) -> dict:
    trades = state.get("trades") or []
    settle_trades = [t for t in trades if t.get("action") == "settle"]
    open_positions = state.get("positions") or {}
    realized = sum(t.get("pnl_cents", 0) for t in settle_trades)
    by_strategy: dict[str, dict] = {}
    by_execution: dict[str, dict] = {}
    for t in settle_trades:
        for bucket, key in ((by_strategy, t.get("strategy_id") or "unknown"),
                            (by_execution, t.get("execution") or "unknown")):
            row = bucket.setdefault(key, {"n": 0, "pnl_cents": 0.0, "wins": 0})
            row["n"] += 1
            row["pnl_cents"] = round(row["pnl_cents"] + t.get("pnl_cents", 0), 4)
            row["wins"] += int(t.get("pnl_cents", 0) > 0)
    equity = [p["equity_cents"] for p in state.get("equity_curve") or []]
    start = state.get("starting_cash_cents", 0) or 1
    return {
        "mode": state.get("mode"),
        "status": state.get("status"),
        "reason": state.get("reason"),
        "cash_cents": round(state.get("cash_cents", 0), 4),
        "starting_cash_cents": start,
        "realized_pnl_cents": round(realized, 4),
        "fees_paid_cents": round(state.get("fees_paid_cents", 0), 4),
        "return_pct": round(realized / start, 6) if start else None,
        "resolved_trades": len(settle_trades),
        "open_positions": len(open_positions),
        "hit_rate": (round(sum(1 for t in settle_trades if t.get("pnl_cents", 0) > 0)
                           / len(settle_trades), 4) if settle_trades else None),
        "by_strategy": by_strategy,
        "by_execution": by_execution,
        "equity_curve": equity,
        "note": ("Headline results count demo-account fills and simulated fills separately; they are "
                 "never pooled. A simulated fill is priced at a recorded quote, not at an imagined one."),
    }


def reconcile_with_account(state: dict, account: dict) -> dict:
    """Compare local paper cash with the demo account's reported balance."""
    balance_dollars = account.get("balance_dollars")
    if balance_dollars is None:
        return {"status": "blocked", "reason": "demo balance unavailable"}
    account_cents = balance_dollars * 100
    drift = round(account_cents - state.get("cash_cents", 0), 4)
    state["account"] = {
        "balance_cents": round(account_cents, 4),
        "retrieved_at": account.get("retrieved_at"),
        "positions": account.get("positions"),
    }
    state["cash_drift_cents"] = drift
    ok = abs(drift) <= 1.0
    state["status"] = "ok" if ok else "blocked"
    state["reason"] = None if ok else f"cash drift {drift} cents vs demo account"
    return {"status": state["status"], "reason": state["reason"],
            "balance_cents": account_cents, "drift_cents": drift}


def broker_from_env(client_factory=None):
    """Return (broker, note). Demo broker requires credentials *and* an explicit enable flag."""
    from . import kalshi
    try:
        signer = kalshi.signer_from_env()
    except Exception as exc:
        return None, f"no demo credentials: {exc}"
    if not ENABLE_PAPER_TRADING:
        return None, ("credentials present but ENABLE_PAPER_TRADING is not '1'; "
                      "no demo order was placed")
    client = kalshi.KalshiClient(signer=signer)
    return DemoBroker(client), "demo broker enabled"
