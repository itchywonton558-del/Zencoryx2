"""Detect sharp contract price moves >= threshold ($0.10 default) in either direction."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _fmt_utc(point: dict[str, Any]) -> str:
    if "t" in point:
        return str(point["t"])
    return datetime.fromtimestamp(int(point["ts"]), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def detect_price_jumps(
    points: list[dict[str, Any]],
    threshold: float = 0.10,
    context_url: str | None = None,
    context_label: str = "Official NBA game recap / play-by-play (context only, not proven causation)",
) -> list[dict[str, Any]]:
    """Return all consecutive moves where |p_t - p_{t-1}| >= threshold."""
    jumps: list[dict[str, Any]] = []
    for idx in range(1, len(points)):
        p0 = float(points[idx - 1]["price"])
        p1 = float(points[idx]["price"])
        delta = round(p1 - p0, 4)
        if abs(delta) + 1e-9 >= threshold:
            jumps.append(
                {
                    "index": idx,
                    "from_utc": _fmt_utc(points[idx - 1]),
                    "to_utc": _fmt_utc(points[idx]),
                    "from_price": p0,
                    "to_price": p1,
                    "delta": delta,
                    "direction": "up" if delta > 0 else "down",
                    "context_url": context_url,
                    "context_label": context_label,
                    "causation_note": "Contemporaneous official link only; market jump is not proven to be caused by a single event.",
                }
            )
    return jumps
