"""Timestamped price/book normalization and descriptive time-price analysis."""

from __future__ import annotations

import math
from typing import Optional, Sequence

from .gates import annotate_price_moves
from .models import parse_timestamp


def _number(value: object, field: str, minimum: float = 0.0, maximum: float = 1.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be numeric")
    result = float(value)
    if not math.isfinite(result) or not minimum <= result <= maximum:
        raise ValueError(f"{field} is outside [{minimum}, {maximum}]")
    return result


def normalize_tick(tick: dict) -> dict:
    market_id = tick.get("market_id")
    if not isinstance(market_id, str) or not market_id:
        raise ValueError("market_id is required")
    observed_at = parse_timestamp(tick.get("observed_at", ""))
    yes = _number(tick.get("yes_price"), "yes_price")
    bid = _number(tick["bid"], "bid") if tick.get("bid") is not None else None
    ask = _number(tick["ask"], "ask") if tick.get("ask") is not None else None
    flags = []
    if bid is not None and ask is not None:
        if bid > ask:
            flags.append("crossed_book")
        if not bid <= yes <= ask:
            flags.append("last_price_outside_book")
    elif bid is not None or ask is not None:
        flags.append("one_sided_book")
    bid_depth = _number(tick["bid_depth"], "bid_depth", 0, 1e12) if tick.get("bid_depth") is not None else None
    ask_depth = _number(tick["ask_depth"], "ask_depth", 0, 1e12) if tick.get("ask_depth") is not None else None
    event_start = tick.get("event_start_at")
    seconds_to_close = None
    if event_start:
        seconds_to_close = (parse_timestamp(event_start) - observed_at).total_seconds()
    return {
        "market_id": market_id,
        "observed_at": observed_at.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "yes_price": yes,
        "bid": bid,
        "ask": ask,
        "spread": ask - bid if bid is not None and ask is not None and ask >= bid else None,
        "bid_depth": bid_depth,
        "ask_depth": ask_depth,
        "total_depth": bid_depth + ask_depth if bid_depth is not None and ask_depth is not None else None,
        "seconds_to_close": seconds_to_close,
        "source_url": tick.get("source_url"),
        "review_url": tick.get("review_url"),
        "flags": flags,
    }


def normalize_series(ticks: Sequence[dict]) -> tuple[list[dict], list[dict]]:
    normalized = []
    flags = []
    seen = {}
    for index, tick in enumerate(ticks):
        try:
            row = normalize_tick(tick)
        except (ValueError, TypeError, KeyError) as exc:
            flags.append({"index": index, "reason": str(exc)})
            continue
        for flag in row["flags"]:
            flags.append({"index": index, "market_id": row["market_id"], "reason": flag})
        if "crossed_book" in row["flags"]:
            # A crossed book is not a valid liquidity observation. Keep the
            # diagnostic but do not let it poison later duplicate comparisons.
            continue
        key = (row["market_id"], row["observed_at"])
        if key in seen:
            if seen[key]["yes_price"] != row["yes_price"] or seen[key]["bid"] != row["bid"] or seen[key]["ask"] != row["ask"]:
                flags.append({"index": index, "reason": "conflicting duplicate market timestamp", "market_id": row["market_id"]})
                continue
            flags.append({"index": index, "reason": "identical duplicate removed", "market_id": row["market_id"]})
            continue
        seen[key] = row
        normalized.append(row)
    normalized.sort(key=lambda row: (row["market_id"], row["observed_at"]))
    return normalized, flags


def _correlation(pairs: Sequence[tuple[float, float]]) -> Optional[float]:
    if len(pairs) < 3:
        return None
    xs = [pair[0] for pair in pairs]
    ys = [pair[1] for pair in pairs]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    covariance = sum((x - mean_x) * (y - mean_y) for x, y in pairs)
    variance_x = sum((x - mean_x) ** 2 for x in xs)
    variance_y = sum((y - mean_y) ** 2 for y in ys)
    if variance_x <= 0 or variance_y <= 0:
        return None
    return covariance / math.sqrt(variance_x * variance_y)


def summarize_series(ticks: Sequence[dict], move_threshold: float = 0.10) -> dict:
    rows, flags = normalize_series(ticks)
    by_market = {}
    for row in rows:
        by_market.setdefault(row["market_id"], []).append(row)
    markets = []
    for market_id, series in sorted(by_market.items()):
        prices = [row["yes_price"] for row in series]
        changes = [current - previous for previous, current in zip(prices, prices[1:])]
        price_pairs = list(zip(prices, prices[1:]))
        return_pairs = list(zip(changes, changes[1:]))
        spread_numerator = 0.0
        spread_denominator = 0.0
        for current, following in zip(series, series[1:]):
            if current["spread"] is None:
                continue
            start = parse_timestamp(current["observed_at"])
            end = parse_timestamp(following["observed_at"])
            duration = (end - start).total_seconds()
            if duration > 0:
                spread_numerator += current["spread"] * duration
                spread_denominator += duration
        depth_values = [row["total_depth"] for row in series if row["total_depth"] is not None]
        buckets = {"over_1h": [], "15m_to_1h": [], "under_15m": []}
        for previous, current in zip(series, series[1:]):
            seconds = current["seconds_to_close"]
            if seconds is None:
                continue
            change = current["yes_price"] - previous["yes_price"]
            if seconds > 3600:
                buckets["over_1h"].append(change)
            elif seconds > 900:
                buckets["15m_to_1h"].append(change)
            elif seconds >= 0:
                buckets["under_15m"].append(change)
        volatility = {}
        for name, values in buckets.items():
            if len(values) < 2:
                volatility[name] = {"returns": len(values), "std": None}
            else:
                mean = sum(values) / len(values)
                variance = sum((value - mean) ** 2 for value in values) / (len(values) - 1)
                volatility[name] = {"returns": len(values), "std": math.sqrt(variance)}
        markets.append({
            "market_id": market_id,
            "observations": len(series),
            "first_observed_at": series[0]["observed_at"],
            "last_observed_at": series[-1]["observed_at"],
            "first_observed_price": prices[0],
            "last_observed_price": prices[-1],
            "first_observed_not_verified_origination": True,
            "price_lag1_autocorrelation": _correlation(price_pairs),
            "return_lag1_autocorrelation": _correlation(return_pairs),
            "time_weighted_spread": spread_numerator / spread_denominator if spread_denominator else None,
            "mean_total_depth": sum(depth_values) / len(depth_values) if depth_values else None,
            "volatility_by_time_to_close": volatility,
            "moves": annotate_price_moves(series, move_threshold),
            "source_urls": sorted({row["source_url"] for row in series if row["source_url"]}),
        })
    return {
        "marks": "descriptive_only_not_causal_or_profit_evidence",
        "observations": len(rows),
        "flags": flags,
        "markets": markets,
    }
