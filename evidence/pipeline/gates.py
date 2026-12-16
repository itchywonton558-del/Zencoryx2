"""Freshness, cross-source consistency, and provenance gates.

Builds and site refreshes should proceed only when required gates pass (or emit
explicit WARN/FAIL statuses on the dashboard and review page).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def parse_utc(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)


def run_gates(
    standings: dict[str, Any],
    team_stats: dict[str, Any],
    arenas: dict[str, Any],
    schedule: dict[str, Any],
    injury_latest: dict[str, Any],
    kalshi: dict[str, Any],
    reference_utc: str | None = None,
    max_age_hours: float = 24.0,
) -> list[dict[str, Any]]:
    """Evaluate all data provenance, freshness, and internal consistency gates."""
    now = parse_utc(reference_utc) if reference_utc else datetime.now(timezone.utc)
    checks: list[dict[str, Any]] = []

    def add(gate_id: str, name: str, status: str, detail: str, source_url: str) -> None:
        checks.append(
            {
                "id": gate_id,
                "name": name,
                "status": status,  # PASS | WARN | FAIL
                "detail": detail,
                "source_url": source_url,
            }
        )

    # 1. Freshness check (against snapshot reference time or current UTC)
    for key, label, meta, url in [
        ("G-FRESH-ST", "Standings freshness", standings["metadata"], standings["metadata"]["source_url"]),
        ("G-FRESH-TS", "Team stats freshness", team_stats["metadata"], team_stats["metadata"]["sources"]["advanced"]),
        ("G-FRESH-SC", "Schedule freshness", schedule["metadata"], schedule["metadata"]["sources"][0]),
        ("G-FRESH-INJ", "Injury report freshness", injury_latest["metadata"], injury_latest["metadata"]["pdf_url"]),
        ("G-FRESH-KAL", "Kalshi snapshot freshness", kalshi["metadata"], kalshi["metadata"]["sources"]["prod_api"]),
    ]:
        age_h = (now - parse_utc(meta["retrieved_utc"])).total_seconds() / 3600.0
        if age_h < -0.5:
            add(key, label, "WARN", f"Retrieved timestamp is {-age_h:.2f}h ahead of reference UTC.", url)
        elif age_h <= max_age_hours:
            add(key, label, "PASS", f"Retrieved {meta['retrieved_utc']} ({age_h:.2f}h vs {max_age_hours:.0f}h limit).", url)
        else:
            add(key, label, "WARN", f"Snapshot age {age_h:.1f}h exceeds {max_age_hours:.0f}h freshness window; run refresh-data workflow.", url)

    # 2. 30-team completeness & standings vs team_stats W/L identity
    st_teams = standings["teams"]
    ts_teams = team_stats["teams"]
    ar_teams = arenas["arenas"]
    mismatches = []
    if len(st_teams) != 30 or len(ts_teams) != 30 or len(ar_teams) != 30:
        mismatches.append(f"counts: standings={len(st_teams)}, stats={len(ts_teams)}, arenas={len(ar_teams)}")
    for row in st_teams:
        code = row["tricode"]
        t = ts_teams.get(code)
        if not t:
            mismatches.append(f"missing stats for {code}")
            continue
        if (t["w"], t["l"]) != (row["w"], row["l"]):
            mismatches.append(f"{code} W/L mismatch ({row['w']}-{row['l']} vs {t['w']}-{t['l']})")
        if t["gp"] != row["w"] + row["l"]:
            mismatches.append(f"{code} GP != W+L")
        if row["home_w"] + row["road_w"] + row["neutral_w"] != row["w"]:
            mismatches.append(f"{code} split wins != W")
        if row["home_l"] + row["road_l"] + row["neutral_l"] != row["l"]:
            mismatches.append(f"{code} split losses != L")
        if abs((t["pts"] - t["opp_pts"]) - t["plus_minus"]) > 0.2:
            mismatches.append(f"{code} pts-opp_pts vs +/-")
        if abs((t["off_rtg"] - t["def_rtg"]) - t["net_rtg"]) > 0.2:
            mismatches.append(f"{code} off-def vs net_rtg")

    add(
        "G-CONSIST-WL",
        "30-team standings vs team stats reconciliation",
        "PASS" if not mismatches else "FAIL",
        "All 30 teams match W/L, GP, H/R/N splits, +/- and NetRtg within rounding." if not mismatches else "; ".join(mismatches[:5]),
        standings["metadata"]["source_url"],
    )

    # 3. League conservation: sum(home_w) == sum(road_l) and sum(w) == sum(l)
    hw = sum(r["home_w"] for r in st_teams)
    hl = sum(r["home_l"] for r in st_teams)
    rw = sum(r["road_w"] for r in st_teams)
    rl = sum(r["road_l"] for r in st_teams)
    nw = sum(r["neutral_w"] for r in st_teams)
    nl = sum(r["neutral_l"] for r in st_teams)
    conserved = hw == rl and hl == rw and nw == nl
    add(
        "G-CONSIST-LEAGUE",
        "League-wide win/loss & home/road conservation",
        "PASS" if conserved else "FAIL",
        f"Total W=L={hw + rw + nw}; Home {hw}-{hl}, Road {rw}-{rl}, Neutral {nw}-{nl}.",
        standings["metadata"]["source_url"],
    )

    # 4. Schedule quarter-score sum verification & unsettled in-progress flag
    q_bad = []
    in_progress = []
    for g in schedule["games"]:
        if g["away_q"] is not None and sum(g["away_q"]) != g["away_score"]:
            q_bad.append(f"{g['game_id']} away_q")
        if g["home_q"] is not None and sum(g["home_q"]) != g["home_score"]:
            q_bad.append(f"{g['game_id']} home_q")
        if g["game_status"] == 2:
            in_progress.append(f"{g['away']}@{g['home']} ({g['status_text']})")
    add(
        "G-SCHED-LINESCORE",
        "Official linescore quarter-sum integrity",
        "FAIL" if q_bad else ("WARN" if in_progress else "PASS"),
        (
            f"Quarter-sum mismatch: {', '.join(q_bad)}"
            if q_bad
            else f"All populated linescores sum cleanly. Unsettled in-progress: {', '.join(in_progress) or 'none'}."
        ),
        schedule["metadata"]["sources"][0],
    )

    # 5. Dec 16 slate vs Kalshi event match
    dec16_ids = {g["kalshi_event"] for g in schedule["games"] if g["date"] == "2026-12-16"}
    kal_ids = {e["event_ticker"] for e in kalshi["nba_dec16_events"]}
    slate_ok = len(dec16_ids) == 13 and dec16_ids == kal_ids
    add(
        "G-SLATE-MATCH",
        "Dec 16 NBA slate vs Kalshi KXNBAGAME coverage",
        "PASS" if slate_ok else "FAIL",
        f"Matched {len(dec16_ids & kal_ids)}/13 Dec 16 games 1:1 with Kalshi production markets.",
        "https://www.nba.com/games?date=2026-12-16",
    )

    # 6. Pending injury report submissions (B2B 1 PM local rule)
    dec16_nys = [n["team"] for n in injury_latest["not_yet_submitted"] if n["date"] == "2026-12-16"]
    add(
        "G-INJ-COVERAGE",
        "Dec 16 official injury report completeness",
        "WARN" if dec16_nys else "PASS",
        f"{26 - len(dec16_nys)}/26 Dec 16 teams submitted; NOT YET SUBMITTED: {', '.join(dec16_nys) or 'none'} (B2B rule).",
        injury_latest["metadata"]["pdf_url"],
    )

    # 7. Secondary arena coordinates disclaimer
    add(
        "G-ARENA-SOURCE",
        "Arena coordinate provenance",
        "WARN",
        "Secondary geospatial sources (Wikipedia / MapsMaker, incl. Intuit Dome). NBA.com does not publish lat/lon.",
        arenas["metadata"]["primary_reference_urls"][0],
    )

    # 8. Kalshi demo early-settlement anomaly guard
    anomalies = kalshi.get("demo_anomalies", [])
    add(
        "G-DEMO-SETTLE",
        "Kalshi demo sandbox settlement sanity",
        "WARN" if anomalies else "PASS",
        (
            f"Flagged {len(anomalies)} future Dec 17 contract(s) finalized early in Kalshi demo on Dec 15; demo settlement is disabled as ground truth."
            if anomalies
            else "No premature demo settlements detected."
        ),
        "https://demo-api.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=settled&limit=10",
    )

    return checks


def has_blocking_failure(checks: list[dict[str, Any]]) -> bool:
    return any(c["status"] == "FAIL" for c in checks)
