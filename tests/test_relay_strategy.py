"""Tests for the relay snapshot builder (session arena/5923f2e2-zencoryx2).

Covers: >= $0.10 jump detection with official NBA causing-event links,
fail-closed snapshot semantics (no previous snapshot -> no inferred jumps),
demo-exec read-only aggregation, ticker date parsing, and output schema.
Stdlib unittest only (no pytest import — keep CI and sandbox discovery green).
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "relay"))

import build_snapshot as bs  # noqa: E402


class JumpDetectionTests(unittest.TestCase):
    CUR = [
        {"ticker": "KXNBAGAME-26DEC19LALDEN-LAL", "last_price": 0.40,
         "event_ticker": "KXNBAGAME-26DEC19LALDEN", "title": "Los Angeles L wins",
         "close_time": "2026-12-22T02:00:00Z"},
        {"ticker": "KXNBAGAME-26DEC19CHIDAL-DAL", "last_price": 0.64,
         "event_ticker": "KXNBAGAME-26DEC19CHIDAL", "title": "Dallas wins",
         "close_time": None},
    ]
    PREV = {"prices": {"KXNBAGAME-26DEC19LALDEN-LAL": 0.52,
                       "KXNBAGAME-26DEC19CHIDAL-DAL": 0.65}}

    def test_jump_at_threshold_detected_with_official_links(self):
        jumps = bs.detect_jumps(self.CUR, self.PREV)
        self.assertEqual(len(jumps), 1)
        j = jumps[0]
        self.assertEqual(j["ticker"], "KXNBAGAME-26DEC19LALDEN-LAL")
        self.assertEqual(j["delta"], -0.12)
        self.assertEqual(j["direction"], "down")
        self.assertEqual(j["nba_date_url"],
                         "https://www.nba.com/games?date=2026-12-19")
        # game id comes from the committed nbaref schedule (official id)
        self.assertEqual(j["nba_game_url"],
                         "https://www.nba.com/game/lal-vs-den-0022600399")

    def test_no_previous_snapshot_means_no_jumps(self):
        # fail closed: without a prior snapshot we never infer a jump
        self.assertEqual(bs.detect_jumps(self.CUR, None), [])
        self.assertEqual(bs.detect_jumps(self.CUR, {}), [])
        self.assertEqual(bs.detect_jumps(self.CUR, {"prices": {}}), [])

    def test_sub_threshold_move_ignored(self):
        cur = [{"ticker": "X", "last_price": 0.55}]
        prev = {"prices": {"X": 0.50}}  # 5c < 10c
        self.assertEqual(bs.detect_jumps(cur, prev), [])

    def test_exact_threshold_detected(self):
        cur = [{"ticker": "X", "last_price": 0.60}]
        prev = {"prices": {"X": 0.50}}  # exactly 10c
        jumps = bs.detect_jumps(cur, prev)
        self.assertEqual(len(jumps), 1)
        self.assertEqual(abs(jumps[0]["delta"]), 0.10)

    def test_missing_price_side_skipped(self):
        cur = [{"ticker": "X", "last_price": None},
               {"ticker": "Y", "last_price": 0.90}]
        prev = {"prices": {"X": 0.10, "Y": 0.10}}  # Y would be +0.80
        jumps = bs.detect_jumps(cur, prev)
        self.assertEqual([j["ticker"] for j in jumps], ["Y"])


class TickerParsingTests(unittest.TestCase):
    def test_game_date_parse(self):
        self.assertEqual(bs.parse_game_date("KXNBAGAME-26DEC16MIAMEM-MEM"),
                         "2026-12-16")
        self.assertEqual(bs.parse_game_date("KXNBAGAME-27JAN05BOSNYK-BOS"),
                         "2027-01-05")

    def test_invalid_tickers_return_none(self):
        for bad in ["", "garbage", "KXNBAGAME-26XXX16ABCD-ABC",
                    "KXNBATOTAL-26DEC16LALDEN-T50"]:
            self.assertIsNone(bs.parse_game_date(bad), bad)

    def test_links_fall_back_to_date_page_when_game_unscheduled(self):
        links = bs.nba_game_links("KXNBAGAME-26DEC16MIAMEM-MEM")
        self.assertEqual(links["nba_date_url"],
                         "https://www.nba.com/games?date=2026-12-16")


class MarketRowTests(unittest.TestCase):
    def test_row_computes_spread_and_depth(self):
        row = bs.market_row({
            "ticker": "KXNBAGAME-26DEC19LALDEN-LAL", "status": "active",
            "yes_bid_dollars": "0.4400", "yes_ask_dollars": "0.4800",
            "yes_bid_size_fp": "435.93", "yes_ask_size_fp": "435.93",
            "last_price_dollars": "0.5200", "volume_24h_fp": "627.86",
        })
        self.assertEqual(row["spread"], 0.04)
        self.assertEqual(row["depth"], 871.86)
        self.assertEqual(row["last_price"], 0.52)

    def test_row_tolerates_missing_fields(self):
        row = bs.market_row({"ticker": "T"})
        self.assertIsNone(row["spread"])
        self.assertIsNone(row["last_price"])
        self.assertEqual(row["depth"], 0.0)


class DemoExecAggregationTests(unittest.TestCase):
    def test_aggregation_reads_history_read_only(self):
        # data/demo_exec/history exists on main with >= 1 real harvest
        out = bs.aggregate_demo_exec()
        self.assertIn("runs", out)
        self.assertIn("orders_placed", out)
        self.assertGreaterEqual(out["runs"], 1)
        # the filled MIAMEM order must be represented
        tickers = [o["ticker"] for o in out["orders_placed"]]
        self.assertIn("KXNBAGAME-26DEC16MIAMEM-MEM", tickers)
        order = next(o for o in out["orders_placed"]
                     if o["ticker"] == "KXNBAGAME-26DEC16MIAMEM-MEM")
        self.assertEqual(order["fill_count"], "10.00")
        self.assertEqual(order["http_status"], 201)
        self.assertTrue(order["source_file"].startswith("data/demo_exec/"))

    def test_aggregation_does_not_write_foreign_files(self):
        # read-only guarantee: snapshot build only touches data/relay/**
        before = {p: p.stat().st_mtime_ns
                  for p in (ROOT / "data" / "demo_exec").rglob("*.json")}
        bs.aggregate_demo_exec()
        after = {p: p.stat().st_mtime_ns
                 for p in (ROOT / "data" / "demo_exec").rglob("*.json")}
        self.assertEqual(before, after)


class BuildOfflineTests(unittest.TestCase):
    def test_offline_build_writes_relay_namespace_only(self):
        # Snapshot the files the offline build rewrites, restore after the
        # test so CI workspaces stay byte-identical to the commit.
        relay_dir = ROOT / "data" / "relay"
        backups = {}
        for p in [relay_dir / "snapshot.json", relay_dir / "performance.json",
                  relay_dir / "index.json"]:
            if p.is_file():
                backups[p] = p.read_bytes()
        hist_before = sorted((relay_dir / "history").glob("*.json")) \
            if (relay_dir / "history").is_dir() else []
        health = Path(tempfile.mkstemp(suffix=".json")[1])
        markets = Path(tempfile.mkstemp(suffix=".json")[1])
        health.write_text(json.dumps({
            "ok": True, "service": "zencoryx2-kalshi-demo-relay",
            "environment": "demo", "key_configured": True,
            "trades_enabled": True, "time": "2026-12-16T17:00:00Z"}))
        markets.write_text(json.dumps({"markets": [{
            "ticker": "KXNBAGAME-26DEC19LALDEN-LAL", "status": "active",
            "yes_bid_dollars": "0.4400", "yes_ask_dollars": "0.4800",
            "yes_bid_size_fp": "10", "yes_ask_size_fp": "10",
            "last_price_dollars": "0.5200", "volume_24h_fp": "5"}]}))
        try:
            before_files = set((ROOT / "data").rglob("*.json"))
            snap, perf = bs.build(health_file=health, markets_file=markets)
            after_files = set((ROOT / "data").rglob("*.json"))
            created = after_files - before_files
            self.assertTrue(all("relay" in str(p) for p in created),
                            f"foreign writes: {created}")
            self.assertEqual(snap["market_count"], 1)
            self.assertTrue(snap["relay_health"]["ok"])
            self.assertEqual(snap["sources"]["kalshi_markets"]["mode"], "file")
            self.assertIn("runs", perf)
            # schema: every jump carries threshold + detected_at
            for j in snap["jumps_since_previous"]:
                self.assertEqual(j["threshold"], bs.JUMP_THRESHOLD)
                self.assertIn("detected_at", j)
        finally:
            health.unlink(missing_ok=True)
            markets.unlink(missing_ok=True)
            # restore committed relay files byte-for-byte; drop test history
            for p, data in backups.items():
                p.write_bytes(data)
            for p in ((relay_dir / "history").glob("*.json")
                      if (relay_dir / "history").is_dir() else []):
                if p not in hist_before:
                    p.unlink(missing_ok=True)
            if (relay_dir / "index.json") not in backups:
                (relay_dir / "index.json").unlink(missing_ok=True)

    def test_jump_threshold_is_site_convention(self):
        self.assertEqual(bs.JUMP_THRESHOLD, 0.10)


if __name__ == "__main__":
    unittest.main()
