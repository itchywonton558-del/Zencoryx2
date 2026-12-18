import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("verify_preregistration", Path(__file__).with_name("verify_preregistration.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class FrozenRegistrationTests(unittest.TestCase):
    def test_checked_in_hash_validates(self):
        self.assertTrue(module.verify())

    def test_candidate_strategy_set_is_design_only(self):
        reg = json.loads(module.REG.read_text())
        self.assertEqual(reg["state"], "FROZEN_DESIGN_ONLY_NOT_RUN")
        self.assertIsNone(reg["results"])
        self.assertEqual(reg["picks"], [])
        self.assertGreaterEqual(len(reg["strategies"]), 3)

    def test_registration_has_no_claim_of_activated_edge(self):
        reg = json.loads(module.REG.read_text())
        self.assertTrue(reg["activation_requirements"])
        self.assertIn("500", reg["shared_protocol"]["minimum_gate"])
        self.assertIn("lower confidence bound above zero", reg["shared_protocol"]["profit_gate"])


if __name__ == "__main__":
    unittest.main()
