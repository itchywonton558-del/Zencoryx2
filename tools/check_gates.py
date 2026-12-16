#!/usr/bin/env python3
"""Rebuild gate: refuse to rebuild/publish site data unless every critical
freshness + provenance gate passed.

Usage: python tools/check_gates.py data/nba/gates.json
Exit 0 = safe to rebuild; exit 4 = do NOT rebuild (flag the data instead).
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone


def main() -> int:
    path = sys.argv[1] if len(sys.argv) > 1 else "data/nba/gates.json"
    if not os.path.exists(path):
        print(f"GATE-REBUILD: FAIL — {path} missing (no sync has run yet)")
        return 4
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    gates = doc.get("gates") or []
    generated = doc.get("generated_at", "")
    critical_failed = [g for g in gates if g.get("critical") and not g.get("passed")]
    noncritical_failed = [g for g in gates if not g.get("critical") and not g.get("passed")]

    # Freshness: gates file itself must be < 36h old (cron runs every 6h).
    fresh = True
    age_h = None
    try:
        t = datetime.strptime(generated, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        age_h = (datetime.now(timezone.utc) - t).total_seconds() / 3600.0
        fresh = age_h <= 36.0
    except ValueError:
        fresh = False

    print(f"rebuild gates: {len(gates)} total, {len(critical_failed)} critical FAILED, "
          f"{len(noncritical_failed)} non-critical failed, age={age_h and round(age_h,1)}h")
    for g in critical_failed:
        print(f"  CRITICAL FAIL: {g['name']} — {g['detail']}")
    for g in noncritical_failed:
        print(f"  warn (non-critical): {g['name']} — {g['detail']}")
    if critical_failed or not fresh:
        print("GATE-REBUILD: FAIL — do not rebuild; flag data for manual review")
        return 4
    print("GATE-REBUILD: PASS — freshness + provenance gates satisfied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
