"""Offline tests on trimmed official nba.com payloads (no network)."""
import json
import unittest
from pathlib import Path

from nbaref import analysis, features, injury, parse
from nbaref.fetch import extract_page_props

FX = Path(__file__).resolve().parent / "fixtures"


def fx(name):
    return json.loads((FX / name).read_text(encoding="utf-8"))


class ParseTests(unittest.TestCase):
    def setUp(self):
        self.team = parse.team_page(fx("team_1610612738.json"))
        self.box = parse.box_score(fx("game_0022600366.json"))

    def test_team_page_official_fields(self):
        t = self.team
        self.assertEqual((t["team_id"], t["tricode"], t["w"], t["l"]), (1610612738, "BOS", 18, 8))
        self.assertEqual(t["pts_pg"], 112.3)
        self.assertEqual(len(t["schedule"]), 87)

    def test_team_directory_has_30_teams(self):
        d = parse.team_directory(self.team["schedule"])
        d[1610612738] = "celtics"
        self.assertEqual(len(d), 30)
        self.assertTrue(all(tid in parse.NBA_TEAM_IDS for tid in d))

    def test_season_type_and_minutes(self):
        self.assertEqual(parse.season_type("0062600001"), "NBA Cup Championship")
        self.assertEqual(parse.minutes_to_float("30:22"), round(30 + 22 / 60, 4))
        self.assertIsNone(parse.minutes_to_float(""))
        self.assertEqual(parse.minutes_to_float("PT02M45.00S"), round(2.75, 4))

    def test_box_score_quarters_sum_and_dnp_blank(self):
        b = self.box
        self.assertEqual(sum(p["score"] for p in b["home"]["periods"]), b["home"]["score"])
        self.assertEqual((b["away"]["score"], b["home"]["score"]), (117, 113))
        dnp = [p for p in b["home"]["players"] if p["comment"].startswith("DNP")]
        self.assertTrue(dnp and all(p["min"] is None and p["pts"] is None for p in dnp))

    def test_next_data_extraction(self):
        html = b'<html><script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"a":1}}}</script></html>'
        self.assertEqual(extract_page_props(html), {"a": 1})
        self.assertIsNone(extract_page_props(b"<html></html>"))


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self.box = parse.box_score(fx("game_0022600366.json"))
        tp = parse.team_page(fx("team_1610612738.json"))
        g = next(x for x in tp["schedule"] if x["game_id"] == "0012600011")
        self.game = {**g, "game_id": "0022600366", "home_id": 1610612739, "away_id": 1610612759, "home": "CLE",
                     "away": "SAS", "home_score": 113, "away_score": 117, "status": 3, "season_type": "Regular Season",
                     "seen_on_team_pages": [1610612739, 1610612759]}

    def test_verified_when_everything_agrees(self):
        self.assertEqual(analysis.verify_final(self.game, self.box), [])

    def test_score_mismatch_is_rejected(self):
        bad = {**self.game, "home_score": 112}
        self.assertTrue(any("score mismatch" in p for p in analysis.verify_final(bad, self.box)))

    def test_missing_box_and_single_schedule_rejected(self):
        g = {**self.game, "seen_on_team_pages": [1610612739]}
        probs = analysis.verify_final(g, None)
        self.assertIn("official box score not retrieved", probs)
        self.assertIn("not present on both teams' official schedules", probs)

    def test_period_sum_mismatch_rejected(self):
        import copy
        b = copy.deepcopy(self.box)
        b["home"]["periods"][0]["score"] += 1
        self.assertTrue(any("do not sum" in p for p in analysis.verify_final(self.game, b)))


class StatsTests(unittest.TestCase):
    def test_wilson_and_fisher(self):
        lo, hi = analysis.wilson(50, 100)
        self.assertAlmostEqual(lo, 0.4038, places=3)
        self.assertAlmostEqual(hi, 0.5962, places=3)
        self.assertEqual(analysis.fisher_ci(None, 50), (None, None))
        lo, hi = analysis.fisher_ci(0.5, 103)
        self.assertTrue(lo < 0.5 < hi)

    def test_pearson(self):
        self.assertAlmostEqual(analysis.pearson([1, 2, 3, 4], [2, 4, 6, 8]), 1.0)
        self.assertIsNone(analysis.pearson([1, 1, 1], [1, 2, 3]))

    def test_haversine_known_distance(self):
        # quarter of a great circle on the sphere = pi/2 * R
        import math
        self.assertAlmostEqual(features.haversine_miles(0, 0, 0, 90), math.pi / 2 * 3958.7613, places=6)
        self.assertAlmostEqual(features.haversine_miles(10, 20, 10, 20), 0.0)

    def test_rest_and_density_flags(self):
        mk = lambda gid, d, h, a, city: {"game_id": gid, "date_et": d, "datetime_utc": d + "T23:00:00Z", "home": h,
                                         "away": a, "arena_city": city, "arena_state": "XX", "status": 3, "is_neutral": False}
        games = [mk("0020000001", "2026-12-01", "BOS", "NYK", "Boston"), mk("0020000002", "2026-12-02", "PHI", "BOS", "Philadelphia"),
                 mk("0020000003", "2026-12-04", "BOS", "MIA", "Boston"), mk("0010000009", "2026-12-03", "BOS", "CHA", "Boston")]
        coords = {("Boston", "XX"): {"lat": 42.3, "lon": -71.0}, ("Philadelphia", "XX"): {"lat": 40.0, "lon": -75.1}}
        rows = [r for r in features.rest_rows(games, coords) if r["team"] == "BOS"]
        self.assertEqual([r["rest_days"] for r in rows], [None, 0, 1])  # preseason game excluded
        self.assertEqual([r["back_to_back"] for r in rows], [None, True, False])
        self.assertTrue(rows[2]["three_in_four"])
        self.assertGreater(rows[1]["travel_miles"], 200)
        self.assertEqual(rows[0]["travel_miles"], None)

    def test_unmatched_venue_is_blank_and_flagged(self):
        coords, flags = features.coords_table([{"arena_city": "Paris", "arena_state": "", "game_id": "x"}], {}, {}, {})
        self.assertEqual(coords, {})
        self.assertEqual(len(flags), 1)


class InjuryTests(unittest.TestCase):
    def test_revision_and_latest(self):
        idx = parse.injury_index(fx("injury_page.json"))
        self.assertTrue(idx["reports"])
        latest = injury.latest_report(idx)
        self.assertEqual(injury.revision_from_url(latest["url"]), max(injury.revision_from_url(r["url"]) for r in idx["reports"]))
        self.assertEqual(injury.revision_from_url(".../Injury-Report_2026-12-16_05_30PM.pdf"), "2026-12-16 17:30 ET")
        self.assertEqual(injury.revision_from_url(".../Injury-Report_2026-12-16_12_15AM.pdf"), "2026-12-16 00:15 ET")

    def test_parse_report_rows(self):
        text = ("12/16/2026 07:00 (ET) BOS@WAS Boston Celtics Tatum, Jayson Out Injury/Illness - Right Achilles; Repair\n"
                "Porziņģis, Kristaps Questionable Injury/Illness - Illness\nWashington Wizards Porter Jr., Kevin Probable Rest\n")
        rows = injury.parse_report(text, {"Boston Celtics": "BOS", "Washington Wizards": "WAS"})
        self.assertEqual(rows[0]["team"], "BOS")
        self.assertEqual((rows[0]["last"], rows[0]["first"], rows[0]["status"]), ("Tatum", "Jayson", "Out"))
        self.assertEqual(rows[-1]["team"], "WAS")
        self.assertEqual(rows[-1]["last"], "Porter Jr.")


if __name__ == "__main__":
    unittest.main()
