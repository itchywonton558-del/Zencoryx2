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
OUT = []
for origin in ["https://example.com", "https://abc-123.e2b.app", "https://itchywonton558-del.github.io", "http://localhost:8000", None]:
    st, h, body = get("/markets?series_ticker=KXNBAGAME&status=open&limit=1", origin=origin)
    OUT.append(json.dumps({"origin_sent": origin, "status": st, "acao": h.get("Access-Control-Allow-Origin"), "acac": h.get("Access-Control-Allow-Credentials"), "vary": h.get("Vary")}))
# does the candlestick path 404 shape matter? check real total ticker candle
st, d = 0, None
req = urllib.request.Request(B + "/markets?series_ticker=KXNBATOTAL&status=open&limit=1", headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0 probe"})
with urllib.request.urlopen(req, timeout=25) as r:
    d = json.loads(r.read())
tk = d["markets"][0]["ticker"]
OUT.append(json.dumps({"total_ticker_sample": tk, "title": d["markets"][0].get("title")}))
st, h, body = get("/series/KXNBATOTAL/markets/%s/candlesticks?start_ts=%d&end_ts=%d&period_interval=1" % (tk, now-3600, now), origin="https://itchywonton558-del.github.io")
info = {"candles_total_real": {"status": st, "acao": h.get("Access-Control-Allow-Origin"), "bytes": len(body)}}
if st == 200:
    cs = json.loads(body).get("candlesticks") or []
    info["candles_total_real"]["n"] = len(cs)
OUT.append(json.dumps(info))
open(".probe/cors2.txt", "w").write("\n".join(OUT) + "\n")
print("done")
