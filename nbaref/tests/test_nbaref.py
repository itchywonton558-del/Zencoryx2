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
        # pypdf emits one token per line for the official PDF; page headers can split a reason
        text = "\n".join((
            "Injury Report: 12/16/26 02:00 AM Page 1 of 8 Game Date Game Time Matchup Team Player Name Current Status "
            "Reason 12/16/2026 07:00 (ET) BOS@WAS Boston Celtics Tatum, Jayson Out Injury/Illness - Right Achilles; Repair "
            "Porziņģis, Kristaps Questionable Injury/Illness - Right Knee Injury Report: 12/16/26 02:00 AM Page 2 of 8 "
            "Arthroscopy Washington Wizards Porter Jr., Kevin Probable Rest Shannon Jr, Terrence Out G League - Two- Way "
            "Niederhauser, Yanic Konan Out Injury/Illness - Toe 12/17/2026 09:00 (ET) ATL@DEN Atlanta Hawks NOT YET SUBMITTED").split(" "))
        rows = injury.parse_report(text, {"Boston Celtics": "BOS", "Washington Wizards": "WAS", "Atlanta Hawks": "ATL"})
        got = [(r["team"], r["last"], r["first"], r["status"]) for r in rows]
        self.assertEqual(got, [("BOS", "Tatum", "Jayson", "Out"), ("BOS", "Porziņģis", "Kristaps", "Questionable"),
                               ("WAS", "Porter Jr.", "Kevin", "Probable"), ("WAS", "Shannon Jr", "Terrence", "Out"),
                               ("WAS", "Niederhauser", "Yanic Konan", "Out"), ("ATL", None, None, "NOT YET SUBMITTED")])
        self.assertEqual(rows[1]["reason"], "Injury/Illness - Right Knee Arthroscopy")
        self.assertEqual((rows[0]["game_date"], rows[0]["game_time_et"], rows[0]["matchup"]), ("12/16/2026", "07:00", "BOS@WAS"))
        self.assertEqual((rows[-1]["game_date"], rows[-1]["matchup"]), ("12/17/2026", "ATL@DEN"))

    def test_name_matching_and_diff(self):
        idx = {("WAS", "shannon", "terrence"): 1630000, ("BOS", "tatum", "jayson"): 1628369}
        rows = injury.match_players([{"team": "WAS", "last": "Shannon Jr", "first": "Terrence", "status": "Out"},
                                     {"team": "BOS", "last": "Brown", "first": "Jaylen", "status": "Out"}], idx)
        self.assertEqual([r["player_id"] for r in rows], [1630000, None])
        prev = [{"team": "BOS", "last": "Tatum", "first": "Jayson", "status": "Questionable"},
                {"team": "BOS", "last": "White", "first": "Derrick", "status": "Probable"}]
        cur = [{"team": "BOS", "last": "Tatum", "first": "Jayson", "status": "Out"}]
        d = injury.diff_reports(prev, cur)
        self.assertEqual([(x["player"], x["from"], x["to"]) for x in d],
                         [("Jayson Tatum", "Questionable", "Out"), ("Derrick White", "Probable", "not listed")])


if __name__ == "__main__":
    unittest.main()


def _synthetic_season(n_games=60, seed=7):
    """Deterministic synthetic verified finals + box scores in the official parsed shape."""
    import random
    rnd = random.Random(seed)
    ids = [1610612737 + i for i in range(6)]
    tri = {tid: f"T{i}" for i, tid in enumerate(ids)}
    verified, boxes = [], {}
    for k in range(n_games):
        h, a = rnd.sample(ids, 2)
        gid = f"0022600{k:03d}"

        def side(tid, pts):
            q = [pts // 4] * 3 + [pts - 3 * (pts // 4)]
            fga = rnd.randint(80, 95)
            return {"team_id": tid, "tricode": tri[tid], "score": pts,
                    "periods": [{"period": i + 1, "type": "REGULAR", "score": x} for i, x in enumerate(q)],
                    "stats": {"fga": fga, "fgm": fga // 2, "fg3m": 12, "fg3a": 35, "fta": 22, "ftm": 17, "oreb": 10,
                              "dreb": 33, "reb": 43, "ast": 25, "tov": 13, "stl": 7, "blk": 5, "pf": 19, "pts": pts, "min": 240.0},
                    "players": [], "inactives": []}
        hp, ap = rnd.randint(95, 130), rnd.randint(95, 130)
        if hp == ap:
            hp += 1
        boxes[gid] = {"game_id": gid, "status": 3, "home": side(h, hp), "away": side(a, ap)}
        verified.append({"game_id": gid, "date_et": f"2026-11-{1 + k // 4:02d}", "season_type": "Regular Season",
                         "home": tri[h], "away": tri[a], "home_id": h, "away_id": a, "home_score": hp, "away_score": ap,
                         "is_neutral": False, "home_periods": [p["score"] for p in boxes[gid]["home"]["periods"]],
                         "away_periods": [p["score"] for p in boxes[gid]["away"]["periods"]], "overtimes": 0,
                         "box_url": f"https://www.nba.com/game/{gid}/box-score", "label": "", "sub_label": ""})
    teams = {tid: {"tricode": tri[tid], "slug": "x"} for tid in ids}
    return verified, boxes, teams


class ModelInputTests(unittest.TestCase):
    def test_walkforward_has_no_lookahead(self):
        verified, boxes, teams = _synthetic_season(80)
        full = analysis.totals_walkforward(verified, boxes, teams, min_resid=10)["recent"]
        cut = analysis.totals_walkforward(verified[:60], boxes, teams, min_resid=10)["recent"]
        full_by_id = {x["game_id"]: x for x in full}
        shared = [x for x in cut if x["game_id"] in full_by_id]
        self.assertTrue(shared)
        for x in shared:  # predictions for early games must not change when later games are added
            self.assertEqual(x["pred_total"], full_by_id[x["game_id"]]["pred_total"])
            self.assertEqual(x.get("p_home"), full_by_id[x["game_id"]].get("p_home"))

    def test_walkforward_baseline_is_mean_game_total(self):
        verified, boxes, teams = _synthetic_season(40)
        wf = analysis.totals_walkforward(verified, boxes, teams)
        first = wf["recent"][0]
        idx = [v["game_id"] for v in verified].index(first["game_id"])
        prior = verified[:idx]
        self.assertAlmostEqual(first["baseline_total"], round(sum(v["home_score"] + v["away_score"] for v in prior) / len(prior), 1))

    def test_luck_zero_for_pythagorean_team_and_band(self):
        verified, boxes, teams = _synthetic_season(60)
        rows = analysis.luck(verified, teams)
        self.assertEqual(sum(r["gp"] for r in rows), 2 * 60)
        for r in rows:
            self.assertAlmostEqual(r["luck_wins"], round(r["w"] - r["expected_w"], 1), delta=0.11)
            self.assertEqual(r["noise_band"], "inside" if abs(r["luck_z"]) <= 1.96 else "OUTSIDE")

    def test_team_minutes_from_periods_and_irregularity_flag(self):
        verified, boxes, teams = _synthetic_season(3)
        b = boxes[verified[0]["game_id"]]
        self.assertEqual(analysis.team_minutes(b), 240.0)
        b["home"]["stats"]["min"] = 0.0  # mimic the official payload irregularity seen in 0022600260
        flags = analysis.minutes_flags(verified, boxes)
        self.assertEqual(len(flags), 1)
        b["home"]["periods"].append({"period": 5, "type": "OVERTIME", "score": 0})
        self.assertEqual(analysis.team_minutes(b), 265.0)

    def test_rotation_shares_and_status_join(self):
        logs = []
        for g in range(3):
            for pid, mins in ((1, 36.0), (2, 30.0), (3, 0.0)):
                logs.append({"team": "BOS", "game_id": f"g{g}", "date_et": f"2026-12-0{g + 1}", "season_type": "Regular Season",
                             "player_id": pid, "player": f"P{pid}", "min": mins or None})
        rot = analysis.rotation(logs, {1610612738: {"tricode": "BOS", "slug": "celtics"}},
                                [{"team": "BOS", "player_id": 1, "status": "Out"}])
        r = rot[0]
        self.assertAlmostEqual(r["top8_share"], 1.0)
        self.assertAlmostEqual(r["out_share"], round(36 / 66, 4))
        self.assertAlmostEqual(r["available_share_of_top8"], round(1 - 36 / 66, 4), places=3)
        self.assertEqual(r["players"][0]["status"], "Out")
