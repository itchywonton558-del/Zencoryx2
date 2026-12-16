"""Offline tests for the browser-direct live demo board and the root poller.

Covers:
  * src/poll_kalshi.py pure functions (mid semantics on real vs empty books,
    order-book ladder ordering, jump detection, series resolution from the
    map/default, resolution merge, tick pruning);
  * src/poll_kalshi.py main() end-to-end with a fake KalshiDemo client against
    a temp data dir (writes, change-only ticks, jump flagging, resolution
    capture, failure handling that preserves prior data);
  * kalshi-live.html static structure (scripts, ids, source links per table);
  * kalshi-live.js pure helpers executed with node when available (skipped
    otherwise).

All payload shapes used here were captured from the public Kalshi DEMO API by
GitHub Actions runner probes on 2026-12-16 (see COORDINATION.md session log
arena/49780710-zencoryx2). No network access is performed by these tests.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import poll_kalshi as pk  # noqa: E402


def demo_market(ticker, event, sub, bid, ask, vol="319.00", oi="27.00", status="active", result=""):
    """One demo market object in the verified V2 shape."""
    return {
        "ticker": ticker, "event_ticker": event, "title": f"{sub} wins", "yes_sub_title": sub,
        "no_sub_title": sub, "status": status, "result": result,
        "yes_bid_dollars": bid, "yes_ask_dollars": ask, "yes_bid_size_fp": "435.93", "yes_ask_size_fp": "435.93",
        "last_price_dollars": "0.4900", "previous_price_dollars": "0.0000",
        "volume_fp": vol, "volume_24h_fp": vol, "open_interest_fp": oi,
        "open_time": "2026-12-16T03:06:02Z", "close_time": "2026-12-22T02:00:00Z",
        "occurrence_datetime": "2026-12-20T05:00:00Z", "updated_time": "2026-12-16T07:24:00Z",
        "rules_primary": f"If {sub} wins the game, then the market resolves to Yes.",
    }


def demo_book(yes_levels, no_levels):
    return {
        "ok": True, "retrieved_at": "2026-12-16T07:24:00Z", "url": "https://external-api.demo.kalshi.co/trade-api/v2/markets/X/orderbook",
        "book": {"yes_bids": yes_levels, "no_bids": no_levels},
    }


class FakeCli:
    """Stands in for KalshiDemo using only documented public calls."""
    open_markets = []
    settled_markets = []
    books = {}
    fail = False

    def _pub(self, path):
        if FakeCli.fail:
            return {"ok": False, "url": "https://external-api.demo.kalshi.co/trade-api/v2" + path, "error": "URLError: simulated", "retrieved_at": "2026-12-16T07:24:00Z"}
        url = "https://external-api.demo.kalshi.co/trade-api/v2" + path
        if "status=open" in path:
            return {"ok": True, "url": url, "retrieved_at": "2026-12-16T07:24:00Z", "data": {"markets": FakeCli.open_markets, "cursor": ""}}
        if "status=settled" in path:
            return {"ok": True, "url": url, "retrieved_at": "2026-12-16T07:24:00Z", "data": {"markets": FakeCli.settled_markets, "cursor": ""}}
        return {"ok": False, "url": url, "error": "unexpected path " + path, "retrieved_at": "2026-12-16T07:24:00Z"}

    def orderbook(self, ticker):
        if ticker in FakeCli.books:
            return FakeCli.books[ticker]
        return {"ok": False, "url": f"https://external-api.demo.kalshi.co/trade-api/v2/markets/{ticker}/orderbook", "error": "HTTP 404", "retrieved_at": "2026-12-16T07:24:00Z"}


class TestPureFunctions(unittest.TestCase):
    def test_parse_market_real_book(self):
        row = pk.parse_market(demo_market("KXNBAGAME-26DEC19LALDEN-LAL", "KXNBAGAME-26DEC19LALDEN", "Los Angeles L", "0.4500", "0.5100"))
        self.assertEqual(row["ticker"], "KXNBAGAME-26DEC19LALDEN-LAL")
        self.assertAlmostEqual(row["yes_bid"], 0.45)
        self.assertAlmostEqual(row["yes_ask"], 0.51)
        self.assertAlmostEqual(row["mid"], 0.48)
        self.assertAlmostEqual(row["volume"], 319.0)
        self.assertAlmostEqual(row["open_interest"], 27.0)
        self.assertTrue(row["source_url"].startswith("https://external-api.demo.kalshi.co/trade-api/v2/markets/"))

    def test_parse_market_empty_book_has_no_mid(self):
        row = pk.parse_market(demo_market("KXNBAGAME-26DEC15DENPOR-DEN", "KXNBAGAME-26DEC15DENPOR", "Denver", "0.0000", "1.0000"))
        self.assertIsNone(row["mid"], "0.00 bid / 1.00 ask is an empty book, not a price")
        self.assertAlmostEqual(row["yes_bid"], 0.0)
        self.assertAlmostEqual(row["yes_ask"], 1.0)

    def test_parse_orderbook_best_first(self):
        res = pk.parse_orderbook(demo_book(
            [["0.4300", "435.93"], ["0.4400", "435.93"], ["0.4500", "435.93"]],
            [["0.4700", "435.93"], ["0.4800", "435.93"], ["0.4900", "435.93"]],
        ))
        self.assertEqual([l["price"] for l in res["yes_bids"]], [0.45, 0.44, 0.43])
        self.assertEqual([l["price"] for l in res["no_bids"]], [0.49, 0.48, 0.47])
        self.assertAlmostEqual(res["best_yes_bid"], 0.45)
        self.assertAlmostEqual(res["implied_yes_ask"], 0.51)
        self.assertAlmostEqual(res["yes_bids"][0]["contracts"], 435.93)

    def test_detect_jumps_threshold(self):
        hist = [
            {"ticker": "A", "ts": 1, "mid": 0.40},
            {"ticker": "A", "ts": 2, "mid": 0.50},   # +0.10 exactly -> flagged
            {"ticker": "A", "ts": 3, "mid": 0.59},   # +0.09 -> not flagged
            {"ticker": "A", "ts": 4, "mid": 0.44},   # -0.15 -> flagged
            {"ticker": "B", "ts": 1, "mid": None},   # no mid -> ignored
            {"ticker": "B", "ts": 2, "mid": 0.50},
        ]
        jumps = pk.detect_jumps(hist)
        self.assertEqual(len(jumps), 2)
        self.assertEqual(jumps[0]["delta"], 0.1)
        self.assertEqual(jumps[0]["ticker"], "A")
        self.assertEqual(jumps[1]["delta"], -0.15)
        self.assertIn("causation NOT claimed", jumps[0]["note"])

    def test_series_from_map_precedence(self):
        self.assertEqual(pk.series_from_map({}), ["KXNBAGAME"])
        self.assertEqual(pk.series_from_map({"series_tickers": ["KXNBATOTAL"]}), ["KXNBATOTAL"])
        self.assertEqual(
            pk.series_from_map({"series_tickers": ["KXNBATOTAL"], "tickers": ["KXNBAGAME-26DEC16WASBOS-BOS"]}),
            ["KXNBATOTAL", "KXNBAGAME"],
        )
        # dedupe while keeping order
        self.assertEqual(pk.series_from_map({"series_tickers": ["KXNBAGAME", "KXNBAGAME"]}), ["KXNBAGAME"])

    def test_merge_resolutions(self):
        settled = [
            {"ticker": "KXNBAGAME-26DEC14NYKHOU-NYK", "event_ticker": "KXNBAGAME-26DEC14NYKHOU", "yes_sub_title": "New York", "result": "yes", "settlement_value_dollars": "1.0000", "status": "finalized", "close_time": "2026-12-15T04:26:18Z"},
            {"ticker": "KXNBAGAME-26DEC14NYKHOU-HOU", "event_ticker": "KXNBAGAME-26DEC14NYKHOU", "yes_sub_title": "Houston", "result": "no", "settlement_value_dollars": "0.0000", "status": "finalized", "close_time": "2026-12-15T04:26:18Z"},
            {"ticker": "X-UNSETTLED", "result": "", "status": "active"},  # no result -> not recorded
        ]
        out = pk.merge_resolutions({}, settled, "2026-12-16T07:30:00Z")
        self.assertEqual(sorted(out), ["KXNBAGAME-26DEC14NYKHOU-HOU", "KXNBAGAME-26DEC14NYKHOU-NYK"])
        self.assertEqual(out["KXNBAGAME-26DEC14NYKHOU-NYK"]["result"], "yes")
        self.assertEqual(out["KXNBAGAME-26DEC14NYKHOU-NYK"]["source"], "kalshi_demo_api")
        self.assertIn("not an official", out["KXNBAGAME-26DEC14NYKHOU-NYK"]["note"])

    def test_poll_client_is_public_only_with_browser_agent(self):
        # PollClient overrides only the public GET path and sends a browser-like
        # agent (the demo edge can refuse bare urllib agents). It must never
        # carry the signed portfolio endpoints into the poller.
        self.assertTrue(issubclass(pk.PollClient, pk.KalshiDemo))
        self.assertIn("Mozilla/5.0", pk.PollClient.UA)
        src = (ROOT / "src" / "poll_kalshi.py").read_text()
        for banned in ["/portfolio/", "place_order", "_auth("]:
            self.assertNotIn(banned, src.split("class PollClient")[1].split("def _fl")[0], f"PollClient must not use {banned}")

    def test_prune_ticks(self):
        now = 1_000_000
        hist = [{"ticker": "A", "ts": now - 100 * 3600, "mid": 0.4}, {"ticker": "A", "ts": now - 3600, "mid": 0.5}]
        out = pk.prune_ticks(hist, now, max_age_h=24, max_rows=10)
        self.assertEqual(len(out), 1)
        self.assertAlmostEqual(out[0]["mid"], 0.5)


class TestPollerMain(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="kl_poll_"))
        self._data = pk.DATA
        pk.DATA = self.tmp
        FakeCli.open_markets = [
            demo_market("KXNBAGAME-26DEC16WASBOS-BOS", "KXNBAGAME-26DEC16WASBOS", "Boston", "0.8300", "0.8400", vol="88294.77", oi="1412.17"),
            demo_market("KXNBAGAME-26DEC16WASBOS-WAS", "KXNBAGAME-26DEC16WASBOS", "Washington", "0.1600", "0.1700", vol="88563.71", oi="2820.34"),
            demo_market("KXNBAGAME-26DEC15DENPOR-DEN", "KXNBAGAME-26DEC15DENPOR", "Denver", "0.0000", "1.0000", vol="370603.25", oi="18014.80"),
        ]
        FakeCli.settled_markets = [
            {"ticker": "KXNBAGAME-26DEC14NYKHOU-NYK", "event_ticker": "KXNBAGAME-26DEC14NYKHOU", "yes_sub_title": "New York", "result": "yes", "settlement_value_dollars": "1.0000", "status": "finalized", "close_time": "2026-12-15T04:26:18Z"},
        ]
        FakeCli.books = {
            "KXNBAGAME-26DEC16WASBOS-WAS": demo_book([["0.1500", "100"], ["0.1600", "200"]], [["0.8300", "50"], ["0.8400", "60"]]),
            "KXNBAGAME-26DEC16WASBOS-BOS": demo_book([["0.8200", "120"], ["0.8300", "240"]], [["0.1600", "70"], ["0.1700", "80"]]),
        }
        FakeCli.fail = False
        self._cli = pk.PollClient
        pk.PollClient = lambda *a, **k: FakeCli()

    def tearDown(self):
        pk.DATA = self._data
        pk.PollClient = self._cli
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_poll_writes_ticks_books_and_resolutions(self):
        pk.main()
        ticks = json.loads((self.tmp / "ticks.json").read_text())
        snap = json.loads((self.tmp / "live_snapshot.json").read_text())
        self.assertTrue(ticks["ok"])
        self.assertEqual(ticks["series"], ["KXNBAGAME"])
        # 2 real books -> 2 mid ticks; the empty book yields no tick
        self.assertEqual(len(ticks["ticks"]), 2)
        self.assertEqual(ticks["ticks"][0]["ticker"], "KXNBAGAME-26DEC16WASBOS-BOS")
        self.assertAlmostEqual(ticks["ticks"][0]["mid"], 0.835)
        self.assertAlmostEqual(ticks["ticks"][0]["bid"], 0.83)
        self.assertEqual(ticks["basis"], "tick.mid = (yes_bid_dollars + yes_ask_dollars) / 2 when the demo book is real; a 0.00/1.00 book has no mid")
        self.assertIn("KXNBAGAME-26DEC16WASBOS-WAS", ticks["books"])
        self.assertAlmostEqual(ticks["books"]["KXNBAGAME-26DEC16WASBOS-WAS"]["best_yes_bid"], 0.16)
        self.assertAlmostEqual(ticks["books"]["KXNBAGAME-26DEC16WASBOS-WAS"]["implied_yes_ask"], 0.16)
        self.assertEqual(ticks["resolutions"]["KXNBAGAME-26DEC14NYKHOU-NYK"]["result"], "yes")
        self.assertEqual(snap["markets_open"], 3)
        self.assertEqual(snap["books_captured"], 2)
        # one book-level miss (the empty-book DEN row has no ladder in the fake)
        self.assertEqual(ticks["list_errors"], 0)
        self.assertTrue(all(e.get("stage") == "book" for e in ticks["errors"]))
        self.assertEqual(snap["resolutions_stored"], 1)
        # empty book market is in the snapshot but with mid None (nothing invented)
        den = next(r for r in snap["markets"] if r["ticker"] == "KXNBAGAME-26DEC15DENPOR-DEN")
        self.assertIsNone(den["mid"])

    def test_second_poll_change_only_and_jump(self):
        pk.main()
        # move Boston's mid by >= $0.10
        FakeCli.open_markets[0]["yes_bid_dollars"] = "0.7000"
        FakeCli.open_markets[0]["yes_ask_dollars"] = "0.7100"
        pk.main()
        ticks = json.loads((self.tmp / "ticks.json").read_text())
        bos = [t for t in ticks["ticks"] if t["ticker"] == "KXNBAGAME-26DEC16WASBOS-BOS"]
        was = [t for t in ticks["ticks"] if t["ticker"] == "KXNBAGAME-26DEC16WASBOS-WAS"]
        self.assertEqual(len(bos), 2, "changed mid appends a tick")
        self.assertEqual(len(was), 1, "unchanged mid does not append a tick")
        self.assertAlmostEqual(bos[-1]["mid"], 0.705)
        jumps = ticks["jumps"]
        self.assertTrue(any(j["ticker"] == "KXNBAGAME-26DEC16WASBOS-BOS" and abs(j["delta"]) >= 0.1 for j in jumps))

    def test_failure_preserves_prior_data(self):
        pk.main()
        before = json.loads((self.tmp / "ticks.json").read_text())
        FakeCli.fail = True
        pk.main()
        after = json.loads((self.tmp / "ticks.json").read_text())
        snap = json.loads((self.tmp / "live_snapshot.json").read_text())
        self.assertFalse(after["ok"])
        self.assertEqual(after["ticks"], before["ticks"], "failed poll must not lose stored ticks")
        self.assertEqual(after["resolutions"], before["resolutions"])
        self.assertFalse(snap["ok"])
        self.assertTrue(snap["errors"])
        self.assertIn("nothing inferred", snap["note"].lower())


class _Html(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.scripts, self.styles, self.links = set(), [], [], []
        self.rows, self._row, self._in_td, self._hrefs = [], None, False, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "script" and a.get("src"):
            self.scripts.append(a["src"])
        if tag == "link" and a.get("rel") == "stylesheet":
            self.styles.append(a.get("href"))
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
            if self._row is not None and self._in_td:
                self._hrefs.append(a["href"])
        if tag == "tr":
            self._row = {"cells": 0, "span": False}
            self._hrefs = []
        if tag == "td" and self._row is not None:
            self._in_td = True
            self._row["cells"] += 1
            if int(a.get("colspan", "1") or 1) > 1:
                self._row["span"] = True

    def handle_endtag(self, tag):
        if tag == "td":
            self._in_td = False
        if tag == "tr" and self._row is not None:
            self._row["hrefs"] = list(self._hrefs)
            self.rows.append(self._row)
            self._row = None


class TestStaticPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "kalshi-live.html").read_text(encoding="utf-8")
        cls.js = (ROOT / "kalshi-live.js").read_text(encoding="utf-8")
        cls.parsed = _Html()
        cls.parsed.feed(cls.html)

    def test_required_ids(self):
        for needed in ["kl-topic", "kl-ticker", "kl-windows", "kl-chart", "kl-market-rows", "kl-book-rows", "kl-jumps", "kl-settled-rows", "kl-status", "kl-fallback-banner"]:
            self.assertIn(needed, self.parsed.ids, f"missing element id {needed}")

    def test_scripts_and_stylesheet(self):
        self.assertEqual(self.parsed.scripts, ["app.js", "kalshi-live.js"])
        self.assertEqual(self.parsed.styles, ["style.css"])
        for src in self.parsed.scripts + self.parsed.styles:
            self.assertTrue((ROOT / src).exists(), f"{src} must exist locally")

    def test_static_table_rows_have_source_or_span(self):
        # same rule as scripts/validate_site.py: every static table row with
        # more than one cell must carry an HTTPS link or a colspan.
        for i, row in enumerate(self.parsed.rows, 1):
            if row["cells"] > 1 and not row["span"]:
                self.assertTrue(any(h.startswith("https://") for h in row["hrefs"]), f"row {i} lacks an HTTPS source link")

    def test_no_credentials_or_secret_material(self):
        for pat in [r"BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY", r"KALSHI-ACCESS-KEY", r"KALSHI_API_KEY_ID\s*="]:
            self.assertIsNone(re.search(pat, self.html + self.js), f"unexpected credential pattern {pat}")

    def test_only_public_unauthenticated_endpoints(self):
        self.assertIn("https://external-api.demo.kalshi.co/trade-api/v2", self.js)
        self.assertNotIn("/portfolio/", self.js, "the live board must not call authenticated portfolio endpoints")
        self.assertIn("credentials: \"omit\"", self.js)

    def test_documented_jump_threshold_and_windows(self):
        self.assertIn("const JUMP = 0.10", self.js)
        for w in ["data-w=\"60\"", "data-w=\"900\"", "data-w=\"3600\"", "data-w=\"21600\"", "data-w=\"86400\""]:
            self.assertIn(w, self.html)
        self.assertIn("causation NOT claimed", self.js)


class TestJsHelpersViaNode(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_node_pure_helpers(self):
        script = r"""
const K = require(process.argv[1]);
const assert = require("assert");
assert.strictEqual(K.midFromMarket({yes_bid_dollars:"0.4500", yes_ask_dollars:"0.5100"}), 0.48);
assert.strictEqual(K.midFromMarket({yes_bid_dollars:"0.0000", yes_ask_dollars:"1.0000"}), null);
assert.strictEqual(K.midFromCandle({yes_bid:{close_dollars:"0.1400"}, yes_ask:{close_dollars:"0.1500"}}), 0.145);
assert.strictEqual(K.midFromCandle({yes_bid:{close_dollars:"0.0000"}, yes_ask:{close_dollars:"1.0000"}}), null);
assert.deepStrictEqual(K.parseEventTicker("KXNBAGAME-26DEC16WASBOS"), {series:"KXNBAGAME", date:"2026-12-16", away:"WAS", home:"BOS"});
assert.strictEqual(K.parseEventTicker("KXNBAGAME-26XXX16WASBOS"), null);
const ob = K.parseOrderbook({orderbook_fp:{yes_dollars:[["0.4300","435.93"],["0.4400","435.93"],["0.4500","435.93"]], no_dollars:[["0.4700","435.93"],["0.4800","435.93"],["0.4900","435.93"]]}});
assert.strictEqual(ob.yes_bids[0].price, 0.45);
assert.strictEqual(ob.no_bids[0].price, 0.49);
assert.strictEqual(ob.implied_yes_ask, 0.51);
const j = K.jumpsFromObs([{ts:1,mid:0.4},{ts:2,mid:0.5},{ts:3,mid:0.49}]);
assert.strictEqual(j.length, 1);
assert.strictEqual(j[0].delta, 0.1);
assert.strictEqual(K.jumpsFromObs([{ts:1,mid:null},{ts:2,mid:0.5}]).length, 0);
const mp = K.mergePath([{end_period_ts:100, yes_bid:{close_dollars:"0.40"}, yes_ask:{close_dollars:"0.42"}}], [{ts:100, mid:0.415, src:"live"},{ts:105,mid:0.42}]);
assert.strictEqual(mp.length, 2);
assert.strictEqual(mp[0].src, "live");
assert.strictEqual(K.windowOf([{ts:0,mid:0.5},{ts:100,mid:0.5}], 60).length, 1);
console.log("node helpers ok");
"""
        proc = subprocess.run(["node", "-e", script, str(ROOT / "kalshi-live.js")], capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn("node helpers ok", proc.stdout)


if __name__ == "__main__":
    unittest.main()
