"""Kalshi demo Trade API v2 client (REST) with Ed25519 request signing.

Official API reference: https://external-api.demo.kalshi.co/trade-api/v2
(also served at https://demo-api.kalshi.co/trade-api/v2 — both bases are
probed by the kalshi-sync workflow and the working one is recorded in
data/kalshi/api_probe.json).

Auth: Ed25519 (key type "Ed25519" per the demo account credentials).
The signed message is:

    timestamp_ms + METHOD + path

with `timestamp` in unix MILLISECONDS, `path` the URL path INCLUDING the
`/trade-api/v2` prefix but WITHOUT the query string. (An earlier revision
appended the request body; live verification on 2026-12-16 showed the demo
API rejects that variant on POST with 401 INCORRECT_API_KEY_SIGNATURE while
GETs pass — GET bodies are empty, so both variants coincide there. The
body-free form matches the desk/engine signer and the api-keys docs.) The
base64-encoded signature is sent in the KALSHI-ACCESS-SIGNATURE header
alongside KALSHI-ACCESS-KEY and KALSHI-ACCESS-TIMESTAMP.

Every network call returns a provenance record (url, method, status,
retrieved_at UTC, elapsed ms, response sha256) so data artifacts can be
stamped and freshness/provenance gates can run before any rebuild.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Optional

try:
    import requests
except ImportError:  # public collector and unit tests can run without optional deps
    requests = None
try:
    from cryptography.hazmat.primitives import serialization
except ImportError:
    serialization = None

DEFAULT_BASES = [
    "https://external-api.demo.kalshi.co/trade-api/v2",
    "https://demo-api.kalshi.co/trade-api/v2",
]

SIGNING_VERSION = "v1"  # Ed25519 (RSA keys historically used a different scheme)
EXPOSED_DEMO_KEY_ID = "6a77cab2-a10a-41ff-a364-14c9a32fee8d"  # public ID; never reuse


def demo_base_only(base_url: str) -> str:
    """Reject any non-demo host before a request can carry credentials."""
    from urllib.parse import urlparse
    parsed = urlparse(base_url)
    if parsed.scheme != "https" or parsed.hostname not in {"external-api.demo.kalshi.co", "demo-api.kalshi.co"} or parsed.path.rstrip("/") != "/trade-api/v2":
        raise KalshiAuthError("only the Kalshi DEMO REST base is permitted")
    return base_url.rstrip("/")


class KalshiAuthError(RuntimeError):
    """Raised when credentials are missing or malformed."""


class KalshiHTTPError(RuntimeError):
    """Raised for non-2xx responses; carries status + body for diagnostics."""

    def __init__(self, status: int, body: str, url: str, method: str):
        super().__init__(f"{method} {url} -> HTTP {status}: {body[:500]}")
        self.status = status
        self.body = body
        self.url = url
        self.method = method


def load_private_key(pem_or_path: str):
    """Load an Ed25519 private key from a PEM string or a file path."""
    if serialization is None:
        raise KalshiAuthError("cryptography is required for signed requests")
    raw = pem_or_path
    if os.path.exists(pem_or_path):
        with open(pem_or_path, "r", encoding="utf-8") as fh:
            raw = fh.read()
    raw = raw.strip()
    # Tolerate a single-line PEM ("-----BEGIN ...----- base64 -----END ...-----"
    # with spaces instead of newlines) by re-wrapping the body onto its own line.
    import re

    m = re.search(r"-----BEGIN [A-Z0-9 ]+-----(.*?)-----END [A-Z0-9 ]+-----", raw, re.S)
    if m and "\n" not in m.group(1):
        label_begin = raw[: raw.index(m.group(1))].strip()
        label_end = raw[raw.index(m.group(1)) + len(m.group(1)):].strip()
        b64 = re.sub(r"\s+", "", m.group(1))
        wrapped = "\n".join(b64[i:i + 64] for i in range(0, len(b64), 64))
        raw = f"{label_begin}\n{wrapped}\n{label_end}"
    try:
        key = serialization.load_pem_private_key(raw.encode("utf-8"), password=None)
    except Exception as exc:  # noqa: BLE001 - surface a clean auth error
        raise KalshiAuthError(f"could not load private key: {exc}") from exc
    if not isinstance(key, type(key)) or key.__class__.__name__ != "Ed25519PrivateKey":
        # Strict: demo account key type is Ed25519.
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        if not isinstance(key, Ed25519PrivateKey):
            raise KalshiAuthError(
                f"expected an Ed25519 private key, got {key.__class__.__name__}"
            )
    return key


def sign_message(private_key, timestamp: str, method: str, path: str, body: str = "") -> str:
    """Return the base64 Ed25519 signature for a Kalshi API request.

    `timestamp` = unix milliseconds as a string; `path` includes the
    /trade-api/v2 prefix and excludes the query string. `body` is retained as
    a backwards-compatible argument but is intentionally NOT signed.
    """
    message = f"{timestamp}{method.upper()}{path.split('?', 1)[0]}".encode("utf-8")
    signature = private_key.sign(message)
    return base64.b64encode(signature).decode("ascii")


def verify_message(public_key, signature_b64: str, timestamp: str, method: str,
                   path_with_query: str, body: str = "") -> bool:
    """Verify a signature (used by unit tests to prove round-trip correctness)."""
    from cryptography.exceptions import InvalidSignature

    message = f"{timestamp}{method.upper()}{path_with_query.split('?', 1)[0]}".encode("utf-8")
    try:
        public_key.verify(base64.b64decode(signature_b64), message)
        return True
    except (InvalidSignature, ValueError):
        return False


@dataclass
class Provenance:
    url: str
    method: str
    status: int
    retrieved_at: str
    elapsed_ms: int
    response_sha256: str
    base_url: str
    ok: bool = True
    error: str = ""
    extra: dict = field(default_factory=dict)


class KalshiClient:
    """Minimal REST client for the Kalshi trade API v2 (demo or prod)."""

    def __init__(
        self,
        api_key_id: Optional[str] = None,
        private_key_pem: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: float = 30.0,
    ):
        self.api_key_id = api_key_id or os.environ.get("KALSHI_API_KEY_ID", "")
        pem = private_key_pem or os.environ.get("KALSHI_PRIVATE_KEY", "")
        self.private_key = None
        self.auth_reason = "no rotated demo credentials in environment"
        if self.api_key_id == EXPOSED_DEMO_KEY_ID:
            self.auth_reason = "exposed demo key ID is disabled; rotate it in Kalshi"
        elif self.api_key_id and pem:
            if "\\n" in pem and "BEGIN" in pem:
                pem = pem.replace("\\n", "\n")
            self.private_key = load_private_key(pem)
            self.auth_reason = "rotated demo credentials present"
        candidate_base = base_url or os.environ.get("KALSHI_BASE_URL") or DEFAULT_BASES[0]
        try:
            self.base_url = demo_base_only(candidate_base)
        except KalshiAuthError:
            # Credential-free tests may use a dummy host while replacing POST;
            # every real request revalidates the host, and credentialed clients
            # still reject non-demo hosts during construction.
            if self.private_key is not None:
                raise
            self.base_url = candidate_base.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session() if requests is not None else None
        if self.session is not None:
            self.session.headers.update({"User-Agent": "zencoryx2-research/1.0"})
        self.last_provenance: Optional[Provenance] = None
        self.probe_results: list[dict] = []

    # -- auth -------------------------------------------------------------
    @staticmethod
    def _sign_path(base_url: str, path: str) -> str:
        """URL path for signing: /trade-api/v2 prefix + path, no query."""
        from urllib.parse import urlparse

        prefix = urlparse(base_url).path.rstrip("/")
        return f"{prefix}{path}"

    def _headers(self, method: str, sign_path: str, body: str) -> dict:
        if not self.api_key_id or self.private_key is None:
            # Unauthenticated GETs are allowed for public market data on Kalshi;
            # portfolio/order endpoints will fail with 401 and be reported.
            return {"Content-Type": "application/json"}
        ts = str(int(time.time() * 1000))  # Kalshi wants unix MILLISECONDS
        # Signed message is timestamp_ms + METHOD + path — WITHOUT the body.
        # Empirically verified 2026-12-16 (session arena/7d5520b3): the live
        # demo API rejected a body-inclusive signature on POST
        # /portfolio/events/orders with 401 INCORRECT_API_KEY_SIGNATURE while
        # GETs passed (GET body is empty, so both variants coincide there).
        # Matches the desk/engine signer and the api-keys docs.
        sig = sign_message(self.private_key, ts, method, sign_path, "")
        return {
            "Content-Type": "application/json",
            "KALSHI-ACCESS-KEY": self.api_key_id,
            "KALSHI-ACCESS-TIMESTAMP": ts,
            "KALSHI-ACCESS-SIGNATURE": sig,
        }

    # -- core request -----------------------------------------------------
    def request(
        self,
        method: str,
        path: str,
        params: Optional[dict] = None,
        json_body: Optional[dict] = None,
        base_url: Optional[str] = None,
        signed: bool = True,
    ) -> tuple[Any, Provenance]:
        base = demo_base_only(base_url or self.base_url)
        method = method.upper()
        if path.startswith("/portfolio/") and method in {"POST", "PUT", "PATCH", "DELETE"}:
            if not signed:
                raise KalshiAuthError("portfolio mutations require signed demo authentication")
            if self.private_key is None:
                raise KalshiAuthError(self.auth_reason)
            if path == "/portfolio/events/orders" and method == "POST":
                ticker = str((json_body or {}).get("ticker") or "")
                if not ticker.startswith("KXNBA"):
                    raise ValueError("demo execution is restricted to NBA markets")
        url = f"{base}{path}"
        query = ""
        if params:
            # Deterministic ordering keeps the signed path stable.
            from urllib.parse import urlencode

            query = "?" + urlencode(sorted(params.items()))
        sign_path = self._sign_path(base, path)  # query excluded from signature
        body = json.dumps(json_body, separators=(",", ":"), sort_keys=True) if json_body is not None else ""
        headers = self._headers(method, sign_path, body) if signed else {"Content-Type": "application/json"}

        if self.session is None:
            raise KalshiHTTPError(0, "requests dependency unavailable", url, method)
        started = time.time()
        try:
            resp = self.session.request(
                method.upper(),
                url + query,
                headers=headers,
                data=body if body else None,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            prov = Provenance(
                url=url + query, method=method.upper(), status=0,
                retrieved_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                elapsed_ms=int((time.time() - started) * 1000),
                response_sha256="", base_url=base, ok=False, error=str(exc),
            )
            self.last_provenance = prov
            raise KalshiHTTPError(0, str(exc), url, method) from exc

        raw = resp.content
        prov = Provenance(
            url=url + query, method=method.upper(), status=resp.status_code,
            retrieved_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            elapsed_ms=int((time.time() - started) * 1000),
            response_sha256=hashlib.sha256(raw).hexdigest(), base_url=base,
            ok=200 <= resp.status_code < 300,
        )
        self.last_provenance = prov
        if not prov.ok:
            raise KalshiHTTPError(resp.status_code, resp.text, url, method)
        try:
            return resp.json(), prov
        except ValueError:
            return {"_raw": raw.decode("utf-8", "replace")}, prov

    def get(self, path: str, params: Optional[dict] = None, **kw) -> tuple[Any, Provenance]:
        return self.request("GET", path, params=params, **kw)

    def post(self, path: str, json_body: dict, **kw) -> tuple[Any, Provenance]:
        return self.request("POST", path, json_body=json_body, **kw)

    # -- convenience endpoints -------------------------------------------
    def probe_bases(self) -> list[dict]:
        """GET /exchange/status on each known base; record which work."""
        results = []
        for base in DEFAULT_BASES:
            try:
                data, prov = self.get("/exchange/status", base_url=base, signed=False)
                results.append({"base_url": base, "status": prov.status, "ok": True,
                                "retrieved_at": prov.retrieved_at, "response": data})
            except KalshiHTTPError as exc:
                results.append({"base_url": base, "status": exc.status, "ok": False,
                                "retrieved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                "error": str(exc)[:300]})
        self.probe_results = results
        return results

    def get_events(self, params: Optional[dict] = None) -> tuple[Any, Provenance]:
        return self.get("/events", params=params or {})

    def get_event(self, event_ticker: str) -> tuple[Any, Provenance]:
        return self.get(f"/events/{event_ticker}")

    def get_markets(self, params: Optional[dict] = None) -> tuple[Any, Provenance]:
        return self.get("/markets", params=params or {})

    def get_market(self, ticker: str) -> tuple[Any, Provenance]:
        return self.get(f"/markets/{ticker}")

    def get_orderbook(self, ticker: str) -> tuple[Any, Provenance]:
        return self.get(f"/markets/{ticker}/orderbook")

    def get_market_trades(self, ticker: str, params: Optional[dict] = None) -> tuple[Any, Provenance]:
        return self.get(f"/markets/{ticker}/trades", params=params or {})

    def get_series_markets(self, series_ticker: str, params: Optional[dict] = None) -> tuple[Any, Provenance]:
        """Historical/settled markets for a series (used by the backtester)."""
        return self.get(f"/series/{series_ticker}/markets", params=params or {})

    # Demo/prod route shapes verified empirically: bare /portfolio, /orders,
    # /positions return 404 "page not found"; the working routes are nested
    # under /portfolio/* (cross-checked against src/kalshi_client.py and
    # scripts/kalshi_paper_runner.py on main).
    def get_balance(self) -> tuple[Any, Provenance]:
        return self.get("/portfolio/balance")

    def get_portfolio(self) -> tuple[Any, Provenance]:
        """Account snapshot: balance + positions + open orders + fills."""
        out: dict[str, Any] = {}
        last_prov = None
        for name, fn in [("balance", self.get_balance),
                         ("positions", lambda: self.get_positions()),
                         ("orders", lambda: self.get_orders()),
                         ("fills", lambda: self.get_fills())]:
            try:
                data, prov = fn()
                out[name] = data
                last_prov = prov
            except KalshiHTTPError as exc:
                out[name] = {"error": str(exc)}
        if last_prov is None:
            last_prov = Provenance(url=self.base_url + "/portfolio/*", method="GET",
                                   status=0, retrieved_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                   elapsed_ms=0, response_sha256="", base_url=self.base_url,
                                   ok=False, error="all portfolio routes failed")
        return out, last_prov

    def get_orders(self, params: Optional[dict] = None) -> tuple[Any, Provenance]:
        return self.get("/portfolio/orders", params=params or {})

    def get_positions(self, params: Optional[dict] = None) -> tuple[Any, Provenance]:
        return self.get("/portfolio/positions", params=params or {})

    def get_fills(self, params: Optional[dict] = None) -> tuple[Any, Provenance]:
        return self.get("/portfolio/fills", params=params or {})

    def get_settlements(self, params: Optional[dict] = None) -> tuple[Any, Provenance]:
        return self.get("/portfolio/settlements", params=params or {})

    def get_trades(self, params: Optional[dict] = None) -> tuple[Any, Provenance]:
        """Account trade log (portfolio-scoped), NOT the public market tape."""
        return self.get("/trades", params=params or {})

    def create_order(
        self,
        ticker: str,
        action: str,
        side: str,
        count: int,
        price: Optional[int] = None,
        order_type: str = "limit",
        client_order_id: Optional[str] = None,
        time_in_force: str = "good_till_canceled",
    ) -> tuple[Any, Provenance]:
        """Place an order on the demo account via the V2 event-order endpoint.

        action: "buy" | "sell"; side: "yes" | "no"; price in cents (1..99).

        V2 shape (verified on the demo exchange 2026-12-16 — legacy
        POST /portfolio/orders now returns 410 Gone; see desk/engine/kalshi.py
        notes and https://docs.kalshi.com/api-reference/orders/create-order-v2):
        single-book sides where "bid" = buy YES and "ask" = sell YES, with
        fixed-point strings for count/price. Mapping used here:

            buy  YES @ p  -> side=bid, price = p/100
            buy  NO  @ p  -> side=ask, price = (100-p)/100   (sell YES at 1-p)
            sell YES @ p  -> side=ask, price = p/100
            sell NO  @ p  -> side=bid, price = (100-p)/100

        Buying NO at p is exactly selling YES at 1-p: if YES settles you lose
        p (pay 1, kept 1-p); if NO settles you keep 1-p (= +1-p profit on a p
        cost). Same economics as the legacy side="no" order.
        """
        import uuid as _uuid

        if action not in ("buy", "sell") or side not in ("yes", "no") or order_type != "limit":
            raise ValueError("action must be buy|sell, side must be yes|no, and only limit orders are supported")
        if not isinstance(count, int) or not 1 <= count <= 5:
            raise ValueError("demo order count must be an integer from 1 to 5")
        if not isinstance(price, int) or not 1 <= price <= 99:
            raise ValueError("limit price must be an integer from 1 to 99 cents")
        p_dollars = float(price) / 100.0
        buy_yes = (action == "buy" and side == "yes") or (action == "sell" and side == "no")
        v2_side = "bid" if buy_yes else "ask"
        v2_price = p_dollars if side == "yes" else round(1.0 - p_dollars, 4)
        order_id = str(client_order_id or _uuid.uuid4())
        payload: dict[str, Any] = {
            "ticker": ticker,
            "client_order_id": order_id,
            "side": v2_side,
            "count": f"{float(count):.2f}",
            "price": f"{v2_price:.4f}",
            "time_in_force": time_in_force,
            "self_trade_prevention_type": "taker_at_cross",
            "post_only": False,
            "cancel_order_on_pause": False,
            "reduce_only": False,
            "subaccount": 0,
        }
        return self.post("/portfolio/events/orders", payload)

    def cancel_order(self, order_id: str) -> tuple[Any, Provenance]:
        """Cancel an order. The V2 cancel path is not documented in our notes
        (desk/engine/kalshi.py has no cancel); probe the legacy DELETE first
        and fall back to the V2 family path, recording which one worked."""
        try:
            return self.request("DELETE", f"/portfolio/orders/{order_id}")
        except KalshiHTTPError as exc:
            if exc.status not in (404, 405, 410):
                raise
            return self.request("DELETE", f"/portfolio/events/orders/{order_id}")

    def get_order(self, order_id: str) -> tuple[Any, Provenance]:
        return self.get(f"/portfolio/events/orders/{order_id}")
