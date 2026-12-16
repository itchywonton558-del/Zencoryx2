"""Build data/ledger.json, data/generated/dashboard.json, and all 11 static HTML pages.

Run from the repository root:
    python3 -m pipeline.build_site
    python3 -m pipeline.build_site --live-clock   # evaluate freshness against current UTC
"""

from __future__ import annotations

import argparse
import glob
import html
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.backtest import evaluate_strategy_gates
from pipeline.gates import has_blocking_failure, run_gates
from pipeline.injuries import diff_injury_reports
from pipeline.jumps import detect_price_jumps
from pipeline.ledger import canonical_json, create_ledger_entry, sha256_payload, verify_ledger
from pipeline.models import (
    compute_league_baselines,
    compute_pinned_hca,
    compute_team_luck,
    project_game,
    redistribute_minutes,
)
from pipeline.travel import compute_team_schedule_context

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SNAPSHOT_REF_UTC = "2026-12-16T07:00:00Z"

NAV_ITEMS = [
    ("index.html", "Overview", ""),
    ("projection.html", "Projection", ""),
    ("bet.html", "Bet (0)", "nav-bet"),
    ("markets.html", "Markets", ""),
    ("injuries.html", "Injuries", ""),
    ("strategy.html", "Strategy", ""),
    ("standings.html", "Standings", ""),
    ("ledger.html", "Ledger", ""),
    ("data.html", "Data", ""),
    ("suggestions.html", "Suggestions", ""),
    ("review.html", "Review", "nav-review"),
]


def esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def safe_json_script(script_id: str, obj: Any) -> str:
    raw = json.dumps(obj, separators=(",", ":"), ensure_ascii=True).replace("</", "<\\/")
    return f'<script id="{esc(script_id)}" type="application/json">{raw}</script>'


def ext_link(url: str, label: str) -> str:
    return f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(label)}</a>'


def fmt_pct(val: float | None, digits: int = 1) -> str:
    return "—" if val is None else f"{val * 100:.{digits}f}%"


def fmt_dollar(val: float | None) -> str:
    return "—" if val is None else f"${val:.2f}"


def fmt_signed_dollar(val: float | None) -> str:
    if val is None:
        return "—"
    return f"+${val:.2f}" if val > 0 else (f"-${abs(val):.2f}" if val < 0 else "$0.00")


def fmt_signed(val: float | None, digits: int = 1, suffix: str = "") -> str:
    if val is None:
        return "—"
    sign = "+" if val > 0 else ""
    return f"{sign}{val:.{digits}f}{suffix}"


def fmt_num(val: float | None, digits: int = 0) -> str:
    return "—" if val is None else f"{val:,.{digits}f}"


def status_tag(status: str) -> str:
    s = status.lower()
    if s in ("pass", "in band", "active", "available", "low", "final", "verified", "open", "settled_official_final"):
        return f'<span class="tag tag-green">{esc(status)}</span>'
    if s in ("warn", "moderate", "questionable", "probable", "q4 2:45", "in progress", "partial", "secondary"):
        return f'<span class="tag tag-amber">{esc(status)}</span>'
    if s in ("fail", "outside band", "high", "out", "doubtful", "blocked", "critical", "disconnected"):
        return f'<span class="tag tag-red">{esc(status)}</span>'
    if s in ("finalized", "enabled"):
        return f'<span class="tag tag-blue">{esc(status)}</span>'
    return f'<span class="tag tag-neutral">{esc(status)}</span>'


def page_shell(filename: str, title: str, description: str, body_html: str, scripts: list[str] | None = None, built_utc: str = SNAPSHOT_REF_UTC) -> str:
    nav_links = []
    for href, label, extra_cls in NAV_ITEMS:
        cls_parts = []
        if extra_cls:
            cls_parts.append(extra_cls)
        if href == filename:
            cls_parts.append("active")
        cls = f' class="{" ".join(cls_parts)}"' if cls_parts else ""
        aria = ' aria-current="page"' if href == filename else ""
        nav_links.append(f'<a href="{href}"{cls}{aria}>{esc(label)}</a>')

    script_tags = "\n".join(f'  <script src="{esc(s)}" defer></script>' for s in (scripts or ["assets/app.js"]))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)} · Zencoryx2 NBA Decision Lab</title>
  <meta name="description" content="{esc(description)}">
  <link rel="stylesheet" href="style.css">
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <a class="brand" href="index.html">
        <span class="brand-dot" aria-hidden="true"></span>
        <span>Zencoryx2 <span class="brand-sub">NBA Decision Lab</span></span>
      </a>
      <button id="nav-toggle" class="nav-toggle" type="button" aria-expanded="false" aria-controls="main-nav">Menu</button>
      <nav id="main-nav" class="nav" aria-label="Primary">
        {"".join(nav_links)}
      </nav>
    </div>
  </header>
  <main class="wrap">
{body_html}
  </main>
  <footer class="footer">
    <div class="footer-inner">
      <div><strong>Zencoryx2 · Evidence</strong> · Evidence-first NBA research &amp; Kalshi demo tracking · Zero live wagering advice · Every table row links to its official source.</div>
      <div>Snapshot reference: <span class="mono">{esc(built_utc)}</span> · <a href="../index.html">&larr; Main site</a> · <a href="review.html">Flagged for review</a> · <a href="https://github.com/itchywonton558-del/Zencoryx2" target="_blank" rel="noopener noreferrer">GitHub repo</a></div>
    </div>
  </footer>
{script_tags}
</body>
</html>
"""


def compute_dashboard(reference_utc: str) -> dict[str, Any]:
    standings = json.loads((DATA / "standings.json").read_text())
    team_stats = json.loads((DATA / "team_stats.json").read_text())
    arenas = json.loads((DATA / "arenas.json").read_text())
    schedule = json.loads((DATA / "schedule.json").read_text())
    inj_manifest = json.loads((DATA / "injuries/manifest.json").read_text())
    inj_latest = json.loads((DATA / "injuries" / f"{inj_manifest['latest_revision_id']}.json").read_text())
    inj_prev = json.loads((DATA / "injuries" / f"{inj_manifest['previous_revision_id']}.json").read_text())
    rotations_raw = json.loads((DATA / "rotations.json").read_text())
    player_logs = json.loads((DATA / "player_logs.json").read_text())
    kalshi = json.loads((DATA / "kalshi_markets.json").read_text())
    kalshi_series = json.loads((DATA / "kalshi_series.json").read_text())

    preregs = []
    for p in sorted(glob.glob(str(DATA / "preregistrations/*.json"))):
        obj = json.loads(Path(p).read_text())
        preregs.append({"file": Path(p).name, "spec": obj, "sha256": sha256_payload(obj)})

    gates = run_gates(standings, team_stats, arenas, schedule, inj_latest, kalshi, reference_utc=reference_utc)
    if has_blocking_failure(gates):
        failed = [g["id"] for g in gates if g["status"] == "FAIL"]
        raise RuntimeError(f"Blocking provenance gate failure: {failed}")

    pinned_hca = compute_pinned_hca(standings["teams"])
    baselines = compute_league_baselines(team_stats["teams"])
    luck_map = compute_team_luck(standings["teams"], team_stats["teams"])
    standings_map = {t["tricode"]: t for t in standings["teams"]}

    inj_diff = diff_injury_reports(inj_prev, inj_latest)

    # Group Dec 16 injuries by team
    dec16_inj_by_team: dict[str, list[dict[str, Any]]] = {}
    for e in inj_latest["entries"]:
        if e["date"] == "2026-12-16":
            dec16_inj_by_team.setdefault(e["team"], []).append(e)
    dec16_nys = {n["team"] for n in inj_latest["not_yet_submitted"] if n["date"] == "2026-12-16"}

    # Full top-8 minutes redistribution for verified teams (LAL, MIN, ORL)
    rotations_adj: dict[str, dict[str, Any]] = {}
    for code, rdata in rotations_raw["teams"].items():
        rotations_adj[code] = redistribute_minutes(code, rdata, dec16_inj_by_team.get(code, []))

    def team_rot_summary(code: str) -> dict[str, Any]:
        if code in dec16_nys:
            return {"coverage": "not_yet_submitted", "label": "NOT YET SUBMITTED (B2B)", "avail_pct": None, "out_inj": None, "q_inj": None}
        entries = dec16_inj_by_team.get(code, [])
        non_gl = [e for e in entries if e["category"] != "g_league"]
        out_c = sum(1 for e in non_gl if e["status"] == "Out")
        dbt_c = sum(1 for e in non_gl if e["status"] == "Doubtful")
        q_c = sum(1 for e in non_gl if e["status"] == "Questionable")
        if code in rotations_adj:
            pct = rotations_adj[code]["top8_availability_pct"]
            return {"coverage": "full_top8", "label": f"{pct:.1f}% top-8 (Out {out_c}, Q {q_c})", "avail_pct": pct, "out_inj": out_c, "dbt_inj": dbt_c, "q_inj": q_c}
        return {"coverage": "partial_counts", "label": f"Out {out_c} · D {dbt_c} · Q {q_c} (counts only)", "avail_pct": None, "out_inj": out_c, "dbt_inj": dbt_c, "q_inj": q_c}

    # Projections for all 13 Dec 16 games (strictly 'projection' surface)
    kal_by_event = {e["event_ticker"]: e for e in kalshi["nba_dec16_events"]}
    dec16_games = [g for g in schedule["games"] if g["date"] == "2026-12-16"]
    projections = []
    travel_rows = []
    for g in dec16_games:
        aw_sc = compute_team_schedule_context(g["away"], g["date"], g["home"], schedule["games"], arenas["arenas"])
        hm_sc = compute_team_schedule_context(g["home"], g["date"], g["home"], schedule["games"], arenas["arenas"])
        travel_rows.append({**aw_sc, "game_id": g["game_id"], "matchup": f"{g['away']} @ {g['home']}", "role": "Away"})
        travel_rows.append({**hm_sc, "game_id": g["game_id"], "matchup": f"{g['away']} @ {g['home']}", "role": "Home"})
        proj = project_game(
            game=g,
            team_stats=team_stats["teams"],
            standings_map=standings_map,
            baselines=baselines,
            pinned_hca=pinned_hca,
            luck_map=luck_map,
            away_sched=aw_sc,
            home_sched=hm_sc,
            kalshi_event=kal_by_event[g["kalshi_event"]],
            injury_summary_away=team_rot_summary(g["away"]),
            injury_summary_home=team_rot_summary(g["home"]),
            w_model_oos=None,  # No archived OOS log-loss history yet
        )
        projections.append(proj)

    # Jump detection across all 3 chart granularities
    min_ctx = kalshi_series["minutes_candles"]["context_links"]["pbp"]
    jumps = {
        "seconds": detect_price_jumps(kalshi_series["seconds_trades"]["points"], threshold=0.10, context_url=kalshi_series["seconds_trades"]["source_url"], context_label="Kalshi trade tape"),
        "minutes": detect_price_jumps(kalshi_series["minutes_candles"]["points"], threshold=0.10, context_url=min_ctx, context_label="NBA.com SAS@CLE play-by-play (context only)"),
        "hours": detect_price_jumps(kalshi_series["hours_candles"]["points"], threshold=0.10, context_url=kalshi_series["hours_candles"]["source_url"], context_label="Kalshi hourly candles"),
    }

    # Strategy validation leaderboard (N=0 OOS honestly evaluated)
    leaderboard = [
        evaluate_strategy_gates(pr["spec"], oos_rows=[], prereg_sha256=pr["sha256"], folds_completed=0, fdr_q=None)
        for pr in preregs
    ]

    # Tamper-evident ledger: frozen pre-registrations + pre-tip projection snapshots (0 bets!)
    ledger_entries = []
    for pr in preregs:
        ledger_entries.append(
            create_ledger_entry(
                entry_id=f"PREREG-{pr['spec']['strategy_id']}-v{pr['spec']['version']}",
                kind="preregistration",
                surface="preregistration",
                payload=pr["spec"],
                published_utc=pr["spec"]["frozen_utc"],
                source_url=pr["spec"]["source_url"],
                tip_utc=None,
            )
        )
    for proj in projections:
        compact_payload = {
            "surface": "projection",
            "game_id": proj["game_id"],
            "matchup": proj["matchup"],
            "tip_utc": proj["tip_utc"],
            "est_a_p_home": proj["est_a"]["p_home"],
            "est_b_p_home": proj["est_b"]["p_home"],
            "disagreement_prob": proj["disagreement_prob"],
            "total_ppp": proj["est_a"]["total_ppp"],
            "market_home_devig": proj["market_home_devig"],
            "hca_points_pinned": pinned_hca["hca_points_pinned"],
            "injury_revision": inj_latest["metadata"]["report_id"],
        }
        ledger_entries.append(
            create_ledger_entry(
                entry_id=f"PROJ-20261216-{proj['away']}{proj['home']}",
                kind="projection_snapshot",
                surface="projection",
                payload=compact_payload,
                published_utc="2026-12-16T06:58:00Z",
                source_url=proj["nba_url"],
                tip_utc=proj["tip_utc"],
            )
        )

    ledger = {
        "schema_version": "1.0",
        "generated_utc": reference_utc,
        "hash_algorithm": "SHA-256 over canonical ASCII JSON (sort_keys=True, separators=(',',':'))",
        "settlement_policy": "Official NBA.com game_status == 3 (Final) ONLY. Kalshi demo finalized status is never trusted without official NBA final corroboration.",
        "bet_entries_count": 0,
        "entries": ledger_entries,
    }
    ledger_check = verify_ledger(ledger)
    assert ledger_check["ok"], f"Ledger verification failed: {ledger_check}"

    # Review items (all irregularities, unverified fields, and open decision questions)
    luck_outliers = sorted([v for v in luck_map.values() if v["outside_noise_band"]], key=lambda x: abs(x["luck_z"]), reverse=True)
    outlier_str = ", ".join(f"{o['tricode']} (z={o['luck_z']:+.2f}, {o['actual_w']}-{o['gp']-o['actual_w']} vs {o['expected_w']:.1f} exp)" for o in luck_outliers) or "None"

    review_items = [
        ("CRITICAL", "Security", "Kalshi demo Ed25519 private key pasted in prompt", "Revoke & rotate key ID 6a77cab2-a10a-41ff-a364-14c9a32fee8d immediately; store the replacement solely in GitHub Actions secrets / local env vars.", "Confirm new key ID in Kalshi demo dashboard and delete old key. Private key is NOT committed anywhere in Zencoryx2.", "https://docs.kalshi.com/getting_started/api_keys"),
        ("HIGH", "Data anomaly", "Kalshi demo sandbox finalized future Dec 17 NBA markets early", "KXNBAGAME-26DEC17PORIND-IND and KXNBAGAME-26DEC17ATLDEN-DEN show status=finalized on 2026-12-15T01:17Z (~3 days before tip). Demo settlement cannot be trusted as ground truth.", "pipeline/ledger.py strictly requires official NBA.com game_status == 3 before settling; cross-check against prod API before any paper PnL report.", "https://demo-api.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=settled&limit=10"),
        ("HIGH", "Validation gate", "Zero archived out-of-sample (OOS) historical pre-tip closing lines (N=0)", "Cannot fit OOS log-loss blend weight w_model, measure bootstrap ROI CI, run permutation/FDR tests, or calibrate prior weights (sigma=12, fatigue priors).", "Run refresh-data.yml continuously across >= 5 walk-forward folds (>= 100-150 games) logging pre-tip Kalshi orderbooks, injury PDFs, and official NBA finals.", "https://docs.kalshi.com/"),
        ("HIGH", "Model calibration", "Parlay correlation rho is unmeasured", "Gaussian-copula parlay pricing requires >= 200 paired historical game/prop outcomes to estimate rho_hat and SE. Default rho is left blank (never invented).", "Accumulate paired KXNBAGAME + KXNBATOTAL outcomes from official finals and Kalshi candlestick history, then compute rho_hat via pipeline/models.py.", "https://docs.kalshi.com/"),
        ("MEDIUM", "Injuries", "CLE & SAS Dec 16 injury reports NOT YET SUBMITTED at 01:30 AM ET", "Both teams played 2026-12-15 (back-to-back); per NBA 2026-27 rules, B2B reports are due 1:00 p.m. local time on game day.", "Re-fetch after 1:00 p.m. ET (18:00 UTC) and diff against 01:30 AM ET before any decision on CLE@ORL or SAS@TOR.", "https://www.nba.com/players/injury-report"),
        ("MEDIUM", "Live game", "DEN 115 @ POR 103 was in progress (Q4 2:45) at snapshot capture", "Game 0022600367 had gameStatus=2 at 2026-12-16 01:44:56 ET and is excluded from standings, team stats, and settlement.", "Re-run refresh-data.yml after the game reaches gameStatus=3 (Final) to update standings and lock the official result.", "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json"),
        ("MEDIUM", "Coverage gap", "27 of 30 teams missing full top-8 season minutes data", "Only LAL, MIN, and ORL (the two highest-profile injury games) have verified full top-12 player MPG tables. Other 27 teams show injury counts only.", "Extend pipeline/ingest.py to fetch all 30 TeamIDs from NBA.com players/traditional in GitHub Actions (where outbound egress is unrestricted).", "https://www.nba.com/stats/players/traditional"),
        ("MEDIUM", "Coverage gap", "Per-player game logs fetched for 5 of 114 injury-report entries", "Full recent logs fetched for Dončić, F. Wagner, A. Edwards, Cunningham, and Haliburton. Remaining listed players' logs are blank/unfetched.", "Schedule a batched player boxscore job in GitHub Actions for every non-G-League player appearing on the daily injury PDF.", "https://www.nba.com/stats/players/boxscores"),
        ("MEDIUM", "Coverage gap", "Dec 12–14 games missing quarter-by-quarter linescores", "Final scores and W/L are verified for all 25 Dec 12–14 games, while quarter arrays are left null (only Dec 15 live scoreboard/boxscore was fetched).", "Fetch per-game boxscore JSONs from cdn.nba.com/static/json/liveData/boxscore/boxscore_{gameId}.json to populate Q1–Q4.", "https://www.nba.com/games?date=2026-12-14"),
        ("MEDIUM", "Secondary source", "Arena coordinates come from Wikipedia/MapsMaker, not NBA.com", "NBA.com does not publish a lat/lon API. Coordinates include Intuit Dome (LAC, 33.9451, -118.3431). 2026-27 naming-rights updates for PHI and PHX need confirmation.", "Spot-check arena addresses on each team's official NBA.com venue/event-details page; great-circle distances remain valid for physical venue locations.", "https://en.wikipedia.org/wiki/List_of_National_Basketball_Association_arenas"),
        ("MEDIUM", "Statistical flag", f"Teams outside 95% Pythagorean luck noise band (|z| > 1.96)", f"Current outliers: {outlier_str}. Bet-surface gating refuses strategies leaning on any team outside |z| <= 1.96.", "Monitor whether point differential catches up to W-L record; keep luck_gate_blocked enforced inside STRAT-001 through STRAT-004.", "https://www.nba.com/standings"),
        ("LOW", "Truncation", "Two sample Kalshi quotes derived via exact binary NO complement", "During refresh of KXNBATOTAL and KXNFLGAME, chunk-0 output truncated before yes_ask_dollars on KXNBATOTAL-26DEC16CLEORL-240 and KXNFLGAME-26DEC27TBATL-ATL. Both are tagged derived_from_no_complement=true (yes_bid=1-no_ask, yes_ask=1-no_bid); unreturned sizes/volume are left null.", "Re-fetch those individual tickers by exact ticker query if full volume/sizes are required.", "https://docs.kalshi.com/"),
        ("LOW", "PDF text", "PDF spelling discrepancy between 01:15 AM and 01:30 AM ET reports", "MIL two-way player appeared as 'Markovic, Bogojlub' in 01:15 AM ET PDF and 'Markovic, Bogoljub' in 01:30 AM ET PDF (0 substantive status changes). Also 'Champagne, Justin' (WAS) appears verbatim in PDF.", "pipeline/injuries.py fuzzy-matches >= 0.85 similarity spelling diffs on the same team/status so OCR/typo fixes do not trigger false injury alerts.", "https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-12-16_01_30AM.pdf"),
        ("LOW", "Access wall", "Kalshi Pro Canvas (pro.kalshi.com/canvas) requires login", "https://pro.kalshi.com/canvas redirects to /login?redirect=%2Fcanvas and could not be inspected publicly.", "Provide screenshots/preferences if specific Pro Canvas widgets beyond multi-timeframe chart, depth ladder, and topic grouping are desired.", "https://pro.kalshi.com/canvas"),
        ("LOW", "Infrastructure", "Duplicate GitHub Pages build setup (legacy + Actions)", "Repo Pages build_type is 'legacy' (main /) while .github/workflows/pages.yml also deploys on push to main, which can trigger concurrent runs.", "Switch GitHub Pages Source to 'GitHub Actions' in repo Settings -> Pages (requires repo admin UI; not changed automatically).", "https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site"),
        ("LOW", "Permissions", "GitHub CLI integration cannot read repository secrets (HTTP 403)", "`gh secret list` returned HTTP 403 (Resource not accessible by integration), so presence of rotated Kalshi demo secrets could not be verified automatically.", "Repo owner must confirm KALSHI_DEMO_KEY_ID and KALSHI_DEMO_PRIVATE_KEY_PEM are set in Settings -> Secrets and variables -> Actions.", "https://docs.github.com/en/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions"),
        ("HIGH", "Repo audit", "PR #25 merged fabricated Dec 16 matchups, hardcoded 58.2% HCA & synthetic P&L", "On origin/main (PR #25, arena/d42f622d-zencoryx2), src/nba_pipeline.py / src/kalshi_sim_engine.py / data/dashboard_data.json / tests/test_nba_pipeline.py reference non-existent Dec 16 tickers KXNBAGAME-26DEC16-BOSCLE-BOS and MEMNYK (game ID 0022600412; real Dec 16 games are WAS@BOS, CLE@ORL, MIA@MEM, NYK@NOP), hardcoded 58.2% HCA (+2.85 pts vs verified 194/380 = 51.05%), and synthetic $10,345 (+3.45%) equity.", "Preserved untouched per parallel-session ownership rules and logged in COORDINATION.md for the integration owner to remove or quarantine.", "https://www.nba.com/games?date=2026-12-16"),
        ("HIGH", "Repo audit", "PR #25 unused `import pytest` fails unittest discovery on main", "tests/test_nba_pipeline.py:2 imports pytest without using it, causing `python3 -m unittest discover -s tests -v` in Tests and site checks (run 49740661858) to fail when pytest is not installed.", "Logged in COORDINATION.md for the root tests/ owner to remove the unused import or install pytest in tests.yml/validate.yml.", "https://github.com/itchywonton558-del/Zencoryx2/pull/25"),
        ("LOW", "Repo audit", "Root review.html:78 Markovic typo-fix revision timestamp discrepancy", "Root review.html:78 states Markovic, Bogojlub was fixed in the 01:15 AM ET PDF. Direct re-fetch of Injury-Report_2026-12-16_01_15AM.pdf (chunk 1) shows Markovic, Bogojlub was still present at 01:15 AM ET and corrected to Markovic, Bogoljub in 01:30 AM ET.", "Logged in COORDINATION.md for the root review.html owner; evidence/injuries.html accurately displays the 01:15 -> 01:30 AM ET spelling diff.", "https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-12-16_01_15AM.pdf"),
        ("LOW", "Scope tension", "GitHub-only instruction vs connected-tools list", "Prompt requests 'Use only github for these sessions' while also referencing Vercel, Supabase, Linear, Notion, Google Docs, and Google Sheets. Vercel connector is enabled (linked to Zencoryx1); the other 5 are disconnected.", "Kept all execution/storage on GitHub only; Zencoryx1 Vercel projects were left untouched. See suggestions.html for the full Connected Tools matrix.", "https://github.com/itchywonton558-del/Zencoryx2"),
    ]

    # Connected tools matrix
    connected_tools = [
        ("GitHub", "Enabled (CLI)", "Active via `git` and `gh` CLI; hosts repo, PRs, Actions workflows, and GitHub Pages. (`github` MCP connector slug is unsupported, handled directly via CLI.)", "`gh secret list` returns HTTP 403 for the sandbox integration token; raw NBA PDF archiving runs in Actions rather than sandbox bash.", "Add rotated Kalshi demo key to Actions secrets and optionally switch Pages source to GitHub Actions.", "https://github.com/itchywonton558-del/Zencoryx2"),
        ("Vercel", "Enabled (Untouched)", "Connector verified enabled (account `itchywonton558-6749`). Visible projects (`zencoryx-kalshi-api`, `zencoryx1-kalshi-relay`, `zencoryx-kalshi-demo`) belong to `Zencoryx1` (plus `zencoryx-demo-exec`).", "Left untouched to honor 'Use only github for these sessions' and avoid modifying `Zencoryx1`. `list_projects` output was middle-truncated, so a full project count was not claimed.", "Only create a `Zencoryx2` read-only relay if you later relax the GitHub-only rule and need CORS-free live browser polling/WebSockets.", "https://vercel.com/docs"),
        ("Supabase", "Disconnected", "Checked via `list_connector_tools`; not connected to this conversation.", "Cannot persist high-frequency orderbook ticks, historical closing lines, or multi-season SQL tables remotely.", "Use versioned JSON/Parquet snapshots in GitHub for now, or connect Supabase later for Postgres time-series storage.", "https://supabase.com/docs"),
        ("Linear", "Disconnected", "Checked via `list_connector_tools`; not connected to this conversation.", "Cannot auto-create issue tickets for review items or broken provenance gates.", "Track open tasks in `COORDINATION.md` and GitHub Issues, or connect Linear to sync high-severity review items.", "https://linear.app/docs"),
        ("Notion", "Disconnected", "Checked via `list_connector_tools`; not connected to this conversation.", "Cannot push strategy pre-registrations or daily post-mortems to a Notion wiki.", "Store immutable pre-registrations as SHA-256-hashed JSON files in `data/preregistrations/`.", "https://developers.notion.com/"),
        ("Google Docs", "Disconnected", "Checked via `list_connector_tools`; not connected to this conversation.", "Cannot generate narrative executive memos inside Google Drive.", "Use `index.html`, `review.html`, and `README.md` as the version-controlled narrative record.", "https://developers.google.com/docs/api"),
        ("Google Sheets", "Disconnected", "Checked via `list_connector_tools`; not connected to this conversation.", "Cannot push live ledger rows into a spreadsheet automatically.", "Consume `data/ledger.json` and `data/generated/dashboard.json` directly, or add a scheduled CSV export workflow on GitHub.", "https://developers.google.com/sheets/api"),
    ]

    return {
        "built_utc": reference_utc,
        "gates": gates,
        "pinned_hca": pinned_hca,
        "baselines": baselines,
        "standings": standings,
        "team_stats": team_stats,
        "arenas": arenas,
        "schedule": schedule,
        "luck_map": luck_map,
        "inj_manifest": inj_manifest,
        "inj_latest": inj_latest,
        "inj_prev": inj_prev,
        "inj_diff": inj_diff,
        "rotations_raw": rotations_raw,
        "rotations_adj": rotations_adj,
        "player_logs": player_logs,
        "kalshi": kalshi,
        "kalshi_series": kalshi_series,
        "jumps": jumps,
        "travel_rows": travel_rows,
        "preregs": preregs,
        "leaderboard": leaderboard,
        "ledger": ledger,
        "ledger_check": ledger_check,
        "review_items": review_items,
        "connected_tools": connected_tools,
        "surfaces": {
            "projection": {
                "surface": "projection",
                "safe_to_publish": True,
                "is_bet_recommendation": False,
                "slate_date": "2026-12-16",
                "count": len(projections),
                "games": projections,
            },
            "bet": {
                "surface": "bet",
                "safe_to_publish": False,
                "is_bet_recommendation": True,
                "eligible_strategies": 0,
                "count": 0,
                "reason_blocked": "0 of 4 strategies pass all 6 validation gates (N=0 archived out-of-sample pre-tip closing-line observations; rotated Kalshi demo key not connected; B2B injury reports for CLE/SAS pending).",
                "picks": [],
            },
        },
    }


def render_index(d: dict[str, Any]) -> str:
    hca = d["pinned_hca"]
    gates_pass = sum(1 for g in d["gates"] if g["status"] == "PASS")
    gates_warn = sum(1 for g in d["gates"] if g["status"] == "WARN")
    projs = d["surfaces"]["projection"]["games"]
    total_vol = sum(e["home_market"]["volume"] + e["away_market"]["volume"] for e in d["kalshi"]["nba_dec16_events"])

    # Quick preview of top 6 Dec 16 games by volume
    vol_map = {e["event_ticker"]: e["home_market"]["volume"] + e["away_market"]["volume"] for e in d["kalshi"]["nba_dec16_events"]}
    top_games = sorted(projs, key=lambda p: vol_map[p["kalshi_event"]], reverse=True)[:6]
    preview_rows = []
    for p in top_games:
        preview_rows.append(
            f"<tr>"
            f'<td><div class="cell-main">{esc(p["matchup"])}</div><div class="cell-sub">{esc(p["tip_et"])}</div></td>'
            f'<td class="num"><strong>{fmt_pct(p["disagreement_prob"])}</strong> {status_tag(p["disagreement_level"])}</td>'
            f'<td class="num">{fmt_pct(p["blend_unweighted_home"])}</td>'
            f'<td class="num">{fmt_pct(p["market_home_devig"])}</td>'
            f'<td class="num">{p["est_a"]["total_ppp"]:.1f}</td>'
            f'<td>{ext_link(p["nba_url"], "NBA")} · {ext_link(p["kalshi_url"], "Kalshi")}</td>'
            f"</tr>"
        )

    body = f"""
    <div class="callout callout-red">
      <strong>Immediate security action required — rotate exposed Kalshi demo API key</strong>
      <p>A Kalshi demo Ed25519 private key (key ID <span class="mono">6a77cab2-a10a-41ff-a364-14c9a32fee8d</span>) was pasted in the session prompt. Treat it as compromised, revoke and rotate it immediately in Kalshi Demo, and store the new key strictly in environment variables / GitHub Actions secrets. No private key is committed anywhere in this repository. {ext_link("https://docs.kalshi.com/getting_started/api_keys", "Kalshi API key docs →")}</p>
    </div>

    <section class="hero">
      <span class="badge badge-green">2026-27 NBA Season · Dec 16, 2026 Slate</span>
      <span class="badge badge-neutral">0 Gated Bets Published</span>
      <h1>Evidence-First NBA Decision Lab &amp; Kalshi Demo Tracker</h1>
      <p class="lead">Transparent line origination, strategy pre-registration, tamper-evident SHA-256 pre-tip logging, and official Kalshi Trade API v2 tracking. Projections are strictly separated from gated bet recommendations, and every table row links directly to its official source.</p>
      <div class="hero-meta">
        <span><strong>NBA snapshot:</strong> 2026-12-16 06:47 UTC (381 completed games)</span>
        <span><strong>Injury PDF revision:</strong> 2026-12-16 01:30 AM ET (06:30 UTC)</span>
        <span><strong>Kalshi prod snapshot:</strong> 2026-12-16 06:48–06:55 UTC</span>
        <span><strong>Demo exchange:</strong> active &amp; trading</span>
      </div>
    </section>

    <section class="kpi-grid" aria-label="Headline metrics">
      <div class="kpi">
        <div class="kpi-label">Dec 16 Slate (Projections)</div>
        <div class="kpi-value">13 games</div>
        <div class="kpi-sub">Matched 1:1 with Kalshi <span class="mono">KXNBAGAME</span> · {fmt_num(total_vol)} contracts vol</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Gated Bet Surface</div>
        <div class="kpi-value">0 picks</div>
        <div class="kpi-sub">0/4 strategies pass all 6 validation gates (<span class="mono">N=0</span> OOS history)</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Pinned Home-Court Adv.</div>
        <div class="kpi-value">{fmt_pct(hca["home_win_rate"], 2)}</div>
        <div class="kpi-sub">{hca["home_w"]}–{hca["home_l"]} non-neutral ({fmt_signed(hca["hca_points_pinned"], 2)} pts) · not freely fitted</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Provenance &amp; Review</div>
        <div class="kpi-value">{gates_pass} PASS · {gates_warn} WARN</div>
        <div class="kpi-sub">0 FAIL · {len(d["review_items"])} items logged on <a href="review.html">Flagged for review</a></div>
      </div>
    </section>

    <div class="callout callout-amber">
      <strong>Critical data finding — Kalshi demo sandbox settled future Dec 17 games early</strong>
      <p>While auditing <span class="mono">demo-api.kalshi.co</span>, two scheduled Dec 17 NBA markets (<span class="mono">KXNBAGAME-26DEC17PORIND-IND</span> and <span class="mono">KXNBAGAME-26DEC17ATLDEN-DEN</span>) appeared as <strong>finalized</strong> on 2026-12-15 at 01:17 UTC — nearly 3 days before tip-off. Accordingly, our settlement guard (<code>pipeline/ledger.py</code>) blocks demo-only settlement and accepts <strong>official NBA.com Final (<span class="mono">game_status == 3</span>)</strong> scores exclusively. <a href="markets.html">Inspect anomaly →</a></p>
    </div>

    <section class="grid-2">
      <div class="card">
        <div class="card-head">
          <h2>Executive Summary</h2>
          <span class="badge badge-blue">Status: Research Phase</span>
        </div>
        <ul class="clean-list">
          <li><strong>Verified data ingested:</strong> Full 30-team 2026-27 NBA standings, Traditional/Opponent/Advanced team stats, Dec 12–17 schedules, 114 verbatim entries from the 01:30 AM ET injury PDF (diffed vs 01:15 AM ET: <strong>0 status changes</strong>), and all 13 Dec 16 Kalshi game-winner markets plus orderbooks, trades, and candlesticks.</li>
          <li><strong>Measured HCA is unusually flat:</strong> Across 380 non-neutral games in 2026-27, home teams are <strong>{hca["home_w"]}–{hca["home_l"]} ({fmt_pct(hca["home_win_rate"], 2)}, 95% Wilson CI {fmt_pct(hca["ci_low"])}–{fmt_pct(hca["ci_high"])})</strong>, pinning HCA at just <strong>{fmt_signed(hca["hca_points_pinned"], 2)} pts</strong> rather than a freely fitted ~+3 pts.</li>
          <li><strong>Tamper-evident ledger initialized:</strong> {d["ledger_check"]["total_entries"]} SHA-256 canonical hashes recorded (4 frozen pre-registrations + 13 pre-tip Dec 16 projection snapshots, hashed &gt;17 hours before tip). <strong>0 bet hashes</strong> emitted.</li>
          <li><strong>Why 0 bets are published:</strong> Zero archived historical pre-tip closing-line and injury-revision rows exist yet (<span class="mono">N=0</span> OOS). Until the scheduled pipeline records &ge; 5 walk-forward folds and clears all 6 gates, the bet surface stays locked at zero.</li>
        </ul>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>Strict Surface Separation</h2>
          <span class="badge badge-neutral">Contract Enforced</span>
        </div>
        <p class="card-sub">Projections and bets live on separate routes, separate JSON keys (<code>surfaces.projection</code> vs <code>surfaces.bet</code>), and separate ledger tags. They are never merged.</p>
        <div class="grid-2" style="gap:12px; margin-bottom:0;">
          <a class="link-card" href="projection.html" style="border-color:var(--mint-border); background:#f8fcf9;">
            <span class="badge badge-green">Projection · Safe Now</span>
            <h3 style="margin-top:8px;">13 Dec 16 Matchups</h3>
            <p>Two independent estimators, headline disagreement first, possessions&times;PPP totals, rotation availability column, and Kalshi reference mid.</p>
          </a>
          <a class="link-card" href="bet.html" style="border-color:var(--amber-border); background:#fffcf4;">
            <span class="badge badge-amber">Bet · Gated (0)</span>
            <h3 style="margin-top:8px;">0 Eligible Picks</h3>
            <p>Requires passing all 6 validation gates + luck-band check + rotated demo key. Houses the 6-gate release checklist and demo portfolio tracker.</p>
          </a>
        </div>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <h2>Most-Active Dec 16 Projection Preview (Not Bets)</h2>
        <a class="btn btn-sm" href="projection.html">View all 13 games →</a>
      </div>
      <p class="card-sub">Sorted by combined Kalshi production volume. Headline signal is <strong>|Est A &minus; Est B| disagreement</strong>; unweighted blend sits underneath for transparency only.</p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Matchup (ET)</th>
              <th class="num">Headline Disagreement</th>
              <th class="num">Unweighted Blend (Home)</th>
              <th class="num">Kalshi Devig Mid (Home)</th>
              <th class="num">Total (Poss&times;PPP)</th>
              <th>Official Sources</th>
            </tr>
          </thead>
          <tbody>
            {"".join(preview_rows)}
          </tbody>
        </table>
      </div>
    </section>

    <section class="grid-3">
      <a class="link-card" href="markets.html">
        <span class="badge badge-blue">Kalshi Live</span>
        <h3 style="margin-top:8px;">Markets &amp; Jump Chart</h3>
        <p>Seconds / Minutes / Hours SVG price chart, 5 real &ge;$0.10 Q4 jumps on SAS@CLE, 10-level depth ladders, and separated NFL/NBA topics.</p>
      </a>
      <a class="link-card" href="injuries.html">
        <span class="badge badge-amber">01:30 AM ET PDF</span>
        <h3 style="margin-top:8px;">Injuries &amp; Rotations</h3>
        <p>114 official entries, 15-min diff (0 status changes), interactive top-8 minutes redistribution for LAL/MIN/ORL, and 5 player game logs.</p>
      </a>
      <a class="link-card" href="strategy.html">
        <span class="badge badge-neutral">4 Frozen Specs</span>
        <h3 style="margin-top:8px;">Strategy Lab &amp; Parlays</h3>
        <p>6-gate leaderboard, skill-vs-luck FDR harness, critique notes, and Gaussian-copula parlay calculator (measured &rho; vs naive product).</p>
      </a>
      <a class="link-card" href="standings.html">
        <span class="badge badge-green">30 Teams</span>
        <h3 style="margin-top:8px;">Standings, Luck &amp; Travel</h3>
        <p>Pinned HCA, Pythagorean luck z-score noise-band gate (flagging outliers), and Dec 16 B2B / 3-in-4 / Haversine travel distances.</p>
      </a>
      <a class="link-card" href="ledger.html">
        <span class="badge badge-green">{d["ledger_check"]["total_entries"]} SHA-256 Hashes</span>
        <h3 style="margin-top:8px;">Ledger &amp; Results</h3>
        <p>In-browser WebCrypto SHA-256 hash verification, frozen pre-registrations, and official Dec 12–15 scores (with Q1–Q4 on Dec 15).</p>
      </a>
      <a class="link-card" href="suggestions.html">
        <span class="badge badge-neutral">7 Tools Audited</span>
        <h3 style="margin-top:8px;">Suggestions &amp; Tools</h3>
        <p>Connected-tools status matrix (GitHub, Vercel, Supabase, Linear, Notion, Docs, Sheets), live-UX ideas, chart simplification, and open questions.</p>
      </a>
    </section>
    """
    return page_shell("index.html", "Overview", "Evidence-first NBA line origination and Kalshi demo tracking dashboard.", body, built_utc=d["built_utc"])


def render_projection(d: dict[str, Any]) -> str:
    projs = d["surfaces"]["projection"]["games"]
    hca = d["pinned_hca"]
    rows = []
    tot_rows = []
    for p in projs:
        ea, eb = p["est_a"], p["est_b"]
        aw_s, hm_s = p["away_sched"], p["home_sched"]
        def sched_badge(sc: dict[str, Any], code: str) -> str:
            bits = []
            if sc["is_b2b"]:
                bits.append('<span class="tag tag-red">B2B</span>')
            elif sc["rest_days"] is not None:
                bits.append(f'{sc["rest_days"]}d')
            if sc["is_3_in_4"]:
                bits.append('<span class="tag tag-amber">3-in-4</span>')
            mi = f' · {sc["travel_miles"]:.0f}mi' if sc["travel_miles"] else ""
            return f'<div><strong>{code}</strong>: {" ".join(bits)}{mi}</div>'

        luck_cell = (
            f'<div class="cell-sub">{p["away"]}: z={p["away_luck"]["luck_z"]:+.2f}</div>'
            f'<div class="cell-sub">{p["home"]}: z={p["home_luck"]["luck_z"]:+.2f}</div>'
            + (status_tag("BLOCKED") if p["luck_gate_blocked"] else status_tag("IN BAND"))
        )
        rot_cell = (
            f'<div class="cell-sub"><strong>{p["away"]}:</strong> {esc(p["rotation_away"]["label"])}</div>'
            f'<div class="cell-sub"><strong>{p["home"]}:</strong> {esc(p["rotation_home"]["label"])}</div>'
        )
        rows.append(
            f"<tr>"
            f'<td><div class="cell-main">{esc(p["matchup"])}</div><div class="cell-sub">{esc(p["tip_et"])} · {esc(p["game_id"])}</div></td>'
            f'<td class="num" data-val="{p["disagreement_prob"]}"><strong>{fmt_pct(p["disagreement_prob"])}</strong><div class="cell-sub">{p["disagreement_pts"]:.1f} pts · {esc(p["disagreement_level"])}</div></td>'
            f'<td class="num" data-val="{ea["p_home"]}">{fmt_pct(ea["p_home"])}<div class="cell-sub">{p["home"]} {fmt_signed(ea["margin_home"], 1)}</div></td>'
            f'<td class="num" data-val="{eb["p_home"]}">{fmt_pct(eb["p_home"])}<div class="cell-sub">{p["home"]} {fmt_signed(eb["margin_home"], 1)}</div></td>'
            f'<td class="num" data-val="{p["blend_unweighted_home"]}"><strong>{fmt_pct(p["blend_unweighted_home"])}</strong><div class="cell-sub">Anchored: blank (N=0 OOS)</div></td>'
            f'<td class="num" data-val="{p["market_home_devig"]}">{fmt_pct(p["market_home_devig"])}<div class="cell-sub">bid/ask {fmt_dollar(p["market_home_bid"])}/{fmt_dollar(p["market_home_ask"])}</div></td>'
            f"<td>{rot_cell}</td>"
            f'<td class="cell-sub">{sched_badge(aw_s, p["away"])}{sched_badge(hm_s, p["home"])}</td>'
            f"<td>{luck_cell}</td>"
            f'<td>{ext_link(p["nba_url"], "NBA")}<br>{ext_link(p["kalshi_url"], "Kalshi")}</td>'
            f"</tr>"
        )
        gf = p["game_flow"]
        tot_rows.append(
            f"<tr>"
            f'<td class="cell-main">{esc(p["matchup"])}</td>'
            f'<td class="num">{ea["exp_poss"]:.2f}</td>'
            f'<td class="num">{ea["away_ppp"]:.3f}</td>'
            f'<td class="num">{ea["home_ppp"]:.3f}</td>'
            f'<td class="num">{ea["away_pts"]:.1f} – {ea["home_pts"]:.1f}</td>'
            f'<td class="num"><strong>{ea["total_ppp"]:.1f}</strong></td>'
            f'<td class="num">{ea["total_naive_avg"]:.1f}</td>'
            f'<td class="num">{fmt_signed(ea["total_diff_vs_naive"], 1)}</td>'
            f'<td>{esc(gf["pace_tag"])} pace · OREB {fmt_signed(gf["oreb_edge_home"], 1)} · TOV {fmt_signed(gf["tov_pressure_home"], 1)}</td>'
            f'<td>{ext_link(p["nba_url"], "NBA game")}</td>'
            f"</tr>"
        )

    body = f"""
    <section class="hero">
      <span class="badge badge-green">Projection Surface · Safe to Publish Now</span>
      <span class="badge badge-neutral">Not Bet Recommendations</span>
      <h1>Dec 16, 2026 Projection Board</h1>
      <p class="lead">Every matchup shows <strong>two independent estimators</strong> with their absolute <strong>disagreement as the primary headline confidence signal</strong>, and the unweighted blend underneath. Market-anchored blend is intentionally left blank because out-of-sample log-loss weight <span class="mono">w_model</span> cannot be fitted with <span class="mono">N=0</span> historical observations. For gated wagers, see <a href="bet.html">Bet (0)</a>.</p>
      <div class="hero-meta">
        <span><strong>Pinned HCA:</strong> {fmt_signed(hca["hca_points_pinned"], 2)} pts ({hca["home_w"]}–{hca["home_l"]}, {fmt_pct(hca["home_win_rate"], 2)})</span>
        <span><strong>League avg OffRtg:</strong> {d["baselines"]["avg_off_rtg"]:.2f}</span>
        <span><strong>League avg Pace:</strong> {d["baselines"]["avg_pace"]:.2f}</span>
        <span><strong>Injury report:</strong> 2026-12-16 01:30 AM ET (CLE &amp; SAS pending B2B)</span>
      </div>
    </section>

    <div class="callout callout-blue">
      <strong>Important transparency note on priors</strong>
      <p>Estimator A uses <code>margin_sigma = 12.0</code> (standard NBA prior, not yet OOS-fitted). Estimator B uses offensive Four Factors (eFG%, TOV%, OREB%, FT/FGA) + Beta(4,4) home/road splits + uncalibrated schedule priors (B2B &minus;1.5, 3-in-4 &minus;0.8, travel &ge;1,500 mi &minus;0.5), which makes it intentionally more conservative on sharp defensive mismatches. Neither estimator adjusts for individual player injuries yet — inspect the dedicated <strong>Rotation Availability</strong> column before interpreting any number (e.g., SAS @ TOR, CLE @ ORL, LAL @ MIN).</p>
    </div>

    <section class="card">
      <div class="card-head">
        <h2>Game-Winner Projections (Click Headers to Sort)</h2>
        <div class="controls" style="margin:0;">
          <input class="input" type="search" placeholder="Filter team (e.g. LAL, BOS)..." data-filter-table="proj-table" data-filter-kind="text" aria-label="Filter projections">
        </div>
      </div>
      <div class="table-wrap">
        <table id="proj-table">
          <thead>
            <tr>
              <th data-sort="text">Matchup</th>
              <th class="num" data-sort="num">Disagreement |A&minus;B|</th>
              <th class="num" data-sort="num">Est A: Poss&times;PPP (H)</th>
              <th class="num" data-sort="num">Est B: 4F+Split (H)</th>
              <th class="num" data-sort="num">Blend (H)</th>
              <th class="num" data-sort="num">Kalshi Mid (H)</th>
              <th>Rotation Availability</th>
              <th>Rest &amp; Travel</th>
              <th>Luck Band (|z|&le;1.96)</th>
              <th>Sources</th>
            </tr>
          </thead>
          <tbody>
            {"".join(rows)}
          </tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <h2>Totals Model: Possessions &times; Points-Per-Possession</h2>
        <span class="badge badge-neutral">Not Average of Team Scoring Averages</span>
      </div>
      <p class="card-sub">Expected possessions = <code>(Pace_away &times; Pace_home) / League_Pace</code>. Each team's PPP = <code>(OffRtg + Opp_DefRtg &minus; League_Rtg) / 100</code>. The naive average of team scoring averages is printed strictly beside it for contrast.</p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Matchup</th>
              <th class="num">Exp. Poss</th>
              <th class="num">Away PPP</th>
              <th class="num">Home PPP</th>
              <th class="num">Projected Score (A–H)</th>
              <th class="num">Total (Poss&times;PPP)</th>
              <th class="num">Naive Scoring Avg</th>
              <th class="num">Diff</th>
              <th>Game Flow Profile</th>
              <th>Source</th>
            </tr>
          </thead>
          <tbody>
            {"".join(tot_rows)}
          </tbody>
        </table>
      </div>
    </section>
    """
    return page_shell("projection.html", "Projection Board", "Dec 16, 2026 NBA dual-estimator projection surface (not bet recommendations).", body, built_utc=d["built_utc"])


def render_bet(d: dict[str, Any]) -> str:
    gate_rows = [
        ("G1", "Frozen Pre-Registration", "PASS (4/4)", "All 4 strategies frozen with canonical SHA-256 digests prior to first bet.", "https://github.com/itchywonton558-del/Zencoryx2"),
        ("G2", "Chronological Walk-Forward OOS Sample", "FAIL (0/4)", "Requires >= 100–150 settled bets across >= 5 chronological folds. Current archived OOS sample: N = 0.", "https://www.nba.com/schedule"),
        ("G3", "Beats Closing-Line Market Log-Loss", "FAIL (0/4)", "Requires model OOS log-loss < devigged Kalshi closing-line log-loss. Unmeasured until OOS archive builds.", "https://docs.kalshi.com/"),
        ("G4", "Positive Net ROI (Bootstrap 95% CI > 0)", "FAIL (0/4)", "Evaluated net of Kalshi fees, bid/ask spread, and orderbook slippage.", "https://docs.kalshi.com/"),
        ("G5", "Multiple-Testing FDR (q <= 0.05)", "FAIL (0/4)", "Benjamini-Hochberg adjustment across all tested strategies plus sign-flip permutation test.", "https://github.com/itchywonton558-del/Zencoryx2"),
        ("G6", "No Luck-Band Leakage & Clean Settlement", "FAIL (0/4)", "Refuses strategies leaning on any team with |z| > 1.96; settles solely on NBA.com game_status == 3.", "https://www.nba.com/standings"),
        ("G7", "Rotated Demo Key & Execution Opt-In", "BLOCKED", "Exposed prompt key must be rotated; KALSHI_ALLOW_DEMO_ORDERS defaults to false.", "https://docs.kalshi.com/getting_started/api_keys"),
    ]
    g_html = "".join(
        f'<tr><td class="mono">{gid}</td><td class="cell-main">{esc(name)}</td><td>{status_tag(st.split()[0])} <span class="cell-sub">{esc(st)}</span></td><td>{esc(det)}</td><td>{ext_link(url, "Source")}</td></tr>'
        for gid, name, st, det, url in gate_rows
    )
    cat_html = "".join(
        f'<tr><td class="cell-main">{esc(cat)}</td><td class="num">0</td><td class="num">0</td><td class="num">—</td><td class="num">—</td><td>{esc(note)}</td><td>{ext_link(url, "Docs")}</td></tr>'
        for cat, note, url in [
            ("Single Game (KXNBAGAME)", "STRAT-001, STRAT-002, STRAT-003 (all gated)", "https://docs.kalshi.com/"),
            ("Totals (KXNBATOTAL)", "STRAT-001 totals ladder (gated)", "https://docs.kalshi.com/"),
            ("Parlay (Multi-Leg)", "STRAT-004 — requires measured rho (N >= 200 pairs)", "https://docs.kalshi.com/"),
            ("Player Prop Combo", "STRAT-004 — requires full player logs + measured rho", "https://www.nba.com/stats/players/boxscores"),
        ]
    )
    body = f"""
    <section class="hero">
      <span class="badge badge-amber">Bet Surface · Gated</span>
      <span class="badge badge-red">0 Eligible Picks Published</span>
      <h1>Gated Bet Surface &amp; Demo Execution</h1>
      <p class="lead">This page is strictly isolated from <a href="projection.html">Projection</a> (<code>surfaces.bet.picks</code> in JSON). A pick appears here <strong>only</strong> after its strategy clears every validation gate, its pre-registration hash is frozen, both teams' injury reports are submitted, and neither leaned-on team lies outside the 95% luck noise band.</p>
    </section>

    <section class="kpi-grid">
      <div class="kpi"><div class="kpi-label">Active Bet Picks</div><div class="kpi-value">0</div><div class="kpi-sub">Blocked by validation gates</div></div>
      <div class="kpi"><div class="kpi-label">Demo Account Cash</div><div class="kpi-value">—</div><div class="kpi-sub">Blank until rotated key is set in env</div></div>
      <div class="kpi"><div class="kpi-label">Executed Demo Trades</div><div class="kpi-value">0</div><div class="kpi-sub">No fabricated fills or PnL</div></div>
      <div class="kpi"><div class="kpi-label">Realized Net PnL</div><div class="kpi-value">—</div><div class="kpi-sub">Requires official NBA finals</div></div>
    </section>

    <section class="card">
      <div class="card-head">
        <h2>Published Picks — Dec 16, 2026</h2>
        <span class="badge badge-neutral">surface: "bet"</span>
      </div>
      <div class="empty-state">
        <strong>No gated bets emitted for 2026-12-16</strong>
        <p style="margin:0; max-width:68ch; margin-inline:auto;">{esc(d["surfaces"]["bet"]["reason_blocked"])} Inspect un-bet research outputs on <a href="projection.html">projection.html</a> and gate details on <a href="strategy.html">strategy.html</a>.</p>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <h2>Release Gate Checklist</h2>
        <span class="badge badge-red">1 / 7 Passing</span>
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Gate</th><th>Requirement</th><th>Status</th><th>Current Evidence</th><th>Reference</th></tr></thead>
          <tbody>{g_html}</tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <h2>Paper / Demo Portfolio by Trade Category</h2>
        <span class="badge badge-neutral">Kalshi Demo API v2</span>
      </div>
      <p class="card-sub">Execution is handled by <code>pipeline/kalshi_client.py</code> (<code>KalshiDemoClient</code> + local <code>PaperPortfolio</code>). Endpoints configured: <span class="mono">https://external-api.demo.kalshi.co/trade-api/v2</span> and <span class="mono">https://demo-api.kalshi.co/trade-api/v2</span>. Production order placement is hard-blocked.</p>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Category</th><th class="num">Open</th><th class="num">Settled</th><th class="num">Fees Paid</th><th class="num">Net PnL</th><th>Linked Strategies</th><th>Source</th></tr></thead>
          <tbody>{cat_html}</tbody>
        </table>
      </div>
    </section>
    """
    return page_shell("bet.html", "Bet Surface (Gated)", "Gated NBA bet release surface and Kalshi demo portfolio tracker.", body, built_utc=d["built_utc"])


def render_markets(d: dict[str, Any]) -> str:
    kal = d["kalshi"]
    ser = d["kalshi_series"]
    jumps_min = d["jumps"]["minutes"]
    ex = kal["exchange_status"]["demo_external"]

    # Dec 16 grouped NBA game rows
    nba_rows = []
    for e in kal["nba_dec16_events"]:
        hm, am = e["home_market"], e["away_market"]
        tot_v = hm["volume"] + am["volume"]
        tot_oi = hm["open_interest"] + am["open_interest"]
        nba_rows.append(
            f"<tr>"
            f'<td><div class="cell-main">{esc(e["away"])} @ {esc(e["home"])}</div><div class="cell-sub">{esc(e["title"])} · {esc(e["tip_et"])}<br><span class="mono">{esc(e["event_ticker"])}</span></div></td>'
            f'<td>{status_tag(e["status"])}</td>'
            f'<td class="num"><strong>{e["home"]}</strong> {fmt_dollar(hm["yes_bid"])} / {fmt_dollar(hm["yes_ask"])}<div class="cell-sub">last {fmt_dollar(hm["last"])} (prev {fmt_dollar(hm["prev"])})</div></td>'
            f'<td class="num"><strong>{e["away"]}</strong> {fmt_dollar(am["yes_bid"])} / {fmt_dollar(am["yes_ask"])}<div class="cell-sub">last {fmt_dollar(am["last"])} (prev {fmt_dollar(am["prev"])})</div></td>'
            f'<td class="num">{fmt_num(tot_v)}</td>'
            f'<td class="num">{fmt_num(tot_oi)}</td>'
            f'<td>{ext_link(e["source_url"], "Kalshi API")}</td>'
            f"</tr>"
        )

    tot_rows = []
    for m in kal["nba_totals_sample"]:
        note = " (NO complement)" if m.get("derived_from_no_complement") else ""
        sz = f'{fmt_num(m["yes_bid_size"])} / {fmt_num(m["yes_ask_size"])}' if m["yes_bid_size"] is not None else "—"
        tot_rows.append(
            f'<tr><td class="mono">{esc(m["ticker"])}</td><td>{esc(m["title"])}</td>'
            f'<td class="num">{fmt_dollar(m["yes_bid"])} / {fmt_dollar(m["yes_ask"])}{esc(note)}</td>'
            f'<td class="num">{sz}</td>'
            f'<td class="num">{fmt_dollar(m["no_bid"])} / {fmt_dollar(m["no_ask"])}</td>'
            f'<td class="num">{fmt_num(m["volume"])}</td>'
            f'<td>{ext_link(m["source_url"], "Kalshi API")}</td></tr>'
        )

    nfl_rows = []
    for ev in kal["nfl_sample_events"]:
        for m in ev["markets"]:
            note = " (NO complement)" if m.get("derived_from_no_complement") else ""
            nfl_rows.append(
                f'<tr><td><div class="cell-main">{esc(ev["title"])}</div><div class="cell-sub mono">{esc(m["ticker"])}</div></td>'
                f'<td>{esc(m["side"])}</td>'
                f'<td class="num">{fmt_dollar(m["yes_bid"])} / {fmt_dollar(m["yes_ask"])}{esc(note)}</td>'
                f'<td class="num">{fmt_dollar(m["last"])}</td>'
                f'<td class="num">{fmt_num(m["volume"])}</td>'
                f'<td class="num">{fmt_num(m["open_interest"])}</td>'
                f'<td>{ext_link(ev["source_url"], "Kalshi API")}</td></tr>'
            )

    bench_rows = []
    for b in kal["dec15_benchmarks"]:
        res = b["result"].upper() if b["result"] else "OPEN"
        bench_rows.append(
            f'<tr><td class="mono">{esc(b["ticker"])}</td><td>{esc(b["environment"])}</td><td>{status_tag(b["status"])}</td>'
            f'<td class="cell-main">{esc(res)}</td><td>{esc(b.get("settlement_ts") or "Pending Final")}</td>'
            f'<td class="num">{fmt_num(b["volume"])}</td><td>{esc(b["nba_verified"])}</td>'
            f'<td>{ext_link(b["source_url"], "Kalshi API")}</td></tr>'
        )

    anom_rows = []
    for a in kal["demo_anomalies"]:
        anom_rows.append(
            f'<tr><td class="mono">{esc(a["ticker"])}</td><td>{esc(a["scheduled_game"])}</td>'
            f'<td>{status_tag("CRITICAL")} {esc(a["demo_status"])} ({esc(a["demo_result"])})</td>'
            f'<td class="mono">{esc(a["demo_settlement_ts"])}</td><td>{esc(a["finding"])}</td>'
            f'<td>{ext_link(a["source_url"], "Demo API")}</td></tr>'
        )

    jump_rows = []
    for j in jumps_min:
        cls = "tag-green" if j["direction"] == "up" else "tag-red"
        jump_rows.append(
            f'<tr data-jump-idx="{j["index"]}">'
            f'<td class="mono">{esc(j["from_utc"][11:16])} → {esc(j["to_utc"][11:16])} UTC</td>'
            f'<td class="num">{fmt_dollar(j["from_price"])} → <strong>{fmt_dollar(j["to_price"])}</strong></td>'
            f'<td class="num"><span class="tag {cls}">{fmt_signed_dollar(j["delta"])}</span></td>'
            f'<td>{esc(j["causation_note"])}</td>'
            f'<td>{ext_link(j["context_url"], "NBA Play-by-Play")} · {ext_link(ser["minutes_candles"]["context_links"]["recap"], "Recap")}</td>'
            f"</tr>"
        )

    lal_ev = [e for e in kal["nba_dec16_events"] if e["event_ticker"] == "KXNBAGAME-26DEC16LALMIN"][0]
    dc = lal_ev["demo_comparison"]

    payload = {"retrieved_utc": kal["metadata"]["series_retrieved_utc"], "series": ser, "jumps": d["jumps"]}
    body = f"""
    <section class="hero">
      <span class="badge badge-blue">Kalshi Trade API v2 · Fixed-Point Schema</span>
      <span class="badge badge-green">Demo Exchange: {"Active" if ex["exchange_active"] else "Inactive"}</span>
      <h1>Kalshi Live Markets &amp; Jump Explorer</h1>
      <p class="lead">Tracks contracts through YES/NO resolution with selectable <strong>Seconds / Minutes / Hours</strong> timeframes, <strong>&ge; $0.10 jump annotations</strong>, 10-level order-book liquidity, and strict topic separation (events grouped inside each topic). Note: <span class="mono">pro.kalshi.com/canvas</span> sits behind a login wall and is not publicly inspectable.</p>
      <div class="hero-meta">
        <span><strong>Demo external status:</strong> trading_active={str(ex["trading_active"]).lower()} ({ext_link(ex["source_url"], "verify")})</span>
        <span><strong>Quotes captured:</strong> {esc(kal["metadata"]["retrieved_utc"])}</span>
        <span><strong>Orderbooks/trades captured:</strong> {esc(kal["metadata"]["series_retrieved_utc"])}</span>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <div>
          <h2>Interactive Price Chart &amp; &ge;$0.10 Jump Markers</h2>
          <p id="chart-series-label" class="card-sub" style="margin:4px 0 0;">Loading chart…</p>
        </div>
        <div class="controls" style="margin:0;">
          <button class="btn btn-sm" type="button" data-chart-mode="seconds">Seconds (Trades)</button>
          <button class="btn btn-sm active" type="button" data-chart-mode="minutes">Minutes (Q4 Jumps)</button>
          <button class="btn btn-sm" type="button" data-chart-mode="hours">Hours (24h)</button>
          <button id="refresh-live-btn" class="btn btn-sm" type="button">Check Live Quote</button>
        </div>
      </div>
      <div id="kalshi-price-chart" class="chart-box" style="min-height:310px;">
        <noscript>Enable JavaScript to view the interactive SVG price chart.</noscript>
      </div>
      <div class="hero-meta" style="margin-top:10px; justify-content:space-between;">
        <span><a id="chart-series-source" href="{esc(ser["minutes_candles"]["source_url"])}" target="_blank" rel="noopener noreferrer">Official Kalshi API source</a> · Hover chart for exact price/time · Click any jump dot to highlight row below.</span>
        <span id="refresh-live-status">Static verified snapshot (no credentials sent from browser).</span>
      </div>
    </section>

    <section class="grid-2">
      <div class="card">
        <div class="card-head">
          <h2>Annotated Sharp Moves (&ge; $0.10)</h2>
          <span class="badge badge-amber">{len(jumps_min)} detected on SAS@CLE Q4</span>
        </div>
        <p class="card-sub">Consecutive 1-minute close moves with <code>|&Delta;price| &ge; $0.10</code> on <span class="mono">KXNBAGAME-26DEC15SASCLE-SAS</span> (SAS won 117–113 after a 10–2 closing run). 0 jumps &ge;$0.10 occurred in the pre-game 24h or seconds series for <span class="mono">SASTOR-SAS</span>.</p>
        <div class="table-wrap">
          <table id="jumps-table">
            <thead><tr><th>Window</th><th class="num">Move</th><th class="num">&Delta;</th><th>Causation Note</th><th>Context Links</th></tr></thead>
            <tbody>{"".join(jump_rows)}</tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>Order-Book Liquidity (10 Levels)</h2>
          <select id="orderbook-select" class="select" aria-label="Select orderbook market">
            <option value="KXNBAGAME-26DEC16SASTOR-SAS">SAS @ TOR — SAS YES</option>
            <option value="KXNBAGAME-26DEC16LALMIN-MIN">LAL @ MIN — MIN YES</option>
            <option value="KXNBAGAME-26DEC16WASBOS-BOS">WAS @ BOS — BOS YES</option>
          </select>
        </div>
        <p class="card-sub">Contracts available at each price level from Kalshi <code>orderbook_fp</code>. Binary complement: a NO bid at $0.48 equals an implied YES ask at $0.52. <a id="orderbook-source" href="{esc(ser["orderbooks"]["KXNBAGAME-26DEC16SASTOR-SAS"]["source_url"])}" target="_blank" rel="noopener noreferrer">API source →</a></p>
        <div id="orderbook-ladder" class="depth-grid"></div>
        <div class="callout callout-blue" style="margin:14px 0 0;">
          <strong>Demo vs Production liquidity (LAL @ MIN)</strong>
          <p>Prod MIN: {fmt_dollar(lal_ev["home_market"]["yes_bid"])}/{fmt_dollar(lal_ev["home_market"]["yes_ask"])} (vol {fmt_num(lal_ev["home_market"]["volume"])}) · Demo MIN: {fmt_dollar(dc["home_bid"])}/{fmt_dollar(dc["home_ask"])} (vol {fmt_num(dc["home_volume"], 2)}). Demo volume is ~84&times; thinner — do not assume demo fill impact equals production. {ext_link(dc["source_url"], "Demo API")}</p>
        </div>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <h2>Markets by Topic (Strictly Separated)</h2>
        <span class="badge badge-neutral">Events grouped within topic</span>
      </div>
      <div class="tab-bar" role="tablist">
        <button class="btn active" type="button" data-tab-group="topics" data-tab-target="nba-game">NBA Game Winner (13)</button>
        <button class="btn" type="button" data-tab-group="topics" data-tab-target="nba-total">NBA Totals Sample (4)</button>
        <button class="btn" type="button" data-tab-group="topics" data-tab-target="nfl-game">Pro Football · KXNFLGAME (2)</button>
        <button class="btn" type="button" data-tab-group="topics" data-tab-target="dec15">Dec 15 Settled &amp; Live</button>
        <button class="btn" type="button" data-tab-group="topics" data-tab-target="anomaly">Demo Anomaly Check (2)</button>
      </div>

      <div class="topic-panel" data-tab-panel="topics" data-panel-id="nba-game">
        <div class="table-wrap">
          <table>
            <thead><tr><th>Event (Away @ Home)</th><th>Status</th><th class="num">Home YES Bid/Ask</th><th class="num">Away YES Bid/Ask</th><th class="num">Total Vol</th><th class="num">Open Interest</th><th>Source</th></tr></thead>
            <tbody>{"".join(nba_rows)}</tbody>
          </table>
        </div>
      </div>

      <div class="topic-panel is-hidden" data-tab-panel="topics" data-panel-id="nba-total">
        <p class="card-sub">Sample ladder for <span class="mono">KXNBATOTAL-26DEC16CLEORL</span>. Note wide opening spreads (~$0.09–$0.10) and zero traded volume at capture.</p>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Ticker</th><th>Contract</th><th class="num">YES Bid/Ask</th><th class="num">YES Sizes</th><th class="num">NO Bid/Ask</th><th class="num">Volume</th><th>Source</th></tr></thead>
            <tbody>{"".join(tot_rows)}</tbody>
          </table>
        </div>
      </div>

      <div class="topic-panel is-hidden" data-tab-panel="topics" data-panel-id="nfl-game">
        <p class="card-sub">Separate non-NBA topic kept isolated from basketball modeling so topics are never mixed.</p>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Event / Ticker</th><th>Side</th><th class="num">YES Bid/Ask</th><th class="num">Last</th><th class="num">Volume</th><th class="num">Open Interest</th><th>Source</th></tr></thead>
            <tbody>{"".join(nfl_rows)}</tbody>
          </table>
        </div>
      </div>

      <div class="topic-panel is-hidden" data-tab-panel="topics" data-panel-id="dec15">
        <div class="table-wrap">
          <table>
            <thead><tr><th>Ticker</th><th>Env</th><th>Status</th><th>Result</th><th>Settlement UTC</th><th class="num">Volume</th><th>NBA Cross-Check</th><th>Source</th></tr></thead>
            <tbody>{"".join(bench_rows)}</tbody>
          </table>
        </div>
      </div>

      <div class="topic-panel is-hidden" data-tab-panel="topics" data-panel-id="anomaly">
        <div class="table-wrap">
          <table>
            <thead><tr><th>Ticker</th><th>Scheduled Game</th><th>Demo Status</th><th>Demo Settlement UTC</th><th>Finding</th><th>Source</th></tr></thead>
            <tbody>{"".join(anom_rows)}</tbody>
          </table>
        </div>
      </div>
    </section>

    {safe_json_script("markets-data", payload)}
    """
    return page_shell("markets.html", "Kalshi Markets", "Interactive Kalshi prediction market explorer with jump annotations and liquidity ladders.", body, scripts=["assets/charts.js", "assets/app.js"], built_utc=d["built_utc"])


def render_injuries(d: dict[str, Any]) -> str:
    meta = d["inj_latest"]["metadata"]
    diff = d["inj_diff"]
    man = d["inj_manifest"]

    pdf_rows = []
    for r in man["reports"]:
        pdf_rows.append(
            f'<tr><td class="cell-main">{esc(r["revision_label"])}</td><td class="mono">{esc(r["revision_utc"])}</td>'
            f'<td class="mono">{esc(r["retrieved_utc"] or "—")}</td><td>{status_tag(r["status"])}</td>'
            f'<td>{ext_link(r["pdf_url"], "Official NBA PDF")}</td></tr>'
        )

    nys_rows = []
    for n in d["inj_latest"]["not_yet_submitted"]:
        nys_rows.append(
            f'<tr><td>{esc(n["date"])}</td><td class="cell-main">{esc(n["matchup"])}</td><td>{esc(n["team"])}</td>'
            f'<td>{status_tag("WARN")} {esc(n["reason"])}</td><td>{ext_link(n["source_url"], "NBA PDF")}</td></tr>'
        )

    # Full 114-row injury table
    inj_rows = []
    teams_set = sorted({e["team"] for e in d["inj_latest"]["entries"]})
    for e in d["inj_latest"]["entries"]:
        inj_rows.append(
            f'<tr data-team="{esc(e["team"])}" data-status="{esc(e["status"])}" data-cat="{esc(e["category"])}">'
            f'<td class="cell-main">{esc(e["matchup"])}</td>'
            f'<td><strong>{esc(e["team"])}</strong></td>'
            f'<td>{esc(e["player"])}</td>'
            f'<td>{status_tag(e["status"])}</td>'
            f'<td>{esc(e["category"])}</td>'
            f'<td>{esc(e["reason"])}</td>'
            f'<td>{ext_link(meta["pdf_url"], "01:30 AM PDF")}</td>'
            f"</tr>"
        )
    team_opts = '<option value="all">All teams</option>' + "".join(f'<option value="{t}">{t}</option>' for t in teams_set)

    # Static initial LAL rotation rows (so page is valid & informative even without JS)
    lal_rot = d["rotations_adj"]["LAL"]
    static_rot_rows = []
    for r in lal_rot["players"]:
        badge = '<span class="tag tag-green">Top 8</span>' if r["is_top8"] else f'<span class="tag tag-neutral">Repl #{r["rank_min"]}</span>'
        static_rot_rows.append(
            f'<tr><td>{badge}</td><td>{ext_link(r["source_url"], r["name"])}<div class="cell-sub">GP {r["gp"]} · {r["pts"]} PPG</div></td>'
            f'<td>{status_tag(r["status"])}</td><td class="num">{r["raw_mpg"]:.1f}</td>'
            f'<td class="num">{r["base_min"]:.1f} ({r["base_share_pct"]:.1f}%)</td>'
            f'<td class="num"><strong>{r["adj_min"]:.1f}</strong> ({r["adj_share_pct"]:.1f}%)</td>'
            f'<td class="num">{fmt_signed(r["delta_min"], 1)}</td>'
            f'<td>{ext_link(r["source_url"], "NBA stats")}</td></tr>'
        )

    # Player logs table
    log_rows = []
    for pl in d["player_logs"]["players"]:
        for lg in pl["logs"]:
            log_rows.append(
                f'<tr data-player="{esc(pl["name"])}">'
                f'<td><div class="cell-main">{esc(pl["name"])} ({esc(pl["team"])})</div><div class="cell-sub">{esc(pl["injury_status"])} · {pl["ppg"]}/{pl["rpg"]}/{pl["apg"]} ({pl["season_gp"]} GP)</div></td>'
                f'<td class="mono">{esc(lg["date"])}</td>'
                f'<td>{esc(lg["matchup"])}</td>'
                f'<td>{esc(lg["wl"])}</td>'
                f'<td class="num">{esc(lg["min"])}</td>'
                f'<td class="num"><strong>{lg["pts"]}</strong></td>'
                f'<td class="num">{lg["reb"]}</td>'
                f'<td class="num">{lg["ast"]}</td>'
                f'<td class="num">{fmt_signed(lg["plus_minus"], 0)}</td>'
                f'<td>{ext_link(lg["source_url"], "NBA boxscore")}</td>'
                f"</tr>"
            )
    pl_opts = '<option value="all">All 5 players</option>' + "".join(f'<option value="{esc(p["name"])}">{esc(p["name"])} ({p["team"]})</option>' for p in d["player_logs"]["players"])

    sp_html = ""
    for sp in diff["spelling_diffs"]:
        sp_html += f'<li><span class="mono">{esc(sp["team"])}</span> ({esc(sp["matchup"])}): <code>{esc(sp["prev_player"])}</code> → <code>{esc(sp["curr_player"])}</code> (status unchanged: {esc(sp["status"])}, similarity {sp["similarity"]}).</li>'

    body = f"""
    <div class="callout callout-green">
      <strong>Official NBA Injury Report Banner</strong>
      <p><strong>Report Revision Time:</strong> {esc(meta["revision_et"])} (<span class="mono">{esc(meta["revision_utc"])}</span>) &nbsp;·&nbsp; <strong>Retrieval Time:</strong> <span class="mono">{esc(meta["retrieved_utc"])}</span> &nbsp;·&nbsp; <strong>Diff vs {esc(diff["prev_revision_et"])}:</strong> {diff["total_substantive_changes"]} substantive status changes ({len(diff["spelling_diffs"])} PDF spelling diff) &nbsp;·&nbsp; {ext_link(meta["pdf_url"], "Open 01:30 AM ET PDF →")}</p>
    </div>

    <section class="hero">
      <span class="badge badge-amber">114 Verbatim Dec 16 Entries</span>
      <span class="badge badge-neutral">2 B2B Teams Not Yet Submitted</span>
      <h1>Injuries, Report Diffs &amp; Minutes Redistribution</h1>
      <p class="lead">Every 15-minute official NBA injury PDF is archived with revision and retrieval timestamps and diffed against the prior release. For LAL, MIN, and ORL, verified 2026-27 player minutes power an explicit top-8 minutes redistribution and replacement-share calculator below.</p>
    </section>

    <section class="grid-2">
      <div class="card">
        <div class="card-head"><h2>Consecutive Report Diff (01:15 → 01:30 AM ET)</h2><span class="badge badge-green">0 Status Changes</span></div>
        <ul class="clean-list">
          <li><strong>Status transitions:</strong> {len(diff["status_changes"])}</li>
          <li><strong>Added / Removed players:</strong> {len(diff["added"])} / {len(diff["removed"])}</li>
          <li><strong>Reason updates:</strong> {len(diff["reason_changes"])}</li>
          <li><strong>Newly submitted teams:</strong> {len(diff["newly_submitted_teams"])}</li>
          <li><strong>Fuzzy-matched spelling diffs (filtered out as noise):</strong> {len(diff["spelling_diffs"])}</li>
        </ul>
        <ul class="clean-list" style="margin-top:6px;">{sp_html}</ul>
        <p class="card-sub" style="margin-top:10px;">Sources: {ext_link(diff["prev_pdf_url"], "01:15 AM ET PDF")} · {ext_link(diff["curr_pdf_url"], "01:30 AM ET PDF")}</p>
      </div>

      <div class="card">
        <div class="card-head"><h2>Timestamped PDF Archive (Dec 16, 2026)</h2><span class="badge badge-neutral">Every 15 min</span></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Revision (ET)</th><th>Revision UTC</th><th>Retrieved UTC</th><th>State</th><th>PDF</th></tr></thead>
            <tbody>{"".join(pdf_rows)}</tbody>
          </table>
        </div>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <div>
          <h2>Explicit Top-8 Minutes Redistribution &amp; Replacement Shares</h2>
          <p id="rot-sim-summary" class="card-sub" style="margin:4px 0 0;">LAL top-8 availability: {lal_rot["top8_availability_pct"]:.1f}% · Removed top-8 min: {lal_rot["top8_removed_min"]:.1f} · Added to bench (#9–#12): +{lal_rot["replacement_bench_added_min"]:.1f} min</p>
        </div>
        <div class="controls" style="margin:0;">
          <select id="rot-team-select" class="select" aria-label="Select team rotation">
            <option value="LAL">LAL — Los Angeles Lakers (Dončić Q)</option>
            <option value="MIN">MIN — Minnesota Timberwolves (Edwards Out)</option>
            <option value="ORL">ORL — Orlando Magic (Banchero &amp; Wagner Out)</option>
          </select>
          <button id="rot-reset-btn" class="btn btn-sm" type="button">Reset to 01:30 AM ET</button>
        </div>
      </div>
      <p class="card-sub">Baseline top-12 MPG are normalized to 240 team minutes. Discount priors: <code>Out=100%</code>, <code>Doubtful=75%</code>, <code>Questionable=50%</code>, <code>Probable=10%</code> (capped at 42 MIN/player; bench #9–#12 weighted 1.35&times; for replacement absorption). Toggle any status dropdown to test scenarios. <em>Other 27 teams are not yet fetched and are flagged on <a href="review.html">review.html</a>.</em></p>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Tier</th><th>Player</th><th>Status (Interactive)</th><th class="num">Raw MPG</th><th class="num">Base Min (%)</th><th class="num">Adj Min (%)</th><th class="num">&Delta; Min</th><th>Source</th></tr></thead>
          <tbody id="rot-sim-body">{"".join(static_rot_rows)}</tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <div class="card-head"><h2>Teams Marked "NOT YET SUBMITTED"</h2><span class="badge badge-amber">{len(nys_rows)} rows</span></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Date</th><th>Matchup</th><th>Team</th><th>Official Status &amp; Rule</th><th>Source</th></tr></thead>
          <tbody>{"".join(nys_rows)}</tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <h2>Full Dec 16 Official Injury Report ({len(inj_rows)} Entries)</h2>
        <div class="controls" style="margin:0;">
          <input class="input" type="search" placeholder="Search player or reason..." data-filter-table="inj-table" data-filter-kind="text" aria-label="Search injuries">
          <select class="select" data-filter-table="inj-table" data-filter-kind="team" aria-label="Filter by team">{team_opts}</select>
          <select class="select" data-filter-table="inj-table" data-filter-kind="cat" aria-label="Filter by category">
            <option value="all">All categories</option>
            <option value="injury">Injury / Illness</option>
            <option value="rest">Rest</option>
            <option value="other">Other</option>
            <option value="g_league">G League / Two-Way</option>
          </select>
        </div>
      </div>
      <div class="table-wrap">
        <table id="inj-table">
          <thead><tr><th>Matchup</th><th>Team</th><th>Player (Verbatim PDF)</th><th>Status</th><th>Category</th><th>Reason</th><th>Source</th></tr></thead>
          <tbody>{"".join(inj_rows)}</tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <h2>Injured-Player Game Logs (5 Verified High-Usage Players)</h2>
        <select class="select" data-filter-table="logs-table" data-filter-kind="player" aria-label="Filter player logs">{pl_opts}</select>
      </div>
      <p class="card-sub">Verbatim recent 2026-27 boxscores from NBA.com (remaining injury-report players require running <code>pipeline/ingest.py</code> in GitHub Actions; flagged on <a href="review.html">review.html</a>).</p>
      <div class="table-wrap">
        <table id="logs-table">
          <thead><tr><th>Player</th><th>Date</th><th>Matchup</th><th>W/L</th><th class="num">MIN</th><th class="num">PTS</th><th class="num">REB</th><th class="num">AST</th><th class="num">+/-</th><th>Source</th></tr></thead>
          <tbody>{"".join(log_rows)}</tbody>
        </table>
      </div>
    </section>

    {safe_json_script("rotations-data", d["rotations_adj"])}
    """
    return page_shell("injuries.html", "Injuries & Rotations", "Official NBA 2026-12-16 injury report, diff, minutes redistribution, and player logs.", body, built_utc=d["built_utc"])


def render_strategy(d: dict[str, Any]) -> str:
    lb_rows = []
    for idx, s in enumerate(d["leaderboard"], 1):
        g_pills = " ".join(
            f'<span class="tag {"tag-green" if ok else "tag-red"}" title="{esc(k)}">{k[:2]}</span>'
            for k, ok in s["gates"].items()
        )
        lb_rows.append(
            f"<tr>"
            f'<td class="num">{idx}</td>'
            f'<td><div class="cell-main">{esc(s["strategy_id"])} · {esc(s["name"])}</div><div class="cell-sub mono">sha256: {esc(s["prereg_sha256"][:18])}…</div></td>'
            f'<td>{esc(s["category"])}</td>'
            f'<td class="num">{s["n_oos"]} / {s["min_oos"]}</td>'
            f'<td class="num">—</td><td class="num">—</td><td class="num">—</td><td class="num">—</td>'
            f'<td>{g_pills}<div class="cell-sub">{s["gates_passed"]}/{s["gates_total"]} passed</div></td>'
            f'<td>{status_tag("BLOCKED")} <div class="cell-sub">{esc(s["status"])}</div></td>'
            f'<td>{ext_link(s["source_url"], "Spec / Ref")}</td>'
            f"</tr>"
        )

    crit_rows = [
        ("STRAT-001", "Dual-Estimator Poss×PPP + Anchor", "Most robust baseline once calibrated, but currently has zero player-injury adjustment and uncalibrated sigma=12.0. Could be dominated by market mid (w_model → 0) on liquid sides.", "Collect closing lines & fit w_model by OOS log-loss; integrate top-8 minutes delta from STRAT-003.", "https://docs.kalshi.com/"),
        ("STRAT-002", "Schedule Fatigue & Travel", "Publicly visible B2B/3-in-4 spots are heavily priced in by Kalshi makers; apparent edge may vanish once late-scratched starters are conditioned on.", "Require both injury reports submitted before entry; test incremental log-loss over closing line, not over 50/50.", "https://www.nba.com/schedule"),
        ("STRAT-003", "Injury-Diff Minutes Redistribution", "Latency & spread-widening risk: market makers widen and re-price within seconds of NBA/beat-writer news, before the 15-min official PDF publishes.", "Evaluate strictly against post-announcement ask prices and real orderbook depth; never backtest against stale mids.", "https://www.nba.com/players/injury-report"),
        ("STRAT-004", "Correlated Parlay / Prop Combo", "Extreme overfitting hazard if rho is guessed or fit on small samples; combo fees/spreads compound across legs.", "Require N >= 200 paired historical outcomes, lower-CI positive EV, and always show naive P(A)*P(B) beside copula price.", "https://docs.kalshi.com/"),
    ]
    c_html = "".join(
        f'<tr><td class="mono">{sid}</td><td class="cell-main">{esc(nm)}</td><td>{esc(risk)}</td><td>{esc(mit)}</td><td>{ext_link(url, "Source")}</td></tr>'
        for sid, nm, risk, mit, url in crit_rows
    )

    body = f"""
    <section class="hero">
      <span class="badge badge-neutral">4 Frozen Pre-Registrations</span>
      <span class="badge badge-amber">0 Qualified for Bet Surface</span>
      <h1>Strategy Validation Lab &amp; Leaderboard</h1>
      <p class="lead">Candidate hypotheses compete under identical, pre-registered, chronological walk-forward rules. Skill is separated from luck via bootstrap ROI confidence intervals, sign-flip permutation tests, Benjamini-Hochberg FDR multiple-testing adjustment, and a per-team luck z-score gate.</p>
    </section>

    <section class="card">
      <div class="card-head">
        <h2>Strategy Competition Leaderboard</h2>
        <span class="badge badge-red">All 4 Gated (N=0 OOS)</span>
      </div>
      <p class="card-sub">Blank metric cells (<code>—</code>) are intentional: no out-of-sample pre-tip bets have settled yet. We never publish backfilled or synthetic PnL on the leaderboard.</p>
      <div class="table-wrap">
        <table>
          <thead><tr><th class="num">#</th><th>Strategy (Pre-Reg Hash)</th><th>Type</th><th class="num">OOS N / Req</th><th class="num">Log-Loss</th><th class="num">Mkt LL</th><th class="num">Net ROI</th><th class="num">FDR q</th><th>6 Gates</th><th>Eligibility</th><th>Source</th></tr></thead>
          <tbody>{"".join(lb_rows)}</tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <div class="card-head">
        <h2>Parlay Pricing: Measured &rho; (Gaussian Copula) vs Naive Product</h2>
        <span class="badge badge-amber">Measured &rho;: Unverified (Blank)</span>
      </div>
      <p class="card-sub">Every parlay prints the Gaussian-copula joint probability <code>P(A &cap; B; &rho;)</code> (computed via Plackett's identity) directly next to the naive independence product <code>P(A) &times; P(B)</code>. Because <code>N=0</code> paired outcomes are archived yet, <strong>&rho; starts intentionally blank</strong> — enter an observed &rho; to test sensitivity.</p>
      <div class="calc-grid">
        <div class="field"><label for="calc-pa">Leg A Prob (0–1)</label><input id="calc-pa" class="input" type="number" step="0.01" min="0.01" max="0.99" value="0.58"></div>
        <div class="field"><label for="calc-pb">Leg B Prob (0–1)</label><input id="calc-pb" class="input" type="number" step="0.01" min="0.01" max="0.99" value="0.52"></div>
        <div class="field"><label for="calc-rho">Measured &rho; (-0.99 to 0.99)</label><input id="calc-rho" class="input" type="number" step="0.01" min="-0.99" max="0.99" placeholder="Blank — enter measured rho"></div>
      </div>
      <div class="calc-out">
        <div><div class="kpi-label">Naive Product P(A)&times;P(B)</div><div id="calc-naive" class="kpi-value" style="font-size:20px;">30.16%</div></div>
        <div><div class="kpi-label">Copula P(A &cap; B; &rho;)</div><div id="calc-copula" class="kpi-value" style="font-size:20px;">Enter measured rho</div></div>
        <div><div class="kpi-label">Correlation Shift vs Naive</div><div id="calc-diff" class="kpi-value" style="font-size:20px;">Unmeasured</div></div>
      </div>
    </section>

    <section class="card">
      <div class="card-head"><h2>Adversarial Critique &amp; Failure Modes</h2><span class="badge badge-neutral">Steelman Before Trading</span></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>ID</th><th>Strategy</th><th>Primary Failure Mode / Critique</th><th>Required Safeguard</th><th>Source</th></tr></thead>
          <tbody>{c_html}</tbody>
        </table>
      </div>
    </section>
    """
    return page_shell("strategy.html", "Strategy Lab", "Strategy pre-registrations, 6-gate leaderboard, critique, and parlay rho calculator.", body, built_utc=d["built_utc"])


def render_ledger(d: dict[str, Any]) -> str:
    ledger = d["ledger"]
    lc = d["ledger_check"]

    l_rows = []
    client_entries = []
    for e in ledger["entries"]:
        pre = "—" if e["pre_tip_verified"] is None else ("PRE-TIP OK" if e["pre_tip_verified"] else "POST-TIP!")
        settle = "Unsettled (pre-tip)" if e["settlement"] is None and e["tip_utc"] else ("Frozen spec" if e["surface"] == "preregistration" else e["settlement"]["status"])
        l_rows.append(
            f"<tr>"
            f'<td class="mono">{esc(e["entry_id"])}</td>'
            f'<td><span class="tag tag-neutral">{esc(e["surface"])}</span></td>'
            f'<td class="mono">{esc(e["published_utc"])}</td>'
            f'<td class="mono">{esc(e["tip_utc"] or "—")}</td>'
            f'<td>{status_tag("PASS") if pre == "PRE-TIP OK" else status_tag("N/A")} <span class="cell-sub">{esc(pre)}</span></td>'
            f'<td class="hash">{esc(e["sha256"])}</td>'
            f'<td>{esc(settle)}</td>'
            f'<td>{ext_link(e["source_url"], "Source")}</td>'
            f"</tr>"
        )
        client_entries.append({"entry_id": e["entry_id"], "sha256": e["sha256"], "canonical": canonical_json(e["payload"])})

    # Per-game results & quarter scores (Dec 12–15)
    res_rows = []
    for g in sorted([x for x in d["schedule"]["games"] if x["date"] <= "2026-12-15"], key=lambda x: (x["date"], x["game_id"]), reverse=True):
        aq = g["away_q"] or [None, None, None, None]
        hq = g["home_q"] or [None, None, None, None]
        q_cells = "".join(
            f'<td class="num">{("—" if aq[i] is None else aq[i])} / {("—" if hq[i] is None else hq[i])}</td>'
            for i in range(4)
        )
        settle_lbl = status_tag("Final") + ' <span class="cell-sub">Eligible</span>' if g["game_status"] == 3 else status_tag("BLOCKED") + ' <span class="cell-sub">Not final</span>'
        res_rows.append(
            f'<tr><td class="mono">{esc(g["date"])}</td>'
            f'<td class="cell-main">{esc(g["away"])} @ {esc(g["home"])}<div class="cell-sub mono">{esc(g["game_id"])}</div></td>'
            f'<td>{esc(g["status_text"])}</td>'
            f"{q_cells}"
            f'<td class="num"><strong>{g["away_score"]} – {g["home_score"]}</strong></td>'
            f"<td>{settle_lbl}</td>"
            f'<td>{ext_link(g["source_url"], "NBA game")}</td></tr>'
        )

    pr_cards = []
    for pr in d["preregs"]:
        s = pr["spec"]
        pr_cards.append(
            f'<div class="card">'
            f'<div class="card-head"><h3>{esc(s["strategy_id"])}: {esc(s["name"])}</h3><span class="badge badge-blue">v{esc(s["version"])}</span></div>'
            f'<p class="card-sub"><strong>Frozen:</strong> <span class="mono">{esc(s["frozen_utc"])}</span> · <strong>Category:</strong> {esc(s["category"])}</p>'
            f'<p style="font-size:13.5px;margin:6px 0;"><strong>Universe:</strong> {esc(s["universe"])}</p>'
            f'<p style="font-size:13.5px;margin:6px 0;"><strong>Signal:</strong> {esc(s["signal"])}</p>'
            f'<p style="font-size:13.5px;margin:6px 0;"><strong>Settlement rule:</strong> {esc(s["settlement_rule"])}</p>'
            f'<div class="hash" style="margin-top:8px;">SHA-256: {esc(pr["sha256"])}</div>'
            f'</div>'
        )

    body = f"""
    <section class="hero">
      <span class="badge badge-green">SHA-256 Verified ({lc["valid_hashes"]}/{lc["total_entries"]})</span>
      <span class="badge badge-neutral">0 Bet Entries · 13 Pre-Tip Projections · 4 Pre-Regs</span>
      <h1>Tamper-Evident Ledger &amp; Official Results</h1>
      <p class="lead">Every frozen strategy pre-registration and every published Dec 16 projection snapshot is serialized canonically and hashed with SHA-256 before tip-off. Settlement runs <strong>only</strong> after official NBA.com <code>game_status == 3</code> (Final) — never from Kalshi demo finalized status.</p>
      <div class="controls" style="margin-top:14px; margin-bottom:0;">
        <button id="verify-ledger-btn" class="btn btn-primary" type="button">Verify All {lc["total_entries"]} SHA-256 Hashes in Browser</button>
        <span id="verify-ledger-out" class="cell-sub" style="font-size:13px;">Build-time Python check: PASS ({lc["valid_hashes"]}/{lc["total_entries"]} valid, 0 tampered).</span>
      </div>
    </section>

    <section class="card">
      <div class="card-head"><h2>Committed Hash Ledger (<code>data/ledger.json</code>)</h2><span class="badge badge-neutral">0 Bet Hashes</span></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Entry ID</th><th>Surface</th><th>Published UTC</th><th>Tip UTC</th><th>Pre-Tip</th><th>SHA-256 Digest</th><th>Settlement</th><th>Source</th></tr></thead>
          <tbody>{"".join(l_rows)}</tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <div class="card-head"><h2>Official Per-Game Results &amp; Quarter Scores (Dec 12–15)</h2><span class="badge badge-amber">DEN@POR Unsettled (Q4 2:45)</span></div>
      <p class="card-sub">One row per game. Quarter columns show <code>Away / Home</code>. Dec 12–14 quarter cells are left blank (<code>—</code>) because only final scores were fetched from <code>nba.com/games</code>; Dec 15 quarter scores come verbatim from the live official NBA scoreboard JSON.</p>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Date</th><th>Matchup</th><th>Status</th><th class="num">Q1</th><th class="num">Q2</th><th class="num">Q3</th><th class="num">Q4</th><th class="num">Score (A–H)</th><th>Settlement Guard</th><th>Source</th></tr></thead>
          <tbody>{"".join(res_rows)}</tbody>
        </table>
      </div>
    </section>

    <h2 style="margin:24px 0 12px; font-size:19px;">Frozen Pre-Registration Specifications</h2>
    <section class="grid-2">{"".join(pr_cards)}</section>

    {safe_json_script("ledger-data", {"entries": client_entries})}
    """
    return page_shell("ledger.html", "Ledger & Results", "Tamper-evident SHA-256 ledger, frozen pre-registrations, and official NBA results.", body, built_utc=d["built_utc"])


def render_standings(d: dict[str, Any]) -> str:
    hca = d["pinned_hca"]
    ts_map = d["team_stats"]["teams"]
    luck_map = d["luck_map"]

    st_rows = []
    for t in d["standings"]["teams"]:
        c = t["tricode"]
        ts = ts_map[c]
        lk = luck_map[c]
        st_rows.append(
            f'<tr data-conf="{esc(t["conf"])}">'
            f'<td>{esc(t["conf"])} #{t["rank"]}</td>'
            f'<td class="cell-main">{esc(t["name"])} <span class="cell-sub">({c})</span></td>'
            f'<td class="num" data-val="{t["win_pct"]}">{t["w"]}–{t["l"]}</td>'
            f'<td class="num">{t["home_w"]}–{t["home_l"]} / {t["road_w"]}–{t["road_l"]}</td>'
            f'<td class="num" data-val="{ts["off_rtg"]}">{ts["off_rtg"]:.1f}</td>'
            f'<td class="num" data-val="{ts["def_rtg"]}">{ts["def_rtg"]:.1f}</td>'
            f'<td class="num" data-val="{ts["net_rtg"]}"><strong>{fmt_signed(ts["net_rtg"], 1)}</strong></td>'
            f'<td class="num" data-val="{ts["pace"]}">{ts["pace"]:.2f}</td>'
            f'<td class="num">{ts["pts"]:.1f} / {ts["opp_pts"]:.1f}</td>'
            f'<td class="num">{lk["expected_w"]:.1f}</td>'
            f'<td class="num" data-val="{lk["luck_z"]}"><strong>{fmt_signed(lk["luck_z"], 2)}</strong></td>'
            f'<td>{status_tag(lk["band_label"])}</td>'
            f'<td>{ext_link(t["source_url"], "NBA")}</td>'
            f"</tr>"
        )

    tr_rows = []
    for r in sorted(d["travel_rows"], key=lambda x: (-(x["travel_miles"] or 0.0), x["team"])):
        flags = []
        if r["is_b2b"]:
            flags.append(status_tag("CRITICAL").replace("CRITICAL", "B2B"))
        if r["is_3_in_4"]:
            flags.append(status_tag("WARN").replace("WARN", "3-in-4"))
        if not flags:
            flags.append('<span class="tag tag-neutral">Standard</span>')
        tr_rows.append(
            f'<tr><td class="cell-main">{esc(r["team"])} <span class="cell-sub">({esc(r["role"])})</span></td>'
            f'<td>{esc(r["matchup"])}</td>'
            f'<td class="mono">{esc(r["prior_date"] or "—")}</td>'
            f'<td>{esc(r.get("prior_matchup") or "—")} ({esc(r.get("prior_venue_city") or "—")})</td>'
            f'<td>{esc(r.get("dest_venue_city") or "—")}</td>'
            f'<td class="num" data-val="{r["rest_days"] if r["rest_days"] is not None else -1}">{r["rest_days"] if r["rest_days"] is not None else "—"}</td>'
            f'<td class="num" data-val="{r["travel_miles"] if r["travel_miles"] is not None else -1}">{fmt_num(r["travel_miles"], 1)} mi</td>'
            f'<td class="num">{fmt_signed(r["tz_shift_hours"], 0, "h") if r["tz_shift_hours"] is not None else "—"}</td>'
            f'<td>{" ".join(flags)}</td>'
            f'<td>{ext_link(r["prior_source_url"], "Prior game")}</td></tr>'
        )

    outliers = [v for v in luck_map.values() if v["outside_noise_band"]]
    body = f"""
    <section class="hero">
      <span class="badge badge-green">All 30 NBA Teams Verified</span>
      <span class="badge badge-amber">{len(outliers)} Luck-Band Outlier{"s" if len(outliers) != 1 else ""}</span>
      <h1>Standings, Efficiency, Luck Z-Scores &amp; Travel</h1>
      <p class="lead">Reconciled 2026-27 NBA standings against Traditional, Opponent, and Advanced team stats (381 W = 381 L; pre-DEN@POR final). Home-court advantage is pinned directly to the measured home-win rate.</p>
    </section>

    <section class="kpi-grid">
      <div class="kpi"><div class="kpi-label">Measured Home Record</div><div class="kpi-value">{hca["home_w"]}–{hca["home_l"]}</div><div class="kpi-sub">380 non-neutral games (+{hca["neutral_games"]} neutral)</div></div>
      <div class="kpi"><div class="kpi-label">Measured Home Win%</div><div class="kpi-value">{fmt_pct(hca["home_win_rate"], 2)}</div><div class="kpi-sub">Wilson 95% CI: {fmt_pct(hca["ci_low"])} – {fmt_pct(hca["ci_high"])}</div></div>
      <div class="kpi"><div class="kpi-label">Pinned HCA Points</div><div class="kpi-value">{fmt_signed(hca["hca_points_pinned"], 2)} pts</div><div class="kpi-sub"><code>&sigma; &times; &Phi;<sup>&minus;1</sup>(p)</code> with &sigma;={hca["sigma_prior"]}</div></div>
      <div class="kpi"><div class="kpi-label">Luck Noise Band</div><div class="kpi-value">|z| &le; 1.96</div><div class="kpi-sub">{len(outliers)} team(s) blocked from bet surface</div></div>
    </section>

    <section class="card">
      <div class="card-head">
        <h2>30-Team Strength &amp; Pythagorean Luck Z-Score</h2>
        <div class="controls" style="margin:0;">
          <input class="input" type="search" placeholder="Search team..." data-filter-table="standings-table" data-filter-kind="text" aria-label="Search standings">
          <select class="select" data-filter-table="standings-table" data-filter-kind="conf" aria-label="Filter conference">
            <option value="all">Both conferences</option>
            <option value="East">Eastern</option>
            <option value="West">Western</option>
          </select>
        </div>
      </div>
      <p class="card-sub">Pythagorean expectation uses exponent <code>13.91</code> on PPG vs Opp PPG; <code>z = (Win% &minus; Pyth%) / sqrt(Pyth%(1&minus;Pyth%)/GP)</code>. Click column headers to sort.</p>
      <div class="table-wrap">
        <table id="standings-table">
          <thead><tr><th>Rank</th><th>Team</th><th class="num" data-sort="num">W–L</th><th class="num">H / R</th><th class="num" data-sort="num">OffRtg</th><th class="num" data-sort="num">DefRtg</th><th class="num" data-sort="num">NetRtg</th><th class="num" data-sort="num">Pace</th><th class="num">PTS / Opp</th><th class="num">Exp W</th><th class="num" data-sort="num">Luck z</th><th>Band</th><th>Source</th></tr></thead>
          <tbody>{"".join(st_rows)}</tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <div class="card-head"><h2>Dec 16 Rest, B2B, 3-in-4 &amp; Haversine Travel (26 Teams)</h2><span class="badge badge-neutral">Sorted by distance</span></div>
      <p class="card-sub">Great-circle miles computed from each team's previous game venue to its Dec 16 arena using <code>data/arenas.json</code> (secondary coordinates; LAC at Intuit Dome).</p>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Team</th><th>Dec 16 Game</th><th>Prior Date</th><th>Prior Venue</th><th>Dec 16 City</th><th class="num" data-sort="num">Rest</th><th class="num" data-sort="num">Travel</th><th class="num">TZ &Delta;</th><th>Flags</th><th>Source</th></tr></thead>
          <tbody>{"".join(tr_rows)}</tbody>
        </table>
      </div>
    </section>
    """
    return page_shell("standings.html", "Standings, Luck & Travel", "2026-27 NBA standings, pinned HCA, Pythagorean luck z-scores, and travel distances.", body, built_utc=d["built_utc"])


def render_data(d: dict[str, Any]) -> str:
    g_rows = "".join(
        f'<tr><td class="mono">{esc(g["id"])}</td><td class="cell-main">{esc(g["name"])}</td><td>{status_tag(g["status"])}</td><td>{esc(g["detail"])}</td><td>{ext_link(g["source_url"], "Source")}</td></tr>'
        for g in d["gates"]
    )
    inv = [
        ("NBA 2026-27 Standings", "data/standings.json", "Retrieved", "30 teams", d["standings"]["metadata"]["retrieved_utc"], "https://www.nba.com/standings"),
        ("Team Stats (Trad/Opp/Adv)", "data/team_stats.json", "Retrieved", "30 teams", d["team_stats"]["metadata"]["retrieved_utc"], "https://www.nba.com/stats/teams/advanced"),
        ("Schedule & Scoreboard", "data/schedule.json", "Retrieved", "43 games (Dec 12–17)", d["schedule"]["metadata"]["retrieved_utc"], "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json"),
        ("Injury Reports (01:15 & 01:30 ET)", "data/injuries/*.json", "Retrieved", "114 rows + 8 NYS", d["inj_latest"]["metadata"]["retrieved_utc"], d["inj_latest"]["metadata"]["pdf_url"]),
        ("Top-8 Rotation Stats", "data/rotations.json", "Partial", "3/30 teams (LAL/MIN/ORL)", d["rotations_raw"]["metadata"]["retrieved_utc"], "https://www.nba.com/stats/players/traditional"),
        ("Injured-Player Game Logs", "data/player_logs.json", "Partial", "5 players / 29 games", d["player_logs"]["metadata"]["retrieved_utc"], "https://www.nba.com/stats/players/boxscores"),
        ("Arena Coordinates (30)", "data/arenas.json", "Secondary", "30 arenas (incl. Intuit Dome)", d["arenas"]["metadata"]["retrieved_utc"], "https://en.wikipedia.org/wiki/List_of_National_Basketball_Association_arenas"),
        ("Kalshi Dec 16 & Sample Markets", "data/kalshi_markets.json", "Retrieved", "13 NBA + 4 tot + 2 NFL", d["kalshi"]["metadata"]["retrieved_utc"], "https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker=KXNBAGAME&status=open"),
        ("Kalshi Orderbooks / Trades / Candles", "data/kalshi_series.json", "Retrieved", "3 books + 3 series", d["kalshi_series"]["metadata"]["retrieved_utc"], "https://docs.kalshi.com/"),
        ("Pre-Registrations (Frozen)", "data/preregistrations/*.json", "Verified", "4 frozen JSON specs", "2026-12-16T06:58:00Z", "https://github.com/itchywonton558-del/Zencoryx2"),
        ("Tamper-Evident Ledger", "data/ledger.json", "Verified", f'{d["ledger_check"]["total_entries"]} SHA-256 entries', d["ledger"]["generated_utc"], "https://github.com/itchywonton558-del/Zencoryx2"),
    ]
    i_rows = "".join(
        f'<tr><td class="cell-main">{esc(n)}</td><td class="mono">{esc(p)}</td><td>{status_tag(st)}</td><td>{esc(cnt)}</td><td class="mono">{esc(ts)}</td><td>{ext_link(u, "Official")}</td></tr>'
        for n, p, st, cnt, ts, u in inv
    )
    a_rows = "".join(
        f'<tr><td class="cell-main">{c}</td><td>{esc(a["arena"])}</td><td>{esc(a["city"])}</td>'
        f'<td class="num">{a["lat"]:.4f}</td><td class="num">{a["lon"]:.4f}</td>'
        f'<td class="num">UTC{a["tz_offset_std"]}</td>'
        f'<td>{status_tag("Verified") if a["nba_confirmed_name"] else status_tag("Secondary")}</td>'
        f'<td>{ext_link(a["source_url"], "Source")}</td></tr>'
        for c, a in sorted(d["arenas"]["arenas"].items())
    )
    body = f"""
    <section class="hero">
      <span class="badge badge-green">Zero Blocking Gate Failures</span>
      <span class="badge badge-neutral">Python 3.11 Stdlib Pipeline</span>
      <h1>Data Inventory, Provenance Gates &amp; Methods</h1>
      <p class="lead">Every scheduled rebuild runs automated freshness, reconciliation, and provenance checks in <code>pipeline/gates.py</code> and aborts without overwriting outputs if a blocking failure occurs.</p>
    </section>

    <section class="card">
      <div class="card-head"><h2>Provenance &amp; Consistency Gate Report</h2><span class="mono">{esc(d["built_utc"])}</span></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Gate ID</th><th>Check</th><th>Status</th><th>Result Detail</th><th>Source</th></tr></thead>
          <tbody>{g_rows}</tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <div class="card-head"><h2>Dataset Inventory</h2></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Dataset</th><th>Workspace Path</th><th>State</th><th>Coverage</th><th>Retrieved UTC</th><th>Source</th></tr></thead>
          <tbody>{i_rows}</tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <div class="card-head"><h2>Core Model Formulas</h2></div>
      <div class="formula">Pinned HCA (pts)  = sigma * Phi^-1(home_w / (home_w + home_l))   [sigma = 12.0 prior]
Expected Poss     = (Pace_away * Pace_home) / League_Avg_Pace
Team PPP          = (OffRtg_team + DefRtg_opp - League_Avg_Rtg) / 100
Total (Poss×PPP)  = Expected_Poss * (PPP_away + PPP_home)        [NOT avg of PPG]
Pythagorean Win%  = PTS^13.91 / (PTS^13.91 + OppPTS^13.91)
Luck Z-Score      = (Win% - Pyth%) / sqrt(Pyth% * (1 - Pyth%) / GP)
Kalshi v2 Auth    = Base64(Sign(timestamp_ms + METHOD + path_without_query))</div>
      <p class="card-sub">Kalshi Trade API v2 (2026) returns fixed-point dollar strings (<code>*_dollars</code>) and fractional contract counts (<code>*_fp</code>). Authenticated requests support both Ed25519 (raw UTF-8 signing) and RSA-PSS SHA-256 via environment variables only.</p>
    </section>

    <section class="card">
      <div class="card-head"><h2>Sourced 30-Arena Coordinate Table</h2><span class="badge badge-amber">Secondary Geospatial Source</span></div>
      <p class="card-sub">{esc(d["arenas"]["metadata"]["verification_note"])}</p>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Team</th><th>Arena</th><th>City</th><th class="num">Lat</th><th class="num">Lon</th><th class="num">Std TZ</th><th>Name Check</th><th>Source</th></tr></thead>
          <tbody>{a_rows}</tbody>
        </table>
      </div>
    </section>
    """
    return page_shell("data.html", "Data & Methods", "Dataset inventory, provenance gate results, model formulas, and 30-arena coordinates.", body, built_utc=d["built_utc"])


def render_review(d: dict[str, Any]) -> str:
    rows = "".join(
        f'<tr data-sev="{esc(sev)}">'
        f'<td>{status_tag(sev)}</td>'
        f'<td>{esc(cat)}</td>'
        f'<td class="cell-main">{esc(title)}</td>'
        f'<td>{esc(why)}</td>'
        f'<td>{esc(fix)}</td>'
        f'<td>{ext_link(url, "Official / Ref")}</td>'
        f"</tr>"
        for sev, cat, title, why, fix, url in d["review_items"]
    )
    body = f"""
    <section class="hero">
      <span class="badge badge-amber">{len(d["review_items"])} Items Tracked</span>
      <span class="badge badge-neutral">Published Openly · Does Not Hide Gaps</span>
      <h1>Flagged for Review &amp; Open Questions</h1>
      <p class="lead">Every unverified cell, data anomaly, coverage gap, security exposure, and missing answer needed before making betting or infrastructure decisions is listed here with a concrete discovery/resolution path and source link.</p>
    </section>

    <section class="card">
      <div class="card-head">
        <h2>Audit Register</h2>
        <div class="controls" style="margin:0;">
          <input class="input" type="search" placeholder="Search issues..." data-filter-table="review-table" data-filter-kind="text" aria-label="Search review items">
          <select class="select" data-filter-table="review-table" data-filter-kind="sev" aria-label="Filter severity">
            <option value="all">All severities</option>
            <option value="CRITICAL">Critical</option>
            <option value="HIGH">High</option>
            <option value="MEDIUM">Medium</option>
            <option value="LOW">Low</option>
          </select>
        </div>
      </div>
      <div class="table-wrap">
        <table id="review-table">
          <thead><tr><th>Severity</th><th>Category</th><th>Issue / Missing Info</th><th>Why It Matters</th><th>Discovery / Resolution</th><th>Source</th></tr></thead>
          <tbody>{rows}</tbody>
        </table>
      </div>
    </section>
    """
    return page_shell("review.html", "Flagged for Review", "Irregularities, unverified values, security action items, and open decision questions.", body, built_utc=d["built_utc"])


def render_suggestions(d: dict[str, Any]) -> str:
    t_rows = "".join(
        f'<tr><td class="cell-main">{esc(name)}</td><td>{status_tag(st.split()[0])} <span class="cell-sub">{esc(st)}</span></td><td>{esc(res)}</td><td>{esc(lim)}</td><td>{esc(nxt)}</td><td>{ext_link(url, "Docs")}</td></tr>'
        for name, st, res, lim, nxt, url in d["connected_tools"]
    )
    q_rows = [
        ("1", "Have you revoked key 6a77cab2-a10a-41ff-a364-14c9a32fee8d and stored a new key in GitHub Actions secrets?", "Required before any authenticated Kalshi demo balance/order call.", "Check Kalshi Demo API Keys page & GitHub Settings → Secrets.", "https://docs.kalshi.com/getting_started/api_keys"),
        ("2", "Should `Zencoryx2` stay strictly GitHub-only, or may it later add a read-only relay (e.g., Vercel) or database (Supabase)?", "Static GitHub Pages cannot maintain persistent WebSocket streams or hide API keys.", "Clarify deployment budget & session scope in `COORDINATION.md`.", "https://docs.github.com/en/pages"),
        ("3", "What exact paper bankroll, fee schedule, and max daily exposure limit should apply once a strategy passes G1–G6?", "Required for fractional-Kelly sizing inside `PaperPortfolio` and demo execution.", "Confirm current Kalshi taker/maker fee table and risk tolerance.", "https://docs.kalshi.com/"),
        ("4", "Which specific Pro Canvas widgets matter most (since `pro.kalshi.com/canvas` is behind a login wall)?", "Guides layout evolution of `markets.html` beyond chart, jumps, and depth ladder.", "Share a public description or screenshot of preferred panels.", "https://pro.kalshi.com/canvas"),
        ("5", "Should we purchase/ingest historical NBA closing odds & multi-season injury archives to speed up OOS gate testing?", "Live accumulation takes ~2–3 months to reach N=150+ games; historical data accelerates calibration (watch for lookahead bias).", "Audit Kalshi historical candlestick retention & NBA stats archives.", "https://www.nba.com/stats"),
    ]
    q_html = "".join(
        f'<tr><td class="num">{n}</td><td class="cell-main">{esc(q)}</td><td>{esc(why)}</td><td>{esc(how)}</td><td>{ext_link(u, "Ref")}</td></tr>'
        for n, q, why, how, u in q_rows
    )
    body = f"""
    <section class="hero">
      <span class="badge badge-neutral">Roadmap &amp; Integrations</span>
      <h1>Suggestions, Chart Simplification &amp; Connected Tools</h1>
      <p class="lead">Concrete, prioritized ways to make this site more live, interactive, and legible — plus the exact audited status of all 7 requested tools and the key questions needed before making capital or architecture decisions.</p>
    </section>

    <section class="card">
      <div class="card-head"><h2>Connected Tools &amp; Limitations (All 7 Audited)</h2><span class="badge badge-blue">GitHub-Only Execution Honored</span></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Tool</th><th>Status</th><th>What Was Verified / Resolved</th><th>Limitation</th><th>Safe Next Step</th><th>Docs</th></tr></thead>
          <tbody>{t_rows}</tbody>
        </table>
      </div>
    </section>

    <section class="grid-2">
      <div class="card">
        <h2>Making the Site More Live &amp; Interactive</h2>
        <ul class="clean-list">
          <li><strong>Game-day refresh &amp; non-destructive mount (`evidence/`):</strong> This dashboard is mounted under <code>evidence/</code> (alongside the root dashboard, <code>canvas/</code>, <code>lab/</code>, and <code>desk/</code>) so parallel-session work stays intact. Its workflow <code>.github/workflows/evidence-refresh.yml</code> is <code>workflow_dispatch</code>-only to avoid a fourth competing cron writer to <code>main</code> (alongside <code>refresh.yml</code>, <code>nba_refresh.yml</code>, and <code>desk-refresh.yml</code>).</li>
          <li><strong>CORS-free read-only quote &amp; WebSocket relay:</strong> Static GitHub Pages cannot keep Kalshi WebSockets open or bypass browser CORS reliably. A tiny stateless read-only proxy (zero trading keys) would power true second-by-second live charts.</li>
          <li><strong>Full 30-team rotation &amp; player-log ingestion:</strong> Expand <code>pipeline/ingest.py</code> to pull all 30 <code>TeamID</code> pages so every matchup on <code>projection.html</code> displays exact top-8 availability rather than injury counts alone.</li>
          <li><strong>Automated post-game settlement &amp; calibration tracking:</strong> Run a 10:00 UTC daily job matching official NBA finals (<code>game_status == 3</code>) against yesterday's SHA-256 ledger, updating a cumulative OOS log-loss &amp; Brier chart.</li>
          <li><strong>Link PR #7 live monitor once merged:</strong> Another parallel session owns <code>monitor.html</code> / <code>monitor.js</code> (left untouched to avoid conflicts). Once merged, add a single nav link or embed its widget from <code>markets.html</code>.</li>
          <li><strong>Switch GitHub Pages to Actions-only source:</strong> Eliminates duplicate legacy vs workflow deployment cancellations on push to <code>main</code>.</li>
        </ul>
      </div>

      <div class="card">
        <h2>Simplifying Charts &amp; Reducing Noise</h2>
        <ul class="clean-list">
          <li><strong>Keep one Y-axis (probability / dollars $0–$1):</strong> Never overlay raw contract volume on a dual Y-axis; show volume in the hover tooltip or a compact separate bar strip.</li>
          <li><strong>Separate pre-game vs in-game scales:</strong> Pre-game markets trade in tight ~$0.05 bands (zoom Y-axis to highlight ticks), whereas live Q4 markets swing $0.00–$1.00 (anchor full 0–1 scale so $0.10+ jumps stay visually proportional).</li>
          <li><strong>Annotate only threshold-crossing jumps (&ge; $0.10):</strong> Avoid cluttering charts with minor 1–2&cent; noise; pair each jump dot with a synchronized table row containing contemporaneous official links.</li>
          <li><strong>Progressive disclosure for depth ladders:</strong> Show best bid/ask + spread in the main table and reveal the full 10-level orderbook only for the selected market.</li>
          <li><strong>Lead with disagreement, not fake precision:</strong> Display <code>|Est A &minus; Est B|</code> first with tabular-aligned decimals rounded to 0.1% — never imply false certainty like 58.3742%.</li>
        </ul>
      </div>
    </section>

    <section class="card">
      <div class="card-head"><h2>Questions &amp; Missing Info Needed Before Decisions</h2><span class="badge badge-amber">5 Key Decisions</span></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th class="num">#</th><th>Question / Missing Info</th><th>Decision Blocked</th><th>How to Discover / Resolve</th><th>Ref</th></tr></thead>
          <tbody>{q_html}</tbody>
        </table>
      </div>
    </section>
    """
    return page_shell("suggestions.html", "Suggestions & Tools", "Connected tools audit, live/interactive roadmap, chart simplification, and decision questions.", body, built_utc=d["built_utc"])


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Zencoryx2 dashboard JSON, ledger, and 11 static HTML pages.")
    parser.add_argument("--live-clock", action="store_true", help="Evaluate freshness gates against current UTC.")
    parser.add_argument("--verify-ledger", action="store_true", help="Verify SHA-256 hashes in data/ledger.json and exit without rebuilding.")
    args = parser.parse_args()

    if args.verify_ledger:
        ledger_path = DATA / "ledger.json"
        if not ledger_path.is_file():
            print(f"[verify] ERROR: {ledger_path} not found.")
            return 1
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        res = verify_ledger(ledger)
        if res["ok"]:
            print(f"[verify] PASS: {res['valid_hashes']}/{res['total_entries']} SHA-256 canonical digests valid (0 tampered, 0 post-tip bets).")
            return 0
        print(f"[verify] FAIL: tampered={res['tampered_ids']} post_tip_bets={res['post_tip_bet_ids']}")
        return 1

    ref_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if args.live_clock else SNAPSHOT_REF_UTC
    d = compute_dashboard(ref_utc)

    # Write ledger & generated dashboard JSON (strictly separated surfaces)
    (DATA / "ledger.json").write_text(json.dumps(d["ledger"], indent=2) + "\n")
    gen_dir = DATA / "generated"
    gen_dir.mkdir(parents=True, exist_ok=True)
    pub = {
        "built_utc": d["built_utc"],
        "gates": d["gates"],
        "pinned_hca": d["pinned_hca"],
        "baselines": d["baselines"],
        "injury_diff": d["inj_diff"],
        "jumps": d["jumps"],
        "leaderboard": d["leaderboard"],
        "ledger_check": d["ledger_check"],
        "surfaces": d["surfaces"],
    }
    (gen_dir / "dashboard.json").write_text(json.dumps(pub, indent=2) + "\n")

    pages = {
        "index.html": render_index(d),
        "projection.html": render_projection(d),
        "bet.html": render_bet(d),
        "markets.html": render_markets(d),
        "injuries.html": render_injuries(d),
        "strategy.html": render_strategy(d),
        "ledger.html": render_ledger(d),
        "standings.html": render_standings(d),
        "data.html": render_data(d),
        "review.html": render_review(d),
        "suggestions.html": render_suggestions(d),
    }
    for fname, content in pages.items():
        (ROOT / fname).write_text(content, encoding="utf-8")
        print(f"[build] wrote {fname} ({len(content):,} bytes)")

    print(f"[build] wrote data/ledger.json ({d['ledger_check']['total_entries']} verified SHA-256 entries)")
    print(f"[build] wrote data/generated/dashboard.json (projections={d['surfaces']['projection']['count']}, bets={d['surfaces']['bet']['count']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
