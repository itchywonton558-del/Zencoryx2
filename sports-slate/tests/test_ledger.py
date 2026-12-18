import json
from pathlib import Path
import tempfile
import unittest

from sports_slate.pipeline.ledger import (
    append_entry,
    make_entry,
    protocol_digest,
    read_entries,
    seal_protocol,
    verify_chain,
)

TIME = "2026-12-18T23:00:00Z"


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "ledger.jsonl"

    def tearDown(self):
        self.temp.cleanup()

    def test_protocol_chain_and_tamper_detection(self):
        protocol = {"strategy_id": "TEST", "threshold": 0.03, "protocol_sha256": None}
        protocol["protocol_sha256"] = protocol_digest(protocol)
        sealed = seal_protocol(self.path, protocol, TIME)
        self.assertEqual(sealed["seq"], 1)
        self.assertEqual(sealed["payload"]["protocol_sha256"], protocol["protocol_sha256"])
        self.assertTrue(verify_chain(self.path)["valid"])
        # Identical sealing is idempotent; a different protocol is not overwriteable.
        self.assertEqual(seal_protocol(self.path, protocol, TIME)["entry_hash"], sealed["entry_hash"])
        with self.assertRaises(ValueError):
            seal_protocol(self.path, {"strategy_id": "OTHER"}, TIME)
        append_entry(self.path, "review", {"note": "synthetic test"}, TIME)
        self.assertTrue(verify_chain(self.path)["valid"])
        lines = self.path.read_text().splitlines()
        entry = json.loads(lines[1])
        entry["payload"]["protocol"]["threshold"] = 0.5
        lines[1] = json.dumps(entry)
        self.path.write_text("\n".join(lines) + "\n")
        state = verify_chain(self.path)
        self.assertFalse(state["valid"])
        with self.assertRaises(ValueError):
            append_entry(self.path, "review", {"note": "must not append"}, TIME)

    def test_pre_tip_order_is_explicit_payload_not_enforced_by_hash_alone(self):
        append_entry(self.path, "genesis", {"test": True}, TIME)
        pre = append_entry(self.path, "pre_tip", {"market_id": "m1"}, TIME)
        fill = append_entry(self.path, "paper_fill", {"pre_tip_hash": pre["entry_hash"], "fill": 1}, TIME)
        self.assertEqual(fill["previous_hash"], pre["entry_hash"])
        self.assertTrue(verify_chain(self.path)["valid"])

    def test_invalid_timestamp_is_rejected(self):
        with self.assertRaises(ValueError):
            make_entry(0, "genesis", {}, None, "2026-12-18")


if __name__ == "__main__":
    unittest.main()
