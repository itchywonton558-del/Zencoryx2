"""Diff consecutive timestamped official NBA injury reports."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any


def normalize_name(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower())


def diff_injury_reports(prev_report: dict[str, Any], curr_report: dict[str, Any]) -> dict[str, Any]:
    """Compare two injury report snapshots and separate real status changes from typos."""
    prev_map = {(e["team"], e["player"]): e for e in prev_report["entries"]}
    curr_map = {(e["team"], e["player"]): e for e in curr_report["entries"]}

    status_changes = []
    reason_changes = []
    added_raw = []
    removed_raw = []

    for key, curr in curr_map.items():
        if key not in prev_map:
            added_raw.append(curr)
        else:
            prev = prev_map[key]
            if prev["status"] != curr["status"]:
                status_changes.append(
                    {
                        "team": curr["team"],
                        "matchup": curr["matchup"],
                        "player": curr["player"],
                        "prev_status": prev["status"],
                        "curr_status": curr["status"],
                        "reason": curr["reason"],
                    }
                )
            elif prev["reason"] != curr["reason"]:
                reason_changes.append(
                    {
                        "team": curr["team"],
                        "matchup": curr["matchup"],
                        "player": curr["player"],
                        "status": curr["status"],
                        "prev_reason": prev["reason"],
                        "curr_reason": curr["reason"],
                    }
                )

    for key, prev in prev_map.items():
        if key not in curr_map:
            removed_raw.append(prev)

    # Pair near-identical added/removed entries on the same team (e.g., PDF OCR typo)
    spelling_diffs = []
    matched_add = set()
    matched_rem = set()
    for i, a in enumerate(added_raw):
        for j, r in enumerate(removed_raw):
            if j in matched_rem or a["team"] != r["team"] or a["status"] != r["status"]:
                continue
            sim = SequenceMatcher(None, normalize_name(a["player"]), normalize_name(r["player"])).ratio()
            if sim >= 0.85:
                spelling_diffs.append(
                    {
                        "team": a["team"],
                        "matchup": a["matchup"],
                        "prev_player": r["player"],
                        "curr_player": a["player"],
                        "status": a["status"],
                        "reason": a["reason"],
                        "similarity": round(sim, 3),
                    }
                )
                matched_add.add(i)
                matched_rem.add(j)
                break

    added = [a for i, a in enumerate(added_raw) if i not in matched_add]
    removed = [r for j, r in enumerate(removed_raw) if j not in matched_rem]

    prev_nys = {n["team"] for n in prev_report["not_yet_submitted"]}
    curr_nys = {n["team"] for n in curr_report["not_yet_submitted"]}

    return {
        "prev_revision_et": prev_report["metadata"]["revision_et"],
        "curr_revision_et": curr_report["metadata"]["revision_et"],
        "prev_pdf_url": prev_report["metadata"]["pdf_url"],
        "curr_pdf_url": curr_report["metadata"]["pdf_url"],
        "status_changes": status_changes,
        "reason_changes": reason_changes,
        "added": added,
        "removed": removed,
        "spelling_diffs": spelling_diffs,
        "newly_submitted_teams": sorted(prev_nys - curr_nys),
        "total_substantive_changes": len(status_changes) + len(reason_changes) + len(added) + len(removed),
    }
