"""Minimal Kalshi DEMO public Trade API v2 client (stdlib only).

Only unauthenticated GETs. Records provenance for every call (status,
retrieved_at, elapsed). Never logs headers or credentials.

Verified endpoint shapes (2026-12-16, see COORDINATION.md and desk/engine/kalshi.py):
  * GET /markets?series_ticker=KXNBAGAME&status=settled&limit=200&cursor=...
  * GET /series/{series}/markets/{ticker}/candlesticks?start_ts=&end_ts=&period_interval=
      period_interval is in MINUTES (1, 60, 1440); documented hard limit 5000 periods.
  * GET /markets/{ticker}/orderbook?depth=10
  * GET /exchange/status
"""
from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

DEMO_BASE = "https://external-api.demo.kalshi.co/trade-api/v2"
PROD_BASE = "https://api.kalshi.co/trade-api/v2"
MAX_CANDLE_PERIODS = 4900  # documented limit is 5000; stay under it


@dataclass
class Response:
    status: int
    body: dict
    retrieved_at: str
    elapsed_ms: int
    url: str = ""
    error: str = ""


@dataclass
class Client:
    base: str = DEMO_BASE
    timeout: float = 25.0
    min_interval_s: float = 0.15
    user_agent: str = "stratlab/1.0 (+github.com/itchywonton558-del/Zencoryx2)"
    calls: list = field(default_factory=list)
    _last: float = 0.0

    # -- plumbing --------------------------------------------------------------------------
    def _throttle(self) -> None:
        delta = time.time() - self._last
        if delta < self.min_interval_s:
            time.sleep(self.min_interval_s - delta)
        self._last = time.time()

    def get(self, path: str, params: dict | None = None) -> Response:
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": self.user_agent,
                                                   "Accept": "application/json"})
        t0 = time.time()
        status, body, err = 0, {}, ""
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw = r.read()
                status = r.status
                body = json.loads(raw.decode("utf-8")) if raw else {}
        except urllib.error.HTTPError as e:
            status = e.code
            err = f"HTTP {e.code}"
            try:
                body = json.loads(e.read().decode("utf-8"))
            except Exception:
                body = {}
        except Exception as e:  # noqa: BLE001
            err = repr(e)[:200]
        elapsed = int((time.time() - t0) * 1000)
        resp = Response(status, body, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        elapsed, url, err)
        self.calls.append({"method": "GET", "path": path, "status": status,
                           "retrieved_at": resp.retrieved_at, "elapsed_ms": elapsed,
                           "error": err})
        return resp

    # -- endpoints --------------------------------------------------------------------------
    def exchange_status(self) -> Response:
        return self.get("/exchange/status")

    def markets(self, *, status: str = "open", limit: int = 200,
                series_ticker: str | None = None,
                cursor: str | None = None) -> Response:
        params = {"status": status, "limit": limit}
        if series_ticker:
            params["series_ticker"] = series_ticker
        if cursor:
            params["cursor"] = cursor
        return self.get("/markets", params)

    def iter_markets(self, *, status: str = "open", limit: int = 200,
                     series_ticker: str | None = None,
                     max_pages: int = 10) -> list[dict]:
        out: list[dict] = []
        cursor = None
        for _ in range(max_pages):
            r = self.markets(status=status, limit=limit, series_ticker=series_ticker,
                             cursor=cursor)
            if r.status != 200:
                break
            out.extend(r.body.get("markets", []) or [])
            cursor = r.body.get("cursor") or ""
            if not cursor:
                break
        return out

    def candlesticks(self, series_ticker: str, ticker: str, start_ts: int, end_ts: int,
                     period_interval: int = 1) -> Response:
        start_ts, end_ts = clamp_window(start_ts, end_ts, period_interval)
        return self.get(f"/series/{series_ticker}/markets/{ticker}/candlesticks",
                        {"start_ts": start_ts, "end_ts": end_ts,
                         "period_interval": period_interval})

    def orderbook(self, ticker: str, depth: int = 10) -> Response:
        return self.get(f"/markets/{ticker}/orderbook", {"depth": depth})

    def provenance(self) -> dict:
        ok = sum(1 for c in self.calls if c["status"] == 200)
        return {
            "base_url": self.base,
            "calls": len(self.calls),
            "ok": ok,
            "errors": len(self.calls) - ok,
            "retrieved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "response_sha256": hashlib.sha256(
                json.dumps(self.calls, sort_keys=True).encode()).hexdigest(),
        }


def clamp_window(start_ts: int, end_ts: int, period_interval: int = 1) -> tuple[int, int]:
    interval = max(1, int(period_interval))
    if (end_ts - start_ts) // interval > MAX_CANDLE_PERIODS:
        start_ts = end_ts - MAX_CANDLE_PERIODS * interval
    return int(start_ts), int(end_ts)


def money(v) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def epoch(s: str | None) -> int | None:
    """Parse an ISO-8601 Z timestamp to epoch seconds."""
    if not s:
        return None
    try:
        from datetime import datetime
        return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())
    except Exception:
        return None
