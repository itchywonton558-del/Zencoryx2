#!/usr/bin/env python3
"""Structural/provenance gate for official NCAA player box-score rows."""
from __future__ import annotations
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

COMPETITIONS = {"NCAA_MBB_D1", "NCAA_WBB_D1", "NCAA_FBS"}
REQUIRED = {"competition", "season", "game_id", "game_date", "team_id", "opponent_id", "player_id", "source_url", "retrieved_at_utc", "statistics"}
HASH = re.compile(r"^[a-f0-9]{64}$")


def validate(rows):
    if not isinstance(rows, list) or not rows:
        return ["root: empty or non-array; no game-log evidence available"]
    errors, seen = [], set()
    allowed = REQUIRED | {"player_name_as_published", "source_record_sha256"}
    for i, r in enumerate(rows):
        p = f"row[{i}]"
        if not isinstance(r, dict):
            errors.append(f"{p}: expected object"); continue
        for k in r.keys() - allowed: errors.append(f"{p}.{k}: unknown field")
        for k in REQUIRED - r.keys(): errors.append(f"{p}.{k}: required field missing")
        if r.get("competition") not in COMPETITIONS: errors.append(f"{p}.competition: unsupported")
        if not isinstance(r.get("season"), str) or not re.fullmatch(r"\d{4}-\d{2}", r["season"]): errors.append(f"{p}.season: expected YYYY-YY")
        for k in ("game_id", "team_id", "opponent_id", "player_id"):
            if not isinstance(r.get(k), str) or not r[k].strip(): errors.append(f"{p}.{k}: stable non-empty ID required")
        if r.get("team_id") == r.get("opponent_id"): errors.append(f"{p}: team and opponent must differ")
        try: game_date = date.fromisoformat(r.get("game_date", ""))
        except (ValueError, TypeError): game_date = None; errors.append(f"{p}.game_date: invalid ISO date")
        url = urlparse(r.get("source_url", ""))
        if url.scheme != "https" or not url.netloc: errors.append(f"{p}.source_url: absolute HTTPS required")
        try:
            retrieved = datetime.fromisoformat(r.get("retrieved_at_utc", "").replace("Z", "+00:00"))
            if retrieved.tzinfo is None: raise ValueError
            if game_date and retrieved.date() < game_date: errors.append(f"{p}: retrieval predates game date")
        except (ValueError, TypeError, AttributeError): errors.append(f"{p}.retrieved_at_utc: ISO timestamp with timezone required")
        stats = r.get("statistics")
        if not isinstance(stats, dict) or not stats: errors.append(f"{p}.statistics: at least one explicitly sourced stat required")
        elif any(isinstance(v, bool) or (v is not None and not isinstance(v, (str, int, float))) for v in stats.values()): errors.append(f"{p}.statistics: values must be numbers, strings, or null; never infer zero")
        sha = r.get("source_record_sha256")
        if sha is not None and (not isinstance(sha, str) or not HASH.fullmatch(sha)): errors.append(f"{p}.source_record_sha256: invalid SHA-256")
        key = (r.get("competition"), r.get("game_id"), r.get("player_id"))
        if key in seen: errors.append(f"{p}: duplicate competition/game/player row")
        seen.add(key)
    return errors


def main(argv):
    if len(argv) != 2:
        print("usage: python3 ncaa/validate_game_logs.py ROWS.json", file=sys.stderr); return 2
    try: rows = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"cannot read JSON: {e}", file=sys.stderr); return 2
    errors = validate(rows)
    if errors:
        print("REJECTED — no modeling permitted")
        for e in errors: print("- " + e)
        return 1
    print(f"STRUCTURE PASS — {len(rows)} rows; source truth and completeness still need independent verification")
    return 0

if __name__ == "__main__": raise SystemExit(main(sys.argv))
