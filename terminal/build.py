#!/usr/bin/env python3
"""Build the isolated static NBA terminal pages (no external runtime assets)."""
from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PAGES = {
    "index": ("Overview", "overview", "NBA Decision Terminal", "Live NBA markets, independent projections and gated strategy execution in one evidence-first workspace."),
    "markets": ("Markets", "markets", "Live market monitor", "Public Kalshi demo prices, executable depth and sharp moves. A price move is not a causal claim."),
    "projections": ("Projections", "projections", "Projection surface", "Independent estimates first. Disagreement is the headline; the blend is underneath."),
    "strategies": ("Strategies", "strategies", "Strategy lab", "Frozen hypotheses, forward gates and a measured-rho parlay calculator."),
    "picks": ("Picks", "picks", "Gated bet surface", "No recommendation is published until forward validation, provenance and execution gates pass."),
    "portfolio": ("Portfolio", "portfolio", "Paper & demo portfolio", "Simulated replay and authenticated demo execution are separate; no balance is inferred."),
    "injuries": ("Injuries", "injuries", "Injury report & rotation", "Official revision time, retrieval time, consecutive diffs and rotation availability."),
    "data": ("Data & results", "data", "Data & official results", "One row per game, quarter sums, provenance and source freshness."),
    "review": ("Flagged for review", "review", "Flagged for review", "Irregularities and unverified values are visible and never silently filled."),
    "suggestions": ("Suggestions", "suggestions", "Improve decision making", "Prioritized changes that would make the terminal more useful without overstating evidence."),
    "questions": ("Questions", "questions", "Questions & answers", "What is known, what is missing, and how to discover it before making a decision."),
    "connections": ("Connections", "connections", "Connected tools & limitations", "GitHub is the execution surface for this session. Other tools are audited, not silently assumed connected."),
}
ICONS = {
    "overview": '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    "markets": '<path d="M3 3v18h18M6 15l4-4 4 3 6-7"/><path d="M16 7h4v4"/>',
    "projections": '<path d="M4 19V9m5 10V5m5 14v-7m5 7V3"/>',
    "strategies": '<path d="M9 3h6m-5 0v7L4 19a1.3 1.3 0 0 0 1 2h14a1.3 1.3 0 0 0 1-2l-6-9V3M7 15h10"/>',
    "picks": '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 4v3"/>',
    "portfolio": '<path d="M20 8V6a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-2M3 8h17a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1h-5a3 3 0 0 1 0-6h5M16 12h.01"/>',
    "injuries": '<path d="M9 3h6v6h6v6h-6v6H9v-6H3V9h6z"/>',
    "data": '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    "review": '<path d="M5 21V3m0 1c5-3 9 3 14 0v11c-5 3-9-3-14 0"/>',
    "suggestions": '<path d="M9 18h6m-5 3h4M8 14a6 6 0 1 1 8 0c-1 .8-1 1.3-1 2H9c0-.7 0-1.2-1-2Z"/>',
    "questions": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 4 2c-1 .7-1.5 1.2-1.5 2M12 16h.01"/>',
    "connections": '<path d="M8 7h8M8 17h8M7 7a4 4 0 1 0 0 8m10-8a4 4 0 1 1 0 8M12 7v10"/>',
}


def icon(name):
    return f'<svg viewBox="0 0 24 24" aria-hidden="true">{ICONS.get(name, ICONS["overview"])}</svg>'


def nav(current):
    parts = []
    for key, (label, ident, _, _) in PAGES.items():
        if key == "review":
            parts.append('<p class="nav-caption">GOVERNANCE</p>')
        active = ' class="active"' if key == current else ""
        suffix = ' <span class="nav-tag">LOCKED</span>' if key == "picks" else (' <span class="nav-dot"></span>' if key == "markets" else "")
        parts.append(f'<a href="{key}.html"{active}>{icon(ident)}<span>{html.escape(label)}</span>{suffix}</a>')
    return "\n".join(parts)


def content(key):
    common = '''<div id="status-banner" class="status-banner"><span class="status-dot"></span><span id="status-text">Loading committed GitHub snapshot…</span><a href="https://github.com/itchywonton558-del/Zencoryx2/actions" target="_blank" rel="noopener">GitHub Actions ↗</a></div>'''
    if key == "index":
        return common + '''<section class="metric-grid" id="overview-metrics"></section>
<section class="dashboard-grid"><article class="panel chart-panel"><div class="panel-heading"><div><p class="eyebrow">KALSHI DEMO / GAME WINNER</p><h2>Contract price</h2></div><span class="badge cyan">PUBLIC REST</span></div><div id="chart-controls" class="chart-controls"></div><div id="price-chart" class="price-chart" aria-live="polite"></div><div class="chart-foot"><span>Y: YES contract price · X: observation time</span><a id="chart-source" href="https://external-api.demo.kalshi.co/trade-api/v2" target="_blank" rel="noopener">Official API ↗</a></div></article><article class="panel book-panel"><div class="panel-heading"><div><p class="eyebrow">LIQUIDITY</p><h2>Order book</h2></div><span class="badge">DEMO</span></div><div id="book-summary" class="book-summary"></div><div id="book-table"></div></article></section>
<section class="panel"><div class="panel-heading"><div><p class="eyebrow">TOPIC / EVENT</p><h2>NBA markets</h2></div><a class="text-link" href="markets.html">Open market monitor →</a></div><div id="overview-markets"></div></section>
<section class="dashboard-grid"><article class="panel"><div class="panel-heading"><div><p class="eyebrow">RESEARCH</p><h2>Strategy leaderboard</h2></div><a class="text-link" href="strategies.html">View strategies →</a></div><div id="overview-strategies"></div></article><article class="panel"><div class="panel-heading"><div><p class="eyebrow">EVIDENCE</p><h2>What needs attention</h2></div><a class="text-link" href="review.html">Review flags →</a></div><div id="overview-flags"></div></article></section>'''
    if key == "markets":
        return common + '''<section class="panel"><div class="panel-heading"><div><p class="eyebrow">PUBLIC DEMO / 5 SECOND POLL</p><h2>Interactive price chart</h2></div><span class="badge cyan">NO CREDENTIALS IN BROWSER</span></div><div id="chart-controls" class="chart-controls"></div><div id="price-chart" class="price-chart" aria-live="polite"></div><div class="chart-foot"><span>Time windows: seconds, minutes or hours. No interpolation.</span><a id="chart-source" href="https://external-api.demo.kalshi.co/trade-api/v2" target="_blank" rel="noopener">Official API ↗</a></div></section>
<section class="dashboard-grid"><article class="panel"><div class="panel-heading"><div><p class="eyebrow">PRICE LEVELS</p><h2>Order-book depth</h2></div><span class="badge">CONTRACTS</span></div><div id="book-summary" class="book-summary"></div><div id="book-table"></div></article><article class="panel"><div class="panel-heading"><div><p class="eyebrow">≥ $0.10</p><h2>Sharp moves</h2></div><span class="badge amber">CAUSE UNVERIFIED</span></div><div id="jump-table"></div></article></section>
<section class="panel"><div class="panel-heading"><div><p class="eyebrow">TOPICS KEPT SEPARATE</p><h2>Events & contracts</h2></div><div class="inline-controls"><select id="topic-filter" aria-label="Topic"><option value="all">All topics</option><option value="KXNBAGAME">Game winner</option><option value="KXNBATOTAL">Game total</option><option value="KXNBASPREAD">Spread</option><option value="KXNBAPTS">Player points</option></select><select id="status-filter" aria-label="Status"><option value="all">All statuses</option><option value="active">Active</option><option value="settled">Settled</option></select><input id="market-search" type="search" placeholder="Search event, team or ticker" aria-label="Search markets"></div></div><div id="market-table"></div><div id="market-pagination" class="pagination"></div></section>
<section class="panel"><div class="panel-heading"><div><p class="eyebrow">HISTORICAL / PRODUCTION</p><h2>Verified sharp-move context</h2></div><span class="badge amber">NOT DEMO</span></div><div id="production-table"></div><p class="muted">Production archive is separate from the demo chart. Official NBA play-by-play is context only; it does not prove causation.</p></section>'''
    if key == "projections":
        return common + '''<section class="panel"><div class="panel-heading"><div><p class="eyebrow">PRIMARY CONFIDENCE SIGNAL</p><h2>Estimator disagreement</h2></div><span class="badge cyan">PROJECTION ONLY</span></div><div id="projection-summary"></div><p class="muted">Estimator A: possessions × points-per-possession. Estimator B: EB-shrunk traditional/opponent model. The blend is displayed underneath, never as the headline.</p></section><section class="panel"><div class="panel-heading"><div><p class="eyebrow">ROLLING SLATE</p><h2>Game projections</h2></div><input id="projection-search" type="search" placeholder="Search team or date" aria-label="Search projections"></div><div id="projection-table"></div></section><section class="panel"><div class="panel-heading"><div><p class="eyebrow">MODEL INPUTS</p><h2>Luck noise band</h2></div><a class="text-link" href="https://www.nba.com/stats/teams/traditional" target="_blank" rel="noopener">NBA traditional ↗</a></div><div id="luck-table"></div></section><section class="panel"><div class="panel-heading"><div><p class="eyebrow">REST / TRAVEL</p><h2>Schedule fatigue</h2></div><a class="text-link" href="https://www.nba.com/schedule" target="_blank" rel="noopener">NBA schedule ↗</a></div><div id="fatigue-table"></div></section>'''
    if key == "strategies":
        return common + '''<section class="panel"><div class="panel-heading"><div><p class="eyebrow">FROZEN BEFORE FIRST SIMULATED ENTRY</p><h2>Strategy leaderboard</h2></div><a class="text-link" href="strategies.json">Pre-registration JSON ↗</a></div><div id="strategy-table"></div></section><section class="dashboard-grid"><article class="panel"><div class="panel-heading"><div><p class="eyebrow">T01 / EXPLORATORY</p><h2>Jump confirmation hypothesis</h2></div><span class="badge amber">NOT VALIDATED</span></div><div id="hypothesis"></div></article><article class="panel"><div class="panel-heading"><div><p class="eyebrow">T03 / ILLUSTRATIVE INPUTS</p><h2>Rho-aware parlay pricer</h2></div><a class="text-link" href="https://www.nba.com/stats/players/boxscores-traditional" target="_blank" rel="noopener">NBA box scores ↗</a></div><div id="parlay-controls"></div><div id="parlay-result" class="parlay-result"></div><p class="muted">Default rho is a measured pooled player-stat correlation from NBA box scores, not a game-winner parlay estimate. The naive product is always shown.</p></article></section><section class="panel"><div class="panel-heading"><div><p class="eyebrow">ROBUSTNESS</p><h2>Validation & falsification gates</h2></div><a class="text-link" href="https://docs.kalshi.com/trading/fees" target="_blank" rel="noopener">Kalshi fees ↗</a></div><div id="gate-table"></div></section>'''
    if key == "picks":
        return common + '''<section class="panel lock-panel"><div class="lock-icon">🔒</div><div><p class="eyebrow">BET SURFACE / GATED</p><h2>No picks published</h2><p>Projection and bet surfaces are separate. A simulated replay entry is not a published pick, a demo order or proof of profitability.</p><a class="button" href="projections.html">Open projection surface →</a></div></section><section class="panel"><div class="panel-heading"><div><p class="eyebrow">FAIL CLOSED</p><h2>What blocks execution</h2></div><a class="text-link" href="https://docs.kalshi.com/getting_started/api_keys" target="_blank" rel="noopener">Kalshi API keys ↗</a></div><div id="picks-gates"></div></section><section class="panel"><div class="panel-heading"><div><p class="eyebrow">PER SLATE</p><h2>Gated pick status</h2></div><span class="badge amber">NO RECOMMENDATIONS</span></div><div id="slate-picks"></div></section>'''
    if key == "portfolio":
        return common + '''<section class="metric-grid" id="portfolio-metrics"></section><section class="dashboard-grid"><article class="panel"><div class="panel-heading"><div><p class="eyebrow">SIMULATION / NOT AN ACCOUNT</p><h2>Replay equity</h2></div><span class="badge amber">NO ORDERS SENT</span></div><div id="equity-chart" class="price-chart"></div></article><article class="panel"><div class="panel-heading"><div><p class="eyebrow">AUTHENTICATED DEMO</p><h2>Account reconciliation</h2></div><a class="text-link" href="https://external-api.demo.kalshi.co/trade-api/v2/portfolio/balance" target="_blank" rel="noopener">Portfolio API ↗</a></div><div id="account-panel"></div></article></section><section class="panel"><div class="panel-heading"><div><p class="eyebrow">HASH-CHAINED / RETROSPECTIVE</p><h2>Simulated trade log</h2></div><button id="verify-ledger" class="button small">Verify ledger</button></div><div id="trade-table"></div><div id="portfolio-categories" style="margin-top:12px"></div><p id="ledger-status" class="muted">Ledger verification is available in the browser; it does not establish profitability.</p></section>'''
    if key == "injuries":
        return common + '''<section class="panel injury-banner"><div class="panel-heading"><div><p class="eyebrow">OFFICIAL NBA INJURY REPORT</p><h2>Revision vs retrieval</h2></div><a class="text-link" href="https://www.nba.com/players/injury-report" target="_blank" rel="noopener">Official index ↗</a></div><div id="injury-banner"></div></section><section class="panel"><div class="panel-heading"><div><p class="eyebrow">CURRENT REPORT</p><h2>Injury rows</h2></div><div class="inline-controls"><input id="injury-search" type="search" placeholder="Search player, team or status" aria-label="Search injuries"><select id="injury-status" aria-label="Injury status"><option value="all">All statuses</option><option>Out</option><option>Questionable</option><option>Doubtful</option><option>Probable</option><option>Available</option><option>NOT YET SUBMITTED</option></select></div></div><div id="injury-table"></div></section><section class="dashboard-grid"><article class="panel"><div class="panel-heading"><div><p class="eyebrow">TIMESTAMPED ARCHIVE</p><h2>Consecutive revisions</h2></div><span class="badge">PDF / SHA-256</span></div><div id="injury-archive"></div></article><article class="panel"><div class="panel-heading"><div><p class="eyebrow">MODEL INPUTS</p><h2>Rotation availability</h2></div><span class="badge amber">3 TEAMS VERIFIED</span></div><div id="rotation-table"></div></article></section><section class="panel"><div class="panel-heading"><div><p class="eyebrow">PLAYER LOGS</p><h2>Minutes, points, rebounds & assists</h2></div><a class="text-link" href="https://www.nba.com/stats/players/boxscores-traditional" target="_blank" rel="noopener">NBA player logs ↗</a></div><div id="player-logs"></div><div id="player-log-rows" style="margin-top:12px"></div></section><section class="panel"><div class="panel-heading"><div><p class="eyebrow">CONSECUTIVE REPORTS</p><h2>Status diffs</h2></div><span class="badge amber">NO INFERENCE</span></div><div id="injury-diffs"></div></section>'''
    if key == "data":
        return common + '''<section class="panel"><div class="panel-heading"><div><p class="eyebrow">PROVENANCE / FRESHNESS</p><h2>Source register</h2></div><a class="text-link" href="data/snapshot.json">Download snapshot ↗</a></div><div id="source-table"></div></section><section class="panel"><div class="panel-heading"><div><p class="eyebrow">ONE ROW PER GAME</p><h2>Official results & rolling slate</h2></div><div class="inline-controls"><select id="game-filter" aria-label="Game status"><option value="all">All</option><option value="FINAL">Verified final</option><option value="SCHEDULED">Scheduled</option></select><input id="game-search" type="search" placeholder="Search team, date or game ID" aria-label="Search games"></div></div><div id="game-table"></div><div id="game-pagination" class="pagination"></div></section>'''
    if key in ("review", "suggestions", "questions", "connections"):
        return common + f'<section class="panel"><div class="panel-heading"><div><p class="eyebrow">MANUAL REVIEW</p><h2>{html.escape(PAGES[key][0])}</h2></div><a class="text-link" href="https://github.com/itchywonton558-del/Zencoryx2" target="_blank" rel="noopener">GitHub repository ↗</a></div><div id="{key}-table"></div></section>'
    return common


def shell(key):
    label, ident, title, description = PAGES[key]
    active = "Overview" if key == "index" else label
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="theme-color" content="#0b1018"><meta name="description" content="{html.escape(description)}"><title>{html.escape(title)} · NBA Decision Terminal</title><link rel="stylesheet" href="style.css"><script defer src="app.js"></script></head>
<body data-page="{key}"><a class="skip" href="#main">Skip to content</a><div class="shell"><aside class="sidebar" id="sidebar"><a class="brand" href="index.html"><span class="brand-mark">N<span>.</span></span><span>NBA <strong>DECISION</strong><small>TERMINAL / KALSHI DEMO</small></span></a><div class="workspace"><span class="workspace-icon">Z</span><div><strong>Zencoryx workspace</strong><small>Evidence-first research</small></div><span class="workspace-dot"></span></div><p class="nav-caption">WORKSPACE</p><nav class="navigation" aria-label="Terminal navigation">{nav(key)}</nav><div class="sidebar-bottom"><span class="mode-icon">{icon('picks')}</span><div><strong>Paper / demo only</strong><small>No real-money execution.</small></div></div><a class="root-link" href="../index.html">Open main NBA Decision Lab <span>↗</span></a></aside><div class="main-shell"><header class="topbar"><div class="breadcrumb"><button id="menu-button" class="icon-button mobile-only" aria-label="Toggle navigation" aria-expanded="false">☰</button><span>Workspace</span><span class="crumb-divider">/</span><strong>{html.escape(active)}</strong></div><div class="top-actions"><span class="status-dot"></span><span id="top-status">GitHub snapshot</span><a href="https://pro.kalshi.com/canvas" target="_blank" rel="noopener">Kalshi Pro Canvas ↗</a></div></header><main id="main" tabindex="-1"><section class="hero"><div><p class="eyebrow"><span></span> NBA / KALSHI RESEARCH <i></i> 2026–27 SEASON</p><h1>{html.escape(title)}<span>.</span></h1><p>{html.escape(description)}</p></div><div class="hero-actions"><a class="button primary" href="markets.html">Open live markets ↗</a><a class="button secondary" href="review.html">Review flags →</a></div></section><noscript><section class="panel"><h2>JavaScript is required for interactive tables.</h2><p>The committed evidence remains available in <a href="data/snapshot.json">snapshot.json</a>, and the strategy definitions are in <a href="strategies.json">strategies.json</a>.</p></section></noscript>{content(key)}</main><footer class="footer"><span><strong>NBA Decision Terminal</strong> · Evidence first. Demo/paper only. No profitability claim.</span><div><a href="../COORDINATION.md">Coordination log</a><a href="https://github.com/itchywonton558-del/Zencoryx2">GitHub ↗</a></div></footer></div></div></body></html>'''


def main():
    for key in PAGES:
        (ROOT / f"{key}.html").write_text(shell(key), encoding="utf-8")
    print(f"Built {len(PAGES)} terminal pages")


if __name__ == "__main__":
    main()
