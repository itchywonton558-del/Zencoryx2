"""NBA injury report PDF markdown parser, consecutive diff engine, and provenance validator."""
from __future__ import annotations

import difflib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

TEAM_NAME_TO_ABBR = {
    "Atlanta Hawks": "ATL",
    "Boston Celtics": "BOS",
    "Brooklyn Nets": "BKN",
    "Charlotte Hornets": "CHA",
    "Chicago Bulls": "CHI",
    "Cleveland Cavaliers": "CLE",
    "Dallas Mavericks": "DAL",
    "Denver Nuggets": "DEN",
    "Detroit Pistons": "DET",
    "Golden State Warriors": "GSW",
    "Houston Rockets": "HOU",
    "Indiana Pacers": "IND",
    "LA Clippers": "LAC",
    "Los Angeles Lakers": "LAL",
    "Memphis Grizzlies": "MEM",
    "Miami Heat": "MIA",
    "Milwaukee Bucks": "MIL",
    "Minnesota Timberwolves": "MIN",
    "New Orleans Pelicans": "NOP",
    "New York Knicks": "NYK",
    "Oklahoma City Thunder": "OKC",
    "Orlando Magic": "ORL",
    "Philadelphia 76ers": "PHI",
    "Phoenix Suns": "PHX",
    "Portland Trail Blazers": "POR",
    "Sacramento Kings": "SAC",
    "San Antonio Spurs": "SAS",
    "Toronto Raptors": "TOR",
    "Utah Jazz": "UTA",
    "Washington Wizards": "WAS",
}


def parse_injury_markdown_rows(markdown_text: str) -> list[dict[str, str | None]]:
    """Parse official NBA injury PDF markdown table rows, merging page-break continuation lines.

    Example split caused by PDF page breaks:
      | ... | Murray-Boyles, Collin | Questionable | Injury/Illness - Left Shin / Tibia |
      |     |                       |              | Contusion |
    """
    entries: list[dict[str, str | None]] = []
    cur_date: str | None = None
    cur_time: str | None = None
    cur_matchup: str | None = None
    cur_team: str | None = None

    for raw_line in markdown_text.splitlines():
        line = raw_line.strip()
        if not line.startswith("|") or set(line.replace("|", "").replace("-", "").replace(":", "").strip()) == set():
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if not cells or cells[0].lower() == "game date":
            continue

        # Normalize rows where leading empty cells were stripped across PDF page breaks
        if len(cells) < 7:
            non_empty = [c for c in cells if c]
            # Single-word continuation row (e.g., "Contusion", "Fracture", "Arthroscopy")
            if len(non_empty) == 1 and entries and not entries[-1]["status"] == "NOT YET SUBMITTED":
                if non_empty[0] not in ("NOT YET SUBMITTED",):
                    entries[-1]["reason"] = f"{entries[-1]['reason'] or ''} {non_empty[0]}".strip()
                    continue
            # Pad left up to 7 columns when game_date/time/matchup/team omitted on break
            cells = ([""] * (7 - len(cells))) + cells

        g_date, g_time, matchup, team, player, status, reason = cells[:7]
        if g_date:
            cur_date = g_date
        if g_time:
            cur_time = g_time
        if matchup and "@" in matchup:
            cur_matchup = matchup
        if team:
            cur_team = TEAM_NAME_TO_ABBR.get(team, team)

        # Continuation line where player & status are blank and only reason continues
        if not player and not status and reason and reason != "NOT YET SUBMITTED" and entries:
            entries[-1]["reason"] = f"{entries[-1]['reason'] or ''} {reason}".strip()
            continue

        if reason == "NOT YET SUBMITTED":
            entries.append(
                {
                    "game_date": cur_date,
                    "game_time_et": cur_time,
                    "matchup": cur_matchup,
                    "team": cur_team,
                    "player": None,
                    "status": "NOT YET SUBMITTED",
                    "reason": "Team submission pending",
                }
            )
            continue

        if player or status:
            entries.append(
                {
                    "game_date": cur_date,
                    "game_time_et": cur_time,
                    "matchup": cur_matchup,
                    "team": cur_team,
                    "player": player or None,
                    "status": status or None,
                    "reason": reason or None,
                }
            )
    return entries


def diff_injury_snapshots(
    prev_snapshot: dict[str, Any],
    curr_snapshot: dict[str, Any],
    fuzzy_threshold: float = 0.88,
) -> dict[str, Any]:
    """Diff two parsed injury snapshots and detect status changes + fuzzy spelling drift."""
    def _index(snap: dict[str, Any]) -> dict[tuple[str, str, str, str], dict[str, Any]]:
        out: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        for row in snap.get("entries", []):
            if not row.get("player"):
                continue
            key = (row.get("game_date", ""), row.get("matchup", ""), row.get("team", ""), row["player"])
            out[key] = row
        return out

    prev_idx = _index(prev_snapshot)
    curr_idx = _index(curr_snapshot)

    # Restrict comparison to overlapping (game_date, matchup, team) scope if previous is partial
    prev_teams = {(k[0], k[1], k[2]) for k in prev_idx}
    status_changes: list[dict[str, Any]] = []
    removed_raw: list[tuple[tuple[str, str, str, str], dict[str, Any]]] = []
    added_raw: list[tuple[tuple[str, str, str, str], dict[str, Any]]] = []

    for key, prev_row in sorted(prev_idx.items()):
        if key in curr_idx:
            curr_row = curr_idx[key]
            if prev_row.get("status") != curr_row.get("status"):
                status_changes.append(
                    {
                        "game_date": key[0],
                        "matchup": key[1],
                        "team": key[2],
                        "player": key[3],
                        "from_status": prev_row.get("status"),
                        "to_status": curr_row.get("status"),
                        "reason": curr_row.get("reason"),
                    }
                )
        else:
            removed_raw.append((key, prev_row))

    for key, curr_row in sorted(curr_idx.items()):
        if (key[0], key[1], key[2]) not in prev_teams:
            continue
        if key not in prev_idx:
            added_raw.append((key, curr_row))

    # Pair fuzzy spelling drifts (e.g., Champagnie vs Champagne) instead of reporting ghost add/remove
    spelling_anomalies: list[dict[str, Any]] = []
    matched_added: set[int] = set()
    truly_removed: list[dict[str, Any]] = []

    for r_key, r_row in removed_raw:
        best_i = None
        best_ratio = 0.0
        for i, (a_key, _a_row) in enumerate(added_raw):
            if i in matched_added or a_key[:3] != r_key[:3]:
                continue
            ratio = difflib.SequenceMatcher(None, r_key[3].lower(), a_key[3].lower()).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_i = i
        if best_i is not None and best_ratio >= fuzzy_threshold:
            matched_added.add(best_i)
            a_key, a_row = added_raw[best_i]
            spelling_anomalies.append(
                {
                    "matchup": r_key[1],
                    "team": r_key[2],
                    "prev_name": r_key[3],
                    "curr_name": a_key[3],
                    "similarity": round(best_ratio, 3),
                    "prev_status": r_row.get("status"),
                    "curr_status": a_row.get("status"),
                    "note": "Possible official PDF spelling drift; verify against NBA player_id.",
                }
            )
        else:
            truly_removed.append({"matchup": r_key[1], "team": r_key[2], "player": r_key[3], "status": r_row.get("status")})

    truly_added = [
        {"matchup": a_key[1], "team": a_key[2], "player": a_key[3], "status": a_row.get("status")}
        for i, (a_key, a_row) in enumerate(added_raw)
        if i not in matched_added
    ]

    return {
        "prev_revision_et": prev_snapshot.get("revision_time_et"),
        "curr_revision_et": curr_snapshot.get("revision_time_et"),
        "prev_source_url": prev_snapshot.get("source_url"),
        "curr_source_url": curr_snapshot.get("source_url"),
        "compared_team_slots": len(prev_teams),
        "status_changes": status_changes,
        "spelling_anomalies": spelling_anomalies,
        "added_players": truly_added,
        "removed_players": truly_removed,
    }


def check_freshness(sources_doc: dict[str, Any], now_utc: datetime | None = None) -> list[dict[str, Any]]:
    """Evaluate freshness SLA and provenance flags for every registered source."""
    now = now_utc or datetime.now(timezone.utc)
    results: list[dict[str, Any]] = []
    for src in sources_doc.get("sources", []):
        ts_str = src.get("retrieved_at_utc")
        sla = src.get("freshness_sla_minutes")
        if not ts_str:
            results.append({"id": src["id"], "status": src.get("status", "missing"), "fresh": False, "age_minutes": None})
            continue
        dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        age_min = round((now - dt).total_seconds() / 60.0, 1)
        is_fresh = True if sla is None else age_min <= sla
        results.append(
            {
                "id": src["id"],
                "status": src.get("status"),
                "fresh": is_fresh,
                "age_minutes": age_min,
                "sla_minutes": sla,
            }
        )
    return results


def load_json(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))
