#!/usr/bin/env python3
"""Run the provenance-gated NBA Decision Lab build pipeline."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from nba_lab.build_pipeline import build_all  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Rebuild NBA Decision Lab data & model artifacts.")
    parser.add_argument("--max-age-hours", type=float, default=None, help="Fail if any snapshot is older than N hours.")
    args = parser.parse_args()
    summary = build_all(ROOT, max_age_hours=args.max_age_hours)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
