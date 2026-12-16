"""Detect contract price jumps >= $0.10 and attach contemporaneous context links."""
from __future__ import annotations

from typing import Any

DEFAULT_JUMP_THRESHOLD = 0.10


def detect_price_jumps(
    series: list[dict[str, Any]],
    threshold: float = DEFAULT_JUMP_THRESHOLD,
    context_events: list[dict[str, Any]] | None = None,
    match_window_seconds: int = 300,
) -> list[dict[str, Any]]:
    """Scan ordered ticks ({ts, price}) for absolute moves >= threshold.

    Every attached event is explicitly marked `relation: "context_only_not_causation"`.
    """
    if len(series) < 2:
        return []
    ordered = sorted(series, key=lambda p: p["ts"])
    jumps: list[dict[str, Any]] = []
    events = context_events or []
    for i in range(1, len(ordered)):
        prev_pt = ordered[i - 1]
        curr_pt = ordered[i]
        delta = round(float(curr_pt["price"]) - float(prev_pt["price"]), 4)
        if abs(delta) >= threshold - 1e-9:
            matched = []
            for ev in events:
                if abs(int(ev["ts"]) - int(curr_pt["ts"])) <= match_window_seconds:
                    matched.append(
                        {
                            "title": ev["title"],
                            "source_url": ev["source_url"],
                            "relation": "context_only_not_causation",
                        }
                    )
            jumps.append(
                {
                    "ts": curr_pt["ts"],
                    "label": curr_pt.get("label", str(curr_pt["ts"])),
                    "from_price": round(float(prev_pt["price"]), 4),
                    "to_price": round(float(curr_pt["price"]), 4),
                    "delta": delta,
                    "direction": "UP" if delta > 0 else "DOWN",
                    "context": matched,
                }
            )
    return jumps
