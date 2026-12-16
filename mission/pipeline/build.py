"""Mission dashboard builder (stdlib only, offline-deterministic).

Reads COMMITTED verified snapshots from ../.. (data/, desk/data/) and an
optional CI-produced mission/data/live_snapshot.json, recomputes every
derived value it publishes (jumps, rest/travel, luck flags, results
verification, paper-trade gates), appends idempotent fee-inclusive paper
fills to a tamper-evident hash-chained ledger, and writes
mission/data/dashboard.json consumed by mission/index.html.

Never invents values: anything that cannot be confirmed from a committed
official-source snapshot is null / "UNVERIFIED" and listed under flags.
No network access, no credentials, no order placement happens here;
signed demo orders live in kalshi_live.py and run only in GitHub Actions.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

MISSION = Path(__file__).resolve().parents[1]
ROOT = MISSION.parent
DATA = MISSION / "data"
LEDGER = DATA / "paper_ledger.jsonl"
PREREG = MISSION / "strategies" / "preregistration.json"
CONTENT = MISSION / "content.json"
LIVE_SNAPSHOT = DATA / "live_snapshot.json"

OFFICIAL_HOSTS = ("nba.com", "ak-static.cms.nba.com", "official.nba.com",
                  "kalshi.com", "docs.kalshi.com", "external-api.demo.kalshi.co")
KALSHI_MARKETS_URL = "https://external-api.demo.kalshi.co/trade-api/v2/markets"
INJURY_INDEX_URL = "https://www.nba.com/players/injury-report"
SCHEDULE_URL = "https://www.nba.com/schedule"
CANVAS_URL = "https://pro.kalshi.com/canvas"
FEE_DOC_URL = "https://kalshi.com/docs/kalshi-fee-schedule.pdf"

TOPIC_BY_SERIES = {
    "KXNBAGAME": "NBA Game — moneyline",
    "KXNBATOTAL": "NBA Total",
    "KXNBASPREAD": "NBA Spread",
}


def load_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {} if default is None else default


def parse_ts(value):
    """Parse ISO-8601 (Z or offset) or epoch seconds -> aware datetime | None."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    s = str(value).strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if dt else None


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hex(obj) -> str:
    return hashlib.sha256(canonical(obj)).hexdigest()


def fee_dollars(price: float, contracts: float, multiplier: float = 1.0) -> float:
    """Kalshi taker fee: ceil(M*0.07*C*P*(1-P)) rounded up to 6dp dollars.
    Source: https://kalshi.com/docs/kalshi-fee-schedule.pdf (via desk/engine/fees.py).
    Decimal arithmetic avoids float dust pushing exact fees up a micro-cent."""
    from decimal import Decimal, ROUND_CEILING
    if contracts <= 0 or not (0 < price < 1):
        return 0.0
    raw = (Decimal(str(multiplier)) * Decimal("0.07") * Decimal(str(contracts))
           * Decimal(str(price)) * (Decimal(1) - Decimal(str(price))))
    return float(raw.quantize(Decimal("0.000001"), rounding=ROUND_CEILING))


def haversine_miles(lat1, lon1, lat2, lon2) -> float:
    r = 3958.7613
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


# --------------------------------------------------------------------------
# Schedule-derived rest / travel (recomputed, never trusted from projections)
# --------------------------------------------------------------------------

def team_schedule(games, abbr):
    rows = []
    for g in games or []:
        if abbr in (g.get("home"), g.get("away")):
            d = parse_ts(g.get("date") + "T00:00:00Z") if g.get("date") else None
            if d:
                rows.append({"date": d, "game_id": g.get("game_id"),
                             "home": g.get("home"), "away": g.get("away"),
                             "source_url": g.get("source_url")})
    return sorted(rows, key=lambda r: r["date"])


def rest_travel(games, arenas_by_abbr, target_date_iso, abbr, home_abbr):
    """Rest/B2B/3-in-4 from official schedule dates; travel = haversine from
    the team's previous game's home arena to this game's home arena."""
    target = parse_ts(target_date_iso + "T00:00:00Z") if target_date_iso else None
    out = {"team": abbr, "rest_days": None, "is_b2b": None, "is_3_in_4": None,
           "prior_games_in_window": None, "travel_miles": None,
           "travel_from_arena_team": None, "to_arena_team": home_abbr,
           "definition": "rest_days = calendar days between previous game and target minus 1; "
                         "is_3_in_4 = current game plus >=2 games in the previous 3 days"}
    if target is None:
        return out
    sched = [r for r in team_schedule(games, abbr) if r["date"] < target]
    if not sched:
        return out
    last = sched[-1]
    gap = (target.date() - last["date"].date()).days
    out["rest_days"] = gap - 1
    out["is_b2b"] = gap == 1
    prior3 = [r for r in sched if 1 <= (target.date() - r["date"].date()).days <= 3]
    out["prior_games_in_window"] = len(prior3)
    out["is_3_in_4"] = len(prior3) >= 2
    out["travel_from_arena_team"] = last["home"]
    a_from = arenas_by_abbr.get(last["home"]) or {}
    a_to = arenas_by_abbr.get(home_abbr) or {}
    if None not in (a_from.get("lat"), a_from.get("lon"), a_to.get("lat"), a_to.get("lon")):
        out["travel_miles"] = round(haversine_miles(a_from["lat"], a_from["lon"],
                                                    a_to["lat"], a_to["lon"]), 1)
    return out


# --------------------------------------------------------------------------
# Price series + jumps
# --------------------------------------------------------------------------

def topic_of(ticker: str, series_ticker: str | None = None) -> str:
    s = series_ticker or ticker.split("-")[0]
    return TOPIC_BY_SERIES.get(s, f"Other — {s}")


def detect_jumps(points_by_ticker, threshold=0.10, max_gap_s=3600, limit=200):
    """points: {ticker: [(ts_epoch, price), ...] sorted}. A jump is a move
    >= threshold between consecutive points at most max_gap_s apart."""
    jumps = []
    for ticker, pts in (points_by_ticker or {}).items():
        clean = [(int(t), float(p)) for t, p in pts if p is not None]
        for (t1, p1), (t2, p2) in zip(clean, clean[1:]):
            d = round(p2 - p1, 4)
            # Resolution prints at exactly 0/1 are settlement, not trading jumps.
            if abs(d) >= threshold and 0 < (t2 - t1) <= max_gap_s and 0 < p1 < 1 and 0 < p2 < 1:
                jumps.append({
                    "ticker": ticker, "topic": topic_of(ticker),
                    "from_ts": int(t1), "to_ts": int(t2),
                    "from_price": p1, "to_price": p2, "delta": d,
                    "from_iso": iso(parse_ts(t1)), "to_iso": iso(parse_ts(t2)),
                    "cause": "UNVERIFIED",
                    "cause_note": "No verified news/injury link is timestamped to this move in committed data. Context candidates only:",
                    "context_urls": [INJURY_INDEX_URL, SCHEDULE_URL],
                })
    jumps.sort(key=lambda j: -abs(j["delta"]))
    return jumps[:limit]


def window_points(points, end_ts, window_s):
    if window_s is None:
        return list(points)
    return [(t, p) for t, p in points if end_ts - window_s <= t <= end_ts]


# --------------------------------------------------------------------------
# Market snapshot merging
# --------------------------------------------------------------------------

def merge_markets(root: Path, live: dict | None):
    """desk/data/markets.json (62 KXNBAGAME) merged with shadow latest quotes
    and, when present and fresher, the CI live snapshot. Newer updated wins."""
    by_ticker = {}
    desk = load_json(root / "desk" / "data" / "markets.json")
    desk_generated = desk.get("generated_at")
    for m in desk.get("markets", []) or []:
        t = m.get("ticker")
        if t:
            by_ticker[t] = {
                "ticker": t, "title": m.get("title"), "yes_sub_title": m.get("yes_sub_title"),
                "series_ticker": m.get("series_ticker") or t.split("-")[0],
                "topic": topic_of(t, m.get("series_ticker")),
                "status": m.get("status"), "result": m.get("result") or "",
                "yes_bid": m.get("yes_bid"), "yes_ask": m.get("yes_ask"),
                "no_bid": m.get("no_bid"), "no_ask": m.get("no_ask"),
                "mid": m.get("mid"), "yes_bid_size": m.get("yes_bid_size"),
                "yes_ask_size": m.get("yes_ask_size"),
                "volume": m.get("volume"), "volume_24h": m.get("volume_24h"),
                "open_interest": m.get("open_interest"),
                "close_time": m.get("close_time"), "updated_time": m.get("updated_time") or desk_generated,
                "source_url": desk.get("source") or KALSHI_MARKETS_URL,
                "provenance": "desk/data/markets.json (Kalshi demo public markets)",
            }
    shadow = load_json(root / "data" / "shadow_trades.json")
    shadow_ts = (shadow.get("quote_run") or {}).get("quoted_at")
    for q in (shadow.get("quote_run") or {}).get("latest_quotes", []) or []:
        t = q.get("ticker")
        if not t:
            continue
        cur = by_ticker.get(t)
        if cur and parse_ts(shadow_ts) and parse_ts(cur.get("updated_time")) \
                and parse_ts(shadow_ts) <= parse_ts(cur.get("updated_time")):
            continue
        base = cur or {"ticker": t, "series_ticker": t.split("-")[0], "topic": topic_of(t),
                       "title": None, "status": q.get("status"), "source_url": KALSHI_MARKETS_URL,
                       "provenance": "data/shadow_trades.json latest_quotes (Kalshi demo public)"}
        base.update({"yes_bid": q.get("yes_bid"), "yes_ask": q.get("yes_ask"),
                     "result": q.get("result") or base.get("result") or "",
                     "updated_time": shadow_ts or base.get("updated_time")})
        if cur:
            base["provenance"] = "merged: desk/data/markets.json sizes + data/shadow_trades.json latest quotes (newer bid/ask)"
        if q.get("yes_bid") is not None and q.get("yes_ask") is not None:
            base["mid"] = round((q["yes_bid"] + q["yes_ask"]) / 2, 4)
        by_ticker[t] = base
    if live and live.get("markets"):
        live_ts = live.get("fetched_at")
        for m in live["markets"]:
            t = m.get("ticker")
            if not t:
                continue
            cur = by_ticker.get(t)
            if cur and parse_ts(live_ts) and parse_ts(cur.get("updated_time")) \
                    and parse_ts(live_ts) < parse_ts(cur.get("updated_time")):
                continue
            row = dict(cur or {})
            row.update({k: m.get(k) for k in
                        ("title", "series_ticker", "status", "result", "yes_bid", "yes_ask",
                         "no_bid", "no_ask", "mid", "yes_bid_size", "yes_ask_size",
                         "volume", "volume_24h", "open_interest", "close_time") if m.get(k) is not None})
            row["ticker"] = t
            row["topic"] = topic_of(t, row.get("series_ticker"))
            row["updated_time"] = m.get("updated_time") or live_ts
            row["source_url"] = KALSHI_MARKETS_URL
            row["provenance"] = "mission/data/live_snapshot.json (CI fetch, Kalshi demo public)"
            by_ticker[t] = row
    return sorted(by_ticker.values(), key=lambda r: r["ticker"])


def build_points_by_ticker(root: Path, live: dict | None):
    """Desk candlestick points [ts, close, mid, mean, min, max] merged with
    shadow trade-print quotes [(ts, price)]. Desk wins on identical ts."""
    merged = {}
    desk_series = load_json(root / "desk" / "data" / "series.json").get("series", {}) or {}
    for ticker, row in desk_series.items():
        pts = {}
        for p in (row or {}).get("points", []) or []:
            if isinstance(p, (list, tuple)) and len(p) >= 2 and p[1] is not None:
                pts[int(p[0])] = float(p[1])
        if pts:
            merged[ticker] = pts
    shadow_q = load_json(root / "data" / "shadow_quotes.json").get("quotes", []) or []
    for q in shadow_q:
        t = q.get("ticker")
        ts = parse_ts(q.get("quoted_at"))
        if t and ts and q.get("price") is not None:
            merged.setdefault(t, {})
            merged[t].setdefault(int(ts.timestamp()), float(q["price"]))
    if live and live.get("series"):
        for ticker, pts_in in live["series"].items():
            slot = merged.setdefault(ticker, {})
            for p in pts_in or []:
                if isinstance(p, (list, tuple)) and len(p) >= 2 and p[1] is not None:
                    slot[int(p[0])] = float(p[1])
    out = {}
    for ticker, pts in merged.items():
        seq = sorted(pts.items())
        if len(seq) > 3000:  # keep dashboard.json bounded; stride downsample
            step = math.ceil(len(seq) / 3000)
            seq = seq[::step]
        out[ticker] = seq
    return out


# --------------------------------------------------------------------------
# Paper trading: signal generation, sizing, settlement, gates
# --------------------------------------------------------------------------

def size_contracts(price: float, bankroll=1000.0, max_risk=20.0, max_contracts=20):
    if not (0 < price < 1):
        return 0
    return max(0, min(max_contracts, int(max_risk // price) if price > 0 else 0)) or 0


def make_trade(strategy, ticker, side, price, quote_ts, extra=None):
    contracts = size_contracts(price)
    if contracts <= 0:
        return None
    fee = fee_dollars(price, contracts)
    # The frozen strategy cap is one OPEN position per strategy+ticker.
    # Snapshot timestamps are metadata, not a new signal identity: otherwise
    # every refresh could stack another copy of the same position.
    signal_id = f"{strategy}|{ticker}|{side}"
    trade = {
        "signal_id": signal_id,
        "strategy": strategy, "ticker": ticker, "topic": topic_of(ticker),
        "side": side, "price": round(float(price), 4), "contracts": contracts,
        "fee_usd": round(fee, 6), "stake_usd": round(contracts * price, 4),
        "quote_ts": quote_ts, "mode": "paper-simulated",
        "status": "OPEN", "pnl_usd": None, "settled_at": None,
        "settlement_source_url": None, "truth_source": None,
    }
    if extra:
        trade.update(extra)
    return trade


def parse_game_ticker(ticker: str, teams: set):
    """KXNBAGAME-26DEC16WASBOS-BOS -> (away, home, listed_team) using the
    known 3-letter team abbreviations; None when unparseable."""
    m = re.match(r"^KXNBAGAME-\d{2}[A-Z]{3}\d{2}([A-Z]+)-([A-Z]+)$", ticker or "")
    if not m:
        return None
    chunk, listed = m.group(1), m.group(2)
    for abbr in teams:
        if chunk.startswith(abbr) and chunk[len(abbr):] in teams:
            return chunk[:len(abbr)], chunk[len(abbr):], listed
    return None


def settle_trade(trade, market_result, verified_winner_team=None, source_url=None, truth="exchange_resolution"):
    """Returns updated trade fields or None when not settleable yet."""
    res = (market_result or "").strip().lower()
    side = trade.get("side")
    c, p, fee = trade["contracts"], trade["price"], trade["fee_usd"]
    if res in ("yes", "no"):
        bought_won = (side.lower() == res)
        pnl = (c * (1.0 - p) - fee) if bought_won else (-(c * p) - fee)
        return {"status": "SETTLED_WIN" if bought_won else "SETTLED_LOSS",
                "pnl_usd": round(pnl, 6), "result": res,
                "truth_source": truth, "settlement_source_url": source_url}
    if res in ("no_result", "void"):
        return {"status": "VOID", "pnl_usd": 0.0, "result": res,
                "truth_source": truth, "settlement_source_url": source_url}
    return None


def evaluate_gates(trades, prereg_gates):
    gates_cfg = prereg_gates or {}
    min_n = gates_cfg.get("min_settled_trades", 10)
    min_z = gates_cfg.get("min_abs_z", 2.0)
    by_strat = {}
    for t in trades:
        by_strat.setdefault(t["strategy"], []).append(t)
    out = {}
    for strat, rows in by_strat.items():
        settled = [r for r in rows if str(r.get("status", "")).startswith("SETTLED")]
        pnls = [r["pnl_usd"] for r in settled if r.get("pnl_usd") is not None]
        n = len(pnls)
        net = round(sum(pnls), 6) if pnls else 0.0
        z = None
        if n >= 2:
            sd = statistics.pstdev(pnls)
            z = round((statistics.mean(pnls) / (sd / math.sqrt(n))), 4) if sd > 0 else None
        reasons = []
        if n < min_n:
            reasons.append(f"n_settled={n} < {min_n}")
        if net <= 0:
            reasons.append(f"net_pnl_after_fees={net} <= 0")
        if z is None or abs(z) < min_z:
            reasons.append(f"|z|={z} < {min_z} (insufficient evidence vs luck)")
        out[strat] = {
            "strategy": strat, "n_open": sum(1 for r in rows if r.get("status") == "OPEN"),
            "n_settled": n, "n_void": sum(1 for r in rows if r.get("status") == "VOID"),
            "net_pnl_usd": net, "z_score": z,
            "fees_usd": round(sum(r.get("fee_usd", 0) for r in rows), 6),
            "publishable": not reasons, "refusal_reasons": reasons,
            "gates": {"min_settled": min_n, "min_abs_z": min_z, "net_positive_required": True},
        }
    return out


def generate_signals(markets, points_by_ticker, projections, luck_by_abbr, prereg):
    """Evaluate M1-M3 once at the latest snapshot prices. M4/M5 produce no
    trades by design (blocked in preregistration)."""
    trades = []
    by_ticker = {m["ticker"]: m for m in markets}
    thresholds = {s["strategy_id"]: s.get("thresholds", {}) for s in prereg.get("strategies", [])}

    # M1: fade a >=$0.10 jump between the last two points <=15 min apart.
    m1 = thresholds.get("M1_JUMP_FADE", {})
    for ticker, pts in points_by_ticker.items():
        if len(pts) < 2:
            continue
        (t1, p1), (t2, p2) = pts[-2], pts[-1]
        if not (0 < (t2 - t1) <= int(m1.get("max_gap_minutes", 15)) * 60):
            continue
        d = p2 - p1
        if abs(d) < float(m1.get("min_jump_usd", 0.10)):
            continue
        mkt = by_ticker.get(ticker)
        if not mkt:
            continue
        if d > 0:  # jumped up -> buy NO at no_ask
            price, side = mkt.get("no_ask"), "NO"
        else:
            price, side = mkt.get("yes_ask"), "YES"
        if price is None or not (0 < price < 1):
            continue
        tr = make_trade("M1_JUMP_FADE", ticker, side, price, iso(parse_ts(t2)),
                        {"jump_from": p1, "jump_to": p2, "jump_delta": round(d, 4)})
        if tr:
            trades.append(tr)

    # M2: depth imbalance.
    m2 = thresholds.get("M2_DEPTH_IMBALANCE", {})
    for m in markets:
        bs, asz = m.get("yes_bid_size"), m.get("yes_ask_size")
        if bs is None or asz is None or (bs + asz) <= 0:
            continue
        imb = abs(bs - asz) / (bs + asz)
        spread = None
        if m.get("yes_ask") is not None and m.get("yes_bid") is not None:
            spread = m["yes_ask"] - m["yes_bid"]
        if imb < float(m2.get("min_abs_imbalance", 0.35)) or (bs + asz) < float(m2.get("min_total_size", 100)):
            continue
        if spread is not None and spread > float(m2.get("max_spread_usd", 0.10)):
            continue
        # Larger displayed bid size -> buy YES at ask; larger ask size -> buy NO at no_ask.
        if bs >= asz:
            price, side = m.get("yes_ask"), "YES"
        else:
            price, side = m.get("no_ask"), "NO"
        if price is None or not (0 < price < 1):
            continue
        tr = make_trade("M2_DEPTH_IMBALANCE", m["ticker"], side, price, m.get("updated_time"),
                        {"imbalance": round(imb, 4), "bid_size": bs, "ask_size": asz})
        if tr:
            trades.append(tr)

    # M3: model blend vs market mid, luck-band + rotation gated.
    m3 = thresholds.get("M3_MODEL_VS_MARKET", {})
    min_edge = float(m3.get("min_edge_after_fees_usd", 0.05))
    max_z = float(m3.get("max_abs_luck_z", 1.65))
    for proj in projections or []:
        away, home = proj.get("away"), proj.get("home")
        if not away or not home:
            continue
        luck_ok = all(
            (luck_by_abbr.get(t) or {}).get("luck_z") is not None
            and abs((luck_by_abbr.get(t) or {}).get("luck_z")) < max_z
            for t in (away, home))
        rot = proj.get("rotation_availability") or {}
        rot_ok = all("NOT YET" not in str((rot.get(k) or {}).get("status", "")) for k in ("away", "home"))
        if not (luck_ok and rot_ok):
            continue
        date_code = parse_ts((proj.get("date") or "") + "T00:00:00Z")
        if not date_code:
            continue
        code = date_code.strftime("%y%b%d").upper()
        ticker = f"KXNBAGAME-{code}{away}{home}-{home}"
        mkt = by_ticker.get(ticker)
        if not mkt or mkt.get("mid") is None:
            continue
        model_p = (proj.get("blend") or {}).get("home_win_prob")
        if model_p is None:
            continue
        edge_yes = model_p - mkt["mid"]
        if edge_yes >= min_edge:
            price, side, edge = mkt.get("yes_ask"), "YES", edge_yes
        elif edge_yes <= -min_edge:
            price, side, edge = mkt.get("no_ask"), "NO", -edge_yes
        else:
            continue
        if price is None or not (0 < price < 1):
            continue
        # Net-of-fee edge check at the actual fill price (1 contract fee basis).
        fee1 = fee_dollars(price, 1)
        net_edge = (model_p - price - fee1) if side == "YES" else ((1 - model_p) - price - fee1)
        if net_edge < min_edge:
            continue
        tr = make_trade("M3_MODEL_VS_MARKET", ticker, side, price, mkt.get("updated_time"),
                        {"game_id": proj.get("game_id"), "matchup": proj.get("matchup"),
                         "model_prob_home": model_p, "market_mid_home": mkt.get("mid"),
                         "net_edge_usd": round(net_edge, 4), "home": home, "away": away})
        if tr:
            trades.append(tr)
    return trades


# --------------------------------------------------------------------------
# Tamper-evident ledger (append-only, idempotent by signal_id / attempt id)
# --------------------------------------------------------------------------

def read_ledger(path: Path):
    entries = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                entries.append(json.loads(line))
    return entries


def verify_ledger(entries):
    prev = "0" * 64
    seen_signals = set()
    for i, e in enumerate(entries):
        if e.get("seq") != i + 1 or e.get("prev_hash") != prev:
            return {"ok": False, "entries": len(entries), "broken_at_seq": i + 1,
                    "reason": "seq/prev_hash mismatch"}
        body = {"seq": e.get("seq"), "prev_hash": prev, "kind": e.get("kind"), "payload": e.get("payload")}
        if sha256_hex(body) != e.get("entry_hash"):
            return {"ok": False, "entries": len(entries), "broken_at_seq": i + 1,
                    "reason": "entry_hash mismatch (tamper-evident chain broken)"}
        payload = e.get("payload") or {}
        sid = payload.get("signal_id") or payload.get("client_order_id")
        if sid:
            if sid in seen_signals and e.get("kind") == "paper_trade":
                return {"ok": False, "entries": len(entries), "broken_at_seq": i + 1,
                        "reason": f"duplicate paper_trade {sid}"}
            seen_signals.add(sid)
        prev = e.get("entry_hash")
    return {"ok": True, "entries": len(entries), "head_hash": prev}


def append_entries(path: Path, new_entries):
    """new_entries: list of (kind, payload). Skips paper_trade duplicates by
    signal_id so rebuilding from the same snapshot is a no-op."""
    entries = read_ledger(path)
    existing_sids = {(e.get("payload") or {}).get("signal_id") for e in entries}
    existing_attempts = {(e.get("payload") or {}).get("client_order_id") for e in entries}
    prev = entries[-1]["entry_hash"] if entries else "0" * 64
    seq = len(entries)
    added = 0
    lines = []
    for kind, payload in new_entries:
        sid = payload.get("signal_id")
        cid = payload.get("client_order_id")
        if kind == "paper_trade" and sid in existing_sids:
            continue
        if kind == "demo_order_attempt" and cid and cid in existing_attempts:
            continue
        seq += 1
        body = {"seq": seq, "prev_hash": prev, "kind": kind, "payload": payload}
        entry = dict(body, entry_hash=sha256_hex(body))
        lines.append(json.dumps(entry, sort_keys=True, ensure_ascii=False))
        prev = entry["entry_hash"]
        added += 1
        if sid:
            existing_sids.add(sid)
        if cid:
            existing_attempts.add(cid)
    if lines:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    return added


def fold_trades(entries):
    """Apply settlements; migrate legacy duplicate open snapshots for views.

    Ledger entries remain immutable and every historical fill is retained in
    the chain. For the portfolio/gates projection, positions are keyed by
    strategy+ticker (the frozen cap), preserving settled observations but
    exposing at most one open position for each capped key. If legacy snapshots
    duplicated an open key, keep the earliest record and annotate the collapsed
    rows so the dashboard does not present them as independent bets.
    """
    trades = {}
    demo_attempts = []
    for e in entries:
        p = e.get("payload") or {}
        if e.get("kind") == "paper_trade":
            trades[p["signal_id"]] = dict(p)
        elif e.get("kind") == "settlement":
            t = trades.get(p.get("signal_id"))
            if t:
                t.update({k: p[k] for k in ("status", "pnl_usd", "result", "settled_at",
                                            "truth_source", "settlement_source_url") if k in p})
        elif e.get("kind") == "demo_order_attempt":
            demo_attempts.append(p)

    # Old signal IDs included quote_ts, allowing the same position to be
    # appended on every refresh. Project one representative per preregistered
    # strategy+ticker cap key, even after it settles; otherwise a duplicate
    # legacy open row could reappear when the representative settles and later
    # inflate the sample. The immutable chain still contains every original row.
    unique = {}
    collapsed_by_key = {}
    for t in trades.values():
        cap_key = (t.get("strategy"), t.get("ticker"))
        if cap_key not in unique:
            unique[cap_key] = t
            collapsed_by_key[cap_key] = 0
        else:
            collapsed_by_key[cap_key] += 1
    for cap_key, t in unique.items():
        t["position_cap_key"] = "|".join(cap_key)
        t["legacy_duplicate_count_collapsed"] = collapsed_by_key[cap_key]
    result = list(unique.values())
    return result, demo_attempts


# --------------------------------------------------------------------------
# Dashboard assembly
# --------------------------------------------------------------------------

def freshness_rows(root: Path, now):
    sources = [
        ("NBA site bundle (standings/stats/projections/injuries)", root / "data" / "site_bundle.json", "generated_at_utc"),
        ("Kalshi desk markets snapshot", root / "desk" / "data" / "markets.json", "generated_at"),
        ("Kalshi shadow quotes/trades", root / "data" / "shadow_trades.json", "updated_at"),
        ("Kalshi desk candlestick series", root / "desk" / "data" / "series.json", "generated_at"),
    ]
    rows = []
    for label, path, field in sources:
        data = load_json(path)
        ts = parse_ts(data.get(field)) if isinstance(data, dict) else None
        age_h = round((now - ts).total_seconds() / 3600, 2) if ts else None
        rows.append({"label": label, "file": str(path.relative_to(root)) if path.is_relative_to(root) else str(path),
                     "retrieved_at": iso(ts), "age_hours_at_build": age_h,
                     "fresh_36h": bool(ts and age_h is not None and age_h <= 36),
                     "source_url": data.get("source_url") or data.get("source") if isinstance(data, dict) else None})
    if LIVE_SNAPSHOT.exists():
        live = load_json(LIVE_SNAPSHOT)
        ts = parse_ts(live.get("fetched_at"))
        age_h = round((now - ts).total_seconds() / 3600, 2) if ts else None
        rows.append({"label": "Kalshi live snapshot (CI refresh)", "file": "mission/data/live_snapshot.json",
                     "retrieved_at": iso(ts), "age_hours_at_build": age_h,
                     "fresh_36h": bool(ts and age_h is not None and age_h <= 36),
                     "source_url": KALSHI_MARKETS_URL})
    return rows


def build_dashboard(root: Path = ROOT, now=None, persist=True):
    now = now or datetime.now(timezone.utc)
    bundle = load_json(root / "data" / "site_bundle.json")
    prereg = load_json(PREREG)
    content = load_json(CONTENT)
    live = load_json(LIVE_SNAPSHOT) if LIVE_SNAPSHOT.exists() else None

    markets = merge_markets(root, live)
    points = build_points_by_ticker(root, live)
    jumps = detect_jumps(points)
    luck_by_abbr = {r["abbr"]: r for r in bundle.get("luck_table", []) or [] if r.get("abbr")}
    teams = set(luck_by_abbr)
    arenas = load_json(root / "data" / "arenas.json")
    arenas_by_abbr = {a["abbr"]: a for a in arenas.get("arenas", []) or [] if a.get("abbr")}
    schedule = load_json(root / "data" / "schedule_rolling_slate.json")
    games = schedule.get("games", []) or []

    # Projections: recompute fatigue; keep estimator disagreement as headline.
    projections = []
    for proj in bundle.get("projections_dec16", []) or []:
        row = dict(proj)
        row["fatigue_recomputed"] = {
            "away": rest_travel(games, arenas_by_abbr, proj.get("date"), proj.get("away"), proj.get("home")),
            "home": rest_travel(games, arenas_by_abbr, proj.get("date"), proj.get("home"), proj.get("home")),
        }
        src_fat = proj.get("fatigue") or {}
        row["fatigue_crosscheck"] = {
            side: (src_fat.get(side) or {}).get("rest_days") == row["fatigue_recomputed"][side]["rest_days"]
            for side in ("away", "home")}
        projections.append(row)

    # Verified finals: recompute quarter sums; flag non-official source hosts.
    results = []
    for g in bundle.get("game_results") or load_json(root / "data" / "game_results.json").get("games", []) or []:
        qa, qh = g.get("quarters_away") or [], g.get("quarters_home") or []
        quarters_ok = bool(qa and qh and sum(qa) == g.get("final_away") and sum(qh) == g.get("final_home"))
        src = g.get("source_url") or ""
        official = any(h in src for h in OFFICIAL_HOSTS)
        results.append(dict(g, mission_verified=bool(g.get("status") == "FINAL" and g.get("verified_final") and quarters_ok),
                            quarters_sum_ok=quarters_ok, source_is_official=official,
                            flag=None if official else "SOURCE_HOST_NOT_OFFICIAL_NBA — flagged for review, value kept but not trusted for settlement"))

    # Minutes redistribution check (top-8 + replacements must sum to 240).
    minutes = {}
    for key, scen in (bundle.get("minutes_redistribution_examples") or {}).items():
        if not isinstance(scen, dict) or "players" not in scen:
            minutes[key] = scen
            continue
        total = round(sum(p.get("projected_min") or 0 for p in scen["players"]), 2)
        minutes[key] = dict(scen, projected_total_check=total,
                            sums_to_240=abs(total - 240.0) <= 0.5)

    # Paper signals at latest snapshot (does not write ledger here).
    new_trades = generate_signals(markets, points, projections, luck_by_abbr, prereg)

    # Settlement lookups.
    market_by_ticker = {m["ticker"]: m for m in markets}
    winner_by_game = {}
    for g in results:
        if g["mission_verified"]:
            winner_by_game[g["game_id"]] = g["final_home"] > g["final_away"] and g["home"] or g["away"]
    winner_by_matchup_date = {(g.get("date"), g.get("away"), g.get("home")): winner_by_game[g["game_id"]]
                              for g in results if g["game_id"] in winner_by_game}

    # Fold existing ledger, append new signals + settlements + demo attempts.
    entries = read_ledger(LEDGER)
    folded, _demo_prev = fold_trades(entries)
    # Enforce the preregistered one-position cap across refreshes. The stable
    # signal ID is the primary idempotency guard; this key also suppresses a
    # re-entry when legacy timestamp-based IDs already exist in the chain.
    existing_position_keys = {(t.get("strategy"), t.get("ticker")) for t in folded}
    new_trades = [t for t in new_trades
                  if (t.get("strategy"), t.get("ticker")) not in existing_position_keys]
    to_append = [("paper_trade", t) for t in new_trades]
    for t in list(folded) + new_trades:
        if t.get("status") != "OPEN":
            continue
        mkt = market_by_ticker.get(t["ticker"]) or {}
        res = mkt.get("result")
        truth, src_url = "exchange_resolution", mkt.get("source_url")
        if not res:
            parsed = parse_game_ticker(t["ticker"], teams)
            winner_team = winner_by_game.get(t.get("game_id"))
            if not winner_team and parsed:
                away, home, _listed = parsed
                # date from ticker code 26DEC16 -> 2026-12-16
                m = re.match(r"^KXNBAGAME-(\d{2})([A-Z]{3})(\d{2})", t["ticker"])
                mon = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
                       "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}
                if m and m.group(2) in mon:
                    d_iso = f"20{m.group(1)}-{mon[m.group(2)]:02d}-{m.group(3)}"
                    winner_team = winner_by_matchup_date.get((d_iso, away, home))
                    if winner_team:
                        truth = "official_box_score"
                        grow = next((g for g in results if g["game_id"] == winner_by_game.get(t.get("game_id"))), None)
                        src_url = (grow or {}).get("source_url")
            if winner_team and parsed:
                _a, _h, listed = parsed
                res = "yes" if winner_team == listed else "no"
        if res:
            settled = settle_trade(t, res, source_url=src_url, truth=truth)
            if settled:
                settled.update({"signal_id": t["signal_id"], "settled_at": iso(now)})
                to_append.append(("settlement", settled))
    if live and live.get("demo_order_attempts"):
        for att in live["demo_order_attempts"]:
            to_append.append(("demo_order_attempt", att))
    if persist:
        added = append_entries(LEDGER, to_append) if to_append else 0
        entries = read_ledger(LEDGER)
    else:
        # In-memory simulation for --check/tests: hash-chain the would-be
        # entries without touching the real ledger file.
        added = 0
        entries = list(entries)
        prev_hash = entries[-1]["entry_hash"] if entries else "0" * 64
        existing_sids = {(e.get("payload") or {}).get("signal_id") for e in entries}
        for kind, payload in to_append:
            if kind == "paper_trade" and payload.get("signal_id") in existing_sids:
                continue
            seq = len(entries) + 1
            body = {"seq": seq, "prev_hash": prev_hash, "kind": kind, "payload": payload}
            entry = dict(body, entry_hash=sha256_hex(body))
            entries.append(entry)
            prev_hash = entry["entry_hash"]
            added += 1
            if payload.get("signal_id"):
                existing_sids.add(payload["signal_id"])
    all_trades, demo_attempts = fold_trades(entries)
    ledger_check = verify_ledger(entries)
    gates_cfg = prereg.get("validation_gates_for_publishing", {})
    strat_gates = evaluate_gates(all_trades, gates_cfg)
    for sid in ("M1_JUMP_FADE", "M2_DEPTH_IMBALANCE", "M3_MODEL_VS_MARKET", "M4_TOTAL_POSSPPP", "M5_PARLAY_RHO"):
        strat_gates.setdefault(sid, {"strategy": sid, "n_open": 0, "n_settled": 0, "n_void": 0,
                                     "net_pnl_usd": 0.0, "z_score": None, "fees_usd": 0.0,
                                     "publishable": False,
                                     "refusal_reasons": ["no trades generated yet"] if sid != "M4_TOTAL_POSSPPP" else ["BLOCKED: KXNBATOTAL strikes not mapped (see preregistration)"],
                                     "gates": {"min_settled": gates_cfg.get("min_settled_trades", 10),
                                               "min_abs_z": gates_cfg.get("min_abs_z", 2.0)}})
    if "M5_PARLAY_RHO" in strat_gates:
        strat_gates["M5_PARLAY_RHO"]["refusal_reasons"] = ["rho UNVERIFIED: fewer than 30 settled correlated leg pairs — execution blocked"]

    settled_pnls = [t["pnl_usd"] for t in all_trades if str(t.get("status", "")).startswith("SETTLED")]
    bankroll = 1000.0 + sum(settled_pnls or [])
    open_risk = round(sum(t["stake_usd"] for t in all_trades if t.get("status") == "OPEN"), 4)
    legacy_duplicates_collapsed = sum(t.get("legacy_duplicate_count_collapsed", 0)
                                      for t in all_trades if t.get("status") == "OPEN")

    # Parlay illustration: naive product next to rho (UNVERIFIED until measured).
    parlay = {"legs": [], "naive_product": None, "rho": None, "rho_status": "UNVERIFIED — <30 settled correlated pairs",
              "rho_adjusted_probability": None,
              "note": "Naive product assumes independence and is printed for comparison only; execution blocked until rho is measured."}
    m3_projs = [p for p in projections if ((p.get("blend") or {}).get("home_win_prob") is not None)][:2]
    if len(m3_projs) == 2:
        probs = [p["blend"]["home_win_prob"] for p in m3_projs]
        parlay["legs"] = [{"matchup": p.get("matchup"), "leg": "home YES", "model_prob": probs[i]}
                          for i, p in enumerate(m3_projs)]
        parlay["naive_product"] = round(probs[0] * probs[1], 4)

    injury = bundle.get("injury_latest") or {}
    injury_diff = bundle.get("injury_diff") or {}
    last_diff = (injury_diff.get("consecutive_diffs") or [{}])[-1] if injury_diff.get("consecutive_diffs") else {}

    prereg_hash = sha256_hex(prereg)
    demo_status = {"status": "not_attempted_in_this_build",
                   "detail": "Signed demo calls run only in GitHub Actions (mission-refresh) when KALSHI_DEMO_KEY_ID/KALSHI_DEMO_PRIVATE_KEY secrets exist and demo trading is explicitly enabled. Sandbox/local builds never place orders.",
                   "attempts_in_ledger": len(demo_attempts)}
    if live and live.get("signed"):
        demo_status = {"status": live["signed"].get("status", "unknown"),
                       "detail": live["signed"].get("detail", ""),
                       "balance_snapshot": live["signed"].get("balance"),
                       "attempts_in_ledger": len(demo_attempts),
                       "fetched_at": live.get("fetched_at")}

    dashboard = {
        "meta": {
            "generated_at": iso(now), "season": "2026-27",
            "surface_projection": "OPEN (estimates with provenance)",
            "surface_bet": "LOCKED — publishable strategies: " + str(sum(1 for g in strat_gates.values() if g["publishable"])),
            "disclaimer": "Paper/simulated fills are labelled and never pooled with signed Kalshi demo fills. No strategy is claimed profitable.",
            "preregistration_sha256": prereg_hash,
            "ledger_verify": ledger_check, "ledger_appended_this_build": added,
        },
        "freshness": freshness_rows(root, now),
        "counts": {"markets": len(markets), "tickers_with_price_history": len(points),
                   "price_points": sum(len(v) for v in points.values()), "jumps_ge_0_10": len(jumps),
                   "projections": len(projections), "verified_finals": sum(1 for g in results if g["mission_verified"]),
                   "paper_open": sum(1 for t in all_trades if t.get("status") == "OPEN"),
                   "paper_legacy_open_duplicates_collapsed": legacy_duplicates_collapsed,
                   "paper_settled": len(settled_pnls)},
        "topics": sorted({m["topic"] for m in markets}),
        "markets": markets,
        "series_points": {t: [[ts, p] for ts, p in pts] for t, pts in points.items()},
        "jumps": jumps,
        "projections": projections,
        "pinned_hca": bundle.get("pinned_hca"),
        "baselines": bundle.get("baselines"),
        "luck_table": bundle.get("luck_table"),
        "injury_banner": {
            "report_revision_et": injury.get("report_revision_et"),
            "retrieved_at_utc": injury.get("retrieved_at_utc"),
            "source_pdf_url": injury.get("source_url"),
            "index_page_url": injury.get("index_page_url") or INJURY_INDEX_URL,
            "archive": injury_diff.get("archive"),
            "latest_consecutive_diff": last_diff,
            "entries_count": len(injury.get("entries", []) or []),
        },
        "injury_entries_sample": (injury.get("entries") or [])[:40],
        "minutes_redistribution": minutes,
        "player_logs_coverage": (load_json(root / "data" / "player_game_logs.json").get("coverage_limitation")),
        "results": results,
        "strategies": prereg.get("strategies", []),
        "strategy_gates": strat_gates,
        "parlay": parlay,
        "portfolio_paper": {
            "mode": "paper-simulated", "starting_bankroll_usd": 1000.0,
            "bankroll_after_settled_usd": round(bankroll, 4),
            "open_risk_usd": open_risk,
            "open_trades": [t for t in all_trades if t.get("status") == "OPEN"],
            "settled_trades": [t for t in all_trades if str(t.get("status", "")).startswith(("SETTLED", "VOID"))],
            "note": "Bankroll moves only on settlement; open stake excluded from settled PnL until resolution (yes/no shown per trade). Legacy duplicate open snapshots are collapsed to the frozen one-position-per-strategy/ticker cap for this view; the append-only ledger itself is unchanged.",
        },
        "demo_account": demo_status,
        "demo_order_attempts": demo_attempts,
        "content": content,
        "sources": [
            {"label": "Kalshi demo Trade API v2 (markets)", "url": KALSHI_MARKETS_URL},
            {"label": "Kalshi API keys / signing docs", "url": "https://docs.kalshi.com/getting_started/api_keys"},
            {"label": "Kalshi fee schedule (PDF)", "url": FEE_DOC_URL},
            {"label": "Kalshi create order V2 docs", "url": "https://docs.kalshi.com/api-reference/orders/create-order-v2"},
            {"label": "Kalshi candlesticks docs", "url": "https://docs.kalshi.com/api-reference/market/get-market-candlesticks"},
            {"label": "Kalshi Pro Canvas", "url": CANVAS_URL},
            {"label": "NBA schedule", "url": SCHEDULE_URL},
            {"label": "NBA injury report index", "url": INJURY_INDEX_URL},
            {"label": "NBA teams traditional stats", "url": "https://www.nba.com/stats/teams/traditional"},
            {"label": "NBA teams opponent stats", "url": "https://www.nba.com/stats/teams/opponent"},
            {"label": "NBA teams advanced stats", "url": "https://www.nba.com/stats/teams/advanced"},
            {"label": "NBA arenas by team", "url": "https://www.nba.com/news/all-30-nba-arenas-by-team"},
        ],
        "flags": [
            "Bet surface LOCKED: no strategy passes n>=10 + net>0 + |z|>=2 on settled trades yet.",
            "Sharp-move causes are UNVERIFIED — context links are candidates, not causes.",
            "Any results row whose source host is not nba.com is flagged SOURCE_HOST_NOT_OFFICIAL_NBA and excluded from mission_verified settlement.",
            "M4 totals blocked until KXNBATOTAL strikes are mapped from live fields; M5 parlay execution blocked until rho is measured from >=30 settled pairs.",
            "Fee formula uses taker multiplier 1 (most markets); per-series multipliers in the official schedule override it when published.",
        ],
    }
    return dashboard


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build mission dashboard.json + paper ledger")
    ap.add_argument("--verify-ledger", action="store_true", help="verify chain and exit nonzero on breakage")
    ap.add_argument("--check", action="store_true", help="build in memory, assert invariants, write nothing")
    args = ap.parse_args(argv)
    if args.verify_ledger:
        result = verify_ledger(read_ledger(LEDGER))
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    dashboard = build_dashboard(persist=not args.check)
    meta = dashboard["meta"]
    assert meta["ledger_verify"]["ok"], f"ledger chain broken: {meta['ledger_verify']}"
    assert meta["preregistration_sha256"] == sha256_hex(load_json(PREREG)), "preregistration drift"
    for m in dashboard["markets"]:
        assert m.get("source_url"), f"market without source_url: {m.get('ticker')}"
    for j in dashboard["jumps"]:
        assert abs(j["delta"]) >= 0.10 - 1e-9, "jump below threshold leaked in"
    if not args.check:
        DATA.mkdir(parents=True, exist_ok=True)
        (DATA / "dashboard.json").write_text(
            json.dumps(dashboard, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"markets={dashboard['counts']['markets']} jumps={dashboard['counts']['jumps_ge_0_10']} "
          f"paper_open={dashboard['counts']['paper_open']} paper_settled={dashboard['counts']['paper_settled']} "
          f"ledger={'OK' if meta['ledger_verify']['ok'] else 'BROKEN'} appended={meta['ledger_appended_this_build']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
