"""Fail-closed provenance and freshness gates for official NBA datasets."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any


class ProvenanceError(ValueError):
    """Raised when a dataset fails freshness, completeness, or cross-check gates."""


def _is_https_url(value: Any) -> bool:
    return isinstance(value, str) and value.startswith("https://") and len(value) > 10


def _parse_iso_utc(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ProvenanceError(f"Timestamp missing timezone: {ts!r}")
    return dt.astimezone(timezone.utc)


def load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ProvenanceError(f"Missing required data file: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ProvenanceError(f"Invalid JSON in {path}: {exc}") from exc


def check_freshness(payload: dict[str, Any], max_age_hours: float | None, now_utc: datetime | None = None, label: str = "") -> None:
    ts = payload.get("retrieved_at_utc")
    if not isinstance(ts, str):
        raise ProvenanceError(f"{label}: missing retrieved_at_utc")
    dt = _parse_iso_utc(ts)
    if max_age_hours is not None:
        ref = now_utc or datetime.now(timezone.utc)
        age_hours = (ref - dt).total_seconds() / 3600.0
        if age_hours > max_age_hours:
            raise ProvenanceError(f"{label}: stale snapshot ({age_hours:.1f}h > {max_age_hours}h limit)")
        if age_hours < -0.5:
            raise ProvenanceError(f"{label}: retrieved_at_utc is in the future ({dt.isoformat()})")


def verify_game_results(results_payload: dict[str, Any]) -> dict[str, Any]:
    """Verify official game results: one row per game, quarter sums match finals, no premature settlement."""
    if not _is_https_url(results_payload.get("retrieved_at_utc", "")) and not results_payload.get("retrieved_at_utc"):
        raise ProvenanceError("game_results: missing retrieved_at_utc")
    games = results_payload.get("games", [])
    seen: set[str] = set()
    finals = 0
    unsettled = 0
    for g in games:
        gid = g.get("game_id")
        if not gid or gid in seen:
            raise ProvenanceError(f"game_results: missing or duplicate game_id {gid!r}")
        seen.add(gid)
        if not _is_https_url(g.get("source_url")):
            raise ProvenanceError(f"game_results[{gid}]: missing HTTPS source_url")
        if g.get("verified_final"):
            if g.get("status") != "FINAL":
                raise ProvenanceError(f"game_results[{gid}]: verified_final=true requires status=='FINAL'")
            qa = g.get("quarters_away") or []
            qh = g.get("quarters_home") or []
            if len(qa) < 4 or len(qh) != len(qa):
                raise ProvenanceError(f"game_results[{gid}]: invalid quarter arrays")
            if sum(qa) != g.get("final_away") or sum(qh) != g.get("final_home"):
                raise ProvenanceError(
                    f"game_results[{gid}]: quarter sum mismatch "
                    f"(away {sum(qa)}!={g.get('final_away')}, home {sum(qh)}!={g.get('final_home')})"
                )
            finals += 1
        else:
            if g.get("final_away") is not None or g.get("final_home") is not None:
                raise ProvenanceError(f"game_results[{gid}]: unsettled game must keep final_* null")
            unsettled += 1
    return {"total_rows": len(games), "verified_finals": finals, "unsettled_rows": unsettled}


def verify_all_datasets(
    data_dir: Path,
    *,
    max_age_hours: float | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Run full cross-table provenance, completeness, and consistency verification."""
    standings = load_json(data_dir / "standings_2026-12-16.json")
    trad = load_json(data_dir / "team_stats_traditional_2026-12-16.json")
    opp = load_json(data_dir / "team_stats_opponent_2026-12-16.json")
    adv = load_json(data_dir / "team_stats_advanced_2026-12-16.json")
    arenas = load_json(data_dir / "arenas.json")
    schedule = load_json(data_dir / "schedule_rolling_slate.json")
    results = load_json(data_dir / "game_results.json")
    player_logs = load_json(data_dir / "player_game_logs.json")

    for label, payload in [
        ("standings", standings),
        ("traditional", trad),
        ("opponent", opp),
        ("advanced", adv),
        ("arenas", arenas),
        ("schedule", schedule),
        ("game_results", results),
        ("player_logs", player_logs),
    ]:
        check_freshness(payload, max_age_hours=max_age_hours, now_utc=now_utc, label=label)

    for label, payload in [
        ("standings", standings),
        ("traditional", trad),
        ("opponent", opp),
        ("advanced", adv),
        ("schedule", schedule),
    ]:
        if not _is_https_url(payload.get("source_url")):
            raise ProvenanceError(f"{label}: missing HTTPS source_url")

    def _index_30(label: str, rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        if len(rows) != 30:
            raise ProvenanceError(f"{label}: expected 30 teams, found {len(rows)}")
        idx: dict[str, dict[str, Any]] = {}
        for r in rows:
            ab = r.get("abbr")
            if not ab or ab in idx:
                raise ProvenanceError(f"{label}: duplicate or missing team abbr {ab!r}")
            idx[ab] = r
        return idx

    st_map = _index_30("standings", standings["teams"])
    tr_map = _index_30("traditional", trad["teams"])
    op_map = _index_30("opponent", opp["teams"])
    ad_map = _index_30("advanced", adv["teams"])
    ar_map = _index_30("arenas", arenas["arenas"])

    if not (set(st_map) == set(tr_map) == set(op_map) == set(ad_map) == set(ar_map)):
        raise ProvenanceError("Team abbreviation sets do not match across all 5 core tables")

    # Line-by-line mathematical cross-checks across all 30 teams
    for ab in sorted(st_map):
        st, tr, op, ad, ar = st_map[ab], tr_map[ab], op_map[ab], ad_map[ab], ar_map[ab]
        gp = st["w"] + st["l"]
        if not (gp == tr["gp"] == op["gp"] == ad["gp"]):
            raise ProvenanceError(f"{ab}: GP mismatch st={gp} tr={tr['gp']} op={op['gp']} ad={ad['gp']}")
        if st["home_w"] + st["road_w"] + st.get("neutral_w", 0) != st["w"]:
            raise ProvenanceError(f"{ab}: W split mismatch")
        if st["home_l"] + st["road_l"] + st.get("neutral_l", 0) != st["l"]:
            raise ProvenanceError(f"{ab}: L split mismatch")
        if abs((tr["pts"] - op["opp_pts"]) - tr["plus_minus"]) > 0.25:
            raise ProvenanceError(f"{ab}: pts-opp_pts ({tr['pts']-op['opp_pts']:.2f}) != plus_minus ({tr['plus_minus']})")
        if abs((ad["off_rtg"] - ad["def_rtg"]) - ad["net_rtg"]) > 0.25:
            raise ProvenanceError(f"{ab}: off_rtg-def_rtg ({ad['off_rtg']-ad['def_rtg']:.2f}) != net_rtg ({ad['net_rtg']})")
        if not (-90 <= ar["lat"] <= 90 and -180 <= ar["lon"] <= 180):
            raise ProvenanceError(f"{ab}: invalid arena coords ({ar['lat']}, {ar['lon']})")
        if not _is_https_url(ar.get("source_url")):
            raise ProvenanceError(f"{ab}: arena missing HTTPS source_url")

    # Schedule uniqueness and valid teams
    seen_gids: set[str] = set()
    for g in schedule["games"]:
        gid = g["game_id"]
        if gid in seen_gids:
            raise ProvenanceError(f"schedule: duplicate game_id {gid}")
        seen_gids.add(gid)
        if g["away"] not in st_map or g["home"] not in st_map:
            raise ProvenanceError(f"schedule[{gid}]: unknown team")
        if not _is_https_url(g.get("source_url")):
            raise ProvenanceError(f"schedule[{gid}]: missing HTTPS source_url")

    # Check player box score totals for SAS@CLE 0022600366
    sas_pts = sum(r["pts"] for r in player_logs["game_logs"] if r["game_id"] == "0022600366" and r["team"] == "SAS")
    cle_pts = sum(r["pts"] for r in player_logs["game_logs"] if r["game_id"] == "0022600366" and r["team"] == "CLE")
    if sas_pts != 117 or cle_pts != 113:
        raise ProvenanceError(f"player_logs SAS@CLE sum mismatch: SAS={sas_pts} (exp 117), CLE={cle_pts} (exp 113)")

    # Check game results integrity
    res_summary = verify_game_results(results)

    # Injury report snapshots
    inj_dir = data_dir / "injury_reports"
    inj_files = sorted(p for p in inj_dir.glob("Injury-Report_*.json"))
    if not inj_files:
        raise ProvenanceError("injury_reports: no archived snapshot files found")
    for p in inj_files:
        snap = load_json(p)
        check_freshness(snap, max_age_hours=max_age_hours, now_utc=now_utc, label=p.name)
        if not _is_https_url(snap.get("source_url")):
            raise ProvenanceError(f"{p.name}: missing HTTPS source_url")

    # Neutral site balance check & league W/L check
    total_w = sum(s["w"] for s in st_map.values())
    total_l = sum(s["l"] for s in st_map.values())
    if total_w != total_l:
        raise ProvenanceError(f"League standings W/L imbalance: W={total_w} vs L={total_l}")

    return {
        "status": "PASS",
        "teams_verified": 30,
        "total_team_games": total_w,
        "schedule_games": len(schedule["games"]),
        "injury_snapshots": len(inj_files),
        "results": res_summary,
        "sas_cle_boxscore_verified": {"SAS": sas_pts, "CLE": cle_pts},
        "retrieved_at_utc": standings["retrieved_at_utc"],
        "freshness_gate_hours": max_age_hours,
    }
