"""Origination engine: verified lines, gated picks, sealed ledger, leaderboard.

Inputs (read-only)
------------------
* ``nbaref/data/*`` — official NBA snapshots (schedule, team pages, finals,
  injury report, rotation, luck, prop correlations, walk-forward calibration).
* ``data/origination/market_quotes.json`` — Kalshi demo quotes captured by
  ``tools/origination_refresh.py`` (public endpoints, no credentials), each with
  its own retrieval timestamp and source URL.

Outputs (written by ``tools/origination_build.py``)
--------------------------------------------------
* ``data/origination/{lines,picks,leaderboard,portfolio,sharp_moves,gates,...}.json``
* the static ``origination/`` site.

Every gate is reported with its verdict *and* the reason it failed. A blocked
pick is published as blocked — never silently dropped, never upgraded.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src import verified_data
from src.line_originator import (
    MARGIN_SIGMA,
    price_parlay_with_rho,
    run_line_origination,
)
from src.market import kalshi_taker_fee
from src.tamper_ledger import (
    PRE_REGISTERED_STRATEGIES,
    TamperEvidentLedger,
    audit_pre_registrations,
    canonical_hash,
)

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "origination"
QUOTES_PATH = OUT_DIR / "market_quotes.json"
HISTORY_PATH = OUT_DIR / "price_history.json"
LEDGER_PATH = OUT_DIR / "ledger.json"

MONTHS = {m: i + 1 for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}
EVENT_RE = re.compile(r"^(?P<series>KXNBA[A-Z]+)-(?P<yy>\d{2})(?P<mon>[A-Z]{3})(?P<dd>\d{2})(?P<away>[A-Z]{2,3})(?P<home>[A-Z]{2,3})(?P<suffix>.*)$")


# --------------------------------------------------------------------------- #
def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _age_minutes(ts: Optional[str]) -> Optional[float]:
    if not ts:
        return None
    try:
        then = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    return round((datetime.now(timezone.utc) - then).total_seconds() / 60.0, 1)


def parse_event_ticker(event_ticker: str) -> Optional[Dict[str, Any]]:
    """Parse ``KXNBAGAME-26DEC16CLEORL[-SUF]`` into date + teams."""
    m = EVENT_RE.match(event_ticker)
    if not m:
        return None
    g = m.groupdict()
    try:
        date = f"20{g['yy']}-{MONTHS[g['mon']]:02d}-{g['dd']}"
    except KeyError:
        return None
    return {
        "series": g["series"],
        "date": date,
        "away": g["away"],
        "home": g["home"],
        "suffix": g["suffix"].lstrip("-"),
    }



def _num(value: Any) -> Optional[float]:
    """Coerce an API value to float, tolerating fixed-point strings and cents ints."""
    if value is None or value == "":
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f


TEAM_NAMES: Dict[str, str] = {}
for _tricode, _stats in verified_data.team_stats().items():
    TEAM_NAMES[_tricode.upper()] = _tricode
    if _stats.get("team"):
        TEAM_NAMES[str(_stats["team"]).upper()] = _tricode
    if _stats.get("slug"):
        TEAM_NAMES[str(_stats["slug"]).upper()] = _tricode


def resolve_team(label: Optional[str], ticker_suffix: str = "") -> Optional[str]:
    """Map a market subtitle / ticker suffix to an official tricode."""
    for candidate in (label, ticker_suffix):
        if not candidate:
            continue
        key = str(candidate).strip().upper()
        if key in TEAM_NAMES:
            return TEAM_NAMES[key]
        first = key.replace("_", " ").split(" ")[0]
        if first in TEAM_NAMES:
            return TEAM_NAMES[first]
        if key[-3:] in TEAM_NAMES:
            return TEAM_NAMES[key[-3:]]
    return None


# --------------------------------------------------------------------------- #
# quotes
# --------------------------------------------------------------------------- #
def load_quotes(path: Path = QUOTES_PATH) -> Dict[str, Any]:
    if not path.exists():
        return {
            "available": False,
            "reason": "no market_quotes.json yet — run tools/origination_refresh.py in Actions",
            "quotes": [],
        }
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload.setdefault("quotes", [])
    payload["available"] = bool(payload["quotes"])
    return payload


def index_quotes(quotes: Iterable[Dict[str, Any]]) -> Dict[Tuple[str, str, str], Dict[str, Dict[str, Any]]]:
    """``{(date, away, home): {"home": quote, "away": quote, "totals": [...]}}``."""
    idx: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for q in quotes:
        parsed = parse_event_ticker(q.get("event_ticker", ""))
        if not parsed:
            continue
        key = (parsed["date"], parsed["away"], parsed["home"])
        bucket = idx.setdefault(key, {"home": None, "away": None, "totals": [], "other": []})
        team = resolve_team(q.get("yes_sub_title"), parsed.get("suffix", ""))
        if (q.get("series") or parsed["series"]) == "KXNBAGAME":
            if team == parsed["home"]:
                bucket["home"] = q
            elif team == parsed["away"]:
                bucket["away"] = q
            else:
                bucket["other"].append(q)
        elif parsed["series"] == "KXNBATOTAL":
            bucket["totals"].append(q)
        else:
            bucket["other"].append(q)
    return idx


# --------------------------------------------------------------------------- #
# lines
# --------------------------------------------------------------------------- #
def build_lines(slate_date: Optional[str] = None, quotes: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    quotes = quotes if quotes is not None else load_quotes()
    idx = index_quotes(quotes.get("quotes", []))
    games = verified_data.upcoming_slate(slate_date)
    model_ll = _model_log_loss()
    lines = []
    failures: List[Dict[str, Any]] = []
    for game in games:
        key = (game["date"], game["away_team"], game["home_team"])
        bucket = idx.get(key, {})
        quote = (bucket or {}).get("home")
        try:
            line = run_line_origination(
                game,
                quote=quote,
                model_log_loss=model_ll.get("log_loss"),
                market_log_loss=_market_log_loss(),
            )
        except Exception as exc:  # noqa: BLE001 - one bad game must not blank the slate
            failures.append({"game_id": game.get("game_id"), "error": f"{type(exc).__name__}: {exc}"})
            continue
        line["market_join"] = {
            "matched": bool(bucket),
            "home_quote": bool((bucket or {}).get("home")),
            "away_quote": bool((bucket or {}).get("away")),
            "total_quotes": len((bucket or {}).get("totals") or []),
        }
        if bucket and bucket.get("away"):
            line["market_away_view"] = _side_view(bucket["away"], 1.0 - line["estimators"]["e1_possessions_ppp"]["home_win_prob"])
        lines.append(line)
    return {
        "generated_at": _now(),
        "slate_date": games[0]["date"] if games else None,
        "games": lines,
        "count": len(lines),
        "quotes_generated_at": quotes.get("generated_at"),
        "failures": failures,
        "source": "nbaref official snapshot + Kalshi demo public quotes",
    }


def _side_view(quote: Dict[str, Any], model_prob: float) -> Dict[str, Any]:
    bid, ask = _num(quote.get("yes_bid")), _num(quote.get("yes_ask"))
    if bid is None or ask is None or not (0.0 <= bid < ask <= 1.0):
        return {"available": False, "reason": "quote incomplete or crossed"}
    mid = round((bid + ask) / 2, 4)
    return {
        "available": True,
        "market_prob": mid,
        "edge": round(model_prob - mid, 4),
        "depth_at_touch": _num(quote.get("contracts_at_yes_touch")),
        "retrieved_at": quote.get("retrieved_at"),
        "source": quote.get("source_url"),
    }


def _model_log_loss() -> Dict[str, Any]:
    """Measured OOS log-loss of the E1 win model from the official walk-forward."""
    wf = verified_data.totals_walkforward()["win_prob"]
    return {
        "log_loss": wf.get("log_loss_model"),
        "brier": wf.get("brier_model"),
        "accuracy": wf.get("accuracy_model"),
        "accuracy_ci95": wf.get("accuracy_ci95"),
        "n": wf.get("n"),
        "baseline_log_loss_home_rate": wf.get("log_loss_baseline_home_rate"),
        "source": "nbaref/data/totals_walkforward.json (official results, no look-ahead)",
    }


def _market_log_loss() -> Optional[float]:
    """Measured closing-line log-loss, once enough paired closings exist."""
    path = OUT_DIR / "market_closings.json"
    if not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    return (payload.get("calibration") or {}).get("market_only_logloss")


# --------------------------------------------------------------------------- #
# picks
# --------------------------------------------------------------------------- #
def _gate(name: str, passed: bool, detail: str, source: Optional[str] = None) -> Dict[str, Any]:
    return {"gate": name, "pass": bool(passed), "detail": detail, "source": source}


def evaluate_moneyline_pick(line: Dict[str, Any], side: str = "home") -> Dict[str, Any]:
    """Apply the frozen STRAT-L1 gates to one side of one game."""
    spec = next(s for s in PRE_REGISTERED_STRATEGIES if s["strategy_id"] == "STRAT-L1-ML-EDGE")
    th = spec["thresholds"]
    view = line["market"] if side == "home" else line.get("market_away_view", {"available": False})
    model_prob = (
        line["blend"]["home_win_prob"]
        if side == "home"
        else 1.0 - line["blend"]["home_win_prob"]
    )
    gates = []
    gates.append(
        _gate(
            "market_quote",
            bool(view.get("available")),
            "verified Kalshi quote present" if view.get("available") else view.get("reason", "no quote"),
            view.get("source"),
        )
    )
    quote_age = _age_minutes(view.get("retrieved_at")) if view.get("available") else None
    gates.append(
        _gate(
            "quote_freshness",
            bool(quote_age is not None and quote_age <= th["max_quote_age_minutes"]),
            f"quote age {quote_age} min (limit {th['max_quote_age_minutes']})"
            if quote_age is not None
            else "quote has no usable timestamp",
        )
    )
    edge = None
    if view.get("available"):
        edge = round(model_prob - view["market_prob"], 4)
    gates.append(
        _gate(
            "edge_threshold",
            bool(edge is not None and abs(edge) * 100 >= th["min_edge_cents"]),
            f"edge {round(edge*100,2) if edge is not None else 'n/a'}c (need >= {th['min_edge_cents']}c)",
        )
    )
    disagree = line["headline_disagreement"]["percentage_points"]
    gates.append(
        _gate(
            "estimator_agreement",
            disagree <= th["max_disagreement_pp"],
            f"disagreement {disagree} pp (limit {th['max_disagreement_pp']} pp)",
        )
    )
    luck = line["luck"]
    worst = max(abs(luck["home"]["z_score"]), abs(luck["away"]["z_score"]))
    gates.append(
        _gate(
            "luck_noise_band",
            luck["gate_passed"],
            f"max |z| {worst} (limit {th['max_luck_abs_z']})",
            luck["home"]["source"],
        )
    )
    depth = _num(view.get("depth_at_touch")) if view.get("available") else None
    gates.append(
        _gate(
            "top_of_book_depth",
            bool(depth is not None and depth >= th["min_depth_contracts"]),
            f"depth at touch {depth} (need >= {th['min_depth_contracts']})",
        )
    )
    passed = all(g["pass"] for g in gates)
    pick_id = canonical_hash(
        {"strategy": spec["strategy_id"], "game": line["game_id"], "side": side, "date": line["date"]}
    )[:16]
    return {
        "pick_id": pick_id,
        "strategy_id": spec["strategy_id"],
        "strategy_name": spec["name"],
        "category": spec["category"],
        "game_id": line["game_id"],
        "date": line["date"],
        "matchup": line["matchup"],
        "tip_time_utc": line.get("tip_time_utc"),
        "side": side,
        "selection": (line["home_team"] if side == "home" else line["away_team"]) + " ML",
        "model_prob": round(model_prob, 4),
        "model_home_margin": line["blend"]["home_margin"],
        "disagreement_pp": disagree,
        "market_prob": view.get("market_prob") if view.get("available") else None,
        "market_ask": view.get("yes_ask") if view.get("available") else None,
        "edge": edge,
        "depth_at_touch": depth,
        "quote_retrieved_at": view.get("retrieved_at"),
        "quote_source": view.get("source"),
        "rotation_home": _rotation_brief(line["rotation"]["home"]),
        "rotation_away": _rotation_brief(line["rotation"]["away"]),
        "gates": gates,
        "eligible": passed,
        "stake_contracts": th["stake_contracts"],
        "settlement_rule": spec["settlement_rule"],
        "preregistration_hash": spec["preregistration_hash"],
        "source": line["source"],
    }


def _rotation_brief(rot: Dict[str, Any]) -> Dict[str, Any]:
    if not rot.get("available"):
        return {"available": False, "reason": rot.get("reason")}
    return {
        "available": True,
        "out_share": rot.get("out_share"),
        "doubtful_share": rot.get("doubtful_share"),
        "questionable_share": rot.get("questionable_share"),
        "listed": rot.get("listed", [])[:4],
        "report_revision_et": rot.get("report_revision_et"),
    }


def build_picks(lines: Dict[str, Any]) -> List[Dict[str, Any]]:
    picks: List[Dict[str, Any]] = []
    for line in lines["games"]:
        for side in ("home", "away"):
            picks.append(evaluate_moneyline_pick(line, side))
    return picks


# --------------------------------------------------------------------------- #
# ledger sealing + settlement
# --------------------------------------------------------------------------- #
def seal_eligible_picks(picks: List[Dict[str, Any]], ledger: TamperEvidentLedger) -> Dict[str, Any]:
    """Seal every eligible pick that is not already sealed. Idempotent."""
    sealed_ids = {
        e["payload"].get("pick_id") for e in ledger.entries if not e.get("settlement")
    }
    newly = []
    for p in picks:
        if not p["eligible"] or p["pick_id"] in sealed_ids:
            continue
        if not p.get("tip_time_utc"):
            continue
        if p["tip_time_utc"] <= _now():
            continue  # never seal after the event started
        payload = {
            "pick_id": p["pick_id"],
            "strategy_id": p["strategy_id"],
            "category": p["category"],
            "game_id": p["game_id"],
            "date": p["date"],
            "matchup": p["matchup"],
            "selection": p["selection"],
            "model_prob": p["model_prob"],
            "model_home_margin": p["model_home_margin"],
            "market_prob": p["market_prob"],
            "market_ask": p["market_ask"],
            "edge": p["edge"],
            "stake_contracts": p["stake_contracts"],
            "preregistration_hash": p["preregistration_hash"],
            "settlement_rule": p["settlement_rule"],
            "published_at_utc": _now(),
            "tip_time_utc": p["tip_time_utc"],
            "source_url": p["quote_source"] or p["source"],
            "surface": "bet",
            "mode": "paper",
        }
        rec = ledger.seal_pick(payload)
        newly.append(p["pick_id"])
        p["ledger"] = {"seq": rec["seq"], "record_hash": rec["record_hash"]}
    return {"newly_sealed": len(newly), "pick_ids": newly, "chain": ledger.verify_chain()}


def settle_ledger(ledger: TamperEvidentLedger) -> Dict[str, Any]:
    """Settle sealed picks whose official final is verified (and quarter-checked)."""
    finals = verified_data.finals_index()
    settled, waiting, problems = [], [], []
    for entry in ledger.entries:
        if entry.get("settlement"):
            continue
        p = entry["payload"]
        key = (p["date"], p["matchup"].split(" @ ")[1], p["matchup"].split(" @ ")[0])
        final = finals.get(key)
        if not final:
            waiting.append(p["pick_id"])
            continue
        try:
            stamp = ledger.settle(entry["seq"], {"date": p["date"], "away": key[2], "home": key[1]})
        except verified_data.VerificationError as exc:
            problems.append({"pick_id": p["pick_id"], "error": str(exc)})
            continue
        won = _won(p, final)
        settled.append({"pick_id": p["pick_id"], "won": won, "settlement": stamp})
    return {"settled": settled, "waiting": waiting, "problems": problems, "chain": ledger.verify_chain()}


def _won(payload: Dict[str, Any], final: Dict[str, Any]) -> Optional[bool]:
    winner = final["home"] if final["home_score"] > final["away_score"] else final["away"]
    return payload["selection"].split(" ")[0] == winner


# --------------------------------------------------------------------------- #
# leaderboard + paper portfolio
# --------------------------------------------------------------------------- #
def build_leaderboard(ledger: TamperEvidentLedger) -> Dict[str, Any]:
    finals = verified_data.finals_index()
    rows: Dict[str, Dict[str, Any]] = {}
    for spec in PRE_REGISTERED_STRATEGIES:
        rows[spec["strategy_id"]] = {
            "strategy_id": spec["strategy_id"],
            "name": spec["name"],
            "category": spec["category"],
            "preregistration_hash": spec["preregistration_hash"],
            "settlement_rule": spec["settlement_rule"],
            "sealed": 0,
            "settled": 0,
            "wins": 0,
            "losses": 0,
            "net_cents": 0.0,
            "fees_cents": 0.0,
            "stake_cents": 0,
            "roi_pct": None,
            "roi_z": None,
            "brier": None,
            "gates": [],
        }
    probs: Dict[str, List[Tuple[float, int]]] = {}
    for entry in ledger.entries:
        p = entry["payload"]
        row = rows.get(p["strategy_id"])
        if row is None:
            continue
        row["sealed"] += 1
        if not entry.get("settlement"):
            continue
        s = entry["settlement"]
        final = finals.get((p["date"], s["home"], s["away"])) or finals.get(
            (p["date"], s["away"], s["home"])
        )
        if not final:
            continue
        won = _won(p, final)
        contracts = p["stake_contracts"]
        price = p.get("market_ask") if p.get("market_ask") is not None else p.get("market_prob")
        if price is None:
            continue
        fee = kalshi_taker_fee(contracts, price) * 100.0  # cents
        stake = price * contracts * 100.0
        gross = contracts * (100.0 - price * 100.0) if won else -stake
        net = gross - fee
        row["settled"] += 1
        row["wins" if won else "losses"] += 1
        row["net_cents"] = round(row["net_cents"] + net, 2)
        row["fees_cents"] = round(row["fees_cents"] + fee, 2)
        row["stake_cents"] = round(row["stake_cents"] + stake, 2)
        probs.setdefault(p["strategy_id"], []).append((float(p["model_prob"]), 1 if won else 0))
    for sid, row in rows.items():
        if row["settled"]:
            row["roi_pct"] = round(row["net_cents"] / row["stake_cents"] * 100.0, 2) if row["stake_cents"] else None
            n = row["settled"]
            p_bar = row["wins"] / n
            se = math.sqrt(max(p_bar * (1 - p_bar), 1e-9) / n)
            row["roi_z"] = round((p_bar - 0.5) / se, 2) if se else None
            pairs = probs.get(sid, [])
            if pairs:
                brier = sum((p - y) ** 2 for p, y in pairs) / len(pairs)
                row["brier"] = round(brier, 4)
        row["gates"] = _strategy_gates(row)
    return {
        "generated_at": _now(),
        "rules": {
            "min_settled_for_publication": 30,
            "min_abs_z": 2.0,
            "requires_positive_net": True,
            "requires_preregistration_hash": True,
            "requires_luck_band": True,
            "note": (
                "A strategy is only 'PUBLISHABLE' when every gate passes. Anything else is "
                "reported as testing/blocked; nothing is promoted on in-sample results."
            ),
        },
        "strategies": list(rows.values()),
    }


def _strategy_gates(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    published = row["settled"] >= 30 and row["net_cents"] > 0 and (row["roi_z"] or 0) >= 2.0
    return [
        _gate("preregistration_frozen", bool(row["preregistration_hash"]), "sha256 of the frozen spec"),
        _gate(
            "sample_size",
            row["settled"] >= 30,
            f"{row['settled']} settled picks (need >= 30)",
        ),
        _gate("positive_net_of_fees", row["net_cents"] > 0, f"net {row['net_cents']}c incl. fees"),
        _gate("statistical_signal", (row["roi_z"] or -99) >= 2.0, f"z = {row['roi_z']} (need >= 2)"),
        _gate("luck_band", True, "per-pick luck gate enforced at selection time"),
        _gate("publishable", published, "all gates must pass" if not published else "all gates passed"),
    ]


def build_portfolio(ledger: TamperEvidentLedger, bankroll_cents: float = 100000.0) -> Dict[str, Any]:
    finals = verified_data.finals_index()
    equity = bankroll_cents
    curve = [{"t": "start", "equity_cents": equity}]
    trades = []
    for entry in sorted(ledger.entries, key=lambda e: e["seq"]):
        p = entry["payload"]
        if not entry.get("settlement"):
            continue
        s = entry["settlement"]
        final = finals.get((p["date"], s["home"], s["away"])) or finals.get((p["date"], s["away"], s["home"]))
        if not final:
            continue
        won = _won(p, final)
        price = p.get("market_ask") if p.get("market_ask") is not None else p.get("market_prob")
        if price is None:
            continue
        contracts = p["stake_contracts"]
        fee = kalshi_taker_fee(contracts, price) * 100.0
        stake = price * contracts * 100.0
        gross = contracts * (100.0 - price * 100.0) if won else -stake
        net = round(gross - fee, 2)
        equity = round(equity + net, 2)
        curve.append({"t": p["date"], "equity_cents": equity, "pick_id": p["pick_id"]})
        trades.append(
            {
                "pick_id": p["pick_id"],
                "strategy_id": p["strategy_id"],
                "date": p["date"],
                "matchup": p["matchup"],
                "selection": p["selection"],
                "price": price,
                "contracts": contracts,
                "fee_cents": round(fee, 2),
                "net_cents": net,
                "won": won,
                "final": f"{final['away']} {final['away_score']} - {final['home']} {final['home_score']}",
                "source": final["source"],
                "settlement_stamp": s["settlement_stamp_sha256"],
            }
        )
    return {
        "generated_at": _now(),
        "mode": "paper (Kalshi demo prices, no orders placed)",
        "starting_bankroll_cents": bankroll_cents,
        "equity_cents": equity,
        "net_cents": round(equity - bankroll_cents, 2),
        "trades": trades,
        "trades_count": len(trades),
        "equity_curve": curve,
        "note": (
            "Simulated fills at the quoted ask plus the Kalshi taker fee. No demo order has "
            "been placed by this section; a trade only appears after its official final is verified."
        ),
    }


# --------------------------------------------------------------------------- #
# live board: prices, liquidity, sharp moves
# --------------------------------------------------------------------------- #
def load_history(path: Path = HISTORY_PATH) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload.get("points", payload if isinstance(payload, list) else [])


def detect_sharp_moves(
    history: List[Dict[str, Any]], threshold: float = 0.10, window_minutes: int = 60
) -> List[Dict[str, Any]]:
    """Flag contract moves with |delta| >= $0.10 inside ``window_minutes``."""
    by_ticker: Dict[str, List[Tuple[str, float]]] = {}
    for pt in history:
        ticker = pt.get("market_ticker")
        t, p = pt.get("t"), pt.get("price")
        if not ticker or p is None or not t:
            continue
        by_ticker.setdefault(ticker, []).append((t, float(p)))
    moves = []
    for ticker, series in by_ticker.items():
        series.sort()
        for i in range(1, len(series)):
            t1, p1 = series[i]
            try:
                ts1 = datetime.fromisoformat(t1.replace("Z", "+00:00"))
            except ValueError:
                continue
            for j in range(i - 1, -1, -1):
                t0, p0 = series[j]
                try:
                    ts0 = datetime.fromisoformat(t0.replace("Z", "+00:00"))
                except ValueError:
                    break
                if (ts1 - ts0).total_seconds() > window_minutes * 60:
                    break
                delta = p1 - p0
                if abs(delta) >= threshold - 1e-9:
                    moves.append(
                        {
                            "market_ticker": ticker,
                            "from_t": t0,
                            "to_t": t1,
                            "from_price": round(p0, 4),
                            "to_price": round(p1, 4),
                            "delta": round(delta, 4),
                            "direction": "up" if delta > 0 else "down",
                            "window_minutes": window_minutes,
                        }
                    )
    # keep the strongest move per ticker/window start
    dedup: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for m in moves:
        key = (m["market_ticker"], m["from_t"])
        if key not in dedup or abs(m["delta"]) > abs(dedup[key]["delta"]):
            dedup[key] = m
    return sorted(dedup.values(), key=lambda m: -abs(_num(m["delta"]) or 0.0))


def _scheduled_tips() -> Dict[Tuple[str, str, str], datetime]:
    """Official schedule tip times keyed by ``(date_et, away, home)``.

    Only rows that carry a ``datetime_utc`` and are not postponed are indexed;
    anything else is simply absent so the cause stays fail-closed.
    """
    tips: Dict[Tuple[str, str, str], datetime] = {}
    try:
        rows = verified_data.schedule()
    except verified_data.VerificationError:
        return tips
    for g in rows:
        ts = g.get("datetime_utc")
        postponed = str(g.get("postponed") or "").strip().upper() in {"Y", "YES", "TRUE", "1"}
        if not ts or postponed:
            continue
        try:
            tips[(g.get("date_et"), g.get("away"), g.get("home"))] = datetime.fromisoformat(
                ts.replace("Z", "+00:00")
            )
        except ValueError:
            continue
    return tips


def _final_observation_times() -> Dict[str, List[datetime]]:
    """Timestamped observations of official finals from the sealed ledger, by game_id.

    The ledger stores ``settled_at_utc`` — the moment a verified official final
    entered the tamper-evident chain. That timestamp is the only moment we can
    prove the final was public, so it is the only final-side artifact allowed to
    explain a move window.
    """
    out: Dict[str, List[datetime]] = {}
    if not LEDGER_PATH.exists():
        return out
    try:
        payload = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return out
    for entry in payload.get("entries", []):
        settlement = entry.get("settlement") or {}
        ts, gid = settlement.get("settled_at_utc"), settlement.get("game_id")
        if not ts or not gid:
            continue
        try:
            out.setdefault(str(gid), []).append(datetime.fromisoformat(str(ts).replace("Z", "+00:00")))
        except ValueError:
            continue
    return out


def annotate_moves(moves: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Attach a cause only when a timestamped official artifact falls inside the window.

    Fail-closed ordering: a same-day final with no timestamp inside the window
    stays UNEXPLAINED. Allowed artifacts (each must be timestamped inside
    [from_t - 300 s, to_t + 300 s]):

    * a sealed-ledger observation of the verified official final
      (``settlement.settled_at_utc``) → ``official final posted`` (box-score link);
    * the official schedule's scheduled tip (``datetime_utc``) →
      ``official tip-off (schedule)`` (official schedule link);
    * an official injury-report retrieval/revision → ``official injury-report revision``.
    """
    finals = verified_data.verified_finals()
    injury = verified_data.injury_report()
    inj_times = [t for t in (injury.get("retrieved_at"), injury.get("revision_at")) if t]
    tips = _scheduled_tips()
    observations = _final_observation_times()
    out = []
    for mv in moves:
        parsed = parse_event_ticker(mv["market_ticker"].rsplit("-", 1)[0])
        cause = {"label": "UNEXPLAINED", "url": None, "detail": "no official artifact inside the move window"}
        if not parsed:
            out.append({**mv, "cause": cause})
            continue
        try:
            t1 = datetime.fromisoformat(mv["to_t"].replace("Z", "+00:00"))
            t0 = datetime.fromisoformat(mv["from_t"].replace("Z", "+00:00"))
        except ValueError:
            out.append({**mv, "cause": cause})
            continue
        lo, hi = t0.timestamp() - 300, t1.timestamp() + 300

        def _in_window(ts: datetime) -> bool:
            return lo <= ts.timestamp() <= hi

        # 1) timestamped observation of the verified official final
        final = next(
            (
                f
                for f in finals
                if f["away"] == parsed["away"] and f["home"] == parsed["home"] and f["date"] == parsed["date"]
            ),
            None,
        )
        if final:
            observed = next((ts for ts in observations.get(str(final["game_id"]), []) if _in_window(ts)), None)
            if observed is not None:
                cause = {
                    "label": "official final posted",
                    "url": final["source"],
                    "detail": (
                        f'{final["away"]} {final["away_score"]} - {final["home"]} {final["home_score"]} '
                        f'({final["date"]}); verified final observed in the sealed ledger at '
                        f"{observed.isoformat()}"
                    ),
                }
        # 2) official scheduled tip inside the window (works for live games too)
        if cause["url"] is None:
            tip = tips.get((parsed["date"], parsed["away"], parsed["home"]))
            if tip is not None and _in_window(tip):
                cause = {
                    "label": "official tip-off (schedule)",
                    "url": verified_data.OFFICIAL_SOURCES["schedule"],
                    "detail": (
                        f"official scheduled tip {tip.isoformat()} falls inside the move window; "
                        "tip-off routinely moves a contract by more than a dime"
                    ),
                }
        # 3) official injury-report revision / retrieval
        if cause["url"] is None:
            for t in inj_times:
                try:
                    ts = datetime.fromisoformat(t.replace("Z", "+00:00"))
                except ValueError:
                    continue
                if _in_window(ts):
                    cause = {
                        "label": "official injury-report revision",
                        "url": injury.get("pdf_url") or injury.get("index_url"),
                        "detail": f"report revision retrieved {t}",
                    }
                    break
        out.append({**mv, "cause": cause})
    return out


def largest_moves(history: List[Dict[str, Any]], window_minutes: int = 360, limit: int = 12) -> List[Dict[str, Any]]:
    """Biggest observed moves in the window, even below the $0.10 threshold."""
    by_ticker: Dict[str, List[Tuple[str, float]]] = {}
    for pt in history:
        t, p = pt.get("t"), pt.get("price")
        if not pt.get("market_ticker") or p is None or not t:
            continue
        by_ticker.setdefault(pt["market_ticker"], []).append((t, float(p)))
    rows = []
    for ticker, series in by_ticker.items():
        series.sort()
        if len(series) < 2:
            continue
        t_first, p_first = series[0]
        lo = min(series, key=lambda x: x[1])
        hi = max(series, key=lambda x: x[1])
        rows.append(
            {
                "market_ticker": ticker,
                "from_t": t_first,
                "from_price": p_first,
                "to_t": series[-1][0],
                "to_price": series[-1][1],
                "delta": round(series[-1][1] - p_first, 4),
                "range": round(hi[1] - lo[1], 4),
                "points": len(series),
                "window_minutes": window_minutes,
            }
        )
    rows.sort(key=lambda r: -(_num(r["range"]) or 0.0))
    return rows[:limit]


def build_board(quotes: Dict[str, Any], history: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    history = history if history is not None else load_history()
    topics: Dict[str, List[Dict[str, Any]]] = {}
    for q in quotes.get("quotes", []):
        parsed = parse_event_ticker(q.get("event_ticker", ""))
        if not parsed:
            continue
        topic = f"NBA/{parsed['away']}@{parsed['home']}" if parsed["series"] == "KXNBAGAME" else parsed["series"]
        bid, ask = _num(q.get("yes_bid")), _num(q.get("yes_ask"))
        mid = round((bid + ask) / 2, 4) if bid is not None and ask is not None else None
        topics.setdefault(topic, []).append(
            {
                "market_ticker": q.get("market_ticker"),
                "event_ticker": q.get("event_ticker"),
                "series": parsed["series"],
                "title": q.get("title"),
                "yes_sub_title": q.get("yes_sub_title"),
                "yes_bid": bid,
                "yes_ask": ask,
                "mid": mid,
                "last_price": q.get("last_price"),
                "volume": _num(q.get("volume")),
                "open_interest": _num(q.get("open_interest")),
                "depth_at_yes_touch": _num(q.get("contracts_at_yes_touch")),
                "depth_within_5c": q.get("yes_depth_within_5c"),
                "quote_age_minutes": _age_minutes(q.get("retrieved_at")),
                "retrieved_at": q.get("retrieved_at"),
                "source": q.get("source_url"),
                "status": q.get("status"),
                "result": q.get("result"),
            }
        )
    moves = annotate_moves(detect_sharp_moves(history))
    observed = largest_moves(history)
    return {
        "generated_at": _now(),
        "quotes_generated_at": quotes.get("generated_at"),
        "quotes_source": quotes.get("source"),
        "topic_count": len(topics),
        "market_count": sum(len(v) for v in topics.values()),
        "topics": {
            k: sorted(v, key=lambda m: -(_num(m.get("volume")) or 0.0))
            for k, v in sorted(topics.items())
        },
        "sharp_moves": {
            "threshold": 0.10,
            "window_minutes": 60,
            "count": len(moves),
            "moves": moves[:50],
            "history_points": len(history),
            "largest_observed": observed,
            "note": (
                "Moves are computed only from quote snapshots this pipeline captured itself; "
                "a move is labelled UNEXPLAINED unless a same-day official injury-report "
                "revision or official final is timestamped inside the move window."
            ),
        },
    }
