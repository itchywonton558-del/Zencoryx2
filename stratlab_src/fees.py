"""Kalshi fee model (taker), matching the published schedule.

fee = ceil(0.07 * contracts * price * (1 - price) * 100) / 100  dollars
Source: https://kalshi.com/fee-schedule (see desk/engine/fees.py and
src/market.py::kalshi_taker_fee, both verified in earlier sessions).
"""
from __future__ import annotations

import math


def taker_fee_dollars(contracts: float, price_dollars: float) -> float:
    if contracts <= 0 or price_dollars <= 0:
        return 0.0
    raw = 0.07 * contracts * price_dollars * (1 - price_dollars)
    return math.ceil(raw * 100) / 100.0


def taker_fee_cents(contracts: float, price_dollars: float) -> float:
    return taker_fee_dollars(contracts, price_dollars) * 100.0
