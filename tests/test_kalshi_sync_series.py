"""Regression test: the paper-trading snapshot must carry open KXNBAGAME markets.

Bug this guards against (found 2026-12-16): tools/kalshi_sync.py paginated the
global /events?status=open list (capped at 4,000 events and dominated by
non-game NBA series such as KXSTATELEG*), so zero tradeable KXNBAGAME
game-winner markets reached data/kalshi/latest_snapshot.json and the
pre-registered H1 favorite-longshot strategy in tools/paper_trade.py (whose
universe filter is ticker.startswith("KXNBAGAME")) could never fire.

A second bug in the same file stored Kalshi's `_fp` contract quantities divided
by 100 (the value already IS the contract count per the fixed-point docs), so
displayed depth was 100x too small and H1's frozen min_no_depth=50 gate could
never pass.

The test stubs the KalshiClient (no network) and asserts the series-scoped open
markets make it into the snapshot with the correct contract scale. Module
stubs for optional deps (requests / cryptography) are installed only for the
duration of the test and removed afterwards so other test modules are not
affected.
"""
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ.setdefault("KALSHI_SLEEP", "0")  # kalshi_sync reads it at import


def _missing_stubs():
    """Return stub modules for deps that are not installed in a minimal env."""
    stubs = {}
    try:
        import requests  # noqa: F401
    except ModuleNotFoundError:
        m = types.ModuleType("requests")

        class _Resp:
            status_code = 200
            text = "{}"
            content = b"{}"

            def json(self):
                return {}

            def raise_for_status(self):
                return None

        class _Session:
            def __init__(self):
                self.headers = {}

            def get(self, *a, **k):
                return _Resp()

            def post(self, *a, **k):
                return _Resp()

        m.get = lambda *a, **k: _Resp()
        m.post = lambda *a, **k: _Resp()
        m.Session = _Session
        m.exceptions = types.SimpleNamespace(RequestException=Exception)
        stubs["requests"] = m
    try:
        import cryptography  # noqa: F401
    except ModuleNotFoundError:
        c = types.ModuleType("cryptography")
        hz = types.ModuleType("cryptography.hazmat")
        pr = types.ModuleType("cryptography.hazmat.primitives")
        se = types.ModuleType("cryptography.hazmat.primitives.serialization")
        asym = types.ModuleType("cryptography.hazmat.primitives.asymmetric")
        ed = types.ModuleType("cryptography.hazmat.primitives.asymmetric.ed25519")
        pad = types.ModuleType("cryptography.hazmat.primitives.asymmetric.padding")
        hs = types.ModuleType("cryptography.hazmat.primitives.hashes")
        se.load_pem_private_key = lambda *a, **k: None
        ed.Ed25519PrivateKey = type("Ed25519PrivateKey", (), {})
        pad.PSS = type("PSS", (), {})
        pad.MGF1 = type("MGF1", (), {})
        hs.SHA256 = type("SHA256", (), {})
        stubs.update({
            "cryptography": c, "cryptography.hazmat": hz,
            "cryptography.hazmat.primitives": pr,
            "cryptography.hazmat.primitives.serialization": se,
            "cryptography.hazmat.primitives.asymmetric": asym,
            "cryptography.hazmat.primitives.asymmetric.ed25519": ed,
            "cryptography.hazmat.primitives.asymmetric.padding": pad,
            "cryptography.hazmat.primitives.hashes": hs,
        })
    return stubs


class FakeProv:
    def __init__(self, url="/trade-api/v2/markets", status=200):
        self.url = url
        self.method = "GET"
        self.status = status
        self.retrieved_at = "2026-12-16T00:00:00Z"
        self.elapsed_ms = 1
        self.response_sha256 = "0" * 64
        self.base_url = "https://external-api.demo.kalshi.co/trade-api/v2"


class FakeClient:
    """Minimal KalshiClient stand-in: global open list has no KXNBAGAME rows."""

    base_url = "https://external-api.demo.kalshi.co/trade-api/v2"

    def __init__(self):
        self.private_key = None

    def probe_bases(self):
        return [{"base_url": self.base_url, "status": 200, "ok": True, "reachable": True}]

    def get(self, path, params=None):
        params = params or {}
        if path == "/events" and params.get("status") == "open":
            return {"events": [{"event_ticker": "KXSTATELEGPA-26", "title": "State legislature", "volume": 5}]}, FakeProv()
        if path == "/events" and params.get("status") == "settled":
            return {"events": []}, FakeProv()
        if path == "/markets" and params.get("status") == "open":
            series = params.get("series_ticker")
            if series == "KXNBAGAME":
                return {"markets": [{
                    "ticker": "KXNBAGAME-26DEC16CLEORL-CLE",
                    "event_ticker": "KXNBAGAME-26DEC16CLEORL",
                    "title": "Cleveland wins",
                    "yes_bid_dollars": "0.38", "yes_ask_dollars": "0.39",
                    "no_bid_dollars": "0.61", "no_ask_dollars": "0.62",
                    "last_price_dollars": "0.38",
                    "yes_bid_size_fp": "376.46", "yes_ask_size_fp": "376.46",
                    "volume_fp": "26845.69", "open_interest_fp": "929.28",
                    "status": "active", "result": None,
                    "close_time": "2026-12-17T00:00:00Z",
                }]}, FakeProv()
            return {"markets": []}, FakeProv()
        if path == "/markets" and params.get("status") == "settled":
            return {"markets": []}, FakeProv()
        if path.startswith("/markets/") and path.endswith("/trades"):
            return {"trades": []}, FakeProv()
        return {}, FakeProv()

    def get_event(self, ticker):
        return {"event": {"event_ticker": ticker}, "markets": []}, FakeProv()

    def get_orderbook(self, ticker):
        return {"orderbook": {"yes": [], "no": []}}, FakeProv()

    def get_market_trades(self, ticker, params=None):
        return {"trades": []}, FakeProv()

    def get_balance(self):
        return {"balance": 0}, FakeProv()

    def get_positions(self, params=None):
        return {"market_positions": []}, FakeProv()

    def get_orders(self, params=None):
        return {"orders": []}, FakeProv()

    def get_fills(self, params=None):
        return {"fills": []}, FakeProv()

    def get_settlements(self, params=None):
        return {"settlements": []}, FakeProv()


class TestOpenSeriesFetch(unittest.TestCase):
    def test_snapshot_includes_open_kxnbagame_markets(self):
        stubs = _missing_stubs()
        pre_existing = set(sys.modules)
        sys.modules.update(stubs)
        try:
            import tools.kalshi_sync as ks
            with tempfile.TemporaryDirectory() as tmp:
                old_out = ks.OUT_DIR
                old_client = ks.KalshiClient
                ks.OUT_DIR = tmp
                ks.KalshiClient = lambda: FakeClient()
                try:
                    rc = ks.main()
                    self.assertEqual(rc, 0)
                    snap = json.load(open(os.path.join(tmp, "latest_snapshot.json")))["data"]
                    tickers = [m.get("ticker") for m in snap["markets"]]
                    self.assertIn("KXNBAGAME-26DEC16CLEORL-CLE", tickers)
                    row = next(m for m in snap["markets"] if m["ticker"] == "KXNBAGAME-26DEC16CLEORL-CLE")
                    # paper_trade.py H1 reads yes_ask / no_ask / no_ask_size
                    self.assertEqual(float(row["yes_ask"]), 0.39)
                    self.assertIsNotNone(row["no_ask"])
                    # Contract-count *_fp values are contract counts (2-decimal
                    # fixed point), NOT x100 integers: the snapshot must carry
                    # 376.46 contracts at the YES-bid touch, not 3.7646.
                    self.assertAlmostEqual(float(row["no_ask_size"]), 376.46, places=2)
                    self.assertAlmostEqual(float(row["volume"]), 26845.69, places=2)
                finally:
                    ks.OUT_DIR = old_out
                    ks.KalshiClient = old_client
        finally:
            # Remove only what this test added so other test modules in the
            # same pytest process keep the real environment.
            for name in ("kalshi", "kalshi.client", "tools.kalshi_sync"):
                if name not in pre_existing:
                    sys.modules.pop(name, None)
            for name in stubs:
                if name not in pre_existing:
                    sys.modules.pop(name, None)


if __name__ == "__main__":
    unittest.main()
