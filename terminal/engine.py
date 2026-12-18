#!/usr/bin/env python3
"""Isolated NBA terminal data, replay, and fail-closed Kalshi DEMO execution.

Only GitHub Actions performs network I/O for this module. No credentials are
read from files, history, or a browser. The supplied, publicly exposed key is
refused by fingerprint even if it reappears in an environment variable.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TERMINAL = ROOT / "terminal"
DATA = TERMINAL / "data"
BASE = "https://external-api.demo.kalshi.co/trade-api/v2"
SECONDARY = "https://demo-api.kalshi.co/trade-api/v2"
NBA = "https://www.nba.com"
NBA_INJURY = "https://www.nba.com/players/injury-report"
NBA_SCHEDULE = "https://www.nba.com/schedule"
FEE_URL = "https://kalshi.com/docs/kalshi-fee-schedule.pdf"
CANVAS = "https://pro.kalshi.com/canvas"
GENESIS = "0" * 64
# SHA-256 of the publicly exposed demo key ID, not private key material.
COMPROMISED_ID_HASH = "0be18920d3ba1d97fa57c9f64d3cc30cf1f1391ebd02e36b132ea7e98cc340fb"
SERIES = ("KXNBAGAME", "KXNBATOTAL", "KXNBASPREAD", "KXNBAPTS")
DEFAULT_EVENT = "KXNBAGAME-26DEC16WASBOS"


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def dt(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def num(value):
    if value is None or value == "":
        return None
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (ValueError, TypeError):
        return None


def read(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    options = {"separators": (",", ":")} if path.name == "snapshot.json" else {"indent": 2}
    tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, **options) + "\n", encoding="utf-8")
    tmp.replace(path)


def canonical(value):
    if value is None or isinstance(value, (str, bool, int)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, list):
        return "[" + ",".join(canonical(x) for x in value) + "]"
    if isinstance(value, dict):
        return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + canonical(value[k]) for k in sorted(value)) + "}"
    raise TypeError(type(value).__name__)


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def append_record(records, payload):
    prev = records[-1]["hash"] if records else GENESIS
    body = {"seq": len(records) + 1, "prev": prev, "payload": payload}
    record = {**body, "hash": digest(body)}
    records.append(record)
    return record


def verify_records(records):
    prev = GENESIS
    for i, record in enumerate(records, 1):
        body = {"seq": record.get("seq"), "prev": record.get("prev"), "payload": record.get("payload")}
        if body["seq"] != i or body["prev"] != prev or record.get("hash") != digest(body):
            return {"valid": False, "count": len(records), "error": f"broken chain at {i}"}
        prev = record["hash"]
    return {"valid": True, "count": len(records), "head": prev}


def taker_fee(price, contracts=1, multiplier=1):
    if price is None or not 0 <= price <= 1 or contracts <= 0:
        return None
    p = Decimal(str(price))
    raw = Decimal(str(multiplier)) * Decimal("0.07") * Decimal(str(contracts)) * p * (1 - p)
    return float((raw * 10000).to_integral_value(rounding=ROUND_CEILING) / 10000)


def normalize_market(m, event=None):
    event = event or {}
    ticker = m.get("market_ticker") or m.get("ticker")
    if not ticker:
        return None
    event_ticker = m.get("event_ticker") or event.get("event_ticker")
    series = m.get("series_ticker") or event.get("series_ticker") or (ticker.split("-", 1)[0] if "-" in ticker else None)
    def field(name, raw):
        return num(m.get(raw)) if m.get(raw) is not None else num(m.get(name))
    return {
        "ticker": ticker, "event": event_ticker, "series": series,
        "event_title": m.get("event_title") or event.get("title"), "title": m.get("title"),
        "yes_label": m.get("yes_sub_title"), "status": m.get("status"), "result": m.get("result") or None,
        "yes_bid": field("yes_bid", "yes_bid_dollars"), "yes_ask": field("yes_ask", "yes_ask_dollars"),
        "no_bid": field("no_bid", "no_bid_dollars"), "no_ask": field("no_ask", "no_ask_dollars"),
        "last_price": field("last_price", "last_price_dollars"), "previous_price": field("previous_price", "previous_price_dollars"),
        "yes_bid_size": field("yes_bid_size", "yes_bid_size_fp"), "yes_ask_size": field("yes_ask_size", "yes_ask_size_fp"),
        "volume": field("volume", "volume_fp"), "volume_24h": field("volume_24h", "volume_24h_fp"),
        "open_interest": field("open_interest", "open_interest_fp"), "close_time": m.get("close_time"),
        "occurrence": m.get("occurrence_datetime"), "settlement_ts": m.get("settlement_ts"),
        "rules": m.get("rules_primary"), "retrieved_at": m.get("retrieved_at_utc") or utcnow(),
        "source_url": m.get("source_url") or f"{BASE}/markets/{ticker}", "market_url": f"{BASE}/markets/{ticker}",
        "kalshi_url": m.get("kalshi_url") or (f"https://kalshi.com/markets/{series.lower()}/x/{event_ticker.lower()}" if series and event_ticker else None),
    }


def normalize_book(row):
    ticker = row.get("market_ticker") or row.get("ticker")
    if not ticker:
        return None
    return {"ticker": ticker, "yes_bids": row.get("yes_bids") or [], "no_bids": row.get("no_bids") or [],
            "best_yes_bid": num(row.get("best_yes_bid")), "best_no_bid": num(row.get("best_no_bid")),
            "implied_yes_ask": num(row.get("implied_yes_ask")), "implied_no_ask": num(row.get("implied_no_ask")),
            "contracts_at_yes_touch": num(row.get("contracts_at_yes_touch")), "contracts_at_no_touch": num(row.get("contracts_at_no_touch")),
            "retrieved_at": row.get("retrieved_at_utc"), "source_url": row.get("source_url") or f"{BASE}/markets/{ticker}/orderbook"}


def trade_history(quotes):
    grouped = defaultdict(list)
    seen = set()
    for q in quotes:
        ticker, ts, price = q.get("ticker"), q.get("quoted_at"), num(q.get("price"))
        if not ticker or not dt(ts) or price is None or q.get("src") != "trade-print":
            continue
        ident = (ticker, q.get("id") or ts, price)
        if ident in seen:
            continue
        seen.add(ident)
        grouped[ticker].append({"t": ts, "p": price, "id": q.get("id"), "source": "demo-trade-print",
                                "url": f"{BASE}/markets/trades?ticker={ticker}&limit=100"})
    for ticker in grouped:
        grouped[ticker].sort(key=lambda x: dt(x["t"]))
    return dict(grouped)


def sharp_moves(history):
    out = []
    for ticker, points in history.items():
        for a, b in zip(points, points[1:]):
            delta = round(b["p"] - a["p"], 4)
            if abs(delta) + 1e-9 < .10:
                continue
            gap = (dt(b["t"])-dt(a["t"])).total_seconds()
            out.append({"ticker": ticker, "event": ticker.rsplit("-", 1)[0], "from": a["t"], "time": b["t"], "gap_seconds": gap, "window_verified": 0 < gap <= 300,
                        "previous": a["p"], "price": b["p"], "delta": delta, "source": b.get("source"),
                        "url": b.get("url") or f"{BASE}/markets/trades?ticker={ticker}&limit=100",
                        "cause": None, "cause_status": "unverified", "context_url": CANVAS})
    return sorted(out, key=lambda r: (dt(r["time"]) or datetime.min.replace(tzinfo=timezone.utc)), reverse=True)


def official_results(root=ROOT):
    results = read(root / "nbaref/data/results.json", {})
    rows = []
    for g in results.get("verified", []):
        if g.get("verified") is not True or g.get("away_score") is None or g.get("home_score") is None:
            continue
        away, home = g.get("away_periods") or [], g.get("home_periods") or []
        if len(away) < 4 or len(home) < 4 or sum(away) != g["away_score"] or sum(home) != g["home_score"]:
            continue
        rows.append({"game_id": g.get("game_id"), "date": g.get("date_et"), "away": g.get("away"), "home": g.get("home"),
                     "away_score": g.get("away_score"), "home_score": g.get("home_score"), "away_quarters": away,
                     "home_quarters": home, "status": "FINAL", "verified": True, "source_url": g.get("box_url"),
                     "settlement_stamp": None})
    return rows


def schedule_games(root=ROOT):
    schedule = read(root / "data/schedule_rolling_slate.json", {})
    out = []
    for g in schedule.get("games", []):
        gid = g.get("game_id") or g.get("gameId")
        if not gid:
            continue
        out.append({"game_id": gid, "date": g.get("date") or g.get("game_date"), "away": g.get("away"), "home": g.get("home"),
                    "tip": g.get("tip_utc") or g.get("game_time_utc"), "status": g.get("status") or "SCHEDULED", "verified": False,
                    "away_score": None, "home_score": None, "away_quarters": None, "home_quarters": None,
                    "source_url": g.get("source_url") or NBA_SCHEDULE})
    return out


def game_rows(root=ROOT):
    out = {r["game_id"]: r for r in official_results(root)}
    for row in schedule_games(root):
        if row["game_id"] not in out:
            out[row["game_id"]] = row
    return sorted(out.values(), key=lambda r: (r.get("date") or "", r.get("tip") or "", r.get("game_id") or ""), reverse=True)


def match_game(ticker, games):
    m = re.search(r"-(\d{2})([A-Z]{3})(\d{2})([A-Z]{3})([A-Z]{3})-([A-Z]{3})$", ticker or "")
    if not m:
        return None
    year, month, day, first, second, side = m.groups()
    months = {x: i for i, x in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"), 1)}
    if month not in months:
        return None
    date = f"20{year}-{months[month]:02d}-{int(day):02d}"
    if side not in (first, second):
        return None
    for g in games:
        if g.get("date") == date and {g.get("away"), g.get("home")} == {first, second}:
            return g
    return None


def settle_trade(entry, game, market=None):
    if not game or game.get("verified") is not True or game.get("status") != "FINAL":
        return None
    if not market or market.get("result") not in ("yes", "no"):
        return None
    if market.get("status") and market["status"] not in ("finalized", "settled", "closed"):
        return None
    if sum(game.get("away_quarters") or []) != game.get("away_score") or sum(game.get("home_quarters") or []) != game.get("home_score"):
        return None
    if game.get("away_score") == game.get("home_score"):
        return None
    winner = game["home"] if game["home_score"] > game["away_score"] else game["away"]
    team = entry["ticker"].rsplit("-", 1)[-1]
    outcome = "yes" if winner == team else "no"
    if market and market.get("result") not in (None, "", outcome):
        return {"status": "held_mismatch", "official_outcome": outcome, "exchange_outcome": market.get("result"),
                "source_url": game.get("source_url")}
    if market and not market.get("result"):
        return None
    won = entry["side"] == outcome
    payout = float(entry["contracts"]) if won else 0.0
    return {"status": "settled", "outcome": outcome, "winner": winner, "won": won, "payout": payout,
            "pnl": round(payout - entry["cost"] - entry["fee"], 4), "source_url": game.get("source_url"),
            "exchange_source": market.get("source_url") if market else None, "stamp": utcnow()}


def replay(history, games, markets=None, strategy_id="T01_JUMP_CONFIRM"):
    strategies = read(TERMINAL / "strategies.json", {}).get("strategies", [])
    strategy = next((s for s in strategies if s["id"] == strategy_id), None)
    if not strategy:
        raise ValueError("missing frozen strategy")
    th = strategy["thresholds"]
    markets = {m["ticker"]: m for m in markets or []}
    entries, last = [], {}
    for ticker, points in sorted(history.items()):
        for i in range(1, len(points) - 1):
            a, b, c = points[i - 1:i + 2]
            t1, t2, t3 = dt(a["t"]), dt(b["t"]), dt(c["t"])
            if not t1 or not t2 or not t3:
                continue
            gap1, gap2 = (t2 - t1).total_seconds(), (t3 - t2).total_seconds()
            delta, reverse = round(b["p"] - a["p"], 4), round(c["p"] - b["p"], 4)
            if not 0 < gap1 <= th["max_gap_seconds"] or not 0 < gap2 <= th["max_gap_seconds"]:
                continue
            if abs(delta) + 1e-9 < th["jump_cents"] / 100 or not th["min_jump_price"] <= b["p"] <= th["max_jump_price"]:
                continue
            if delta * reverse >= 0 or abs(reverse) + 1e-9 < th["confirmation_cents"] / 100:
                continue
            if ticker in last and (t3 - last[ticker]).total_seconds() < th["cooldown_seconds"]:
                continue
            side = "yes" if delta < 0 else "no"
            base = c["p"] if side == "yes" else 1 - c["p"]
            price = round(base + th["adverse_fill_cents"] / 100, 2)
            if not .01 <= price <= .99:
                continue
            last[ticker] = t3
            game = match_game(ticker, games)
            fee = taker_fee(price, th["contracts"])
            entry = {"id": f"{strategy_id}:{ticker}:{c['t']}", "strategy": strategy_id, "ticker": ticker,
                     "event": ticker.rsplit("-", 1)[0], "side": side, "price": price, "contracts": th["contracts"],
                     "cost": round(price * th["contracts"], 4), "fee": fee, "entry_at": c["t"],
                     "signal_at": b["t"], "jump": delta, "confirmation": reverse, "environment": "demo-replay",
                     "mode": "simulation", "fill_basis": "next observed trade print plus 1c adverse; historical book depth unavailable",
                     "source_url": c.get("url") or f"{BASE}/markets/trades?ticker={ticker}&limit=100",
                     "game_id": game.get("game_id") if game else None, "game_source": game.get("source_url") if game else None,
                     "pre_tip": bool(game and dt(game.get("tip")) and t3 < dt(game["tip"])), "status": "open"}
            settlement = settle_trade(entry, game, markets.get(ticker)) if game else None
            if settlement:
                entry.update({"settlement": settlement, "status": settlement["status"]})
            if not game:
                entry["status"] = "held_unmapped"
            entries.append(entry)
    entries.sort(key=lambda r: dt(r["entry_at"]))
    ledger = []
    for entry in entries:
        frozen = {k: v for k, v in entry.items() if k not in ("settlement", "status")}
        record = append_record(ledger, frozen)
        entry["entry_hash"] = record["hash"]
        entry["prev_hash"] = record["prev"]
    return {"strategy": strategy_id, "mode": "retrospective-simulation", "starting_balance": 1000, "entries": entries,
            "ledger": ledger, "ledger_verify": verify_records(ledger), "metrics": metrics(entries),
            "source_url": BASE + "/markets/trades", "fee_source": FEE_URL,
            "note": "Historical demo trade prints only. No order was sent. No book depth at entry; simulated fill assumes one cent adverse. Not forward-tested or profitable by implication."}


def metrics(entries):
    settled = [e for e in entries if e.get("status") == "settled" and e.get("settlement")]
    pnls = [e["settlement"]["pnl"] for e in settled]
    gross = sum(e["settlement"]["payout"] for e in settled)
    fees = sum(e["fee"] for e in entries)
    dates = {e["entry_at"][:10] for e in settled}
    mean = statistics.mean(pnls) if pnls else None
    sd = statistics.stdev(pnls) if len(pnls) > 1 else None
    z = mean * math.sqrt(len(pnls)) / sd if sd and len(pnls) > 1 else None
    return {"entries": len(entries), "open": sum(e.get("status") == "open" for e in entries),
            "held": sum(e.get("status", "").startswith("held") for e in entries), "settled": len(settled), "dates": len(dates),
            "net_pnl": round(sum(pnls), 4) if settled else None, "gross_payout": round(gross, 4) if settled else None,
            "fees": round(fees, 4), "z": round(z, 4) if z is not None else None,
            "win_rate": round(sum(p > 0 for p in pnls) / len(pnls), 4) if settled else None,
            "promotion": False, "promotion_reason": "Insufficient forward settled observations; retrospective replay is not validation."}


def production_benchmark(root=ROOT):
    raw = read(root / "evidence/data/kalshi_series.json", {})
    minutes = raw.get("minutes_candles", {})
    points = [{"t": datetime.fromtimestamp(p["ts"], timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
               "p": num(p.get("price")), "source": "production-candle", "url": minutes.get("source_url")} for p in minutes.get("points", [])]
    points = [p for p in points if p["p"] is not None]
    return {"ticker": minutes.get("ticker"), "label": minutes.get("label"), "source_url": minutes.get("source_url"),
            "context": minutes.get("context_links", {}), "points": points, "jumps": sharp_moves({minutes.get("ticker", ""): points})}


def injury_data(root=ROOT):
    d = read(root / "nbaref/data/injury_report.json", {})
    revisions = d.get("revisions", [])
    for rev in revisions:
        name = rev.get("url", "").rsplit("/", 1)[-1]
        for base in (root / "desk/data/injuries/2026-12-16", root / "data/live-capture/injury_pdfs"):
            if (base / name).exists():
                rev["local_archive"] = "../" + str((base / name).relative_to(root))
                break
    rows = []
    for r in d.get("rows", []):
        rows.append({"game_date": r.get("game_date"), "game_time": r.get("game_time_et"), "matchup": r.get("matchup"),
                     "team": r.get("team"), "player": " ".join(x for x in (r.get("first"), r.get("last")) if x),
                     "status": r.get("status"), "reason": r.get("reason"), "player_id": r.get("player_id"),
                     "source_url": d.get("latest_url")})
    diffs = list(d.get("diffs", []))
    for a, b in zip(revisions, revisions[1:]):
        def load_rev(rev):
            path = rev.get("url", "").split("/")[-1]
            key = path.replace("Injury-Report_", "").replace(".pdf", "")
            if "_" not in key:
                return {}
            date, hh, mm = key.split("_")
            stamp = datetime.strptime(f"{date} {hh}:{mm}", "%Y-%m-%d %I:%M%p").strftime("%Y-%m-%d_%H%M")
            return read(root / f"nbaref/data/injury/{stamp}.json", {})
        ra, rb = load_rev(a), load_rev(b)
        if not ra.get("rows") or not rb.get("rows"):
            continue
        def keyed(rs):
            return {(r.get("team"), r.get("last"), r.get("first")): r for r in rs if r.get("last")}
        pa, pb = keyed(ra["rows"]), keyed(rb["rows"])
        for key in sorted(set(pa) | set(pb), key=lambda x: tuple(v or "" for v in x)):
            before, after = pa.get(key), pb.get(key)
            if (before or {}).get("status") == (after or {}).get("status"):
                continue
            diffs.append({"team": key[0], "player": " ".join(x for x in (key[2], key[1]) if x),
                          "from": (before or {}).get("status"), "to": (after or {}).get("status"),
                          "revision": b.get("revision_et"), "source_url": b.get("url")})
    latest_archive = next((r.get("local_archive") for r in revisions if r.get("url") == d.get("latest_url") and r.get("local_archive")), None)
    return {"latest": d.get("latest_url"), "revision": d.get("revision_et"), "retrieved": d.get("pdf_retrieved_at"), "local_archive": latest_archive, "parsed": d.get("parsed", False),
            "index_url": d.get("index_url"), "sha256": d.get("pdf_sha256"), "rows": rows,
            "revisions": revisions, "diffs": diffs}


def seed_snapshot(root=ROOT):
    cap = read(root / "data/live-capture/kalshi_nba_markets.json", {})
    quotes = read(root / "data/shadow_quotes.json", {})
    books = read(root / "data/live-capture/kalshi_orderbooks.json", {})
    bundle = read(root / "data/site_bundle.json", {})
    rotations = read(root / "evidence/data/rotations.json", {})
    player_logs = read(root / "evidence/data/player_logs.json", {})
    correlations = read(root / "nbaref/data/prop_correlations.json", {})
    probe = read(root / "data/kalshi/api_probe.json", {})
    markets = [r for m in cap.get("markets", []) if (r := normalize_market(m))]
    history = trade_history(quotes.get("quotes", []))
    games = game_rows(root)
    # The existing archive is an official NBA box-score feed; do not overwrite a
    # verified final with an older in-progress snapshot from a separate session.
    return {"schema": "nba-terminal-v1", "mode": "github-snapshot", "generated_at": utcnow(),
            "captured_at": cap.get("captured_at_utc"), "quote_updated_at": quotes.get("updated_at"),
            "default_event": DEFAULT_EVENT, "markets": markets, "books": [r for b in books.get("books", []) if (r := normalize_book(b))],
            "history": history, "jumps": sharp_moves(history), "production": production_benchmark(root), "games": games, "nba_freshness": nba_freshness(root),
            "projections": bundle.get("projections_dec16", []) + bundle.get("projections_dec17_19", []),
            "injuries": injury_data(root), "rotations": rotations.get("teams", {}), "player_logs": player_logs.get("players", []),
            "correlations": correlations.get("pooled", []), "hca": bundle.get("pinned_hca", {}),
            "luck": bundle.get("luck_table", []), "replay": replay(history, games, markets),
            "demo": {"authenticated": False, "credential_status": "not_checked_in_sandbox", "orders": [], "fills": [],
                     "balance": None, "source_url": BASE + "/portfolio/balance"},
            "probe": {"source_url": BASE + "/exchange/status", "retrieved_at": probe.get("provenance", {}).get("retrieved_at"),
                      "status": probe.get("provenance", {}).get("status")},
            "sources": {"kalshi": BASE, "market": BASE + "/markets", "trades": BASE + "/markets/trades", "canvas": CANVAS,
                        "nba": NBA, "schedule": NBA_SCHEDULE, "injury": NBA_INJURY, "fees": FEE_URL,
                        "github": "https://github.com/itchywonton558-del/Zencoryx2/actions"},
            "flags": ["GitHub Pages is a static snapshot; it is not a WebSocket connection.",
                      "The old publicly exposed demo key is refused; only a rotated protected GitHub secret may authenticate.",
                      "Demo exchange settlement can disagree with official NBA finals; official NBA box scores are required for settlement.",
                      "Trade-print history is not executable order-book depth; replay assumes 1c adverse fill and is not forward validation.",
                      "Only 3 team rotations and 5 injured-player log sets are present in the verified evidence snapshot; remaining teams/players are unverified.",
                      "Sharp-move causes are unverified unless an official context link explicitly corroborates a cause; proximity is not causation."]}


def request(url, method="GET", data=None, headers=None, timeout=15):
    headers = {"User-Agent": "Zencoryx-NBA-Research/1.0", "Accept": "application/json", **(headers or {})}
    payload = json.dumps(data, separators=(",", ":")).encode() if data is not None else b""
    req = urllib.request.Request(url, data=payload if payload else None, headers=headers, method=method)
    if payload:
        req.add_header("Content-Type", "application/json")
    started = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read(); status = r.status
    except urllib.error.HTTPError as e:
        raw, status = e.read(), e.code
    except (OSError, urllib.error.URLError) as e:
        return {"ok": False, "status": 0, "error": str(e), "url": url, "retrieved_at": utcnow(), "elapsed_ms": int((time.monotonic()-started)*1000)}
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        body = None
    return {"ok": 200 <= status < 300, "status": status, "body": body, "raw": raw, "url": url,
            "retrieved_at": utcnow(), "elapsed_ms": int((time.monotonic()-started)*1000), "sha256": hashlib.sha256(raw).hexdigest()}


def get_public(path, params=None):
    query = "?" + urllib.parse.urlencode(params) if params else ""
    for base in (BASE, SECONDARY):
        result = request(base + path + query, timeout=8)
        if result["ok"]:
            return result
    return result


def credentials(env=None):
    env = os.environ if env is None else env
    key_id = env.get("KALSHI_API_KEY_ID") or env.get("KALSHI_DEMO_KEY_ID") or ""
    pem = env.get("KALSHI_PRIVATE_KEY_PEM") or env.get("KALSHI_PRIVATE_KEY") or env.get("KALSHI_DEMO_PRIVATE_KEY_PEM") or ""
    if not key_id or not pem:
        return None, "missing_protected_secret"
    if hashlib.sha256(key_id.strip().encode()).hexdigest() == COMPROMISED_ID_HASH:
        return None, "refused_compromised_key"
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        if "\\n" in pem:
            pem = pem.replace("\\n", "\n")
        if "\n" not in pem.strip().split("-----", 2)[2]:
            m = re.search(r"-----BEGIN [A-Z ]+-----(.*?)-----END [A-Z ]+-----", pem, re.S)
            if m:
                body = re.sub(r"\s+", "", m.group(1))
                pem = "-----" + "BEGIN " + "PRIVATE " + "KEY" + "-----\n" + "\n".join(body[i:i+64] for i in range(0, len(body), 64)) + "\n-----" + "END " + "PRIVATE " + "KEY" + "-----\n"
        key = serialization.load_pem_private_key(pem.encode(), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            return None, "invalid_ed25519_key"
    except Exception:
        return None, "invalid_ed25519_key"
    return (key_id.strip(), key), "configured"


def signed(path, method="GET", data=None, auth=None):
    if not auth:
        return {"ok": False, "status": 0, "error": "missing_protected_secret", "url": BASE + path}
    key_id, key = auth
    timestamp = str(int(time.time() * 1000))
    path_only = urllib.parse.urlsplit(path).path
    # Official Kalshi v2 signature: timestamp + METHOD + path, excluding query and body.
    signature = base64.b64encode(key.sign((timestamp + method.upper() + "/trade-api/v2" + path_only).encode())).decode()
    headers = {"KALSHI-ACCESS-KEY": key_id, "KALSHI-ACCESS-TIMESTAMP": timestamp, "KALSHI-ACCESS-SIGNATURE": signature}
    return request(BASE + path, method, data, headers)


def nba_freshness(root=ROOT):
    manifest = read(root / "nbaref/data/manifest.json", [])
    if isinstance(manifest, dict):
        manifest = manifest.get("entries", [])
    groups = defaultdict(list)
    for row in manifest:
        kind = row.get("kind", "")
        stamp = row.get("retrieved_at")
        if stamp:
            groups[kind].append(stamp)
    def age(kind, limit):
        stamps = [dt(x) for x in groups.get(kind, []) if dt(x)]
        latest = max(stamps) if stamps else None
        hours = round((datetime.now(timezone.utc)-latest).total_seconds()/3600, 2) if latest else None
        return {"retrieved_at": latest.isoformat().replace("+00:00", "Z") if latest else None, "age_hours": hours,
                "max_age_hours": limit, "status": "fresh" if hours is not None and hours <= limit else ("stale" if hours is not None else "unverified")}
    return {"schedule": {"source_url": NBA_SCHEDULE, **age("team page", 24)}, "standings": {"source_url": NBA + "/standings", **age("team page", 24)},
            "stats": {"source_url": NBA + "/stats/teams/advanced", **age("box score", 24)}, "injury": {"source_url": NBA_INJURY, **age("injury report index", 6)}}


def refresh_nba_from_repo(snapshot, root=ROOT):
    snapshot["games"] = game_rows(root)
    prior = snapshot.get("injuries") or {}
    current = injury_data(root)
    if prior.get("local_archive") and prior.get("latest") == current.get("latest"):
        current["local_archive"] = prior["local_archive"]
    snapshot["injuries"] = current
    snapshot["nba_freshness"] = nba_freshness(root)
    return snapshot


def cap_markets(markets):
    active, historical = [], defaultdict(list)
    for market in markets:
        if market.get("status") in ("active", "open"):
            active.append(market)
        else:
            historical[market.get("series") or "unknown"].append(market)
    limits = {"KXNBAGAME": 250, "KXNBATOTAL": 100, "KXNBASPREAD": 100, "KXNBAPTS": 100}
    for series, rows in historical.items():
        rows.sort(key=lambda m: dt(m.get("settlement_ts") or m.get("close_time") or m.get("retrieved_at")) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        active.extend(rows[:limits.get(series, 100)])
    return active


def refresh_injury_archive(snapshot, fetch=request):
    """GitHub Actions only: archive the latest official injury PDF, never infer rows."""
    result = fetch(NBA_INJURY, headers={"Accept": "text/html,application/json,*/*", "User-Agent": "Mozilla/5.0 Zencoryx-NBA-Research/1.0"})
    provenance = {k: result.get(k) for k in ("url", "status", "ok", "retrieved_at", "sha256", "error")}
    if not result["ok"]:
        snapshot.setdefault("nba_refresh_provenance", []).append(provenance)
        snapshot["nba_refresh_provenance"] = snapshot["nba_refresh_provenance"][-100:]
        return snapshot
    raw_bytes = result.get("raw") or b""
    raw = raw_bytes.decode("utf-8", "replace").replace("\\/", "/")
    from nbaref.fetch import extract_page_props
    from nbaref.parse import injury_index
    idx = injury_index(extract_page_props(raw_bytes) or {})
    urls = [r.get("url") for r in idx.get("reports", []) if r.get("url")]
    if not urls:
        urls = sorted(set(re.findall(r"https://ak-static\.cms\.nba\.com/referee/injury/Injury-Report_[0-9_AMP]+\.pdf", raw)))
    if idx.get("last_updated"):
        provenance["index_last_updated"] = idx["last_updated"]
    if not urls:
        provenance["error"] = "no official injury PDF URL in index"
        snapshot.setdefault("nba_refresh_provenance", []).append(provenance)
        return snapshot
    from nbaref.injury import revision_from_url
    latest = max(urls, key=lambda u: revision_from_url(u) or "")
    pdf = fetch(latest, headers={"Accept": "application/pdf,*/*"})
    snapshot.setdefault("nba_refresh_provenance", []).extend([provenance, {k: pdf.get(k) for k in ("url", "status", "ok", "retrieved_at", "sha256", "error")}])
    snapshot["nba_refresh_provenance"] = snapshot["nba_refresh_provenance"][-100:]
    if not pdf["ok"] or not (pdf.get("raw") or b"").startswith(b"%PDF"):
        return snapshot
    name = latest.rsplit("/", 1)[-1]
    archive = DATA / "injury" / name
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.write_bytes(pdf["raw"])
    injury_state = snapshot.setdefault("injuries", {})
    from nbaref.injury import revision_from_url
    if injury_state.get("latest") != latest:
        injury_state["rows"] = []
    injury_state.update({"latest": latest, "retrieved": pdf.get("retrieved_at"), "sha256": pdf.get("sha256"), "local_archive": "data/injury/" + name, "revision": revision_from_url(latest), "parsed": False})
    try:
        from nbaref.injury import pdf_text, parse_report, revision_from_url
        text = pdf_text(pdf["raw"])
        if text:
            teams = read(ROOT / "nbaref/data/teams.json", {})
            names = {f"{t['city']} {t['name']}": t['tricode'] for t in teams.values()}
            rows = parse_report(text, names)
            if rows:
                injury_state["rows"] = [{"game_date": r.get("game_date"), "game_time": r.get("game_time_et"), "matchup": r.get("matchup"), "team": r.get("team"), "player": " ".join(x for x in (r.get("first"), r.get("last")) if x), "status": r.get("status"), "reason": r.get("reason"), "player_id": None, "source_url": latest} for r in rows]
                injury_state["revision"] = revision_from_url(latest)
                injury_state["parsed"] = True
    except ImportError:
        pass
    revs = injury_state.setdefault("revisions", [])
    if not any(r.get("url") == latest for r in revs):
        revs.append({"revision_et": injury_state.get("revision"), "url": latest, "retrieved_at": pdf.get("retrieved_at"), "sha256": pdf.get("sha256"), "rows": len(injury_state.get("rows", [])), "parsed": injury_state.get("parsed", False), "local_archive": injury_state.get("local_archive")})
    return snapshot


def public_refresh(snapshot):
    snapshot = dict(snapshot)
    snapshot["mode"] = "github-actions-live"
    snapshot["generated_at"] = utcnow()
    errors, provenance = [], []
    raw_markets = []
    for series in SERIES:
        for status in ("open", "settled"):
            result = get_public("/events", {"series_ticker": series, "status": status, "with_nested_markets": "true", "limit": 100})
            provenance.append({k: result.get(k) for k in ("url", "status", "ok", "retrieved_at", "sha256", "error")})
            if not result["ok"]:
                errors.append(f"{series}:{status}: HTTP {result.get('status')}")
                continue
            for event in (result.get("body") or {}).get("events", []):
                for market in event.get("markets", []):
                    row = normalize_market(market, event)
                    if row:
                        row["retrieved_at"] = result.get("retrieved_at")
                        row["source_url"] = result.get("url")
                        raw_markets.append(row)
    if raw_markets:
        merged = {m["ticker"]: m for m in snapshot.get("markets", []) if m.get("ticker")}
        merged.update({m["ticker"]: m for m in raw_markets})
        snapshot["markets"] = cap_markets(list(merged.values()))
        snapshot["refresh_counts"] = {"fetched_markets": len(raw_markets), "published_markets": len(snapshot["markets"])}
        snapshot["captured_at"] = utcnow()
    elif snapshot.get("markets"):
        snapshot["mode"] = "github-snapshot-fallback"
    if raw_markets and errors:
        snapshot["mode"] = "github-actions-partial"
    current = [m for m in snapshot.get("markets", []) if m.get("series") == "KXNBAGAME" and m.get("status") in ("active", "open")]
    current.sort(key=lambda m: (m.get("event") != DEFAULT_EVENT, m.get("event") or "", m.get("ticker") or ""))
    books = {b["ticker"]: b for b in snapshot.get("books", [])}
    for market in current[:16]:
        ticker = market["ticker"]
        result = get_public(f"/markets/{ticker}/orderbook")
        provenance.append({k: result.get(k) for k in ("url", "status", "ok", "retrieved_at", "sha256", "error")})
        if not result["ok"]:
            continue
        raw = (result.get("body") or {}).get("orderbook_fp") or (result.get("body") or {}).get("orderbook") or {}
        def ladder(key):
            return [[num(p[0]), num(p[1])] for p in raw.get(key, []) if isinstance(p, list) and len(p) >= 2 and num(p[0]) is not None and num(p[1]) is not None]
        yes, no = ladder("yes_dollars"), ladder("no_dollars")
        if not yes and not no:
            yes = [[p[0]/100, p[1]] for p in raw.get("yes", []) if isinstance(p, list) and len(p) >= 2]
            no = [[p[0]/100, p[1]] for p in raw.get("no", []) if isinstance(p, list) and len(p) >= 2]
        yes.sort(reverse=True); no.sort(reverse=True)
        book = {"market_ticker": ticker, "yes_bids": yes, "no_bids": no, "best_yes_bid": yes[0][0] if yes else None,
                "best_no_bid": no[0][0] if no else None, "implied_yes_ask": round(1-no[0][0], 4) if no else None,
                "implied_no_ask": round(1-yes[0][0], 4) if yes else None,
                "contracts_at_yes_touch": yes[0][1] if yes else None, "contracts_at_no_touch": no[0][1] if no else None,
                "retrieved_at_utc": result.get("retrieved_at"), "source_url": result.get("url")}
        books[ticker] = normalize_book(book)
    snapshot["books"] = list(books.values())
    history = snapshot.get("history", {})
    trade_ok = False
    for market in current[:8]:
        ticker = market["ticker"]
        result = get_public("/markets/trades", {"ticker": ticker, "limit": 100})
        provenance.append({k: result.get(k) for k in ("url", "status", "ok", "retrieved_at", "sha256", "error")})
        if not result["ok"]:
            continue
        points = []
        for trade in (result.get("body") or {}).get("trades", []):
            price = num(trade.get("yes_price_dollars"))
            if price is None and trade.get("yes_price") is not None:
                price = num(trade.get("yes_price")) / 100
            ts = trade.get("created_time") or trade.get("ts")
            if price is None or not dt(ts):
                continue
            points.append({"t": ts, "p": price, "id": trade.get("trade_id") or trade.get("id"), "source": "demo-trade-print", "url": result.get("url")})
        if points:
            trade_ok = True
            merged = {(p.get("id") or p["t"], p["p"]): p for p in history.get(ticker, [])}
            merged.update({(p.get("id") or p["t"], p["p"]): p for p in points})
            history[ticker] = sorted(merged.values(), key=lambda p: dt(p["t"]))[-1000:]
    snapshot["history"] = history
    snapshot["jumps"] = sharp_moves(history)
    snapshot["quote_updated_at"] = utcnow() if trade_ok else snapshot.get("quote_updated_at")
    snapshot["refresh_provenance"] = provenance
    snapshot["refresh_errors"] = errors
    return snapshot


def prereg_integrity():
    expected = (TERMINAL / "prereg.sha256").read_text(encoding="utf-8").split()[0]
    actual = hashlib.sha256((TERMINAL / "strategies.json").read_bytes()).hexdigest()
    return {"valid": actual == expected, "sha256": actual, "expected": expected}


def forward_gates(snapshot, strategy_id="T02_MODEL_DISAGREEMENT"):
    state = (snapshot.get("forward_validation") or {}).get(strategy_id) or {}
    checks = {"prereg_integrity": prereg_integrity()["valid"], "forward_sample": state.get("n", 0) >= 100,
              "distinct_dates": state.get("dates", 0) >= 30, "net_positive": (state.get("net_pnl") or 0) > 0,
              "market_logloss_ci": (state.get("market_logloss_ci_lower") or 0) > 0,
              "calibration": state.get("calibration") is True, "ledger": state.get("ledger_verified") is True,
              "team_concentration": state.get("max_team_profit_share") is not None and state["max_team_profit_share"] <= .20,
              "date_concentration": state.get("max_date_profit_share") is not None and state["max_date_profit_share"] <= .20}
    return {"pass": all(checks.values()), "checks": checks}


def exploratory_candidates(snapshot, now=None):
    now = now or datetime.now(timezone.utc)
    candidates = []
    for ticker, points in (snapshot.get("history") or {}).items():
        if not ticker.startswith("KXNBAGAME-") or len(points) < 3:
            continue
        points = sorted(points, key=lambda p: dt(p.get("t")) or datetime.min.replace(tzinfo=timezone.utc))
        found = None
        for i in range(len(points)-1, max(0, len(points)-11), -1):
            if i < 2:
                break
            a, b, c = points[i-2:i+1]
            t1, t2, t3 = dt(a.get("t")), dt(b.get("t")), dt(c.get("t"))
            if not t1 or not t2 or not t3 or not 0 < (t2-t1).total_seconds() <= 300 or not 0 < (t3-t2).total_seconds() <= 300:
                continue
            if not 0 <= (now-t3).total_seconds() <= 300 or any(num(x.get("p")) is None for x in (a,b,c)):
                continue
            delta, reverse = round(num(b.get("p"))-num(a.get("p")), 4), round(num(c.get("p"))-num(b.get("p")), 4)
            if abs(delta)+1e-9 < .10 or not .20 <= num(b.get("p")) <= .80 or delta*reverse >= 0 or abs(reverse)+1e-9 < .02:
                continue
            found = (b,c,delta,reverse)
            break
        if not found:
            continue
        b,c,delta,reverse = found
        side = "yes" if delta < 0 else "no"
        market = next((m for m in snapshot.get("markets", []) if m.get("ticker") == ticker), {})
        game = match_game(ticker, snapshot.get("games", []))
        if not market or not game:
            continue
        ask = market.get("yes_ask") if side == "yes" else market.get("no_ask")
        if ask is None:
            continue
        candidates.append({"strategy_id": "T01_JUMP_CONFIRM", "ticker": ticker, "event": ticker.rsplit("-", 1)[0], "game_id": game.get("game_id"),
                           "side": side, "price": ask, "contracts": 1, "signal_at": c.get("t"), "jump": delta, "confirmation": reverse,
                           "source_url": c.get("url"), "official_source": game.get("source_url"), "mode": "exploratory-demo"})
    return candidates


def exploratory_gate(snapshot, candidate, now=None):
    now = now or datetime.now(timezone.utc)
    ticker = candidate.get("ticker")
    market = next((m for m in snapshot.get("markets", []) if m.get("ticker") == ticker), {})
    book = next((b for b in snapshot.get("books", []) if b.get("ticker") == ticker), {})
    game = match_game(ticker, snapshot.get("games", []))
    side, price = candidate.get("side"), num(candidate.get("price"))
    ask = market.get("yes_ask") if side == "yes" else market.get("no_ask")
    depth = book.get("contracts_at_no_touch") if side == "yes" else book.get("contracts_at_yes_touch")
    spread = market.get("yes_ask")-market.get("yes_bid") if market.get("yes_ask") is not None and market.get("yes_bid") is not None else None
    book_ask = book.get("implied_yes_ask") if side == "yes" else book.get("implied_no_ask")
    if book_ask is None:
        ladder = book.get("no_bids" if side == "yes" else "yes_bids") or []
        if ladder and isinstance(ladder[0], list) and num(ladder[0][0]) is not None:
            book_ask = round(1-num(ladder[0][0]), 4)
    injury = snapshot.get("injuries") or {}
    rev = injury.get("revision")
    rev_dt = None
    if rev:
        try:
            from zoneinfo import ZoneInfo
            rev_dt = datetime.strptime(rev.replace(" ET", ""), "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
        except ValueError:
            pass
    ledger = snapshot.get("forward_ledger", [])
    closed = {r.get("payload", {}).get("pick_hash") for r in ledger if r.get("payload", {}).get("kind") in ("settlement", "order_result") and r.get("payload", {}).get("status") in ("settled", "failed", "held_mismatch")}
    open_events = {r.get("payload", {}).get("event") for r in ledger if r.get("payload", {}).get("kind") in (None, "pick") and r.get("payload", {}).get("ticker") and r.get("hash") not in closed}
    checks = {"strategy": candidate.get("strategy_id") == "T01_JUMP_CONFIRM", "prereg_integrity": prereg_integrity()["valid"],
              "market_active": market.get("status") in ("active", "open") and not market.get("result"),
              "official_join": bool(game and game.get("game_id") == candidate.get("game_id") and game.get("source_url", "").startswith(NBA + "/")),
              "pre_tip": bool(game and dt(game.get("tip")) and (dt(game["tip"])-now).total_seconds() >= 3600),
              "fresh_market": bool(dt(market.get("retrieved_at")) and 0 <= (now-dt(market["retrieved_at"])).total_seconds() <= 300),
              "fresh_book": bool(dt(book.get("retrieved_at")) and 0 <= (now-dt(book["retrieved_at"])).total_seconds() <= 300),
              "fresh_signal": bool(dt(candidate.get("signal_at")) and 0 <= (now-dt(candidate["signal_at"])).total_seconds() <= 300),
              "jump": abs(num(candidate.get("jump")) or 0)+1e-9 >= .10, "confirmation": abs(num(candidate.get("confirmation")) or 0)+1e-9 >= .02,
              "side": side in ("yes", "no"), "contracts": candidate.get("contracts") == 1,
              "price": price is not None and .01 <= price <= .70 and ask is not None and abs(price-ask) < 1e-9,
              "depth": depth is not None and depth >= 20, "spread": spread is not None and 0 <= spread <= .06+1e-9,
              "book_ask": book_ask is not None and price is not None and abs(book_ask-price) <= .01+1e-9,
              "injury_fresh": bool(rev_dt and 0 <= (now-rev_dt).total_seconds() <= 6*3600 and dt(injury.get("retrieved")) and 0 <= (now-dt(injury["retrieved"])).total_seconds() <= 6*3600),
              "ledger": verify_records(ledger)["valid"], "duplicate": not any(r.get("payload", {}).get("event") == candidate.get("event") for r in ledger), "max_open_events": not open_events,
              "balance": num((snapshot.get("demo") or {}).get("balance")) is not None and num(snapshot["demo"]["balance"]) >= (price or 0)+.02}
    return {"pass": all(checks.values()), "checks": checks}


def candidate_gate(snapshot, candidate, now=None):
    if candidate.get("strategy_id") == "T01_JUMP_CONFIRM":
        return exploratory_gate(snapshot, candidate, now)
    now = now or datetime.now(timezone.utc)
    market = next((m for m in snapshot.get("markets", []) if m.get("ticker") == candidate.get("ticker")), {})
    book = next((b for b in snapshot.get("books", []) if b.get("ticker") == candidate.get("ticker")), {})
    game = next((g for g in snapshot.get("games", []) if g.get("game_id") == candidate.get("game_id")), {})
    tip = dt(game.get("tip"))
    side = candidate.get("side")
    a, b = num(candidate.get("model_a")), num(candidate.get("model_b"))
    price = num(candidate.get("price"))
    ask = market.get("yes_ask") if side == "yes" else market.get("no_ask")
    depth = book.get("contracts_at_no_touch") if side == "yes" else book.get("contracts_at_yes_touch")
    spread = market.get("yes_ask") - market.get("yes_bid") if market.get("yes_ask") is not None and market.get("yes_bid") is not None else None
    checks = {"strategy": candidate.get("strategy_id") == "T02_MODEL_DISAGREEMENT", "forward": forward_gates(snapshot)["pass"],
              "market_active": market.get("status") in ("active", "open") and not market.get("result"),
              "official_join": bool(game and game.get("source_url") and game.get("game_id") == candidate.get("game_id")),
              "pre_tip": bool(tip and (tip - now).total_seconds() >= 3600),
              "fresh_market": bool(dt(market.get("retrieved_at")) and 0 <= (now - dt(market["retrieved_at"])).total_seconds() <= 300),
              "fresh_book": bool(dt(book.get("retrieved_at")) and 0 <= (now - dt(book["retrieved_at"])).total_seconds() <= 300),
              "side": side in ("yes", "no"), "contracts": candidate.get("contracts") == 1,
              "price": price is not None and .01 <= price <= .99 and ask is not None and abs(price - ask) < 1e-9,
              "depth": depth is not None and depth >= 20, "spread": spread is not None and 0 <= spread <= .06 + 1e-9,
              "estimators": a is not None and b is not None and abs(a-b) <= .05 + 1e-9 and ((a >= .5 and b >= .5) if side == "yes" else (a <= .5 and b <= .5)),
              "edge": num(candidate.get("anchored_prob")) is not None and price is not None and num(candidate["anchored_prob"]) - price >= .05 - 1e-9,
              "luck": all(num(candidate.get(k)) is not None and abs(num(candidate[k])) <= 1.65 for k in ("luck_away", "luck_home")),
              "duplicate": not any(r.get("payload", {}).get("ticker") == candidate.get("ticker") and r.get("payload", {}).get("strategy_id") == candidate.get("strategy_id") for r in snapshot.get("forward_ledger", []))}
    return {"pass": all(checks.values()), "checks": checks}


def execute_candidate(snapshot, candidate, auth, allow_orders, send=signed):
    gate = candidate_gate(snapshot, candidate)
    if not allow_orders or not gate["pass"]:
        return {"ok": False, "status": 0, "gate": gate, "error": "orders_disabled_or_gates_failed"}
    if not auth or not auth[0]:
        return {"ok": False, "status": 0, "gate": gate, "error": "missing_protected_secret"}
    published = utcnow()
    payload = {**candidate, "kind": "pick", "published_at": published, "prereg_sha256": prereg_integrity()["sha256"]}
    record = append_record(snapshot.setdefault("forward_ledger", []), payload)
    write(DATA / "forward_ledger.json", snapshot["forward_ledger"])
    print("PUBLISHED_PICK_HASH", record["hash"], flush=True)
    body = {"ticker": candidate["ticker"], "action": "buy", "side": candidate["side"], "count": 1, "type": "limit",
            f"{candidate['side']}_price_dollars": f"{candidate['price']:.4f}", "client_order_id": str(uuid.uuid5(uuid.NAMESPACE_URL, record["hash"]))}
    result = send("/portfolio/orders", "POST", body, auth=auth)
    snapshot.setdefault("demo", {}).setdefault("orders", []).append({"hash": record["hash"], "ticker": candidate["ticker"],
        "status": result.get("status"), "ok": result.get("ok"), "response": result.get("body"), "source_url": BASE + "/portfolio/orders"})
    if result.get("ok"):
        snapshot["demo"]["orders_placed"] = snapshot["demo"].get("orders_placed", 0) + 1
    else:
        append_record(snapshot["forward_ledger"], {"kind": "order_result", "pick_hash": record["hash"], "status": "failed", "http_status": result.get("status"), "timestamp": utcnow()})
        write(DATA / "forward_ledger.json", snapshot["forward_ledger"])
    return result


def settle_forward(snapshot):
    ledger = snapshot.get("forward_ledger", [])
    closed = {r.get("payload", {}).get("pick_hash") for r in ledger if r.get("payload", {}).get("kind") in ("settlement", "order_result") and r.get("payload", {}).get("status") in ("settled", "failed", "held_mismatch")}
    for record in ledger[:]:
        payload = record.get("payload", {})
        if not payload.get("ticker") or payload.get("kind") not in (None, "pick") or record.get("hash") in closed:
            continue
        game = next((g for g in snapshot.get("games", []) if g.get("game_id") == payload.get("game_id")), None)
        market = next((m for m in snapshot.get("markets", []) if m.get("ticker") == payload.get("ticker")), None)
        entry = {**payload, "cost": payload.get("price", 0)*payload.get("contracts", 1), "fee": taker_fee(payload.get("price"), payload.get("contracts", 1)) or 0}
        settlement = settle_trade(entry, game, market)
        if settlement:
            append_record(ledger, {"kind": "settlement", "pick_hash": record["hash"], "event": payload.get("event"), **settlement})
            write(DATA / "forward_ledger.json", ledger)
    return snapshot


def account_refresh(snapshot, allow_orders=False):
    auth, reason = credentials()
    demo = {"authenticated": False, "credential_status": reason, "orders": [], "fills": [], "positions": [], "balance": None,
            "source_url": BASE + "/portfolio/balance", "orders_placed": (snapshot.get("demo") or {}).get("orders_placed", 0), "retrieved_at": utcnow()}
    if not auth:
        demo["execution_gate"] = "blocked_missing_or_compromised_secret"
        snapshot["demo"] = demo
        return snapshot
    balance = signed("/portfolio/balance", auth=auth)
    demo["http_status"] = balance.get("status")
    if not balance["ok"]:
        demo["credential_status"] = "authentication_failed"
        demo["error"] = f"HTTP {balance.get('status')}"
        snapshot["demo"] = demo
        return snapshot
    payload = balance.get("body") or {}
    dollars = num(payload.get("balance_dollars"))
    if dollars is None and num(payload.get("balance")) is not None:
        dollars = num(payload["balance"]) / 100
    demo.update({"authenticated": True, "credential_status": "authenticated", "balance": dollars})
    for label, path in (("orders", "/portfolio/orders?limit=100"), ("fills", "/portfolio/fills?limit=100"), ("positions", "/portfolio/positions?limit=100")):
        result = signed(path, auth=auth)
        if result["ok"]:
            body = result.get("body") or {}
            demo[label] = body.get(label, body.get("market_positions", []))
    demo["execution_gate"] = "exploratory_one_contract_only" if allow_orders else "locked_no_order_requested"
    demo["orders_requested"] = bool(allow_orders)
    demo["orders_placed"] = (snapshot.get("demo") or {}).get("orders_placed", 0)
    snapshot["demo"] = demo
    if allow_orders:
        candidates = exploratory_candidates(snapshot)
        snapshot["candidates"] = candidates
        for candidate in candidates:
            if exploratory_gate(snapshot, candidate)["pass"]:
                execute_candidate(snapshot, candidate, auth, allow_orders)
                break
    return snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", action="store_true", help="Build a static snapshot from committed GitHub evidence (no network)")
    parser.add_argument("--refresh", action="store_true", help="Fetch public demo data from GitHub Actions")
    parser.add_argument("--account", action="store_true", help="Read authenticated demo account if a rotated secret exists")
    parser.add_argument("--orders", action="store_true", help="Allow at most one exploratory, one-contract demo order if live gates pass")
    parser.add_argument("--output", type=Path, default=DATA / "snapshot.json")
    args = parser.parse_args()
    snapshot = seed_snapshot() if args.seed or not args.output.exists() else read(args.output, {})
    if args.account:
        snapshot["forward_ledger"] = read(DATA / "forward_ledger.json", snapshot.get("forward_ledger", []))
        snapshot = settle_forward(snapshot)
    if args.refresh:
        snapshot = public_refresh(snapshot)
        snapshot = refresh_nba_from_repo(snapshot)
        snapshot = refresh_injury_archive(snapshot)
    if args.account:
        snapshot = account_refresh(snapshot, args.orders)
    if args.refresh or args.seed:
        snapshot["replay"] = replay(snapshot.get("history", {}), snapshot.get("games", []), snapshot.get("markets", []))
    if args.output:
        write(args.output, snapshot)
    print(json.dumps({"mode": snapshot.get("mode"), "markets": len(snapshot.get("markets", [])), "history_tickers": len(snapshot.get("history", {})),
                      "replay_entries": snapshot.get("replay", {}).get("metrics", {}).get("entries"), "credential": snapshot.get("demo", {}).get("credential_status"),
                      "refresh_errors": snapshot.get("refresh_errors", [])}, indent=2))


if __name__ == "__main__":
    main()
