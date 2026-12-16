#!/usr/bin/env python3
"""End-to-end DEMO execution engine for the Kalshi demo account (play money).

This is the executor the project was missing: every other surface in the repo
simulates fills against live quotes; this tool sends SIGNED orders to the
Kalshi demo exchange, reconciles the account's own fills/settlements back into
a tamper-evident ledger, and publishes fee-inclusive performance per strategy.

Flow (one `all` run = one cycle of the scheduled chain):

  probe        authenticated GET /portfolio/balance -> data/demo/auth_probe.json
               (exit 0 auth ok, 2 no credential, 3 auth rejected)
  self-test    place a 1-contract limit order far from the touch and cancel it
               immediately: discovers which order route the demo exchange
               accepts (v2 /portfolio/events/orders first, legacy
               /portfolio/orders as fallback) and proves Ed25519 POST signing
               end-to-end. Cooldown 6h. Never intended to fill.
  cycle        discover open KXNBAGAME markets -> fresh quotes + trade prints
               -> FROZEN signals only (SK1-SK4 reused verbatim from
               src/shadow_trader.py; H1b implemented from its frozen
               pre-registration file) -> gate (freshness, depth, EV after
               fees, disagreement, config exposure caps) -> hash the pick into
               the ledger BEFORE the order (pre-tip publish) -> submit the demo
               order -> record the verbatim exchange response.
  settle       pull the account's own orders/fills/positions/settlements,
               match them to ledger picks by client_order_id, compute realized
               PnL with ACTUAL exchange fees, cross-check the winner against
               the market result and (when available) the verified NBA final,
               append the settlement entry to the ledger, append an equity
               point (account balance + portfolio value).
  report       per-strategy / per-category performance with z-scores against
               the break-even null, publish gates (n>=10, |z|>=2), multiple-
               testing disclosure, and data/demo/dashboard.json for the page.

Safety rails (all frozen, none tunable at runtime):
  * demo environment only (KALSHI_BASE_URL must be a demo host or the run
    aborts before any order);
  * strategies/config.json caps: max_contracts_per_trade,
    max_open_exposure_cents, max_trades_per_run, auto_place_demo_orders;
  * no duplicate open pick per (ticker, strategy) from the ledger AND no
    re-buy of a ticker that already holds an account position;
  * every order carries a unique client_order_id recorded pre-tip, so a
    retry can never double the same pick;
  * the credential is read ONLY from the environment (workflow_dispatch
    input -> masked env var in CI); no key material is ever written to any
    repository file by this tool.

Usage:
  python tools/demo_trader.py probe|self-test|cycle|settle|report|all
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.market import kalshi_taker_fee  # stdlib-only math (fee model)
from src import shadow_trader as ST  # frozen SK1-SK4 signal definitions (read-only reuse)
from tools.estimators import estimate_game, load_results  # two independent estimators

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO_DIR = os.path.join(ROOT, "data", "demo")
TICKS_PATH = os.path.join(DEMO_DIR, "ticks.jsonl")
LEDGER_PATH = os.path.join(DEMO_DIR, "ledger.jsonl")
TRADES_PATH = os.path.join(DEMO_DIR, "trades.json")
EQUITY_PATH = os.path.join(DEMO_DIR, "equity.json")
PERF_PATH = os.path.join(DEMO_DIR, "performance.json")
DASH_PATH = os.path.join(DEMO_DIR, "dashboard.json")
ROUTE_PATH = os.path.join(DEMO_DIR, "route.json")
AUTH_PATH = os.path.join(DEMO_DIR, "auth_probe.json")
SELFTEST_PATH = os.path.join(DEMO_DIR, "self_test.json")
LASTRUN_PATH = os.path.join(DEMO_DIR, "last_run.json")
SOURCES_PATH = os.path.join(DEMO_DIR, "sources.json")
CONFIG_PATH = os.path.join(ROOT, "strategies", "config.json")
NBAREF_SCHEDULE = os.path.join(ROOT, "nbaref", "data", "schedule.json")
NBAREF_RESULTS = os.path.join(ROOT, "nbaref", "data", "results.json")

DEMO_HOSTS = ("demo.kalshi.co", "demo-api.kalshi.co")  # hard guard: demo only
START_EQUITY_CENTS = 100_000  # paper-equity anchor for the risk budget
QUOTE_MAX_AGE_MIN = ST.QUOTE_MAX_AGE_MIN  # 45, frozen with the SK strategies
MIN_BOOK_DEPTH = ST.MIN_BOOK_DEPTH
RISK_FRAC = ST.RISK_FRAC
# Bounded tick history: jump detection only needs the recent session, and this
# file is committed every hop — 10k rows (~1.5 MB) keeps chain git growth sane.
MAX_TICKS = 10_000
SELFTEST_COOLDOWN_MIN = 360
DEFAULT_CADENCE_NOTE = "seeded by session arena/db025dd8-zencoryx2"

# Multiple-testing disclosure: these are the strategies this executor can fire.
TESTED_FAMILY = ["SK1_JUMP_FADE", "SK2_DEPTH_IMBALANCE", "SK3_MODEL_VALUE",
                 "SK4_LONGSHOT_EXTREME", "H1B_FAV_LONGSHOT_015"]

MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
          "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
EVENT_RE = re.compile(r"KXNBAGAME-26([A-Z]{3})(\d{2})([A-Z]{3})([A-Z]{3})$")
MARKET_RE = re.compile(r"(KXNBAGAME-\d{2}[A-Z]{3}\d{2}[A-Z]{3}[A-Z]{3})-([A-Z]{3})$")


# ---------------------------------------------------------------- helpers
def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json(path: str, default: Any = None) -> Any:
    if not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (ValueError, OSError):
        return default


def write_json(path: str, obj: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def append_jsonl(path: str, row: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")


def read_jsonl(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def signed_client():
    """Lazily construct the signed Kalshi client (requests + cryptography).

    Imported lazily so unit tests and the stdlib-only CI job can import this
    module without `requests` installed (CI installs cryptography+pytest only).
    """
    from kalshi.client import KalshiClient  # noqa: PLC0415 - lazy on purpose
    return KalshiClient()


def public_cli():
    """Public (unsigned) demo client used for quotes/prints/events."""
    from src.kalshi_client import KalshiDemo  # noqa: PLC0415 - lazy on purpose
    return KalshiDemo()


def guard_demo_base(base_url: str) -> None:
    if not any(h in (base_url or "") for h in DEMO_HOSTS):
        raise SystemExit(f"REFUSING to trade: base_url {base_url!r} is not a demo host")


def parse_account_money(data: dict, key: str) -> tuple[Optional[float], str]:
    """Return (dollars, source) for a portfolio balance field.

    The demo API answers BOTH shapes depending on endpoint vintage: an integer
    in CENTS (`balance: 256435`) alongside a string in DOLLARS
    (`balance_dollars: "2564.3508"` — verified against balance_breakdown on
    2026-12-16). Prefer the explicit `_dollars` string; otherwise interpret a
    large integer without decimals as cents. Never guess silently: the source
    is returned for provenance.
    """
    dv = data.get(f"{key}_dollars")
    if dv not in (None, ""):
        try:
            return float(dv), f"{key}_dollars"
        except (TypeError, ValueError):
            pass
    raw = data.get(key)
    if raw in (None, ""):
        return None, "absent"
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None, "unparseable"
    if float(val).is_integer() and abs(val) >= 100:
        return val / 100.0, "raw_cents"
    return val, "raw_dollars"


def _http_status(exc: BaseException) -> Optional[int]:
    return getattr(exc, "status", None)


TRANSIENT_STATUSES = {0, 429, 500, 502, 503, 504}


def retry_transient(fn: Callable[[], Any], attempts: int = 3,
                    base_delay: float = 12.0) -> Any:
    """Retry transient HTTP failures (429/5xx/network) with linear backoff.

    The demo API rate-limits bursts (observed HTTP 429 too_many_requests on
    the portfolio read at 20:33Z while other sessions share the account).
    Auth failures (401/403) are NOT transient and raise immediately.
    """
    last: Optional[BaseException] = None
    for i in range(attempts):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - classified by status
            last = exc
            if _http_status(exc) in TRANSIENT_STATUSES and i < attempts - 1:
                time.sleep(base_delay * (i + 1))
                continue
            raise
    assert last is not None
    raise last


def load_config() -> dict:
    cfg = load_json(CONFIG_PATH, {}) or {}
    return {
        "auto_place": bool(cfg.get("auto_place_demo_orders", False)),
        "max_per_trade": int(cfg.get("max_contracts_per_trade", 5)),
        "max_exposure_cents": int(cfg.get("max_open_exposure_cents", 5000)),
        "max_trades_per_run": int(cfg.get("max_trades_per_run", 3)),
        "mode": cfg.get("mode", "demo"),
    }


# ---------------------------------------------------------------- ledger
def ledger_chain_ok(rows: list[dict]) -> tuple[bool, list[str]]:
    """Verify the hash chain: entry_hash = sha256(prev_hash + canonical(body)).

    Canonicalisation is src.shadow_trader._canonical so the browser verifier
    in demo/index.html reproduces the exact same bytes.
    """
    prev, problems = "", []
    for i, e in enumerate(rows, 1):
        body = {k: v for k, v in e.items() if k not in ("entry_hash",)}
        expect = ST._sha(prev + ST._canonical(body))
        if e.get("prev_hash") != prev:
            problems.append(f"link@{i}")
        if e.get("entry_hash") != expect:
            problems.append(f"hash@{i}")
        prev = e.get("entry_hash", "")
    return (not problems), problems


def ledger_append(kind: str, payload: dict) -> str:
    rows = read_jsonl(LEDGER_PATH)
    prev = rows[-1]["entry_hash"] if rows else ""
    body = {"seq": len(rows) + 1, "ts": utcnow(), "kind": kind,
            "prev_hash": prev, **payload}
    body["entry_hash"] = ST._sha(prev + ST._canonical(body))
    append_jsonl(LEDGER_PATH, body)
    return body["entry_hash"]


# ---------------------------------------------------------------- discovery
def parse_event_ticker(et: str) -> Optional[dict]:
    m = EVENT_RE.match(et or "")
    if not m:
        return None
    mon, dd, away, home = m.groups()
    if mon not in MONTHS:
        return None
    return {"event_ticker": et, "date": f"2026-{MONTHS.index(mon) + 1:02d}-{dd}",
            "away": away, "home": home}


def discover_tickers(cli, max_pages: int = 3) -> tuple[list[dict], list[dict]]:
    """Open KXNBAGAME events -> per-market meta (teams, date, schedule join).

    Join source: nbaref/data/schedule.json (official NBA schedule-derived,
    session ccf111af). Events that do not join are listed, never guessed.
    """
    sched = load_json(NBAREF_SCHEDULE, []) or []
    sched_idx = {(g.get("date_et"), g.get("away"), g.get("home")): g for g in sched}
    metas, skipped, cursor, pages = [], [], "", 0
    while pages < max_pages:
        path = "/events?series_ticker=KXNBAGAME&status=open&limit=50"
        if cursor:
            path += f"&cursor={cursor}"
        r = cli._pub(path)
        pages += 1
        if not r.get("ok"):
            skipped.append({"stage": "events_fetch", "error": str(r.get("error"))[:200]})
            break
        data = r.get("data") or {}
        for ev in data.get("events") or []:
            parsed = parse_event_ticker(ev.get("event_ticker", ""))
            if not parsed:
                skipped.append({"event_ticker": ev.get("event_ticker"),
                                "reason": "ticker pattern unrecognised"})
                continue
            g = sched_idx.get((parsed["date"], parsed["away"], parsed["home"]))
            if not g:
                skipped.append({"event_ticker": parsed["event_ticker"],
                                "reason": "no official schedule join"})
                continue
            for role, team in (("away", parsed["away"]), ("home", parsed["home"])):
                metas.append({
                    "ticker": f"{parsed['event_ticker']}-{team}",
                    "team": team, "role": role, **parsed,
                    "nba_game_id": g.get("game_id"),
                    "nba_status_text": g.get("status_text"),
                    "nba_source_url": "https://www.nba.com/schedule",
                })
        cursor = data.get("cursor") or ""
        if not cursor:
            break
    return metas, skipped


# ---------------------------------------------------------------- signals
def h1b_edge(p_side: float, no_ask: float, fee_per_contract: float) -> float:
    """H1b model edge net of fee (frozen prereg formula, cents in dollars)."""
    fair_no = 1.0 - p_side
    return round((fair_no - no_ask) - fee_per_contract, 6)


def h1b_signals(qbt: dict[str, dict], metas: list[dict],
                est_fn: Callable[..., dict] = estimate_game,
                results: Optional[list[dict]] = None) -> list[dict]:
    """H1B_FAV_LONGSHOT_015 — implements strategies/prereg/H1b_fav_longshot_015_forward.json.

    BUY NO when: YES ask <= 0.15, >= 2h to close, NO-ask depth >= 50,
    estimator disagreement <= 8pp, model edge net of fee >= 3c, size 5.
    The register hash of the pre-registration file is verified separately by
    verify_preregs() before any pick is allowed to trade.
    """
    th = {"longshot_max_yes_price": 0.15, "min_edge_vs_model_cents": 0.03,
          "max_estimator_disagreement_pp": 8.0, "min_no_depth": 50.0,
          "size_contracts": 5, "min_hours_to_close": 2.0}
    now = datetime.now(timezone.utc)
    meta_by_ticker = {m["ticker"]: m for m in metas}
    out = []
    for t, q in qbt.items():
        if not q.get("market_ok") or q.get("status") not in ("active", "open"):
            continue
        if q.get("yes_ask") is None or q.get("yes_bid") is None:
            continue
        if q["yes_ask"] > th["longshot_max_yes_price"]:
            continue
        # >= 2h to close
        close_raw = q.get("close_time")
        hours_left = None
        if close_raw:
            try:
                ct = datetime.fromisoformat(str(close_raw).replace("Z", "+00:00"))
                hours_left = (ct - now).total_seconds() / 3600.0
            except ValueError:
                hours_left = None
        if hours_left is None or hours_left < th["min_hours_to_close"]:
            continue
        # NO-ask depth >= 50 across the visible ladder (buying NO crosses no_asks)
        book = q.get("book") or {}
        no_depth = 0.0
        for row in (book.get("no_asks") or []):
            try:
                no_depth += float(row[1])
            except (TypeError, ValueError, IndexError):
                continue
        if no_depth < th["min_no_depth"]:
            continue
        meta = meta_by_ticker.get(t)
        if not meta:
            continue
        est = est_fn(meta["home"], meta["away"], results)
        disc = est.get("disagreement_pp")
        if disc is None or disc > th["max_estimator_disagreement_pp"]:
            continue
        p_home = (est.get("blend") or {}).get("p")
        if p_home is None:
            continue
        p_side = p_home if meta["role"] == "home" else round(1 - p_home, 4)
        no_ask = round(1 - q["yes_bid"], 4)
        fee_pc = kalshi_taker_fee(1, no_ask)  # per-contract fee at entry price
        edge = h1b_edge(p_side, no_ask, fee_pc)
        if edge < th["min_edge_vs_model_cents"]:
            continue
        out.append({
            "strategy_id": "H1B_FAV_LONGSHOT_015", "ticker": t, "side": "no",
            "model_prob": round(1 - p_side, 4),
            "detail": {
                "yes_ask": q["yes_ask"], "no_ask": no_ask,
                "no_depth": round(no_depth, 1), "hours_to_close": round(hours_left, 1),
                "estimator_disagreement_pp": disc, "p_home": p_home,
                "p_side": p_side, "edge_net_of_fee": edge,
                "e1_p": est.get("E1", {}).get("p"), "e2_p": est.get("E2", {}).get("p"),
                "prereg_file": "strategies/prereg/H1b_fav_longshot_015_forward.json",
                "nba_game_id": meta.get("nba_game_id"),
                "nba_source_url": meta.get("nba_source_url"),
            },
        })
    return out


def verify_preregs() -> tuple[bool, list[str]]:
    """Fail closed: H1b may not trade if its frozen file hash changed."""
    reg = load_json(os.path.join(ROOT, "strategies", "prereg", "REGISTER.json"), {}) or {}
    entries = {e.get("file"): e for e in reg.get("entries", [])}
    problems = []
    target = "strategies/prereg/H1b_fav_longshot_015_forward.json"
    ent = entries.get(target)
    if not ent:
        problems.append(f"{target} missing from REGISTER.json")
    else:
        path = os.path.join(ROOT, target)
        if not os.path.exists(path):
            problems.append(f"{target} missing on disk")
        else:
            raw = Path(path).read_bytes()
            if hashlib.sha256(raw).hexdigest() != ent.get("sha256"):
                problems.append(f"{target} hash mismatch vs REGISTER.json")
            if len(raw) != ent.get("bytes"):
                problems.append(f"{target} byte-length mismatch vs REGISTER.json")
    return (not problems), problems


# ---------------------------------------------------------------- sizing / gates
def account_open_cost_cents(trades: list[dict]) -> int:
    return int(sum(t.get("cost_cents") or 0 for t in trades
                   if t.get("status") in ("open", "order_placed", "pending_settlement")))


def size_and_gate(sig: dict, q: dict, trades: list[dict], cfg: dict,
                  equity_cents: float, prereg_ok: bool) -> tuple[Optional[dict], str]:
    """Apply the frozen gates; return (trade_record, "") or (None, reason).

    Gates mirror src/shadow_trader.execute() for SK strategies (same frozen
    semantics) plus the repo-wide caps from strategies/config.json, plus the
    H1b-specific prereg gates for that strategy id.
    """
    sid = sig["strategy_id"]
    if sid.startswith("H1B") and not prereg_ok:
        return None, "prereg_hash_not_verified"
    if any(t.get("ticker") == sig["ticker"] and t.get("strategy_id") == sid
           and t.get("status") in ("open", "order_placed", "pending_settlement")
           for t in trades):
        return None, "open_position_exists"
    if not q.get("market_ok"):
        return None, "market_not_verified"
    now = datetime.now(timezone.utc)
    age = ST._age_min(q.get("quoted_at", ""), now)
    if age is None or age > QUOTE_MAX_AGE_MIN:
        return None, "stale_quote"
    book = q.get("book") or {}
    if sig["side"] == "yes":
        price = q.get("yes_ask")
        depth = ST._depth(book, "no_bids")
        if depth <= 0 and q.get("yes_ask_size"):
            depth = q["yes_ask_size"]
    else:
        price = round(1 - q["yes_bid"], 4) if q.get("yes_bid") is not None else None
        depth = ST._depth(book, "yes_bids")
        if depth <= 0 and q.get("yes_bid_size"):
            depth = q["yes_bid_size"]
    if price is None or price <= 0 or price >= 1:
        return None, "invalid_price"
    if depth is None or depth < MIN_BOOK_DEPTH:
        return None, "no_visible_depth"

    p = sig["model_prob"]
    if sid.startswith("H1B"):
        contracts = int(sig["detail"].get("size_contracts", 5))
        min_depth = 1  # depth gate already applied inside h1b_signals (>=50)
        if depth < 1:
            return None, "no_visible_depth"
    else:
        risk_budget = (equity_cents / 100.0) * RISK_FRAC
        contracts = int(risk_budget // price)
        min_depth = int(depth)
    contracts = min(contracts, min_depth, cfg["max_per_trade"])
    if contracts < 1:
        return None, "size_below_1_after_caps"
    fee = kalshi_taker_fee(contracts, price)
    cost = round(contracts * price + fee, 4)
    ev = round(contracts * (p * (1 - price) - (1 - p) * price) - fee, 4)
    if ev <= 0:
        return None, "non_positive_ev_after_fees"
    open_cost = account_open_cost_cents(trades)
    if open_cost + int(cost * 100) > cfg["max_exposure_cents"]:
        return None, "max_open_exposure"

    return {
        "strategy_id": sid,
        "category": ST.STRATEGIES.get(sid, {}).get("category", "single")
        if sid in ST.STRATEGIES else "single",
        "ticker": sig["ticker"],
        "side": sig["side"],
        "contracts": contracts,
        "entry_price": price,
        "fee_estimate": fee,
        "cost_cents": int(round(cost * 100)),
        "model_prob": p,
        "ev_at_entry": ev,
        "signal_detail": sig.get("detail", {}),
        "quote_age_min": round(age, 1),
        "quote_source_url": q.get("source_url"),
        "settlement_rule": ST.STRATEGIES.get(sid, {}).get(
            "settlement_rule",
            "Kalshi market result, cross-checked vs verified NBA final when available."),
        "entry_at": utcnow(),
        "status": "pending_order",
        "mode": "kalshi-demo-live",
    }, ""


# ---------------------------------------------------------------- orders
def load_route() -> str:
    r = load_json(ROUTE_PATH, {}) or {}
    return r.get("route", "v2")


def save_route(route: str, evidence: dict) -> None:
    write_json(ROUTE_PATH, {"route": route, "updated_at": utcnow(),
                            "evidence": evidence,
                            "note": "Which order-write route the demo exchange accepted; "
                                    "discovered by the self-test, never assumed."})


def order_payload_v2(ticker: str, side: str, entry_price: float,
                     contracts: int, client_order_id: str) -> dict:
    """V2 create-order body (desk/engine/kalshi.py, docs read 2026-12-16).

    side 'bid' buys YES at the YES price; side 'ask' sells YES at the YES
    price, which is exactly buying NO at (1 - price). Price in dollars,
    count fixed-point string.
    """
    if side == "yes":
        book_side, price = "bid", entry_price
    else:
        book_side, price = "ask", round(1.0 - entry_price, 4)
    return {
        "ticker": ticker,
        "client_order_id": client_order_id,
        "side": book_side,
        "count": f"{float(contracts):.2f}",
        "price": f"{float(price):.4f}",
        "time_in_force": "good_till_canceled",
        "self_trade_prevention_type": "taker_at_cross",
        "post_only": False,
        "cancel_order_on_pause": False,
        "reduce_only": False,
        "subaccount": 0,
    }


def order_payload_legacy(ticker: str, side: str, entry_price: float,
                         contracts: int, client_order_id: str) -> dict:
    """Legacy /portfolio/orders body (kalshi/client.py): cents, yes/no side."""
    return {"ticker": ticker, "action": "buy", "side": side,
            "count": contracts, "price": int(round(entry_price * 100)),
            "type": "limit", "client_order_id": client_order_id}


def extract_order_id(resp: Any) -> Optional[str]:
    if not isinstance(resp, dict):
        return None
    for cand in (resp.get("order_id"), (resp.get("order") or {}).get("order_id"),
                 resp.get("id")):
        if cand:
            return str(cand)
    return None


def submit_order(client, payload_route: str, ticker: str, side: str,
                 entry_price: float, contracts: int,
                 client_order_id: str) -> tuple[str, dict, Any]:
    """Submit through the preferred route, falling back on 404/410/405.

    Returns (route_used, response_dict, provenance). Raises on final failure.
    """
    from kalshi.client import KalshiHTTPError  # lazy: needs requests
    attempts = []
    routes = [payload_route] + [r for r in ("v2", "legacy") if r != payload_route]
    last_exc: Optional[Exception] = None
    for route in routes:
        if route == "v2":
            payload = order_payload_v2(ticker, side, entry_price, contracts,
                                       client_order_id)
            path = "/portfolio/events/orders"
        else:
            payload = order_payload_legacy(ticker, side, entry_price, contracts,
                                           client_order_id)
            path = "/portfolio/orders"
        try:
            resp, prov = client.request("POST", path, json_body=payload)
            if route != payload_route:
                save_route(route, {"switched_at": utcnow(),
                                   "from": payload_route, "status": prov.status})
            return route, resp, prov
        except KalshiHTTPError as exc:
            attempts.append({"route": route, "status": exc.status,
                            "body": exc.body[:300]})
            last_exc = exc
            if exc.status in (404, 410, 405, 400):
                continue  # route not supported / wrong shape -> try next
            raise
    assert last_exc is not None
    raise last_exc


# ---------------------------------------------------------------- commands
def cmd_probe() -> int:
    base = os.environ.get("KALSHI_BASE_URL",
                          "https://external-api.demo.kalshi.co/trade-api/v2")
    guard_demo_base(base)
    key_id = os.environ.get("KALSHI_API_KEY_ID", "")
    pem = os.environ.get("KALSHI_PRIVATE_KEY", "")
    out: dict[str, Any] = {"at": utcnow(), "base_url": base,
                           "key_id_present": bool(key_id),
                           "key_present": bool(pem)}
    if not key_id or not pem:
        out["auth_ok"] = False
        out["reason"] = "no credential in environment"
        write_json(AUTH_PATH, out)
        print("probe: no credential in environment (unsigned mode)")
        return 2
    try:
        client = signed_client()
        guard_demo_base(client.base_url)
        data, prov = retry_transient(lambda: client.get_balance())
        bal_d, bal_src = parse_account_money(data, "balance")
        pv_d, pv_src = parse_account_money(data, "portfolio_value")
        out.update({"auth_ok": True, "http_status": prov.status,
                    "url": prov.url, "retrieved_at": prov.retrieved_at,
                    "response_sha256": prov.response_sha256,
                    "units": "dollars",
                    "balance": bal_d, "balance_source": bal_src,
                    "portfolio_value": pv_d, "portfolio_value_source": pv_src,
                    "response": data})
        write_json(AUTH_PATH, out)
        print(f"probe: AUTH OK balance={bal_d} ({bal_src}) "
              f"portfolio_value={pv_d} ({pv_src})")
        return 0
    except Exception as exc:  # noqa: BLE001 - record and classify
        status = _http_status(exc)
        if status in TRANSIENT_STATUSES:
            # Not an auth verdict: rate limits/network blips must NOT kill the
            # chain (guard: only positive auth failure stops dispatches).
            prev = load_json(AUTH_PATH, {}) or {}
            out.update({"auth_ok": bool(prev.get("auth_ok")),
                        "auth_unconfirmed": True, "http_status": status,
                        "error": str(exc)[:400],
                        "note": "transient status after retries — chain "
                                "continues on prior proven auth"})
            write_json(AUTH_PATH, out)
            print(f"probe: TRANSIENT status={status} {str(exc)[:160]} "
                  f"— continuing on prior auth={prev.get('auth_ok')}")
            return 0
        out.update({"auth_ok": False, "http_status": status,
                    "error": str(exc)[:400]})
        write_json(AUTH_PATH, out)
        print(f"probe: AUTH FAILED status={status} {str(exc)[:200]}")
        return 3


def cmd_self_test(force: bool = False) -> int:
    """Order-route discovery + Ed25519 POST proof. 1 contract @ 1c, cancel."""
    prev = load_json(SELFTEST_PATH, {}) or {}
    if not force and prev.get("at"):
        try:
            t = datetime.strptime(prev["at"], "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=timezone.utc)
            age = (datetime.now(timezone.utc) - t).total_seconds() / 60.0
            if age < SELFTEST_COOLDOWN_MIN:
                print(f"self-test: cooldown ({age:.0f} min old); skipping")
                return 0
        except ValueError:
            pass
    if not (os.environ.get("KALSHI_API_KEY_ID") and os.environ.get("KALSHI_PRIVATE_KEY")):
        print("self-test: SKIPPED (no credential in environment)")
        write_json(SELFTEST_PATH, {"at": utcnow(), "skipped": True,
                                   "reason": "no credential in environment"})
        return 0
    cli = public_cli()
    metas, _ = discover_tickers(cli)
    if not metas:
        print("self-test: no open joined KXNBAGAME market; skipping")
        write_json(SELFTEST_PATH, {"at": utcnow(), "skipped": True,
                                   "reason": "no open joined market"})
        return 0
    ticker = metas[0]["ticker"]
    client = signed_client()
    out = {"at": utcnow(), "ticker": ticker,
           "purpose": "auth/order-path health check (not a strategy trade)"}
    cid = f"DB8-SELF-{uuid.uuid4().hex[:10]}"
    try:
        route, resp, prov = submit_order(client, load_route(), ticker, "yes",
                                         0.01, 1, cid)
        out.update({"order_ok": True, "route": route, "http_status": prov.status,
                    "response": resp, "client_order_id": cid})
        oid = extract_order_id(resp)
        # Route is proven by order CREATION — record it before the cancel
        # attempt (run 1 proved cancel can fail with 410 while create is 201).
        save_route(route, {"self_test_at": utcnow(),
                           "order_id": oid,
                           "status": "order_created",
                           "create_url": prov.url,
                           "create_http_status": prov.status})
        if oid:
            try:
                # client.cancel_order probes the legacy DELETE first and falls
                # back to the V2 family path on 404/405/410 (the live demo
                # answered 410 deprecated_v1_order_endpoint for the legacy
                # route on 2026-12-16, so the fallback is the one that works).
                cancelled, cprov = client.cancel_order(str(oid))
                out.update({"cancel_ok": True, "cancel_status": cprov.status,
                            "cancel_url": cprov.url,
                            "cancel_response": cancelled})
                save_route(route, {"self_test_at": utcnow(), "order_id": oid,
                                   "status": "created_and_cancelled",
                                   "cancel_url": cprov.url})
            except Exception as exc:  # noqa: BLE001
                out.update({"cancel_ok": False, "cancel_error": str(exc)[:300]})
        else:
            out["cancel_ok"] = False
            out["cancel_error"] = "no order_id in response"
    except Exception as exc:  # noqa: BLE001
        out.update({"order_ok": False, "error": str(exc)[:400]})
    write_json(SELFTEST_PATH, out)
    slim = {k: v for k, v in out.items() if k not in ("response", "cancel_response")}
    print("self-test:", json.dumps(slim)[:600])
    return 0 if out.get("order_ok") else 1


def _load_ticks() -> list[dict]:
    rows = []
    if not os.path.exists(TICKS_PATH):
        return rows
    with open(TICKS_PATH, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
    return rows


def _save_ticks(rows: list[dict]) -> None:
    os.makedirs(DEMO_DIR, exist_ok=True)
    with open(TICKS_PATH, "w", encoding="utf-8") as fh:
        for r in rows[-MAX_TICKS:]:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def cancel_orphan_selftests(client) -> list[dict]:
    """Cancel any resting DB8-SELF-* self-test orders (runs every cycle).

    The 2026-12-16 first run proved legacy DELETE /portfolio/orders/{id}
    answers 410; client.cancel_order falls back to the V2 family path. This
    keeps at most one resting 1-cent probe alive instead of accumulating them.
    """
    try:
        orders_data, _ = client.get_orders({"limit": 200})
    except Exception as exc:  # noqa: BLE001
        return [{"stage": "list_orders", "error": str(exc)[:200]}]
    out = []
    for o in orders_data.get("orders") or []:
        cid = str(o.get("client_order_id") or "")
        st = str(o.get("status", "")).lower()
        if not cid.startswith("DB8-SELF-"):
            continue
        if st in ("canceled", "cancelled", "deleted", "filled"):
            continue
        oid = str(o.get("order_id") or "")
        if not oid:
            continue
        try:
            _resp, cprov = client.cancel_order(oid)
            out.append({"order_id": oid, "client_order_id": cid,
                        "cancelled": True, "cancel_url": cprov.url,
                        "http_status": cprov.status})
        except Exception as exc:  # noqa: BLE001
            out.append({"order_id": oid, "client_order_id": cid,
                        "cancelled": False, "error": str(exc)[:200]})
    if out:
        snap = load_json(SELFTEST_PATH, {}) or {}
        snap["orphan_cancels_at"] = utcnow()
        snap["orphan_cancels"] = out
        write_json(SELFTEST_PATH, snap)
        print(f"orphan self-test cancels: {json.dumps(out)[:400]}")
    return out


def cmd_cycle(dry_run: bool = False) -> int:
    cfg = load_config()
    prereg_ok, prereg_problems = verify_preregs()
    trades = (load_json(TRADES_PATH, {}) or {}).get("trades", [])
    equity = _current_equity_cents(trades)
    cli = public_cli()
    metas, skipped = discover_tickers(cli)
    meta_by_ticker = {m["ticker"]: m for m in metas}
    tickers = sorted(meta_by_ticker)
    if not tickers:
        summary = {"at": utcnow(), "stage": "cycle", "tickers": 0,
                   "signals": {}, "placed": 0,
                   "note": "no open joined KXNBAGAME markets"}
        write_json(LASTRUN_PATH, summary)
        print("cycle: no open joined markets")
        return 0
    quotes = ST.fetch_quotes(cli, tickers)
    qbt = {q["ticker"]: q for q in quotes}

    # own tick history (never writes other sessions' files)
    hist = _load_ticks()
    for q in quotes:
        if q.get("market_ok") and q.get("yes_bid") is not None:
            hist.append({"ticker": q["ticker"], "price": q["yes_bid"],
                         "quoted_at": q["quoted_at"], "src": "snapshot"})
    prints = ST.fetch_trade_prints(cli, tickers)
    hist, n_new, n_dup = ST.merge_trade_prints(hist, prints)
    hist = hist[-MAX_TICKS:]
    _save_ticks(hist)

    results = load_results()
    signals = (ST.signal_sk1(qbt, hist) + ST.signal_sk2(qbt)
               + ST.signal_sk3(qbt) + ST.signal_sk4(qbt))
    signals += h1b_signals(qbt, metas, results=results)
    sig_counts: dict[str, int] = {}
    for s in signals:
        sig_counts[s["strategy_id"]] = sig_counts.get(s["strategy_id"], 0) + 1

    rejected: dict[str, int] = {}
    placed: list[dict] = []
    route = load_route()
    client = None
    if os.environ.get("KALSHI_API_KEY_ID") and os.environ.get("KALSHI_PRIVATE_KEY"):
        try:
            client = signed_client()
            guard_demo_base(client.base_url)
            cancel_orphan_selftests(client)
        except Exception as exc:  # noqa: BLE001 - never block the cycle
            print(f"orphan-cancel setup failed: {str(exc)[:200]}")
            client = None
    for sig in signals:
        if len(placed) >= cfg["max_trades_per_run"]:
            rejected["max_trades_per_run"] = rejected.get("max_trades_per_run", 0) + 1
            continue
        q = qbt.get(sig["ticker"]) or {}
        trade, reason = size_and_gate(sig, q, trades, cfg, equity, prereg_ok)
        if trade is None:
            rejected[reason] = rejected.get(reason, 0) + 1
            continue
        meta = meta_by_ticker.get(sig["ticker"]) or {}
        trade.update({
            "pick_id": f"DB8-{uuid.uuid4().hex[:12]}",
            "event_ticker": q.get("event_ticker"),
            "market_title": q.get("title"),
            "nba_game_id": meta.get("nba_game_id"),
            "nba_source_url": meta.get("nba_source_url"),
            "prereg_ok": prereg_ok,
            "equity_cents_at_sizing": equity,
        })
        if dry_run or not cfg["auto_place"]:
            trade["status"] = "recorded_not_placed"
            ledger_append("pick_pre_tip", _pick_payload(trade))
            trades.append(trade)
            continue
        # PRE-TIP: publish the hash before the order exists.
        trade["ledger_hash"] = ledger_append("pick_pre_tip", _pick_payload(trade))
        trade["client_order_id"] = trade["pick_id"]
        if client is None:
            client = signed_client()
            guard_demo_base(client.base_url)
        try:
            route, resp, prov = submit_order(
                client, route, trade["ticker"], trade["side"],
                trade["entry_price"], trade["contracts"], trade["client_order_id"])
            trade.update({
                "status": "order_placed",
                "order_route": route,
                "order_http_status": prov.status,
                "order_id": extract_order_id(resp),
                "order_response": resp,
                "order_placed_at": prov.retrieved_at,
                "order_url": prov.url,
                "order_sha256": prov.response_sha256,
            })
            ledger_append("order_result", {
                "pick_id": trade["pick_id"], "route": route,
                "http_status": prov.status,
                "order_id": trade["order_id"],
                "response_sha256": prov.response_sha256})
        except Exception as exc:  # noqa: BLE001 - record, never crash the cycle
            trade.update({"status": "order_failed", "order_error": str(exc)[:400]})
            ledger_append("order_result", {"pick_id": trade["pick_id"],
                                           "error": str(exc)[:400]})
        trades.append(trade)
        if trade.get("status") in ("order_placed", "recorded_not_placed"):
            placed.append(trade)
        time.sleep(0.4)

    write_json(TRADES_PATH, {"updated_at": utcnow(), "mode": "kalshi-demo-live",
                             "trades": trades})
    summary = {
        "at": utcnow(), "stage": "cycle", "tickers": len(tickers),
        "markets_ok": sum(1 for q in quotes if q.get("market_ok")),
        "books_ok": sum(1 for q in quotes if q.get("book_ok")),
        "signals": sig_counts, "rejected": rejected,
        "placed": sum(1 for t in placed), "placed_new": len(placed),
        "trade_prints_new": n_new, "trade_prints_duplicate": n_dup,
        "history_entries": len(hist),
        "prereg_ok": prereg_ok, "prereg_problems": prereg_problems,
        "skipped_events": skipped[:10], "route": route,
        "config": cfg, "equity_cents": equity,
        "dry_run": dry_run,
    }
    write_json(LASTRUN_PATH, summary)
    print(f"cycle: markets {summary['markets_ok']}/{len(tickers)} "
          f"signals={sig_counts} new_placed={len(placed)} "
          f"rejected={rejected} route={route}")
    return 0


def _pick_payload(t: dict) -> dict:
    keys = ("pick_id", "strategy_id", "category", "ticker", "side", "contracts",
            "entry_price", "fee_estimate", "cost_cents", "model_prob",
            "ev_at_entry", "signal_detail", "settlement_rule",
            "quote_source_url", "nba_source_url", "entry_at")
    return {k: t.get(k) for k in keys}


def _current_equity_cents(trades: list[dict]) -> float:
    """Risk-budget equity: last known account balance+portfolio value if the
    authenticated probe succeeded, else the paper anchor minus open cost.

    Units-aware: files written by this tool carry `units: dollars` (or a
    `*_source` naming the `_dollars` API field); legacy snapshots hold the
    raw integer cents the API returns top-level.
    """
    auth = load_json(AUTH_PATH, {}) or {}
    if auth.get("auth_ok"):
        try:
            if auth.get("units") == "dollars" or str(
                    auth.get("balance_source", "")).endswith("dollars"):
                bal = float(auth.get("balance") or 0)
                pv = float(auth.get("portfolio_value") or 0)
            else:
                bal, _ = parse_account_money(auth, "balance")
                pv, _ = parse_account_money(auth, "portfolio_value")
                bal = bal or 0.0
                pv = pv or 0.0
            if bal or pv:
                return round((bal + pv) * 100, 2)
        except (TypeError, ValueError):
            pass
    cash = START_EQUITY_CENTS - account_open_cost_cents(trades)
    settled_pnl = sum(t.get("pnl_cents") or 0 for t in trades
                      if t.get("pnl_cents") is not None)
    return cash + settled_pnl


def _sum_fills(fills: list[dict], order_id: str) -> dict:
    count, cost, fees = 0.0, 0.0, 0.0
    for f in fills:
        if str(f.get("order_id")) != str(order_id):
            continue
        try:
            c = float(f.get("count_fp") or f.get("count") or 0)
            yp = float(f.get("yes_price_dollars") or f.get("price_dollars") or 0)
            fee = float(f.get("fee_cost") or f.get("fee") or 0)
        except (TypeError, ValueError):
            continue
        # fills report the YES price; cost of a NO buy = count * (1 - yes_price)
        count += c
        cost += c * yp
        fees += fee
    return {"count": round(count, 4), "yes_cost": round(cost, 4),
            "fees": round(fees, 6)}


def cmd_settle() -> int:
    auth = load_json(AUTH_PATH, {}) or {}
    trades_doc = load_json(TRADES_PATH, {}) or {}
    trades = trades_doc.get("trades", [])
    open_trades = [t for t in trades if t.get("status") in
                   ("order_placed", "pending_settlement", "open")]
    if not (os.environ.get("KALSHI_API_KEY_ID") and os.environ.get("KALSHI_PRIVATE_KEY")):
        print("settle: SKIPPED (no credential in environment)")
        return 0
    client = signed_client()
    guard_demo_base(client.base_url)
    try:
        orders_data, _ = retry_transient(
            lambda: client.get_orders({"limit": 200}))
        fills_data, _ = retry_transient(
            lambda: client.get_fills({"limit": 200}))
        sett_data, _ = retry_transient(
            lambda: client.get_settlements({"limit": 200}))
        bal_data, bal_prov = retry_transient(
            lambda: client.get_balance())
    except Exception as exc:  # noqa: BLE001
        status = _http_status(exc)
        print(f"settle: account read failed status={status}: {str(exc)[:200]}")
        if status in TRANSIENT_STATUSES:
            # Best-effort refresh: rate limits are expected while other
            # sessions share the demo account; skip this cycle's equity point
            # instead of failing the run (probe already gates real auth).
            ledger_append("settle_skipped",
                          {"reason": "transient", "status": status,
                           "error": str(exc)[:200]})
            return 0
        ledger_append("settle_error", {"error": str(exc)[:300], "status": status})
        return 1
    orders = orders_data.get("orders") or []
    fills = fills_data.get("fills") or []
    settlements = sett_data.get("settlements") or []
    order_by_cid = {str(o.get("client_order_id")): o for o in orders}
    sett_by_ticker = {str(s.get("ticker") or s.get("market_ticker")): s
                      for s in settlements}

    cli_pub = public_cli()
    fresh = {}
    try:
        tickers = sorted({t["ticker"] for t in open_trades})
        if tickers:
            fresh = {q["ticker"]: q for q in ST.fetch_quotes(cli_pub, tickers)}
    except Exception:  # noqa: BLE001
        fresh = {}

    settled_now = 0
    for t in open_trades:
        cid = t.get("client_order_id") or t.get("pick_id")
        order = order_by_cid.get(str(cid))
        if not order:
            # not yet visible or rejected; leave open for the next cycle
            continue
        if str(order.get("status", "")).lower() in ("canceled", "cancelled", "deleted"):
            t["status"] = "order_cancelled"
            ledger_append("order_cancelled", {"pick_id": t.get("pick_id"),
                                              "order_id": order.get("order_id")})
            continue
        fs = _sum_fills(fills, order.get("order_id"))
        if fs["count"] <= 0:
            continue  # resting, unfilled
        t["fill_count"] = fs["count"]
        t["fill_yes_cost"] = fs["yes_cost"]
        t["actual_fees"] = fs["fees"]
        t["status"] = "pending_settlement"
        q = fresh.get(t["ticker"]) or {}
        result = q.get("result") or ""
        sett = sett_by_ticker.get(t["ticker"]) or {}
        won = None
        truth_source = None
        if sett:
            # settlement record from the exchange
            pos = str(sett.get("position") or sett.get("position_side") or "")
            settled_flag = sett.get("settled")
            res = str(sett.get("result") or "").lower()
            if res in ("yes", "no"):
                won = (res == t["side"])
                truth_source = "exchange_settlement"
            elif settled_flag and pos:
                won = (pos.lower() == t["side"])
                truth_source = "exchange_settlement"
        if won is None and result in ("yes", "no"):
            won = (result == t["side"])
            truth_source = "exchange_market_result"
        if won is None:
            continue
        entry = t["entry_price"]
        count = fs["count"] or t["contracts"]
        gross = count * (1.0 - entry) if won else -count * entry
        pnl = round(gross - fs["fees"], 6)
        t.update({
            "status": "settled",
            "won": won,
            "settlement_result": result or sett.get("result"),
            "truth_source": truth_source,
            "pnl_dollars": pnl,
            "pnl_cents": int(round(pnl * 100)),
            "settled_at": utcnow(),
        })
        # cross-check vs verified NBA final when the join exists
        cross = _nba_crosscheck(t)
        if cross:
            t["nba_crosscheck"] = cross
            if cross.get("agrees") is False:
                t["status"] = "settled_with_crosscheck_flag"
        ledger_append("settlement", {
            "pick_id": t.get("pick_id"), "ticker": t["ticker"],
            "side": t["side"], "won": won, "pnl_cents": t["pnl_cents"],
            "fees": fs["fees"], "truth_source": truth_source,
            "crosscheck": cross})
        settled_now += 1

    # equity point from the account itself (dollars; see parse_account_money)
    bal, bal_src = parse_account_money(bal_data, "balance")
    pv, pv_src = parse_account_money(bal_data, "portfolio_value")
    bal = bal or 0.0
    pv = pv or 0.0
    realized = sum(t.get("pnl_cents") or 0 for t in trades
                   if t.get("pnl_cents") is not None)
    stake = sum(t.get("cost_cents") or 0 for t in trades
                if t.get("pnl_cents") is not None)
    eq = load_json(EQUITY_PATH, {}) or {"series": []}
    eq.setdefault("series", []).append({
        "ts": utcnow(), "balance": bal, "portfolio_value": pv,
        "equity_total": round(bal + pv, 4),
        "realized_pnl_cents": realized,
        "settled_stake_cents": stake,
        "open_exposure_cents": account_open_cost_cents(trades),
        "open_picks": sum(1 for t in trades if t.get("pnl_cents") is None
                          and t.get("status") in ("order_placed",
                                                  "pending_settlement", "open")),
        "settled_picks": sum(1 for t in trades if t.get("pnl_cents") is not None),
        "source": "GET /portfolio/balance (authenticated)",
        "balance_source": bal_src, "portfolio_value_source": pv_src,
        "retrieved_at": bal_prov.retrieved_at,
        "response_sha256": bal_prov.response_sha256})
    eq["updated_at"] = utcnow()
    eq["mode"] = "kalshi-demo-live"
    eq["units"] = "dollars"
    write_json(EQUITY_PATH, eq)
    write_json(TRADES_PATH, {"updated_at": utcnow(), "mode": "kalshi-demo-live",
                             "trades": trades})
    # refresh auth snapshot so _current_equity_cents uses live numbers
    write_json(AUTH_PATH, {"at": utcnow(), "auth_ok": True, "units": "dollars",
                           "balance": bal, "balance_source": bal_src,
                           "portfolio_value": pv, "portfolio_value_source": pv_src,
                           "retrieved_at": bal_prov.retrieved_at,
                           "response_sha256": bal_prov.response_sha256,
                           "url": bal_prov.url})
    print(f"settle: settled_now={settled_now} balance={bal} "
          f"portfolio_value={pv} open={account_open_cost_cents(trades)}c")
    return 0


def _nba_crosscheck(t: dict) -> Optional[dict]:
    """Cross-check the exchange result against a verified NBA final.

    Uses nbaref/data/results.json (verified: schedule x box score x quarter
    sums agree). No join -> None (never inferred).
    """
    meta_event = t.get("event_ticker") or ""
    m = EVENT_RE.match(meta_event or "") or EVENT_RE.match(
        (t.get("ticker") or "").rsplit("-", 1)[0] or "")
    if not m:
        return None
    mon, dd, away, home = m.groups()
    if mon not in MONTHS:
        return None
    date = f"2026-{MONTHS.index(mon) + 1:02d}-{dd}"
    nb = load_json(NBAREF_RESULTS, {}) or {}
    for g in nb.get("verified") or []:
        if not g.get("verified"):
            continue
        try:
            # date_et is ISO "YYYY-MM-DD" (year FIRST) — verified against
            # nbaref/data/schedule.json rows on 2026-12-16.
            gyr, gmon, gday = g["date_et"].split("-")
        except (KeyError, ValueError):
            continue
        if f"{gmon}-{gday}" != f"{date[5:7]}-{date[8:10]}" or g.get("away") != away \
                or g.get("home") != home:
            continue
        winner = away if int(g.get("away_score") or 0) > int(g.get("home_score") or 0) \
            else home
        pick_team = None
        mm = MARKET_RE.match(t.get("ticker") or "")
        if mm:
            pick_team = mm.group(2)
        agrees = None
        if pick_team:
            agrees = (winner == pick_team) if t.get("side") == "yes" \
                else (winner != pick_team)
        return {"agrees": agrees, "winner": winner,
                "score": f"{g.get('away_score')}-{g.get('home_score')}",
                "box_url": g.get("box_url"), "date_et": g.get("date_et"),
                "source": "nbaref verified final (schedule x box x quarter sums)"}
    return None


def _zscore(trades: list[dict]) -> Optional[float]:
    """z vs the break-even null (market price = true probability).

    z = sum(pnl_i + fees_i) / sqrt(sum(stake_i^2 * p_i * (1 - p_i)))
    Under the null E[pnl_i] = -fees_i with variance stake_i^2 p (1-p).
    """
    num, den = 0.0, 0.0
    n = 0
    for t in trades:
        if t.get("pnl_cents") is None:
            continue
        p = t.get("entry_price")
        stake = (t.get("cost_cents") or 0) / 100.0
        if p is None or not (0 < p < 1) or stake <= 0:
            continue
        fees = t.get("actual_fees")
        if fees is None:
            fees = t.get("fee_estimate") or 0.0
        num += (t["pnl_cents"] / 100.0) + fees
        den += (stake ** 2) * p * (1 - p)
        n += 1
    if n == 0 or den <= 0:
        return None
    return round(num / (den ** 0.5), 3)


def cmd_report() -> int:
    trades = (load_json(TRADES_PATH, {}) or {}).get("trades", [])
    eq = load_json(EQUITY_PATH, {}) or {}
    auth = load_json(AUTH_PATH, {}) or {}
    route = load_json(ROUTE_PATH, {}) or {}
    selftest = load_json(SELFTEST_PATH, {}) or {}
    if not route.get("route") and selftest.get("route"):
        # fallback: the self-test records which route the exchange accepted
        route = {"route": selftest.get("route"),
                 "source": "self_test fallback (route.json not yet written)"}
    lastrun = load_json(LASTRUN_PATH, {}) or {}
    chain_rows = read_jsonl(LEDGER_PATH)
    chain_ok, chain_problems = ledger_chain_ok(chain_rows)

    settled = [t for t in trades if t.get("pnl_cents") is not None]
    open_t = [t for t in trades if t.get("pnl_cents") is None]

    def bucket(rows: list[dict]) -> dict:
        n = len(rows)
        wins = sum(1 for t in rows if t.get("won"))
        stake = sum(t.get("cost_cents") or 0 for t in rows)
        fees = round(sum(t.get("actual_fees")
                         if t.get("actual_fees") is not None
                         else (t.get("fee_estimate") or 0) for t in rows), 6)
        net = sum(t.get("pnl_cents") or 0 for t in rows)
        roi = round(net / stake, 4) if stake else None
        return {"n": n, "wins": wins, "losses": n - wins,
                "stake_cents": stake, "fees": fees, "net_cents": net,
                "roi": roi, "z": _zscore(rows)}

    by_strategy: dict[str, list[dict]] = {}
    by_category: dict[str, list[dict]] = {}
    for t in settled:
        by_strategy.setdefault(t.get("strategy_id", "?"), []).append(t)
        by_category.setdefault(t.get("category", "?"), []).append(t)

    strat_report = {}
    for sid, rows in sorted(by_strategy.items()):
        b = bucket(rows)
        b["publish_gate"] = ("PUBLISHABLE" if b["n"] >= 10 and b["z"] is not None
                             and abs(b["z"]) >= 2 and (b["net_cents"] or 0) > 0
                             else "BELOW GATE (need n>=10 and |z|>=2 and net>0)")
        b["in_testing_family"] = sid in TESTED_FAMILY
        strat_report[sid] = b
    cat_report = {c: bucket(rows) for c, rows in sorted(by_category.items())}

    perf = {
        "generated_at": utcnow(),
        "mode": "kalshi-demo-live (real demo-account orders, play money)",
        "tested_family": TESTED_FAMILY,
        "multiple_testing_note": (
            f"{len(TESTED_FAMILY)} strategies are tested simultaneously "
            "(SK1-SK4 frozen in src/shadow_trader.py, H1b frozen in "
            "strategies/prereg/). Any publishable claim must survive the "
            "per-strategy gates AND this disclosed family size."),
        "z_definition": (
            "z = sum(pnl + fees) / sqrt(sum(stake^2 * p * (1-p))) against the "
            "break-even null that the executable price is the true probability; "
            "formula published on demo/index.html."),
        "overall": bucket(settled),
        "by_strategy": strat_report,
        "by_category": cat_report,
        "open_picks": len(open_t),
        "settled_picks": len(settled),
        "equity_series_points": len(eq.get("series") or []),
        "account": {"balance": auth.get("balance"),
                    "portfolio_value": auth.get("portfolio_value"),
                    "auth_ok": auth.get("auth_ok"),
                    "retrieved_at": auth.get("retrieved_at")},
        "route": route,
        "self_test": {k: selftest.get(k) for k in
                      ("at", "order_ok", "route", "cancel_ok", "skipped",
                       "reason", "error")},
        "ledger": {"entries": len(chain_rows), "chain_ok": chain_ok,
                   "problems": chain_problems},
        "last_run": {k: lastrun.get(k) for k in
                     ("at", "tickers", "markets_ok", "signals", "route")},
        "flags": _flags(ctx={"settled": settled, "chain_ok": chain_ok,
                             "auth": auth, "route": route,
                             "selftest": selftest}),
    }
    write_json(PERF_PATH, perf)

    dash = {
        "generated_at": perf["generated_at"],
        "performance": perf,
        "trades": trades,
        "equity": eq,
        "sources": load_json(SOURCES_PATH, {}) or _default_sources(),
        "last_run": lastrun,
        "auth": {k: auth.get(k) for k in
                 ("at", "auth_ok", "balance", "portfolio_value",
                  "retrieved_at", "response_sha256")},
    }
    write_json(DASH_PATH, dash)
    ov = perf["overall"]
    print(f"report: settled={ov['n']} wins={ov['wins']} net={ov['net_cents']}c "
          f"roi={ov['roi']} z={ov['z']} chain_ok={chain_ok} "
          f"open={perf['open_picks']}")
    for sid, b in strat_report.items():
        print(f"  {sid}: n={b['n']} net={b['net_cents']}c z={b['z']} "
              f"{b['publish_gate']}")
    return 0


def _flags(ctx: dict) -> list[dict]:
    flags = []
    if not ctx["auth"].get("auth_ok"):
        flags.append({"id": "D-01", "severity": "high",
                      "text": "Authenticated demo balance unavailable this run — "
                              "orders/settlements cannot be reconciled."})
    if not ctx["chain_ok"]:
        flags.append({"id": "D-02", "severity": "high",
                      "text": "Ledger hash-chain verification FAILED — no "
                              "performance claim may be published until fixed."})
    st = ctx["selftest"]
    if st.get("order_ok") is False:
        flags.append({"id": "D-03", "severity": "high",
                      "text": f"Order-path self-test failed: {st.get('error', '')[:160]}"})
    if st.get("cancel_ok") is False and st.get("order_ok"):
        flags.append({"id": "D-10", "severity": "medium",
                      "text": "Self-test order could not be cancelled "
                              f"({str(st.get('cancel_error', ''))[:140]}) — a "
                              "1-cent resting order may remain open; each cycle "
                              "retries via cancel_orphan_selftests()."})
    if not st.get("route") and not st.get("order_ok"):
        flags.append({"id": "D-04", "severity": "medium",
                      "text": "No verified order route yet (self-test skipped or "
                              "pending). Strategy orders may fail until proven."})
    flags.append({"id": "D-05", "severity": "medium",
                  "text": "Credential is passed as a masked workflow_dispatch "
                          "input because gh secret set / secrets+variables APIs "
                          "return HTTP 403 for this integration. Dispatch inputs "
                          "are stored on the run object; the key also remains in "
                          "public git history from an earlier commit. ROTATION "
                          "is the operator remediation."})
    flags.append({"id": "D-06", "severity": "medium",
                  "text": "Fee model is src/market.py kalshi_taker_fee "
                          "(0.07*p*(1-p) rounded up, labelled verified against "
                          "the Kalshi fee schedule 2026-07-07). Every settled "
                          "pick also records the EXACT fee returned by the "
                          "exchange in fills; any divergence is visible per row."})
    flags.append({"id": "D-07", "severity": "low",
                  "text": "Parlay (S3) and player-prop combo (S4) execution is "
                          "blocked pending measured rho and mapped combo "
                          "markets — single-game strategies only."})
    flags.append({"id": "D-08", "severity": "low",
                  "text": "SK3_MODEL_VALUE stays idle until data/projections.json "
                          "exists (NBA feed gates) — fail closed, nothing invented."})
    if ctx["route"].get("route") == "legacy":
        flags.append({"id": "D-09", "severity": "medium",
                      "text": "Orders are going through the LEGACY "
                              "/portfolio/orders route after the v2 route was "
                              "rejected; see data/demo/route.json evidence."})
    flags.append({"id": "D-11", "severity": "low",
                  "text": "Equity points recorded before 2026-12-16T17:34Z "
                          "carry a pre-fix ×100 unit error (balance was read "
                          "as dollars while the API returns integer cents). "
                          "Later points are unit-correct; history is kept "
                          "unrewritten for auditability and the chart's "
                          "y-scale is distorted until those points age out."})
    return flags


def _default_sources() -> dict:
    return {
        "kalshi_demo_api": {
            "url": "https://external-api.demo.kalshi.co/trade-api/v2",
            "used_for": "Authenticated portfolio, orders, fills, settlements; "
                        "public markets, order books, trade prints, events.",
            "retrieved_at": utcnow()},
        "kalshi_create_order_v2": {
            "url": "https://docs.kalshi.com/api-reference/orders/create-order-v2",
            "used_for": "V2 order payload shape (POST /portfolio/events/orders)."},
        "kalshi_fees": {"url": "https://docs.kalshi.com/trading/fees",
                        "used_for": "Taker fee model (see D-06 flag)."},
        "nba_schedule": {"url": "https://www.nba.com/schedule",
                         "used_for": "Official schedule join for event tickers."},
        "nba_injury_report": {"url": "https://www.nba.com/players/injury-report",
                              "used_for": "Injury context (H3 gating, not "
                                          "executed by this executor)."},
        "kalshi_canvas": {"url": "https://pro.kalshi.com/canvas",
                          "used_for": "Trending-event discovery context."},
    }


def cmd_all(dry_run: bool = False) -> int:
    rc_probe = cmd_probe()
    if rc_probe == 3:
        write_json(LASTRUN_PATH, {"at": utcnow(), "stage": "probe",
                                  "auth_ok": False,
                                  "note": "auth failed — chain should stop"})
        return 3
    if not dry_run:
        cmd_self_test()
    cmd_cycle(dry_run=dry_run)
    if rc_probe == 0:
        cmd_settle()
    cmd_report()
    return 0 if rc_probe == 0 else 2


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Kalshi DEMO execution engine")
    ap.add_argument("command", choices=["probe", "self-test", "cycle",
                                        "settle", "report", "all"])
    ap.add_argument("--dry-run", action="store_true",
                    help="evaluate signals and record picks without orders")
    ap.add_argument("--force", action="store_true",
                    help="ignore self-test cooldown")
    args = ap.parse_args(argv)
    if args.command == "probe":
        return cmd_probe()
    if args.command == "self-test":
        return cmd_self_test(force=args.force)
    if args.command == "cycle":
        return cmd_cycle(dry_run=args.dry_run)
    if args.command == "settle":
        return cmd_settle()
    if args.command == "report":
        return cmd_report()
    return cmd_all(dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
