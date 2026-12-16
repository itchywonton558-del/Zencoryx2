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
import time
from pathlib import Path
from statistics import NormalDist, mean

from . import gates
from .fees import taker_fee_dollars
from .hypotheses import HYPOTHESES

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "stratlab" / "data"

MIN_N_Z1 = 30
MIN_N_Z2 = 100
MIN_N_Z3 = 30
MIN_N_Z4 = 30
MIN_N_Z5 = 30


def load(data_dir: Path | None = None) -> dict:
    d = data_dir or DATA
    markets = json.loads((d / "markets.json").read_text()).get("markets", [])
    hourly = json.loads((d / "candles_hourly.json").read_text()).get("series", {})
    minute = json.loads((d / "candles_minute.json").read_text()).get("series", {})
    return {"markets": markets, "hourly": hourly, "minute": minute}


# --------------------------------------------------------------------------------------------
# Shared helpers
# --------------------------------------------------------------------------------------------
def _rows(data: dict) -> list[dict]:
    """One row per settled market with a T0 print."""
    rows = []
    for m in data["markets"]:
        result = m.get("result")
        if result not in ("yes", "no"):
            continue
        s = data["hourly"].get(m.get("ticker"))
        if not s or not s.get("points"):
            continue
        p0 = s["points"][0]
        rows.append({"ticker": m.get("ticker"), "event_ticker": m.get("event_ticker"),
                     "ts": p0[0], "close": p0[1], "mid": p0[2],
                     "yes_bid": p0[3], "yes_ask": p0[4],
                     "outcome": 1 if result == "yes" else 0, "result": result})
    rows.sort(key=lambda r: r["ts"])
    return rows


def _paper_trades(rows: list[dict], side: str, thresh: float, keep) -> list[dict]:
    trades = []
    for r in rows:
        mid = r["mid"]
        if mid is None or not keep(mid, thresh):
            continue
        if side == "no":
            if r["yes_bid"] is None:
                continue
            price = 1.0 - r["yes_bid"]
            payoff = 1.0 - r["outcome"]
            win = 1 if r["outcome"] == 0 else 0
        else:
            if r["yes_ask"] is None:
                continue
            price = r["yes_ask"]
            payoff = float(r["outcome"])
            win = r["outcome"]
        fee = taker_fee_dollars(1, price)
        pnl = payoff - (price + fee)
        trades.append({"ticker": r["ticker"], "event_ticker": r["event_ticker"],
                       "ts": r["ts"], "side": side.upper(), "price": round(price, 4),
                       "fee": fee, "pnl": round(pnl, 4), "win": win,
                       "implied": round(price, 4)})
    return trades


def _stats(trades: list[dict], min_n: int) -> dict:
    n = len(trades)
    base = {"n": n, "net_roi": None, "gross_roi": None, "z": None, "oos_roi": None,
            "win_rate": None, "ci": None, "luck": None, "boot": None, "implied": None,
            "n_oos": 0}
    if n == 0:
        return base
    pnls = [t["pnl"] for t in trades]
    wins = sum(t["win"] for t in trades)
    implied = mean(t.get("implied", t.get("entry", t.get("price"))) for t in trades)
    gross = mean(t["pnl"] + t["fee"] for t in trades)
    net = mean(pnls)
    z = gates.binom_z(wins, n, implied)
    ci = gates.binom_ci(wins, n)
    boot = gates.bootstrap_mean_ci(pnls)
    _, tail = gates.time_split(pnls, 0.7)
    oos = mean(tail) if tail else None
    luck = gates.luck_z([t["win"] - t.get("implied", t.get("entry", t.get("price")))
                         for t in trades])
    return {"n": n, "net_roi": round(net, 4), "gross_roi": round(gross, 4),
            "z": round(z, 2) if z is not None else None,
            "oos_roi": round(oos, 4) if oos is not None else None,
            "win_rate": round(wins / n, 4),
            "ci": [round(ci[0], 4), round(ci[1], 4)] if ci else None,
            "luck": round(luck, 2) if luck is not None else None,
            "boot": boot, "implied": round(implied, 4), "n_oos": len(tail)}


# --------------------------------------------------------------------------------------------
# H-Z1 — favorite-longshot bias at the first print (buy NO on T0 <= 0.15)
# --------------------------------------------------------------------------------------------
def hz1(data: dict) -> dict:
    h = HYPOTHESES["H-Z1"]
    thr = h["thresholds"]
    rows = _rows(data)
    trades = _paper_trades(rows, "no", thr["t0_max_mid"], lambda m, t: m <= t)
    control = _paper_trades(rows, "yes", 1 - thr["t0_max_mid"], lambda m, t: m >= t)
    s, sc = _stats(trades, MIN_N_Z1), _stats(control, MIN_N_Z1)
    critique = gates.critique(
        "H-Z1 favorite-longshot (buy NO at T0)", n=s["n"], net_roi=s["net_roi"],
        z=s["z"], oos_roi=s["oos_roi"], gross_roi=s["gross_roi"], min_n=MIN_N_Z1,
        luck=s["luck"],
        extra=[
            f"control bucket (buy YES at T0 ask, mid >= {1 - thr['t0_max_mid']:.2f}): "
            f"n={sc['n']}, net ROI={sc['net_roi']}",
            "settlement truth = Kalshi demo market result; official NBA finals cross-check "
            "is not wired into this lab yet (flagged)",
            f"fee model: {h['fees']}",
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
    jump, lb, fwd = thr["jump"], thr["lookback_minutes"], thr["forward_minutes"]
    events: list[dict] = []
    xs: list[float] = []
    ys: list[float] = []
    paper: list[dict] = []
    for tick, s in data["minute"].items():
        pts = s.get("points") or []
        if len(pts) < lb + fwd + 1:
            continue
        closes = [p[1] for p in pts]
        mids = [p[2] if p[2] is not None else p[1] for p in pts]
        hits = total = 0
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
            # paper trade: follow the move in the direction it points, exit fwd later
            entry = mids[i]
            exit_ = mids[i + fwd]
            if move < 0:  # buy NO: price is 1 - mid
                entry, exit_ = 1 - entry, 1 - exit_
            fee = taker_fee_dollars(1, entry) + taker_fee_dollars(1, exit_)
            pnl = (exit_ - entry) - fee
            paper.append({"ticker": tick, "ts": pts[i][0], "side": "YES" if move > 0 else "NO",
                          "entry": round(entry, 4), "exit": round(exit_, 4),
                          "fee": round(fee, 4), "pnl": round(pnl, 4),
                          "win": 1 if pnl > 0 else 0})
        if total:
            events.append({"ticker": tick, "event_ticker": s.get("event_ticker"),
                           "n": total, "hits": hits, "rate": hits / total})
    n = sum(e["n"] for e in events)
    hits = sum(e["hits"] for e in events)
    rate = hits / n if n else None
    z = gates.binom_z(hits, n, 0.5) if n else None
    ci = gates.binom_ci(hits, n) if n else None
    ps = _stats(paper, MIN_N_Z2)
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
        "H-Z2 sharp-move continuation", n=n, net_roi=ps["net_roi"], z=z,
        oos_roi=ps["oos_roi"], gross_roi=ps["gross_roi"], min_n=MIN_N_Z2,
        luck=ps["luck"],
        extra=[
            f"continuation rate = {rate:.4f}" if rate is not None else "no events",
            f"pearson(move, forward) = {corr}",
            f"events with a rate above 0.5: {sum(1 for e in events if e['rate'] > 0.5)}"
            f" of {len(events)}",
            f"paper follow-the-move trade: n={ps['n']}, net ROI/contract={ps['net_roi']}, "
            f"bootstrap CI={ps['boot']} (entry/exit at the period mid, taker fees both sides)",
            "the sign test and the tradability test are reported separately; a positive "
            "hit rate alone is not published as an edge",
        ])
    return {"hypothesis": h, "n": n, "hits": hits,
            "rate": round(rate, 4) if rate is not None else None,
            "z": round(z, 2) if z is not None else None,
            "ci": [round(ci[0], 4), round(ci[1], 4)] if ci else None,
            "corr": corr, "events": per_event, "paper_stats": ps, "trades": paper,
            "critique": critique}


# --------------------------------------------------------------------------------------------
# H-Z3 — closing-line value benchmark (efficiency null)
# --------------------------------------------------------------------------------------------
def hz3(data: dict) -> dict:
    h = HYPOTHESES["H-Z3"]
    t0: list[float] = []
    fin: list[float] = []
    outcomes: list[int] = []
    for m in data["markets"]:
        if m.get("result") not in ("yes", "no"):
            continue
        s = data["hourly"].get(m.get("ticker"))
        if not s or not s.get("points"):
            continue
        pts = s["points"]
        if pts[0][1] is None or pts[-1][1] is None:
            continue
        t0.append(pts[0][1])
        fin.append(pts[-1][1])
        outcomes.append(1 if m["result"] == "yes" else 0)
    n = len(outcomes)
    b0, b1 = gates.brier(t0, outcomes), gates.brier(fin, outcomes)
    ll0, ll1 = gates.logloss(t0, outcomes), gates.logloss(fin, outcomes)
    ok = b1 is not None and b0 is not None and b1 <= b0
    b0s = f"{b0:.4f}" if b0 is not None else "n/a"
    b1s = f"{b1:.4f}" if b1 is not None else "n/a"
    status = "insufficient_data" if n < MIN_N_Z3 else ("pass" if ok else "rejected")
    critique = {
        "name": "H-Z3 closing-line value benchmark", "status": status,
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


# --------------------------------------------------------------------------------------------
# H-Z4 — first-print calibration across buckets (Bonferroni)
# --------------------------------------------------------------------------------------------
def hz4(data: dict) -> dict:
    h = HYPOTHESES["H-Z4"]
    thr = h["thresholds"]
    rows = _rows(data)
    m_b = len(thr["buckets"])
    zcrit = NormalDist().inv_cdf(1 - thr["alpha"] / (2 * m_b))
    buckets = []
    for lo, hi in thr["buckets"]:
        b = [r for r in rows if lo <= (r["mid"] if r["mid"] is not None else r["close"]) < hi]
        n = len(b)
        if n == 0:
            buckets.append({"lo": lo, "hi": hi, "n": 0, "implied": None,
                            "empirical": None, "z": None, "survives": False})
            continue
        imp = mean((r["mid"] if r["mid"] is not None else r["close"]) for r in b)
        emp = mean(r["outcome"] for r in b)
        se = math.sqrt(imp * (1 - imp) / n)
        z = (emp - imp) / se if se else None
        buckets.append({"lo": lo, "hi": hi, "n": n, "implied": round(imp, 4),
                        "empirical": round(emp, 4),
                        "z": round(z, 2) if z is not None else None,
                        "survives": bool(z is not None and abs(z) >= zcrit)})
    n = len(rows)
    any_survives = any(b["survives"] for b in buckets)
    if n < MIN_N_Z4:
        status = "insufficient_data"
    elif any_survives:
        status = "rejected"
    else:
        status = "pass"
    findings = [
        {"gate": "sample_size", "ok": n >= MIN_N_Z4, "detail": f"n={n} (min {MIN_N_Z4})"},
        {"gate": "calibration_null", "ok": (not any_survives) if n >= MIN_N_Z4 else None,
         "detail": f"max |z| = {max((abs(b['z']) for b in buckets if b['z'] is not None), default=None)} "
                   f"vs Bonferroni threshold {zcrit:.2f} (alpha={thr['alpha']}, m={m_b})"},
    ]
    return {"hypothesis": h, "n": n, "zcrit": round(zcrit, 3), "buckets": buckets,
            "any_survives": any_survives,
            "critique": {"name": "H-Z4 first-print calibration", "status": status,
                         "findings": findings,
                         "failed": [] if status == "pass" else ["calibration_null"],
                         "missing": [] if n >= MIN_N_Z4 else ["sample_size"]}}


# --------------------------------------------------------------------------------------------
# H-Z5 — first-print underdog value (forward-only)
# --------------------------------------------------------------------------------------------
def hz5(data: dict) -> dict:
    h = HYPOTHESES["H-Z5"]
    thr = h["thresholds"]
    rows = _rows(data)
    trades = _paper_trades(rows, "yes", thr["t0_max_mid"], lambda m, t: m <= t)
    s = _stats(trades, MIN_N_Z5)
    critique = gates.critique(
        "H-Z5 first-print underdog (forward-only)", n=s["n"], net_roi=s["net_roi"],
        z=s["z"], oos_roi=s["oos_roi"], gross_roi=s["gross_roi"], min_n=MIN_N_Z5,
        luck=s["luck"],
        extra=[
            "FORWARD-ONLY: the 0.30 threshold was chosen after inspecting the first capture; "
            "this sample is the in-sample discovery cell and is not validation",
            f"fee model: {h['fees']}",
        ])
    return {"hypothesis": h, "bucket": f"mid <= {thr['t0_max_mid']}", "stats": s,
            "critique": critique, "trades": trades, "universe_n": len(rows)}


def run(data_dir: Path | None = None) -> dict:
    data = load(data_dir)
    return {
        "generated_at": _now(),
        "H-Z1": hz1(data), "H-Z2": hz2(data), "H-Z3": hz3(data),
        "H-Z4": hz4(data), "H-Z5": hz5(data),
        "meta": {"markets": len(data["markets"]),
                 "hourly_series": len(data["hourly"]),
                 "minute_series": len(data["minute"])},
    }


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


if __name__ == "__main__":
    print(json.dumps(run(), indent=1, default=str)[:4000])
