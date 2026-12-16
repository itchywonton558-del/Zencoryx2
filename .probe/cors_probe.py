"""Temporary runner probe: confirm CORS headers for the Pages origin on EVERY
endpoint kalshi-live.js calls (markets open, events, settled, orderbook,
candlesticks for each verified series). Writes .probe/cors.txt."""
import json, time, urllib.request, urllib.error

B = "https://external-api.demo.kalshi.co/trade-api/v2"
ORIGIN = "https://itchywonton558-del.github.io"
OUT = []

def get(path, origin=ORIGIN):
    hdr = {"Accept": "application/json", "User-Agent": "Mozilla/5.0 (compatible; browser-cors-probe)"}
    if origin:
        hdr["Origin"] = origin
    req = urllib.request.Request(B + path, headers=hdr)
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), b""
    except Exception as e:
        return None, {"__error__": f"{type(e).__name__}: {e}"}, b""

def hdrs(h):
    keys = ["Access-Control-Allow-Origin", "Access-Control-Allow-Credentials", "Access-Control-Expose-Headers",
            "Cache-Control", "Vary", "Content-Type"]
    return {k: h.get(k) for k in keys if h.get(k)}

now = int(time.time())
checks = [
    ("markets-open", "/markets?series_ticker=KXNBAGAME&status=open&limit=2"),
    ("events-open", "/events?series_ticker=KXNBAGAME&status=open&limit=2"),
    ("markets-settled", "/markets?series_ticker=KXNBAGAME&status=settled&limit=2"),
    ("orderbook", "/markets/KXNBAGAME-26DEC16WASBOS-BOS/orderbook?depth=10"),
    ("candles-game", "/series/KXNBAGAME/markets/KXNBAGAME-26DEC16WASBOS-BOS/candlesticks?start_ts=%d&end_ts=%d&period_interval=1" % (now-3600, now)),
    ("candles-total", "/series/KXNBATOTAL/markets/KXNBATOTAL-26DEC16WASBOS/candlesticks?start_ts=%d&end_ts=%d&period_interval=1" % (now-3600, now)),
    ("markets-total-open", "/markets?series_ticker=KXNBATOTAL&status=open&limit=2"),
    ("markets-pts-open", "/markets?series_ticker=KXNBAPTS&status=open&limit=2"),
    ("markets-2h-open", "/markets?series_ticker=KXNBA2H&status=open&limit=2"),
    ("markets-spread-open", "/markets?series_ticker=KXNBASPREAD&status=open&limit=2"),
]
for name, path in checks:
    st, h, body = get(path)
    info = {"name": name, "status": st, "headers": hdrs(h), "bytes": len(body)}
    try:
        d = json.loads(body) if body else {}
        if "markets" in d: info["n_markets"] = len(d["markets"])
        if "events" in d: info["n_events"] = len(d["events"])
        if "orderbook_fp" in d: info["ob_yes"] = len(d["orderbook_fp"].get("yes_dollars") or []); info["ob_no"] = len(d["orderbook_fp"].get("no_dollars") or [])
        if "candlesticks" in d:
            cs = d["candlesticks"] or []
            info["n_candles"] = len(cs)
            if cs: info["candle_sample"] = {"end_period_ts": cs[-1].get("end_period_ts"), "yes_bid": (cs[-1].get("yes_bid") or {}).get("close_dollars"), "yes_ask": (cs[-1].get("yes_ask") or {}).get("close_dollars")}
    except Exception:
        info["parse_error"] = True
    OUT.append(info)
    OUT.append("")

# Also check what the candlestick endpoint returns for a market with no candle data / bad ticker -> error shape
st, h, body = get("/markets/KXNBAGAME-26DEC16WASBOS-BOS/orderbook?depth=10", origin=None)
OUT.append({"name": "orderbook-no-origin", "status": st, "headers": hdrs(h)})
OUT.append({"name": "now_utc", "value": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))})

open(".probe/cors.txt", "w").write("\n".join(json.dumps(x) if isinstance(x, dict) else x for x in OUT) + "\n")
print("written")
