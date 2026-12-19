"""Offline tests for tools/time_price_analysis.py (no network, no file writes)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import time_price_analysis as tpa  # noqa: E402


class TimePriceAnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.orig = json.loads(tpa.ORIG.read_text(encoding="utf-8"))
        cls.live = json.loads(tpa.LIVE.read_text(encoding="utf-8"))
        cls.gaps = tpa.analyze_gaps(cls.orig.get("points", []))
        cls.conv = tpa.analyze_convergence(cls.live)

    def test_gap_coverage_from_committed_data(self):
        self.assertGreater(self.gaps["points"], 10_000)
        self.assertGreater(self.gaps["markets"], 500)
        total = sum(v["n_gaps"] for v in self.gaps["by_gap_bucket"].values())
        self.assertGreater(total, 8_000)

    def test_bucket_rates_are_consistent(self):
        for name, v in self.gaps["by_gap_bucket"].items():
            if v["n_gaps"] == 0:
                self.assertIsNone(v["sharp_rate"], name)
                continue
            self.assertGreaterEqual(v["sharp_rate"], 0.0, name)
            self.assertLessEqual(v["sharp_rate"], 1.0, name)
            self.assertGreaterEqual(v["mean_abs_dp"], 0.0, name)
            if v["sharp_moves_ge_0_10"]:
                self.assertGreaterEqual(v["sharp_rate"], 0.0, name)

    def test_competitive_subset_is_subset(self):
        comp = self.gaps["competitive_subset"]["by_gap_bucket"]
        rule = self.gaps["competitive_subset"]["rule"]
        self.assertIn("[0.02, 0.98]", rule)
        for name in comp:
            self.assertLessEqual(comp[name]["n_gaps"],
                                 self.gaps["by_gap_bucket"][name]["n_gaps"], name)

    def test_convergence_uses_official_settlements_only(self):
        self.assertGreaterEqual(self.conv["events_with_official_settlement"], 50)
        self.assertGreater(self.conv["events_scored"], 0)
        self.assertLessEqual(self.conv["events_scored"],
                             self.conv["events_with_official_settlement"])
        scored = sum(v["n_points"] for v in self.conv["by_hours_to_settlement"].values())
        self.assertGreater(scored, 0)

    def test_committed_output_has_provenance_and_caveats(self):
        rep = json.loads((ROOT / "data" / "analysis" / "time_price.json")
                         .read_text(encoding="utf-8"))
        self.assertIn("price_history", rep["inputs"])
        self.assertIn("live_capture", rep["inputs"])
        self.assertEqual(rep["network"], "none — committed captures only")
        self.assertGreaterEqual(len(rep["caveats"]), 4)
        self.assertIn("settlement_ts", " ".join(rep["caveats"]))


if __name__ == "__main__":
    unittest.main()
