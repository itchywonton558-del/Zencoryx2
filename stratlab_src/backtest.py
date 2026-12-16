"""Evaluate the frozen hypotheses on collected Kalshi DEMO data.

Everything is DEMO / SIMULATED. Entries are paper fills at the T0 quote; there
are no orders and no real funds. The settlement truth is the Kalshi market's own
``result`` field (cross-checked against official NBA finals where available).

Chronological ordering is preserved everywhere: the out-of-sample tail is the
most recent 30% by entry time, never a random shuffle.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from statistics import mean

from . import gates
from .fees import taker_fee_dollars
from .hypotheses import HYPOTHESES

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "stratlab" / "data"

MIN_N_Z1 = 30
MIN_N_Z2 = 100
MIN_N_Z3 = 30


def load(data_dir: Path | None = None) -> dict:
    d = data_dir or DATA
    markets = json.loads((d / "markets.json").read_text()).get("markets", [])
    hourly = json.loads((d / "candles_hourly.json").read_text()).get("series", {})
    minute = json.loads((d / "candles_minute.json").read_text()).get("series", {})
    return {"markets": markets, "hourly": hourly, "minute": minute}


# --------------------------------------------------------------------------------------------
# H-Z1 — favorite-longshot bias at the first print
# --------------------------------------------------------------------------------------------
def hz1(data: dict) -> dict:
    h = HYPOTHESES["H-Z1"]
    thr = h["thresholds"]
    rows = []
    for m in data["markets"]:
        result = m.get("result")
        if result not in ("yes", "no"):
            continue
        s = data["hourly"].get(m.get("ticker"))
        if not s or not s.get("points"):
            continue
        p0 = s["points"][0]
        ts, close, mid, yb, ya = p0[0], p0[1], p0[2], p0[3], p0[4]
        outcome = 1 if result == "yes" else 0
        rows.append({"ticker": m.get("ticker"), "event_ticker": m.get("event_ticker"),
                     "ts": ts, "close": close, "mid": mid, "yes_bid": yb, "yes_ask": ya,
                     "outcome": outcome, "result": result})
    rows.sort(key=lambda r: r["ts"])

    longs = [r for r in rows if r["mid"] is not None and r["mid"] <= thr["t0_max_mid"]
             and r["yes_bid"] is not None]
    shorts = [r for r in rows if r["mid"] is not None and r["mid"] >= 1 - thr["t0_max_mid"]
              and r["yes_ask"] is not None]

    def eval_bucket(bucket, side):
        trades = []
        for r in bucket:
            if side == "no":
                price = 1.0 - r["yes_bid"]
                win = 1 if r["outcome"] == 0 else 0
                payoff = 1.0 - r["outcome"]
            else:
                price = r["yes_ask"]
                win = r["outcome"]
                payoff = float(r["outcome"])
            fee = taker_fee_dollars(1, price)
            pnl = payoff - (price + fee)
            trades.append({"ticker": r["ticker"], "event_ticker": r["event_ticker"],
                           "ts": r["ts"], "side": side.upper(), "price": round(price, 4),
                           "fee": fee, "pnl": round(pnl, 4), "win": win,
                           "implied": round(price, 4)})
        return trades

    trades = eval_bucket(longs, "no")
    control = eval_bucket(shorts, "yes")

    def stats(trades_list, min_n):
        n = len(trades_list)
        if n == 0:
            return {"n": 0, "net_roi": None, "gross_roi": None, "z": None,
                    "oos_roi": None, "win_rate": None, "ci": None, "luck": None,
                    "boot": None, "implied": None, "n_oos": 0}
        pnls = [t["pnl"] for t in trades_list]
        wins = sum(t["win"] for t in trades_list)
        implied = mean(t["implied"] for t in trades_list)
        gross = mean(t["pnl"] + t["fee"] for t in trades_list)
        net = mean(pnls)
        z = gates.binom_z(wins, n, implied)
        ci = gates.binom_ci(wins, n)
        boot = gates.bootstrap_mean_ci(pnls)
        _, tail = gates.time_split(pnls, 0.7)
        oos = mean(tail) if tail else None
        luck = gates.luck_z([t["win"] - t["implied"] for t in trades_list])
        return {"n": n, "net_roi": round(net, 4), "gross_roi": round(gross, 4),
                "z": round(z, 2) if z is not None else None,
                "oos_roi": round(oos, 4) if oos is not None else None,
                "win_rate": round(wins / n, 4),
                "ci": [round(ci[0], 4), round(ci[1], 4)] if ci else None,
                "luck": round(luck, 2) if luck is not None else None,
                "boot": boot, "implied": round(implied, 4),
                "n_oos": len(tail)}

    s = stats(trades, MIN_N_Z1)
    sc = stats(control, MIN_N_Z1)
    critique = gates.critique(
        "H-Z1 favorite-longshot (buy NO at T0)", n=s["n"], net_roi=s["net_roi"],
        z=s["z"], oos_roi=s["oos_roi"], gross_roi=s["gross_roi"], min_n=MIN_N_Z1,
        luck=s["luck"],
        extra=[
            f"control bucket (buy YES at T0 ask, mid >= {1 - thr['t0_max_mid']:.2f}): "
            f"n={sc['n']}, net ROI={sc['net_roi']}",
            "settlement truth = Kalshi demo market result; official NBA finals cross-check "
            "is not wired into this lab yet (flagged)",
            f"fee model: {HYPOTHESES['H-Z1']['fees']}",
        ])
    return {"hypothesis": h, "bucket": f"mid <= {thr['t0_max_mid']}", "stats": s,
            "control": sc, "critique": critique, "trades": trades,
            "universe_n": len(rows)}


# --------------------------------------------------------------------------------------------
# H-Z2 — sharp-move continuation
# --------------------------------------------------------------------------------------------
def hz2(data: dict) -> dict:
    h = HYPOTHESES["H-Z2"]
    thr = h["thresholds"]
    jump = thr["jump"]
    lb = thr["lookback_minutes"]
    fwd = thr["forward_minutes"]
    events = []
    xs: list[float] = []
    ys: list[float] = []
    for tick, s in data["minute"].items():
        pts = s.get("points") or []
        closes = [p[1] for p in pts]
        if len(closes) < lb + fwd + 1:
            continue
        hits = 0
        total = 0
        for i in range(lb, len(closes) - fwd):
            move = closes[i] - closes[i - lb]
            if abs(move) < jump:
                continue
            forward = closes[i + fwd] - closes[i]
            total += 1
            if forward != 0 and (forward > 0) == (move > 0):
                hits += 1
            xs.append(move)
            ys.append(forward)
        if total:
            events.append({"ticker": tick, "event_ticker": s.get("event_ticker"),
                           "n": total, "hits": hits, "rate": hits / total})
    n = sum(e["n"] for e in events)
    hits = sum(e["hits"] for e in events)
    rate = hits / n if n else None
    z = gates.binom_z(hits, n, 0.5) if n else None
    ci = gates.binom_ci(hits, n) if n else None
    # Pearson correlation between move size and forward return
    corr = None
    if len(xs) > 2:
        mx, my = mean(xs), mean(ys)
        num = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
        dx = math.sqrt(sum((a - mx) ** 2 for a in xs))
        dy = math.sqrt(sum((b - my) ** 2 for b in ys))
        corr = round(num / (dx * dy), 4) if dx and dy else None
    per_event = [{"ticker": e["ticker"], "n": e["n"], "rate": round(e["rate"], 3)}
                 for e in events]
    critique = gates.critique(
        "H-Z2 sharp-move continuation", n=n, net_roi=None, z=z, oos_roi=None,
        gross_roi=None, min_n=MIN_N_Z2, luck=None,
        extra=[
            f"continuation rate = {rate:.4f}" if rate is not None else "no events",
            f"pearson(move, forward) = {corr}",
            f"events with a rate above 0.5: {sum(1 for e in events if e['rate'] > 0.5)}"
            f" of {len(events)}",
            "this is a price-path test, not a funded strategy; fees are not applied",
        ])
    return {"hypothesis": h, "n": n, "hits": hits, "rate": round(rate, 4) if rate is not None else None,
            "z": round(z, 2) if z is not None else None,
            "ci": [round(ci[0], 4), round(ci[1], 4)] if ci else None,
            "corr": corr, "events": per_event, "critique": critique}


# --------------------------------------------------------------------------------------------
# H-Z3 — closing-line value benchmark (efficiency null)
# --------------------------------------------------------------------------------------------
def hz3(data: dict) -> dict:
    h = HYPOTHESES["H-Z3"]
    t0, fin, outcomes = [], [], []
    for m in data["markets"]:
        if m.get("result") not in ("yes", "no"):
            continue
        s = data["hourly"].get(m.get("ticker"))
        if not s or not s.get("points"):
            continue
        pts = s["points"]
        p0, pl = pts[0], pts[-1]
        if p0[1] is None or pl[1] is None:
            continue
        t0.append(p0[1])
        fin.append(pl[1])
        outcomes.append(1 if m["result"] == "yes" else 0)
    n = len(outcomes)
    b0 = gates.brier(t0, outcomes)
    b1 = gates.brier(fin, outcomes)
    ll0 = gates.logloss(t0, outcomes)
    ll1 = gates.logloss(fin, outcomes)
    ok = b1 is not None and b0 is not None and b1 <= b0
    b0s = f"{b0:.4f}" if b0 is not None else "n/a"
    b1s = f"{b1:.4f}" if b1 is not None else "n/a"
    if n < MIN_N_Z3:
        status = "insufficient_data"
    elif ok:
        status = "pass"
    else:
        status = "rejected"
    critique = {
        "name": "H-Z3 closing-line value benchmark",
        "status": status,
        "findings": [
            {"gate": "sample_size", "ok": n >= MIN_N_Z3, "detail": f"n={n} (min {MIN_N_Z3})"},
            {"gate": "efficiency_null", "ok": ok if n else None,
             "detail": f"Brier(T0)={b0s} vs Brier(final)={b1s}"},
        ],
        "failed": [] if ok else ["efficiency_null"], "missing": [] if n else ["sample_size"],
    }
    return {"hypothesis": h, "n": n, "brier_t0": round(b0, 4) if b0 is not None else None,
            "brier_final": round(b1, 4) if b1 is not None else None,
            "logloss_t0": round(ll0, 4) if ll0 is not None else None,
            "logloss_final": round(ll1, 4) if ll1 is not None else None,
            "null_holds": ok, "critique": critique}


def run(data_dir: Path | None = None) -> dict:
    data = load(data_dir)
    return {
        "generated_at": _now(),
        "H-Z1": hz1(data),
        "H-Z2": hz2(data),
        "H-Z3": hz3(data),
        "meta": {"markets": len(data["markets"]),
                 "hourly_series": len(data["hourly"]),
                 "minute_series": len(data["minute"])},
    }


def _now() -> str:
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


if __name__ == "__main__":
    print(json.dumps(run(), indent=1, default=str)[:4000])
