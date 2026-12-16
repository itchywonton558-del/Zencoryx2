"""Shadow trader: automated SIMULATED trades against live Kalshi demo quotes.

End-to-end test loop for strategy hypotheses (no real funds, no orders sent):
fresh public quotes -> frozen-parameter signals -> fee-inclusive simulated
fills -> hash-chained ledger (entry_hash published at entry, before
settlement) -> settlement from the exchange's own resolution, cross-checked
against verified NBA finals when available -> performance report with
per-strategy sample gates and z-scores.

Strategies (frozen parameters — pre-registered in code, see STRATEGIES):
  SK1_JUMP_FADE      fade a >= $0.10 tick-to-tick jump when price is extreme
  SK2_DEPTH_IMBALANCE top-of-book depth skew -> direction
  SK3_MODEL_VALUE    two-estimator model probability vs executable price
                     (only when data/projections.json exists and joins to
                     the mapped game; idle otherwise — fail closed)
  SK4_LONGSHOT_EXTREME buy the longshot side at <= $0.10 under a +3c prior
                     (frozen at zero trades; see the measured-bias note below)
  SK5_FAV_LONGSHOT_CALIBRATION forward arm of the measured favourite-longshot
                     bias with demo-executable gates: buy the FAVOURITE side
                     when the longshot side is executable at <= $0.15, >= 2h
                     before close, 1 contract. Pre-registered in
                     strategies/prereg/SK5_fav_longshot_demo_calibration.json.

Every fill records strategy_id, category, model_prob, market price, fee and
the exact settlement rule, so results can be categorised and analysed.
Simulated only: KalshiDemo.place_order is never called from here.

Usage:
  python -m src.shadow_trader             # quote, trade, settle, report
  python -m src.shadow_trader --build-map # rebuild data/kalshi_series_map.json
  python -m src.shadow_trader --verify    # verify ledger chain only
"""
from __future__ import annotations
import argparse, hashlib, json, re, sys
from datetime import datetime, timezone
from pathlib import Path

from .util import now_iso, load_json, write_json
from .market import kalshi_taker_fee

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MAP_FILE = DATA / "kalshi_series_map.json"
TRADES_FILE = DATA / "shadow_trades.json"
QUOTES_FILE = DATA / "shadow_quotes.json"
PERF_FILE = DATA / "shadow_performance.json"

JUMP = 0.10                 # $0.10 sharp-move threshold (site-wide convention)
QUOTE_MAX_AGE_MIN = 45      # quotes older than this cannot open a position
MIN_BOOK_DEPTH = 1          # need visible depth to fill against
STARTING_BALANCE = 1000.0
RISK_FRAC = 0.02            # max 2% of balance at risk per trade (frozen)

# ---------------------------------------------------------------------------
# Frozen strategy definitions (pre-registration: signal + thresholds + universe
# + settlement rule — changing any of these requires a new strategy id).
# ---------------------------------------------------------------------------
STRATEGIES = {
    "SK1_JUMP_FADE": {
        "category": "single",
        "hypothesis": "A >=$0.10 adverse tick-to-tick move overshots; fading the move when price is extreme mean-reverts.",
        "universe": "mapped KXNBAGAME game-winner markets, active, book present",
        "thresholds": {"jump": JUMP, "yes_ask_max": 0.20, "yes_ask_min": 0.80,
                       "reversion_prior": 0.04},
        "settlement_rule": "Kalshi market result (yes/no) on the mapped binary; cross-checked vs verified NBA final when available.",
        "entry": "after |delta| >= 0.10 between consecutive yes_bid ticks: "
                 "delta <= -0.10 and yes_ask <= 0.20 -> BUY YES; "
                 "delta >= +0.10 and (1-yes_bid) <= 0.20 -> BUY NO",
        "model_prob": "yes: min(0.95, yes_ask + reversion_prior); "
                      "no: min(0.95, no_ask + reversion_prior)",
    },
    "SK2_DEPTH_IMBALANCE": {
        "category": "single",
        "hypothesis": "Top-of-book depth skew predicts short-horizon direction (informed flow imbalance).",
        "universe": "mapped KXNBAGAME game-winner markets with a live order book",
        "thresholds": {"imbalance_enter": 0.35, "prob_scale": 0.15,
                       "top_levels": 3},
        "settlement_rule": "Kalshi market result (yes/no) on the mapped binary; cross-checked vs verified NBA final when available.",
        "entry": "imbalance = (yes_depth - no_depth) / (yes_depth + no_depth) over "
                 "top 3 book levels; >= +0.35 -> BUY YES; <= -0.35 -> BUY NO",
        "model_prob": "0.5 + prob_scale * imbalance, capped [0.05, 0.95]",
    },
    "SK4_LONGSHOT_EXTREME": {
        "category": "single",
        "hypothesis": "Deep-longshot game-winner contracts (executable price <= $0.10) are mispriced relative to a fixed +3c longshot prior; tests whether the favourite-longshot bias appears on Kalshi NBA binaries after fees.",
        "universe": "mapped KXNBAGAME game-winner markets, active, book present, executable side price <= 0.10",
        "thresholds": {"max_entry_price": 0.10, "longshot_prior": 0.03},
        "settlement_rule": "Kalshi market result (yes/no) on the mapped binary; cross-checked vs verified NBA final when available.",
        "entry": "buy the side whose executable price (yes_ask, or 1-yes_bid for NO) is <= 0.10; "
                 "EV gate after taker fee with model_prob = price + longshot_prior must stay positive",
        "model_prob": "executable price + longshot_prior (frozen +0.03)",
        "multiple_testing_note": "tested simultaneously with SK1-SK3; per-strategy gates plus the disclosed strategy count apply",
    },
    "SK3_MODEL_VALUE": {
        "category": "single",
        "hypothesis": "The two-estimator NBA model beats the market when its probability differs from the executable price by >= 5c after fees.",
        "universe": "mapped games that join to data/projections.json (date + away/home set)",
        "thresholds": {"min_edge_cents": 0.05},
        "settlement_rule": "Kalshi market result (yes/no) on the mapped binary; cross-checked vs verified NBA final when available.",
        "entry": "model p(home wins) = mean(estimator_a, estimator_b) win_prob_home; "
                 "buy the side whose executable price is >= min_edge_cents below model prob, "
                 "only if EV after taker fee > 0",
        "model_prob": "two-estimator mean (disagreement reported alongside, never blended away)",
    },
    # Forward arm of the MEASURED favourite-longshot bias. The 0.15 threshold is
    # not a new discovery: data/backtest_h1.json measured it in-sample on 344
    # settled KXNBAGAME markets (longshot side settled YES 2.91% of the time;
    # BUY-NO net-of-fee ROI +3.62c/contract, net z=+2.711) BEFORE this file
    # existed. Only the executability gates differ from H1b, because the demo
    # order book cannot satisfy H1b's depth-50 gate and the model-edge gate needs
    # data/projections.json, which stays gated while the NBA feeds fail closed.
    # Pre-registration: strategies/prereg/SK5_fav_longshot_demo_calibration.json
    "SK5_FAV_LONGSHOT_CALIBRATION": {
        "category": "single",
        "hypothesis": "The favourite-longshot bias measured on 344 settled KXNBAGAME markets "
                      "persists forward: a side executable at <= $0.15 wins less often than its "
                      "price implies after taker fees, so buying the opposite (favourite) side is +EV.",
        "universe": "mapped KXNBAGAME markets, active, >= 2h before close, favourite side executable <= 0.93",
        "thresholds": {"longshot_max_price": 0.15, "fav_max_price": 0.93,
                       "min_hours_to_close": 2.0, "fav_win_prior": 0.9709,
                       "max_contracts": 1, "max_open_positions": 4},
        "settlement_rule": "Kalshi market result (yes/no) on the mapped binary; cross-checked vs verified NBA final when available.",
        "entry": "yes_ask <= 0.15 -> BUY NO at (1 - yes_bid); (1 - yes_bid) <= 0.15 -> BUY YES at yes_ask; "
                 "only when the favourite price is <= fav_max_price and EV after taker fee > 0",
        "model_prob": "fav_win_prior 0.9709 = measured non-longshot win rate in the <=0.15 band "
                      "(data/backtest_h1.json, IN-SAMPLE, declared; used only for the EV gate)",
        "multiple_testing_note": "tested alongside SK1-SK4; per-strategy gates plus the disclosed strategy count apply; "
                                 "SK5 cannot satisfy H1b's publication gate and never stands in for it",
        "max_contracts": 1,
        "max_open_positions": 4,
        # Addendum SK5-ADD-01 (written after the first two fills, disclosed):
        # the two tickers of a game event are complementary outcomes, so a
        # single event must never yield two open positions.
        "dedupe_by_event": True,
        "rule_version": "SK5-ADD-01",
    },
}
CATEGORIES = {"single": "single", "parlay": "parlay", "prop": "player-prop"}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _canonical(obj) -> str:
    """Canonical JSON identical to stable() in leaderboard.html.

    Deliberately NOT json.dumps for numbers: Python renders float 2.0 as
    "2.0" while JavaScript renders 2 — both sides use the shortest round-trip
    form instead (2.0/2 -> "2", 0.15 -> "0.15") so the hash chain verifies in
    the browser and in Python alike.
    """
    if obj is None:
        return "null"
    if isinstance(obj, bool):
        return "true" if obj else "false"
    if isinstance(obj, int):
        return str(obj)
    if isinstance(obj, float):
        r = repr(obj)
        return r[:-2] if r.endswith(".0") else r
    if isinstance(obj, str):
        return json.dumps(obj, ensure_ascii=False)
    if isinstance(obj, (list, tuple)):
        return "[" + ",".join(_canonical(x) for x in obj) + "]"
    if isinstance(obj, dict):
        return "{" + ",".join(
            json.dumps(str(k), ensure_ascii=False) + ":" + _canonical(obj[k])
            for k in sorted(obj, key=str)) + "}"
    return json.dumps(obj, ensure_ascii=False)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _event_date(event_ticker: str) -> str | None:
    m = re.match(r"KXNBAGAME-26([A-Z]{3})(\d{2})", event_ticker or "")
    if not m:
        return None
    month = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
             "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}[m.group(1)]
    return f"2026-{month:02d}-{m.group(2)}"


def _load_or(path, default):
    """Missing file -> default. Corrupt JSON raises (never silently reset
    the ledger)."""
    try:
        return load_json(path)
    except FileNotFoundError:
        return default


def _age_min(iso: str, now: datetime) -> float | None:
    try:
        t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return (now - t).total_seconds() / 60.0
    except Exception:
        return None


# ---------------------------------------------------------------------------
# map builder (live catalog x official schedule join)
# ---------------------------------------------------------------------------
def build_map(cli) -> dict:
    """Rebuild data/kalshi_series_map.json from the live demo catalog joined to
    the official schedule snapshot. Events that do not join are skipped and
    reported — nothing is inferred."""
    r = cli._pub("/events?series_ticker=KXNBAGAME&status=open&limit=50")
    if not r.get("ok"):
        raise RuntimeError(f"events fetch failed: {r.get('error')}")
    events_live = r["data"].get("events", [])
    sched = _load_or(DATA / "schedule_rolling_slate.json", {}) or {}
    by_key = {(g.get("date"), g.get("away"), g.get("home")): g
              for g in sched.get("games", [])}
    events, tickers, skipped = [], [], []
    for ev in events_live:
        et = ev.get("event_ticker", "")
        m = re.match(r"KXNBAGAME-26([A-Z]{3})(\d{2})([A-Z]{3})([A-Z]{3})$", et)
        if not m:
            skipped.append({"event_ticker": et, "reason": "ticker pattern unrecognised"})
            continue
        mon, dd, away, home = m.groups()
        try:
            date = f"2026-{[ 'JAN','FEB','MAR','APR','MAY','JUN','JUL','AUG','SEP','OCT','NOV','DEC' ].index(mon)+1:02d}-{dd}"
        except ValueError:
            skipped.append({"event_ticker": et, "reason": f"month {mon} unrecognised"})
            continue
        g = by_key.get((date, away, home))
        if not g:
            skipped.append({"event_ticker": et, "reason": "no official schedule join"})
            continue
        entry = {"event_ticker": et, "date": date, "away": away, "home": home,
                 "nba_source_url": g.get("source_url"), "nba_game_id": g.get("game_id"),
                 "nba_status_at_mapping": g.get("status"),
                 "markets": [{"ticker": f"{et}-{away}", "team": away, "role": "away"},
                             {"ticker": f"{et}-{home}", "team": home, "role": "home"}]}
        events.append(entry)
        tickers += [f"{et}-{away}", f"{et}-{home}"]
    out = {
        "dataset": "kalshi_demo_nba_market_map",
        "season": sched.get("season", "2026-27"),
        "series_ticker": "KXNBAGAME",
        "series_tickers": ["KXNBAGAME"],
        "retrieved_at": now_iso(),
        "source_url": r["url"],
        "schedule_join": {"file": "data/schedule_rolling_slate.json",
                          "source_url": sched.get("source_url"),
                          "retrieved_at_utc": sched.get("retrieved_at_utc"),
                          "method": "join on (date, away, home); set equality asserted; every row carries the official NBA game URL"},
        "market_ticker_verification": {
            "pattern": "<event_ticker>-<TEAM3>",
            "verified_against": "GET https://external-api.demo.kalshi.co/trade-api/v2/markets?event_ticker=KXNBAGAME-26DEC16SACOKC on 2026-12-16",
            "per_ticker_runtime_check": "each poll records ok=true/false per ticker; trader only uses ok=true markets",
        },
        "window": f"{min((e['date'] for e in events), default='n/a')} to {max((e['date'] for e in events), default='n/a')} (open, joinable events)",
        "events": events, "tickers": tickers,
        "skipped_events": skipped,
        "note": "Rebuilt by src/shadow_trader.py --build-map on the scheduled job; join failures are listed, never guessed.",
    }
    write_json(MAP_FILE, out)
    return out


# ---------------------------------------------------------------------------
# quotes
# ---------------------------------------------------------------------------
def fetch_quotes(cli, tickers):
    """Fresh public quotes for mapped tickers. Each entry carries ok flags so
    unverified tickers can never produce a trade."""
    now = now_iso()
    quotes = []
    for t in tickers:
        m = cli.market(t)
        b = cli.orderbook(t)
        q = {"ticker": t, "quoted_at": now, "market_ok": bool(m.get("ok")),
             "book_ok": bool(b.get("ok"))}
        if m.get("ok"):
            d = m["data"].get("market", {})
            q.update({
                "event_ticker": d.get("event_ticker"),
                "title": d.get("title"), "status": d.get("status"),
                "result": d.get("result") or "",
                "yes_bid": _f(d.get("yes_bid_dollars")), "yes_ask": _f(d.get("yes_ask_dollars")),
                "no_bid": _f(d.get("no_bid_dollars")), "no_ask": _f(d.get("no_ask_dollars")),
                "yes_ask_size": _f(d.get("yes_ask_size_fp")),
                "yes_bid_size": _f(d.get("yes_bid_size_fp")),
                "volume_24h": _f(d.get("volume_24h_fp")),
                "open_interest": _f(d.get("open_interest_fp")),
                "close_time": d.get("close_time"),
                "rules_primary": d.get("rules_primary"),
                "source_url": m["url"],
            })
        else:
            q["market_error"] = m.get("error")
        if b.get("ok"):
            q["book"] = b.get("book")
        else:
            q["book_error"] = b.get("error")
        quotes.append(q)
    return quotes


def quote_capture_problems(tickers, quotes):
    """Require a complete market-and-book snapshot before changing strategy state.

    Partial API success can bias a live forward test toward the contracts that
    happened to respond. A missing, duplicate, unexpected, failed, or malformed
    quote therefore aborts the run instead of creating a partial ledger sample.
    """
    expected = set(tickers)
    observed = [q.get("ticker") for q in quotes]
    observed_set = set(observed)
    problems = []

    missing = sorted(expected - observed_set)
    unexpected = sorted(t for t in observed_set - expected if t is not None)
    if missing:
        problems.append(f"missing quote rows: {', '.join(missing)}")
    if unexpected:
        problems.append(f"unexpected quote rows: {', '.join(unexpected)}")
    if len(observed) != len(observed_set):
        problems.append("duplicate ticker rows in quote response")
    if len(quotes) != len(expected):
        problems.append(f"quote row count {len(quotes)} does not match universe size {len(expected)}")

    for q in quotes:
        ticker = q.get("ticker") or "<missing ticker>"
        if not q.get("market_ok"):
            problems.append(f"{ticker}: market request failed ({q.get('market_error') or 'no error detail'})")
        elif not q.get("event_ticker") or q.get("status") is None:
            problems.append(f"{ticker}: market response missing event_ticker or status")
        if not q.get("book_ok"):
            problems.append(f"{ticker}: order-book request failed ({q.get('book_error') or 'no error detail'})")
    return problems


def _f(v):
    try:
        return float(v) if v is not None and v != "" else None
    except (TypeError, ValueError):
        return None


def _depth(book, side, levels=3):
    """Sum of visible size over the top `levels` of a ladder ([[price, count], ...])."""
    if not book:
        return 0.0
    ladder = book.get(side) or []
    total = 0.0
    for row in ladder[-levels:]:
        try:
            total += float(row[1])
        except (TypeError, ValueError, IndexError):
            continue
    return round(total, 2)


def _sk2_imbalance(q, levels=3):
    """SK2 depth imbalance for a quote, or None when no book is available."""
    if not q or not q.get("book_ok"):
        return None
    book = q.get("book") or {}
    yes_d = _depth(book, "yes_bids", levels)
    no_d = _depth(book, "no_bids", levels)
    if yes_d + no_d <= 0:
        return None
    return round((yes_d - no_d) / (yes_d + no_d), 4)


# ---------------------------------------------------------------------------
# ledger (hash chain; entry_hash published at entry, before settlement)
# ---------------------------------------------------------------------------
def _entry_hash(trade: dict) -> str:
    # Pre-settlement image: everything except hash bookkeeping and lifecycle
    # state (status flips to "settled" at settlement; the outcome itself is
    # bound by settlement_hash over the frozen entry_hash).
    pre = {k: v for k, v in trade.items()
           if k not in ("entry_hash", "prev_hash", "status",
                        "settlement", "settlement_hash")}
    return _sha(_canonical({"prev": trade.get("prev_hash", "genesis"), "trade": pre}))


def append_trade(book: dict, trade: dict) -> dict:
    trades = book.setdefault("trades", [])
    trade["prev_hash"] = trades[-1]["entry_hash"] if trades else "genesis"
    trade["entry_hash"] = _entry_hash(trade)
    trades.append(trade)
    book["chain_head"] = trade["entry_hash"]
    return trade


def settle_trade(book: dict, trade: dict, outcome_yes: bool, settlement: dict) -> None:
    payout = trade["contracts"] * 1.0 if (
        (trade["side"] == "yes") == outcome_yes) else 0.0
    pnl = round(payout - trade["cost"], 4)
    trade["settlement"] = {"outcome_yes": outcome_yes, "payout": round(payout, 4),
                           "pnl": pnl, **settlement}
    trade["status"] = "settled"
    trade["settlement_hash"] = _sha(_canonical(
        {"entry": trade["entry_hash"], "settlement": trade["settlement"]}))
    book["balance"] = round(book.get("balance", STARTING_BALANCE) + payout, 4)


def verify_chain(book: dict) -> dict:
    trades = book.get("trades", [])
    problems, prev = [], "genesis"
    for i, t in enumerate(trades):
        if not t.get("entry_hash"):
            problems.append(f"seq {i}: missing entry_hash (record not chain-managed)")
            prev = None
            continue
        if t.get("prev_hash") != prev:
            problems.append(f"seq {i}: prev_hash mismatch")
        if _entry_hash(t) != t.get("entry_hash"):
            problems.append(f"seq {i}: entry_hash mismatch (pre-settlement record altered)")
        if "settlement" in t:
            expect = _sha(_canonical({"entry": t["entry_hash"],
                                      "settlement": t["settlement"]}))
            if expect != t.get("settlement_hash"):
                problems.append(f"seq {i}: settlement_hash mismatch")
        prev = t.get("entry_hash")
    if trades and book.get("chain_head") != trades[-1].get("entry_hash"):
        problems.append("chain_head does not match last entry")
    return {"ok": not problems, "entries": len(trades), "problems": problems}


# ---------------------------------------------------------------------------
# signals
# ---------------------------------------------------------------------------
def signal_sk1(quotes_by_ticker, hist) -> list[dict]:
    """Fade a >= $0.10 jump when the new price is extreme."""
    th = STRATEGIES["SK1_JUMP_FADE"]["thresholds"]
    out = []
    for t, q in quotes_by_ticker.items():
        if not q.get("market_ok") or q.get("status") not in ("active", "open"):
            continue
        ticks = sorted((h for h in hist if h.get("ticker") == t),
                       key=lambda x: x.get("quoted_at", ""))[-2:]
        if len(ticks) < 2:
            continue
        delta = ticks[-1]["price"] - ticks[-2]["price"]
        if abs(delta) < JUMP or q.get("yes_ask") is None or q.get("yes_bid") is None:
            continue
        if delta <= -JUMP and q["yes_ask"] <= th["yes_ask_max"]:
            out.append({"strategy_id": "SK1_JUMP_FADE", "ticker": t, "side": "yes",
                        "model_prob": min(0.95, q["yes_ask"] + th["reversion_prior"]),
                        "detail": {"delta": round(delta, 4), "yes_ask": q["yes_ask"],
                                   "prior": th["reversion_prior"]}})
        elif delta >= JUMP and (1 - q["yes_bid"]) <= th["yes_ask_max"]:
            no_ask = round(1 - q["yes_bid"], 4)
            out.append({"strategy_id": "SK1_JUMP_FADE", "ticker": t, "side": "no",
                        "model_prob": min(0.95, no_ask + th["reversion_prior"]),
                        "detail": {"delta": round(delta, 4), "no_ask": no_ask,
                                   "prior": th["reversion_prior"]}})
    return out


def signal_sk2(quotes_by_ticker) -> list[dict]:
    """Top-of-book depth imbalance."""
    th = STRATEGIES["SK2_DEPTH_IMBALANCE"]["thresholds"]
    out = []
    for t, q in quotes_by_ticker.items():
        if not q.get("market_ok") or not q.get("book_ok") or q.get("status") not in ("active", "open"):
            continue
        book = q.get("book") or {}
        yes_d = _depth(book, "yes_bids", th["top_levels"])
        no_d = _depth(book, "no_bids", th["top_levels"])
        if yes_d + no_d <= 0:
            continue
        imb = (yes_d - no_d) / (yes_d + no_d)
        if abs(imb) < th["imbalance_enter"]:
            continue
        side = "yes" if imb > 0 else "no"
        q_yes = q.get("yes_ask") if side == "yes" else (
            round(1 - q["yes_bid"], 4) if q.get("yes_bid") is not None else None)
        if q_yes is None:
            continue
        model_p = max(0.05, min(0.95, 0.5 + th["prob_scale"] * imb))
        out.append({"strategy_id": "SK2_DEPTH_IMBALANCE", "ticker": t, "side": side,
                    "model_prob": round(model_p, 4),
                    "detail": {"imbalance": round(imb, 4), "yes_depth": yes_d,
                               "no_depth": no_d, "entry_price": q_yes}})
    return out


def signal_sk4(quotes_by_ticker) -> list[dict]:
    """Deep-longshot extreme: buy a side executable at <= $0.10 under the
    frozen longshot prior (tests favourite-longshot bias after fees)."""
    th = STRATEGIES["SK4_LONGSHOT_EXTREME"]["thresholds"]
    out = []
    for t, q in quotes_by_ticker.items():
        if not q.get("market_ok") or q.get("status") not in ("active", "open"):
            continue
        if q.get("yes_ask") is None or q.get("yes_bid") is None:
            continue
        if q["yes_ask"] <= th["max_entry_price"]:
            out.append({"strategy_id": "SK4_LONGSHOT_EXTREME", "ticker": t,
                        "side": "yes",
                        "model_prob": round(q["yes_ask"] + th["longshot_prior"], 4),
                        "detail": {"exec_price": q["yes_ask"],
                                   "prior": th["longshot_prior"]}})
        no_ask = round(1 - q["yes_bid"], 4)
        if no_ask <= th["max_entry_price"]:
            out.append({"strategy_id": "SK4_LONGSHOT_EXTREME", "ticker": t,
                        "side": "no",
                        "model_prob": round(no_ask + th["longshot_prior"], 4),
                        "detail": {"exec_price": no_ask,
                                   "prior": th["longshot_prior"]}})
    return out


def signal_sk3(quotes_by_ticker) -> list[dict]:
    """Model vs market value; idle until projections exist and join."""
    proj_file = DATA / "projections.json"
    if not proj_file.exists():
        return []
    proj = _load_or(proj_file, {}) or {}
    rows = proj.get("rows") or []
    if not rows:
        return []
    th = STRATEGIES["SK3_MODEL_VALUE"]["thresholds"]
    out = []
    for t, q in quotes_by_ticker.items():
        if not q.get("market_ok") or q.get("status") not in ("active", "open"):
            continue
        # recover event + team side from the ticker suffix
        m = re.match(r"(KXNBAGAME-\d{2}[A-Z]{3}\d{2}[A-Z]{3}[A-Z]{3})-([A-Z]{3})$", t)
        if not m:
            continue
        et, team = m.groups()
        date = _event_date(et)
        match = next((row for row in rows
                      if row.get("date") == date
                      and et.endswith((row.get("away") or "") + (row.get("home") or ""))),
                     None)
        if not match:
            continue
        if team not in (match.get("home"), match.get("away")):
            continue
        ea, eb = match.get("estimator_a") or {}, match.get("estimator_b") or {}
        if ea.get("win_prob_home") is None or eb.get("win_prob_home") is None:
            continue
        p_home = (ea["win_prob_home"] + eb["win_prob_home"]) / 2
        is_home = team == match.get("home")
        p_side = p_home if is_home else 1 - p_home
        exec_price = q.get("yes_ask")   # buying this team's YES
        if exec_price is None:
            continue
        edge = p_side - exec_price
        if edge < th["min_edge_cents"]:
            # also consider buying the opposite side (this team's NO)
            no_price = round(1 - (q.get("yes_bid") or 0), 4)
            p_other = 1 - p_side
            if q.get("yes_bid") is not None and (p_other - no_price) >= th["min_edge_cents"]:
                out.append({"strategy_id": "SK3_MODEL_VALUE", "ticker": t, "side": "no",
                            "model_prob": round(p_other, 4),
                            "detail": {"model_side_prob": round(p_other, 4),
                                       "exec_price": no_price,
                                       "edge": round(p_other - no_price, 4),
                                       "estimator_disagreement": match.get("disagreement_prob"),
                                       "game": f"{match.get('away')}@{match.get('home')} {date}"}})
            continue
        out.append({"strategy_id": "SK3_MODEL_VALUE", "ticker": t, "side": "yes",
                    "model_prob": round(p_side, 4),
                    "detail": {"model_side_prob": round(p_side, 4),
                               "exec_price": exec_price, "edge": round(edge, 4),
                               "estimator_disagreement": match.get("disagreement_prob"),
                               "game": f"{match.get('away')}@{match.get('home')} {date}"}})
    return out


def signal_sk5(quotes_by_ticker, now=None) -> list[dict]:
    """Forward arm of the measured favourite-longshot bias (pre-registered).

    Buys the FAVOURITE side when the longshot side is executable at <= $0.15,
    at least 2h before close, and the favourite price is <= $0.93. Demo-book
    executable gates (depth) are enforced in execute(); the frozen parameters
    live in STRATEGIES["SK5_FAV_LONGSHOT_CALIBRATION"] and in
    strategies/prereg/SK5_fav_longshot_demo_calibration.json.
    """
    th = STRATEGIES["SK5_FAV_LONGSHOT_CALIBRATION"]["thresholds"]
    now = now or datetime.now(timezone.utc)
    out = []
    for t, q in quotes_by_ticker.items():
        if not q.get("market_ok") or q.get("status") not in ("active", "open"):
            continue
        if q.get("yes_ask") is None or q.get("yes_bid") is None:
            continue
        # pre-tip window only: never open inside the last 2h before close
        close_h = _hours_to_close(q.get("close_time"), now)
        if close_h is None or close_h < th["min_hours_to_close"]:
            continue
        no_ask = round(1 - q["yes_bid"], 4)
        # case 1: YES is the longshot -> buy NO (the favourite)
        if q["yes_ask"] <= th["longshot_max_price"]:
            if no_ask <= th["fav_max_price"]:
                out.append({"strategy_id": "SK5_FAV_LONGSHOT_CALIBRATION", "ticker": t,
                            "side": "no",
                            "model_prob": th["fav_win_prior"],
                            "detail": {"longshot_side": "yes",
                                       "longshot_price": q["yes_ask"],
                                       "fav_price": no_ask,
                                       "hours_to_close": round(close_h, 2)}})
            continue
        # case 2: NO is the longshot -> buy YES (the favourite)
        if no_ask <= th["longshot_max_price"] and q["yes_ask"] <= th["fav_max_price"]:
            out.append({"strategy_id": "SK5_FAV_LONGSHOT_CALIBRATION", "ticker": t,
                        "side": "yes",
                        "model_prob": th["fav_win_prior"],
                        "detail": {"longshot_side": "no",
                                   "longshot_price": no_ask,
                                   "fav_price": q["yes_ask"],
                                   "hours_to_close": round(close_h, 2)}})
    return out


def _hours_to_close(close_time, now: datetime) -> float | None:
    """Hours from `now` to an ISO-8601 close_time; None when unparseable."""
    if not close_time or not isinstance(close_time, str):
        return None
    txt = close_time.strip().replace("Z", "+00:00")
    try:
        ts = datetime.fromisoformat(txt)
    except ValueError:
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return (ts - now).total_seconds() / 3600.0


# ---------------------------------------------------------------------------
# execution (simulated fills only)
# ---------------------------------------------------------------------------
def execute(book, signals, quotes_by_ticker, stats) -> list[dict]:
    placed = []
    open_keys = {(t.get("ticker"), t.get("strategy_id")) for t in book.get("trades", [])
                 if t.get("status") == "open"}
    open_by_strategy = {}
    open_events = {}
    for t in book.get("trades", []):
        if t.get("status") == "open":
            open_by_strategy[t["strategy_id"]] = open_by_strategy.get(t["strategy_id"], 0) + 1
            ev = t.get("event_ticker")
            if ev:
                open_events.setdefault(t["strategy_id"], set()).add(ev)
    now = datetime.now(timezone.utc)
    for s in signals:
        sid = s["strategy_id"]
        cfg = STRATEGIES.get(sid, {})
        st = stats.setdefault(sid, {"evaluated": 0, "traded": 0, "rejected": {}})
        st["evaluated"] += 1

        def reject(reason):
            st["rejected"][reason] = st["rejected"].get(reason, 0) + 1
            return None

        if (s["ticker"], sid) in open_keys:
            reject("open_position_exists")
            continue
        max_open = cfg.get("max_open_positions")
        if max_open is not None and open_by_strategy.get(sid, 0) >= max_open:
            reject("max_open_positions_reached")
            continue
        _q = quotes_by_ticker.get(s["ticker"]) or {}
        if cfg.get("dedupe_by_event") and _q.get("event_ticker") \
                and _q["event_ticker"] in open_events.get(sid, set()):
            reject("event_already_open")
            continue
        q = quotes_by_ticker.get(s["ticker"])
        if not q or not q.get("market_ok"):
            reject("market_not_verified")
            continue
        age = _age_min(q.get("quoted_at", ""), now)
        if age is None or age > QUOTE_MAX_AGE_MIN:
            reject("stale_quote")
            continue
        book_l = q.get("book") or {}
        # visible depth on the side we would cross
        if s["side"] == "yes":
            price = q.get("yes_ask")
            depth = _depth(book_l, "no_bids")   # NO bids == YES asks (sell side)
            if depth <= 0 and q.get("yes_ask_size"):
                depth = q["yes_ask_size"]
        else:
            price = round(1 - q["yes_bid"], 4) if q.get("yes_bid") is not None else None
            depth = _depth(book_l, "yes_bids")
            if depth <= 0 and q.get("yes_bid_size"):
                depth = q["yes_bid_size"]
        if price is None or price <= 0 or price >= 1:
            reject("invalid_price")
            continue
        if depth is None or depth < MIN_BOOK_DEPTH:
            reject("no_visible_depth")
            continue

        p = s["model_prob"]
        risk_budget = book.get("balance", STARTING_BALANCE) * RISK_FRAC
        contracts = int(risk_budget // price)
        contracts = min(contracts, int(depth))
        max_contracts = cfg.get("max_contracts")
        if max_contracts is not None:
            contracts = min(contracts, int(max_contracts))
        if contracts < 1:
            reject("size_below_1_after_caps")
            continue
        fee = kalshi_taker_fee(contracts, price)
        cost = round(contracts * price + fee, 4)
        ev = round(contracts * (p * (1 - price) - (1 - p) * price) - fee, 4)
        if ev <= 0:
            reject("non_positive_ev_after_fees")
            continue

        trade = {
            "strategy_id": sid, "category": STRATEGIES[sid]["category"],
            "ticker": s["ticker"], "event_ticker": q.get("event_ticker"),
            "market_title": q.get("title"), "side": s["side"],
            "contracts": contracts, "entry_price": price, "fee": fee, "cost": cost,
            "model_prob": p, "ev_at_entry": ev, "signal_detail": s.get("detail", {}),
            "settlement_rule": STRATEGIES[sid]["settlement_rule"],
            "quote_source_url": q.get("source_url"),
            "quote_age_min": round(age, 1),
            "entry_at": now_iso(), "status": "open", "mode": "shadow-simulated",
        }
        if cfg.get("rule_version"):
            trade["rule_version"] = cfg["rule_version"]
        append_trade(book, trade)
        book["balance"] = round(book.get("balance", STARTING_BALANCE) - cost, 4)
        open_keys.add((s["ticker"], sid))
        if q.get("event_ticker"):
            open_events.setdefault(sid, set()).add(q["event_ticker"])
        st["traded"] += 1
        placed.append(trade)
    return placed


# ---------------------------------------------------------------------------
# settlement (exchange result, cross-checked with verified NBA finals)
# ---------------------------------------------------------------------------
def nba_finals() -> dict:
    """(away,home) -> verified winner team from data/game_results.json."""
    f = DATA / "game_results.json"
    if not f.exists():
        return {}
    rows = (_load_or(f, {}) or {}).get("games") or []
    out = {}
    for g in rows:
        if g.get("verified_final") and g.get("status") == "FINAL":
            winner = g.get("away") if (g.get("final_away") or 0) > (g.get("final_home") or 0) else g.get("home")
            out[(g.get("away"), g.get("home"))] = {
                "winner": winner, "score": f"{g.get('final_away')}-{g.get('final_home')}",
                "source_url": g.get("source_url"), "game_id": g.get("game_id")}
    return out


def settle_all(book, quotes_by_ticker, map_events) -> int:
    finals = nba_finals()
    ev_by_ticker_role = {}
    for ev in map_events:
        for mk in ev.get("markets", []):
            ev_by_ticker_role[mk["ticker"]] = ev
    settled = 0
    for t in book.get("trades", []):
        if t.get("status") != "open":
            continue
        q = quotes_by_ticker.get(t["ticker"])
        if not q or not q.get("market_ok"):
            continue
        result = (q.get("result") or "").lower()
        status = (q.get("status") or "").lower()
        if result not in ("yes", "no") and status not in ("final", "settled", "expired"):
            continue
        if result not in ("yes", "no"):
            continue  # final without an explicit result: wait for explicit result
        outcome_yes = result == "yes"
        settlement = {
            "settled_at": now_iso(),
            "exchange_result": result,
            "settlement_source": "Kalshi demo market result",
            "settlement_source_url": q.get("source_url"),
            "exchange_rules": q.get("rules_primary"),
        }
        # cross-check against verified NBA final when available
        ev = ev_by_ticker_role.get(t["ticker"])
        if ev:
            nba = finals.get((ev.get("away"), ev.get("home")))
            if nba:
                expected_yes = (t["ticker"].endswith("-" + nba["winner"])) if nba.get("winner") else None
                settlement["nba_cross_check"] = {
                    "nba_winner": nba["winner"], "nba_score": nba["score"],
                    "nba_source_url": nba["source_url"],
                    "agrees_with_exchange": (expected_yes == outcome_yes) if expected_yes is not None else None,
                }
        settle_trade(book, t, outcome_yes, settlement)
        settled += 1
    return settled


# ---------------------------------------------------------------------------
# performance report
# ---------------------------------------------------------------------------
def _zscore(values):
    n = len(values)
    if n < 2:
        return None
    mu = sum(values) / n
    var = sum((v - mu) ** 2 for v in values) / (n - 1)
    if var <= 0:
        return None
    return round((mu / (var ** 0.5)) * (n ** 0.5), 2)


def build_report(book) -> dict:
    trades = book.get("trades", [])
    settled = [t for t in trades
               if t.get("status") == "settled" and t.get("settlement")]
    by_strategy, by_category = {}, {}
    for t in settled:
        s = t["strategy_id"]
        st = by_strategy.setdefault(s, {"settled": 0, "wins": 0, "pnl": 0.0, "fees": 0.0,
                                        "stakes": 0.0, "pnls": []})
        st["settled"] += 1
        st["wins"] += 1 if t["settlement"]["pnl"] > 0 else 0
        st["pnl"] = round(st["pnl"] + t["settlement"]["pnl"], 4)
        st["fees"] = round(st["fees"] + t["fee"], 4)
        st["stakes"] = round(st["stakes"] + t["cost"], 4)
        st["pnls"].append(t["settlement"]["pnl"])
        c = t["category"]
        ct = by_category.setdefault(c, {"settled": 0, "wins": 0, "pnl": 0.0})
        ct["settled"] += 1
        ct["wins"] += 1 if t["settlement"]["pnl"] > 0 else 0
        ct["pnl"] = round(ct["pnl"] + t["settlement"]["pnl"], 4)
    for s, st in by_strategy.items():
        st["hit_rate"] = round(st["wins"] / st["settled"], 3) if st["settled"] else None
        st["z_score"] = _zscore(st.pop("pnls"))
        st["z_note"] = ("|z| >= 2 needed before any publishable claim; "
                        "n < 10 = insufficient sample regardless of z")
        st["publishable"] = bool(st["settled"] >= 10 and st["z_score"] is not None
                                 and abs(st["z_score"]) >= 2 and st["pnl"] > 0)
        st["gates"] = {"min_10_settled": st["settled"] >= 10,
                       "z_at_least_2": st["z_score"] is not None and abs(st["z_score"]) >= 2,
                       "positive_net": st["pnl"] > 0}

    # equity path in settlement order
    equity, path, peak, maxdd = book.get("balance", STARTING_BALANCE), [], 0.0, 0.0
    # reconstruct: start from final balance, walk backwards is fragile; rebuild forward
    start = book.get("starting_balance", STARTING_BALANCE)
    running = start
    path.append(round(running, 2))
    for t in sorted(settled, key=lambda x: x.get("settlement", {}).get("settled_at", "")):
        running += t["settlement"]["pnl"]
        path.append(round(running, 2))
    for v in path:
        peak = max(peak, v)
        maxdd = max(maxdd, peak - v)

    # attempts / rejections
    attempts = book.get("attempts", {})

    # calibration for SK3 (only meaningful with settled SK3 trades)
    sk3 = [t for t in settled if t["strategy_id"] == "SK3_MODEL_VALUE"]
    calibration = None
    if sk3:
        bins = {}
        for t in sk3:
            b = round(t["model_prob"] * 10) / 10
            o = 1.0 if ((t["side"] == "yes") == t["settlement"]["outcome_yes"]) else 0.0
            agg = bins.setdefault(b, {"n": 0, "out": 0.0, "p": 0.0})
            agg["n"] += 1; agg["out"] += o; agg["p"] += t["model_prob"]
        calibration = [{"bucket": b, "n": a["n"],
                        "mean_model_prob": round(a["p"] / a["n"], 3),
                        "realized_rate": round(a["out"] / a["n"], 3)}
                       for b, a in sorted(bins.items())]

    flags = []
    for s, st in by_strategy.items():
        if st["settled"] < 10:
            flags.append(f"{s}: only {st['settled']} settled trade(s) — sample below publishable minimum (10); treat all results as provisional.")
        elif st["z_score"] is None or abs(st["z_score"]) < 2:
            flags.append(f"{s}: |z| < 2 (or undefined) — results are within the noise band; no publishable claim.")
    if not settled:
        flags.append("No settled trades yet — performance cannot be evaluated until mapped markets resolve.")
    for s in STRATEGIES:
        if s not in by_strategy and s == "SK3_MODEL_VALUE":
            flags.append("SK3_MODEL_VALUE idle until data/projections.json exists (NBA feed gates currently failing) — fail closed, nothing invented.")
    flags.append("Five single-game strategies (SK1-SK5) are tested simultaneously — multiple-testing is disclosed; per-strategy n>=10 and |z|>=2 gates apply before any publishable claim.")
    flags.append("SK5_FAV_LONGSHOT_CALIBRATION is a FORWARD arm of the measured favourite-longshot bias "
                 "(data/backtest_h1.json, n=344, in-sample, net z=+2.711 before this arm existed). Its "
                 "prior is in-sample by construction; only forward settled results may be cited, and its "
                 "results can never be used to claim H1b passed. Pre-registration: "
                 "strategies/prereg/SK5_fav_longshot_demo_calibration.json.")
    flags.append("SK5 pre-addendum fills: 2 positions were opened at 15:56:42Z on one event "
                 "(KXNBAGAME-26DEC16MILHOU, both complementary tickers, the same 'HOU wins' outcome) "
                 "because execute() deduped per ticker, not per event. Disclosed in addendum SK5-ADD-01; "
                 "the event-dedupe rule applies to every fill after it. Both fills count toward SK5 n.")
    flags.append("SK4_LONGSHOT_EXTREME buys the longshot with a +3c prior, which points the opposite way "
                 "from the measured bias in data/backtest_h1.json (longshot side settled YES 2.91% at mean "
                 "price 4.37%). SK4 stays frozen at its original thresholds; if it ever fires its results "
                 "should be read as a bias-direction test, not an edge claim.")
    flags.append("Parlay (S3) and player-prop combo (S4) execution remains blocked: needs measured rho from settled samples and mapped combo/prop markets — see strategy.html.")
    flags.append("Shadow mode: simulated fills against live demo quotes; no orders are sent to the exchange and no demo-account credentials are used.")

    return {
        "generated_at": now_iso(),
        "mode": "shadow-simulated",
        "starting_balance": book.get("starting_balance", STARTING_BALANCE),
        "balance": book.get("balance"),
        "open_trades": sum(1 for t in trades if t.get("status") == "open"),
        "settled_trades": len(settled),
        "total_pnl": round(sum(t["settlement"]["pnl"] for t in settled), 4),
        "total_fees": round(sum(t.get("fee", 0) for t in trades), 4),
        "equity_path": path, "max_drawdown": round(maxdd, 2),
        "equity_path_note": "settled PnL only, in settlement order (open-position cost is excluded until settlement); balance includes open-position cost",
        "by_strategy": by_strategy, "by_category": by_category,
        "signal_attempts": attempts,
        "calibration_sk3": calibration,
        "ledger_verify": verify_chain(book),
        "flags": flags,
        "source_urls": {
            "kalshi_demo_api": "https://external-api.demo.kalshi.co/trade-api/v2",
            "kalshi_fee_schedule": "https://docs.kalshi.com/trading/fees",
            "nba_schedule": "https://www.nba.com/schedule",
            "nba_injury_report": "https://official.nba.com/nba-injury-report/",
        },
    }


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def _load_quotes_history():
    if QUOTES_FILE.exists():
        return (_load_or(QUOTES_FILE, {}) or {}).get("quotes", [])
    return []


def merge_trade_prints(hist, prints, cap=30000):
    """Merge public trade prints into quote history, deduped by trade_id.

    Prints give second-level price detail between poll snapshots; snapshot
    entries (no id) are always kept. Returns (merged, n_new, n_dup)."""
    seen = {h.get("id") for h in hist if h.get("id")}
    merged = list(hist)
    n_new = n_dup = 0
    for p in prints:
        pid = p.get("id")
        if pid and pid in seen:
            n_dup += 1
            continue
        if pid:
            seen.add(pid)
        merged.append(p)
        n_new += 1
    merged.sort(key=lambda x: x.get("quoted_at", ""))
    return merged[-cap:], n_new, n_dup


def fetch_trade_prints(cli, tickers, limit=100):
    """Recent executed trades per ticker from the public demo endpoint."""
    prints = []
    for t in tickers:
        r = cli._pub(f"/markets/trades?ticker={t}&limit={limit}")
        if not r.get("ok"):
            continue
        for tr in (r["data"].get("trades") or []):
            price = _f(tr.get("yes_price_dollars"))
            if price is None:
                continue
            prints.append({"ticker": tr.get("ticker", t), "price": price,
                           "quoted_at": tr.get("created_time"),
                           "id": tr.get("trade_id"), "src": "trade-print"})
    return prints


def run(build=False, verify_only=False):
    map_cfg = _load_or(MAP_FILE, {}) or {}
    if verify_only:
        book = _load_or(TRADES_FILE, None) or {"starting_balance": STARTING_BALANCE,
                                          "balance": STARTING_BALANCE, "trades": []}
        return verify_chain(book)

    from .kalshi_client import KalshiDemo
    cli = KalshiDemo()

    if build:
        map_cfg = build_map(cli)
        print(f"map: {len(map_cfg.get('events', []))} events, "
              f"{len(map_cfg.get('tickers', []))} tickers, "
              f"{len(map_cfg.get('skipped_events', []))} skipped")

    tickers = map_cfg.get("tickers", [])
    if not tickers:
        print("no mapped tickers — run --build-map or populate data/kalshi_series_map.json")
        return 1

    quotes = fetch_quotes(cli, tickers)
    capture_problems = quote_capture_problems(tickers, quotes)
    if capture_problems:
        summary = (f"shadow quote capture gate failed ({len(capture_problems)} issue(s)); "
                   "refusing partial strategy run")
        print(f"::error::{summary}")
        for problem in capture_problems:
            print(f"::error::shadow capture detail: {problem}")
        print("No quote-history, trade-ledger, settlement, or performance artifacts were written.")
        return 2
    quotes_by_ticker = {q["ticker"]: q for q in quotes}

    # append quote history (bounded) for jump detection: poll snapshots +
    # dense public trade prints (second-level detail between snapshots)
    hist = _load_quotes_history()
    for q in quotes:
        if q.get("market_ok") and q.get("yes_bid") is not None:
            hist.append({"ticker": q["ticker"], "price": q["yes_bid"],
                         "quoted_at": q["quoted_at"], "src": "snapshot"})
    prints = fetch_trade_prints(cli, tickers)
    hist, n_new_prints, n_dup_prints = merge_trade_prints(hist, prints)
    write_json(QUOTES_FILE, {"quotes": hist[-30000:],
                             "source_url": "https://external-api.demo.kalshi.co/trade-api/v2",
                             "updated_at": now_iso(),
                             "note": "yes prices from shadow-trader snapshot polls + public trade prints (src=trade-print); used for jump detection"})

    book = _load_or(TRADES_FILE, None) or {
        "starting_balance": STARTING_BALANCE, "balance": STARTING_BALANCE,
        "trades": [], "chain_head": None, "attempts": {},
        "note": "Simulated (shadow) trades against live Kalshi demo quotes. No orders are sent."}

    # signals
    signals = (signal_sk1(quotes_by_ticker, hist)
               + signal_sk2(quotes_by_ticker)
               + signal_sk3(quotes_by_ticker)
               + signal_sk4(quotes_by_ticker)
               + signal_sk5(quotes_by_ticker))
    sig_counts = {}
    for s in signals:
        sig_counts[s["strategy_id"]] = sig_counts.get(s["strategy_id"], 0) + 1
    placed = execute(book, signals, quotes_by_ticker, book.setdefault("attempts", {}))
    settled = settle_all(book, quotes_by_ticker, map_cfg.get("events", []))

    book["updated_at"] = now_iso()
    book["quote_run"] = {"quoted_at": now_iso(), "tickers": len(tickers),
                         "markets_ok": sum(1 for q in quotes if q.get("market_ok")),
                         "books_ok": sum(1 for q in quotes if q.get("book_ok")),
                         "signals": sig_counts,
                         "trade_prints_new": n_new_prints,
                         "trade_prints_duplicate": n_dup_prints,
                         "history_entries": len(hist),
                         "latest_quotes": [
                             {"ticker": q["ticker"], "status": q.get("status"),
                              "yes_bid": q.get("yes_bid"), "yes_ask": q.get("yes_ask"),
                              "result": q.get("result"),
                              "sk2_imbalance": _sk2_imbalance(q)}
                             for q in quotes if q.get("market_ok")]}
    write_json(TRADES_FILE, book)
    report = build_report(book)
    write_json(PERF_FILE, report)

    print(f"quotes: {book['quote_run']['markets_ok']}/{len(tickers)} markets ok, "
          f"{book['quote_run']['books_ok']} books ok | signals: {len(signals)} | "
          f"placed: {len(placed)} | settled: {settled} | "
          f"balance: {book['balance']} | chain: {verify_chain(book)['ok']}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Shadow trader (simulated Kalshi demo strategy tests)")
    ap.add_argument("--build-map", action="store_true", help="rebuild ticker map from live catalog")
    ap.add_argument("--verify", action="store_true", help="verify ledger hash chain only")
    args = ap.parse_args(argv)
    if args.verify:
        res = run(verify_only=True)
        print(json.dumps(res, indent=1))
        return 0 if res.get("ok") else 1
    return run(build=args.build_map)


if __name__ == "__main__":
    sys.exit(main())
