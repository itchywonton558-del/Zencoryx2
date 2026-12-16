"""Kalshi DEMO live fetch + optional capped signed order (CI only).

Run inside GitHub Actions (mission-refresh.yml), where egress to
https://external-api.demo.kalshi.co is available. This sandbox cannot
reach that host, so local runs write an honest not_attempted snapshot.

Safety rules (all enforced in code, not just documented):
  * Credentials are read ONLY from env vars KALSHI_DEMO_KEY_ID and
    KALSHI_DEMO_PRIVATE_KEY (repo secrets). A key pasted in chat is
    treated as compromised and is never written here or to disk.
  * Public GETs (markets/events/orderbook/trades/candlesticks) need no key.
  * A signed order is attempted ONLY when --place-demo is passed by the
    workflow dispatch AND env ALLOW_DEMO_TRADES=1 AND credentials exist,
    the signal is M3 with net edge >= 0.07 after fees, and at most ONE
    order per run of at most 10 contracts. client_order_id is recorded
    in the snapshot so the builder's ledger append stays idempotent.
  * Signing/order payload shapes follow the official docs already
    verified in this repo (desk/engine/kalshi.py):
      auth: Ed25519 over timestamp_ms + METHOD + path_without_query
      POST /portfolio/events/orders {ticker, side: bid|ask, count, price,
      time_in_force, self_trade_prevention_type, post_only, ...}
    Sources: https://docs.kalshi.com/getting_started/api_keys
             https://docs.kalshi.com/api-reference/orders/create-order-v2

Output: mission/data/live_snapshot.json (no secrets, no signature material).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

MISSION = Path(__file__).resolve().parents[1]
ROOT = MISSION.parent
OUT = MISSION / "data" / "live_snapshot.json"
BASE = (os.environ.get("KALSHI_BASE_URL") or "https://external-api.demo.kalshi.co").rstrip("/")
API = "/trade-api/v2"
MAX_DEMO_CONTRACTS = 10
MIN_DEMO_EDGE = 0.07


def now_iso():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def http_json(method: str, path_with_query: str, body=None, headers=None, timeout=25):
    url = BASE + API + path_with_query
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/json")
    if data:
        req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", "ignore") or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "ignore") if e.fp else ""
        try:
            payload = json.loads(raw)
        except Exception:
            payload = {"raw": raw[:500]}
        return e.code, payload
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        # Unreachable host (e.g. restricted egress): record honestly and let
        # the builder fall back to the last committed snapshot.
        return 0, {"error": f"{type(e).__name__}: {e}"[:300]}


def normalize_pem(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    s = s.replace("\\n", "\n")
    if "BEGIN" in s:
        return s if s.endswith("\n") else s + "\n"
    b64 = "".join(s.split())
    lines = [b64[i:i + 64] for i in range(0, len(b64), 64)]
    hdr = "-----BEGIN " + "PRIVATE KEY-----"
    ftr = "-----END " + "PRIVATE KEY-----"
    return hdr + "\n" + "\n".join(lines) + "\n" + ftr + "\n"


def credentials():
    key_id = os.environ.get("KALSHI_DEMO_KEY_ID") or os.environ.get("KALSHI_API_KEY_ID") or ""
    pem = normalize_pem(os.environ.get("KALSHI_DEMO_PRIVATE_KEY") or os.environ.get("KALSHI_PRIVATE_KEY_PEM") or "")
    return key_id, pem


def signed_headers(method: str, path_with_query: str):
    key_id, pem = credentials()
    if not key_id or not pem:
        raise RuntimeError("credentials missing")
    try:
        from cryptography.hazmat.primitives.serialization import load_pem_private_key
    except ImportError as exc:  # pragma: no cover - CI installs cryptography
        raise RuntimeError("cryptography package not installed") from exc
    ts = str(int(time.time() * 1000))
    sign_path = API + path_with_query.split("?")[0]
    message = f"{ts}{method.upper()}{sign_path}".encode("utf-8")
    key = load_pem_private_key(pem.encode(), password=None)
    sig = key.sign(message)  # Ed25519: no padding/hash args
    return {
        "KALSHI-ACCESS-KEY": key_id,
        "KALSHI-ACCESS-TIMESTAMP": ts,
        "KALSHI-ACCESS-SIGNATURE": base64.b64encode(sig).decode(),
    }


def fetch_public():
    """KXNBAGAME open markets + candlesticks for the dashboard chart."""
    snapshot = {"fetched_at": now_iso(), "base_url": BASE, "markets": [], "series": {},
                "feed_status": {}}
    status, payload = http_json("GET", "/markets?series_ticker=KXNBAGAME&status=open&limit=100")
    snapshot["feed_status"]["markets"] = {"http_status": status, "count": len(payload.get("markets", []) or [])}
    rows = []
    for raw in payload.get("markets", []) or []:
        def dollars(v):
            try:
                return float(v) if v not in (None, "") else None
            except (TypeError, ValueError):
                return None
        bid, ask = dollars(raw.get("yes_bid_dollars")), dollars(raw.get("yes_ask_dollars"))
        rows.append({
            "ticker": raw.get("ticker"), "title": raw.get("title"),
            "series_ticker": raw.get("series_ticker"), "status": raw.get("status"),
            "result": raw.get("result") or "",
            "yes_bid": bid, "yes_ask": ask,
            "no_bid": dollars(raw.get("no_bid_dollars")), "no_ask": dollars(raw.get("no_ask_dollars")),
            "mid": round((bid + ask) / 2, 4) if bid is not None and ask is not None else None,
            "yes_bid_size": dollars(raw.get("yes_bid_size_fp")),
            "yes_ask_size": dollars(raw.get("yes_ask_size_fp")),
            "volume": dollars(raw.get("volume_fp")), "volume_24h": dollars(raw.get("volume_24h_fp")),
            "open_interest": dollars(raw.get("open_interest_fp")),
            "close_time": raw.get("close_time"), "updated_time": raw.get("updated_time"),
        })
    snapshot["markets"] = [r for r in rows if r.get("ticker")]
    end_ts = int(time.time())
    start_ts = end_ts - 7 * 24 * 3600
    for row in snapshot["markets"][:25]:
        ticker, series = row["ticker"], row.get("series_ticker") or "KXNBAGAME"
        q = urllib.parse.urlencode({"start_ts": start_ts, "end_ts": end_ts, "period_interval": 60})
        st, candles = http_json("GET", f"/series/{series}/markets/{ticker}/candlesticks?{q}")
        points = []
        for c in candles.get("candlesticks", []) or []:
            ts = c.get("end_period_ts")
            price = ((c.get("price") or {}).get("close_dollars"))
            if ts is not None and price is not None:
                points.append([int(ts), float(price)])
        if points:
            snapshot["series"][ticker] = sorted(points)
        snapshot["feed_status"].setdefault("candlesticks", []).append({"ticker": ticker, "http_status": st, "points": len(points)})
    return snapshot


def demo_gate_reason():
    """Explain, in order, why no signed order can be placed right now."""
    key_id, pem = credentials()
    if not key_id or not pem:
        return "secrets_missing: set KALSHI_DEMO_KEY_ID and KALSHI_DEMO_PRIVATE_KEY as GitHub Actions secrets (rotate the chat-pasted key first)"
    if os.environ.get("ALLOW_DEMO_TRADES") != "1":
        return "ALLOW_DEMO_TRADES != 1 (workflow dispatch input enable_demo_trades must be true)"
    return None


def maybe_place_one_demo_order(snapshot, dashboard_path=None):
    """At most one capped M3 order. Returns an attempt record or a refusal."""
    reason = demo_gate_reason()
    attempt = {"client_order_id": f"mission-{uuid.uuid4()}", "mode": "kalshi-demo-signed",
               "requested_at": now_iso(), "ticker": None, "side": None, "price": None,
               "contracts": None, "status": "REFUSED", "detail": reason or ""}
    if reason:
        return attempt
    # Signal source: the freshest paper M3 trade in the built dashboard.
    dash = {}
    if dashboard_path is not None and Path(dashboard_path).exists():
        dash = json.loads(Path(dashboard_path).read_text(encoding="utf-8"))
    candidates = [t for t in (dash.get("portfolio_paper") or {}).get("open_trades", [])
                  if t.get("strategy") == "M3_MODEL_VS_MARKET" and (t.get("net_edge_usd") or 0) >= MIN_DEMO_EDGE]
    if not candidates:
        attempt["detail"] = "no M3 paper signal with net edge >= 0.07 in current dashboard"
        return attempt
    sig = candidates[0]
    live_row = next((m for m in snapshot.get("markets", []) if m.get("ticker") == sig["ticker"]), None)
    if not live_row:
        attempt["detail"] = "signal ticker not in live snapshot"
        return attempt
    price = live_row.get("yes_ask") if sig["side"] == "YES" else live_row.get("no_ask")
    if price is None or not (0 < price < 1):
        attempt["detail"] = "no live ask price for signal side"
        return attempt
    contracts = min(MAX_DEMO_CONTRACTS, int(sig.get("contracts") or MAX_DEMO_CONTRACTS))
    payload = {
        "ticker": sig["ticker"],
        "client_order_id": attempt["client_order_id"],
        "side": "bid",  # V2 single-book: bidding YES buys YES; bidding NO is not used (see note)
        "count": f"{float(contracts):.2f}",
        "price": f"{float(price):.4f}",
        "time_in_force": "immediate_or_cancel",
        "self_trade_prevention_type": "taker_at_cross",
        "post_only": False,
        "cancel_order_on_pause": False,
        "reduce_only": False,
        "subaccount": 0,
    }
    if sig["side"] != "YES":
        # Buying NO on the single book = selling YES exposure via a NO bid is
        # not the V2 shape mirrored from desk/engine; refuse rather than guess.
        attempt.update({"ticker": sig["ticker"], "side": sig["side"], "price": price,
                        "contracts": contracts,
                        "detail": "NO-side demo execution refused: V2 NO-bid payload not verified in this session; paper fill recorded instead"})
        return attempt
    headers = signed_headers("POST", "/portfolio/events/orders")
    status, resp = http_json("POST", "/portfolio/events/orders", body=payload, headers=headers)
    attempt.update({"ticker": sig["ticker"], "side": sig["side"], "price": price,
                    "contracts": contracts, "http_status": status,
                    "status": "SUBMITTED" if status < 300 else "REJECTED",
                    "detail": "signed demo order via POST /portfolio/events/orders (see docs in module docstring)",
                    "upstream": resp if status >= 300 else {"order_id": (resp.get("order") or {}).get("order_id")}})
    return attempt


def signed_reads():
    """Balance/positions reads when credentials exist; honest refusal otherwise."""
    key_id, pem = credentials()
    if not key_id or not pem:
        return {"status": "secrets_missing", "detail": "KALSHI_DEMO_KEY_ID/KALSHI_DEMO_PRIVATE_KEY not set; balance read skipped, nothing invented."}
    try:
        headers = signed_headers("GET", "/portfolio/balance")
        status, payload = http_json("GET", "/portfolio/balance", headers=headers)
        return {"status": "ok" if status < 300 else f"http_{status}",
                "balance": payload.get("balance") if status < 300 else None,
                "detail": payload.get("error") if status >= 300 else "signed demo balance read"}
    except Exception as exc:  # never leak key material into the snapshot
        return {"status": "error", "detail": f"{type(exc).__name__}: {exc}"[:300]}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Fetch Kalshi demo public data (+ optional capped signed order)")
    ap.add_argument("--place-demo", action="store_true",
                    help="also attempt at most one capped signed demo order (still requires secrets + ALLOW_DEMO_TRADES=1)")
    args = ap.parse_args(argv)
    snapshot = fetch_public()
    snapshot["signed"] = signed_reads()
    snapshot["demo_order_attempts"] = []
    if args.place_demo:
        dash_path = MISSION / "data" / "dashboard.json"
        snapshot["demo_order_attempts"].append(maybe_place_one_demo_order(snapshot, dash_path))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(snapshot, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"markets={len(snapshot['markets'])} series={len(snapshot['series'])} "
          f"signed={snapshot['signed'].get('status')} attempts={len(snapshot['demo_order_attempts'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
