#!/usr/bin/env python3
"""Settle sealed PRE_TIP_COMMIT entries strictly from VERIFIED_FINAL official game results."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ledger  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def settle_pending(
    finals_path: Path = DATA / "finals.json",
    ledger_path: Path = ledger.LEDGER_PATH,
    roots_path: Path = ledger.ROOTS_PATH,
) -> dict[str, Any]:
    finals_doc = json.loads(finals_path.read_text(encoding="utf-8"))
    verified_finals = {
        g["nba_game_id"]: g
        for g in finals_doc.get("games", [])
        if g.get("status") == "VERIFIED_FINAL"
        and g.get("home_score") is not None
        and g.get("away_score") is not None
    }
    entries = ledger.read_entries(ledger_path)
    already_settled = {
        e["nba_game_id"] for e in entries if e.get("event_type") == "SETTLEMENT"
    }
    newly_settled = 0
    for e in entries:
        if e.get("event_type") != "PRE_TIP_COMMIT":
            continue
        gid = e["nba_game_id"]
        if gid in already_settled or gid not in verified_finals:
            continue
        f = verified_finals[gid]
        home_won = f["home_score"] > f["away_score"]
        total_pts = f["home_score"] + f["away_score"]
        p_home = e["secondary_blended_prob_home"]
        y = 1.0 if home_won else 0.0
        brier = (p_home - y) ** 2
        ledger.append_entry(
            {
                "event_type": "SETTLEMENT",
                "surface": e.get("surface", "projection"),
                "nba_game_id": gid,
                "date": f["date"],
                "matchup": e["matchup"],
                "commits_entry_hash": e["entry_hash"],
                "home_score": f["home_score"],
                "away_score": f["away_score"],
                "home_q": f["home_q"],
                "away_q": f["away_q"],
                "home_won": home_won,
                "actual_total": total_pts,
                "brier_score": round(brier, 4),
                "source_url": f["source_url"],
            },
            path=ledger_path,
        )
        already_settled.add(gid)
        newly_settled += 1

    roots = ledger.write_roots(path=ledger_path, roots_path=roots_path)
    return {"newly_settled": newly_settled, "verified_finals_available": len(verified_finals), "roots": roots}


if __name__ == "__main__":
    res = settle_pending()
    print(f"Settled {res['newly_settled']} new entries (available verified finals: {res['verified_finals_available']}). Chain valid={res['roots']['valid']}")
