"""Kalshi demo live poller: append price ticks + orderbook snapshots for mapped
markets, detect |Δprice| >= $0.10 jumps, track resolution (yes/no) until settled.
Run by GitHub Actions every few minutes and by the live page poller locally.
Public endpoints only (no key needed for markets/orderbook)."""
from __future__ import annotations
import json
from pathlib import Path
from .kalshi_client import KalshiDemo
from .util import now_iso, load_json, write_json

ROOT = Path(__file__).resolve().parent.parent
JUMP = 0.10

def poll_once(tickers):
    cli = KalshiDemo(); snap = {"polled_at": now_iso(), "markets": []}
    for t in tickers:
        m = cli.market(t); b = cli.orderbook(t)
        entry = {"ticker": t, "polled_at": now_iso()}
        if m.get("ok"):
            d = m["data"].get("market", {})
            entry.update({"title": d.get("title"), "subtitle": d.get("subtitle") or d.get("yes_sub_title"),
                          "status": d.get("status"), "result": d.get("result"),  # 'yes'/'no'/'' until settled
                          "yes_bid": d.get("yes_bid_dollars") or d.get("yes_bid"),
                          "yes_ask": d.get("yes_ask_dollars") or d.get("yes_ask"),
                          "volume": d.get("volume"), "open_interest": d.get("open_interest")})
        if b.get("ok"): entry["book"] = b.get("book")
        entry["ok"] = bool(m.get("ok") or b.get("ok"))
        if not entry["ok"]: entry["error"] = m.get("error") or b.get("error")
        snap["markets"].append(entry)
    return snap

def detect_jumps(history):
    """history: [{ticker, price, polled_at}] -> jumps >= $0.10 between consecutive ticks.
    Labelled CONTEXT ONLY: no causation is claimed; UI links the market page."""
    jumps = []
    by_t = {}
    for tick in history: by_t.setdefault(tick["ticker"], []).append(tick)
    for t, ticks in by_t.items():
        ticks = sorted(ticks, key=lambda x: x["polled_at"])
        for a, b in zip(ticks, ticks[1:]):
            d = b["price"] - a["price"]
            if abs(d) >= JUMP:
                jumps.append({"ticker": t, "from": a["price"], "to": b["price"], "delta": round(d, 4),
                              "at": b["polled_at"], "note": "price jump >= $0.10 — contemporaneous context must be verified manually; causation NOT claimed"})
    return jumps

def main():
    cfg = load_json(ROOT/"data"/"kalshi_series_map.json") if (ROOT/"data"/"kalshi_series_map.json").exists() else {"series_tickers": []}
    # Accept both key names: data/kalshi_series_map.json defines "series_tickers";
    # older notes used "tickers". Either way, empty = poller stays idle.
    tickers = cfg.get("series_tickers") or cfg.get("tickers") or []
    out = {"polled_at": now_iso(), "note": "No tickers mapped yet (data/kalshi_series_map.json empty) — poller idle, nothing invented." if not tickers else ""}
    if tickers:
        snap = poll_once(tickers); out.update(snap)
        ticks_file = ROOT/"data"/"ticks.json"
        existing = load_json(ticks_file) if ticks_file.exists() else {"ticks": []}
        hist = existing.get("ticks", [])
        for mk in snap["markets"]:
            price = mk.get("yes_bid")
            if price is not None:
                try: hist.append({"ticker": mk["ticker"], "price": float(price), "polled_at": mk["polled_at"]})
                except Exception: pass
        write_json(ticks_file, {"ticks": hist[-5000:], "jumps": detect_jumps(hist), "latest": snap,
                                "source_url": "https://external-api.demo.kalshi.co/trade-api/v2", "updated_at": now_iso()})
    write_json(ROOT/"data"/"live_snapshot.json", out)
    print(json.dumps(out)[:500])

if __name__ == "__main__":
    main()
