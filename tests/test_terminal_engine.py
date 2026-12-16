import copy
import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from terminal import engine


class TerminalEngineTests(unittest.TestCase):
    def test_preregistration_hash_is_frozen(self):
        self.assertTrue(engine.prereg_integrity()["valid"])
        self.assertEqual(len(engine.prereg_integrity()["sha256"]), 64)

    def test_known_exposed_key_is_refused(self):
        # The ID is not repeated here; the digest is checked against the public
        # coordination record. No private material is present in this test.
        known = "0be18920d3ba1d97fa57c9f64d3cc30cf1f1391ebd02e36b132ea7e98cc340fb"
        self.assertEqual(engine.COMPROMISED_ID_HASH, known)
        self.assertEqual(engine.credentials({})[1], "missing_protected_secret")
        with patch.object(engine, "COMPROMISED_ID_HASH", hashlib.sha256(b"test-id").hexdigest()):
            self.assertEqual(engine.credentials({"KALSHI_API_KEY_ID": "test-id", "KALSHI_PRIVATE_KEY_PEM": "not-used"})[1], "refused_compromised_key")

    def test_canonical_hash_and_tamper(self):
        records = []
        engine.append_record(records, {"b": 2.0, "a": [True, None]})
        engine.append_record(records, {"b": 3})
        self.assertTrue(engine.verify_records(records)["valid"])
        records[0]["payload"]["b"] = 4
        self.assertFalse(engine.verify_records(records)["valid"])
        self.assertEqual(engine.canonical({"b": 2.0, "a": 1}), '{"a":1,"b":2}')

    def test_signing_excludes_query_and_body(self):
        class Key:
            def sign(self, message):
                self.message = message
                return b"signed"
        key = Key()
        with patch.object(engine.time, "time", return_value=123.456), patch.object(engine, "request", return_value={"ok": True}) as req:
            engine.signed("/portfolio/orders?limit=1", "POST", {"count": 1}, auth=("id", key))
            self.assertEqual(key.message, b"123456POST/trade-api/v2/portfolio/orders")
            self.assertEqual(req.call_args.args[2], {"count": 1})

    def test_exploratory_demo_requires_fresh_signal_and_depth(self):
        now = datetime.now(timezone.utc)
        ticker = "KXNBAGAME-26DEC19LALDEN-LAL"
        points = [{"t": (now-timedelta(seconds=3)).isoformat(), "p": .50}, {"t": (now-timedelta(seconds=2)).isoformat(), "p": .38}, {"t": (now-timedelta(seconds=1)).isoformat(), "p": .40}]
        snapshot = {"history": {ticker: points}, "markets": [{"ticker": ticker, "status": "active", "yes_bid": .39, "yes_ask": .40, "retrieved_at": now.isoformat()}], "books": [{"ticker": ticker, "contracts_at_no_touch": 25, "implied_yes_ask": .40, "retrieved_at": now.isoformat()}], "games": [{"game_id": "x", "date": "2026-12-19", "away": "LAL", "home": "DEN", "tip": (now+timedelta(hours=2)).isoformat(), "source_url": "https://www.nba.com/game/x"}], "demo": {"balance": 10}, "injuries": {"revision": (now.astimezone(__import__("zoneinfo").ZoneInfo("America/New_York"))).strftime("%Y-%m-%d %H:%M ET"), "retrieved": now.isoformat()}}
        candidates = engine.exploratory_candidates(snapshot, now)
        self.assertEqual(len(candidates), 1)
        self.assertTrue(engine.exploratory_gate(snapshot, candidates[0], now)["pass"])
        snapshot["books"][0]["contracts_at_no_touch"] = 1
        self.assertFalse(engine.exploratory_gate(snapshot, candidates[0], now)["pass"])

    def test_market_cap_keeps_active_and_recent_settled(self):
        rows = [{"ticker": f"A{i}", "series": "KXNBAGAME", "status": "active"} for i in range(3)]
        rows += [{"ticker": f"S{i}", "series": "KXNBAGAME", "status": "finalized", "settlement_ts": f"2026-12-16T00:{i//60:02d}:{i%60:02d}Z"} for i in range(300)]
        out = engine.cap_markets(rows)
        self.assertEqual(len(out), 253)
        self.assertTrue(all(r["status"] == "active" for r in out[:3]))
        self.assertEqual(out[3]["ticker"], "S299")

    def test_official_injury_index_extracts_pdf_urls(self):
        from nbaref.fetch import extract_page_props
        from nbaref.parse import injury_index
        raw = (engine.ROOT / "data/nba/raw/official_injury_page.html").read_bytes()
        idx = injury_index(extract_page_props(raw) or {})
        self.assertGreater(len(idx["reports"]), 30)
        self.assertTrue(idx["reports"][-1]["url"].endswith(".pdf"))

    def test_fee_rounds_up_to_centicent(self):
        self.assertEqual(engine.taker_fee(.5), .0175)
        self.assertEqual(engine.taker_fee(.1), .0063)
        self.assertEqual(engine.taker_fee(.5, 2, 2), .07)
        self.assertIsNone(engine.taker_fee(None))

    def test_sharp_moves_are_thresholded_and_cause_unverified(self):
        points = [{"t": "2026-12-16T01:00:00Z", "p": .50, "source": "demo-trade-print"},
                  {"t": "2026-12-16T01:00:01Z", "p": .60, "source": "demo-trade-print"},
                  {"t": "2026-12-16T01:00:02Z", "p": .69, "source": "demo-trade-print"}]
        jumps = engine.sharp_moves({"T-X": points})
        self.assertEqual(len(jumps), 1)
        self.assertEqual(jumps[0]["delta"], .1)
        self.assertEqual(jumps[0]["cause_status"], "unverified")

    def test_replay_deduplicates_and_requires_confirmation(self):
        ticker = "KXNBAGAME-26DEC19LALDEN-LAL"
        def p(s, price):
            return {"t": f"2026-12-16T01:00:{s:02d}Z", "p": price, "source": "demo-trade-print"}
        history = {ticker: [p(0,.50), p(1,.38), p(2,.40), p(3,.41)]}
        games = [{"game_id": "x", "date": "2026-12-19", "away": "LAL", "home": "DEN", "tip": "2026-12-20T02:00:00Z", "source_url": "https://www.nba.com/game/x"}]
        result = engine.replay(history, games)
        self.assertEqual(result["metrics"]["entries"], 1)
        self.assertEqual(result["entries"][0]["side"], "yes")
        self.assertEqual(result["entries"][0]["price"], .41)
        self.assertTrue(result["entries"][0]["pre_tip"])
        self.assertTrue(result["ledger_verify"]["valid"])
        self.assertEqual(result["entries"][0]["status"], "open")

    def test_settlement_requires_official_final_and_exchange_result(self):
        entry = {"ticker": "KXNBAGAME-26DEC15DENPOR-DEN", "side": "yes", "price": .5, "cost": .5, "fee": .0175, "contracts": 1}
        game = {"verified": True, "status": "FINAL", "away": "DEN", "home": "POR", "away_score": 120, "home_score": 111,
                "away_quarters": [24,32,34,30], "home_quarters": [26,19,28,38], "source_url": "https://www.nba.com/game/x"}
        self.assertIsNone(engine.settle_trade(entry, game, None))
        self.assertIsNone(engine.settle_trade(entry, {**game, "status": "IN_PROGRESS"}, {"result": "yes"}))
        self.assertEqual(engine.settle_trade(entry, game, {"result": "yes"})["pnl"], .4825)
        self.assertEqual(engine.settle_trade(entry, game, {"result": "no"})["status"], "held_mismatch")
        bad = {**game, "away_quarters": [1,2,3,4]}
        self.assertIsNone(engine.settle_trade(entry, bad, {"result": "yes"}))

    def test_forward_gates_fail_closed(self):
        self.assertFalse(engine.forward_gates({})["pass"])
        self.assertFalse(engine.candidate_gate({}, {"strategy_id": "T02_MODEL_DISAGREEMENT"})["pass"])

    def test_order_sealed_before_send_and_duplicate_blocked(self):
        now = datetime.now(timezone.utc)
        ticker = "KXNBAGAME-26DEC19LALDEN-LAL"
        validation = {"n": 100, "dates": 30, "net_pnl": 1, "market_logloss_ci_lower": .01, "calibration": True,
                      "ledger_verified": True, "max_team_profit_share": .1, "max_date_profit_share": .1}
        snapshot = {"forward_validation": {"T02_MODEL_DISAGREEMENT": validation}, "markets": [{"ticker": ticker, "status": "active", "result": None,
                     "yes_bid": .49, "yes_ask": .50, "no_ask": .51, "retrieved_at": now.isoformat()}],
                    "books": [{"ticker": ticker, "contracts_at_no_touch": 25, "contracts_at_yes_touch": 25, "retrieved_at": now.isoformat()}],
                    "games": [{"game_id": "x", "tip": (now + timedelta(hours=2)).isoformat(), "source_url": "https://www.nba.com/game/x"}]}
        candidate = {"strategy_id": "T02_MODEL_DISAGREEMENT", "ticker": ticker, "game_id": "x", "side": "yes", "price": .50,
                     "contracts": 1, "model_a": .56, "model_b": .55, "anchored_prob": .56, "luck_away": .2, "luck_home": -.1}
        self.assertTrue(engine.candidate_gate(snapshot, candidate, now)["pass"])
        calls = []
        def send(path, method, body, auth=None):
            calls.append((path, method, body, auth))
            self.assertTrue(engine.verify_records(snapshot["forward_ledger"])["valid"])
            return {"ok": True, "status": 201, "body": {"order": {"order_id": "test"}}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(engine, "DATA", Path(tmp)):
            result = engine.execute_candidate(snapshot, candidate, ("test", None), True, send)
            self.assertTrue(result["ok"])
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][2]["yes_price_dollars"], "0.5000")
            self.assertFalse(engine.candidate_gate(snapshot, candidate, now)["pass"])

    def test_seed_snapshot_uses_committed_sources_and_no_fake_account(self):
        snapshot = engine.seed_snapshot()
        self.assertGreater(len(snapshot["markets"]), 0)
        self.assertGreater(len(snapshot["games"]), 0)
        self.assertFalse(snapshot["demo"]["authenticated"])
        self.assertIsNone(snapshot["demo"]["balance"])
        self.assertTrue(snapshot["replay"]["ledger_verify"]["valid"])
        self.assertTrue(all(r.get("source_url", "").startswith("https://") for r in snapshot["games"] if r.get("source_url")))


if __name__ == "__main__":
    unittest.main()
