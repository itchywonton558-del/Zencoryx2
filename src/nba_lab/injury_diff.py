"""Archive hashing and consecutive-revision diffing for official NBA injury report PDFs."""
from __future__ import annotations

import difflib
import hashlib
import json
from pathlib import Path
from typing import Any


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _entry_key(entry: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        entry.get("date", ""),
        entry.get("matchup", ""),
        entry.get("team", ""),
        entry.get("player") or "__TEAM_SUBMISSION__",
    )


def diff_snapshots(prev_snap: dict[str, Any], curr_snap: dict[str, Any]) -> dict[str, Any]:
    """Diff two consecutive official injury snapshots for status, reason, addition, removal, or spelling fixes."""
    prev_map = {_entry_key(e): e for e in prev_snap.get("entries", [])}
    curr_map = {_entry_key(e): e for e in curr_snap.get("entries", [])}

    status_changes: list[dict[str, Any]] = []
    reason_changes: list[dict[str, Any]] = []
    added_raw: list[dict[str, Any]] = []
    removed_raw: list[dict[str, Any]] = []

    for key in sorted(set(prev_map) | set(curr_map)):
        if key in prev_map and key not in curr_map:
            removed_raw.append(prev_map[key])
        elif key in curr_map and key not in prev_map:
            added_raw.append(curr_map[key])
        else:
            p, c = prev_map[key], curr_map[key]
            if p.get("status") != c.get("status"):
                status_changes.append(
                    {
                        "date": c["date"],
                        "matchup": c["matchup"],
                        "team": c["team"],
                        "player": c["player"],
                        "from_status": p.get("status"),
                        "to_status": c.get("status"),
                        "reason": c.get("reason"),
                    }
                )
            elif p.get("reason") != c.get("reason"):
                reason_changes.append(
                    {
                        "date": c["date"],
                        "matchup": c["matchup"],
                        "team": c["team"],
                        "player": c["player"],
                        "status": c.get("status"),
                        "from_reason": p.get("reason"),
                        "to_reason": c.get("reason"),
                    }
                )

    # Detect likely spelling corrections (same date, matchup, team, status, high name similarity)
    name_corrections: list[dict[str, Any]] = []
    matched_added_idx: set[int] = set()
    matched_removed_idx: set[int] = set()
    for ri, rem in enumerate(removed_raw):
        rn = rem.get("player") or ""
        if not rn:
            continue
        for ai, add in enumerate(added_raw):
            if ai in matched_added_idx:
                continue
            an = add.get("player") or ""
            if (
                an
                and rem.get("date") == add.get("date")
                and rem.get("matchup") == add.get("matchup")
                and rem.get("team") == add.get("team")
                and rem.get("status") == add.get("status")
            ):
                sim = difflib.SequenceMatcher(None, rn.lower(), an.lower()).ratio()
                if sim >= 0.80:
                    matched_removed_idx.add(ri)
                    matched_added_idx.add(ai)
                    name_corrections.append(
                        {
                            "date": add["date"],
                            "matchup": add["matchup"],
                            "team": add["team"],
                            "from_player": rn,
                            "to_player": an,
                            "status": add["status"],
                            "reason": add.get("reason"),
                            "similarity": round(sim, 3),
                            "kind": "NAME_SPELLING_CORRECTION",
                        }
                    )
                    break

    truly_added = [a for i, a in enumerate(added_raw) if i not in matched_added_idx]
    truly_removed = [r for i, r in enumerate(removed_raw) if i not in matched_removed_idx]

    return {
        "from_revision_et": prev_snap.get("report_revision_et"),
        "to_revision_et": curr_snap.get("report_revision_et"),
        "from_source_url": prev_snap.get("source_url"),
        "to_source_url": curr_snap.get("source_url"),
        "participation_status_changes": status_changes,
        "reason_text_changes": reason_changes,
        "name_corrections": name_corrections,
        "added_entries": truly_added,
        "removed_entries": truly_removed,
        "total_status_changes": len(status_changes),
    }


def build_injury_diff_artifact(injury_dir: Path) -> dict[str, Any]:
    """Load all archived snapshots, hash each file, and compute consecutive diffs."""
    files = sorted(injury_dir.glob("Injury-Report_*.json"))
    snapshots: list[tuple[Path, dict[str, Any]]] = []
    for f in files:
        snapshots.append((f, json.loads(f.read_text(encoding="utf-8"))))
    snapshots.sort(key=lambda pair: pair[1].get("report_revision_et", ""))

    archive_meta = [
        {
            "filename": f.name,
            "sha256": _sha256_file(f),
            "report_revision_et": s.get("report_revision_et"),
            "retrieved_at_utc": s.get("retrieved_at_utc"),
            "source_url": s.get("source_url"),
            "row_count": len(s.get("entries", [])),
        }
        for f, s in snapshots
    ]

    diffs = [diff_snapshots(snapshots[i][1], snapshots[i + 1][1]) for i in range(len(snapshots) - 1)]
    latest_snap = snapshots[-1][1] if snapshots else {}
    return {
        "latest_revision_et": latest_snap.get("report_revision_et"),
        "latest_retrieved_at_utc": latest_snap.get("retrieved_at_utc"),
        "latest_source_url": latest_snap.get("source_url"),
        "index_page_url": latest_snap.get("index_page_url"),
        "snapshot_count": len(snapshots),
        "archive": archive_meta,
        "consecutive_diffs": diffs,
        "unsubmitted_teams_latest": [
            {"date": e["date"], "matchup": e["matchup"], "team": e["team"]}
            for e in latest_snap.get("entries", [])
            if e.get("status") == "NOT YET SUBMITTED"
        ],
    }
