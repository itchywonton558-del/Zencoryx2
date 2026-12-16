"""Generate all HTML pages (shared chrome). Run after editing templates here.
Static numeric claims are deliberately absent: tables are filled by app.js from
data/*.json, and empty states explain why. Source links are official."""
import json
from pathlib import Path
ROOT = Path(__file__).parent.parent

NAV = [("index.html","Overview"),("live.html","Live Markets"),("projection.html","Projection"),
       ("picks.html","Picks · Gated"),("slate.html","Slate & Results"),("injuries.html","Injuries & Minutes"),
       ("strategy.html","Strategy Lab"),("portfolio.html","Portfolio"),("data.html","Data & Methods"),
       ("suggestions.html","Suggestions"),("review.html","Flagged for Review")]

DEFAULT_DESC = "{title} — NBA Decision Lab: evidence-first NBA projections, strategy validation and Kalshi demo paper trading"

def page(title, body, active, desc=None, scripts=("app.js",)):
    cls = ' class="active"'
    nav = "".join('<a href="%s"%s>%s</a>' % (h, cls if h == active else "", t) for h, t in NAV)
    meta_desc = desc or DEFAULT_DESC.format(title=title)
    script_tags = "".join('<script src="%s"></script>' % s for s in scripts)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="description" content="{meta_desc}">
<title>{title} · NBA Decision Lab</title><link rel="stylesheet" href="style.css"></head>
<body><header class="top"><a class="brand" href="index.html">NBA <b>Decision Lab</b></a><nav>{nav}</nav></header>
<main>{body}
<footer>Research dashboard · Paper/demo only · Values without official-source verification are left blank —
never inferred. <a href="COORDINATION.md">Coordination log</a> · <a href="data.html">Provenance</a></footer></main>
{script_tags}</body></html>
"""

def head(eyebrow, h1, lead):
    return f'<section class="pagehead"><p class="eyebrow">{eyebrow}</p><h1>{h1}</h1><p>{lead}</p></section>'

def frozen_hashes():
    out = []
    for p in sorted((ROOT/"strategies"/"frozen").glob("*.json")):
        r = json.loads(p.read_text()); s = r["strategy"]
        out.append((s["strategy_id"], s["category"], s["signal"], r["prereg_hash"], r["frozen_at"]))
    return out

def th(*cols): return "<thead><tr>" + "".join(f"<th>{c}</th>" for c in cols) + "</tr></thead>"

pages = {}

pages["index.html"] = page("NBA Decision Lab — Executive Summary", f"""
{head("EVIDENCE-FIRST · PAPER-TRADING ONLY","Turn NBA questions into testable decisions.",
 "A working system, not a claim of edge: official-data ingestion with provenance, two independent estimators (disagreement is the headline), frozen pre-registrations, a tamper-evident ledger, walk-forward validation gates, and a gated Kalshi-demo paper-trading surface.")}
<section class="metrics" id="kpis"><article><span>Loading pipeline status…</span></article></section>
<div class="callout" id="blockers"><strong>Status</strong>Reading <code>data/status.json</code>…</div>
<section class="grid">
<article class="panel"><p class="eyebrow">EXECUTIVE SUMMARY</p><h2>What can be concluded today?</h2>
<p>Only this: the machinery exists and fails closed. Profitability cannot be claimed from this repository until official data flows through the pipeline on GitHub Actions, strategies survive walk-forward tests against the market baseline net of Kalshi fees, and paper trades settle from verified finals. Until then every number on this site is either sourced-and-timestamped from <code>data/*.json</code> or an explicit blank.</p>
<p>Hypotheses (Strategy Lab) are frozen before their first bet. The projection surface (safe estimates) and the bet surface (gated) are separate pages and never mixed.</p></article>
<article class="panel"><p class="eyebrow">HOW TO USE (60 SECONDS)</p><h2>Trader workflow</h2>
<ol><li><a href="live.html">Live Markets</a> — event prices, liquidity, ≥$0.10 jump flags, resolution status.</li>
<li><a href="projection.html">Projection</a> — Estimator A vs B; <b>disagreement first</b>, blend underneath.</li>
<li><a href="injuries.html">Injuries</a> — report revision + retrieval times, diffs, minutes redistribution.</li>
<li><a href="picks.html">Picks (gated)</a> — locked until all validation gates pass. No exceptions.</li>
<li><a href="portfolio.html">Portfolio</a> — paper/demo performance by strategy and category.</li></ol>
<a href="review.html">Open questions & blockers →</a></article></section>
<section class="grid3">
<article class="panel"><h3>Projection ≠ bet</h3><p>Estimates publish freely with uncertainty. Picks appear only when freshness, provenance, verified finals, frozen pre-registration, luck-band, sample-size, beats-market and net-of-fee gates all pass.</p></article>
<article class="panel"><h3>Security</h3><p>The pasted Kalshi demo private key was committed in earlier public Git history; prior session records report an authenticated demo-balance request. Current working-tree source is scrubbed but history remains exposed and rotation is unverified. The tracked credential fallback has been removed; order placement now requires replacement Actions secrets and an approved demo host. See <a href="review.html#security">Flagged F-01</a>.</p></article>
<article class="panel"><h3>Limitations</h3><p>GitHub-only by instruction (Pages + Actions pipeline). Supabase / Linear / Notion / Google are not connected in this session; export-ready JSON/CSV-shaped data files are provided instead. Full log: <a href="data.html#integrations">Data & Methods</a>.</p></article></section>
""", "index.html")

pages["live.html"] = page("Live Markets", f"""
{head("KALSHI DEMO · LIVE TRACKING","Live events until resolution.",
 'Official capture of Kalshi <strong>DEMO</strong> markets for NBA games, kept separate by topic: game winner, game total, spread and player points. Price chart X = retrieval time (choose seconds / minutes / hours windows), Y = contract price ($0–$1). Jumps ≥ $0.10 between real captures are flagged as context to verify on <a href="https://pro.kalshi.com/canvas" target="_blank" rel="noopener">Kalshi Pro Canvas</a> — never asserted as caused by any headline. Values come from <code>data/live-capture/site_refresh.json</code> (written by GitHub Actions from the official endpoints); unobserved prices are never interpolated.')}
<div class="callout" id="live-freshness">Loading the latest official capture…</div>
<div id="live-wrap">
<div class="controls"><label>Game market <select id="ticker-select"><option value="">Loading…</option></select></label>
<span><div id="window-controls" style="display:inline-flex;flex-wrap:wrap;gap:6px"></div></span>
<span class="small">Auto-refreshes every 60 s from the committed capture (<code>pipeline/live_capture.py</code> runs every 10 min in Actions).</span></div>
<div class="chart-wrap"><canvas id="price-chart" class="chart" style="width:100%;height:320px"></canvas>
<p class="small" id="chart-note">Price chart — loading.</p>
<p class="small">Red rings = |Δprice| ≥ $0.10 between two consecutive captured observations of the same contract.</p></div>
<div class="grid grid-2">
<article class="panel"><h3>Open game-winner contracts &amp; resolution</h3><div class="table-wrap"><table><thead><tr><th>Contract</th><th>Status</th><th>Yes bid / ask</th><th>Book ask</th><th>Volume</th><th>Open interest</th><th>Source</th></tr></thead><tbody id="market-rows"></tbody></table></div>
<p class="small">Status "open" = the Kalshi DEMO exchange still accepts orders; resolution is recorded on the settled table below once the exchange finalizes the market.</p></article>
<article class="panel"><h3>Order-book liquidity (contracts available at each price)</h3><div class="table-wrap"><table><thead><tr><th>Market</th><th>Yes bids (price · contracts)</th><th>No bids (price · contracts)</th><th>Implied yes ask</th><th>Contracts at touch</th><th>Source</th></tr></thead><tbody id="book-rows"></tbody></table></div>
<p class="small">Ladders are <code>orderbook_fp</code> levels from the demo API, stored per ticker with retrieval time. Implied yes ask = 1 − best no bid.</p></article>
</div>
<div class="grid grid-2">
<article class="panel"><h3>Settled contracts (YES / NO outcome)</h3><div class="table-wrap"><table><thead><tr><th>Market</th><th>Result</th><th>Settlement value</th><th>Settled at (UTC)</th><th>Source</th></tr></thead><tbody id="settled-rows"></tbody></table></div>
<p class="small">Outcome = official Kalshi <code>result</code> field ("yes"/"no"). DEMO settlement is simulated by the exchange; it is not a real-world game result — verify against the official NBA box score on <a href="slate.html">Slate &amp; Results</a>.</p></article>
<article class="panel"><h3>Topics (kept separate — events grouped inside each topic)</h3><div class="table-wrap"><table><thead><tr><th>Topic / series</th><th>Open contracts</th><th>Sample fixtures</th><th>Market page</th><th>Source</th></tr></thead><tbody id="topic-rows"></tbody></table></div>
<p class="small">Series observed live on the demo exchange: <code>KXNBAGAME</code>, <code>KXNBATOTAL</code>, <code>KXNBASPREAD</code>, <code>KXNBAPTS</code>.</p></article>
</div>
<article class="panel"><h3>Sharp moves (≥ $0.10)</h3><ul id="jump-list" class="tick-list"></ul>
<p class="small">Each jump links to the Kalshi market page and Pro Canvas for manual context review. Temporal proximity is not causation; a jump is a flag to investigate, not an explanation.</p></article>
</div>
<div class="callout"><strong>Demo endpoints</strong> REST <a href="https://external-api.demo.kalshi.co/trade-api/v2">external-api.demo.kalshi.co/trade-api/v2</a> · WebSocket <code>wss://external-api-ws.demo.kalshi.co/trade-api/ws/v2</code> · Docs <a href="https://docs.kalshi.com/getting_started/api_environments">docs.kalshi.com</a> · <a href="https://docs.kalshi.com/getting_started/api_keys">API keys</a>. Raw capture files: <a href="data/live-capture/capture_status.json">capture_status.json</a> · <a href="data/live-capture/desk_snapshot.json">desk_snapshot.json</a> · <a href="data/live-capture/kalshi_orderbooks.json">kalshi_orderbooks.json</a> · <a href="data/live-capture/kalshi_nba_markets.json">kalshi_nba_markets.json</a> · <a href="data/live-capture/nba_injury_latest.json">nba_injury_latest.json</a>. Richer 14-page provenance desk: <a href="desk/index.html">desk/</a>.</div>
""", "live.html", desc="Live Markets — NBA Decision Lab: Kalshi DEMO market tracking (game winner / total / spread / player points), price-move chart, order-book liquidity, ≥$0.10 jump flags, open vs settled contracts", scripts=("app.js", "dash.js"))

pages["projection.html"] = page("Projection", f"""
{head("SAFE TO PUBLISH · NO PICKS","Projection board.",
 "Neutral estimate surface. <b>Headline = disagreement</b> between two independent estimators; any blend sits underneath. Home-court advantage is pinned to the measured home-win rate. Totals = possessions × points-per-possession.")}
<div class="banner" id="injury-banner">Loading injury-report freshness…</div>
<p id="home-court" class="small">Home-court pinning loads from <code>data/projections.json</code>.</p>
<div class="table-wrap"><table>{th("Game / date","Estimator A<br>(net rating)","Estimator B<br>(point-diff)","DISAGREEMENT<br>(headline)","Blend (underneath)","Rest / B2B / 3-in-4 · Travel · Total","Provenance")}<tbody id="proj-rows"></tbody></table></div>
<section class="grid">
<article class="panel"><h2>Why disagreement first?</h2><p>A single blended rating hides model uncertainty. Publishing |A−B| as the primary signal lets a reader refuse fragile edges. The blend is display-only here; it earns weight only via out-of-sample log-loss on prior folds (Strategy Lab).</p></article>
<article class="panel"><h2>Rotation availability column</h2><p>Rest/back-to-back/3-in-4 derive from the official schedule; travel miles use the sourced arena table (flagged approximate, F-11). Injuries & minutes redistribution live on <a href="injuries.html">Injuries & Minutes</a> with revision timestamps.</p></article></section>
""", "projection.html")

pages["picks.html"] = page("Picks (Gated)", f"""
{head("BET SURFACE · GATED","Picks — locked until proven.",
 "This page publishes bets ONLY when every validation gate passes on official data. Parlay prices always show the naive product next to the rho-adjusted price. Each pick is hash-chained in the ledger before tip and settled from verified finals.")}
<div class="locked-panel" id="locked"><h2>🔒 Bet surface locked</h2><p>Gate status (live from <code>data/status.json</code>, evaluated by <code>src/validate.py</code>):</p><ul id="gate-list"><li>Loading gate status…</li></ul>
<p>Projection estimates remain available on the <a href="projection.html">Projection page</a> — that surface never implies a bet.</p></div>
<div class="callout"><strong>What would unlock this page</strong> All gates green simultaneously on official data: freshness (≤36 h), provenance, ≥20 verified finals, frozen pre-registration, luck band (no team outside |z| ≤ 2), sample size, out-of-sample log-loss beats the market anchor, and positive net PnL after the Kalshi taker fee. The gate logic lives in <code>src/validate.py</code>; paper trades (when they exist) are recorded in <code>data/paper.json</code> and shown on <a href="portfolio.html">Portfolio</a>.</div>
<div class="table-wrap"><table>{th("Pick","Model prob","Market prob / price","Edge after fees","Parlay: naive vs rho-adjusted","Ledger hash (pre-tip)")}<tbody id="pick-rows"></tbody></table></div>
""", "picks.html", scripts=("app.js", "dash.js"))

pages["slate.html"] = page("Slate & Results", f"""
{head("OFFICIAL SCHEDULE · VERIFIED FINALS","Slate & results.",
 "One row per game: date, teams, final score, quarter scores when the official box score is retrieved. Settlement uses ONLY final-verified rows.")}
<div class="table-wrap"><table>{th("Date","Matchup","Final score","Quarter scores (official box score)","Source")}<tbody id="slate-rows"></tbody></table></div>
<p class="small">Sources: verified finals from <a href="https://www.nba.com/stats">NBA Stats</a> snapshots (<code>data/game_results.json</code>); live/upcoming games and period scores from the ESPN public scoreboard captured by <code>pipeline/live_capture.py</code> (<a href="https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard">site.api.espn.com</a>). Blank quarter cell = not retrieved, never inferred. Only rows marked "Verified final (NBA official)" are used for ledger settlement.</p>
""", "slate.html", scripts=("app.js", "dash.js"))

pages["injuries.html"] = page("Injuries & Minutes", f"""
{head("OFFICIAL INJURY REPORT · MINUTES REDISTRIBUTION","Injuries & rotation minutes.",
 "Every official PDF is archived with SHA256. The banner shows report <b>revision time</b> and <b>retrieval time</b> separately. Consecutive reports are diffed by <code>src/injuries.py</code> to surface status changes.")}
<div class="banner" id="injury-banner">Loading latest report…</div>
<div class="table-wrap"><table>{th("Revision → Retrieved","Archived PDF (SHA256)","Status mentions (navigation aid)","Official source")}<tbody id="inj-rows"></tbody></table></div>
<section class="grid"><article class="panel"><h2>Minutes redistribution model</h2>
<p>Top-8 baseline shares per team; an Out player's share is redistributed pro-rata to remaining shares and renormalised (<code>models.minutes_redistribution</code>). Replacement uncertainty is reported, not hidden. Player game logs (MIN/PTS/REB/AST/opponent) are fetched for injury-report players by the pipeline.</p></article>
<article class="panel"><h2>Leakage rule</h2><p>Only the report revision known at decision time may feed a strategy. Later revisions are diffed for audit but never backfilled into a past pick.</p></article></section>
""", "injuries.html")

frozen_rows = "".join(
  f"<tr><td><b>{sid}</b><br><span class='badge'>{cat}</span></td><td>{sig}</td><td><code class='hash'>{h}</code><br><span class='small'>frozen {fa}</span></td><td><a href='https://www.nba.com/stats'>NBA Stats</a> · <a href='https://docs.kalshi.com/'>Kalshi docs</a></td></tr>"
  for sid, cat, sig, h, fa in frozen_hashes())

pages["strategy.html"] = page("Strategy Lab", f"""
{head("LEADERBOARD COMPETITION · VALIDATION GATES","Strategy lab.",
 "Strategies compete on robust, net-of-fee, out-of-sample metrics — never raw returns. A strategy that leans on a team outside the luck noise band (|z| ≥ 2) is refused. Correlation (rho) is measured, not assumed.")}
<div class="table-wrap"><table>{th("Strategy (frozen pre-registration)","Signal (frozen)","Pre-registration SHA256","Gate")}<tbody>{frozen_rows}</tbody></table></div>
<section class="grid"><article class="panel" id="gates"><h2>Validation gates (live)</h2><ul id="gate-list"></ul>
<p class="small">Walk-forward, chronological only; final fold untouched during fitting; Holm correction across strategies; bootstrap CIs; calibration bins; max drawdown.</p></article>
<article class="panel"><h2>Robustness critique</h2><p id="backtest-note">Loading latest evaluation…</p>
<ul><li>Kill criteria: fails to beat market log-loss OOS, negative net PnL after fees, or calibration bins diverge &gt;10pp.</li>
<li>Stress tests: fee multiplier ×2, price slippage +2¢, dropping best 5% of trades, per-team ablation.</li>
<li>Any strategy can be vigorously critiqued: every claim links its fold, n, CI and gate outcomes.</li></ul></article></section>
<section class="grid"><article class="panel"><h2>Hypotheses</h2><ol>
<li><b>S1 Market-anchored blend</b> — model+market blend (weight by validation log-loss) beats both baselines OOS.</li>
<li><b>S2 Injury minutes</b> — redistribution features improve held-out forecasts vs ablation.</li>
<li><b>S3 Parlay rho</b> — copula pricing with measured rho beats naive product on untouched combos.</li>
<li><b>S4 Player-prop combo</b> — game-log rates × redistributed minutes beat prop prices net of fees.</li></ol></article>
<article class="panel"><h2>Parlay pricing rule</h2><p>Always print naive product <i>next to</i> rho-adjusted price. If rho is unmeasured (n&lt;30 paired outcomes), show “UNMEASURED” — the naive price is still shown, never withheld.</p></article></section>
""", "strategy.html")

pages["portfolio.html"] = page("Portfolio", f"""
{head("PAPER / KALSHI DEMO ACCOUNT","Portfolio performance.",
 "Simulated trades execute only through the gated bet surface, at quoted prices plus the verified Kalshi taker fee, categorised by strategy and type (single / parlay / player-prop combo). Demo-account reads (balance/positions/fills) require env credentials — never browser keys.")}
<div class="callout" id="portfolio-summary">Loading <code>data/paper.json</code>…</div>
<div class="banner banner-info"><strong>Demo account reads</strong> — balance, positions, orders, fills and settlements of the Kalshi DEMO account are served by the server-side relay at <code>https://zencoryx2-demo-relay.vercel.app/api/demo?action=health</code> (read-only public actions: <code>markets</code>, <code>events</code>, <code>market</code>, <code>orderbook</code>; token-gated account actions: <code>balance</code>, <code>positions</code>, <code>orders</code>, <code>fills</code>, <code>settlements</code>). The signing key lives only in Vercel environment variables — never in this repository or the browser. <em>Deployment status is tracked in <a href="review.html#live-capture">Flagged for Review (F-14)</a>.</em></div>
<canvas id="equity-chart" class="chart"></canvas>
<div class="table-wrap"><table>{th("Strategy","Category","Ticker / selection","Entry price · fee","Status · PnL","Settlement source")}<tbody id="trade-rows"></tbody></table></div>
<p class="small">Demo API: <a href="https://external-api.demo.kalshi.co/trade-api/v2">external-api.demo.kalshi.co/trade-api/v2</a> · Auth docs: <a href="https://docs.kalshi.com/getting_started/api_keys">Kalshi API keys</a>. Trading stays locked unless <code>ALLOW_DEMO_TRADES=1</code> AND gates pass.</p>
""", "portfolio.html", scripts=("app.js", "dash.js"))

pages["data.html"] = page("Data & Methods", f"""
{head("PROVENANCE FIRST","Data, methods & integration limitations.",
 "An official link does not mean data was fetched. Every published value must trace to a raw snapshot with source URL, retrieval time, SHA256 and schema. This page is also the manual-review section for connected-tool limitations.")}
<div class="table-wrap"><table>{th("Dataset / method","Primary source","Required fields / checks","Current state")}<tbody>
<tr><td>Schedule, standings, team stats (traditional · opponent · advanced)</td><td><a href="https://www.nba.com/stats">NBA Stats</a></td><td>measuring three cuts; snapshot time; freshness ≤36h gate</td><td><span class="tag warn">Pipeline live in Actions; see status.json</span></td></tr>
<tr><td>Verified finals + quarter scores (1 row/game)</td><td><a href="https://www.nba.com/stats">NBA Stats</a></td><td>final status verified before settlement</td><td><span class="tag warn">Pending first successful Actions run</span></td></tr>
<tr><td>Injury PDFs (every revision) + diffs</td><td><a href="https://official.nba.com/nba-injury-report/">NBA Official Injury Report</a></td><td>revision time + retrieval time; SHA256 archive</td><td><span class="tag warn">Archiver implemented</span></td></tr>
<tr><td>Player game logs (MIN PTS REB AST OPP)</td><td><a href="https://www.nba.com/stats">NBA Stats</a></td><td>injury-report players; coverage check</td><td><span class="tag warn">Implemented, capped per run</span></td></tr>
<tr><td>Kalshi markets, book, fills, settlement</td><td><a href="https://docs.kalshi.com/">Kalshi API docs</a> · <a href="https://external-api.demo.kalshi.co/trade-api/v2">Demo API</a></td><td>ticker↔game mapping + exact resolution text stored per market</td><td><span class="tag warn">Poller implemented; mapping empty until verified</span></td></tr>
<tr><td>Rest / B2B / 3-in-4; travel miles</td><td><a href="https://www.nba.com/schedule">NBA schedule</a>; arena table in <code>src/features.py</code></td><td>haversine miles; coordinates flagged approximate</td><td><span class="tag warn">Computed on demand</span></td></tr>
<tr><td>Luck z-scores per team</td><td>derived from verified finals + pregame probs · <a href="https://www.nba.com/stats">NBA Stats</a></td><td>|z|≥2 refuses strategies leaning on that team</td><td><span class="tag warn">Implemented</span></td></tr>
</tbody></table></div>
<section class="panel" id="integrations" style="margin-top:18px"><h2>Connected-tools limitations — for manual review</h2>
<div class="table-wrap"><table>{th("Tool","Status in this session","Limitation / risk","Manual action")}<tbody>
<tr><td>GitHub (repo, Pages, Actions)</td><td><span class="badge">Primary — in use</span></td><td>Scheduled workflows need repo Actions enabled; data commits by github-actions[bot] need contents:write. <a href="https://docs.github.com/en/actions">Actions docs</a></td><td>Confirm Pages source = GitHub Actions; review first refresh run. <a href="https://docs.github.com/en/pages">Pages docs</a></td></tr>
<tr><td>Vercel</td><td><span class="badge warn">Found, sister repo only</span></td><td>Existing Vercel projects (<code>zencoryx1-kalshi-relay</code>, <code>zencoryx-demo-exec</code>) link to <b>Zencoryx1</b>, not this repo; env values are unreadable by design. User instruction also said “GitHub only”. <a href="https://vercel.com/dashboard">Vercel</a></td><td>Create/link a Zencoryx2 Vercel project only if you want a second host; GitHub Pages remains canonical. <a href="https://vercel.com/docs">Vercel docs</a></td></tr>
<tr><td>Supabase</td><td><span class="badge bad">Not connected</span></td><td>No connector/credentials in this session; no data leaves GitHub. <a href="https://supabase.com/dashboard">Supabase</a></td><td>Provide project ref + scoped key via secrets if you want Postgres sync; JSON files already mirror the schema. <a href="https://supabase.com/docs">Supabase docs</a></td></tr>
<tr><td>Linear / Notion / Google Docs & Sheets</td><td><span class="badge bad">Not connected</span></td><td>Not authorised in this session. Suggestions/questions live in-repo (<a href="suggestions.html">Suggestions</a>, <a href="review.html">Flagged</a>) so nothing is lost. <a href="https://www.notion.so/">Notion</a> · <a href="https://linear.app/">Linear</a></td><td>Connect apps per-session and ask for a sync; exports are plain JSON/Markdown. <a href="https://docs.google.com/">Google Sheets</a></td></tr>
<tr><td>Kalshi demo account</td><td><span class="badge warn">Key compromised; replacement auth unverified</span></td><td>Private-key material was committed in earlier public Git history; prior session records report authenticated demo use. The current working tree is scrubbed, but rotation/revocation is unverified. <a href="https://docs.kalshi.com/getting_started/api_keys">Kalshi API key docs</a></td><td>Revoke/rotate the exposed key; configure replacement KALSHI_API_KEY_ID and KALSHI_PRIVATE_KEY only as GitHub Actions Secrets. Current integration returns HTTP 403 for secret listing. <a href="https://docs.github.com/en/actions/security-guides/using-secrets-in-github-actions">GitHub Actions Secrets docs</a></td></tr>
</tbody></table></div></section>
""", "data.html")

pages["suggestions.html"] = page("Suggestions", f"""
{head("DECISION LOG — SUGGESTIONS & CHANGES","Suggestions board.",
 "Every suggestion for making the site more live, interactive and decision-useful is logged here with a status. Implemented items link the code/docs that landed them.")}
<div class="table-wrap"><table>{th("ID","Suggestion","Why it helps decisions","Status")}<tbody>
<tr><td>SUG-01</td><td>Live price chart with seconds/minutes/hours windows + axes, auto-refresh</td><td>See momentum and time-of-day effects without leaving the page</td><td><span class="badge">Implemented — Live Markets</span> <a href="https://external-api.demo.kalshi.co/trade-api/v2">Demo API</a></td></tr>
<tr><td>SUG-02</td><td>Order-book depth table (contracts at each price) beside the chart</td><td>Liquidity at the touch decides whether a signal is tradable</td><td><span class="badge">Implemented — Live Markets</span> <a href="https://external-api.demo.kalshi.co/trade-api/v2">Demo API</a></td></tr>
<tr><td>SUG-03</td><td>Auto-flag |Δ| ≥ $0.10 jumps with Pro Canvas context links</td><td>Directs manual review to the exact moment; causation never asserted</td><td><span class="badge">Implemented — src/poll_kalshi.py</span> <a href="https://pro.kalshi.com/canvas">Pro Canvas</a></td></tr>
<tr><td>SUG-04</td><td>Headline = estimator disagreement; blend underneath</td><td>Prevents false precision from a single rating</td><td><span class="badge">Implemented — Projection</span> <a href="https://www.nba.com/stats">NBA Stats</a></td></tr>
<tr><td>SUG-05</td><td>WebSocket streaming (wss demo) in addition to REST polling</td><td>Sub-second book updates during games</td><td><span class="badge warn">Pending — needs mapped tickers + keys</span> <a href="https://docs.kalshi.com/getting_started/api_keys">Kalshi docs</a></td></tr>
<tr><td>SUG-06</td><td>News-context panel auto-attached to jumps</td><td>Annotate what happened at jump time</td><td><span class="badge warn">Pending — only source-linked context allowed; browser polling not implemented</span> <a href="https://pro.kalshi.com/canvas">Pro Canvas</a></td></tr>
<tr><td>SUG-07</td><td>Sound/alert on new ≥$0.10 jump while page open</td><td>Trader need not stare at the chart</td><td><span class="badge warn">Pending — request in review</span> <a href="https://www.nba.com/stats">NBA Stats</a></td></tr>
<tr><td>SUG-08</td><td>One-click gate report export (JSON) per slate</td><td>Auditability for every published pick</td><td><span class="badge">Implemented — data/status.json</span> <a href="https://docs.github.com/en/pages">Pages docs</a></td></tr>
</tbody></table></div>
<p class="small">Add rows by editing this list in <code>tools/build_site.py</code> (single source for page generation).</p>
""", "suggestions.html")

pages["review.html"] = page("Flagged for Review", f"""
{head("MANUAL REVIEW REQUIRED","Flagged for review — questions before any decision.",
 "Blank = unverified. Nothing below blocks publishing the site; it blocks trusting numbers. Each item states what is missing, why it matters, and how to resolve it from an official source.")}
<div class="table-wrap"><table>{th("ID · Question / missing information","Why it matters","How to resolve (official source)","Status")}<tbody>
<tr><td><b>F-01</b> Kalshi demo private key was pasted in the request — revoke/rotate?</td><td>Exposed credential = compromised; anyone with the chat could sign as that account on demo.</td><td>Revoke in Kalshi account settings, issue a new key, store ONLY in GitHub Secrets. <a href="https://docs.kalshi.com/getting_started/api_keys">Kalshi API keys docs</a></td><td><span class="badge bad">Action required by owner</span></td></tr>
<tr><td><b>F-02</b> Has the Actions pipeline ever fetched official NBA data successfully?</td><td>stats.nba.com may reject bot traffic despite browser headers; schedule endpoint shape unverified until first run.</td><td>Read the first <code>refresh</code> workflow run artefacts (<code>data/manifest.json</code>). <a href="https://www.nba.com/stats">NBA Stats</a></td><td><span class="badge warn">Pending first merged run</span></td></tr>
<tr><td><b>F-03</b> Which Kalshi series/tickers map to NBA games, exact settlement text?</td><td>Wrong mapping invalidates every backtest and risks wrong-side demo orders.</td><td>Enumerate demo catalog <code>GET /series</code> + <code>/markets</code>; store ticker+rules in <code>data/kalshi_series_map.json</code>. <a href="https://docs.kalshi.com/">Kalshi docs</a></td><td><span class="badge warn">Mapping empty by design</span></td></tr>
<tr><td><b>F-04</b> Do any strategies beat the market out of sample net of fees?</td><td>Core profitability question — currently zero official-data evidence.</td><td>Walk-forward on verified data; see Strategy Lab gates. Synthetic test (n=400) did NOT beat market log-loss — machinery only. <a href="https://www.nba.com/stats">NBA Stats</a></td><td><span class="badge warn">Untested on official data</span></td></tr>
<tr><td><b>F-05</b> Injury PDF text parsing quality?</td><td>Flate-stream extraction is heuristic; status mentions are a navigation aid, raw PDF+hash is evidence.</td><td>Spot-check archived PDFs vs <a href="https://official.nba.com/nba-injury-report/">official report page</a>; improve parser if needed.</td><td><span class="badge warn">Needs spot-check</span></td></tr>
<tr><td><b>F-06</b> Vercel projects point at Zencoryx1, not this repo</td><td>Deploying from Vercel now would publish the sister repo, causing confusion.</td><td>Decide: stay GitHub-Pages-only (current) or create a Zencoryx2 Vercel project. <a href="https://vercel.com/dashboard">Vercel dashboard</a> · <a href="data.html#integrations">limitations log</a></td><td><span class="badge warn">Owner decision</span></td></tr>
<tr><td><b>F-07</b> Supabase/Linear/Notion/Google unavailable this session</td><td>Requested “full suite” cannot be verified or synced.</td><td>Connect per-session; data already export-shaped (JSON). <a href="https://github.com/">GitHub</a> · <a href="data.html#integrations">details</a></td><td><span class="badge warn">Owner to connect</span></td></tr>
<tr><td><b>F-08</b> Pythagorean exponent 13.91 & net-rating gap/2 shrinkage</td><td>Model assumptions flagged in code; must be re-fit on train folds only.</td><td>Backtest harness supports this; publish fitted values + folds before any pick. <a href="https://www.nba.com/stats">NBA Stats</a></td><td><span class="badge warn">Assumption — flagged</span></td></tr>
<tr><td><b>F-09</b> Quarter-score coverage</td><td>Box-score calls capped at 15 finals/run; older games may lack quarters.</td><td>Raise cap or backfill job; blanks stay blank meanwhile. <a href="https://www.nba.com/stats">NBA Stats</a></td><td><span class="badge warn">Known gap</span></td></tr>
<tr><td><b>F-10</b> Pro Canvas signals: predictive or merely descriptive?</td><td>Trending-event tracking ≠ edge; treating it as signal risks narrative-chasing.</td><td>Use Canvas for context links only until a pre-registered test proves otherwise. <a href="https://pro.kalshi.com/canvas">Pro Canvas</a></td><td><span class="badge warn">Assumption guardrail</span></td></tr>
<tr><td><b>F-11</b> Arena coordinates approximate</td><td>Travel miles feed projections; small coordinate errors are immaterial, wrong-arena errors are not.</td><td>Verify against <a href="https://www.nba.com/teams">official team pages</a> before publishing travel features as bet inputs.</td><td><span class="badge warn">Verify before bet use</span></td></tr>
</tbody></table></div>
<section class="panel" style="margin-top:18px"><h2>Questions that must be answered before any decision</h2><ol>
<li>After the first successful Actions refresh: are all 30 teams present in all three stat cuts, ≤36h fresh?</li>
<li>Is a mapped Kalshi NBA market liquid enough (depth at touch) for ≥$10 demo risk?</li>
<li>Does S1 beat market-only log-loss on a sealed future fold after Holm correction?</li>
<li>Are injury revisions arriving before our decision time on game days (incl. back-to-back 1 p.m. rule)?</li>
<li>Has the exposed demo key been revoked? (F-01)</li></ol></section>
""", "review.html")

for name, html in pages.items():
    (ROOT/name).write_text(html, encoding="utf-8")
    print("wrote", name)
