"""End-to-end provenance-gated rebuild pipeline for NBA Decision Lab."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

from nba_lab.features import compute_game_fatigue, compute_team_luck_table
from nba_lab.injury_diff import build_injury_diff_artifact
from nba_lab.kalshi_client import FEE_SCHEDULE_URL, fee_table_21_rows
from nba_lab.ledger import append_sealed_record, read_jsonl, settle_from_official_finals, verify_chain
from nba_lab.models import (
    combine_estimators,
    compute_league_baselines,
    estimator_a_possessions_ppp,
    estimator_b_eb_boxscore,
    market_anchor_status,
    measure_pinned_hca,
    price_parlay_rho_vs_naive,
    redistribute_minutes,
)
from nba_lab.provenance import load_json, verify_all_datasets


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _team_rotation_availability(entries: list[dict[str, Any]], team: str) -> dict[str, Any]:
    team_rows = [e for e in entries if e["team"] == team and e["date"] == "2026-12-16"]
    if any(e["status"] == "NOT YET SUBMITTED" for e in team_rows):
        return {"status": "NOT_SUBMITTED", "out_count": None, "questionable_count": None, "doubtful_count": None, "key_flags": ["NOT YET SUBMITTED (B2B)"]}
    out = [e["player"] for e in team_rows if e["status"] == "Out" and "G League" not in (e.get("reason") or "")]
    doubt = [e["player"] for e in team_rows if e["status"] == "Doubtful"]
    quest = [e["player"] for e in team_rows if e["status"] == "Questionable"]
    prob = [e["player"] for e in team_rows if e["status"] == "Probable"]
    label = "FULL_LISTED" if not (out or doubt or quest) else f"{len(out)} Out / {len(doubt)} D / {len(quest)} Q"
    return {
        "status": label,
        "out_count": len(out),
        "doubtful_count": len(doubt),
        "questionable_count": len(quest),
        "probable_count": len(prob),
        "key_flags": (out[:3] + [f"{p} (Q)" for p in quest[:2]]),
    }


def build_all(root_dir: Path, *, max_age_hours: float | None = None, seal_timestamp_utc: str = "2026-12-16T06:55:00Z") -> dict[str, Any]:
    data_dir = root_dir / "data"
    # 1. Fail-closed provenance gate BEFORE touching any output file!
    prov = verify_all_datasets(data_dir, max_age_hours=max_age_hours)

    standings = load_json(data_dir / "standings_2026-12-16.json")
    trad = load_json(data_dir / "team_stats_traditional_2026-12-16.json")
    opp = load_json(data_dir / "team_stats_opponent_2026-12-16.json")
    adv = load_json(data_dir / "team_stats_advanced_2026-12-16.json")
    arenas = load_json(data_dir / "arenas.json")
    schedule = load_json(data_dir / "schedule_rolling_slate.json")
    results = load_json(data_dir / "game_results.json")
    player_logs = load_json(data_dir / "player_game_logs.json")

    tr_map = {t["abbr"]: t for t in trad["teams"]}
    op_map = {t["abbr"]: t for t in opp["teams"]}
    ad_map = {t["abbr"]: t for t in adv["teams"]}
    ar_map = {a["abbr"]: a for a in arenas["arenas"]}

    # 2. Injury report archive + consecutive diff artifact
    injury_dir = data_dir / "injury_reports"
    diff_artifact = build_injury_diff_artifact(injury_dir)
    (injury_dir / "diff_latest.json").write_text(json.dumps(diff_artifact, indent=2) + "\n", encoding="utf-8")
    latest_inj = load_json(injury_dir / diff_artifact["archive"][-1]["filename"])

    # 3. League baselines, pinned HCA, luck z-score table
    baselines = compute_league_baselines(trad["teams"], opp["teams"], adv["teams"])
    hca = measure_pinned_hca(standings["teams"])
    luck_table = compute_team_luck_table(standings["teams"], trad["teams"], opp["teams"], z_band=1.65)
    luck_map = {r["abbr"]: r for r in luck_table}

    # 4. Generate independent projections for Dec 16–19 rolling slate (projection surface ONLY)
    upcoming_games = [g for g in schedule["games"] if g["status"] == "SCHEDULED"]
    projections: list[dict[str, Any]] = []
    for g in upcoming_games:
        home, away = g["home"], g["away"]
        est_a = estimator_a_possessions_ppp(
            ad_map[home], ad_map[away], baselines["league_pace"], baselines["league_ortg"], hca["pinned_hca_pts"]
        )
        est_b = estimator_b_eb_boxscore(
            tr_map[home], op_map[home], tr_map[away], op_map[away], baselines["league_pts_per_game"], hca["pinned_hca_pts"]
        )
        combined = combine_estimators(est_a, est_b)
        fatigue = compute_game_fatigue(schedule["games"], ar_map, g)
        rot_away = _team_rotation_availability(latest_inj["entries"], away)
        rot_home = _team_rotation_availability(latest_inj["entries"], home)
        luck_flags = [
            f"{ab} (z={luck_map[ab]['luck_z']:+.2f})"
            for ab in (away, home)
            if luck_map[ab]["outside_noise_band"]
        ]
        projections.append(
            {
                "game_id": g["game_id"],
                "date": g["date"],
                "tip_et": g["tip_et"],
                "tip_utc": g.get("tip_utc"),
                "matchup": f"{away}@{home}",
                "away": away,
                "home": home,
                "arena": ar_map[home]["arena"],
                "arena_flag": ar_map[home]["flag"],
                "surface": "projection",
                "bet_eligible": False,
                "bet_block_reason": "Awaiting closing market lines, OOS log-loss anchor & submitted injury reports"
                if not luck_flags
                else f"Luck gate blocked: {', '.join(luck_flags)}",
                "headline_disagreement": combined["headline_disagreement"],
                "blend": combined["blend"],
                "estimator_a": combined["estimator_a"],
                "estimator_b": combined["estimator_b"],
                "market_anchor": market_anchor_status(combined["blend"]["home_win_prob"]),
                "fatigue": fatigue,
                "rotation_availability": {"away": rot_away, "home": rot_home},
                "luck_away": luck_map[away],
                "luck_home": luck_map[home],
                "luck_flags": luck_flags,
                "source_url": g["source_url"],
            }
        )

    # 5. Real box-score minutes redistribution demo using verified Dec 15 SAS@CLE game!
    sas_roster = [
        {"player": r["player"], "baseline_min": r["min_float"]}
        for r in player_logs["game_logs"]
        if r["game_id"] == "0022600366" and r["team"] == "SAS"
    ]
    cle_roster = [
        {"player": r["player"], "baseline_min": r["min_float"]}
        for r in player_logs["game_logs"]
        if r["game_id"] == "0022600366" and r["team"] == "CLE"
    ]
    minutes_examples = {
        "SAS_if_Wembanyama_out": redistribute_minutes(sas_roster, {"Victor Wembanyama"}),
        "CLE_if_Mitchell_out": redistribute_minutes(cle_roster, {"Donovan Mitchell"}),
        "source_url": "https://www.nba.com/game/sas-vs-cle-0022600366/box-score",
    }

    # 6. Pre-registered strategies & illustrative parlay rho table (labeled illustrative math, NOT live edge!)
    prereg_dir = data_dir / "ledger" / "preregistrations"
    preregistrations = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(prereg_dir.glob("*.json"))]
    parlay_grid = [
        price_parlay_rho_vs_naive(0.55, 0.55, rho)
        for rho in (-0.30, 0.00, 0.15, 0.30, 0.45)
    ]

    # 7. Seal Dec 16 projection records deterministically into SHA-256 hash chain (idempotent across rebuilds)
    sealed_path = data_dir / "ledger" / "sealed_picks.jsonl"
    settlements_path = data_dir / "ledger" / "settlements.jsonl"
    if not sealed_path.exists() or sealed_path.stat().st_size == 0:
        for proj in projections:
            if proj["date"] == "2026-12-16" and proj.get("tip_utc"):
                append_sealed_record(
                    sealed_path,
                    {
                        "game_id": proj["game_id"],
                        "matchup": proj["matchup"],
                        "surface": "projection",
                        "published_at_utc": seal_timestamp_utc,
                        "tip_utc": proj["tip_utc"],
                        "blend_total": proj["blend"]["total"],
                        "blend_home_margin": proj["blend"]["home_margin"],
                        "blend_home_win_prob": proj["blend"]["home_win_prob"],
                        "headline_disagreement_pts": max(
                            proj["headline_disagreement"]["margin_pts"],
                            proj["headline_disagreement"]["total_pts"],
                        ),
                        "source_url": proj["source_url"],
                    },
                    require_pre_tip=True,
                )
    chain_status = verify_chain(sealed_path)
    if not chain_status["valid"]:
        raise ValueError(f"Sealed pick ledger failed integrity verification: {chain_status['error']}")

    settle_summary = settle_from_official_finals(sealed_path, settlements_path, results["games"])

    # 8. Write models_output.json and site_bundle.json
    models_output = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "provenance": prov,
        "baselines": baselines,
        "pinned_hca": hca,
        "luck_table": luck_table,
        "projections": projections,
        "minutes_redistribution_examples": minutes_examples,
        "parlay_rho_reference_grid": parlay_grid,
        "fee_table_21_rows": fee_table_21_rows(100),
        "fee_schedule_url": FEE_SCHEDULE_URL,
    }
    (data_dir / "models_output.json").write_text(json.dumps(models_output, indent=2) + "\n", encoding="utf-8")

    site_bundle = {
        "generated_at_utc": models_output["generated_at_utc"],
        "provenance": prov,
        "baselines": baselines,
        "pinned_hca": hca,
        "standings": standings["teams"],
        "traditional": trad["teams"],
        "opponent": opp["teams"],
        "advanced": adv["teams"],
        "arenas": arenas["arenas"],
        "luck_table": luck_table,
        "projections_dec16": [p for p in projections if p["date"] == "2026-12-16"],
        "projections_dec17_19": [p for p in projections if p["date"] > "2026-12-16"],
        "game_results": results["games"],
        "player_logs_sas_cle": player_logs["game_logs"],
        "season_leaders_top14": player_logs["season_leaders_top14"],
        "injury_latest": latest_inj,
        "injury_diff": diff_artifact,
        "preregistrations": preregistrations,
        "ledger": {
            "chain": chain_status,
            "settlements_summary": settle_summary,
            "sealed_picks": read_jsonl(sealed_path),
            "settlements": read_jsonl(settlements_path),
        },
        "minutes_redistribution_examples": minutes_examples,
        "parlay_rho_reference_grid": parlay_grid,
        "fee_table_21_rows": models_output["fee_table_21_rows"],
        "kalshi_status": {
            "api_connected": False,
            "reason": "Demo API key 6a77cab2-a10a-41ff-a364-14c9a32fee8d exposed in prompt — awaiting rotation & env-var relay configuration",
            "live_trades": 0,
            "paper_trades_executed": 0,
            "validated_strategies": 0,
            "pro_canvas_url": "https://pro.kalshi.com/canvas",
        },
    }
    # Preserve/merge the live-capture summary (written by scripts/merge_live_capture.py from
    # pipeline/live_capture.py output) so a pipeline rebuild never drops it.
    live_capture_path = data_dir / "live-capture" / "site_refresh.json"
    if live_capture_path.is_file():
        try:
            refresh = load_json(live_capture_path)
            topics = refresh.get("topics") or {}
            site_bundle["live_capture"] = {
                "generated_at_utc": refresh.get("generated_at_utc"),
                "capture_status_url": "data/live-capture/capture_status.json",
                "desk_snapshot_url": "data/live-capture/desk_snapshot.json",
                "price_history_url": "data/live-capture/kalshi_price_history.json",
                "orderbooks_url": "data/live-capture/kalshi_orderbooks.json",
                "injury_url": "data/live-capture/nba_injury_latest.json",
                "kpis": refresh.get("kpis") or {},
                "gates": refresh.get("gates") or {},
                "errors": refresh.get("errors") or [],
                "topics": {k: {"label": v.get("label"), "count": v.get("count")} for k, v in topics.items()},
                "markets": (refresh.get("markets") or [])[:30],
                "settled": (refresh.get("settled") or [])[:20],
                "price_history": (refresh.get("price_history") or [])[:12],
                "flow_events": (refresh.get("flow_events") or [])[:40],
                "scoreboard": (refresh.get("scoreboard") or [])[:16],
                "injury": refresh.get("injury") or {},
                "note": "Live capture from official endpoints (Kalshi DEMO public REST, ESPN scoreboard, NBA injury PDF).",
            }
        except Exception:
            pass  # summary is optional; never block the provenance-gated build on it
    (data_dir / "site_bundle.json").write_text(json.dumps(site_bundle, indent=2) + "\n", encoding="utf-8")

    # 9. Checksum manifest of data/ directory
    manifest_files = {}
    for p in sorted(data_dir.rglob("*")):
        if p.is_file() and p.name != "data_manifest.json":
            rel = str(p.relative_to(root_dir)).replace("\\", "/")
            manifest_files[rel] = {"sha256": _sha256_file(p), "bytes": p.stat().st_size}
    manifest = {
        "generated_at_utc": models_output["generated_at_utc"],
        "provenance_status": prov["status"],
        "file_count": len(manifest_files),
        "files": manifest_files,
    }
    (data_dir / "data_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {"provenance": prov, "projections_count": len(projections), "ledger_chain": chain_status, "settlements": settle_summary}
