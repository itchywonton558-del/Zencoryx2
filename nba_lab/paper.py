"""Paper (simulated) execution against the visible order book.

A buy-YES order fills only against displayed yes-ask depth (from the no-bid side), up to the
requested size, at the displayed prices. Unfilled size is recorded as unfilled, never assumed.
Fees are an explicit parameter defaulting to None: the fee schedule has NOT been verified,
so a fee of zero is only used when the caller passes fee_per_contract=0.0 explicitly, and the
trade record marks it as such.
"""
from .canon import utc_now_iso
from .kalshi import yes_ask_levels


def simulate_buy_yes(book: dict, size: int, limit_price: float, fee_per_contract: float | None) -> dict:
    if fee_per_contract is None:
        raise ValueError("fee schedule not verified: pass fee_per_contract explicitly")
    remaining = size
    fills = []
    for price, qty in yes_ask_levels(book):
        if remaining <= 0 or price > limit_price:
            break
        take = min(remaining, int(qty))
        if take > 0:
            fills.append({"price": price, "contracts": take})
            remaining -= take
    filled = sum(f["contracts"] for f in fills)
    cost = sum(f["price"] * f["contracts"] for f in fills)
    return {
        "requested": size, "filled": filled, "unfilled": remaining, "fills": fills,
        "avg_price": round(cost / filled, 4) if filled else None,
        "cost_dollars": round(cost, 4),
        "fees_dollars": round(fee_per_contract * filled, 4),
        "fee_source": "explicit parameter, not verified against official fee schedule",
        "simulated_at": utc_now_iso(),
    }


def settle_yes_position(contracts: int, avg_price: float, result: str, fees: float) -> dict:
    """result is the official market result: 'yes' or 'no'. Anything else is not settled."""
    if result not in ("yes", "no"):
        return {"settled": False, "pnl_dollars": None}
    payout = contracts * (1.0 if result == "yes" else 0.0)
    cost = contracts * avg_price
    return {"settled": True, "pnl_dollars": round(payout - cost - fees, 4), "result": result}
