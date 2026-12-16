"""Kalshi demo API client helpers, July 7 2026 fee schedule, jump detector, and paper-trading validator.

SECURITY: Never hardcode, commit, or print API private keys. Credentials are loaded strictly from
environment variables (KALSHI_DEMO_KEY_ID and KALSHI_DEMO_PRIVATE_KEY_PATH or KALSHI_DEMO_PRIVATE_KEY_PEM).
"""
from __future__ import annotations

import base64
import math
import os
from pathlib import Path
from typing import Any, Callable

DEMO_REST_PRIMARY = "https://external-api.demo.kalshi.co/trade-api/v2"
DEMO_REST_SHARED = "https://demo-api.kalshi.co/trade-api/v2"
DEMO_WS_PRIMARY = "wss://external-api-ws.demo.kalshi.co/trade-api/ws/v2"
DEMO_WS_SHARED = "wss://demo-api.kalshi.co/trade-api/ws/v2"
WS_SIGNING_PATH = "/trade-api/ws/v2"
FEE_SCHEDULE_URL = "https://kalshi.com/docs/kalshi-fee-schedule.pdf"

# Official July 7, 2026 Kalshi fee schedule rates
TAKER_BASE_RATE = 0.07
MAKER_BASE_RATE = 0.0175


def round_up_centicent(amount_usd: float) -> float:
    """Round UP to nearest $0.0001 (centicent) as specified in July 7, 2026 Kalshi fee schedule."""
    return math.ceil(round(amount_usd * 10000.0, 9)) / 10000.0


def round_up_cent(amount_usd: float) -> float:
    """Standard 1-cent ceiling used in Kalshi published 21-row per-100-contract summary table."""
    return math.ceil(round(amount_usd * 100.0, 9)) / 100.0


def taker_fee_usd(contracts: int, price: float, *, multiplier: int = 1, centicent: bool = True) -> float:
    """round_up(M * 0.07 * C * P * (1 - P)); default M=1 (KXNBA*), M=2 (KXMVE correlated combos)."""
    if contracts <= 0 or not (0.0 < price < 1.0):
        raise ValueError("contracts must be > 0 and price in (0, 1)")
    raw = multiplier * TAKER_BASE_RATE * contracts * price * (1.0 - price)
    return round_up_centicent(raw) if centicent else round_up_cent(raw)


def maker_fee_usd(contracts: int, price: float, *, multiplier: int = 0, centicent: bool = True) -> float:
    """round_up(M * 0.0175 * C * P * (1 - P)); default M=0 (KXNBA*), M=1 (KXMVE correlated combos)."""
    if contracts <= 0 or not (0.0 < price < 1.0):
        raise ValueError("contracts must be > 0 and price in (0, 1)")
    raw = multiplier * MAKER_BASE_RATE * contracts * price * (1.0 - price)
    return round_up_centicent(raw) if centicent else round_up_cent(raw)


def fee_table_21_rows(contracts: int = 100) -> list[dict[str, Any]]:
    """Reproduce the 21-row Kalshi fee table ($0.01, $0.05..$0.95, $0.99) for standard and KXMVE combos."""
    prices = [0.01] + [round(0.05 * i, 2) for i in range(1, 20)] + [0.99]
    return [
        {
            "price": p,
            "contracts": contracts,
            "std_taker_m1_cent": taker_fee_usd(contracts, p, multiplier=1, centicent=False),
            "std_maker_m0": maker_fee_usd(contracts, p, multiplier=0, centicent=False),
            "kxmve_taker_m2_cent": taker_fee_usd(contracts, p, multiplier=2, centicent=False),
            "kxmve_maker_m1_cent": maker_fee_usd(contracts, p, multiplier=1, centicent=False),
            "source_url": FEE_SCHEDULE_URL,
        }
        for p in prices
    ]


def build_signing_message(timestamp_ms: str, method: str, path: str) -> bytes:
    """Build Kalshi auth pre-sign message: timestamp_ms + UPPER(method) + path_without_query."""
    clean_path = path.split("?", 1)[0]
    return f"{timestamp_ms}{method.upper()}{clean_path}".encode("utf-8")


def load_demo_credentials() -> dict[str, Any]:
    """Load Kalshi demo credentials strictly from environment variables (never hardcoded)."""
    key_id = os.environ.get("KALSHI_DEMO_KEY_ID", "").strip()
    key_path = os.environ.get("KALSHI_DEMO_PRIVATE_KEY_PATH", "").strip()
    key_pem = os.environ.get("KALSHI_DEMO_PRIVATE_KEY_PEM", "").strip()
    if not key_id:
        raise EnvironmentError("Missing KALSHI_DEMO_KEY_ID env var (rotate any previously exposed key first).")
    if key_path:
        pem_bytes = Path(key_path).read_bytes()
    elif key_pem:
        pem_bytes = key_pem.replace("\\n", "\n").encode("utf-8")
    else:
        raise EnvironmentError("Missing KALSHI_DEMO_PRIVATE_KEY_PATH or KALSHI_DEMO_PRIVATE_KEY_PEM env var.")
    return {"key_id": key_id, "private_key_pem": pem_bytes, "base_url": os.environ.get("KALSHI_BASE_URL", DEMO_REST_PRIMARY)}


def sign_message_ed25519(message: bytes, private_key_pem: bytes) -> str:
    """Sign message using Ed25519 via `cryptography` (no custom crypto fallback)."""
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    except ImportError as exc:
        raise RuntimeError("Install cryptography>=42.0.0 (`pip install -r requirements.txt`) for live Ed25519 signing.") from exc
    key = serialization.load_pem_private_key(private_key_pem, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise TypeError("Expected Ed25519 private key PEM")
    return base64.b64encode(key.sign(message)).decode("ascii")


def build_auth_headers(timestamp_ms: str, method: str, path: str, key_id: str, private_key_pem: bytes) -> dict[str, str]:
    sig = sign_message_ed25519(build_signing_message(timestamp_ms, method, path), private_key_pem)
    return {
        "KALSHI-ACCESS-KEY": key_id,
        "KALSHI-ACCESS-TIMESTAMP": timestamp_ms,
        "KALSHI-ACCESS-SIGNATURE": sig,
    }


def detect_price_jumps(points: list[dict[str, Any]], *, threshold: float = 0.10) -> list[dict[str, Any]]:
    """Flag every consecutive or window move >= $0.10 in either direction for event annotation."""
    jumps: list[dict[str, Any]] = []
    for i in range(1, len(points)):
        prev = points[i - 1]
        curr = points[i]
        delta = round(curr["price"] - prev["price"], 4)
        if abs(delta) >= threshold - 1e-9:
            jumps.append(
                {
                    "timestamp": curr["timestamp"],
                    "from_price": prev["price"],
                    "to_price": curr["price"],
                    "delta_usd": delta,
                    "direction": "UP" if delta > 0 else "DOWN",
                    "annotation": curr.get("annotation"),
                    "source_url": curr.get("source_url"),
                    "verified_source": bool(curr.get("source_url", "").startswith("https://")) if curr.get("source_url") else False,
                }
            )
    return jumps


def orderbook_yes_ask_from_no_bids(no_bids: list[tuple[float, int]]) -> float | None:
    """Per Kalshi orderbook_fp docs, YES ask = 1.00 - best NO bid."""
    if not no_bids:
        return None
    best_no_bid = max(price for price, size in no_bids if size > 0)
    return round(1.0 - best_no_bid, 4)


def simulate_paper_trades(
    trades: list[dict[str, Any]],
    *,
    initial_bankroll: float = 1000.0,
    taker_multiplier: int = 1,
    max_fraction: float = 0.02,
) -> dict[str, Any]:
    """Deterministic paper-trading simulator with fees, max-drawdown, and leave-top-3-out robustness critique."""
    cash = initial_bankroll
    peak = initial_bankroll
    max_dd = 0.0
    pnls: list[float] = []
    wins = 0
    total_fees = 0.0
    for t in trades:
        contracts = int(t["contracts"])
        entry = float(t["entry_price"])
        resolved_yes = bool(t["resolved_yes"])
        side = t.get("side", "YES").upper()
        risk = contracts * (entry if side == "YES" else (1.0 - entry))
        if risk > cash * max_fraction + 1e-9:
            raise ValueError(f"Position risk {risk:.2f} exceeds {max_fraction*100:.1f}% bankroll cap ({cash*max_fraction:.2f})")
        fee = taker_fee_usd(contracts, entry, multiplier=taker_multiplier)
        total_fees += fee
        payout = contracts * (1.0 if ((side == "YES" and resolved_yes) or (side == "NO" and not resolved_yes)) else 0.0)
        pnl = payout - risk - fee
        pnls.append(pnl)
        cash += pnl
        if pnl > 0:
            wins += 1
        peak = max(peak, cash)
        dd = (peak - cash) / peak if peak > 0 else 0.0
        max_dd = max(max_dd, dd)

    n = len(pnls)
    gross_win = sum(p for p in pnls if p > 0)
    gross_loss = abs(sum(p for p in pnls if p < 0))
    profit_factor = round(gross_win / gross_loss, 3) if gross_loss > 0 else (float("inf") if gross_win > 0 else 0.0)
    leave_top3 = sum(sorted(pnls)[:-3]) if n > 3 else 0.0
    return {
        "n_trades": n,
        "initial_bankroll": initial_bankroll,
        "ending_bankroll": round(cash, 2),
        "net_pnl": round(cash - initial_bankroll, 2),
        "total_fees_usd": round(total_fees, 4),
        "win_rate": round(wins / n, 4) if n else 0.0,
        "profit_factor": profit_factor if math.isfinite(profit_factor) else None,
        "max_drawdown_pct": round(max_dd * 100.0, 2),
        "leave_top3_out_pnl": round(leave_top3, 2),
        "robust_positive_ex_top3": leave_top3 > 0,
    }


def evaluate_validation_gates(metrics: dict[str, Any], *, min_trades: int = 100, max_dd_pct: float = 15.0) -> dict[str, Any]:
    """Fail-closed strategy promotion gates before ANY strategy can enter the 'bet' surface."""
    checks = {
        "min_sample_size": metrics.get("n_trades", 0) >= min_trades,
        "positive_net_pnl": metrics.get("net_pnl", 0.0) > 0.0,
        "profit_factor_gt_1_1": (metrics.get("profit_factor") or 0.0) >= 1.1,
        "max_drawdown_ok": metrics.get("max_drawdown_pct", 100.0) <= max_dd_pct,
        "robust_ex_top3_outliers": bool(metrics.get("robust_positive_ex_top3", False)),
        "zero_luck_band_violations": metrics.get("luck_band_violations", 1) == 0,
        "oos_brier_beats_market": metrics.get("brier_delta_vs_market", 1.0) <= -0.002,
    }
    return {
        "eligible_for_bet_surface": all(checks.values()),
        "checks": checks,
        "failed_gates": [k for k, v in checks.items() if not v],
    }
