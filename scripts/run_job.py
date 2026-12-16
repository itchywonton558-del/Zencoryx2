#!/usr/bin/env python3
"""Scheduled job. Every step records its own status; a failed source is reported as BLOCKED
with the error text, never filled with invented values.

Steps: Kalshi snapshot (if credentials), resolution capture, >=$0.10 move detection,
injury-report archive (official PDFs), ledger batch hash, status.json for the site.
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from nba_lab import injuries, kalshi, ledger  # noqa: E402
from nba_lab.canon import sha256_hex, utc_now_iso  # noqa: E402

DATA = ROOT / "data"
KDIR = DATA / "kalshi"
MOVE_THRESHOLD = 0.10
MAX_TRACKED = 60


def load_filter():
    p = DATA / "config" / "kalshi_filter.json"
    return json.loads(p.read_text()) if p.exists() else {"keywords": ["NBA"]}


def matches(m: dict, keywords: list) -> bool:
    hay = " ".join(str(m.get(k, "")) for k in ("title", "subtitle", "event_ticker", "ticker", "yes_sub_title")).upper()
    return any(k.upper() in hay for k in keywords)


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def kalshi_step(now: str) -> dict:
    key_id, pk = kalshi.credentials_from_env()
    if not key_id:
        return {"state": "blocked", "reason": "KALSHI_API_KEY_ID / KALSHI_PRIVATE_KEY not set in environment"}
    try:
        client = kalshi.KalshiClient(base_url=kalshi.DEMO_BASE, key_id=key_id, private_key=pk)
        kw = load_filter()["keywords"]
        # Demo portfolio balance (documented endpoint /portfolio/balance; balance is in cents).
        bal = client.get("/portfolio/balance", auth=True)
        (DATA / "paper").mkdir(parents=True, exist_ok=True)
        with open(DATA / "paper" / "portfolio.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": now, "balance_usd": round(float(bal.get("balance", 0)) / 100, 2),
                                 "source": "GET /portfolio/balance (demo)"}) + "\n")
        markets, cursor = [], None
        for _ in range(5):
            resp = client.list_markets(status="open", limit=200, cursor=cursor)
            markets += resp.get("markets", [])
            cursor = resp.get("cursor")
            if not cursor:
                break
        tracked = [m for m in markets if matches(m, kw)][:MAX_TRACKED]
        KDIR.mkdir(parents=True, exist_ok=True)
        latest, books, rows = [], {}, []
        for m in tracked:
            t = m["ticker"]
            book = kalshi.parse_orderbook(client.get_orderbook(t, depth=10))
            liq = kalshi.liquidity_summary(book)
            books[t] = liq
            row = {"ts": now, "ticker": t, "title": m.get("title"), "status": m.get("status"),
                   "last": f(m.get("last_price_dollars")), "yes_bid": f(m.get("yes_bid_dollars")),
                   "yes_ask": f(m.get("yes_ask_dollars")), "volume": f(m.get("volume_fp")),
                   "best_yes_bid_book": liq["best_yes_bid"], "best_yes_ask_book": liq["best_yes_ask"]}
            rows.append(row)
            latest.append(row)
        with open(KDIR / "snapshots.jsonl", "a", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        (KDIR / "markets_latest.json").write_text(json.dumps({"generated_at": now, "markets": latest}, indent=1))
        (KDIR / "orderbooks_latest.json").write_text(json.dumps({"generated_at": now, "books": books}, indent=1))
        batch_hash = sha256_hex(json.dumps(rows, sort_keys=True).encode())
        ledger.append(DATA / "ledger" / "ledger.jsonl", "kalshi_snapshot_batch",
                      {"ts": now, "n": len(rows), "batch_sha256": batch_hash}, recorded_at=now)
        moves = detect_moves(KDIR / "snapshots.jsonl")
        (KDIR / "moves.json").write_text(json.dumps({"generated_at": now, "threshold_usd": MOVE_THRESHOLD,
                                                    "moves": moves}, indent=1))
        resolved = capture_resolutions(client, kw, now)
        return {"state": "ok", "tracked_markets": len(tracked), "snapshot_rows": len(rows),
                "moves_ge_threshold": len(moves), "new_resolutions": resolved}
    except Exception as e:  # network / auth failures are reported, not hidden
        return {"state": "blocked", "reason": f"{type(e).__name__}: {str(e)[:300]}"}


def detect_moves(path: Path) -> list:
    last_by = {}
    moves = []
    if not path.exists():
        return moves
    for line in path.read_text().splitlines():
        r = json.loads(line)
        prev = last_by.get(r["ticker"])
        cur = r.get("last")
        if prev is not None and cur is not None and abs(cur - prev) >= MOVE_THRESHOLD - 1e-9:
            moves.append({"ts": r["ts"], "ticker": r["ticker"], "from": prev, "to": cur,
                          "change": round(cur - prev, 4),
                          "attribution": "UNATTRIBUTED - add a verified source link manually"})
        if cur is not None:
            last_by[r["ticker"]] = cur
    return moves[-500:]


def capture_resolutions(client, kw, now) -> int:
    path = KDIR / "resolutions.jsonl"
    seen = set()
    if path.exists():
        seen = {json.loads(x)["ticker"] for x in path.read_text().splitlines() if x.strip()}
    resp = client.get("/markets", {"status": "settled", "limit": 200})
    n = 0
    with open(path, "a", encoding="utf-8") as fh:
        for m in resp.get("markets", []):
            if m.get("ticker") in seen or not matches(m, kw):
                continue
            if m.get("result") in ("yes", "no"):
                fh.write(json.dumps({"ticker": m["ticker"], "title": m.get("title"), "result": m["result"],
                                     "settled_seen_at": now, "close_time": m.get("close_time")}) + "\n")
                n += 1
    return n


def injury_step(now: str) -> dict:
    import urllib.request
    index = DATA / "injuries" / "index.jsonl"
    now_dt = datetime.now(timezone.utc)
    stored, errors = 0, []
    for url in injuries.candidate_urls(now_dt, lookback_minutes=60):
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                body = r.read()
        except Exception as e:
            errors.append(f"{url.rsplit('/', 1)[-1]}: {type(e).__name__}")
            continue
        res = injuries.archive(index, ROOT / "data-raw" / "injuries", url, body, now)
        if res["stored"]:
            stored += 1
            ledger.append(DATA / "ledger" / "ledger.jsonl", "injury_pdf_archived",
                          {"url": url, "sha256": res["row"]["sha256"], "retrieved_at_utc": now}, recorded_at=now)
    rows = [json.loads(x) for x in index.read_text().splitlines() if x.strip()] if index.exists() else []
    state = "ok" if rows else "blocked"
    reason = None if rows else ("no official injury PDF retrievable: " + "; ".join(errors[:3]) if errors else "no reports")
    return {"state": state, "reason": reason, "new_archived": stored, "archived_total": len(rows),
            "banner": injuries.freshness_banner(rows, now)}


def main():
    now = utc_now_iso()
    status = {"generated_at": now, "kalshi": kalshi_step(now), "injuries": injury_step(now),
              "nba_schedule_and_results": {"state": "blocked",
                                           "reason": "no verified official schedule/final-score feed implemented yet"},
              "team_stats": {"state": "blocked", "reason": "official team-stat pages not yet ingested"},
              "predictions_and_bets": {"state": "gated", "reason": "no frozen pre-registration passed validation gates"}}
    (DATA / "status.json").write_text(json.dumps(status, indent=2, ensure_ascii=False) + "\n")
    chain = ledger.verify(DATA / "ledger" / "ledger.jsonl")
    (DATA / "ledger" / "verify.json").write_text(json.dumps({"checked_at": now, **chain}, indent=2) + "\n")
    print(json.dumps(status, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
