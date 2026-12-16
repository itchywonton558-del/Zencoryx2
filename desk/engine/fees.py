"""Kalshi fee model.

SOURCE (read 2026-12-16):
  * https://kalshi.com/docs/kalshi-fee-schedule.pdf  — "fees = round up(M x 0.07 x C x P x (1-P))"
    for taker trades; maker trades use 0.0175. Effective 2026-07-07.
  * https://kalshi.com/fee-schedule — series-level multipliers; most markets use multiplier 1.
  * https://docs.kalshi.com/getting_started/fee_rounding — fees are six-decimal dollar amounts,
    rounded up, with a round-up that keeps fee + position cost on the centicent grid.

We charge the *taker* formula by default because the paper strategies cross the spread. A fill that
rests is charged maker rates. If Kalshi changes the schedule, update FEE_TAKER_COEF in config.py and
this docstring together.
"""
from __future__ import annotations

from decimal import Decimal

from .config import FEE_MAKER_COEF, FEE_PRICE_MULTIPLIER, FEE_TAKER_COEF
from .util import ceil_6dp


def trade_fee_dollars(price: float | str, contracts: float, role: str = "taker",
                      multiplier: float | None = None) -> Decimal:
    """Fee in dollars, rounded up to $0.000001, per the published schedule."""
    p = Decimal(str(price))
    c = Decimal(str(contracts))
    if c <= 0:
        return Decimal("0")
    # A binary contract settles at $1.00, so P and 1-P are both in [0,1].
    coef = Decimal(str(FEE_TAKER_COEF if role == "taker" else FEE_MAKER_COEF))
    m = Decimal(str(FEE_PRICE_MULTIPLIER if multiplier is None else multiplier))
    raw = m * coef * c * p * (Decimal("1") - p)
    return ceil_6dp(raw)


def fee_cents(price: float | str, contracts: float, role: str = "taker",
              multiplier: float | None = None) -> float:
    return float(trade_fee_dollars(price, contracts, role, multiplier)) * 100.0


def breakeven_probability(price: float, role: str = "taker", contracts: float = 1.0) -> float:
    """Probability at which buying YES at ``price`` has zero expected value after fees."""
    fee = float(trade_fee_dollars(price, contracts, role)) / max(contracts, 1e-9)
    return min(1.0, max(0.0, price + fee))


def net_edge(model_prob: float, price: float, contracts: float = 1.0, role: str = "taker") -> float:
    """Expected value per contract in dollars, after the fee for this fill.

    Buying YES at ``price`` pays $1 with probability p, $0 otherwise.
    """
    fee = float(trade_fee_dollars(price, contracts, role)) / max(contracts, 1e-9)
    return model_prob * (1.0 - price) - (1.0 - model_prob) * price - fee


def kelly_fraction(model_prob: float, price: float, role: str = "taker",
                   cap: float = 0.25) -> float:
    """Fractional-Kelly stake as a fraction of bankroll, using the net-of-fee payoff."""
    if price <= 0 or price >= 1:
        return 0.0
    fee = float(trade_fee_dollars(price, 1.0, role))
    win = 1.0 - price - fee
    loss = price + fee
    if win <= 0 or loss <= 0:
        return 0.0
    b = win / loss
    f = (model_prob * (1 + b) - 1) / b
    return max(0.0, min(cap, f))
