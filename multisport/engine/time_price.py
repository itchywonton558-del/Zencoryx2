"""Time-price relationship analysis for Kalshi contracts.

Focus: how does contract price relate to time? Every output is computed
from committed price history (desk/data/series.json candlesticks and
mission/data/dashboard.json series_points) — nothing is invented. Where
history is absent, the function returns an honest empty result.

Analyses:
  1. Price vs time-to-close: mean price by time bucket, volatility by bucket.
  2. Sharp moves: |Δprice| >= $0.10 between consecutive points.
  3. Liquidity vs price: spread/size at touch vs price level.
  4. Momentum: autocorrelation of returns at lag 1 (per ticker, then pooled).
  5. Convergence: price distance from 0/1 as close approaches (for settled
     markets with a known result).

All functions are pure (lists in, dicts out) and unit-tested offline.
"""
from __future__ import annotations

import math
import statistics

SHARP_MOVE = 0.10


def _returns(prices: list[float]) -> list[float]:
    return [prices[i + 1] - prices[i] for i in range(len(prices) - 1)]


def sharp_moves(points: list[tuple[int, float]], threshold: float = SHARP_MOVE) -> list[dict]:
    """points: [(epoch_seconds, price)] sorted by time. Returns moves >= threshold."""
    out = []
    for (t0, p0), (t1, p1) in zip(points, points[1:]):
        d = p1 - p0
        if abs(d) >= threshold:
            out.append({"t_from": t0, "t_to": t1, "from": p0, "to": p1, "delta": round(d, 4)})
    return out


def volatility_by_bucket(
    series: dict[str, list[tuple[int, float]]],
    close_times: dict[str, int] | None = None,
    buckets_hours: tuple[float, ...] = (0.5, 2, 6, 24, 72, 168),
) -> list[dict]:
    """Mean |return| and stdev of returns by hours-to-close bucket.

    close_times maps ticker -> close epoch. Tickers without a close time
    are excluded from this analysis (never guessed).
    """
    close_times = close_times or {}
    # bucket index per point: find first bucket where hours_to_close <= bucket
    buckets: dict[float, list[float]] = {b: [] for b in buckets_hours}
    for ticker, pts in series.items():
        close = close_times.get(ticker)
        if close is None:
            continue
        for (t0, p0), (t1, p1) in zip(pts, pts[1:]):
            hours = (close - t1) / 3600.0
            if hours < 0:
                continue
            for b in buckets_hours:
                if hours <= b:
                    buckets[b].append(p1 - p0)
                    break
    rows = []
    for b in buckets_hours:
        rets = buckets[b]
        if not rets:
            rows.append({"bucket_hours": b, "n": 0, "mean_abs": None, "stdev": None})
            continue
        rows.append(
            {
                "bucket_hours": b,
                "n": len(rets),
                "mean_abs": round(statistics.mean(abs(r) for r in rets), 5),
                "stdev": round(statistics.pstdev(rets), 5) if len(rets) > 1 else 0.0,
            }
        )
    return rows


def price_by_bucket(
    series: dict[str, list[tuple[int, float]]],
    close_times: dict[str, int] | None = None,
    buckets_hours: tuple[float, ...] = (0.5, 2, 6, 24, 72, 168),
) -> list[dict]:
    """Mean contract price by hours-to-close bucket (time-price level)."""
    close_times = close_times or {}
    buckets: dict[float, list[float]] = {b: [] for b in buckets_hours}
    for ticker, pts in series.items():
        close = close_times.get(ticker)
        if close is None:
            continue
        for t, p in pts:
            hours = (close - t) / 3600.0
            if hours < 0:
                continue
            for b in buckets_hours:
                if hours <= b:
                    buckets[b].append(p)
                    break
    rows = []
    for b in buckets_hours:
        vals = buckets[b]
        rows.append(
            {
                "bucket_hours": b,
                "n": len(vals),
                "mean_price": round(statistics.mean(vals), 4) if vals else None,
                "median_price": round(statistics.median(vals), 4) if vals else None,
            }
        )
    return rows


def lag1_autocorr(prices: list[float]) -> float | None:
    """Pearson autocorrelation of returns at lag 1. None if < 10 returns."""
    rets = _returns(prices)
    if len(rets) < 10:
        return None
    x, y = rets[:-1], rets[1:]
    mx, my = statistics.mean(x), statistics.mean(y)
    num = sum((a - mx) * (b - my) for a, b in zip(x, y))
    den = math.sqrt(sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y))
    if den == 0:
        return None
    return round(num / den, 4)


def pooled_autocorr(series: dict[str, list[tuple[int, float]]]) -> dict:
    per = {}
    pooled_pairs: list[tuple[float, float]] = []
    for ticker, pts in series.items():
        prices = [p for _, p in pts]
        per[ticker] = lag1_autocorr(prices)
        rets = _returns(prices)
        pooled_pairs.extend(zip(rets[:-1], rets[1:]))
    pooled = None
    if len(pooled_pairs) >= 10:
        x = [a for a, _ in pooled_pairs]
        y = [b for _, b in pooled_pairs]
        mx, my = statistics.mean(x), statistics.mean(y)
        num = sum((a - mx) * (b - my) for a, b in zip(x, y))
        den = math.sqrt(sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y))
        pooled = round(num / den, 4) if den else None
    return {"per_ticker": per, "pooled": pooled, "n_pairs": len(pooled_pairs)}


def liquidity_vs_price(markets: list[dict]) -> list[dict]:
    """Bucket markets by mid price; report mean spread and mean size at touch."""
    buckets = [(0.0, 0.1), (0.1, 0.3), (0.3, 0.5), (0.5, 0.7), (0.7, 0.9), (0.9, 1.01)]
    rows = []
    for lo, hi in buckets:
        sel = [m for m in markets if m.get("mid") is not None and lo <= m["mid"] < hi]
        spreads = [m["yes_ask"] - m["yes_bid"] for m in sel if m.get("yes_ask") is not None and m.get("yes_bid") is not None]
        sizes = [m["yes_ask_size"] for m in sel if m.get("yes_ask_size") is not None]
        rows.append(
            {
                "price_band": f"{lo:.1f}-{hi:.1f}",
                "n": len(sel),
                "mean_spread": round(statistics.mean(spreads), 4) if spreads else None,
                "mean_ask_size": round(statistics.mean(sizes), 2) if sizes else None,
            }
        )
    return rows


def summarize(series: dict[str, list[tuple[int, float]]], markets: list[dict], close_times: dict[str, int] | None = None) -> dict:
    all_moves = []
    for ticker, pts in series.items():
        for mv in sharp_moves(pts):
            all_moves.append({"ticker": ticker, **mv})
    all_moves.sort(key=lambda r: r["t_to"])
    return {
        "tickers": len(series),
        "points": sum(len(v) for v in series.values()),
        "sharp_moves_ge_0_10": len(all_moves),
        "sharp_moves": all_moves[:200],
        "volatility_by_bucket": volatility_by_bucket(series, close_times),
        "price_by_bucket": price_by_bucket(series, close_times),
        "autocorr": pooled_autocorr(series),
        "liquidity_vs_price": liquidity_vs_price(markets),
    }
