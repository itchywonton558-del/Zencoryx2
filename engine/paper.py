"""Paper matching and portfolio accounting. No real-money endpoints are permitted."""
from __future__ import annotations

from .common import clamp, number


class ExecutionError(ValueError):
    pass


def normalize_levels(raw, side):
    if not isinstance(raw, (list, tuple)):
        return []
    levels = []
    for level in raw:
        if not isinstance(level, (list, tuple)) or len(level) != 2:
            continue
        price, quantity = number(level[0]), number(level[1])
        if price is None or quantity is None or quantity <= 0:
            continue
        if isinstance(level[0], str) and "." in level[0]:
            price *= 100
        if 0 < price < 100:
            levels.append({"price_cents": round(price, 4), "quantity": quantity, "side": side})
    return sorted(levels, key=lambda x: x["price_cents"], reverse=True)


def book_levels(book):
    if not isinstance(book, dict):
        return {"yes": [], "no": []}
    fp = book.get("orderbook_fp") or {}
    legacy = book.get("orderbook") or {}
    return {"yes": normalize_levels(fp.get("yes_dollars", legacy.get("yes", [])), "yes"), "no": normalize_levels(fp.get("no_dollars", legacy.get("no", [])), "no")}


def asks(book, side):
    opposite = "no" if side == "yes" else "yes"
    levels = book_levels(book)[opposite]
    return sorted([{"price_cents": round(100 - x["price_cents"], 4), "quantity": x["quantity"], "side": side} for x in levels], key=lambda x: x["price_cents"])


def simulate_fill(book, side, quantity, max_price_cents, fee_cents_per_contract=None):
    if side not in ("yes", "no") or not isinstance(quantity, int) or quantity < 1 or not 0 < max_price_cents <= 100:
        raise ExecutionError("invalid_order")
    if fee_cents_per_contract is None or number(fee_cents_per_contract) is None or fee_cents_per_contract < 0:
        raise ExecutionError("fee_schedule_unverified")
    filled, cost = 0, 0.0
    levels = []
    for level in asks(book, side):
        if level["price_cents"] > max_price_cents:
            break
        take = min(quantity - filled, int(level["quantity"]))
        if take <= 0:
            continue
        filled += take
        cost += take * level["price_cents"]
        levels.append({"price_cents": level["price_cents"], "quantity": take})
        if filled == quantity:
            break
    fee = filled * fee_cents_per_contract
    return {"requested": quantity, "filled": filled, "unfilled": quantity - filled, "average_price_cents": cost / filled if filled else None, "cost_cents": cost + fee, "fees_cents": fee, "levels": levels, "status": "filled" if filled == quantity else "partial" if filled else "unfilled"}


def settlement_pnl(side, outcome, quantity, average_price_cents, fees_cents=0):
    if side not in ("yes", "no") or outcome not in ("yes", "no") or quantity < 1 or average_price_cents is None:
        raise ExecutionError("invalid_settlement")
    return quantity * (100 if side == outcome else 0) - quantity * average_price_cents - fees_cents


def reconcile(positions, fills):
    expected = {}
    for fill in fills:
        ticker = fill.get("ticker")
        side = fill.get("side")
        quantity = number(fill.get("quantity"))
        if not ticker or side not in ("yes", "no") or quantity is None:
            return {"matched": False, "reason": "invalid_fill"}
        expected[ticker] = expected.get(ticker, 0) + quantity * (1 if side == "yes" else -1)
    actual = {p.get("ticker"): number(p.get("position")) for p in positions if p.get("ticker")}
    if any(x is None for x in actual.values()):
        return {"matched": False, "reason": "invalid_position"}
    keys = set(expected) | set(actual)
    return {"matched": all(expected.get(k, 0) == actual.get(k, 0) for k in keys), "differences": {k: {"fills": expected.get(k, 0), "positions": actual.get(k, 0)} for k in keys if expected.get(k, 0) != actual.get(k, 0)}}


def execution_allowed(gates, environment, authenticated, ledger_published, tip, now, max_contracts=1):
    from .common import dt
    if environment != "demo":
        return False
    if not gates.get("passed") or not authenticated or not ledger_published or max_contracts < 1:
        return False
    return bool(dt(tip) and dt(now) and dt(now) < dt(tip))
