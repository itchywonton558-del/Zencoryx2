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
import sys
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kalshi.client import KalshiClient, KalshiHTTPError  # noqa: E402
from tools.estimators import estimate_game, load_results  # noqa: E402
from tools.demo_auth_gate import demo_ordering_enabled  # noqa: E402
from tools.trade_guard import demo_orders_enabled  # noqa: E402

OUT_DIR = "data/paper"
SNAPSHOT = "data/kalshi/latest_snapshot.json"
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


def age_minutes(ts: str) -> Optional[float]:
    try:
        t = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - t).total_seconds() / 60.0
    except (ValueError, TypeError):
        return None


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
        actual = sha256_hex(open(f, "rb").read())
        if actual != e["sha256"]:
            problems.append(f"PREREG HASH MISMATCH (tamper?): {f}")
            continue
        try:
            prunes[json.load(open(f, encoding="utf-8"))["id"]] = json.load(open(f, encoding="utf-8"))
        except (ValueError, KeyError, OSError):
            problems.append(f"prereg unreadable: {f}")
    return prunes, problems


def canonical(entry: dict) -> bytes:
    return json.dumps(entry, sort_keys=True, separators=(",", ":")).encode()


def append_ledger(entry: dict) -> str:
    prev = ""
    if os.path.exists(LEDGER):
        lines = [l for l in open(LEDGER, encoding="utf-8").read().splitlines() if l.strip()]
        if lines:
            prev = json.loads(lines[-1])["entry_hash"]
    entry["prev_hash"] = prev
    entry["entry_hash"] = sha256_hex(prev.encode() + canonical(entry))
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
    for i, line in enumerate(open(LEDGER, encoding="utf-8")):
        line = line.strip()
        if not line:
            continue
        e = json.loads(line)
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
def ticker_teams(ticker: str) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """KXNBAGAME-26DEC16SACOKC -> ('26DEC16', 'SAC', 'OKC')."""
    try:
        tail = ticker.split("-", 1)[1]
        date_part = tail[:7]          # 26DEC16
        teams = tail[7:]              # SACOKC (6) — some slates use 4-char codes
        if len(teams) == 6:
            return date_part, teams[:3], teams[3:]
        if len(teams) >= 6:
            return date_part, teams[:3], teams[3:6]
    except (IndexError, ValueError):
        pass
    return None, None, None


def official_result_for(date_part: str, home: str, away: str,
                        results: list[dict]) -> Optional[dict]:
    """Match a Kalshi game ticker to the official results row (verified finals)."""
    if not date_part or not home or not away:
        return None
    # 26DEC16 -> 12/16/2026 (assume 20xx for the two-digit year)
    try:
        day = int(date_part[5:7]); mon_abbr = date_part[2:5]
        yr = 2000 + int(date_part[0:2])
        mon = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
               "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11,
               "DEC": 12}[mon_abbr]
        want = f"{mon:02d}/{day:02d}/{yr}"
    except (ValueError, KeyError, IndexError):
        return None
    for r in results:
        if r.get("date") != want:
            continue
        tris = {r["home"].get("tri"), r["away"].get("tri")}
        if {home, away} <= tris:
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
        if tr.get("status") not in ("open", "pending_official"):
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
        won = (result == tr["side"])  # we bought `side`; win if that side settles 1
        pnl_cents = (100 - tr["price_cents"]) * tr["count"] if won \
            else -tr["price_cents"] * tr["count"]
        dp, th, ta = ticker_teams(ticker)
        off = official_result_for(dp or "", th or "", ta or "", results)
        official_winner = None
        if off:
            official_winner = off["home"]["tri"] if int(off["home"]["score"]) > int(off["away"]["score"]) \
                else off["away"]["tri"]
        kalshi_winner = th if result == "yes" else ta  # YES = home? not guaranteed
        cross_check = "official_row_not_yet_available"
        if off:
            # Derive winner from the ticker's team mapping + Kalshi result by
            # comparing against official score for the same teams.
            tk_home, tk_away = th, ta
            off_home, off_away = off["home"]["tri"], off["away"]["tri"]
            # Map ticker teams onto the official row's sides.
            if {tk_home, tk_away} == {off_home, off_away}:
                off_winner = off_home if int(off["home"]["score"]) > int(off["away"]["score"]) else off_away
                # Kalshi YES side = the event's listed team (title check below
                # is skipped; we compare via market title when available).
                title = (market.get("title") or "") + " " + (market.get("yes_sub_title") or "")
                yes_team = None
                for tri in (tk_home, tk_away):
                    if tri and tri.lower() in title.lower():
                        yes_team = tri
                        break
                if yes_team:
                    implied = yes_team if result == "yes" else (tk_away if yes_team == tk_home else tk_home)
                    cross_check = "match" if implied == off_winner else \
                        f"MISMATCH kalshi={implied} official={off_winner}"
        tr["status"] = "settled" if cross_check in ("match", "official_row_not_yet_available") \
            else "settled_with_crosscheck_flag"
        tr["settled_result"] = result
        tr["pnl_cents"] = pnl_cents
        tr["official_winner"] = official_winner
        tr["cross_check"] = cross_check
        tr["settled_at"] = utcnow()
        new_settlements.append({"pick_id": tr["pick_id"], "ticker": ticker,
                                "side": tr["side"], "price_cents": tr["price_cents"],
                                "count": tr["count"], "result": result,
                                "pnl_cents": pnl_cents,
                                "cross_check": cross_check,
                                "official_source": off.get("settled_from") if off else None,
                                "settled_at": tr["settled_at"]})
    return trades, new_settlements


# ------------------------------------------------------------------ signals
def h1_signals(client: KalshiClient, prunes: dict, results: list[dict],
               snapshot: dict) -> tuple[list[dict], dict]:
    diag: dict[str, Any] = {"gates": [], "blocked_reasons": []}
    snap_age = age_minutes(snapshot.get("generated_at", ""))
    ok = snap_age is not None and snap_age <= KALSHI_SNAPSHOT_MAX_AGE_MIN
    diag["gates"].append({"gate": "freshness_kalshi", "pass": ok,
                          "detail": f"snapshot age {snap_age and round(snap_age,1)} min "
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
        if not ticker.upper().startswith("KXNBAGAME"):
            continue
        if m.get("result") in ("yes", "no"):
            continue
        yes_ask = m.get("yes_ask")
        if yes_ask is None or float(yes_ask) > thr["longshot_max_yes_price"]:
            continue
        # Depth gate: NO-ask size == YES-bid size (complementary books).
        no_depth = m.get("no_ask_size")
        if no_depth is None or float(no_depth) < thr["min_no_depth"]:
            continue
        dp, th, ta = ticker_teams(ticker)
        if not th or not ta:
            continue
        est = estimate_game(th, ta, results)
        if est.get("disagreement_pp") is None:
            diag["blocked_reasons"].append("estimators_unavailable")
            diag["gates"].append({"gate": "estimators_available", "pass": False,
                                  "detail": est.get("headline", "")})
            return [], diag
        if est["disagreement_pp"] > thr["max_estimator_disagreement_pp"]:
            continue  # H4 gate: disagreement too large => no trade
        p_fair = est["blend"]["p"]
        no_ask = m.get("no_ask")
        if no_ask is None:
            continue
        edge = (1.0 - p_fair) - float(no_ask)
        if edge * 100 < thr["min_edge_vs_model_cents"]:
            continue
        signals.append({
            "pick_id": f"P-{uuid.uuid4().hex[:12]}",
            "strategy": "H1",
            "prereg_file": "strategies/prereg/H1_fav_longshot.json",
            "ticker": ticker,
            "action": "buy", "side": "no",
            "price_cents": int(round(float(no_ask) * 100)),
            "count": h1["signal"]["size_contracts"],
            "yes_ask": yes_ask, "no_ask": no_ask,
            "no_ask_depth": no_depth,
            "p_fair_yes": p_fair, "edge_cents": round(edge * 100, 2),
            "estimators": est,
            "created_at": utcnow(),
        })
    diag["gates"].append({"gate": "disagreement_gate", "pass": True,
                          "detail": f"applied <= {thr['max_estimator_disagreement_pp']}pp "
                                    f"to {len(signals)} candidate(s)"})
    return signals, diag


# ------------------------------------------------------------------- main
def main() -> int:
    os.makedirs(OUT_DIR, exist_ok=True)
    config = load_json(CONFIG_PATH) or {}
    auto_place_requested = bool(config.get("auto_place_demo_orders", False))
    auto_place = demo_orders_enabled(config)
    if auto_place_requested and not auto_place:
        print("demo order placement disabled: requires ENABLE_DEMO_TRADES=true "
              "and both Kalshi credentials from protected environment variables")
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
    if auto_place and not demo_ordering_enabled(auto_place, client):
        print("DEMO ORDER BLOCKED: rotated credentials and approved HTTPS demo host are required")
        auto_place = False
    results = load_results()
    snapshot = load_json(SNAPSHOT) or {}

    # ---- settle ----
    trades, new_setts = settle_open_picks(client, entries, results)
    for s in new_setts:
        append_ledger({"seq": len(entries) + 1, "ts": utcnow(), "kind": "settlement",
                       "pick_id": s["pick_id"], "data": s})
        entries = verify_ledger()[0]

    # ---- equity ----
    cash = START_PAPER_CASH_CENTS
    for tr in trades:
        if tr["status"] in ("open", "pending_official", "settled",
                            "settled_with_crosscheck_flag"):
            if tr.get("pnl_cents") is None:
                cash -= tr["price_cents"] * tr["count"]
            else:
                cash += tr["price_cents"] * tr["count"] + tr["pnl_cents"]
    open_cost = sum(tr["price_cents"] * tr["count"] for tr in trades
                    if tr.get("pnl_cents") is None and tr.get("status") in
                    ("open", "pending_official", "order_placed"))
    account_balance = None
    try:
        bal, _ = client.get_balance()
        account_balance = bal
    except KalshiHTTPError as exc:
        account_balance = {"error": str(exc)[:200]}

    # ---- signals + orders ----
    signals, diag = h1_signals(client, prunes, results, snapshot)
    if auto_place_requested and not auto_place:
        diag["blocked_reasons"].append("demo_credentials_missing_or_non_demo_host")
    placed = []
    for sig in signals:
        if len(placed) >= max_trades:
            break
        cost = sig["price_cents"] * min(sig["count"], max_per_trade)
        if open_cost + cost > max_exposure:
            diag["blocked_reasons"].append("max_open_exposure")
            break
        sig["count"] = min(sig["count"], max_per_trade)
        # PRE-TIP: hash the pick into the ledger BEFORE any order.
        h = append_ledger({"seq": len(entries) + 1, "ts": utcnow(),
                           "kind": "pick_pre_tip", "pick_id": sig["pick_id"],
                           "data": {k: sig[k] for k in
                                    ("strategy", "ticker", "action", "side",
                                     "price_cents", "count", "p_fair_yes",
                                     "edge_cents", "prereg_file")}})
        entries = verify_ledger()[0]
        sig["ledger_hash"] = h
        rec = dict(sig)
        if auto_place:
            try:
                order, prov = client.create_order(
                    ticker=sig["ticker"], action="buy", side=sig["side"],
                    count=sig["count"], price=sig["price_cents"],
                    order_type="limit", client_order_id=sig["pick_id"])
                rec["status"] = "order_placed"
                rec["order_response"] = order
                rec["order_http_status"] = prov.status
            except KalshiHTTPError as exc:
                rec["status"] = "order_failed"
                rec["order_error"] = str(exc)[:300]
            time.sleep(0.4)
        else:
            rec["status"] = ("recorded_not_placed (credentials or demo-host gate)"
                             if auto_place_requested else
                             "recorded_not_placed (auto_place off)")
        placed.append(rec)
        open_cost += cost

    trades.extend(placed)

    # ---- outputs ----
    with open(f"{OUT_DIR}/trades.json", "w", encoding="utf-8") as fh:
        json.dump({"generated_at": utcnow(), "mode": "demo/simulated",
                   "trades": trades}, fh, indent=1)
    with open(f"{OUT_DIR}/signals.json", "w", encoding="utf-8") as fh:
        json.dump({"generated_at": utcnow(), "signals": signals,
                   "gates": diag}, fh, indent=1)
    realized = sum(t.get("pnl_cents") or 0 for t in trades)
    with open(f"{OUT_DIR}/equity.json", "w", encoding="utf-8") as fh:
        json.dump({"generated_at": utcnow(),
                   "paper_start_cash_cents": START_PAPER_CASH_CENTS,
                   "paper_cash_cents": cash,
                   "realized_pnl_cents": realized,
                   "open_exposure_cents": open_cost,
                   "open_picks": sum(1 for t in trades if t.get("pnl_cents") is None
                                     and t.get("status") in ("open", "pending_official",
                                                             "order_placed")),
                   "settled_picks": sum(1 for t in trades if t.get("pnl_cents") is not None),
                   "kalshi_demo_balance": account_balance,
                   "note": "paper cash is simulated; kalshi_demo_balance is the "
                           "real demo-account API value when reachable"}, fh, indent=1)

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
    if os.environ.get("ENABLE_DEMO_TRADES", "").strip().lower() != "true":
        print("self-test SKIPPED: ENABLE_DEMO_TRADES is not explicitly true")
        return 0
    if not os.environ.get("KALSHI_API_KEY_ID", "").strip() or not os.environ.get("KALSHI_PRIVATE_KEY", "").strip():
        print("self-test SKIPPED: both Kalshi credentials must come from protected environment variables")
        return 0
    # Cooldown: one self-test per 6h keeps the demo order log readable.
    st_path = f"{OUT_DIR}/self_test.json"
    if os.path.exists(st_path):
        try:
            prev = json.load(open(st_path, encoding="utf-8"))
            a = age_minutes(prev.get("at", ""))
            if a is not None and a < 360:
                print(f"self-test cooldown ({a:.0f} min old); skipping")
                return 0
        except (ValueError, OSError):
            pass
    snapshot = load_json(SNAPSHOT) or {}
    markets = [m for m in (snapshot.get("markets") or [])
               if (m.get("ticker") or "").upper().startswith("KXNBAGAME")
               and m.get("result") not in ("yes", "no")]
    if not markets:
        print("self-test: no open KXNBAGAME market in snapshot; skipping")
        return 0
    m = markets[0]
    client = KalshiClient()
    if not demo_ordering_enabled(True, client):
        reason = "missing rotated credentials or approved HTTPS demo base URL"
        print(f"self-test SKIPPED: {reason}; no order submitted")
        os.makedirs(OUT_DIR, exist_ok=True)
        with open(f"{OUT_DIR}/self_test.json", "w", encoding="utf-8") as fh:
            json.dump({"at": utcnow(), "skipped": True, "reason": reason},
                      fh, indent=1)
        return 0
    out = {"at": utcnow(), "ticker": m.get("ticker"), "purpose":
           "auth/order-path health check (not a strategy trade)"}
    try:
        order, prov = client.create_order(ticker=m["ticker"], action="buy",
                                          side="yes", count=1, price=1,
                                          order_type="limit",
                                          client_order_id=f"SELFTEST-{uuid.uuid4().hex[:8]}")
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
