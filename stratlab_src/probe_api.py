"""Probe the Kalshi DEMO public Trade API v2 and print payload shapes.

Runs on a GitHub Actions runner (sandbox egress cannot reach kalshi.co).
Public, unauthenticated GETs only. Prints JSON to stdout so the workflow log
captures the exact shapes; writes nothing.

Usage:
    python3 stratlab_src/probe_api.py [base_url]
"""
from __future__ import annotations

import json
import sys
import urllib.request
import urllib.error

DEFAULT_BASE = "https://external-api.demo.kalshi.co/trade-api/v2"


def get(base: str, path: str, params: dict | None = None, timeout: int = 30):
    url = base + path
    if params:
        qs = "&".join(f"{k}={v}" for k, v in params.items())
        url += "?" + qs
    req = urllib.request.Request(url, headers={"User-Agent": "stratlab-probe/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            return r.status, json.loads(body.decode() if body else "{}")
    except urllib.error.HTTPError as e:
        return e.code, {"_error": str(e)}
    except Exception as e:  # noqa: BLE001
        return 0, {"_error": repr(e)}


def summarize(obj, depth=0, max_depth=2):
    """Compact shape summary: keys and scalar samples."""
    if depth >= max_depth:
        return "..."
    if isinstance(obj, dict):
        out = {}
        for k, v in list(obj.items())[:40]:
            if isinstance(v, (dict, list)):
                out[k] = summarize(v, depth + 1, max_depth)
            else:
                out[k] = v
        return out
    if isinstance(obj, list):
        if not obj:
            return []
        return [summarize(obj[0], depth + 1, max_depth), f"... {len(obj)} items"]
    return obj


def main() -> int:
    base = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_BASE
    report = {"base": base}

    st, body = get(base, "/exchange/status")
    report["exchange_status"] = {"http": st, "body": summarize(body)}

    st, body = get(base, "/markets", {"series_ticker": "KXNBAGAME", "status": "settled", "limit": 3})
    report["settled_markets"] = {"http": st, "count": body.get("count"), "body": summarize(body)}

    st, body = get(base, "/markets", {"series_ticker": "KXNBAGAME", "status": "open", "limit": 3})
    report["open_markets"] = {"http": st, "count": body.get("count"), "body": summarize(body)}

    # pick one settled market ticker and probe candlesticks + orderbook
    tick = None
    st, body = get(base, "/markets", {"series_ticker": "KXNBAGAME", "status": "settled", "limit": 1})
    if st == 200 and body.get("markets"):
        tick = body["markets"][0].get("ticker")
    report["candle_market"] = tick
    if tick:
        st, body = get(base, f"/markets/{tick}/candlesticks", {"period_interval": 60, "max_age": 86400 * 7})
        report["candlesticks_60s"] = {"http": st, "body": summarize(body)}

    st, body = get(base, "/markets", {"series_ticker": "KXNBAGAME", "status": "open", "limit": 1})
    if st == 200 and body.get("markets"):
        tick = body["markets"][0].get("ticker")
        st2, body2 = get(base, f"/markets/{tick}/orderbook")
        report["orderbook"] = {"ticker": tick, "http": st2, "body": summarize(body2)}

    print(json.dumps(report, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
