"""Offline tests for the NCAAB origination desk (stdlib unittest, no network).

Two layers:
  1. Pure-logic tests on clearly-labelled fixtures (ticker parsing, mapping
     rules, HCA pinning, ridge solver, fee math, gates, ledger chain).
  2. Integration tests (skipped until a real capture exists) that cross-check
     the HTML scoreboard parser against the GraphQL scoreboard reading of the
     same official finals — the settlement two-source rule depends on it.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ncaab import engine  # noqa: E402


def _final(home: str, away: str, hs: int, as_: int, cid: str = "1",
           gender: str = "men", date: str = "2026-12-17") -> dict:
    return {"contest_id": cid, "gender": gender, "date": date, "status": "final",
            "home": {"name": home, "score": hs, "rank": None},
            "away": {"name": away, "score": as_, "rank": None},
            "source_url": f"https://www.ncaa.com/game/{cid}"}


class TestTicker(unittest.TestCase):
    def test_parses_real_ticker_shape(self):
        p = engine.parse_total_ticker("KXNCAAMBTOTAL-26DEC18CSUNEV-177")
        self.assertIsNotNone(p)
        self.assertEqual(p["date"], "2026-12-18")
        self.assertEqual(p["codes"], "CSUNEV")
        self.assertEqual(p["strike"], 177)
        splits = engine.code_splits("BINGNIAG")
        self.assertIn(("BING", "NIAG"), splits)
        self.assertTrue(all(len(a) >= 3 and len(h) >= 3 for a, h in splits))

    def test_rejects_garbage(self):
        self.assertIsNone(engine.parse_total_ticker("KXNBAGAME-26DEC18LALMIN-LAL"))
        self.assertIsNone(engine.parse_total_ticker(""))


class TestCodeMatchers(unittest.TestCase):
    def test_prefix_match(self):
        self.assertTrue(engine.code_matches("NEV", "Nevada"))
        self.assertTrue(engine.code_matches("LSU", "LSU"))

    def test_initials_match(self):
        self.assertTrue(engine.code_matches("TCU", "TCU Horned Frogs") or
                        engine.code_matches("TCU", "TCU"))

    def test_no_fuzzy_match_for_colorado_state(self):
        # CSU must NOT map via prefix/initials — fail closed, no guessing.
        self.assertFalse(engine.code_matches("CSU", "Colorado St."))
        self.assertFalse(engine.code_matches("CSU", "Colorado State"))


class TestMapping(unittest.TestCase):
    def _game(self, cid="9", date="2026-12-18", home="Nevada", away="Colorado St.",
              gender="men"):
        return {"contest_id": cid, "gender": gender, "date": date, "status": "pre",
                "home": {"name": home, "score": None, "rank": None},
                "away": {"name": away, "score": None, "rank": None},
                "source_url": f"https://www.ncaa.com/game/{cid}"}

    def test_title_evidence_maps(self):
        markets = [{"ticker": "KXNCAAMBTOTAL-26DEC18CSUNEV-177",
                    "event_ticker": "KXNCAAMBTOTAL-26DEC18CSUNEV"}]
        events = [{"event_ticker": "KXNCAAMBTOTAL-26DEC18CSUNEV",
                   "title": "Colorado State vs Nevada total points"}]
        mapping, unmapped = engine.map_markets(markets, [self._game()], events)
        self.assertIn("KXNCAAMBTOTAL-26DEC18CSUNEV-177", mapping)
        self.assertEqual(
            mapping["KXNCAAMBTOTAL-26DEC18CSUNEV-177"]["evidence"],
            "kalshi_title_contains_both_team_names")
        self.assertEqual(unmapped, [])

    def test_code_evidence_maps_when_unique(self):
        markets = [{"ticker": "KXNCAAMBTOTAL-26DEC18NEVLSU-165",
                    "event_ticker": "E1"}]
        events = []
        g = self._game(home="LSU", away="Nevada")
        mapping, unmapped = engine.map_markets(markets, [g], events)
        self.assertIn("KXNCAAMBTOTAL-26DEC18NEVLSU-165", mapping)
        self.assertEqual(mapping["KXNCAAMBTOTAL-26DEC18NEVLSU-165"]["evidence"],
                         "code_matchers_unique")

    def test_unmatched_market_is_flagged_not_guessed(self):
        markets = [{"ticker": "KXNCAAMBTOTAL-26DEC18CSUNEV-177",
                    "event_ticker": "E1"}]
        mapping, unmapped = engine.map_markets(markets, [self._game()], [])
        self.assertEqual(mapping, {})
        self.assertEqual(len(unmapped), 1)
        self.assertEqual(unmapped[0]["reason"], "no_unique_match")

    def test_missing_date_leaves_unmapped(self):
        markets = [{"ticker": "KXNCAAMBTOTAL-26DEC19NEVLSU-165",
                    "event_ticker": "E1"}]
        mapping, unmapped = engine.map_markets(markets, [self._game()], [])
        self.assertEqual(mapping, {})
        self.assertEqual(unmapped[0]["reason"], "no_unique_match")


class TestHCA(unittest.TestCase):
    def test_pinned_to_measured_rate(self):
        finals = [_final("H", "A", 80, 70, cid=str(i)) for i in range(8)]
        finals += [_final("H", "A", 60, 75, cid=str(100 + i)) for i in range(4)]
        hca = engine.measure_hca(finals)
        self.assertTrue(hca["available"])
        self.assertEqual(hca["n"], 12)
        self.assertAlmostEqual(hca["home_win_rate"], 8 / 12, places=4)
        self.assertGreaterEqual(hca["hca_points"], 0.0)
        self.assertLessEqual(hca["hca_points"], 6.0)

    def test_insufficient_finals_unavailable(self):
        hca = engine.measure_hca([_final("H", "A", 80, 70, str(i)) for i in range(3)])
        self.assertFalse(hca["available"])


class TestRidge(unittest.TestCase):
    def test_ratings_rank_teams_by_margin(self):
        # A beats everyone by ~10; B loses by ~10; hca removed by caller
        rows = [
            ("a", "b", 10.0, 1.0), ("a", "c", 10.0, 1.0), ("b", "c", 0.0, 1.0),
            ("a", "b", 9.0, 1.0), ("a", "c", 11.0, 1.0),
        ]
        ratings = engine.solve_ridge(rows, ["a", "b", "c"], lam=10.0)
        self.assertIsNotNone(ratings)
        self.assertGreater(ratings["a"], ratings["b"])
        self.assertGreater(ratings["a"], ratings["c"])
        self.assertAlmostEqual(sum(ratings.values()), 0.0, places=6)


class TestFee(unittest.TestCase):
    def test_taker_fee_centicent_ceiling(self):
        # 0.07 * 10 * 0.5 * 0.5 = 0.175 exactly
        self.assertAlmostEqual(engine.taker_fee(10, 0.5), 0.175, places=4)
        # 0.07 * 10 * 0.46 * 0.54 = 0.17388 -> ceiling at centicent 0.1739
        self.assertAlmostEqual(engine.taker_fee(10, 0.46), 0.1739, places=4)


class TestLedger(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = (engine.OUT, engine.LEDGER, engine.PREREG, engine.PREREG_SHA)
        tmp = Path(self._tmp.name)
        engine.OUT = tmp
        engine.LEDGER = tmp / "ledger" / "picks.jsonl"
        engine.PREREG = tmp / "preregistration.json"
        engine.PREREG_SHA = tmp / "preregistration.sha256"
        engine.PREREG.write_text('{"id": "x"}', encoding="utf-8")
        import hashlib
        engine.PREREG_SHA.write_text(
            hashlib.sha256(engine.PREREG.read_bytes()).hexdigest(), encoding="utf-8")

    def tearDown(self):
        (engine.OUT, engine.LEDGER, engine.PREREG, engine.PREREG_SHA) = self._old
        self._tmp.cleanup()

    def _candidate(self, cid="100", strategy="NCAAB_TOT_BLEND", eligible=True):
        c = {"strategy": strategy, "contest_id": cid, "gender": "men",
             "date": "2026-12-18", "matchup": "Away @ Home",
             "source_url": f"https://www.ncaa.com/game/{cid}",
             "status": "pre", "start_time": None, "strike": 170,
             "ticker": f"KXNCAAMBTOTAL-26DEC18AWAHOM-170",
             "estimators": {}, "hca": {}, "luck": {}, "market": {},
             "paper": {"side": "over", "fill_price": 0.50,
                       "model_prob_for_side": 0.58, "edge_after_fee": 0.06,
                       "contracts": 10, "fee_total": 0.175,
                       "depth_at_touch": 120},
             "gates": [{"gate": "edge_threshold", "passed": True, "detail": "",
                        "source": ""}],
             "eligible": eligible}
        return c

    def test_seal_is_idempotent_and_chained(self):
        cands = [self._candidate()]
        s1 = engine.seal_picks(cands, [])
        self.assertEqual(len(s1), 1)
        ledger = engine.load_ledger()  # empty on disk; seals not yet appended
        engine.append_ledger(s1)
        ledger = engine.load_ledger()
        s2 = engine.seal_picks(cands, ledger)
        self.assertEqual(s2, [], "re-sealing the same pick must be a no-op")
        self.assertEqual(ledger[0]["prev_hash"], "GENESIS")
        self.assertEqual(ledger[0]["preregistration_sha256"],
                         engine.prereg_status()["hash"])

    def test_ineligible_never_sealed(self):
        s = engine.seal_picks([self._candidate(eligible=False)], [])
        self.assertEqual(s, [])

    def test_settlement_requires_two_sources(self):
        s = engine.seal_picks([self._candidate()], [])
        engine.append_ledger(s)
        ledger = engine.load_ledger()
        games = [_final("Home", "Away", 90, 80, cid="100")]
        # single source only -> unsettled + flag
        settles, flags = engine.settle_picks(ledger, games, None, None)
        self.assertEqual(settles, [])
        self.assertEqual(flags[0]["type"], "settlement_single_source")
        # agreeing second source -> settles
        html = {"100": {"home_score": 90, "away_score": 80}}
        settles, flags = engine.settle_picks(ledger, games, html, None)
        self.assertEqual(len(settles), 1)
        # total = 90+80 = 170 == strike 170 -> push (loses only the fee)
        self.assertEqual(settles[0]["outcome"], "push")

    def test_settlement_conflict_flagged(self):
        s = engine.seal_picks([self._candidate()], [])
        engine.append_ledger(s)
        ledger = engine.load_ledger()
        games = [_final("Home", "Away", 90, 80, cid="100")]
        html = {"100": {"home_score": 91, "away_score": 80}}
        settles, flags = engine.settle_picks(ledger, games, html, None)
        self.assertEqual(settles, [])
        self.assertEqual(flags[0]["type"], "settlement_conflict")

    def test_win_and_loss_pnl(self):
        s = engine.seal_picks([self._candidate()], [])
        engine.append_ledger(s)
        ledger = engine.load_ledger()
        # strike 170; final 175+80=... make total 175 -> over wins
        games = [_final("Home", "Away", 95, 80, cid="100")]  # total 175 > 170
        html = {"100": {"home_score": 95, "away_score": 80}}
        settles, _ = engine.settle_picks(ledger, games, html, None)
        self.assertEqual(settles[0]["outcome"], "over")
        expected = 10 * (1 - 0.50) - 0.175
        self.assertAlmostEqual(settles[0]["pnl_usd"], expected, places=4)


class TestCandidateGates(unittest.TestCase):
    def test_no_market_means_market_gates_fail(self):
        finals = [_final("Nevada", "Boise St.", 80 + (i % 5), 70 + (i % 3),
                         cid=str(i)) for i in range(15)]
        hca = engine.measure_hca(finals)
        e1 = engine.estimate_e1(finals, hca)
        e2 = {"teams": {
            engine.norm_name("Nevada"): {"team": "Nevada", "ppg": 78.0,
                                         "opp_ppg": 68.0, "gm": 10,
                                         "source_off": "https://www.ncaa.com/stats/x",
                                         "source_def": "https://www.ncaa.com/stats/y"},
            engine.norm_name("Boise St."): {"team": "Boise St.", "ppg": 75.0,
                                            "opp_ppg": 66.0, "gm": 10,
                                            "source_off": "https://www.ncaa.com/stats/x",
                                            "source_def": "https://www.ncaa.com/stats/y"}},
        }
        luck = engine.luck_z(finals, e2)
        game = {"contest_id": "42", "gender": "men", "date": "2026-12-18",
                "status": "pre",
                "home": {"name": "Nevada", "score": None, "rank": None},
                "away": {"name": "Boise St.", "score": None, "rank": None},
                "source_url": "https://www.ncaa.com/game/42"}
        engine._GAMES_RETRIEVED_AT = engine.utcnow()
        engine._E2_SIGMA = {"men": 10.0}
        c = engine.build_candidate(game, e1, e2, luck, hca, None, None, None,
                                   "NCAAB_TOT_BLEND")
        by = {g["gate"]: g["passed"] for g in c["gates"]}
        self.assertFalse(by["market_mapped"])
        self.assertFalse(by["quote_freshness"])
        self.assertFalse(by["edge_threshold"])
        self.assertFalse(c["eligible"])
        # estimators still published (projection surface works without a market)
        self.assertIsNotNone(c["estimators"]["e1_total"])
        self.assertIsNotNone(c["estimators"]["e2_total"])

    def test_estimator_agreement_gate_blocks_when_disjoint(self):
        # craft σ and totals so E1/E2 disagree wildly on the over probability
        finals = [_final("Nevada", "Boise St.", 60 + (i % 4), 50 + (i % 3),
                         cid=str(i)) for i in range(15)]  # low-scoring window
        hca = engine.measure_hca(finals)
        e1 = engine.estimate_e1(finals, hca)
        e2 = {"teams": {
            engine.norm_name("Nevada"): {"team": "Nevada", "ppg": 95.0,
                                         "opp_ppg": 90.0, "gm": 10},
            engine.norm_name("Boise St."): {"team": "Boise St.", "ppg": 94.0,
                                            "opp_ppg": 92.0, "gm": 10}},
        }
        luck = engine.luck_z(finals, e2)
        game = {"contest_id": "43", "gender": "men", "date": "2026-12-18",
                "status": "pre",
                "home": {"name": "Nevada", "score": None, "rank": None},
                "away": {"name": "Boise St.", "score": None, "rank": None},
                "source_url": "https://www.ncaa.com/game/43"}
        market = {"ticker": "KXNCAAMBTOTAL-26DEC18NEVBOI-140", "strike": 140,
                  "yes_bid": 0.50, "yes_ask": 0.52, "source_url":
                      "https://external-api.demo.kalshi.co/trade-api/v2"}
        engine._GAMES_RETRIEVED_AT = engine.utcnow()
        engine._E2_SIGMA = {"men": 8.0}
        c = engine.build_candidate(game, e1, e2, luck, hca, market,
                                   {"evidence": "x"}, None, "NCAAB_TOT_BLEND")
        by = {g["gate"]: g["passed"] for g in c["gates"]}
        # window combined ~110 vs season ~187 -> disagreement must exceed 3pp
        self.assertFalse(by["estimator_agreement"])


class TestIntegration(unittest.TestCase):
    """Cross-checks against real captured data (CI provides the capture)."""

    def setUp(self):
        self.games_path = engine.OUT / "games.json"
        if not self.games_path.exists():
            self.skipTest("no captured data yet (first ncaab sync has not run)")

    def test_html_and_graphql_finals_agree(self):
        doc = json.loads(self.games_path.read_text(encoding="utf-8"))
        games = [g for g in doc.get("games", []) if g.get("status") == "final"
                 and isinstance((g.get("home") or {}).get("score"), int)]
        if len(games) < 5:
            self.skipTest("too few captured finals to cross-check")
        html = engine.html_scoreboard_finals()
        if not html:
            self.skipTest("no HTML scoreboards captured yet")
        agree = disagree = 0
        for g in games:
            h = html.get(g["contest_id"])
            if not h:
                continue
            if h["home_score"] == g["home"]["score"] and \
                    h["away_score"] == g["away"]["score"]:
                agree += 1
            else:
                disagree += 1
        self.assertGreater(agree, 0, "HTML parser produced zero agreements")
        self.assertEqual(disagree, 0,
                         f"{disagree} finals disagree between HTML and GraphQL parses "
                         "— settlement two-source rule is unsafe until fixed")

    def test_evaluate_runs_on_real_data(self):
        dash = engine.evaluate()
        self.assertIn("candidates", dash)
        self.assertIn("leaderboard", dash)
        self.assertGreaterEqual(dash["window"]["finals"], 0)

    def test_e2_tables_cover_most_teams(self):
        scoring = json.loads((engine.OUT / "team_scoring.json").read_text())
        for gender in ("men", "women"):
            e2 = engine.estimate_e2(scoring, gender)
            self.assertGreater(e2["n_offense"], 100,
                               f"{gender} offense table under-captured")
            self.assertGreater(e2["n_defense"], 100,
                               f"{gender} defense table under-captured")


if __name__ == "__main__":
    unittest.main()
