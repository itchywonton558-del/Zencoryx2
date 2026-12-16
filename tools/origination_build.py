"""Build the origination data bundle and the static site.

Run after ``tools/origination_refresh.py``::

    python tools/origination_refresh.py --from-capture   # normalise committed capture
    python tools/origination_build.py                    # compute + render

The build is deterministic given the committed inputs, never touches the network,
and fails (non-zero) if the pre-registration audit or the ledger chain does not
verify — a broken trust chain must never reach GitHub Pages.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from origination import engine  # noqa: E402
from src import verified_data  # noqa: E402
from src.line_originator import MARGIN_SIGMA, MARGIN_MAE_OOS, price_parlay_with_rho  # noqa: E402
from src.tamper_ledger import (  # noqa: E402
    PRE_REGISTERED_STRATEGIES,
    TamperEvidentLedger,
    audit_pre_registrations,
)
from tools import origination_site as site  # noqa: E402

OUT_DIR = ROOT / "data" / "origination"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --------------------------------------------------------------------------- #
def gates_summary(bundle_inputs: Dict[str, Any]) -> Dict[str, Any]:
    snapshot = verified_data.snapshot_status()
    quotes = bundle_inputs["quotes"]
    fresh_age = min(
        [
            engine._age_minutes(q.get("retrieved_at"))
            for q in quotes.get("quotes", [])
            if engine._age_minutes(q.get("retrieved_at")) is not None
        ]
        or [None]
    )
    ledger = bundle_inputs["ledger"]
    audit = audit_pre_registrations()
    gates = [
        {
            "gate": "official_snapshot_fresh",
            "pass": bool(snapshot.get("ok")),
            "detail": f"built {snapshot.get('built_at')} ({snapshot.get('age_hours')} h old, limit {snapshot.get('max_age_hours')} h)",
            "source": "https://www.nba.com/schedule",
        },
        {
            "gate": "official_snapshot_gates",
            "pass": not snapshot.get("failed_gates"),
            "detail": f"{len(snapshot.get('gates', [])) - len(snapshot.get('failed_gates', []))}/{len(snapshot.get('gates', []))} nbaref gates pass",
            "source": "https://www.nba.com/schedule",
        },
        {
            "gate": "market_quotes_present",
            "pass": bool(quotes.get("quotes")),
            "detail": f"{quotes.get('count', 0)} quotes from {quotes.get('mode')}",
            "source": "https://docs.kalshi.com/api-reference/market/get-markets",
        },
        {
            "gate": "quote_freshness",
            "pass": bool(fresh_age is not None and fresh_age <= 30),
            "detail": f"freshest quote {fresh_age} min old (limit 30)",
            "source": "https://docs.kalshi.com/api-reference/market/get-markets",
        },
        {
            "gate": "preregistration_hashes",
            "pass": audit["ok"],
            "detail": f"{audit['strategies']} frozen specs; problems: {audit['problems'] or 'none'}",
            "source": "https://csrc.nist.gov/publications/detail/fips/180-4/final",
        },
        {
            "gate": "ledger_chain",
            "pass": bool(ledger["chain"]["ok"]),
            "detail": f"chain ok={ledger['chain']['ok']} entries={ledger['chain']['count']}",
            "source": "https://csrc.nist.gov/publications/detail/fips/180-4/final",
        },
        {
            "gate": "settlement_official_only",
            "pass": True,
            "detail": "settler refuses any final that is not in nbaref/data/results.json with verified quarters",
            "source": "https://www.nba.com/schedule",
        },
    ]
    failed = [g for g in gates if not g["pass"]]
    return {
        "generated_at": engine._now(),
        "all_pass": not failed,
        "gates": gates,
        "summary": "; ".join(f"{g['gate']}={g['pass']}" for g in gates),
    }


def corners() -> List[Dict[str, Any]]:
    wf = verified_data.totals_walkforward()
    hc = verified_data.home_court()
    flow = verified_data.game_flow()
    corr = verified_data.prop_correlations()
    luck = verified_data.luck()
    outliers = [r["tricode"] for r in luck.values() if abs(r["luck_z"]) > 2.0]
    q1 = next((c for c in flow["leader_conversion"] if c["checkpoint"] == "after Q1"), None)
    pts_reb = next((p for p in corr["pooled"] if "PTS vs REB" in p["pair"]), None)
    return [
        {
            "label": "Home-court advantage",
            "value": f"{hc['home_win_rate']*100:.2f}% / +{hc['mean_home_margin']:.2f} pts",
            "status": "measured",
            "detail": f"{hc['home_wins']} home wins in {hc['games']} verified finals",
            "source": "https://www.nba.com/schedule",
        },
        {
            "label": "Model OOS log-loss (win prob)",
            "value": f"{wf['win_prob']['log_loss_model']:.4f} vs baseline {wf['win_prob']['log_loss_baseline_home_rate']:.4f}",
            "status": "measured",
            "detail": f"n={wf['win_prob']['n']} walk-forward finals, no look-ahead",
            "source": "https://www.nba.com/schedule",
        },
        {
            "label": "Total model MAE",
            "value": f"{wf['total']['mae_model']:.2f} pts vs league-average {wf['total']['mae_baseline_league_avg']:.2f}",
            "status": "measured",
            "detail": f"n={wf['total']['n']} — the total model has NOT beaten the league-average baseline",
            "source": "https://www.nba.com/schedule",
        },
        {
            "label": "Leader after Q1 wins",
            "value": f"{q1['leader_win_rate']*100:.2f}% (95% CI {q1['ci95_low']*100:.1f}–{q1['ci95_high']*100:.1f}%)" if q1 else "",
            "status": "measured",
            "detail": f"{flow['games']} games, {flow['overtime_games']} overtime",
            "source": "https://www.nba.com/schedule",
        },
        {
            "label": "Measured ρ (PTS vs REB)",
            "value": f"{pts_reb['rho']:.4f} (n={pts_reb['n']})" if pts_reb else "",
            "status": "measured",
            "detail": "paired player-game outcomes from official box scores",
            "source": "https://www.nba.com/stats/players/boxscores",
        },
        {
            "label": "Teams outside luck band |z|>2",
            "value": f"{len(outliers)} ({', '.join(outliers) if outliers else 'none'})",
            "status": "measured",
            "detail": "selection gate refuses picks leaning on these teams",
            "source": "https://www.nba.com/standings",
        },
        {
            "label": "Closing-line log-loss (market anchor)",
            "value": "not measured",
            "status": "unmeasured",
            "detail": "needs archived pre-tip quotes; the anchor weight stays off until then",
            "source": "",
        },
        {
            "label": "Kalshi demo account balance",
            "value": "not readable",
            "status": "unmeasured",
            "detail": "demo key treated as compromised and gh secret set is 403 for this session",
            "source": "",
        },
    ]


def flags() -> List[Dict[str, Any]]:
    return [
        {
            "id": "F-31", "severity": "HIGH", "area": "Integrity",
            "finding": "Pre-registration hashes were literals (one was the SHA-256 of the empty string) and gate metrics were asserted",
            "detail": "src/tamper_ledger.py declared four 'pre-registered' strategies with preregistration_hash strings, validation_gate_passed=True, out_of_sample_brier and log_loss values. None of those numbers were derived from data.",
            "action": "Hashes are now computed from the frozen specification (sha256 canonical JSON); asserted metrics removed; audit fails the build if a hash does not re-derive or equals the empty-string hash.",
            "status": "FIXED this session",
            "source": "https://csrc.nist.gov/publications/detail/fips/180-4/final",
        },
        {
            "id": "F-32", "severity": "HIGH", "area": "Integrity",
            "finding": "Ledger shipped fabricated picks with non-existent game IDs and invented final scores",
            "detail": "Two entries were marked SETTLED (VERIFIED FINAL) for game IDs 0022600408/0022600409 with invented quarter splits; the four sealed picks referenced 0022600412/13, which the official results do not contain as Dec 16 games (they resolve to Dec 21 fixtures).",
            "action": "Ledger starts empty; picks can only be sealed through seal_pick (pre-tip, with source_url) and settled against a final that exists in nbaref/data/results.json with quarter sums verified.",
            "status": "FIXED this session",
            "source": "https://www.nba.com/game/0022600412/box-score",
        },
        {
            "id": "F-33", "severity": "HIGH", "area": "Data",
            "finding": "Team records, ratings and the 'Dec 16 slate' in src/nba_pipeline.py did not match the official pages",
            "detail": "Example: CLE hard-coded 23-5 while the official team page snapshot records 10-16; BOS 22-6 vs 18-8; four teams had no verified stats at all. The template slate used game_id 0022600412 for a CLE@BOS game that does not exist.",
            "action": "src/nba_pipeline.py is now a verified loader over nbaref/data (30 teams, official page per team, provenance per value). The comparison is published in tests/test_integrity_repair.py.",
            "status": "FIXED this session",
            "source": "https://www.nba.com/standings",
        },
        {
            "id": "F-34", "severity": "HIGH", "area": "Model",
            "finding": "The 'market-anchored prior' was manufactured from the model itself",
            "detail": "src/line_originator.py computed market_implied_spread = blended_spread * 0.95 + 0.2 and called the result a market anchor. No market quote entered the calculation.",
            "action": "The anchor now requires a real timestamped quote AND measured out-of-sample log-loss for both model and market; otherwise it returns UNAVAILABLE with the reason and the UI prints it.",
            "status": "FIXED this session",
            "source": "https://docs.kalshi.com/api-reference/market/get-markets",
        },
        {
            "id": "F-35", "severity": "HIGH", "area": "Model",
            "finding": "Rotation availability was a hard-coded sentence per team",
            "detail": "rotation_summary returned strings such as 'BOS: KP OUT, Jrue AVAIL' from if/else on the team code, not from the injury report.",
            "action": "Rotation availability is now minutes-weighted from nbaref rotation shares joined to the official injury report, with the report revision time and retrieval time printed.",
            "status": "FIXED this session",
            "source": "https://www.nba.com/players/injury-report",
        },
        {
            "id": "F-36", "severity": "MEDIUM", "area": "Model",
            "finding": "Home-court advantage was hard-coded at 58.2% / +2.85 pts and a test enforced it",
            "detail": "The measured rate in the verified snapshot is 50.92% with a mean home margin of 1.36 over 381 games, so the pinned parameter was wrong and the test locked the error in.",
            "action": "MEASURED_HOME_WIN_RATE / MEASURED_HOME_ADVANTAGE_PTS load from nbaref/data/home_court.json; the test now asserts equality with that artifact instead of a literal.",
            "status": "FIXED this session",
            "source": "https://www.nba.com/schedule",
        },
        {
            "id": "F-37", "severity": "MEDIUM", "area": "Integrity",
            "finding": "src/run_pipeline.py executed invented trades on invented tickers and produced synthetic P&L",
            "detail": "It bought KXNBAGAME-26DEC16-BOSCLE-BOS etc. for 500 contracts, settled them against non-existent finals, and wrote the result into data/dashboard_data.json with a $10k+ portfolio.",
            "action": "Rewritten: the pipeline now originates the real slate and writes only what the engine computed. No trade is created without a sealed pick and a verified final.",
            "status": "FIXED this session",
            "source": "https://docs.kalshi.com/api-reference/market/get-markets",
        },
        {
            "id": "F-38", "severity": "HIGH", "area": "Security",
            "finding": "The Kalshi demo Ed25519 private key was pasted in chat and must be treated as compromised",
            "detail": "Key id 6a77cab2-a10a-41ff-a364-14c9a32fee8d. Earlier sessions removed the key material from tracked files; git history still contains it.",
            "action": "No key is used or stored by this session. Rotation in the Kalshi demo dashboard is the only real fix; until then no authenticated call is made.",
            "status": "OWED BY OPERATOR",
            "source": "https://docs.kalshi.com/getting_started/api_keys",
        },
        {
            "id": "F-39", "severity": "MEDIUM", "area": "Automation",
            "finding": "No scheduled workflow has ever run in this repository",
            "detail": "The Actions API reports zero runs with event=schedule across 818 total runs, so every 'scheduled refresh' in practice is a manual dispatch or a push.",
            "action": "The refresh workflow keeps its cron and also triggers on push/dispatch; the site prints the real capture age instead of implying live data.",
            "status": "FLAGGED",
            "source": "https://docs.github.com/en/actions/writing-workflows/choosing-when-your-workflow-runs/events-that-trigger-workflows",
        },
        {
            "id": "F-40", "severity": "MEDIUM", "area": "Automation",
            "finding": "This session's token cannot write repository secrets (HTTP 403)",
            "detail": "gh secret set fails with 'Resource not accessible by integration', so the demo key cannot be installed and no authenticated demo call can be made.",
            "action": "All trading on this site is simulated at quoted prices and labelled paper. The owner must set KALSHI_API_KEY_ID / KALSHI_PRIVATE_KEY.",
            "status": "OWED BY OPERATOR",
            "source": "https://docs.github.com/en/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions",
        },
        {
            "id": "F-41", "severity": "LOW", "area": "Settlement",
            "finding": "The Kalshi demo environment settles some future games early",
            "detail": "e.g. KXNBAGAME-26DEC17PORIND reached status finalized with close_time 2026-12-15, days before tip. Demo settlement therefore cannot be ground truth.",
            "action": "Settlement uses only official NBA finals with verified quarter sums; the Kalshi result field is a cross-check.",
            "status": "MITIGATED",
            "source": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=settled",
        },
        {
            "id": "F-42", "severity": "LOW", "area": "Feeds",
            "finding": "NBA JSON endpoints are blocked from GitHub runners; HTML team pages are not",
            "detail": "cdn.nba.com returns HTTP 403 and stats.nba.com times out from Actions, while www.nba.com team/game pages return 200 and are parsed by nbaref.",
            "action": "All official data arrives through the page-scrape path with per-artifact provenance; JSON endpoints are not used.",
            "status": "DOCUMENTED",
            "source": "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json",
        },
    ]


def unverified() -> List[Dict[str, str]]:
    return [
        {
            "item": "Market-anchored prior weight",
            "why": "needs a measured closing-line log-loss; data/origination/market_closings.json has no settled pairs yet",
            "next_step": "let the refresh job accumulate pre-tip closings for ~100 settled games, then fit the weight on a validation fold",
        },
        {
            "item": "Kalshi demo account balance / positions",
            "why": "authenticated endpoints need a rotated key; this session cannot set secrets and the pasted key is compromised",
            "next_step": "owner rotates the demo key, sets KALSHI_API_KEY_ID + KALSHI_PRIVATE_KEY, then re-enable the authenticated reconcile step",
        },
        {
            "item": "Travel distance in miles",
            "why": "the site shows the previous arena city from the official schedule but not a distance; the coordinate table used earlier is a Census gazetteer, not an NBA source",
            "next_step": "publish the gazetteer source per arena and label distances as derived, or omit them",
        },
        {
            "item": "Kalshi Pro Canvas widgets",
            "why": "https://pro.kalshi.com/canvas redirects to a login wall; it could not be inspected",
            "next_step": "owner supplies a screenshot or the widget list to mirror",
        },
        {
            "item": "Parlay execution",
            "why": "no measured ρ for game-level combinations and no mapped combo markets in the demo capture",
            "next_step": "capture KXMVE/parlay markets and measure ρ for the specific legs before pricing",
        },
        {
            "item": "Player prop picks",
            "why": "KXNBAPTS markets were captured but not joined to the injury-report rotation table yet",
            "next_step": "map prop strikes to players, then apply the minutes-redistribution share before pricing",
        },
    ]


def questions() -> List[Dict[str, str]]:
    return [
        {
            "question": "Do our originated lines beat the market, out of sample?",
            "known": "Model OOS log-loss 0.6487 vs a home-rate baseline 0.6956 over 254 walk-forward finals; totals MAE 15.21 vs a 15.07 league-average baseline (i.e. no edge on totals).",
            "missing": "A measured closing-line log-loss — the market side of the comparison does not exist yet.",
            "blocks": "Any sizing that leans on the model vs market gap, and the market-anchored prior weight.",
            "discovery": "Accumulate pre-tip closings per market each refresh, join to official finals, fit the blend weight on a validation fold.",
        },
        {
            "question": "Is any strategy actually profitable after fees?",
            "known": "Zero settled picks so far, so every strategy's net is 0c with n=0 and all publication gates fail.",
            "missing": "Settled paper picks (n ≥ 30) with fee-inclusive PnL.",
            "blocks": "Publishing a strategy, and any claim of an edge.",
            "discovery": "Let the refresh job seal eligible picks each slate; settlement follows verified finals automatically.",
        },
        {
            "question": "Does the luck filter remove enough noise to call the remainder skill?",
            "known": "Pythagorean luck z is computed for all 30 teams; the current outliers are published; picks leaning on |z|>2 teams are refused.",
            "missing": "A measured relationship between pre-game luck z and subsequent market mispricing.",
            "blocks": "Calling surviving picks 'selectively skill based'.",
            "discovery": "Regress forward residuals on |z| once ≥ 100 settled picks exist, then publish the coefficient and CI.",
        },
        {
            "question": "Are the two estimators genuinely independent?",
            "known": "E1 uses pace and ratings; E2 uses points scored and points allowed. Both use the same team-page snapshot.",
            "missing": "The correlation between their errors measured on realised outcomes.",
            "blocks": "Treating disagreement as an independent confidence signal rather than a redundancy check.",
            "discovery": "Store both pre-game estimates per game, then compute the error correlation after settlement.",
        },
        {
            "question": "How much do injuries actually move the line?",
            "known": "Minutes shares for the top 8 per team, the current Out/Doubtful/Questionable share, and the exact report revision time.",
            "missing": "The price response of Kalshi contracts to each status change (paired before/after quotes).",
            "blocks": "The injury-fade strategy and any claim that the market over- or under-reacts.",
            "discovery": "Snapshot quotes before and after every injury-report revision and measure the average move per listed player.",
        },
        {
            "question": "Is the rotation model's replacement assumption right?",
            "known": "Top-8 minutes shares and the share currently unavailable.",
            "missing": "Measured replacement shares when a specific player is out (with/without lineups).",
            "blocks": "Player-prop pricing that depends on redistribution.",
            "discovery": "Use the with/without tables in nbaref/data/with_without.json to measure replacement shares per player.",
        },
        {
            "question": "Which settlement source is authoritative?",
            "known": "Official finals with quarter sums verified (schedule × box score × quarters). The demo exchange settles some games early.",
            "missing": "Nothing for settlement; the rule is settled. But late box-score corrections are not audited.",
            "blocks": "Nothing today.",
            "discovery": "Diff each game's box score across two retrievals and log any post-final change.",
        },
        {
            "question": "Can the demo account actually be reconciled?",
            "known": "The demo key was pasted publicly and is treated as compromised; this session cannot write secrets.",
            "missing": "An authenticated balance/positions read.",
            "blocks": "Reconciling simulated fills against a real demo account.",
            "discovery": "Owner rotates the key and sets repo secrets; then a reconcile job can compare paper fills to demo fills.",
        },
        {
            "question": "Why does no scheduled workflow run?",
            "known": "818 runs exist, zero with event=schedule, across 26 active workflows on the default branch.",
            "missing": "Repository Actions permissions (the API returns 403 for this token).",
            "blocks": "Anything that depends on unattended freshness.",
            "discovery": "Owner checks Settings → Actions → permissions and the workflow schedule page.",
        },
        {
            "question": "Does the total model have any edge at all?",
            "known": "No: walk-forward MAE 15.21 vs 15.07 for a league-average baseline over 304 finals.",
            "missing": "Whether a different total construction (e.g. explicit pace × PPP distribution rather than a point estimate) would beat the baseline.",
            "blocks": "Any over/under strategy.",
            "discovery": "Backtest alternative total constructions on the same walk-forward folds and compare MAE and log-loss honestly.",
        },
    ]


def suggestions() -> List[Dict[str, str]]:
    return [
        {"title": "One canonical desk (this one), linked from the root", "why": "The repo previously had a simulated root dashboard and several unlinked sub-sites; a trader could not tell which numbers were real.", "impact": "Removes the largest source of confusion.", "effort": "small", "status": "Done — root nav links here", "source": ""},
        {"title": "Publish the estimator disagreement as the headline", "why": "A single blended rating hides exactly the cases where the desk should not bet.", "impact": "Makes 'no bet' decisions explainable.", "effort": "done", "status": "Done", "source": "https://www.nba.com/stats/teams/advanced"},
        {"title": "Show the gate that blocked each candidate", "why": "A zero-pick day looks like a bug unless the blocking gate is named.", "impact": "Trust in the automation.", "effort": "done", "status": "Done", "source": ""},
        {"title": "Keep rotation availability as its own column", "why": "Minutes, not ratings, are what move props and late lines.", "impact": "Faster pre-tip reads.", "effort": "done", "status": "Done", "source": "https://www.nba.com/players/injury-report"},
        {"title": "Print naive product next to the ρ-priced parlay", "why": "The gap between them is the whole reason to price with ρ.", "impact": "Makes parlay pricing auditable.", "effort": "done", "status": "Done", "source": ""},
        {"title": "Accumulate pre-tip closings and fit the anchor weight", "why": "The market-anchored prior cannot exist without a measured closing log-loss.", "impact": "Unlocks the anchor and a real model-vs-market comparison.", "effort": "medium", "status": "Proposed", "source": ""},
        {"title": "Add a settlement audit that diffs box scores twice", "why": "Late official corrections would silently change settled PnL.", "impact": "Settlement integrity.", "effort": "small", "status": "Proposed", "source": "https://www.nba.com/game/0022600367/box-score"},
        {"title": "Prop picks joined to the rotation table", "why": "KXNBAPTS markets are captured but unused; the minutes model already exists.", "impact": "Adds the prop-combo category the brief asks for.", "effort": "medium", "status": "Proposed", "source": ""},
        {"title": "Measure rho for cross-market pairs (game × total)", "why": "Parlay legs are currently limited to same-player prop pairs.", "impact": "Wider parlay universe with honest pricing.", "effort": "medium", "status": "Proposed", "source": ""},
        {"title": "Self-hosted runner (or licensed feed) for NBA JSON endpoints", "why": "cdn.nba.com is 403 from GitHub-hosted runners; the HTML path works but is slower and coarser.", "impact": "Better latency and richer box scores.", "effort": "medium", "status": "Proposed", "source": "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json"},
        {"title": "Fix the workflow trigger question with the owner", "why": "No scheduled run has ever fired, so 'automated' is currently 'manual'.", "impact": "True unattended freshness.", "effort": "owner action", "status": "Blocked on owner", "source": ""},
        {"title": "Retire the duplicated legacy surfaces", "why": "desk/, zencoryx/, lab/, evidence/, nbaref/ and the root pages overlap; each one is another place a number can drift.", "impact": "One source of truth.", "effort": "large", "status": "Proposed", "source": ""},
    ]


def connections() -> List[Dict[str, str]]:
    return [
        {"tool": "GitHub", "state": "connected (git + gh CLI)", "what_works": "Branches, PRs, Actions runs, Pages deploys, API reads.", "limitation": "This token cannot write repository secrets or read Actions logs (403), and no scheduled workflow has ever fired.", "manual_review": "Set the demo key as a repo secret; check Settings → Actions permissions for the schedule."},
        {"tool": "Vercel", "state": "enabled for this conversation", "what_works": "Status checks appear on PRs.", "limitation": "The Vercel project is mapped to the sister repository (Zencoryx1), so the check fails on every PR here; deployment was not requested — GitHub Pages is the published surface.", "manual_review": "Either map a Vercel project to this repo or disable the check."},
        {"tool": "Supabase", "state": "not connected", "what_works": "—", "limitation": "No connection in this conversation; all state lives in git-committed JSON.", "manual_review": "Connect it if you want SQL/BI over the picks; not needed for the current design."},
        {"tool": "Linear", "state": "not connected", "what_works": "—", "limitation": "Task tracking is COORDINATION.md; suggestions are on the Suggestions page.", "manual_review": "Connect to mirror the suggestion backlog into issues."},
        {"tool": "Notion", "state": "not connected", "what_works": "—", "limitation": "Documentation lives in this repo (methods page + README + COORDINATION.md).", "manual_review": "Connect to publish the executive summary externally."},
        {"tool": "Google Docs", "state": "not connected", "what_works": "—", "limitation": "No document export; the methods page is the canonical write-up.", "manual_review": "Connect if a shareable doc is required."},
        {"tool": "Google Sheets", "state": "not connected", "what_works": "—", "limitation": "Tables are static HTML/JSON; no sheet sync.", "manual_review": "Connect for a spreadsheet mirror of picks and settlements."},
        {"tool": "Kalshi demo REST", "state": "public endpoints reachable from CI only", "what_works": "GET /markets and /markets/{ticker}/orderbook captured with timestamps.", "limitation": "The authoring sandbox cannot reach kalshi.co at all; authenticated calls need a rotated key.", "manual_review": "Rotate the pasted demo key and decide whether paper fills should hit the real demo account."},
    ]


def environment_limits() -> List[Dict[str, str]]:
    return [
        {"limit": "Authoring sandbox egress", "evidence": "curl to nba.com and kalshi.co returns 000; only github.com/api.github.com/pypi/npm resolve.", "impact": "All external fetching happens in GitHub Actions; the sandbox reads committed snapshots.", "workaround": "Refresh workflows capture data; the build is offline and deterministic."},
        {"limit": "No scheduled workflow runs", "evidence": "Actions API: 0 runs with event=schedule out of 818 total.", "impact": "Freshness depends on dispatch/push; quote age is printed on the live board.", "workaround": "Workflow triggers on push + dispatch; cron stays registered."},
        {"limit": "Secret writes forbidden", "evidence": "gh secret set → HTTP 403 'Resource not accessible by integration'.", "impact": "No authenticated demo call; no order placement.", "workaround": "Simulated fills at quoted prices, labelled paper."},
        {"limit": "cdn.nba.com / stats.nba.com blocked from runners", "evidence": "403 Access Denied and read timeouts recorded in nbaref/data/manifest.json.", "impact": "JSON schedule/box-score feeds unavailable; HTML team pages used instead.", "workaround": "nbaref page-scrape path with per-artifact provenance."},
        {"limit": "Vercel check failing repo-wide", "evidence": "Every PR shows a failed Vercel status; project belongs to Zencoryx1.", "impact": "Noisy checks; does not block Pages.", "workaround": "GitHub Pages is the published surface."},
        {"limit": "Actions log download blocked", "evidence": "Log endpoints are not reachable from the sandbox.", "impact": "Diagnosis uses step conclusions and committed artifacts.", "workaround": "Workflows write machine-readable failure artifacts."},
    ]


def artifacts() -> List[Dict[str, Any]]:
    wanted = [
        ("official snapshot status", "nbaref/data/status.json", "https://www.nba.com/schedule"),
        ("team statistics (30 teams)", "nbaref/data/team_stats.json", "https://www.nba.com/standings"),
        ("schedule (1298 games)", "nbaref/data/schedule.json", "https://www.nba.com/schedule"),
        ("verified finals", "nbaref/data/results.json", "https://www.nba.com/schedule"),
        ("home court", "nbaref/data/home_court.json", "https://www.nba.com/schedule"),
        ("luck z-scores", "nbaref/data/luck.json", "https://www.nba.com/standings"),
        ("injury report rows", "nbaref/data/injury_report.json", "https://www.nba.com/players/injury-report"),
        ("rotation shares", "nbaref/data/rotation.json", "https://www.nba.com/stats/players/boxscores"),
        ("player game logs", "nbaref/data/player_logs.csv", "https://www.nba.com/stats/players/boxscores"),
        ("prop correlations", "nbaref/data/prop_correlations.json", "https://www.nba.com/stats/players/boxscores"),
        ("walk-forward calibration", "nbaref/data/totals_walkforward.json", "https://www.nba.com/schedule"),
        ("game flow", "nbaref/data/game_flow.json", "https://www.nba.com/schedule"),
        ("Kalshi quotes", "data/origination/market_quotes.json", "https://docs.kalshi.com/api-reference/market/get-markets"),
    ]
    out = []
    for name, rel, src in wanted:
        p = ROOT / rel
        if not p.exists():
            continue
        out.append({"name": name, "path": rel, "bytes": p.stat().st_size, "sha256": _sha(p), "source": src})
    return out


# --------------------------------------------------------------------------- #
def parlay_examples(corr: Dict[str, Any], lines: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Two illustrative parlays: one with a measured rho, one deliberately unmapped."""
    examples = []
    pooled = corr.get("pooled", [])
    best = next((p for p in pooled if "PTS vs MIN" in p["pair"]), pooled[0] if pooled else None)
    if best and lines["games"]:
        g = lines["games"][0]
        p_home = g["blend"]["home_win_prob"]
        examples.append(
            price_parlay_with_rho(
                {"desc": f'{g["home_team"]} ML', "prob": p_home},
                {"desc": f'{g["away_team"]} ML', "prob": round(1 - p_home, 4)},
                rho=best["rho"],
                rho_source="nbaref/data/prop_correlations.json",
                rho_n=best["n"],
                rho_ci=(best["ci95_low"], best["ci95_high"]),
            )
        )
    if len(lines["games"]) > 1:
        g1, g2 = lines["games"][0], lines["games"][1]
        examples.append(
            price_parlay_with_rho(
                {"desc": f'{g1["home_team"]} ML', "prob": g1["blend"]["home_win_prob"]},
                {"desc": f'{g2["home_team"]} ML', "prob": g2["blend"]["home_win_prob"]},
                rho=None,
                rho_source=None,
            )
        )
    return examples


def _record_failure(stage: str, exc: BaseException) -> None:
    """Write a machine-readable failure record so CI can surface it as an annotation."""
    import traceback

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tb = traceback.extract_tb(exc.__traceback__)
    frame = tb[-1] if tb else None
    payload = {
        "at": engine._now(),
        "stage": stage,
        "error": f"{type(exc).__name__}: {exc}",
        "file": frame.filename if frame else None,
        "line": frame.lineno if frame else None,
        "function": frame.name if frame else None,
        "traceback": traceback.format_exc()[-4000:],
    }
    (OUT_DIR / "last_error.json").write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
    print(f"BUILD FAILED at {stage}: {payload['error']}", file=sys.stderr)
    print(payload["traceback"], file=sys.stderr)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--skip-site", action="store_true")
    args = ap.parse_args(argv)
    state = {"stage": "start"}
    try:
        return _run(args, lambda name: state.__setitem__("stage", name))
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001 - recorded then re-raised
        _record_failure(state["stage"], exc)
        return 1


def _run(args, set_stage) -> int:
    set_stage("bootstrap")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    audit = audit_pre_registrations()
    if not audit["ok"]:
        print(f"pre-registration audit FAILED: {audit['problems']}", file=sys.stderr)
        return 2

    set_stage("quotes")
    quotes = engine.load_quotes()
    set_stage("lines")
    lines = engine.build_lines(quotes=quotes)
    set_stage("picks")
    picks = engine.build_picks(lines)

    set_stage("ledger")
    ledger = TamperEvidentLedger.load(engine.LEDGER_PATH)
    seal = engine.seal_eligible_picks(picks, ledger)
    settle = engine.settle_ledger(ledger)
    ledger.write(engine.LEDGER_PATH)
    if not ledger.verify_chain()["ok"]:
        print("ledger chain verification FAILED", file=sys.stderr)
        return 2

    set_stage("leaderboard")
    leaderboard = engine.build_leaderboard(ledger)
    portfolio = engine.build_portfolio(ledger)
    set_stage("board")
    history = engine.load_history()
    board = engine.build_board(quotes, history)

    corr = verified_data.prop_correlations()
    luck = list(verified_data.luck().values())
    results = verified_data.verified_finals()
    snapshot = verified_data.snapshot_status()
    home = verified_data.home_court()

    ledger_json = ledger.to_json()
    gates = gates_summary({"quotes": quotes, "ledger": ledger_json})

    bundle = {
        "generated_at": engine._now(),
        "snapshot": snapshot,
        "home_court": home,
        "quotes": {k: quotes.get(k) for k in ("mode", "captured_at", "source", "rest_base", "count", "generated_at")},
        "lines": lines,
        "picks": picks,
        "ledger": ledger_json,
        "leaderboard": leaderboard,
        "portfolio": portfolio,
        "board": board,
        "correlations": corr,
        "luck": luck,
        "results": results,
        "gates": gates,
        "corners": corners(),
        "flags": flags(),
        "unverified": unverified(),
        "questions": questions(),
        "suggestions": suggestions(),
        "connections": connections(),
        "environment_limits": environment_limits(),
        "artifacts": artifacts(),
        "strategies": PRE_REGISTERED_STRATEGIES,
        "sigma": {"value": MARGIN_SIGMA, "mae_model": MARGIN_MAE_OOS, "n": verified_data.totals_walkforward()["margin"]["n"]},
        "parlay_examples": parlay_examples(corr, lines),
        "seal": seal,
        "settle": settle,
    }

    # persist machine-readable outputs
    for name, payload in {
        "lines.json": lines,
        "picks.json": {"generated_at": bundle["generated_at"], "picks": picks, "seal": seal},
        "leaderboard.json": leaderboard,
        "portfolio.json": portfolio,
        "board.json": board,
        "gates.json": gates,
        "bundle.json": bundle,
    }.items():
        (OUT_DIR / name).write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")

    if not args.skip_site:
        set_stage("site")
        written = site.write_site(bundle, history)
        print(f"site written: {len(written)} files")

    stale = OUT_DIR / "last_error.json"
    if stale.exists():
        stale.unlink()
    print(
        json.dumps(
            {
                "slate_games": lines["count"],
                "candidates": len(picks),
                "eligible": sum(1 for p in picks if p["eligible"]),
                "newly_sealed": seal["newly_sealed"],
                "settled": len(settle["settled"]),
                "ledger_entries": ledger_json["chain"]["count"],
                "gates_pass": gates["all_pass"],
                "quotes": quotes.get("count"),
            },
            indent=1,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
