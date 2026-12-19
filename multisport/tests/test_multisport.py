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

    def test_ncaa_unverified(self):
        rows = {r["series"]: r for r in registry_rows()}
        self.assertEqual(rows["KXNCAAB"]["status"], "UNVERIFIED")
        self.assertEqual(rows["KXNCAAW"]["status"], "UNVERIFIED")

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
