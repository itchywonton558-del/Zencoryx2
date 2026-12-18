"""Assemble the stratlab report (results + ledger + sources + flags)."""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import backtest, ledger
from .hypotheses import registry

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "stratlab" / "data"

SOURCES = [
    {"label": "Kalshi DEMO Trade API v2 (public REST)",
     "url": "https://external-api.demo.kalshi.co/trade-api/v2",
     "used_for": "markets, candlesticks, order books, exchange status"},
    {"label": "Kalshi API environments (demo vs production)",
     "url": "https://docs.kalshi.com/getting_started/api_environments", "used_for": "base URLs"},
    {"label": "Kalshi candlesticks endpoint",
     "url": "https://docs.kalshi.com/api-reference/market/get-market-candlesticks",
     "used_for": "1-hour / 1-minute price series"},
    {"label": "Kalshi fee schedule",
     "url": "https://kalshi.com/fee-schedule", "used_for": "taker fee 0.07*C*P*(1-P)"},
    {"label": "Kalshi order-book response format",
     "url": "https://docs.kalshi.com/getting_started/orderbook_responses",
     "used_for": "YES bid/ask depth, implied NO ask"},
    {"label": "Kalshi Pro Canvas",
     "url": "https://pro.kalshi.com/canvas", "used_for": "trending-event reference"},
    {"label": "NBA official schedule",
     "url": "https://www.nba.com/schedule", "used_for": "game dates / home-away join"},
]

FLAGS = [
    {"id": "SL-01", "severity": "high",
     "text": ("All prices and settlements are from the Kalshi DEMO environment. "
              "The demo exchange's resolution can precede the official NBA final "
              "(observed in earlier sessions), so demo truth is not official truth.")},
    {"id": "SL-02", "severity": "high",
     "text": ("No authenticated demo orders are placed: the GitHub App token cannot "
              "read or write repository secrets (HTTP 403), so no KALSHI_PRIVATE_KEY "
              "is available to the runner. Every trade in this lab is a paper fill.")},
    {"id": "SL-03", "severity": "medium",
     "text": ("Entry prices use the candlestick YES bid/ask at the period close, not "
              "a live REST order-book snapshot; slippage and queue position are not modeled.")},
    {"id": "SL-04", "severity": "medium",
     "text": ("The 1-minute sharp-move test uses only the last window before close "
              "for a subset of markets; moves outside the window are invisible.")},
    {"id": "SL-05", "severity": "medium",
     "text": ("Settlement truth is the Kalshi market result. Official NBA finals "
              "cross-checking is not wired into this lab (see SL-01).")},
    {"id": "SL-06", "severity": "low",
     "text": ("The universe is the most recent settled KXNBAGAME events available on "
              "the demo edge; it is a convenience sample, not a random sample.")},
    {"id": "SL-07", "severity": "medium",
     "text": ("Multiple testing: five hypotheses are evaluated on the same capture. "
              "H-Z4 applies a Bonferroni correction across its seven buckets; H-Z5 is "
              "explicitly forward-only because its threshold was chosen after inspecting "
              "the first sample. No ungted data-mined threshold is published as validated.")},
]


def build(data_dir: Path | None = None) -> dict:
    d = data_dir or DATA
    results = backtest.run(d)
    trades = results["H-Z1"].get("trades", [])
    entries = ledger.build(trades, truth_source="kalshi_demo_market_result")
    chain = ledger.verify(entries)
    prov = {}
    capture_summary = None
    for name in ("markets.json", "candles_hourly.json", "candles_minute.json",
                 "orderbooks.json", "collect_summary.json"):
        p = d / name
        if p.exists():
            try:
                raw = json.loads(p.read_text())
            except Exception:
                raw = None
            if name == "collect_summary.json":
                capture_summary = (raw or {}).get("summary")
                prov[name] = (raw or {}).get("provenance")
            else:
                prov[name] = (raw or {}).get("provenance") if isinstance(raw, dict) else None
    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "mode": "DEMO / SIMULATED paper trading — no orders, no real funds",
        "hypotheses": registry(),
        "results": results,
        "ledger": {"entries": entries, "verify": chain,
                   "note": "entry_hash published at entry; settle_hash after settlement"},
        "provenance": prov,
        "capture_summary": capture_summary,
        "sources": SOURCES,
        "flags": FLAGS,
    }
    (d / "report.json").write_text(json.dumps(report, indent=1, default=str))
    return report


if __name__ == "__main__":
    r = build()
    print(json.dumps({"H-Z1": r["results"]["H-Z1"]["critique"],
                      "H-Z2": r["results"]["H-Z2"]["critique"],
                      "H-Z3": r["results"]["H-Z3"]["critique"],
                      "ledger": r["ledger"]["verify"]}, indent=1))
