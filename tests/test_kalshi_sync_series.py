"""Regression test: the paper-trading snapshot must carry open KXNBAGAME markets.

Bug this guards against (found 2026-12-16): tools/kalshi_sync.py paginated the
global /events?status=open list (capped at 4,000 events and dominated by
non-game NBA series such as KXSTATELEG*), so zero tradeable KXNBAGAME
game-winner markets reached data/kalshi/latest_snapshot.json and the
pre-registered H1 favorite-longshot strategy in tools/paper_trade.py (whose
universe filter is ticker.startswith("KXNBAGAME")) could never fire.

The fix adds series-scoped /markets?series_ticker=...&status=open fetches for
NBA_OPEN_SERIES before the event-embedded collection. This test stubs the
KalshiClient (no network) and asserts the series-scoped open markets make it
into the snapshot's markets list.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ.setdefault("KALSHI_SLEEP", "0")  # kalshi_sync reads it at import

# The sandbox/minimal CI test env may lack requests/cryptography (they are
# only needed for real network calls/signing, which this test stubs out).
# Provide import stubs so the module-level imports in kalshi.client resolve.
# Stubs are installed only under unique keys and removed after import so they
# never leak into other test modules in the same pytest process.
_STUB_KEYS = []
try:
    import requests  # noqa: F401
except ModuleNotFoundError:  # pragma: no cover - minimal env
    import types

    _requests = types.ModuleType("requests")
    class _Resp:  # noqa: D401 - stub
        status_code = 200
        text = "{}"
        content = b"{}"
        def json(self):
            return {}
        def raise_for_status(self):
            return None
    class _Session:  # minimal header-carrying session stub
        def __init__(self):
            self.headers = {}
        def get(self, *a, **k):
            return _Resp()
        def post(self, *a, **k):
            return _Resp()
    _requests.get = lambda *a, **k: _Resp()
    _requests.post = lambda *a, **k: _Resp()
    _requests.Session = _Session
    _requests.exceptions = types.SimpleNamespace(RequestException=Exception)
    sys.modules["requests"] = _requests
    _STUB_KEYS.append("requests")

try:
    import cryptography  # noqa: F401
except ModuleNotFoundError:  # pragma: no cover - minimal env
    import types

    _crypto = types.ModuleType("cryptography")
    _hazmat = types.ModuleType("cryptography.hazmat")
    _prims = types.ModuleType("cryptography.hazmat.primitives")
    _serial = types.ModuleType("cryptography.hazmat.primitives.serialization")
    _asym = types.ModuleType("cryptography.hazmat.primitives.asymmetric")
    _ed = types.ModuleType("cryptography.hazmat.primitives.asymmetric.ed25519")
    _pad = types.ModuleType("cryptography.hazmat.primitives.asymmetric.padding")
    _hashes = types.ModuleType("cryptography.hazmat.primitives.hashes")
    _serial.load_pem_private_key = lambda *a, **k: None
    _ed.Ed25519PrivateKey = type("Ed25519PrivateKey", (), {})
    _pad.PSS = type("PSS", (), {})
    _pad.MGF1 = type("MGF1", (), {})
    _hashes.SHA256 = type("SHA256", (), {})
    for name, mod in {
        "cryptography": _crypto, "cryptography.hazmat": _hazmat,
        "cryptography.hazmat.primitives": _prims,
        "cryptography.hazmat.primitives.serialization": _serial,
        "cryptography.hazmat.primitives.asymmetric": _asym,
        "cryptography.hazmat.primitives.asymmetric.ed25519": _ed,
        "cryptography.hazmat.primitives.asymmetric.padding": _pad,
        "cryptography.hazmat.primitives.hashes": _hashes,
    }.items():
        sys.modules[name] = mod
        _STUB_KEYS.append(name)


def tearDownModule():
    # Drop only the stubs this module installed, so later test modules in the
    # same pytest process see the real environment.
    for k in _STUB_KEYS:
        sys.modules.pop(k, None)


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
        import os as _os
        _os.environ.setdefault("KALSHI_SLEEP", "0")  # module reads it at import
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
                self.assertIsNotNone(row["no_ask_size"])
                # Contract-count *_fp values are contract counts (2-decimal
                # fixed point), NOT x100 integers: the snapshot must carry
                # 376.46 contracts at the YES-bid touch, not 3.7646.
                self.assertAlmostEqual(float(row["no_ask_size"]), 376.46, places=2)
                self.assertAlmostEqual(float(row["volume"]), 26845.69, places=2)
            finally:
                ks.OUT_DIR = old_out
                ks.KalshiClient = old_client


if __name__ == "__main__":
    unittest.main()
