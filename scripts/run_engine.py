#!/usr/bin/env python3
"""Verify ledger and settle only official finals; no orders without all gates."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine.common import DATA
from engine.ledger import load, verify
from engine.pipeline import settle_ledger

parser = argparse.ArgumentParser()
parser.add_argument("--mode", choices=["verify", "settle"], default="verify")
args = parser.parse_args()
if args.mode == "settle":
    settle_ledger()
ledger = load(DATA / "ledger.json")
result = verify(ledger)
print(result)
if not result["valid"]:
    raise SystemExit(1)
