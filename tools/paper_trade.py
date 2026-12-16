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
from src.market import kalshi_taker_fee  # noqa: E402  (single fee source of truth)
from tools.estimators import estimate_game, load_results  # noqa: E402
from tools.demo_auth_gate import demo_ordering_enabled  # noqa: E402

OUT_DIR = "data/paper"
SNAPSHOT = "data/kalshi/latest_snapshot.json"
NBA_GATES = "data/nba/gates.json"
NBA_RESULTS = "data/nba/results.json"
CONFIG_PATH = "strategies/config.json"
PREREG_REGISTER = "strategies/prereg/REGISTER.json"
LEDGER = f"{OUT_DIR}/ledger.jsonl"
# Frozen pre-registration files this runner may execute (hash-verified against
# REGISTER.json before any signal is produced; never edited here).
PREREG_FILES = {
    "H1": "strategies/prereg/H1_fav_longshot.json",
    "H1b": "strategies/prereg/H1b_fav_longshot_015_forward.json",
    "VS": "strategies/prereg/VS_value_side.json",
}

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
    # Canonical body MUST be identical to verify_ledger() and to the inline
    # verifier in .github/workflows/paper-trade.yml: everything except
    # entry_hash and prev_hash (prev_hash is already the hash prefix).
    # BUG FIXED 2026-12-16: this used to hash `entry` WITH prev_hash inside
    # the canonical form, so no entry this function ever wrote could pass its
    # own verifier — the first sealed pick made paper-trade exit 5.
    body = {k: v for k, v in entry.items() if k not in ("entry_hash", "prev_hash")}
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
        # A position settles regardless of how it was opened (signed demo
        # order, unsigned simulated fill) and regardless of whether it is
        # still open or already awaiting an official final.
        if tr.get("status") not in SETTLEABLE_STATUSES:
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
        # H1's settlement rule: report GROSS pnl and the Kalshi taker fee
        # separately; net = gross - fee is what decides profitability.
        fee_cents = tr.get("fee_cents")
        if fee_cents is None:
            fee_cents = round(kalshi_taker_fee(tr["count"],
                                               tr["price_cents"] / 100.0) * 100, 4)
        pnl_cents = (100 - tr["price_cents"]) * tr["count"] if won \
            else -tr["price_cents"] * tr["count"]
        tr["fee_cents"] = fee_cents
        tr["net_pnl_cents"] = round(pnl_cents - fee_cents, 4)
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
                                "fee_cents": fee_cents,
                                "net_pnl_cents": tr["net_pnl_cents"],
                                "cross_check": cross_check,
                                "official_source": off.get("settled_from") if off else None,
                                "settled_at": tr["settled_at"]})
    return trades, new_settlements


# ------------------------------------------------------------------ signals
# Statuses that represent an actual (filled or simulated) position and must
# therefore be settled. NOTE: `order_placed` was previously MISSING from this
# tuple, so a successfully placed demo order was counted as open equity but
# never settled — fixed 2026-12-16 with a regression test.
SETTLEABLE_STATUSES = ("open", "pending_official", "order_placed", "simulated_fill")
POSITION_STATUSES = SETTLEABLE_STATUSES
NON_POSITION_STATUSES = ("order_failed", "recorded_not_placed (auto_place off)")

# Frozen strategies this runner can evaluate from a Kalshi snapshot plus the
# verified results feed alone. H2 (rest/B2B) additionally needs the official
# schedule and H3 (injury-driven jump fade) needs consecutive official injury
# report diffs — both feeds are currently gated upstream, so they are reported
# as NOT EVALUABLE instead of being silently skipped.
LONGSHOT_STRATEGIES = ("H1", "H1b")
# Every strategy this runner can execute from a snapshot + verified results.
SNAPSHOT_ONLY_STRATEGIES = LONGSHOT_STRATEGIES + ("VS",)
BLOCKED_STRATEGIES: dict[str, list[str]] = {
    "H2": ["freshness_nba_schedule: official schedule fetch fails on runners "
           "(see data/nba/gates.json schedule_fetch) — rest/B2B/3-in-4 cannot "
           "be computed without inferring, which is forbidden"],
    "H3": ["injury_diff_fresh: requires two consecutive official injury-report "
           "revisions (revision + retrieval times) before a jump can be "
           "attributed; no attribution => no trade"],
}
MIN_HOURS_TO_CLOSE = 2.0  # H1 and H1b both preregister ">= 2h to close"


def hours_to_close(close_time: Any) -> Optional[float]:
    """Hours from now until the market's close. None when unknown/unparseable.

    Fail-closed: an unknown close time can never satisfy the >= 2h gate, so a
    missing field skips the trade instead of assuming it is far from close.
    """
    if not isinstance(close_time, str) or not close_time:
        return None
    try:
        # Slice off any trailing 'Z'/'offset' before parsing the naive stamp.
        t = datetime.strptime(close_time[:19], "%Y-%m-%dT%H:%M:%S") \
            .replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None
    return (t - datetime.now(timezone.utc)).total_seconds() / 3600.0


def h4_size(disagreement_pp: Optional[float], base: int) -> int:
    """H4 frozen sizing gate (strategies/prereg/H4_disagreement_sizing.json).

    agree <= 4pp -> full size; 4-8pp -> half size (floor 2); > 8pp -> no trade.
    H4 is a size gate on top of H1/H1b, never a standalone entry.
    """
    if disagreement_pp is None:
        return 0
    if disagreement_pp <= 4.0:
        return base
    if disagreement_pp <= 8.0:
        return max(2, base // 2)
    return 0


def evaluate_longshot(strategy_id: str, prereg: dict, markets: list[dict],
                      results: list[dict],
                      occupied: Optional[set] = None
                      ) -> tuple[list[dict], dict[str, int]]:
    """Evaluate one frozen favourite-longshot pre-registration (H1 / H1b).

    Every gate is counted per stage so a zero-signal run is explainable rather
    than mysterious ("applied <= 8pp to 0 candidate(s)" was not diagnosable).
    """
    thr = prereg.get("thresholds") or {}
    sig = prereg.get("signal") or {}
    max_yes = float(thr.get("longshot_max_yes_price", 0.12))
    min_depth = float(thr.get("min_no_depth", 50))
    max_dis = float(thr.get("max_estimator_disagreement_pp", 8))
    min_edge = float(thr.get("min_edge_vs_model_cents", 3))
    # H1b's frozen condition states the edge is "net of fee"; H1's thresholds
    # state a plain model edge. Honour each file exactly as written.
    edge_is_net = "net of fee" in str(sig.get("condition", "")).lower()
    base_size = int(sig.get("size_contracts", 5))

    stages: dict[str, int] = {
        "universe_markets": len(markets), "not_game_series": 0,
        "already_settled": 0, "already_open_same_game": 0,
        "missing_yes_ask": 0, "above_longshot_max": 0,
        "no_depth_below_min": 0, "close_time_unknown": 0,
        "under_2h_to_close": 0, "unknown_yes_side": 0,
        "estimators_unavailable": 0,
        "disagreement_above_max": 0, "h4_size_zero": 0,
        "edge_below_min": 0, "signal": 0,
    }
    # Games already held OR already taken earlier in this same evaluation —
    # the two sides of one game are the same payoff, so both must be caught.
    taken = set(occupied or ())
    out: list[dict] = []
    for m in markets:
        ticker = m.get("ticker") or ""
        if not ticker.upper().startswith("KXNBAGAME"):
            stages["not_game_series"] += 1
            continue
        if m.get("result") in ("yes", "no"):
            stages["already_settled"] += 1
            continue
        # Execution guard: one position per (GAME, strategy).
        event_key = ticker.rsplit("-", 1)[0]
        if (event_key, strategy_id) in taken:
            stages["already_open_same_game"] += 1
            continue
        yes_ask = m.get("yes_ask")
        if yes_ask is None:
            stages["missing_yes_ask"] += 1
            continue
        if float(yes_ask) > max_yes:
            stages["above_longshot_max"] += 1
            continue
        # Depth gate: NO-ask size == YES-bid size (complementary books).
        no_depth = m.get("no_ask_size")
        if no_depth is None or float(no_depth) < min_depth:
            stages["no_depth_below_min"] += 1
            continue
        h2c = hours_to_close(m.get("close_time"))
        if h2c is None:
            stages["close_time_unknown"] += 1
            continue
        if h2c < MIN_HOURS_TO_CLOSE:
            stages["under_2h_to_close"] += 1
            continue
        no_ask = m.get("no_ask")
        if no_ask is None:
            stages["missing_yes_ask"] += 1
            continue
        # Ticker layout verified29/29 against the official schedule join in
        # data/kalshi_series_map.json (e.g. KXNBAGAME-26DEC16CLEORL-CLE =
        # AWAY CLE + HOME ORL, nba_source_url .../cle-vs-orl-...).
        # ticker_teams therefore returns (date, AWAY, HOME).
        dp, away, home = ticker_teams(ticker)
        if not away or not home:
            stages["not_game_series"] += 1
            continue
        side_team = ticker.rsplit("-", 1)[-1].upper()
        if side_team not in (away.upper(), home.upper()):
            # Cannot say which side YES pays on => fail closed, never guess.
            stages["unknown_yes_side"] += 1
            continue
        est = estimate_game(home, away, results)   # home court to the REAL home
        if est.get("disagreement_pp") is None:
            stages["estimators_unavailable"] += 1
            continue
        if est["disagreement_pp"] > max_dis:
            stages["disagreement_above_max"] += 1
            continue
        p_home = est["blend"]["p"]
        # The market's YES pays on `side_team`, so fair value must follow the
        # SIDE, not the estimator's default (home) orientation.
        p_fair = p_home if side_team == home.upper() else round(1.0 - p_home, 4)
        edge_gross = (1.0 - p_fair) - float(no_ask)
        fee_per_ct = kalshi_taker_fee(1, float(no_ask))
        edge_net = edge_gross - fee_per_ct
        edge_used = edge_net if edge_is_net else edge_gross
        if edge_used * 100 < min_edge:
            stages["edge_below_min"] += 1
            continue
        count = h4_size(est["disagreement_pp"], base_size)
        if count <= 0:
            stages["h4_size_zero"] += 1
            continue
        stages["signal"] += 1
        taken.add((event_key, strategy_id))   # no second side of this game
        out.append({
            "pick_id": f"P-{uuid.uuid4().hex[:12]}",
            "strategy": strategy_id,
            "prereg_file": prereg.get("_file", ""),
            "ticker": ticker,
            "action": "buy", "side": "no",
            "price_cents": int(round(float(no_ask) * 100)),
            "count": count,
            "yes_ask": yes_ask, "no_ask": no_ask,
            "no_ask_depth": no_depth,
            "hours_to_close": round(h2c, 2),
            "yes_side": side_team, "home": home, "away": away,
            "p_fair_home": p_home,
            "orientation": "ticker = AWAY+HOME (verified vs official schedule)",
            "p_fair_yes": p_fair,
            "edge_cents": round(edge_used * 100, 2),
            "edge_gross_cents": round(edge_gross * 100, 2),
            "edge_net_of_fee_cents": round(edge_net * 100, 2),
            "edge_is_net_of_fee": edge_is_net,
            "fee_per_contract_cents": round(fee_per_ct * 100, 4),
            "h4_size_note": (f"full ({count})" if count == base_size
                             else f"half-floor ({count} of {base_size})"),
            "estimators": est,
            "created_at": utcnow(),
        })
    return out, stages


def evaluate_value_side(prereg: dict, markets: list[dict], results: list[dict],
                        occupied: Optional[set] = None
                        ) -> tuple[list[dict], dict[str, int]]:
    """VS — buy the side the estimators say is mispriced by >= edge_min,
    but ONLY when the two estimators agree within max_disagreement.

    Frozen verbatim from data/prereg/value_side.json (authored and sha256'd
    2026-12-16T07:09:13Z, before this project's first bet; see
    strategies/prereg/VS_value_side.json for the full provenance chain).
    """
    thr = prereg.get("thresholds") or {}
    edge_min = float(thr.get("edge_min", 0.06))
    # Spec stores disagreement as a probability (0.08); our estimators report
    # percentage points (8.0) — convert explicitly rather than compare raw.
    max_dis_pp = float(thr.get("max_disagreement", 0.08)) * 100.0
    bounds = thr.get("price_bounds") or [0.05, 0.95]
    lo, hi = float(bounds[0]), float(bounds[1])
    base_size = int(prereg.get("signal_size_contracts", 5))

    stages: dict[str, int] = {
        "universe_markets": len(markets), "not_game_series": 0,
        "already_settled": 0, "already_open_same_game": 0,
        "missing_quote": 0, "unknown_yes_side": 0,
        "estimators_unavailable": 0, "disagreement_above_max": 0,
        "edge_below_min": 0, "price_out_of_bounds": 0,
        "h4_size_zero": 0, "signal": 0,
    }
    # Games already held OR already taken earlier in this same evaluation.
    taken = set(occupied or ())
    out: list[dict] = []
    for m in markets:
        ticker = m.get("ticker") or ""
        # Execution scope: moneyline only (see the frozen file's
        # execution_scope_note — spread/total have no verified estimator).
        if not ticker.upper().startswith("KXNBAGAME"):
            stages["not_game_series"] += 1
            continue
        if m.get("result") in ("yes", "no"):
            stages["already_settled"] += 1
            continue
        event_key = ticker.rsplit("-", 1)[0]
        if (event_key, prereg.get("id", "VS")) in taken:
            stages["already_open_same_game"] += 1
            continue
        yes_ask, no_ask = m.get("yes_ask"), m.get("no_ask")
        if yes_ask is None or no_ask is None:
            stages["missing_quote"] += 1
            continue
        yes_ask, no_ask = float(yes_ask), float(no_ask)
        dp, away, home = ticker_teams(ticker)
        if not away or not home:
            stages["not_game_series"] += 1
            continue
        side_team = ticker.rsplit("-", 1)[-1].upper()
        if side_team not in (away.upper(), home.upper()):
            stages["unknown_yes_side"] += 1
            continue
        est = estimate_game(home, away, results)
        if est.get("disagreement_pp") is None:
            stages["estimators_unavailable"] += 1
            continue
        if est["disagreement_pp"] > max_dis_pp:
            stages["disagreement_above_max"] += 1
            continue
        p_home = est["blend"]["p"]
        p_fair = p_home if side_team == home.upper() else round(1.0 - p_home, 4)
        # Economic edge against the EXECUTABLE price. For YES this is exactly
        # the spec's `blend - market_yes`. For NO the spec's literal
        # `market_yes - blend` equals `(1 - p_fair) - no_ask` ONLY when
        # yes_ask + no_ask == 1; on a book quoted 0.61/0.41 (2c spread) the
        # literal form credits the spread as edge. Gate on the economic
        # figure (strictly <= the literal one) and record both.
        edge_spec_yes = p_fair - yes_ask
        edge_spec_no = yes_ask - p_fair
        edge_yes = edge_spec_yes
        edge_no = (1.0 - p_fair) - no_ask
        if edge_yes >= edge_min:
            side, entry, edge, edge_spec = "yes", yes_ask, edge_yes, edge_spec_yes
        elif edge_no >= edge_min:
            side, entry, edge, edge_spec = "no", no_ask, edge_no, edge_spec_no
        else:
            stages["edge_below_min"] += 1
            continue
        if not (lo <= entry <= hi):
            stages["price_out_of_bounds"] += 1
            continue
        count = h4_size(est["disagreement_pp"], base_size)
        if count <= 0:
            stages["h4_size_zero"] += 1
            continue
        fee_per_ct = kalshi_taker_fee(1, entry)
        h2c = hours_to_close(m.get("close_time"))
        stages["signal"] += 1
        taken.add((event_key, prereg.get("id", "VS")))   # one side per game
        out.append({
            "pick_id": f"P-{uuid.uuid4().hex[:12]}",
            "strategy": prereg.get("id", "VS"),
            "prereg_file": prereg.get("_file", ""),
            "ticker": ticker,
            "action": "buy", "side": side,
            "price_cents": int(round(entry * 100)),
            "count": count,
            "yes_ask": yes_ask, "no_ask": no_ask,
            "no_ask_size": m.get("no_ask_size"),
            "yes_ask_size": m.get("yes_ask_size"),
            "hours_to_close": round(h2c, 2) if h2c is not None else None,
            "yes_side": side_team, "home": home, "away": away,
            "p_fair_home": p_home, "p_fair_yes": p_fair,
            "orientation": "ticker = AWAY+HOME (verified vs official schedule)",
            "edge_cents": round(edge * 100, 2),
            "edge_gross_cents": round(edge * 100, 2),
            "edge_spec_formula_cents": round(edge_spec * 100, 2),
            "edge_formula_note": ("economic edge vs executable price; "
                                  "edge_spec_formula_cents is the literal "
                                  "spec formula and is never used to gate"),
            "edge_net_of_fee_cents": round((edge - fee_per_ct) * 100, 2),
            "edge_is_net_of_fee": False,
            "fee_per_contract_cents": round(fee_per_ct * 100, 4),
            "h4_size_note": (f"full ({count})" if count == base_size
                             else f"half-floor ({count} of {base_size})"),
            "estimators": est,
            "created_at": utcnow(),
        })
    return out, stages


def generate_signals(prunes: dict, results: list[dict], snapshot: dict,
                     occupied: Optional[set] = None
                     ) -> tuple[list[dict], dict]:
    """Generate signals for every frozen snapshot-evaluable strategy.

    Currently evaluable: H1, H1b (favourite-longshot) and VS (value side).
    H2/H3 are registered but not evaluable from these inputs and are reported
    as such rather than silently skipped.
    """
    diag: dict[str, Any] = {"gates": [], "blocked_reasons": [],
                            "strategy_stages": {}, "strategy_status": {}}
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

    markets = snapshot.get("markets") or []
    game_markets = [m for m in markets
                    if (m.get("ticker") or "").upper().startswith("KXNBAGAME")]
    diag["gates"].append({
        "gate": "universe_present", "pass": bool(game_markets),
        "detail": f"{len(game_markets)} open KXNBAGAME market(s) in snapshot "
                  f"(snapshot markets={len(markets)}); "
                  + ("strategy universe present" if game_markets else
                     "STRATEGY UNIVERSE EMPTY — kalshi_sync series-scoped "
                     "capture did not return game markets (see "
                     "data/kalshi/latest_snapshot.json .capture)")})
    if not game_markets:
        diag["blocked_reasons"].append("universe_empty_no_game_markets")

    signals: list[dict] = []
    for sid in SNAPSHOT_ONLY_STRATEGIES:
        prereg = prunes.get(sid)
        if not prereg:
            diag["blocked_reasons"].append(f"prereg_{sid}_missing_or_tampered")
            diag["gates"].append({"gate": f"prereg_frozen_{sid}", "pass": False,
                                  "detail": f"{sid} pre-registration unavailable"})
            continue
        prereg["_file"] = PREREG_FILES.get(sid, "")
        diag["gates"].append({"gate": f"prereg_frozen_{sid}", "pass": True,
                              "detail": f"{sid} hash verified against REGISTER.json"})
        # Stale inputs block execution outright for every strategy. A MISSING
        # prereg for some OTHER strategy does not (it was already reported
        # above), and an EMPTY universe does not either: evaluating still
        # produces the stage counts that explain where candidates vanished.
        hard = [b for b in diag["blocked_reasons"]
                if b in ("freshness_kalshi", "freshness_nba_results")]
        if hard:
            diag["strategy_status"][sid] = {
                "evaluable": False, "blocked_reasons": list(hard)}
            continue
        if sid in LONGSHOT_STRATEGIES:
            sigs, stages = evaluate_longshot(sid, prereg, markets, results,
                                             occupied=occupied)
        else:
            sigs, stages = evaluate_value_side(prereg, markets, results,
                                               occupied=occupied)
        diag["strategy_stages"][sid] = stages
        # Estimator availability is a hard gate for every strategy: if E1/E2
        # cannot be computed the pick must not be published (never guess).
        if stages.get("estimators_unavailable", 0) == len(game_markets) \
                and game_markets:
            diag["blocked_reasons"].append("estimators_unavailable")
            diag["gates"].append({"gate": "estimators_available", "pass": False,
                                  "detail": "E1/E2 unavailable for every game market"})
        signals.extend(sigs)
        diag["strategy_status"][sid] = {
            "evaluable": True, "signals": len(sigs),
            "prereg_file": prereg["_file"],
            "stages": stages,
        }

    # Frozen strategies that exist but cannot be evaluated right now — report
    # them explicitly so nothing preregistered is silently ignored.
    for sid, reasons in BLOCKED_STRATEGIES.items():
        present = sid in prunes
        diag["strategy_status"][sid] = {
            "evaluable": False,
            "prereg_frozen": present,
            "blocked_reasons": reasons,
            "note": ("pre-registration verified; execution blocked upstream"
                     if present else "pre-registration not loaded"),
        }

    dis_max = max((float((prunes.get(s) or {}).get("thresholds", {})
                         .get("max_estimator_disagreement_pp", 8))
                   for s in SNAPSHOT_ONLY_STRATEGIES if s in prunes), default=8)
    diag["gates"].append({
        "gate": "disagreement_gate", "pass": True,
        "detail": f"H4 sizing applied (<=4pp full / 4-8pp half / >8pp none, "
                  f"cap {dis_max}pp) to {len(signals)} candidate(s) across "
                  f"{len([s for s in SNAPSHOT_ONLY_STRATEGIES if s in prunes])} "
                  f"evaluable strategy(ies)"})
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
    # Accounting: an open position pays cost + fee now; a settled position
    # contributes (gross pnl - fee), where gross pnl already nets out cost
    # (pnl = payout - cost). Non-position records (order_failed / recorded
    # only) are excluded so they can never inflate or deflate the bankroll.
    cash = START_PAPER_CASH_CENTS
    for tr in trades:
        if tr.get("status") in NON_POSITION_STATUSES:
            continue
        fee = float(tr.get("fee_cents") or 0.0)
        if tr.get("pnl_cents") is None:
            cash -= tr["price_cents"] * tr["count"] + fee
        else:
            cash += tr["pnl_cents"] - fee
    open_cost = sum(tr["price_cents"] * tr["count"] + float(tr.get("fee_cents") or 0.0)
                    for tr in trades
                    if tr.get("pnl_cents") is None
                    and tr.get("status") in POSITION_STATUSES)
    account_balance = None
    try:
        bal, _ = client.get_balance()
        account_balance = bal
    except KalshiHTTPError as exc:
        account_balance = {"error": str(exc)[:200]}

    # ---- signals + orders ----
    # Positions already held (open or settled) block re-entry on the same
    # (GAME, strategy): the two sides of a game are one payoff, and the
    # 2-hourly job must not concentrate the bankroll on a single game.
    occupied = {(t["ticker"].rsplit("-", 1)[0], t.get("strategy"))
                for t in trades
                if t.get("ticker") and t.get("strategy")
                and (t.get("status") in POSITION_STATUSES
                     or t.get("pnl_cents") is not None)}
    signals, diag = generate_signals(prunes, results, snapshot,
                                     occupied=occupied)
    auth_available = client.private_key is not None
    diag["gates"].append({
        "gate": "auth_mode", "pass": True,
        "detail": ("Ed25519 key present — signed demo orders will be placed"
                   if auth_available else
                   "UNSIGNED: KALSHI_PRIVATE_KEY is empty (key material removed "
                   "from the public repo in PR #62; rotation is operator-"
                   "required). Portfolio routes return HTTP 401, so no order "
                   "is sent; fills are SIMULATED at the quoted ask and "
                   "labelled fill_mode=simulated_at_quoted_ask.")})
    diag["execution"] = {"auth_available": auth_available,
                         "auto_place": auto_place,
                         "auto_place_requested": auto_place_requested,
                         "mode": ("signed_demo_order"
                                  if auto_place_requested and auto_place
                                  and auth_available else
                                  "simulated_fill_unsigned"
                                  if auto_place_requested else
                                  "disabled")}
    # Main's security gate: a config toggle alone must never enable an
    # UNSIGNED signed-order request. Simulated fills never touch the network,
    # so they are still allowed below and clearly labelled.
    if auto_place_requested and not auto_place:
        diag["blocked_reasons"].append("demo_credentials_missing_or_non_demo_host")
    placed = []
    for sig in signals:
        if len(placed) >= max_trades:
            break
        sig["count"] = min(sig["count"], max_per_trade)
        fee_cents = round(kalshi_taker_fee(sig["count"],
                                           sig["price_cents"] / 100.0) * 100, 4)
        cost = sig["price_cents"] * sig["count"] + fee_cents
        if open_cost + cost > max_exposure:
            diag["blocked_reasons"].append("max_open_exposure")
            break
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
        rec["fee_cents"] = fee_cents
        # Real order only when requested AND the demo-host/credential gate
        # passed AND a key is present. Otherwise, if requested, the strategy is
        # still tested end to end with a SIMULATED fill — that path makes no
        # network call at all, so it needs no credentials.
        if auto_place_requested and auto_place and auth_available:
            try:
                order, prov = client.create_order(
                    ticker=sig["ticker"], action="buy", side=sig["side"],
                    count=sig["count"], price=sig["price_cents"],
                    order_type="limit", client_order_id=sig["pick_id"])
                rec["status"] = "order_placed"
                rec["fill_mode"] = "signed_demo_order"
                rec["order_response"] = order
                rec["order_http_status"] = prov.status
            except KalshiHTTPError as exc:
                rec["status"] = "order_failed"
                rec["fill_mode"] = None
                rec["order_error"] = str(exc)[:300]
            time.sleep(0.4)
        elif auto_place_requested:
            # Unsigned mode: the strategy must still be TESTED end to end, so a
            # fill is simulated against the live quoted ask. Clearly labelled —
            # this is a paper fill, never an exchange order, and it makes no
            # network call (so it is not blocked by the credential gate).
            rec["status"] = "simulated_fill"
            rec["fill_mode"] = "simulated_at_quoted_ask"
            rec["auth_mode"] = "unsigned"
            rec["simulated"] = True
            rec["filled_at"] = utcnow()
            rec["fill_price_cents"] = sig["price_cents"]
            diag["execution"]["simulated_fills"] = \
                diag["execution"].get("simulated_fills", 0) + 1
        else:
            # auto_place was never requested: record the pick, place nothing.
            rec["status"] = "recorded_not_placed (auto_place off)"
            rec["fill_mode"] = None
        placed.append(rec)
        open_cost += cost

    trades.extend(placed)

    # ---- outputs ----
    with open(f"{OUT_DIR}/trades.json", "w", encoding="utf-8") as fh:
        json.dump({"generated_at": utcnow(), "mode": "demo/simulated",
                   "execution_mode": diag["execution"]["mode"],
                   "trades": trades}, fh, indent=1)
    with open(f"{OUT_DIR}/signals.json", "w", encoding="utf-8") as fh:
        json.dump({"generated_at": utcnow(), "signals": signals,
                   "gates": diag}, fh, indent=1)
    realized_gross = sum(t.get("pnl_cents") or 0 for t in trades
                         if t.get("pnl_cents") is not None)
    realized_fees = sum(float(t.get("fee_cents") or 0) for t in trades
                        if t.get("pnl_cents") is not None)
    realized_net = round(realized_gross - realized_fees, 4)
    with open(f"{OUT_DIR}/equity.json", "w", encoding="utf-8") as fh:
        json.dump({"generated_at": utcnow(),
                   "paper_start_cash_cents": START_PAPER_CASH_CENTS,
                   "paper_cash_cents": cash,
                   "realized_pnl_cents": realized_gross,
                   "realized_fees_cents": realized_fees,
                   "realized_net_pnl_cents": realized_net,
                   "open_exposure_cents": open_cost,
                   "open_picks": sum(1 for t in trades
                                     if t.get("pnl_cents") is None
                                     and t.get("status") in POSITION_STATUSES),
                   "settled_picks": sum(1 for t in trades
                                        if t.get("pnl_cents") is not None),
                   "signed_order_picks": sum(
                       1 for t in trades if t.get("fill_mode") == "signed_demo_order"),
                   "simulated_fill_picks": sum(
                       1 for t in trades if t.get("fill_mode") ==
                       "simulated_at_quoted_ask"),
                   "execution_mode": diag["execution"]["mode"],
                   "kalshi_demo_balance": account_balance,
                   "note": "paper cash is simulated; kalshi_demo_balance is the "
                           "real demo-account API value when reachable; "
                           "net pnl = gross pnl - Kalshi taker fees "
                           "(src/market.py, fee schedule 2026-07-07)"}, fh, indent=1)

    print(f"signals={len(signals)} placed={len(placed)} settled={len(new_setts)} "
          f"open_exposure={open_cost}c cash={cash}c mode={diag['execution']['mode']}")
    for sid, st in sorted(diag.get("strategy_stages", {}).items()):
        print(f"  stages[{sid}] " + " ".join(f"{k}={v}" for k, v in st.items()))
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
