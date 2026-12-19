"""Offline unit tests for the multisport engine (stdlib only)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import hypothesis, paper, props, time_price
from engine.series_registry import registry_rows, verified_series


class TestRegistry(unittest.TestCase):
    def test_nba_verified(self):
        self.assertIn("KXNBAGAME", verified_series())
        self.assertIn("KXNBAPTS", verified_series())

    def test_nfl_unverified(self):
        rows = {r["series"]: r for r in registry_rows()}
        self.assertEqual(rows["KXNFLGAME"]["status"], "UNVERIFIED")

    def test_ncaa_unverified_without_probe(self):
        rows = {r["series"]: r for r in registry_rows()}
        self.assertEqual(rows["KXNCAABGAME"]["status"], "UNVERIFIED")
        self.assertEqual(rows["KXNCAAWGAME"]["status"], "UNVERIFIED")

    def test_every_row_has_source(self):
        for r in registry_rows():
            self.assertTrue(r["source_url"].startswith("https://"))
            self.assertTrue(r["evidence"])


class TestTimePrice(unittest.TestCase):
    def test_sharp_moves(self):
        pts = [(1000, 0.50), (1060, 0.62), (1120, 0.61)]
        moves = time_price.sharp_moves(pts)
        self.assertEqual(len(moves), 1)
        self.assertAlmostEqual(moves[0]["delta"], 0.12)

    def test_no_move_below_threshold(self):
        pts = [(1000, 0.50), (1060, 0.55)]
        self.assertEqual(time_price.sharp_moves(pts), [])

    def test_autocorr_none_when_short(self):
        self.assertIsNone(time_price.lag1_autocorr([0.5, 0.51]))

    def test_volatility_buckets_empty(self):
        rows = time_price.volatility_by_bucket({}, {})
        self.assertTrue(all(r["n"] == 0 for r in rows))

    def test_liquidity_buckets(self):
        markets = [{"mid": 0.5, "yes_bid": 0.49, "yes_ask": 0.51, "yes_ask_size": 100.0}]
        rows = time_price.liquidity_vs_price(markets)
        band = [r for r in rows if r["price_band"] == "0.5-0.7"][0]
        self.assertEqual(band["n"], 1)
        self.assertAlmostEqual(band["mean_spread"], 0.02)


class TestProps(unittest.TestCase):
    def test_screen_9_of_10(self):
        rows = []
        for i in range(10):
            rows.append({"player": "Test Player", "team": "TST", "date_et": f"2026-12-{i+1:02d}",
                         "min": "30", "pts": "20" if i < 9 else "5", "reb": "5", "ast": "5", "box_url": "https://www.nba.com/game/x/box-score"})
        out = props.screen(rows)
        pts = [r for r in out if r["stat"] == "PTS"][0]
        self.assertEqual(pts["clears"], 9)
        self.assertEqual(pts["line"], 20.0)

    def test_screen_requires_10_games(self):
        rows = [{"player": "Short", "team": "TST", "date_et": "2026-12-01", "min": "30", "pts": "20", "reb": "5", "ast": "5", "box_url": ""} for _ in range(5)]
        self.assertEqual(props.screen(rows), [])

    def test_parlay_naive(self):
        legs = [{"hit_rate": 0.9}, {"hit_rate": 0.9}]
        p = props.parlay_price(legs, None)
        self.assertAlmostEqual(p["naive"], 0.81)
        self.assertIsNone(p["rho_adjusted"])

    def test_parlay_rho_adjusted(self):
        legs = [{"hit_rate": 0.9}, {"hit_rate": 0.9}]
        p = props.parlay_price(legs, 0.25)
        self.assertIsNotNone(p["rho_adjusted"])
        self.assertGreater(p["rho_adjusted"], p["naive"])  # positive rho lifts joint prob


class TestHypothesis(unittest.TestCase):
    def test_freeze_stable(self):
        h = hypothesis.HYPOTHESES[0]
        self.assertEqual(hypothesis.freeze(h), hypothesis.freeze(h))
        self.assertEqual(len(hypothesis.freeze(h)), 64)

    def test_critique_blocks_small_n(self):
        c = hypothesis.critique("H-TP-01", [0.1] * 5, 5)
        self.assertFalse(c["publishable"])
        self.assertFalse(c["gates"]["sample_size"]["pass"])

    def test_critique_luck_band(self):
        c = hypothesis.critique("H-TP-01", [0.1] * 40, 5, luck_outside_band=True)
        self.assertFalse(c["publishable"])

    def test_bh_correction(self):
        # One tiny p-value survives; one large does not.
        surv = hypothesis.benjamini_hochberg([0.001, 0.9], 0.05)
        self.assertTrue(surv[0])
        self.assertFalse(surv[1])


class TestPaper(unittest.TestCase):
    def test_fee(self):
        fee = paper.taker_fee(0.5, 10)
        self.assertGreater(fee, 0)
        self.assertLess(fee, 0.2)

    def test_fill_caps(self):
        fill = paper.paper_fill("TICK", "yes", 0.9, 100, "H-TP-01", {})
        self.assertLessEqual(fill["contracts"], 10)
        self.assertLessEqual(fill["notional"], 10.0 + 1e-9)

    def test_ledger_chain(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            led = paper.PaperLedger(Path(td) / "ledger.jsonl")
            led.append({"kind": "fill", "ticker": "A"})
            led.append({"kind": "fill", "ticker": "B"})
            v = led.verify()
            self.assertTrue(v["ok"])
            self.assertEqual(v["entries"], 2)

    def test_settle(self):
        fill = paper.paper_fill("TICK", "yes", 0.5, 10, "H-TP-01", {})
        s = paper.settle(fill, "yes")
        self.assertGreater(s["pnl"], 0)


if __name__ == "__main__":
    unittest.main()


class TestSeriesProbe(unittest.TestCase):
    """The probe must classify responses without guessing (offline)."""

    def setUp(self):
        from engine import series_probe
        self.sp = series_probe

    def test_classify_matrix(self):
        c = self.sp.classify
        self.assertEqual(c(200, 12), "EXISTS_OPEN")
        self.assertEqual(c(200, 0), "EXISTS_NO_OPEN")
        self.assertEqual(c(404, 0), "NOT_FOUND")
        self.assertEqual(c(401, 0), "HTTP_401")
        self.assertEqual(c(429, 0), "HTTP_429")
        self.assertEqual(c(None, 0), "UNREACHABLE")

    def test_markets_url_is_public_and_unauthenticated(self):
        url = self.sp.markets_url("https://external-api.demo.kalshi.co/trade-api/v2", "KXNFLGAME")
        self.assertIn("series_ticker=KXNFLGAME", url)
        self.assertIn("status=open", url)
        self.assertTrue(url.startswith("https://"))
        self.assertNotIn("orders", url)
        self.assertNotIn("portfolio", url)

    def test_probe_one_records_http_facts_only(self):
        import json
        class FakeResp:
            status = 200
            def __init__(self, body): self.body = body
            def read(self): return self.body
            def __enter__(self): return self
            def __exit__(self, *a): return False
        orig = self.sp.urllib.request.urlopen
        body = json.dumps({"markets": [{"ticker": "KXNFLGAME-26DEC27TBATL-TB"}, {"ticker": "X2"}]}).encode()
        self.sp.urllib.request.urlopen = lambda req, timeout=None: FakeResp(body)
        try:
            row = self.sp.probe_one("https://example.invalid/api", {"sport": "NFL", "series": "KXNFLGAME", "kind": "moneyline"})
        finally:
            self.sp.urllib.request.urlopen = orig
        self.assertEqual(row["verdict"], "EXISTS_OPEN")
        self.assertEqual(row["markets_returned"], 2)
        self.assertEqual(row["http_status"], 200)
        self.assertIn("KXNFLGAME-26DEC27TBATL-TB", row["sample_tickers"])

    def test_unreachable_is_not_a_market_claim(self):
        orig = self.sp.urllib.request.urlopen
        def boom(req, timeout=None):
            raise OSError("egress blocked")
        self.sp.urllib.request.urlopen = boom
        try:
            row = self.sp.probe_one("https://example.invalid/api", {"sport": "NCAAB", "series": "KXNCAABGAME", "kind": "moneyline"})
        finally:
            self.sp.urllib.request.urlopen = orig
        self.assertEqual(row["verdict"], "UNREACHABLE")
        self.assertIsNone(row["http_status"])
        self.assertIsNone(row["markets_returned"])
        self.assertTrue(row["error"])

    def test_dry_run_writes_nothing(self):
        """--dry-run must print and never touch the data path (no network either)."""
        import tempfile, pathlib
        orig_path = self.sp.OUT_PATH
        orig_run = self.sp.run_probe
        self.sp.run_probe = lambda base, timeout: {
            "generated_at": "1970-01-01T00:00:00Z", "base_url": base, "control": None,
            "control_ok": False, "probes": [], "notes": "stub",
        }
        with tempfile.TemporaryDirectory() as d:
            self.sp.OUT_PATH = pathlib.Path(d) / "series_probe.json"
            path = self.sp.OUT_PATH
            try:
                rc = self.sp.main(["--dry-run"])
            finally:
                self.sp.OUT_PATH = orig_path
                self.sp.run_probe = orig_run
        self.assertEqual(rc, 0)
        self.assertFalse(path.exists())


PROBE_FIXTURE = {
    "generated_at": "2026-12-19T00:07:26Z",
    "control": {"series": "KXNBAGAME", "verdict": "EXISTS_OPEN", "http_status": 200,
                "markets_returned": 80, "url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=open&limit=200"},
    "control_ok": True,
    "probes": [
        {"series": "KXNFLGAME", "sport": "NFL", "verdict": "EXISTS_OPEN", "http_status": 200,
         "markets_returned": 70, "url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNFLGAME&status=open&limit=200"},
        {"series": "KXNCAABGAME", "sport": "NCAAB", "verdict": "EXISTS_NO_OPEN", "http_status": 200,
         "markets_returned": 0, "url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNCAABGAME&status=open&limit=200"},
        {"series": "KXNCAAWGAME", "sport": "NCAAW", "verdict": "NOT_FOUND", "http_status": 404,
         "markets_returned": None, "url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNCAAWGAME&status=open&limit=200"},
    ],
}


class TestProbeOverlay(unittest.TestCase):
    """Probe evidence may upgrade a series — but only under strict rules."""

    def setUp(self):
        from engine import series_registry
        self.sr = series_registry
        self.rows = {r["series"]: r for r in self.sr.apply_probe(self.sr.registry_rows(), PROBE_FIXTURE)}

    def test_exists_open_upgrades_with_evidence(self):
        row = self.rows["KXNFLGAME"]
        self.assertEqual(row["status"], "VERIFIED")
        self.assertIn("series_probe.py 2026-12-19T00:07:26Z", row["evidence"])
        self.assertIn("70 open markets", row["evidence"])
        self.assertIn("series_ticker=KXNFLGAME", row["source_url"])

    def test_zero_markets_is_not_verification(self):
        self.assertEqual(self.rows["KXNCAABGAME"]["status"], "TICKER_CONFIRMED_NO_OPEN")
        self.assertNotEqual(self.rows["KXNCAABGAME"]["status"], "VERIFIED")

    def test_404_is_recorded_not_hidden(self):
        self.assertEqual(self.rows["KXNCAAWGAME"]["status"], "NOT_FOUND_ON_EXCHANGE")

    def test_failed_control_changes_nothing(self):
        broken = dict(PROBE_FIXTURE, control_ok=False)
        rows = {r["series"]: r for r in self.sr.apply_probe(self.sr.registry_rows(), broken)}
        self.assertEqual(rows["KXNFLGAME"]["status"], "UNVERIFIED")
        self.assertEqual(rows["KXNCAABGAME"]["status"], "UNVERIFIED")

    def test_no_probe_changes_nothing(self):
        rows = {r["series"]: r for r in self.sr.apply_probe(self.sr.registry_rows(), None)}
        self.assertEqual(rows["KXNFLGAME"]["status"], "UNVERIFIED")

    def test_unprobed_series_untouched(self):
        self.assertEqual(self.rows["KXNBATOTAL"]["status"], "VERIFIED")  # static snapshot evidence
        self.assertEqual(self.rows["KXNCAAFTOTAL"]["status"], "UNVERIFIED")

    def test_requested_sports_use_weakest_series(self):
        """A verified moneyline must not launder an unverified sibling series."""
        rows = self.sr.apply_probe(self.sr.registry_rows(), PROBE_FIXTURE)
        sports = {r["sport"]: r for r in self.sr.requested_sports(rows)}
        self.assertEqual(sports["NFL"]["status"], "UNVERIFIED")  # TOTAL/SPREAD still unverified
        self.assertEqual(sports["NCAAF women's"]["status"], "NOT_A_VARSITY_SPORT")
        self.assertEqual(sports["NBA"]["status"], "VERIFIED")


class TestCapture(unittest.TestCase):
    def setUp(self):
        from engine import capture
        self.cap = capture

    def test_opens_series_control_first(self):
        got = self.cap.opens_series(PROBE_FIXTURE)
        self.assertEqual(got[0], "KXNBAGAME")
        self.assertIn("KXNFLGAME", got)
        self.assertNotIn("KXNCAABGAME", got)  # EXISTS_NO_OPEN is not capturable
        self.assertNotIn("KXNCAAWGAME", got)

    def test_opens_series_ignores_broken_control(self):
        broken = dict(PROBE_FIXTURE, control_ok=False)
        # opens_series is a pure filter on verdicts; control_ok is enforced by callers
        self.assertEqual(self.cap.opens_series({"control": {"verdict": "UNREACHABLE"}, "probes": []}), [])

    def test_parse_candles_skips_missing_prints(self):
        payload = {"candlesticks": [
            {"end_period_ts": 300, "price": {"close_dollars": "0.42"}},
            {"end_period_ts": 180, "price": {"close_dollars": "0.40"}},
            {"end_period_ts": 240, "price": {"close_dollars": None}},
            {"price": {"close_dollars": "0.44"}},
        ]}
        self.assertEqual(self.cap.parse_candles(payload), [[180, 0.4], [300, 0.42]])

    def test_parse_market_never_zero_fills(self):
        m = self.cap.parse_market({"ticker": "KXNFLGAME-X-Y", "yes_bid_dollars": "0.51",
                                   "yes_ask_dollars": None, "volume_24h_fp": "12"})
        self.assertEqual(m["yes_bid"], 0.51)
        self.assertIsNone(m["yes_ask"])
        self.assertIsNone(m["mid"])
        self.assertEqual(m["volume_24h"], 12.0)

    def test_capture_url_is_public(self):
        import inspect
        src = inspect.getsource(self.cap)
        self.assertNotIn("/portfolio", src)
        self.assertNotIn("orders", src.replace("orders_placed", "").replace("border", ""))


class TestCaptureThrottling(unittest.TestCase):
    """A throttled request is reported as 429 — never as 'no markets'."""

    def setUp(self):
        from engine import capture
        self.cap = capture
        self._sleep, self._open = capture._sleep, capture.urllib.request.urlopen
        capture._sleep = lambda s: None  # never sleep in tests

    def tearDown(self):
        self.cap._sleep, self.cap.urllib.request.urlopen = self._sleep, self._open

    def _http_error(self, code):
        import urllib.error
        import io
        return urllib.error.HTTPError("https://x", code, "err", {}, io.BytesIO(b""))

    def test_429_is_retried_then_reported(self):
        calls = {"n": 0}
        def always_429(req, timeout=None):
            calls["n"] += 1
            raise self._http_error(429)
        self.cap.urllib.request.urlopen = always_429
        status, payload, err = self.cap.get_json("https://x/api", attempts=3, gap=0)
        self.assertEqual(status, 429)
        self.assertEqual(payload, {})
        self.assertEqual(calls["n"], 3)  # bounded, no infinite retry

    def test_transient_429_then_success(self):
        calls = {"n": 0}
        class Ok:
            status = 200
            def read(self): return b'{"markets": [{"ticker": "T"}]}'
            def __enter__(self): return self
            def __exit__(self, *a): return False
        def flaky(req, timeout=None):
            calls["n"] += 1
            if calls["n"] == 1:
                raise self._http_error(429)
            return Ok()
        self.cap.urllib.request.urlopen = flaky
        status, payload, err = self.cap.get_json("https://x/api", attempts=3, gap=0)
        self.assertEqual(status, 200)
        self.assertEqual(calls["n"], 2)
        self.assertEqual(payload["markets"][0]["ticker"], "T")

    def test_404_is_not_retried(self):
        calls = {"n": 0}
        def not_found(req, timeout=None):
            calls["n"] += 1
            raise self._http_error(404)
        self.cap.urllib.request.urlopen = not_found
        status, _, _ = self.cap.get_json("https://x/api", attempts=3, gap=0)
        self.assertEqual(status, 404)
        self.assertEqual(calls["n"], 1)

    def test_summarize_labels_throttle(self):
        row = self.cap.summarize_capture({"series": "KXNFLTOTAL", "markets_http_status": 429,
                                          "markets_count": 0, "series_points": {}})
        self.assertEqual(row["state"], "THROTTLED_HTTP_429")
        self.assertNotEqual(row["state"], "NO_HISTORY")

    def test_summarize_labels_genuine_empty(self):
        row = self.cap.summarize_capture({"series": "KXNCAAWGAME", "markets_http_status": 200,
                                          "markets_count": 0, "series_points": {}})
        self.assertEqual(row["state"], "NO_HISTORY")
