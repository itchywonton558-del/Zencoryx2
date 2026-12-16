"""Fail-closed authorization helper for Kalshi demo order placement.

Real demo orders require all three controls to agree: strategy config opts in,
ENABLE_DEMO_TRADES is explicitly true, and both API credentials arrive through
a protected environment (for example GitHub Actions secrets). This module uses
only the standard library so it can be tested without network or credentials.
"""

from __future__ import annotations

import os
from typing import Mapping


def demo_orders_enabled(config: Mapping[str, object], environ: Mapping[str, str] | None = None) -> bool:
    """Return True only when the strategy config and explicit secret gate agree."""
    env = os.environ if environ is None else environ
    return (
        bool(config.get("auto_place_demo_orders", False))
        and env.get("ENABLE_DEMO_TRADES", "").strip().lower() == "true"
        and bool(env.get("KALSHI_API_KEY_ID", "").strip())
        and bool(env.get("KALSHI_PRIVATE_KEY", "").strip())
    )
