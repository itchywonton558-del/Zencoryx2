"""Kalshi DEMO client (external-api.demo.kalshi.co). Default: public data only.

Authentication (verified against https://docs.kalshi.com/getting_started/api_keys):
headers KALSHI-ACCESS-KEY / KALSHI-ACCESS-TIMESTAMP(ms) / KALSHI-ACCESS-SIGNATURE
where signature = base64(sign(timestamp + METHOD + path_without_query)).
Ed25519 signs directly; RSA uses PSS-SHA256. Timestamp tolerance ±30s.

SAFETY: credentials come ONLY from environment variables
(KALSHI_API_KEY_ID, KALSHI_PRIVATE_KEY_PEM or KALSHI_PRIVATE_KEY_PATH).
They are never read from repo files and never logged. Trading calls require
ALLOW_DEMO_TRADES=1 in addition. The key pasted in the original request is
treated as compromised and must be revoked/rotated before any use here.
"""
from __future__ import annotations
import base64, json, os, time, urllib.request, urllib.error
from .util import now_iso

DEMO_BASE = "https://external-api.demo.kalshi.co/trade-api/v2"
WS_DEMO = "wss://external-api-ws.demo.kalshi.co/trade-api/ws/v2"

def _load_key():
    pem = os.environ.get("KALSHI_PRIVATE_KEY_PEM")
    path = os.environ.get("KALSHI_PRIVATE_KEY_PATH")
    if not pem and path:
        with open(path, encoding="utf-8") as f: pem = f.read()
    if not pem: return None
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    return load_pem_private_key(pem.encode("utf-8"), password=None)

def sign_request(key_id, method, path):
    """path WITHOUT query string, WITH /trade-api/v2 prefix."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives import hashes
    ts = str(int(time.time()*1000))
    msg = f"{ts}{method}{path.split('?')[0]}".encode("utf-8")
    key = _load_key()
    if isinstance(key, Ed25519PrivateKey):
        sig = key.sign(msg)
    else:
        sig = key.sign(msg, padding.PSS(mgf=padding.MGF1(hashes.SHA256()),
                                        salt_length=padding.PSS.DIGEST_LENGTH), hashes.SHA256())
    return {"KALSHI-ACCESS-KEY": key_id, "KALSHI-ACCESS-TIMESTAMP": ts,
            "KALSHI-ACCESS-SIGNATURE": base64.b64encode(sig).decode("utf-8")}

class KalshiDemo:
    def __init__(self, key_id=None, allow_trading=False):
        self.key_id = key_id or os.environ.get("KALSHI_API_KEY_ID")
        self.allow_trading = allow_trading and os.environ.get("ALLOW_DEMO_TRADES") == "1"
        self.base = os.environ.get("KALSHI_BASE_URL", DEMO_BASE).rstrip("/")

    # ---- public (no auth) ----
    def _pub(self, path):
        req = urllib.request.Request(self.base + path, headers={"Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return {"ok": True, "retrieved_at": now_iso(), "url": self.base+path, "data": json.loads(r.read())}
        except Exception as e:
            return {"ok": False, "retrieved_at": now_iso(), "url": self.base+path, "error": f"{type(e).__name__}: {e}"}

    def markets(self, series_ticker=None, status="open", limit=100):
        q = f"?limit={limit}&status={status}" + (f"&series_ticker={series_ticker}" if series_ticker else "")
        return self._pub("/markets" + q)

    def market(self, ticker): return self._pub(f"/markets/{ticker}")

    def orderbook(self, ticker):
        """Returns yes_dollars/no_dollars [price, count] ladders (best = last)."""
        r = self._pub(f"/markets/{ticker}/orderbook")
        if r.get("ok"):
            book = (r["data"] or {}).get("orderbook_fp") or {}
            r["book"] = {"yes_bids": book.get("yes_dollars", []), "no_bids": book.get("no_dollars", []),
                         "best_yes_bid": book["yes_dollars"][-1][0] if book.get("yes_dollars") else None,
                         "best_no_bid": book["no_dollars"][-1][0] if book.get("no_dollars") else None}
            r["book"]["best_yes_ask"] = (str(1-float(r["book"]["best_no_bid"]))
                                         if r["book"]["best_no_bid"] else None)
        return r

    def series(self, ticker): return self._pub(f"/series/{ticker}")

    # ---- authenticated (read) ----
    def _auth(self, method, path, body=None):
        if not self.key_id or _load_key() is None:
            return {"ok": False, "error": "no credentials in env (KALSHI_API_KEY_ID / KALSHI_PRIVATE_KEY_PEM|PATH) — public-only mode"}
        sign_path = "/trade-api/v2" + (path if path.startswith("/") else "/" + path)
        headers = sign_request(self.key_id, method, sign_path)
        data = json.dumps(body).encode() if body is not None else None
        if data: headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base+path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return {"ok": True, "retrieved_at": now_iso(), "data": json.loads(r.read())}
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    def balance(self): return self._auth("GET", "/portfolio/balance")
    def positions(self): return self._auth("GET", "/portfolio/positions")
    def fills(self): return self._auth("GET", "/portfolio/fills")
    def settlements(self): return self._auth("GET", "/portfolio/settlements")

    # ---- trading (double-gated) ----
    def place_order(self, body):
        if not self.allow_trading:
            return {"ok": False, "error": "demo trading LOCKED: require ALLOW_DEMO_TRADES=1 env + explicit allow_trading"}
        return self._auth("POST", "/portfolio/orders", body)
