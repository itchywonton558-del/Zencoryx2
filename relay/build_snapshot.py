#!/usr/bin/env python3
"""Relay snapshot builder — harvests Kalshi DEMO relay health + KXNBAGAME
markets, aggregates committed demo-execution history (read-only), detects
>= $0.10 price jumps vs the previous snapshot, and writes data/relay/*.

Run by .github/workflows/relay-snapshot.yml on a GitHub runner (open egress).
Offline/seed mode: --health-file/--markets-file read local JSON instead of
fetching (the authoring sandbox cannot reach vercel.app).

Scope note (session arena/5923f2e2-zencoryx2): this script READS
data/demo_exec/** and data/demo/** produced by other sessions; it never
writes them. All outputs land under data/relay/**.

Sources (verified 2026-12-16):
  https://zencoryx2-demo-relay.vercel.app/api/demo?action=health
  https://external-api.demo.kalshi.co/trade-api/v2/markets
  https://docs.kalshi.com/api-reference/market/get-markets
  https://www.nba.com/games?date=YYYY-MM-DD   (jump "causing event" links)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "relay"
HISTORY = OUT / "history"
RELAY_HEALTH = "https://zencoryx2-demo-relay.vercel.app/api/demo?action=health"
KALSHI_MARKETS = (
    "https://external-api.demo.kalshi.co/trade-api/v2/markets"
    "?series_ticker=KXNBAGAME&status=open&limit=200"
)
JUMP_THRESHOLD = 0.10          # site-wide convention: >= $0.10 sharp move
HISTORY_LIMIT = 96             # bounded history (~48h at 30-min cadence)
DEMO_EXEC_HISTORY = ROOT / "data" / "demo_exec" / "history"
DEMO_LATEST = ROOT / "data" / "demo" / "latest.json"
NBA_DATE_URL = "https://www.nba.com/games?date={date}"

TICKER_RE = re.compile(
    r"^KXNBAGAME-(\d{2})([A-Z]{3})(\d{2})([A-Z]{3})([A-Z]{3})-([A-Z]{3})$"
)
MONTHS = {m: i + 1 for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
     "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"])}


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def fetch_json(url: str, timeout: int = 30) -> tuple[int, bytes, object]:
    """Return (http_status, raw_bytes, parsed_json|None). Never raises on HTTP."""
    req = urllib.request.Request(url, headers={"Accept": "application/json",
                                               "User-Agent": "zencoryx2-relay-snapshot"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            status = r.status
    except urllib.error.HTTPError as e:
        raw = e.read() if e.fp else b""
        status = e.code
    except Exception as e:  # noqa: BLE001 — transport failure is data, not a crash
        return 0, str(e).encode(), None
    try:
        return status, raw, json.loads(raw)
    except (ValueError, OSError):
        return status, raw, None


def parse_game_date(ticker: str) -> str | None:
    """KXNBAGAME-26DEC16MIAMEM-MEM -> 2026-12-16 (official NBA schedule date)."""
    m = TICKER_RE.match(ticker or "")
    if not m:
        return None
    yy, mon, dd = int(m.group(1)), MONTHS.get(m.group(2)), int(m.group(3))
    if mon is None:
        return None
    return f"20{yy:02d}-{mon:02d}-{dd:02d}"


def nba_game_links(ticker: str) -> dict:
    """Official NBA links for a jump ticker. Date-page pattern is verified in
    evidence/data/schedule.json sources; game-page pattern verified for
    sas-vs-cle-0022600366. Game-id lookup uses the committed nbaref schedule."""
    date = parse_game_date(ticker)
    out = {"nba_date_url": NBA_DATE_URL.format(date=date) if date else None,
           "nba_game_url": None, "game_id": None}
    m = TICKER_RE.match(ticker or "")
    if not (m and date):
        return out
    away, home = m.group(4), m.group(5)
    try:
        sched = json.loads((ROOT / "nbaref" / "data" / "schedule.json")
                           .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out
    for g in sched if isinstance(sched, list) else []:
        if (g.get("date_et") == date and g.get("away") == away
                and g.get("home") == home and g.get("game_id")):
            out["game_id"] = g["game_id"]
            out["nba_game_url"] = (
                f"https://www.nba.com/game/{away.lower()}-vs-{home.lower()}-"
                f"{g['game_id']}")
            break
    return out


def market_row(m: dict) -> dict:
    """One KXNBAGAME market row with price/depth/liquidity fields."""
    def f(v):
        try:
            return round(float(v), 4)
        except (TypeError, ValueError):
            return None

    def fi(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    bid, ask = f(m.get("yes_bid_dollars")), f(m.get("yes_ask_dollars"))
    bsz, asz = fi(m.get("yes_bid_size_fp")), fi(m.get("yes_ask_size_fp"))
    spread = round(ask - bid, 4) if bid is not None and ask is not None else None
    return {
        "ticker": m.get("ticker"),
        "event_ticker": m.get("event_ticker"),
        "title": m.get("title"),
        "status": m.get("status"),
        "close_time": m.get("close_time"),
        "yes_bid": bid, "yes_ask": ask, "spread": spread,
        "bid_size": bsz, "ask_size": asz,
        "depth": round((bsz or 0) + (asz or 0), 2),
        "last_price": f(m.get("last_price_dollars")),
        "volume_24h": fi(m.get("volume_24h_fp")),
        "open_interest": fi(m.get("open_interest_fp")),
        "updated_time": m.get("updated_time"),
    }


def detect_jumps(current: list[dict], previous: dict | None,
                 threshold: float = JUMP_THRESHOLD) -> list[dict]:
    """Price jumps >= threshold between snapshots (mid of bid/ask, else last).

    previous: {"prices": {ticker: price}} from the prior snapshot, or None.
    Returns jump records with official NBA links for the causing event.
    """
    if not previous or not isinstance(previous.get("prices"), dict):
        return []
    prev = previous["prices"]
    jumps = []
    for row in current:
        t, px = row.get("ticker"), row.get("last_price")
        if not t or px is None or t not in prev or prev[t] is None:
            continue
        delta = round(px - prev[t], 4)
        if abs(delta) + 1e-9 < threshold:
            continue
        rec = {
            "ticker": t, "event_ticker": row.get("event_ticker"),
            "title": row.get("title"),
            "prev_price": prev[t], "price": px, "delta": delta,
            "direction": "up" if delta > 0 else "down",
            "threshold": threshold,
            "detected_at": utcnow(),
            "close_time": row.get("close_time"),
        }
        rec.update(nba_game_links(t))
        jumps.append(rec)
    jumps.sort(key=lambda j: -abs(j["delta"]))
    return jumps


def aggregate_demo_exec() -> dict:
    """Aggregate committed demo-execution harvests (read-only) + demo engine
    performance file into one performance record for the sub-site."""
    runs, placed, rejected, errors = 0, [], [], []
    balance_series = []
    files = sorted(DEMO_EXEC_HISTORY.glob("*.json")) if DEMO_EXEC_HISTORY.is_dir() else []
    for p in files:
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        runs += 1
        resp = rec.get("response") or {}
        order = resp.get("order") or {}
        ts = rec.get("retrieved_at")
        pf = resp.get("portfolio") or {}
        if pf.get("balance_cents") is not None:
            balance_series.append({"ts": ts,
                                   "balance_cents": pf["balance_cents"]})
        if order.get("status") == "PLACED":
            placed.append({
                "ts": order.get("placed_at") or ts,
                "ticker": order.get("ticker"),
                "strategy": order.get("strategy"),
                "side": order.get("side"),
                "fill_count": order.get("fill_count"),
                "average_fill_price": order.get("average_fill_price"),
                "estimated_fee_usd": order.get("estimated_fee_usd"),
                "order_id": order.get("order_id"),
                "client_order_id": order.get("client_order_id"),
                "http_status": order.get("http_status"),
                "source_file": f"data/demo_exec/history/{p.name}",
            })
        elif order.get("status") == "REJECTED":
            rejected.append({"ts": ts, "ticker": order.get("ticker"),
                             "http_status": order.get("http_status")})
        if rec.get("http_status") in (0, 400, 401, 502, 503) and not order:
            errors.append({"ts": ts, "http_status": rec.get("http_status"),
                           "detail": str(resp.get("detail") or
                                         resp.get("error") or "")[:200],
                           "source_file": f"data/demo_exec/history/{p.name}"})
    # Balance series: keep last point per run timestamp, bound length.
    balance_series = balance_series[-HISTORY_LIMIT:]
    out = {
        "generated_at": utcnow(),
        "source": "data/demo_exec/history/*.json (read-only)",
        "runs": runs,
        "orders_placed": placed,
        "orders_rejected": rejected,
        "fetch_errors": errors[-10:],
        "balance_series": balance_series,
        "latest_balance_cents": (balance_series[-1]["balance_cents"]
                                 if balance_series else None),
    }
    # Optional: engine-side performance (other session's file, read-only).
    try:
        perf = json.loads(DEMO_LATEST.read_text(encoding="utf-8"))
        out["engine_performance"] = {
            "generated_at": perf.get("generated_at"),
            "mode": perf.get("mode"),
            "overall": perf.get("overall"),
            "account": perf.get("account"),
            "source_file": "data/demo/latest.json",
        }
    except (OSError, ValueError):
        out["engine_performance"] = None
    return out


def load_previous() -> dict | None:
    p = OUT / "snapshot.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, sort_keys=False) + "\n",
                    encoding="utf-8")


def build(health_file: Path | None = None,
          markets_file: Path | None = None) -> tuple[dict, dict]:
    previous = load_previous()

    if health_file:
        h_raw = health_file.read_bytes()
        h_status, h_json = 200, json.loads(h_raw)
    else:
        h_status, h_raw, h_json = fetch_json(RELAY_HEALTH)
    if markets_file:
        m_raw = markets_file.read_bytes()
        m_status, m_json = 200, json.loads(m_raw)
    else:
        m_status, m_raw, m_json = fetch_json(KALSHI_MARKETS)

    markets = (m_json or {}).get("markets") if isinstance(m_json, dict) else None
    rows = [market_row(m) for m in (markets or []) if isinstance(m, dict)]
    rows.sort(key=lambda r: (-(r.get("volume_24h") or 0), r.get("ticker") or ""))

    jumps = detect_jumps(rows, previous)

    snapshot = {
        "generated_at": utcnow(),
        "sources": {
            "relay_health": {"url": RELAY_HEALTH, "http_status": h_status,
                             "sha256": sha256_bytes(h_raw),
                             "mode": "file" if health_file else "network"},
            "kalshi_markets": {"url": KALSHI_MARKETS, "http_status": m_status,
                               "sha256": sha256_bytes(m_raw),
                               "mode": "file" if markets_file else "network"},
        },
        "relay_health": h_json if isinstance(h_json, dict)
                        else {"error": h_raw[:300].decode("utf-8", "ignore")},
        "market_count": len(rows),
        "jumps_since_previous": jumps,
        "jumps_threshold": JUMP_THRESHOLD,
        "prices": {r["ticker"]: r["last_price"] for r in rows
                   if r.get("ticker") and r.get("last_price") is not None},
        "markets": rows,
    }
    performance = aggregate_demo_exec()

    # Keep the previous jump set visible for one cycle (site reads latest only).
    if previous and isinstance(previous.get("jumps_since_previous"), list) \
            and not jumps:
        snapshot["jumps_since_previous"] = previous["jumps_since_previous"]
        snapshot["jumps_are_stale"] = True

    write_json(OUT / "snapshot.json", snapshot)
    write_json(OUT / "performance.json", performance)

    # Bounded history for the price chart (time on X).
    HISTORY.mkdir(parents=True, exist_ok=True)
    hist = {"ts": snapshot["generated_at"],
            "prices": snapshot["prices"],
            "market_count": len(rows),
            "balance_cents": performance["latest_balance_cents"]}
    hist_name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ.json")
    (HISTORY / hist_name).write_text(json.dumps(hist, indent=1) + "\n",
                                     encoding="utf-8")
    files = sorted(HISTORY.glob("*.json"))
    for old in files[:-HISTORY_LIMIT]:
        old.unlink(missing_ok=True)

    # Index for the sub-site (jump list + file inventory).
    write_json(OUT / "index.json", {
        "generated_at": snapshot["generated_at"],
        "history_files": [p.name for p in sorted(HISTORY.glob("*.json"))],
        "jump_count": len(snapshot["jumps_since_previous"]),
        "orders_placed_total": len(performance["orders_placed"]),
        "relay_ok": bool((h_json or {}).get("ok")) if isinstance(h_json, dict)
                    else False,
        "trades_enabled": bool((h_json or {}).get("trades_enabled"))
                          if isinstance(h_json, dict) else False,
        "docs": {
            "create_order_v2": "https://docs.kalshi.com/api-reference/orders/create-order-v2",
            "markets": "https://docs.kalshi.com/api-reference/market/get-markets",
            "fees": "https://docs.kalshi.com/trading/fees",
            "api_environments": "https://docs.kalshi.com/getting_started/api_environments",
        },
    })
    return snapshot, performance


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--health-file", type=Path, default=None)
    ap.add_argument("--markets-file", type=Path, default=None)
    args = ap.parse_args()
    snap, perf = build(args.health_file, args.markets_file)
    print(f"snapshot: {snap['market_count']} markets, "
          f"{len(snap['jumps_since_previous'])} jump(s) >= ${JUMP_THRESHOLD:.2f}, "
          f"relay_ok={snap['relay_health'].get('ok')}")
    print(f"performance: {perf['runs']} runs, "
          f"{len(perf['orders_placed'])} order(s) placed, "
          f"balance_cents={perf['latest_balance_cents']}")
    # Fail closed on a dead relay when fetching live (workflow surfaces it).
    if not args.health_file and snap["relay_health"].get("ok") is not True:
        print("ERROR: relay health not ok", file=sys.stderr)
        return 1
    if not args.markets_file and snap["sources"]["kalshi_markets"]["http_status"] != 200:
        print("ERROR: markets fetch not 200", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
