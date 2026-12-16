"""Deterministic site builder: computes features/models, stamps prereg hashes, verifies ledger, emits assets/data_bundle.js."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.detect_jumps import detect_price_jumps
from scripts.features import (
    compute_measured_hca,
    compute_rest_and_travel,
    compute_team_luck_z,
    redistribute_minutes,
)
from scripts.ledger import append_record, hash_preregistration, read_ledger, settle_from_official_finals, verify_chain
from scripts.models import estimate_game, evaluate_bet_gates, price_parlay
from scripts.nba_ingest import check_freshness, diff_injury_snapshots


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def stamp_preregistrations() -> list[dict[str, Any]]:
    preregs: list[dict[str, Any]] = []
    for p in sorted((ROOT / "data" / "preregistrations").glob("*.json")):
        doc = _read_json(p)
        digest = hash_preregistration(doc)
        if doc.get("sha256_hash") != digest:
            doc["sha256_hash"] = digest
            _write_json(p, doc)
        doc["_path"] = p.relative_to(ROOT).as_posix()
        preregs.append(doc)
    return preregs


def build_simulated_demo_series() -> dict[str, Any]:
    """Build clearly labeled SIMULATED REPLAY dataset for live.html Pro Canvas UI demonstration.

    Anchored loosely around KXNBAGAME-26DEC16SASTOR pre-game snippet (~0.52) so the UI demonstrates:
    - selectable seconds / minutes / hours x-axis
    - $0.00 - $1.00 contract price y-axis
    - reciprocal orderbook_fp depth
    - >= $0.10 jump detection annotated as context-only (never causal proof)
    """
    base_ts = 1797400000  # Dec 16, 2026 epoch reference
    context_events = [
        {
            "ts": base_ts + 3600 * 3,
            "title": "Sample annotation: SAS@TOR injury deadline reminder (B2B2 1:00 PM local)",
            "source_url": "https://www.nba.com/players/injury-report",
        },
        {
            "ts": base_ts + 3600 * 6,
            "title": "Sample annotation: Illustrative liquidity sweep (>= $0.10 simulated move)",
            "source_url": "https://docs.kalshi.com/api-reference/market/get-market-orderbook",
        },
    ]

    hours_pts = [
        {"ts": base_ts + 3600 * 0, "label": "00:00", "price": 0.50},
        {"ts": base_ts + 3600 * 1, "label": "01:00", "price": 0.51},
        {"ts": base_ts + 3600 * 2, "label": "02:00", "price": 0.52},
        {"ts": base_ts + 3600 * 3, "label": "03:00", "price": 0.64},
        {"ts": base_ts + 3600 * 4, "label": "04:00", "price": 0.62},
        {"ts": base_ts + 3600 * 5, "label": "05:00", "price": 0.60},
        {"ts": base_ts + 3600 * 6, "label": "06:00", "price": 0.48},
        {"ts": base_ts + 3600 * 7, "label": "07:00", "price": 0.51},
        {"ts": base_ts + 3600 * 8, "label": "08:00", "price": 0.53},
        {"ts": base_ts + 3600 * 9, "label": "09:00", "price": 0.52},
    ]
    minutes_pts = [
        {"ts": base_ts + 60 * 0, "label": "01:00", "price": 0.52},
        {"ts": base_ts + 60 * 5, "label": "01:05", "price": 0.52},
        {"ts": base_ts + 60 * 10, "label": "01:10", "price": 0.54},
        {"ts": base_ts + 60 * 15, "label": "01:15", "price": 0.53},
        {"ts": base_ts + 60 * 20, "label": "01:20", "price": 0.65},
        {"ts": base_ts + 60 * 25, "label": "01:25", "price": 0.63},
        {"ts": base_ts + 60 * 30, "label": "01:30", "price": 0.61},
        {"ts": base_ts + 60 * 35, "label": "01:35", "price": 0.50},
        {"ts": base_ts + 60 * 40, "label": "01:40", "price": 0.52},
        {"ts": base_ts + 60 * 45, "label": "01:45", "price": 0.52},
    ]
    seconds_pts = [
        {"ts": base_ts + 5 * 0, "label": ":00", "price": 0.52},
        {"ts": base_ts + 5 * 1, "label": ":05", "price": 0.52},
        {"ts": base_ts + 5 * 2, "label": ":10", "price": 0.53},
        {"ts": base_ts + 5 * 3, "label": ":15", "price": 0.52},
        {"ts": base_ts + 5 * 4, "label": ":20", "price": 0.54},
        {"ts": base_ts + 5 * 5, "label": ":25", "price": 0.53},
        {"ts": base_ts + 5 * 6, "label": ":30", "price": 0.51},
        {"ts": base_ts + 5 * 7, "label": ":35", "price": 0.52},
        {"ts": base_ts + 5 * 8, "label": ":40", "price": 0.52},
        {"ts": base_ts + 5 * 9, "label": ":45", "price": 0.53},
    ]

    # Sample orderbook_fp using Kalshi bid-only reciprocal schema (ascending, best bid last)
    orderbook_fp = {
        "yes_dollars": [
            ["0.47", "420"], ["0.48", "680"], ["0.49", "910"], ["0.50", "1150"], ["0.51", "740"]
        ],
        "no_dollars": [
            ["0.43", "350"], ["0.44", "590"], ["0.45", "820"], ["0.46", "1040"], ["0.47", "620"]
        ],
    }

    return {
        "is_simulated": True,
        "banner": "SIMULATED REPLAY — NOT LIVE KALSHI MARKET DATA",
        "ticker": "KXNBAGAME-26DEC16SASTOR-SAS",
        "topics": [
            {"id": "moneyline", "label": "Moneyline (Winner)", "ticker": "KXNBAGAME-26DEC16SASTOR-SAS", "yes_price": 0.52},
            {"id": "spread_total", "label": "Spread / Total", "ticker": "ILLUSTRATIVE-TOTAL-217.5", "yes_price": 0.50},
            {"id": "props", "label": "Player Props", "ticker": "ILLUSTRATIVE-PROP-DEMO", "yes_price": 0.46},
        ],
        "series": {
            "hours": {"points": hours_pts, "jumps": detect_price_jumps(hours_pts, 0.10, context_events, 3600)},
            "minutes": {"points": minutes_pts, "jumps": detect_price_jumps(minutes_pts, 0.10, [{"ts": base_ts + 60 * 20, "title": "Simulated move >= $0.10 (demo replay only)", "source_url": "https://docs.kalshi.com/"}], 120)},
            "seconds": {"points": seconds_pts, "jumps": detect_price_jumps(seconds_pts, 0.10, [], 60)},
        },
        "orderbook_fp": orderbook_fp,
    }


def main() -> None:
    sources = _read_json(ROOT / "data" / "sources.json")
    arenas_doc = _read_json(ROOT / "data" / "arenas.json")
    team_stats_doc = _read_json(ROOT / "data" / "team_stats.json")
    slate_doc = _read_json(ROOT / "data" / "verified_slate.json")
    games_doc = _read_json(ROOT / "data" / "games.json")
    inj_curr = _read_json(ROOT / "data" / "injuries" / "2026-12-16_0130AM_ET.json")
    inj_prev = _read_json(ROOT / "data" / "injuries" / "2026-12-15_0830PM_ET_excerpt.json")
    player_logs = _read_json(ROOT / "data" / "player_logs.json")
    kalshi_markets = _read_json(ROOT / "data" / "kalshi_markets.json")
    connected_tools = _read_json(ROOT / "data" / "connected_tools.json")
    suggestions = _read_json(ROOT / "data" / "suggestions.json")
    review_items = _read_json(ROOT / "data" / "review_items.json")

    # 1. Stamp canonical SHA-256 hashes on pre-registration JSONs
    preregs = stamp_preregistrations()

    # 2. Injury diff (12/15 08:30 PM excerpt vs 12/16 01:30 AM ET)
    inj_diff = diff_injury_snapshots(inj_prev, inj_curr)
    _write_json(ROOT / "data" / "injuries" / "diff_latest.json", inj_diff)

    # 3. League metrics (pinned HCA + per-team luck z-score)
    teams = team_stats_doc["teams"]
    teams_by_abbr = {t["team"]: t for t in teams}
    arenas_by_team = {a["team"]: a for a in arenas_doc["arenas"]}
    hca = compute_measured_hca(teams)
    league_avg_off = round(sum(float(t["off_rtg"]) for t in teams) / len(teams), 2)
    league_avg_pace = round(sum(float(t["pace"]) for t in teams) / len(teams), 2)
    luck_list = [compute_team_luck_z(t) for t in teams]
    luck_by_team = {r["team"]: r for r in luck_list}

    # Index injuries per team
    inj_by_team: dict[str, list[dict[str, Any]]] = {}
    not_submitted_teams: set[str] = set()
    for row in inj_curr["entries"]:
        if row["game_date"] != "2026-12-16":
            continue
        t = row["team"]
        if row["status"] == "NOT YET SUBMITTED":
            not_submitted_teams.add(t)
        inj_by_team.setdefault(t, []).append(row)

    # 4. Build all 13 Dec 16 game projections (neutral surface; bet gate strictly separate!)
    all_sched = slate_doc["rolling_schedule_context"] + slate_doc["games_2026_12_16"]
    computed_games: list[dict[str, Any]] = []
    for g in slate_doc["games_2026_12_16"]:
        away_t = teams_by_abbr[g["away"]]
        home_t = teams_by_abbr[g["home"]]
        away_rest = compute_rest_and_travel(g["away"], g["date"], g["home"], all_sched, arenas_by_team)
        home_rest = compute_rest_and_travel(g["home"], g["date"], g["home"], all_sched, arenas_by_team)
        est = estimate_game(away_t, home_t, league_avg_off, league_avg_pace, hca["implied_hca_pts"], away_rest, home_rest)
        away_luck = luck_by_team[g["away"]]
        home_luck = luck_by_team[g["home"]]
        away_sub = g["away"] not in not_submitted_teams
        home_sub = g["home"] not in not_submitted_teams

        def _avail_summary(abbr: str) -> dict[str, Any]:
            rows = inj_by_team.get(abbr, [])
            if abbr in not_submitted_teams:
                return {"submitted": False, "out": 0, "doubtful": 0, "questionable": 0, "label": "NOT YET SUBMITTED"}
            out_c = sum(1 for r in rows if r["status"] == "Out" and "G League" not in (r.get("reason") or ""))
            dbt_c = sum(1 for r in rows if r["status"] == "Doubtful")
            qst_c = sum(1 for r in rows if r["status"] == "Questionable")
            return {"submitted": True, "out": out_c, "doubtful": dbt_c, "questionable": qst_c, "label": f"{out_c}O / {dbt_c}D / {qst_c}Q"}

        gate = evaluate_bet_gates(
            away_luck_out=away_luck["outside_noise_band"],
            home_luck_out=home_luck["outside_noise_band"],
            injury_submitted_away=away_sub,
            injury_submitted_home=home_sub,
            has_live_kalshi_quote=False,
            has_oos_log_loss=False,
            key_rotated=False,
            disagreement_pts=est["disagreement_headline"]["spread_diff_pts"],
        )

        computed_games.append(
            {
                **g,
                "venue": arenas_by_team[g["home"]]["arena"],
                "away_rest": away_rest,
                "home_rest": home_rest,
                "away_luck": away_luck,
                "home_luck": home_luck,
                "rotation_availability": {"away": _avail_summary(g["away"]), "home": _avail_summary(g["home"])},
                "model": est,
                "bet_gate": gate,
            }
        )

    # 5. Real BOS minutes redistribution demo (Derrick White Doubtful - Rest)
    bos_redist = redistribute_minutes(player_logs["bos_roster_traditional"]["players"], {"Derrick White"})

    # 6. Example parlay pricing showing measured rho = null alongside naive product
    parlay_demo = price_parlay(
        computed_games[0]["model"]["estimator_a_efficiency"]["home_win_prob"],
        computed_games[10]["model"]["estimator_a_efficiency"]["home_win_prob"],
        rho=None,
    )

    # 7. Tamper-evident ledger initialization & Final-only settlement stamp
    ledger_path = ROOT / "data" / "ledger" / "picks.jsonl"
    existing = read_ledger(ledger_path)
    if not existing:
        append_record(
            ledger_path,
            "GENESIS",
            {"project": "Zencoryx2 NBA Decision Lab", "policy": "Paper/research only; zero live bets enabled"},
            timestamp_utc="2026-12-16T07:00:00Z",
        )
        for pr in preregs:
            append_record(
                ledger_path,
                "PRE_REGISTRATION_FROZEN",
                {"strategy_id": pr["strategy_id"], "prereg_sha256": pr["sha256_hash"], "gate_status": pr["gate_status"]},
                timestamp_utc="2026-12-16T07:00:00Z",
            )
    settlement_result = settle_from_official_finals(ledger_path, games_doc, timestamp_utc="2026-12-16T07:00:00Z")
    ledger_rows = read_ledger(ledger_path)
    ledger_check = verify_chain(ledger_path)

    computed = {
        "schema_version": "1.0.0",
        "generated_for_date": "2026-12-16",
        "league_averages": {
            "off_rtg": league_avg_off,
            "pace": league_avg_pace,
            "source_url": "https://www.nba.com/stats/teams/advanced",
        },
        "pinned_hca": hca,
        "luck_by_team": luck_by_team,
        "outside_noise_band_teams": [r["team"] for r in luck_list if r["outside_noise_band"]],
        "games": computed_games,
        "bos_minutes_redistribution": bos_redist,
        "parlay_pricing_example": parlay_demo,
        "freshness": check_freshness(sources),
        "settlement_summary": settlement_result,
        "ledger_verification": ledger_check,
        "source_url": "https://www.nba.com/games?date=2026-12-16",
    }
    _write_json(ROOT / "data" / "computed_slate.json", computed)

    bundle = {
        "sources": sources,
        "arenas": arenas_doc,
        "team_stats": team_stats_doc,
        "games": games_doc,
        "computed": computed,
        "injuries": inj_curr,
        "injury_diff": inj_diff,
        "player_logs": player_logs,
        "kalshi_markets": kalshi_markets,
        "simulated_replay": build_simulated_demo_series(),
        "preregistrations": [{k: v for k, v in p.items() if k != "_path"} | {"path": p["_path"]} for p in preregs],
        "ledger": ledger_rows,
        "ledger_verification": ledger_check,
        "connected_tools": connected_tools,
        "suggestions": suggestions,
        "review_items": review_items,
    }
    out_js = ROOT / "assets" / "data_bundle.js"
    out_js.parent.mkdir(parents=True, exist_ok=True)
    out_js.write_text("window.ZENCORYX_DATA = " + json.dumps(bundle, separators=(",", ":")) + ";\n", encoding="utf-8")
    print(f"Built computed_slate.json ({len(computed_games)} games), diff_latest.json, ledger ({ledger_check['count']} rows, valid={ledger_check['valid']}), assets/data_bundle.js")


if __name__ == "__main__":
    main()
