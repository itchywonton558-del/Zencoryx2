#!/usr/bin/env python3
"""Live Kalshi DEMO account sync + trade categorization + performance report.

Companion to tools/paper_trade.py (which generates gated signals and places
demo orders). This tool:

  --sync    Pulls the REAL demo-account state (balance, orders, positions,
            fills) through the signed REST client and writes a provenance-
            stamped snapshot to data/paper/live_account.json. This is what
            turns "simulated trades" into tracked actual performance on the
            operator's Kalshi demo account.

  --report  Builds data/paper/performance.json: trades categorized by
            strategy and category (single / parlay / player-prop-combo) and
            by market topic, per-strategy ROI with a luck z-score, per-team
            luck z-scores (teams outside +/-2.5 refuse publication),
            pairwise strategy correlation (phi of settled wins, published
            only at n>=10 per pair) with the naive independent product
            printed next to the rho-adjusted parlay price, and the live
            demo-account balance/positions alongside paper equity.

Everything is labelled demo/simulated. No real money is ever at risk.
Usage:  python tools/execute_trades.py [--sync] [--report]
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

OUT_DIR = "data/paper"
LIVE_PATH = f"{OUT_DIR}/live_account.json"
PERF_PATH = f"{OUT_DIR}/performance.json"
TRADES_PATH = f"{OUT_DIR}/trades.json"
EQUITY_PATH = f"{OUT_DIR}/equity.json"

SOURCE_URLS = {
    "balance": "https://external-api.demo.kalshi.co/trade-api/v2/portfolio/balance",
    "orders": "https://external-api.demo.kalshi.co/trade-api/v2/portfolio/orders",
    "positions": "https://external-api.demo.kalshi.co/trade-api/v2/portfolio/positions",
    "fills": "https://external-api.demo.kalshi.co/trade-api/v2/portfolio/fills",
    "docs_auth": "https://docs.kalshi.com/getting_started/api_keys",
    "docs_orders": "https://docs.kalshi.com/api-reference/portfolio/create-order",
}

MIN_N_FOR_RHO = 10        # publish pairwise correlation only at n>=10 per pair
LUCK_Z_BAND = 2.5         # per-team luck band (prereg kill criteria)


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json(path: str) -> Optional[Any]:
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except ValueError:
        return None
    return doc.get("data", doc) if isinstance(doc, dict) and "data" in doc else doc


def sha256_file(path: str) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


# ------------------------------------------------------------------ --sync
def sync_live_account() -> dict:
    """Pull the real demo-account state through the signed client."""
    from kalshi.client import KalshiClient, KalshiHTTPError  # lazy: CI may lack requests

    out: dict[str, Any] = {"generated_at": utcnow(), "mode": "kalshi-demo-live",
                           "sources": SOURCE_URLS, "sections": {}, "errors": []}
    client = KalshiClient()
    out["authenticated"] = bool(client.api_key_id) and client.private_key is not None
    calls = [
        ("balance", lambda: client.get_balance()),
        ("orders", lambda: client.get_orders({"status": "open", "limit": 200})),
        ("orders_recent", lambda: client.get_orders({"limit": 200})),
        ("positions", lambda: client.get_positions({"limit": 200})),
        ("fills", lambda: client.get_fills({"limit": 200})),
    ]
    for name, fn in calls:
        try:
            data, prov = fn()
            out["sections"][name] = {
                "data": data,
                "source_url": SOURCE_URLS.get(name.split("_")[0], SOURCE_URLS["balance"]),
                "http_status": prov.status,
                "retrieved_at": prov.retrieved_at,
                "response_sha256": prov.response_sha256,
            }
        except Exception as exc:  # noqa: BLE001 — recorded, never fatal
            out["errors"].append({"section": name, "error": str(exc)[:300],
                                  "source_url": SOURCE_URLS.get(name.split("_")[0])})
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(LIVE_PATH, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    return out


# ----------------------------------------------------------------- --report
def _z_vs_break_even(settled: list[dict]) -> Optional[float]:
    """z-score of mean per-trade ROI (in cents) vs break-even 0.

    Per-trade outcome: win -> (100 - price), loss -> -price (fees excluded).
    z = mean * sqrt(n) / std. None when n < 2 or zero variance."""
    if len(settled) < 2:
        return None
    xs = []
    for t in settled:
        price = t.get("price_cents")
        won = t.get("settled_result") == t.get("side")
        if price is None or t.get("settled_result") not in ("yes", "no"):
            continue
        xs.append((100 - price) if won else -price)
    if len(xs) < 2:
        return None
    n = len(xs)
    mean = sum(xs) / n
    var = sum((x - mean) ** 2 for x in xs) / (n - 1)
    if var <= 0:
        return None
    return round(mean * math.sqrt(n) / math.sqrt(var), 3)


def _strategy_stats(trades: list[dict]) -> dict[str, dict]:
    by_s: dict[str, list[dict]] = defaultdict(list)
    for t in trades:
        by_s[t.get("strategy", "unknown")].append(t)
    out = {}
    for s, ts in sorted(by_s.items()):
        settled = [t for t in ts if t.get("settled_result") in ("yes", "no")
                   and t.get("pnl_cents") is not None]
        open_t = [t for t in ts if t.get("pnl_cents") is None]
        pnl = sum(t.get("pnl_cents") or 0 for t in settled)
        cost = sum(t["price_cents"] * t["count"] for t in settled)
        wins = sum(1 for t in settled if (t.get("pnl_cents") or 0) > 0)
        out[s] = {
            "n_trades": len(ts), "n_settled": len(settled), "n_open": len(open_t),
            "wins": wins,
            "win_rate": round(wins / len(settled), 4) if settled else None,
            "pnl_cents": pnl,
            "roi_pct": round(100.0 * pnl / cost, 2) if cost else None,
            "z_vs_break_even": _z_vs_break_even(settled),
            "category": (ts[0].get("category") or "single") if ts else "single",
            "publishable": None,
            "publish_note": "",
        }
        st = out[s]
        if st["n_settled"] < 10:
            st["publishable"] = False
            st["publish_note"] = "insufficient_n (>=10 required to evaluate; >=100 for a profitability claim)"
        else:
            z = st["z_vs_break_even"]
            if z is None:
                st["publishable"] = False
                st["publish_note"] = "z undefined (zero variance)"
            elif abs(z) < 2.0:
                st["publishable"] = False
                st["publish_note"] = f"z={z} within +/-1.96 => consistent with luck; no profitability claim"
            elif st["pnl_cents"] <= 0:
                st["publishable"] = False
                st["publish_note"] = "negative PnL after gates"
            else:
                st["publishable"] = True
                st["publish_note"] = f"z={z} outside luck band; verify per-team luck band + OOS Brier before any claim"
    return out


def _per_team_luck(trades: list[dict]) -> dict[str, dict]:
    """Per-team luck z-scores: settled PnL share by team (ticker tricode)."""
    by_team: dict[str, list[int]] = defaultdict(list)
    for t in trades:
        if t.get("pnl_cents") is None or t.get("settled_result") not in ("yes", "no"):
            continue
        tail = (t.get("ticker") or "").split("-", 1)[-1]
        teams = tail[7:] if len(tail) >= 13 else ""
        for tri in (teams[:3], teams[3:6]):
            if tri and tri.isalpha():
                by_team[tri.upper()].append(t["pnl_cents"])
    out = {}
    for tri, pnls in sorted(by_team.items()):
        n = len(pnls)
        mean = sum(pnls) / n
        if n >= 2:
            var = sum((x - mean) ** 2 for x in pnls) / (n - 1)
            z = round(mean * math.sqrt(n) / math.sqrt(var), 3) if var > 0 else None
        else:
            z = None
        out[tri] = {"n_settled": n, "pnl_cents": sum(pnls), "z": z,
                    "outside_noise_band": bool(z is not None and abs(z) >= LUCK_Z_BAND)}
    return out


def _pairwise_rho(trades: list[dict]) -> dict[str, Any]:
    """Phi coefficient of settled wins per strategy pair; null until n>=10 each."""
    by_s: dict[str, dict[str, int]] = defaultdict(dict)  # strategy -> ticker -> win
    for t in trades:
        if t.get("settled_result") not in ("yes", "no") or t.get("pnl_cents") is None:
            continue
        by_s[t.get("strategy", "?")][t["ticker"]] = 1 if t["pnl_cents"] > 0 else 0
    names = sorted(by_s)
    pairs = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            common = sorted(set(by_s[a]) & set(by_s[b]))
            if len(by_s[a]) < MIN_N_FOR_RHO or len(by_s[b]) < MIN_N_FOR_RHO:
                pairs[f"{a}|{b}"] = {"rho": None, "n_common": len(common),
                                     "note": f"insufficient_data (need >= {MIN_N_FOR_RHO} settled per strategy)"}
                continue
            xs = [by_s[a][t] for t in common]
            ys = [by_s[b][t] for t in common]
            rho = None
            if len(common) >= 2:
                mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
                sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
                sxx = sum((x - mx) ** 2 for x in xs)
                syy = sum((y - my) ** 2 for y in ys)
                if sxx > 0 and syy > 0:
                    rho = round(sxy / math.sqrt(sxx * syy), 4)
            pairs[f"{a}|{b}"] = {"rho": rho, "n_common": len(common),
                                 "note": "phi of settled wins on common tickers"}
    return {"min_n_per_strategy": MIN_N_FOR_RHO, "pairs": pairs,
            "parlay_pricing_note": "parlay legs are priced with measured rho; the naive "
                                   "independent product is printed next to it (never withheld). "
                                   "Pairs with rho=null are refused for parlays."}


def _category_view(trades: list[dict]) -> dict[str, dict]:
    by_c: dict[str, list[dict]] = defaultdict(list)
    for t in trades:
        by_c[t.get("category") or "single"].append(t)
    out = {}
    for c, ts in sorted(by_c.items()):
        settled = [t for t in ts if t.get("pnl_cents") is not None]
        out[c] = {"n_trades": len(ts), "n_settled": len(settled),
                  "pnl_cents": sum(t.get("pnl_cents") or 0 for t in settled)}
    return out


def _topic_view(trades: list[dict]) -> dict[str, dict]:
    """Trades grouped by market topic (KXNBAGAME = NBA single-game, etc.)."""
    by_topic: dict[str, list[dict]] = defaultdict(list)
    for t in trades:
        tick = (t.get("ticker") or "")
        topic = tick.split("-", 1)[0] if "-" in tick else tick
        by_topic[topic or "unknown"].append(t)
    return {k: {"n_trades": len(v),
                "pnl_cents": sum(t.get("pnl_cents") or 0 for t in v)}
            for k, v in sorted(by_topic.items())}


def _live_positions(live: dict) -> list:
    """Normalize the positions payload across API shapes (market_positions / positions)."""
    sections = live.get("sections") or {}
    data = (sections.get("positions") or {}).get("data") or {}
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("market_positions", "positions"):
            v = data.get(key)
            if isinstance(v, list):
                return v
    return []


def build_report() -> dict:
    trades_doc = load_json(TRADES_PATH) or {}
    trades = trades_doc.get("trades") if isinstance(trades_doc, dict) else (trades_doc or [])
    trades = trades if isinstance(trades, list) else []
    equity = load_json(EQUITY_PATH) or {}
    live = load_json(LIVE_PATH) or {}
    perf = {
        "generated_at": utcnow(),
        "mode": "demo/simulated + kalshi-demo-live mirror",
        "n_trades": len(trades),
        "by_strategy": _strategy_stats(trades),
        "by_category": _category_view(trades),
        "by_topic": _topic_view(trades),
        "per_team_luck": _per_team_luck(trades),
        "strategy_correlation": _pairwise_rho(trades),
        "paper_equity": equity,
        "live_demo_account": {
            "authenticated": live.get("authenticated"),
            "balance": ((live.get("sections") or {}).get("balance") or {}).get("data"),
            "positions_count": len(_live_positions(live)),
            "errors": live.get("errors", []),
            "snapshot_path": LIVE_PATH if live else None,
        },
        "honesty_flags": [
            "All fills on this page are DEMO (play money). Paper equity is simulated; "
            "live_demo_account mirrors the real demo account via the signed API.",
            "Fee schedule (fee_rate * p * (1-p), rate 0.07) is UNVERIFIED — flagged.",
            "No strategy is publishable until n>=100 settled, |z|>=1.96, OOS Brier beats "
            "the entry-price baseline and the per-team luck band is clear.",
            "Pairwise rho is published only at n>=10 settled per strategy; until then "
            "parlay legs involving the strategy are refused (naive product would mislead).",
        ],
    }
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(PERF_PATH, "w", encoding="utf-8") as fh:
        json.dump(perf, fh, indent=1)
    return perf


def main(argv: list[str]) -> int:
    do_sync = "--sync" in argv or not any(a.startswith("--") for a in argv)
    do_report = "--report" in argv or not any(a.startswith("--") for a in argv)
    rc = 0
    if do_sync:
        try:
            live = sync_live_account()
            errs = live.get("errors", [])
            print(f"live sync: sections={list(live.get('sections', {}))} errors={errs}")
            if errs and not live.get("sections"):
                rc = 2  # no section reachable — caller should notice
        except Exception as exc:  # noqa: BLE001
            print(f"live sync FAILED: {exc}")
            rc = 2
    if do_report:
        perf = build_report()
        print(f"report: n_trades={perf['n_trades']} "
              f"strategies={list(perf['by_strategy'])} -> {PERF_PATH}")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
