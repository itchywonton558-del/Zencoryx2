#!/usr/bin/env python3
"""Automated paper/simulated trading on the Kalshi DEMO account (play money).

End-to-end flow, run by .github/workflows/paper-trade.yml:

  1. Verify pre-registration hashes (strategies/prereg/REGISTER.json) — a
     strategy may not place a bet if its frozen file changed.
  2. Verify the tamper-evident pick ledger chain (data/paper/ledger.jsonl).
  3. Freshness gates: Kalshi snapshot (<= 60 min) and NBA results (<= 48 h).
  4. Settle open picks: Kalshi market.result + official final cross-check
     (settlement is provisional until the official row exists).
  5. Generate signals (H1) with the two independent estimators; apply the
     disagreement gate and edge threshold from the frozen pre-registration.
  6. Hash and append the pick to the ledger BEFORE the order (pre-tip publish),
     then place the demo order (unless config disables placement).
  7. Write data/paper/{signals,trades,equity}.json + ledger.jsonl.

Everything is labelled demo/simulated. No real money is ever at risk.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kalshi.client import KalshiAuthError, KalshiClient, KalshiHTTPError  # noqa: E402
from tools.estimators import estimate_game, load_results  # noqa: E402
from tools.demo_auth_gate import demo_ordering_enabled  # noqa: E402
from src.market import kalshi_taker_fee  # noqa: E402

OUT_DIR = "data/paper"
SNAPSHOT = "data/kalshi/latest_snapshot.json"
TERMINAL = "data/market-terminal/live.json"
NBA_GATES = "data/nba/gates.json"
NBA_RESULTS = "data/nba/results.json"
CONFIG_PATH = "strategies/config.json"
PREREG_REGISTER = "strategies/prereg/REGISTER.json"
LEDGER = f"{OUT_DIR}/ledger.jsonl"

START_PAPER_CASH_CENTS = 100_000  # $1,000.00 simulated bankroll
KALSHI_SNAPSHOT_MAX_AGE_MIN = 60
NBA_RESULTS_MAX_AGE_H = 48


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_hex(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def load_json(path: str) -> Optional[Any]:
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    return doc.get("data", doc) if isinstance(doc, dict) and "data" in doc else doc


def parse_time(ts):
    if not isinstance(ts, str) or not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except ValueError:
        return None


def age_minutes(ts: str) -> Optional[float]:
    dt = parse_time(ts)
    return (datetime.now(timezone.utc) - dt).total_seconds() / 60.0 if dt else None


def snapshot_for_signals():
    terminal = load_json(TERMINAL) or {}
    legacy = load_json(SNAPSHOT) or {}
    candidates = [terminal, legacy]
    def game_count(doc):
        return sum(1 for m in (doc.get("markets") or []) if (m.get("ticker") or "").startswith("KXNBAGAME"))
    def freshness(doc):
        game_stamps = [m.get("retrieved_at") for m in (doc.get("markets") or [])
                       if (m.get("ticker") or "").startswith("KXNBAGAME") and m.get("retrieved_at")]
        stamp = max(game_stamps, key=lambda s: parse_time(s) or datetime.min.replace(tzinfo=timezone.utc), default=None)
        stamp = stamp or doc.get("latest_market_retrieved_at") or doc.get("generated_at")
        age = age_minutes(stamp)
        return age if age is not None and age >= 0 else float("inf")
    return min(candidates, key=lambda d: (0 if game_count(d) else 1, freshness(d))) if any(candidates) else {}


# ------------------------------------------------------------- prereg / ledger
def verify_preregs() -> tuple[dict, list[str]]:
    problems: list[str] = []
    reg = load_json(PREREG_REGISTER)
    if not reg:
        return {}, ["pre-registration register missing"]
    entries = {e["file"]: e for e in reg.get("entries", [])}
    prunes: dict[str, dict] = {}
    for f, e in entries.items():
        if not os.path.exists(f):
            problems.append(f"prereg file missing: {f}")
            continue
        with open(f, "rb") as fh:
            actual = sha256_hex(fh.read())
        if actual != e["sha256"]:
            problems.append(f"PREREG HASH MISMATCH (tamper?): {f}")
            continue
        try:
            with open(f, encoding="utf-8") as fh:
                prereg = json.load(fh)
            prunes[prereg["id"]] = prereg
        except (ValueError, KeyError, OSError):
            problems.append(f"prereg unreadable: {f}")
    return prunes, problems


def canonical(entry: dict) -> bytes:
    return json.dumps(entry, sort_keys=True, separators=(",", ":")).encode()


def append_ledger(entry: dict) -> str:
    prev = ""
    if os.path.exists(LEDGER):
        with open(LEDGER, encoding="utf-8") as fh:
            lines = [l for l in fh.read().splitlines() if l.strip()]
        if lines:
            prev = json.loads(lines[-1])["entry_hash"]
    body = {k: v for k, v in entry.items() if k not in ("entry_hash", "prev_hash")}
    entry = {**body, "prev_hash": prev}
    entry["entry_hash"] = sha256_hex(prev.encode() + canonical(body))
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(LEDGER, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")
    return entry["entry_hash"]


def verify_ledger() -> tuple[list[dict], list[str]]:
    problems: list[str] = []
    entries: list[dict] = []
    if not os.path.exists(LEDGER):
        return entries, problems
    prev = ""
    with open(LEDGER, encoding="utf-8") as fh:
        for i, line in enumerate(fh):
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                problems.append(f"ledger JSON invalid at line {i + 1}")
                continue
            body = {k: v for k, v in e.items() if k not in ("entry_hash", "prev_hash")}
            expect = sha256_hex(e.get("prev_hash", "").encode() + canonical(body))
            if e.get("prev_hash") != prev:
                problems.append(f"ledger link broken at seq {e.get('seq', i)}")
            if e.get("entry_hash") != expect:
                problems.append(f"ledger hash mismatch at seq {e.get('seq', i)}")
            prev = e.get("entry_hash", "")
            entries.append(e)
    return entries, problems


# ---------------------------------------------------------------- settlement
def ticker_details(ticker: str) -> dict:
    """Kalshi ticker order is AWAY then HOME; suffix identifies the YES team."""
    m = re.fullmatch(r"KXNBAGAME-(\d{2}[A-Z]{3}\d{2})([A-Z]{3})([A-Z]{3})-([A-Z]{3})", ticker or "")
    if not m:
        return {}
    date, away, home, yes = m.groups()
    if yes not in (away, home):
        return {}
    return {"date_part": date, "away": away, "home": home, "yes_team": yes}


def ticker_teams(ticker: str) -> tuple[Optional[str], Optional[str], Optional[str]]:
    d = ticker_details(ticker)
    return (d.get("date_part"), d.get("away"), d.get("home")) if d else (None, None, None)


def official_result_for(date_part: str, first: str, second: str,
                        results: list[dict]) -> Optional[dict]:
    """Match date and team set, and require independently verified quarter sums."""
    if not date_part or not first or not second:
        return None
    try:
        day = int(date_part[5:7]); mon_abbr = date_part[2:5]
        yr = 2000 + int(date_part[0:2])
        mon = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
               "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11,
               "DEC": 12}[mon_abbr]
        want = f"{mon:02d}/{day:02d}/{yr}"
        iso = f"{yr}-{mon:02d}-{day:02d}"
    except (ValueError, KeyError, IndexError):
        return None
    for r in results:
        if r.get("date") not in (want, iso) and r.get("date_iso") != iso:
            continue
        if r.get("verified") is False or r.get("home_sum_matches_final") is False or r.get("away_sum_matches_final") is False:
            continue
        if r.get("home_sum_matches_final") is not True or r.get("away_sum_matches_final") is not True:
            if not (r.get("home_periods") and r.get("away_periods")):
                continue
            if sum(r["home_periods"]) != r.get("home", {}).get("score") or sum(r["away_periods"]) != r.get("away", {}).get("score"):
                continue
        tris = {r.get("home", {}).get("tri"), r.get("away", {}).get("tri")}
        if {first, second} <= tris and r.get("home", {}).get("score") is not None and r.get("away", {}).get("score") is not None:
            return r
    return None


def settle_open_picks(client: KalshiClient, entries: list[dict],
                      results: list[dict]) -> tuple[list[dict], list[dict]]:
    doc = load_json(f"{OUT_DIR}/trades.json") or []
    trades = doc.get("trades") if isinstance(doc, dict) else (doc or [])
    if not isinstance(trades, list):
        trades = []
    new_settlements: list[dict] = []
    for tr in trades:
        if tr.get("status") not in ("open", "pending_official", "settlement_mismatch"):
            continue
        ticker = tr["ticker"]
        try:
            data, _ = client.get_market(ticker)
            market = data.get("market", data)
        except KalshiHTTPError as exc:
            tr["settle_error"] = str(exc)[:160]
            continue
        result = market.get("result")
        if result not in ("yes", "no"):
            continue
        d = ticker_details(ticker)
        if not d:
            tr["status"] = "pending_official"
            tr["cross_check"] = "ticker_mapping_unverified"
            continue
        off = official_result_for(d["date_part"], d["away"], d["home"], results)
        tr["exchange_result"] = result
        tr["exchange_source"] = f"https://external-api.demo.kalshi.co/trade-api/v2/markets/{ticker}"
        if not off:
            tr["status"] = "pending_official"
            tr["cross_check"] = "official_row_not_yet_available"
            continue
        home, away = off["home"], off["away"]
        if home["score"] == away["score"]:
            tr["status"] = "pending_official"
            tr["cross_check"] = "official_tie_unresolved"
            continue
        official_winner = home["tri"] if int(home["score"]) > int(away["score"]) else away["tri"]
        yes_team = d["yes_team"]
        expected = "yes" if official_winner == yes_team else "no"
        if result != expected:
            tr["status"] = "settlement_mismatch"
            tr["cross_check"] = f"MISMATCH kalshi={result} official={expected}"
            tr["official_winner"] = official_winner
            continue
        won = (result == tr["side"])
        gross = (100 - tr["price_cents"]) * tr["count"] if won else -tr["price_cents"] * tr["count"]
        fee = float(tr.get("fee_cents") or 0)
        tr.update({"status": "settled", "settled_result": result, "gross_pnl_cents": gross,
                   "pnl_cents": round(gross - fee, 4), "official_winner": official_winner,
                   "cross_check": "match", "official_source": off.get("settled_from"), "settled_at": utcnow()})
        new_settlements.append({"pick_id": tr["pick_id"], "ticker": ticker, "side": tr["side"],
                                "price_cents": tr["price_cents"], "count": tr["count"], "result": result,
                                "gross_pnl_cents": gross, "fee_cents": fee, "pnl_cents": tr["pnl_cents"],
                                "cross_check": "match", "official_source": off.get("settled_from"),
                                "exchange_source": tr["exchange_source"], "settled_at": tr["settled_at"]})
    return trades, new_settlements


# ------------------------------------------------------------------ signals
def game_tip(d: dict):
    schedule = load_json("nbaref/data/schedule.json") or []
    if not isinstance(schedule, list):
        return None
    try:
        day = int(d["date_part"][5:7]); mon = d["date_part"][2:5]; yr = 2000 + int(d["date_part"][:2])
        date = datetime.strptime(f"{yr}-{mon}-{day:02d}", "%Y-%b-%d").strftime("%Y-%m-%d")
    except (ValueError, KeyError):
        return None
    for row in schedule:
        if row.get("date_et") == date and row.get("away") == d.get("away") and row.get("home") == d.get("home"):
            return parse_time(row.get("datetime_utc"))
    return None


def team_luck(team):
    rows = load_json("nbaref/data/luck.json") or []
    for row in rows if isinstance(rows, list) else []:
        if row.get("tricode") == team:
            try:
                return float(row.get("luck_z"))
            except (ValueError, TypeError):
                return None
    return None


def fee_cents(count, price_cents):
    return round(kalshi_taker_fee(count, price_cents / 100) * 100, 4)


def h1_signals(client: KalshiClient, prunes: dict, results: list[dict],
               snapshot: dict) -> tuple[list[dict], dict]:
    diag: dict[str, Any] = {"gates": [], "blocked_reasons": []}
    snap_age = age_minutes(snapshot.get("latest_market_retrieved_at") or snapshot.get("generated_at", ""))
    ok = snap_age is not None and 0 <= snap_age <= KALSHI_SNAPSHOT_MAX_AGE_MIN
    diag["gates"].append({"gate": "freshness_kalshi", "pass": ok,
                          "detail": f"snapshot age {round(snap_age,1) if snap_age is not None else 'unavailable'} min "
                                    f"(limit {KALSHI_SNAPSHOT_MAX_AGE_MIN})"})
    if not ok:
        diag["blocked_reasons"].append("freshness_kalshi")

    r_age_h = None
    r_src = None
    rdoc = load_json(NBA_RESULTS)
    if rdoc and rdoc.get("games"):
        newest = max((g.get("verified_at") or "" for g in rdoc["games"]), default="")
        a = age_minutes(newest)
        r_age_h = a / 60.0 if a is not None else None
        r_src = NBA_RESULTS
    if r_age_h is None:
        # Read-only fallback: nbaref official feed (session ccf111af), whose
        # own gates verify schedule x box score x quarter sums.
        nb = load_json("nbaref/data/status.json")
        if nb and nb.get("built_at"):
            a = age_minutes(nb["built_at"][:19] + "Z" if not nb["built_at"].endswith("Z")
                            else nb["built_at"][:19])
            # built_at like 2026-12-16T07:38:31+00:00 -> normalize
            try:
                from datetime import datetime as _dt
                bt = nb["built_at"]
                tparse = _dt.fromisoformat(bt)
                r_age_h = (datetime.now(timezone.utc) - tparse).total_seconds() / 3600.0
                r_src = "nbaref/data/status.json"
            except ValueError:
                r_age_h = None
    ok_r = r_age_h is not None and r_age_h <= NBA_RESULTS_MAX_AGE_H
    diag["gates"].append({"gate": "freshness_nba_results", "pass": ok_r,
                          "detail": f"source={r_src} age "
                                    f"{r_age_h and round(r_age_h,1)} h (limit {NBA_RESULTS_MAX_AGE_H})"})
    if not ok_r:
        diag["blocked_reasons"].append("freshness_nba_results")

    h1 = prunes.get("H1")
    if not h1:
        diag["blocked_reasons"].append("prereg_H1_missing_or_tampered")
        diag["gates"].append({"gate": "prereg_frozen", "pass": False,
                              "detail": "H1 pre-registration unavailable"})
        return [], diag
    diag["gates"].append({"gate": "prereg_frozen", "pass": True,
                          "detail": "H1 hash verified against REGISTER.json"})

    signals: list[dict] = []
    if diag["blocked_reasons"]:
        return signals, diag

    thr = h1["thresholds"]
    markets = snapshot.get("markets") or []
    for m in markets:
        ticker = m.get("ticker") or ""
        if not ticker.startswith("KXNBAGAME") or m.get("status") not in ("active", "open") or m.get("result") in ("yes", "no"):
            continue
        d = ticker_details(ticker)
        if not d:
            continue
        quote_stamp = m.get("retrieved_at") or snapshot.get("latest_market_retrieved_at") or snapshot.get("generated_at")
        quote_age = age_minutes(quote_stamp)
        if quote_age is None or not 0 <= quote_age <= KALSHI_SNAPSHOT_MAX_AGE_MIN:
            continue
        close = parse_time(m.get("close_time"))
        tip = game_tip(d)
        if not close or (close - datetime.now(timezone.utc)).total_seconds() < 7200 or not tip or (tip - datetime.now(timezone.utc)).total_seconds() < 7200:
            continue
        yes_ask = m.get("yes_ask")
        if yes_ask is None or not 0 < float(yes_ask) <= thr["longshot_max_yes_price"]:
            continue
        no_depth = m.get("no_ask_size")
        if no_depth is None:
            no_depth = m.get("yes_bid_size")
        if no_depth is None or float(no_depth) < thr["min_no_depth"]:
            continue
        luck = {team: team_luck(team) for team in (d["away"], d["home"])}
        if any(z is None for z in luck.values()) or any(abs(z) >= 2.5 for z in luck.values()):
            continue
        est = estimate_game(d["home"], d["away"], results)
        if est.get("disagreement_pp") is None:
            diag["blocked_reasons"].append("estimators_unavailable")
            diag["gates"].append({"gate": "estimators_available", "pass": False,
                                  "detail": est.get("headline", "")})
            return [], diag
        if est["disagreement_pp"] > thr["max_estimator_disagreement_pp"]:
            continue
        p_home = est["blend"]["p"]
        p_fair = p_home if d["yes_team"] == d["home"] else 1 - p_home
        no_ask = m.get("no_ask")
        if no_ask is None and m.get("yes_bid") is not None:
            no_ask = round(1 - float(m["yes_bid"]), 4)
        if no_ask is None or not 0 < float(no_ask) < 1:
            continue
        price_cents = int(round(float(no_ask) * 100))
        if not 1 <= price_cents <= 99:
            continue
        count = h1["signal"]["size_contracts"]
        edge = (1.0 - p_fair) - float(no_ask)
        if edge * 100 - fee_cents(count, price_cents) / count < thr["min_edge_vs_model_cents"]:
            continue
        signals.append({
            "pick_id": f"P-{uuid.uuid4().hex[:12]}", "strategy": "H1",
            "prereg_file": "strategies/prereg/H1_fav_longshot.json", "ticker": ticker,
            "action": "buy", "side": "no", "price_cents": price_cents, "count": count,
            "yes_ask": float(yes_ask), "no_ask": float(no_ask), "no_ask_depth": float(no_depth),
            "p_fair_yes": round(p_fair, 4), "edge_cents": round(edge * 100, 2),
            "fee_cents": fee_cents(count, price_cents), "estimators": est, "luck_z": luck,
            "home": d["home"], "away": d["away"], "yes_team": d["yes_team"],
            "tip_utc": tip.isoformat().replace("+00:00", "Z"), "created_at": utcnow(),
            "source_url": m.get("source_url") or f"https://external-api.demo.kalshi.co/trade-api/v2/markets/{ticker}",
        })
    diag["gates"].append({"gate": "disagreement_gate", "pass": True,
                          "detail": f"applied <= {thr['max_estimator_disagreement_pp']}pp "
                                    f"to {len(signals)} candidate(s)"})
    return signals, diag


# ------------------------------------------------------------------- H5/H6
def fee_per_contract_cents(price: float, fee_rate: float = 0.07) -> float:
    """Estimated Kalshi fee per contract: fee_rate * p * (1-p) dollars.
    Fee schedule UNVERIFIED (flagged) — see config/kalshi.json fees block."""
    return round(fee_rate * price * (1.0 - price) * 100.0, 3)


def load_quote_history() -> list[dict]:
    """Price history for jump detection: shadow-trader polls + trade prints."""
    doc = load_json("data/shadow_quotes.json") or {}
    quotes = doc.get("quotes") if isinstance(doc, dict) else None
    return quotes or []


def _minutes_to_close(close_time: str) -> Optional[float]:
    try:
        t = datetime.strptime(close_time, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return (t - datetime.now(timezone.utc)).total_seconds() / 60.0
    except (ValueError, TypeError):
        return None


def _open_tickers(trades: list[dict]) -> set:
    return {t["ticker"] for t in trades
            if t.get("status") in ("open", "pending_official", "order_placed",
                                   "recorded_not_placed (auto_place off)")}


def h5_signals(snapshot: dict, prunes: dict, trades: list[dict]) -> tuple[list[dict], dict]:
    """H5 depth-imbalance (value-filtered) on KXNBAGAME top-of-book."""
    diag: dict[str, Any] = {"gates": [], "blocked_reasons": []}
    h5 = prunes.get("H5")
    if not h5:
        diag["blocked_reasons"].append("prereg_H5_missing_or_tampered")
        return [], diag
    thr = h5["thresholds"]
    signals: list[dict] = []
    open_t = _open_tickers(trades)
    for m in (snapshot.get("markets") or []):
        ticker = (m.get("ticker") or "").upper()
        if not ticker.startswith("KXNBAGAME") or m.get("result") in ("yes", "no"):
            continue
        if ticker in open_t:
            continue
        mtc = _minutes_to_close(m.get("close_time") or "")
        if mtc is None or mtc < thr["min_minutes_to_close"]:
            continue
        try:
            d_yes_bid = float(m.get("no_ask_size") or 0)   # complementary books
            d_no_bid = float(m.get("yes_ask_size") or 0)
            total = d_yes_bid + d_no_bid
        except (TypeError, ValueError):
            continue
        if total < thr["min_total_depth"]:
            continue
        imb = (d_yes_bid - d_no_bid) / total
        if abs(imb) < thr["imbalance_enter"]:
            continue
        side = "yes" if imb > 0 else "no"
        try:
            entry = float(m.get(f"{side}_ask") or 0)
            last = float(m.get("last_price") or 0)
        except (TypeError, ValueError):
            continue
        if entry <= 0 or entry > thr["max_entry_price"]:
            continue
        model_raw = max(0.05, min(0.95, 0.5 + thr["prob_scale"] * imb))
        w = thr["market_anchor_weight"]
        anchored = w * model_raw + (1 - w) * last if last > 0 else model_raw
        edge = (anchored - entry) * 100
        if edge < thr["min_edge_vs_model_cents"]:
            continue
        p_fair_yes = anchored if side == "yes" else 1.0 - anchored
        signals.append({
            "pick_id": f"P-{uuid.uuid4().hex[:12]}",
            "strategy": "H5",
            "category": "single",
            "prereg_file": "strategies/prereg/H5_depth_imbalance.json",
            "ticker": ticker, "action": "buy", "side": side,
            "price_cents": int(round(entry * 100)),
            "count": h5["signal"]["size_contracts"],
            "p_fair_yes": round(p_fair_yes, 4),
            "edge_cents": round(edge, 2),
            "est_fee_cents_per_contract": fee_per_contract_cents(entry),
            "detail": {"imbalance": round(imb, 4), "yes_bid_depth": d_yes_bid,
                       "no_bid_depth": d_no_bid, "total_depth": total,
                       "model_raw": round(model_raw, 4),
                       "anchored": round(anchored, 4),
                       "minutes_to_close": round(mtc, 1)},
            "created_at": utcnow(),
        })
    diag["gates"].append({"gate": "prereg_frozen", "pass": True,
                          "detail": "H5 hash verified against REGISTER.json"})
    diag["gates"].append({"gate": "h5_candidates", "pass": True,
                          "detail": f"{len(signals)} candidate(s) after depth/value gates"})
    return signals, diag


def h6_signals(snapshot: dict, history: list[dict], prunes: dict,
               trades: list[dict]) -> tuple[list[dict], dict]:
    """H6 jump-fade (non-extreme band) using quote history."""
    diag: dict[str, Any] = {"gates": [], "blocked_reasons": []}
    h6 = prunes.get("H6")
    if not h6:
        diag["blocked_reasons"].append("prereg_H6_missing_or_tampered")
        return [], diag
    thr = h6["thresholds"]
    signals: list[dict] = []
    open_t = _open_tickers(trades)
    m_by_t = {(m.get("ticker") or "").upper(): m
              for m in (snapshot.get("markets") or [])}
    by_t: dict[str, list[dict]] = {}
    for q in history:
        t = (q.get("ticker") or "").upper()
        if t in m_by_t and q.get("price") is not None:
            by_t.setdefault(t, []).append(q)
    now = datetime.now(timezone.utc)
    for ticker, ticks in by_t.items():
        if ticker in open_t:
            continue
        m = m_by_t[ticker]
        if not ticker.startswith("KXNBAGAME") or m.get("result") in ("yes", "no"):
            continue
        mtc = _minutes_to_close(m.get("close_time") or "")
        if mtc is None or mtc < thr["min_minutes_to_close"]:
            continue
        ticks.sort(key=lambda x: x.get("quoted_at", ""))
        t2, t1 = ticks[-1], ticks[-2]
        try:
            p2, p1 = float(t2["price"]), float(t1["price"])
            t2_at = datetime.strptime(t2["quoted_at"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
            t1_at = datetime.strptime(t1["quoted_at"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        except (ValueError, TypeError, KeyError):
            continue
        if (t2_at - t1_at).total_seconds() / 60.0 > thr["lookback_minutes"]:
            continue
        if (now - t2_at).total_seconds() / 60.0 > thr["lookback_minutes"]:
            continue
        delta = round(p2 - p1, 4)  # cents-precision: 0.50 -> 0.40 is exactly -0.10
        if abs(delta) < thr["jump"]:
            continue
        if not (thr["price_band_min"] <= p2 <= thr["price_band_max"]):
            continue
        try:
            total_depth = float(m.get("yes_ask_size") or 0) + float(m.get("no_ask_size") or 0)
        except (TypeError, ValueError):
            continue
        if total_depth < thr["min_total_depth"]:
            continue
        side = "yes" if delta <= -thr["jump"] else "no"
        try:
            entry = float(m.get(f"{side}_ask") or 0)
        except (TypeError, ValueError):
            continue
        if entry <= 0:
            continue
        est_fee = fee_per_contract_cents(entry, thr.get("fee_rate_assumed", 0.07))
        after_fee_edge = thr["reversion_prior"] * 100 - est_fee
        if after_fee_edge < thr["min_after_fee_edge_cents"]:
            continue
        model_p = max(0.05, min(0.95, entry + thr["reversion_prior"]))
        p_fair_yes = model_p if side == "yes" else 1.0 - model_p
        signals.append({
            "pick_id": f"P-{uuid.uuid4().hex[:12]}",
            "strategy": "H6",
            "category": "single",
            "prereg_file": "strategies/prereg/H6_jump_fade.json",
            "ticker": ticker, "action": "buy", "side": side,
            "price_cents": int(round(entry * 100)),
            "count": h6["signal"]["size_contracts"],
            "p_fair_yes": round(p_fair_yes, 4),
            "edge_cents": round(after_fee_edge, 2),
            "est_fee_cents_per_contract": est_fee,
            "detail": {"delta": round(delta, 4), "prev_price": p1,
                       "jumped_price": p2, "gap_minutes": round((t2_at - t1_at).total_seconds() / 60.0, 1),
                       "total_depth": total_depth, "model_p": round(model_p, 4)},
            "created_at": utcnow(),
        })
    diag["gates"].append({"gate": "prereg_frozen", "pass": True,
                          "detail": "H6 hash verified against REGISTER.json"})
    diag["gates"].append({"gate": "h6_candidates", "pass": True,
                          "detail": f"{len(signals)} candidate(s) after jump/band/fee gates"})
    return signals, diag


# ------------------------------------------------------------------- main
def main() -> int:
    os.makedirs(OUT_DIR, exist_ok=True)
    config = load_json(CONFIG_PATH) or {}
    auto_place_requested = bool(config.get("auto_place_demo_orders", False))
    auto_place = auto_place_requested
    max_per_trade = int(config.get("max_contracts_per_trade", 5))
    max_exposure = int(config.get("max_open_exposure_cents", 5000))
    max_trades = int(config.get("max_trades_per_run", 3))

    prunes, prereg_problems = verify_preregs()
    entries, ledger_problems = verify_ledger()
    if ledger_problems:
        print("LEDGER INTEGRITY FAILURE — aborting:", ledger_problems)
        return 5
    if prereg_problems:
        print("PREREG FAILURE — aborting:", prereg_problems)
        return 6

    client = KalshiClient()
    # A config toggle alone must never enable unsigned order requests. Demo
    # order placement requires both rotated credentials and an HTTPS demo URL.
    if auto_place and (not demo_ordering_enabled(auto_place, client) or os.environ.get("ENABLE_DEMO_TRADES", "1") == "0"):
        print("DEMO ORDER BLOCKED: rotated credentials and approved HTTPS demo host are required; explicit environment disable is also honored")
        auto_place = False
    results = load_results()
    snapshot = snapshot_for_signals()

    # ---- settle ----
    trades, new_setts = settle_open_picks(client, entries, results)
    for s in new_setts:
        append_ledger({"seq": len(entries) + 1, "ts": utcnow(), "kind": "settlement",
                       "pick_id": s["pick_id"], "data": s})
        entries = verify_ledger()[0]

    # ---- equity (simulated fills only; demo account balance is separate) ----
    def executed(tr):
        return tr.get("execution") == "simulated" and tr.get("status") in ("open", "pending_official", "settled", "settlement_mismatch")
    cash = START_PAPER_CASH_CENTS
    for tr in trades:
        if executed(tr):
            cash -= tr["price_cents"] * tr["count"] + float(tr.get("fee_cents") or 0)
            if tr.get("status") == "settled" and tr.get("settled_result") == tr.get("side"):
                cash += 100 * tr["count"]
    open_cost = sum(tr["price_cents"] * tr["count"] for tr in trades
                    if executed(tr) and tr.get("status") in ("open", "pending_official", "settlement_mismatch"))
    account_balance = None
    if client.private_key is not None:
        try:
            bal, _ = client.get_balance()
            account_balance = bal
        except KalshiHTTPError as exc:
            account_balance = {"error": str(exc)[:200]}
    else:
        account_balance = {"error": client.auth_reason}

    # ---- signals + orders (H1 model value, H5 depth imbalance, H6 jump fade) ----
    signals, diag = h1_signals(client, prunes, results, snapshot)
    hist = load_quote_history()
    h5_sigs, h5_diag = h5_signals(snapshot, prunes, trades)
    h6_sigs, h6_diag = h6_signals(snapshot, hist, prunes, trades)
    for d, tag in ((h5_diag, "H5"), (h6_diag, "H6")):
        diag["gates"].extend(d.get("gates", []))
        for r in d.get("blocked_reasons", []):
            diag["blocked_reasons"].append(f"{tag}:{r}")
    signals = signals + h5_sigs + h6_sigs
    if auto_place_requested and not auto_place:
        diag["blocked_reasons"].append("demo_credentials_missing_or_non_demo_host")
    diag["demo_auth"] = client.auth_reason
    diag["execution_mode"] = "kalshi_demo" if auto_place and demo_ordering_enabled(True, client) and os.environ.get("ENABLE_DEMO_TRADES", "1") != "0" else "simulated"
    placed = []
    for sig in signals:
        if len(placed) >= max_trades:
            break
        if any(t.get("ticker") == sig["ticker"] and t.get("status") in ("open", "pending_official", "order_accepted_unfilled", "settlement_mismatch") for t in trades):
            continue
        cost = sig["price_cents"] * min(sig["count"], max_per_trade)
        if open_cost + cost > max_exposure:
            diag["blocked_reasons"].append("max_open_exposure")
            break
        sig["count"] = min(sig["count"], max_per_trade)
        sig["fee_cents"] = fee_cents(sig["count"], sig["price_cents"])
        # PRE-TIP: hash the pick into the ledger BEFORE any order or simulated fill.
        h = append_ledger({"seq": len(entries) + 1, "ts": utcnow(),
                           "kind": "pick_pre_tip", "pick_id": sig["pick_id"],
                           "data": {k: sig[k] for k in
                                    ("strategy", "ticker", "action", "side", "price_cents", "count", "p_fair_yes",
                                     "edge_cents", "fee_cents", "prereg_file", "tip_utc", "source_url")}})
        entries = verify_ledger()[0]
        sig["ledger_hash"] = h
        rec = dict(sig)
        if auto_place and demo_ordering_enabled(True, client) and os.environ.get("ENABLE_DEMO_TRADES", "1") != "0":
            try:
                order, prov = client.create_order(
                    ticker=sig["ticker"], action="buy", side=sig["side"], count=sig["count"], price=sig["price_cents"],
                    order_type="limit", client_order_id=str(uuid.uuid5(uuid.NAMESPACE_URL, sig["pick_id"])))
                rec["execution"] = "kalshi_demo"
                rec["order_response"] = order
                rec["order_http_status"] = prov.status
                order_obj = order.get("order", order)
                filled = int(float(order_obj.get("fill_count") or order_obj.get("filled_count") or 0))
                rec["filled_count"] = filled
                rec["status"] = "open" if filled > 0 else "order_accepted_unfilled"
                if filled > 0:
                    rec["count"] = filled
            except (KalshiHTTPError, KalshiAuthError) as exc:
                rec["status"] = "order_failed"
                rec["execution"] = "kalshi_demo"
                rec["order_error"] = str(exc)[:300]
            time.sleep(0.4)
        else:
            rec["status"] = ("recorded_not_placed (credentials or demo-host gate)"
                             if auto_place_requested else
                             "recorded_not_placed (auto_place off)")
            rec["status"] = "open"
            rec["execution"] = "simulated"
            rec["execution_note"] = "simulated fill at recorded executable ask; no order sent"
        placed.append(rec)
        if rec.get("status") == "open" and rec.get("execution") == "simulated":
            open_cost += cost

    trades.extend(placed)

    # Recompute simulated equity after extending the ledger so new fills are
    # included exactly once (the earlier cash value covers previous trades).
    cash = START_PAPER_CASH_CENTS
    for tr in trades:
        if executed(tr):
            cash -= tr["price_cents"] * tr["count"] + float(tr.get("fee_cents") or 0)
            if tr.get("status") == "settled" and tr.get("settled_result") == tr.get("side"):
                cash += 100 * tr["count"]

    # ---- outputs ----
    with open(f"{OUT_DIR}/trades.json", "w", encoding="utf-8") as fh:
        json.dump({"generated_at": utcnow(), "mode": "demo/simulated",
                   "trades": trades}, fh, indent=1)
    with open(f"{OUT_DIR}/signals.json", "w", encoding="utf-8") as fh:
        json.dump({"generated_at": utcnow(), "signals": signals,
                   "gates": diag}, fh, indent=1)
    simulated = [t for t in trades if t.get("execution") == "simulated"]
    demo = [t for t in trades if t.get("execution") == "kalshi_demo"]
    realized = sum(t.get("pnl_cents") or 0 for t in simulated if t.get("status") == "settled")
    demo_realized = sum(t.get("pnl_cents") or 0 for t in demo if t.get("status") == "settled")
    with open(f"{OUT_DIR}/equity.json", "w", encoding="utf-8") as fh:
        json.dump({"generated_at": utcnow(),
                   "paper_start_cash_cents": START_PAPER_CASH_CENTS, "paper_cash_cents": round(cash, 4),
                   "realized_pnl_cents": round(realized, 4), "demo_realized_pnl_cents": round(demo_realized, 4),
                   "open_exposure_cents": open_cost,
                   "open_picks": sum(1 for t in simulated if t.get("status") in ("open", "pending_official", "settlement_mismatch")),
                   "settled_picks": sum(1 for t in simulated if t.get("status") == "settled"),
                   "demo_open_picks": sum(1 for t in demo if t.get("status") in ("open", "pending_official", "settlement_mismatch")),
                   "demo_settled_picks": sum(1 for t in demo if t.get("status") == "settled"),
                   "kalshi_demo_balance": account_balance,
                   "note": "paper cash is simulated; demo account balance and demo PnL are separate and never pooled"}, fh, indent=1)

    print(f"signals={len(signals)} placed={len(placed)} settled={len(new_setts)} "
          f"open_exposure={open_cost}c cash={cash}c")
    if diag["blocked_reasons"]:
        print("blocked:", sorted(set(diag["blocked_reasons"])))
    return 0


def self_test_order() -> int:
    """API health check (NOT a strategy trade): place a 1-contract limit order
    far from the touch (buy YES @ 1c on a ~50c market), capture the response,
    cancel it immediately. Verifies Ed25519 POST signing end-to-end. Any fill
    risk is negligible and demo-only; result recorded in data/paper/self_test.json."""
    # Cooldown: one self-test per 6h keeps the demo order log readable.
    st_path = f"{OUT_DIR}/self_test.json"
    if os.path.exists(st_path):
        try:
            prev = json.load(open(st_path, encoding="utf-8"))
            a = age_minutes(prev.get("at", ""))
            # Cooldown arms only after a SUCCESSFUL place+cancel (its purpose is
            # to keep the demo order log readable); skip records and failed
            # attempts must never block the next run's order-path verification.
            if a is not None and a < 360 and prev.get("order_ok") is True:
                print(f"self-test cooldown ({a:.0f} min old); skipping")
                return 0
        except (ValueError, OSError):
            pass
    snapshot = snapshot_for_signals()
    markets = [m for m in (snapshot.get("markets") or [])
               if (m.get("ticker") or "").upper().startswith("KXNBAGAME")
               and m.get("result") not in ("yes", "no")]
    if not markets:
        print("self-test: no open KXNBAGAME market in snapshot; skipping")
        os.makedirs(OUT_DIR, exist_ok=True)
        with open(st_path, "w", encoding="utf-8") as fh:
            json.dump({"at": utcnow(), "skipped": True,
                       "reason": "no open KXNBAGAME market in snapshot "
                                 "(checked latest_snapshot.json)"},
                      fh, indent=1)
        return 0
    m = next((m for m in markets if m.get("yes_bid") is not None and float(m["yes_bid"]) > 0.05), markets[0])
    client = KalshiClient()
    if not demo_ordering_enabled(True, client) or os.environ.get("ENABLE_DEMO_TRADES", "1") == "0":
        reason = client.auth_reason if client.private_key is None else "demo trading explicitly disabled or approved HTTPS demo host unavailable"
        print(f"self-test SKIPPED: {reason}; no order submitted")
        os.makedirs(OUT_DIR, exist_ok=True)
        with open(f"{OUT_DIR}/self_test.json", "w", encoding="utf-8") as fh:
            json.dump({"at": utcnow(), "skipped": True, "reason": reason}, fh, indent=1)
        return 0
    out = {"at": utcnow(), "ticker": m.get("ticker"), "purpose":
           "auth/order-path health check (not a strategy trade)"}
    try:
        order, prov = client.create_order(ticker=m["ticker"], action="buy",
                                          side="yes", count=1, price=1,
                                          order_type="limit", time_in_force="good_till_canceled",
                                          client_order_id=str(uuid.uuid4()))
        out["order_ok"] = True
        out["http_status"] = prov.status
        out["response"] = order
        oid = None
        o = order.get("order") or order
        oid = o.get("order_id")
        if oid:
            try:
                cancelled, cprov = client.cancel_order(oid)
                out["cancel_ok"] = True
                out["cancel_response"] = cancelled
            except KalshiHTTPError as exc:
                out["cancel_ok"] = False
                out["cancel_error"] = str(exc)[:300]
    except KalshiHTTPError as exc:
        out["order_ok"] = False
        out["error"] = str(exc)[:400]
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(f"{OUT_DIR}/self_test.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    print("self-test:", json.dumps({k: out[k] for k in out if k != "response"})[:500])
    return 0 if out.get("order_ok") else 1


if __name__ == "__main__":
    if "--self-test-order" in sys.argv:
        sys.exit(self_test_order())
    sys.exit(main())
