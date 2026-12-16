"""Authored analysis rendered by the site.

Everything in this module is *editorial*, not data: it is my reading of what was verified, what was
not, and what a reviewer should check. Numeric claims that belong to a feed live in ``data/*.json``
and are rendered from there. Each entry carries the source it rests on, or an explicit statement that
no source exists yet.
"""
from __future__ import annotations

EXEC_SUMMARY = [
    {
        "heading": "What this system is",
        "points": [
            "An end-to-end research pipeline: official NBA feeds in, two independent estimators, "
            "gated strategies, a sealed pick ledger, then paper execution on the Kalshi demo account.",
            "Two publication surfaces that never mix: projection (estimates with provenance) and bet "
            "(picks and orders, enabled only when every gate passes).",
            "Every number on the site is written by the pipeline into data/*.json with its source URL, "
            "retrieval timestamp and content hash. A number with no source is not rendered.",
        ],
    },
    {
        "heading": "What is actually verified",
        "points": [
            "Kalshi demo REST host, Ed25519 auth scheme, V2 order payload, bid-only order book, and "
            "the taker/maker fee coefficients were each read from official docs on 2026-12-16.",
            "The official NBA scoreboard and season-schedule JSON were fetched and parsed; a real "
            "final (SAS 117 @ CLE 113) and a real live game (DEN @ POR) were captured with quarter "
            "scores from the same payload.",
            "Real Kalshi demo NBA markets exist for the 2026-12-16 SAC@OKC game; a real order book was "
            "captured (YES 0.13 bid, three levels of 561.88 contracts).",
            "Scheduled runs reach the demo API every 40 minutes: open NBA contracts including game "
            "series that actually trade, order books for the ten most active, and candlestick series for "
            "the most active contracts. The counts live in data/markets.json and data/series.json rather "
            "than in this sentence, so they cannot go stale here.",
            "The official injury-report page and its PDF host (ak-static.cms.nba.com) both answer from a "
            "runner: four revisions stored with hashes and 27 player rows parsed from the 12/16/26 "
            "12:00 AM ET report.",
            "Contract price charts are drawn from Kalshi candlesticks, not from synthetic data.",
        ],
    },
    {
        "heading": "What is blocked, and why",
        "points": [
            "Paper orders on the demo account need repository secrets the agent's GitHub integration "
            "cannot create (the Actions secrets API returned 403). Until they exist, the bet surface "
            "stays disabled and no trade is invented.",
            "Measured from the runner on 2026-12-16: cdn.nba.com answers HTTP 403 (Access Denied) and "
            "stats.nba.com times out, so the scoreboard, season schedule, box scores and team-stat cuts "
            "cannot be refreshed from GitHub-hosted runners. The official injury page, its PDF host and "
            "the Kalshi demo API do answer, so the injury, market and chart surfaces are live.",
            "stats.nba.com team/player endpoints could not be probed from the authoring sandbox. The "
            "pipeline probes them on every run and publishes the HTTP status; an unverified endpoint "
            "blocks the bet surface rather than silently degrading the model.",
            "The injury PDF text layout was not verified in-session, so parsed availability rows are "
            "labelled machine-extracted and excluded from the bet gate.",
        ],
    },
    {
        "heading": "The strategy hypothesis being tested",
        "points": [
            "Primary: a market-anchored two-estimator blend, re-weighted by measured out-of-sample "
            "log-loss, beats the executable price on held-out slates after Kalshi fees.",
            "Supporting: explicit top-8 minute redistribution around injury reports, possessions x "
            "points-per-possession totals, rest/back-to-back spots, rho-priced parlays, and a "
            "luck-fade rule that refuses to lean on teams inside the noise band.",
            "The headline confidence signal is the disagreement between the two estimators, not a "
            "single blended rating.",
        ],
    },
    {
        "heading": "How a claim gets promoted",
        "points": [
            "Pre-register the strategy (signal, thresholds, universe, settlement rule) before the first "
            "simulated bet; the freeze hash is public.",
            "Seal every pick in a hash chain before tip and re-verify after settlement.",
            "Beat the market's own log-loss, survive fees and slippage, clear 100 resolved picks, keep "
            "the bootstrap lower bound above zero, and pass a Benjamini-Hochberg correction across "
            "strategies before appearing on the leaderboard.",
        ],
    },
]

# --------------------------------------------------------------------------------------------
# Questions that must clear before a decision can be made on the information available
# --------------------------------------------------------------------------------------------
QUESTIONS = [
    {
        "id": "Q1",
        "question": "Can this runner authenticate to the Kalshi demo account?",
        "have": "Ed25519 signer implemented and unit-tested; credential ids read from environment only.",
        "missing": "Repository secrets KALSHI_API_KEY_ID and KALSHI_PRIVATE_KEY (the integration got HTTP 403 from the Actions secrets API).",
        "how_to_resolve": "A repository admin adds both secrets in Settings, a reviewer confirms the demo balance appears on the Portfolio page.",
        "status": "blocked",
        "source": "https://docs.kalshi.com/getting_started/api_keys",
    },
    {
        "id": "Q2",
        "question": "Does the demo environment price NBA markets like production?",
        "have": "One live demo capture: SAC 0.13/0.15, OKC 0.85/0.86, ~4.4k contracts traded.",
        "missing": "A production cross-check; demo liquidity is a simulator and may not reflect real depth.",
        "how_to_resolve": "Compare the same ticker on production (public market data needs no key), store both snapshots side by side.",
        "status": "open",
        "source": "https://docs.kalshi.com/getting_started/api_environments",
    },
    {
        "id": "Q3",
        "question": "What fee multiplier applies to the NBA series?",
        "have": "General taker 0.07 / maker 0.0175 coefficients; the fee page lists series-specific overrides for other markets.",
        "missing": "An explicit KXNBAGAME row in the series fee table (not present in the published list at time of reading).",
        "how_to_resolve": "Check https://kalshi.com/fee-schedule for a KXNBA row and record it; the fee model already accepts a per-series multiplier.",
        "status": "open",
        "source": "https://kalshi.com/fee-schedule",
    },
    {
        "id": "Q4",
        "question": "Is the official injury-report PDF layout stable enough to parse automatically?",
        "have": "Official index + PDF URL pattern and cadence (every 15 minutes).",
        "missing": "A verified text extraction; no PDF was readable from this sandbox, so no parsed status is published as verified.",
        "how_to_resolve": "Run the ingest workflow once with pypdf installed, inspect data/injuries/*.json against the PDF, then set the parser gate.",
        "status": "blocked",
        "source": "https://www.nba.com/players/injury-report",
    },
    {
        "id": "Q5",
        "question": "Which distribution and variance should convert a projected margin into a win probability?",
        "have": "Normal approximation with residual sd estimated from the fitted model (>= 4 points).",
        "missing": "Out-of-sample calibration evidence for that choice; NBA margins are not perfectly normal.",
        "how_to_resolve": "Backtest the probability transform on a full season of official finals and compare log-loss against an empirical distribution.",
        "status": "open",
        "source": "https://www.nba.com/stats",
    },
    {
        "id": "Q6",
        "question": "How many completed games are available to fit ratings?",
        "have": "Official schedule feed supplies every completed regular-season game with final scores.",
        "missing": "Nothing structural; the sample simply grows over the season. The gate needs 40 games before publishing a bet.",
        "how_to_resolve": "Accumulate schedule finals; the model refuses to publish until the gate passes.",
        "status": "measurable",
        "source": "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json",
    },
    {
        "id": "Q7",
        "question": "Where do arena coordinates for travel distance come from?",
        "have": "Arena name, city and state for every game from the official schedule.",
        "missing": "A sourced coordinate table. No official NBA file with coordinates was found, so nothing is guessed.",
        "how_to_resolve": "Adopt a public coordinate dataset with a citable licence, store it as data/arenas.json, and keep the travel feature gated until then.",
        "status": "missing",
        "source": "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json",
    },
    {
        "id": "Q8",
        "question": "Does Kalshi publish player-prop NBA markets with attributable settlement rules?",
        "have": "KXNBAGAME moneyline markets observed live; combos reference KXNBA legs.",
        "missing": "A confirmed prop series ticker and its settlement source.",
        "how_to_resolve": "List open series and record any NBA prop series with its rules text; do not assume tickers.",
        "status": "open",
        "source": "https://docs.kalshi.com/api-reference/market/get-markets",
    },
    {
        "id": "Q9",
        "question": "Will the scheduled jobs run on this repository?",
        "have": "Workflows defined for ingest/settle/refresh with least-privilege permissions.",
        "missing": "A completed scheduled run and a Pages build confirmation.",
        "how_to_resolve": "Dispatch the workflow manually once, then read the run log and the Pages deployment status.",
        "status": "open",
        "source": "https://docs.github.com/en/pages",
    },
    {
        "id": "Q10",
        "question": "What would make a strategy's result distinguishable from luck?",
        "have": "Bootstrap intervals, an exact binomial test against a coin flip, a Benjamini-Hochberg correction, and per-team luck z-scores.",
        "missing": "Enough resolved bets for those tests to have power (the promotion gate requires 100).",
        "how_to_resolve": "Let the paper book run and report intervals rather than point estimates; refuse promotion below the gate.",
        "status": "gated",
        "source": "https://docs.kalshi.com/getting_started/api_keys",
    },
]

# --------------------------------------------------------------------------------------------
# Suggestions, with a reviewable status
# --------------------------------------------------------------------------------------------
SUGGESTIONS = [
    {
        "id": "SG1",
        "area": "Dashboard",
        "suggestion": "Add a per-event drawer that overlays the moneyline series for both sides on one "
                      "time axis, so a jump on one leg is visible against its complement.",
        "why": "Binary complements must sum to one; two separate charts hide arbitrage and stale-quote windows.",
        "effort": "medium",
        "status": "proposed",
    },
    {
        "id": "SG2",
        "area": "Signals",
        "suggestion": "Attach an event-cause strip under each jump >= $0.10: latest official scoreboard "
                      "state, latest injury report, and the Kalshi Canvas event link.",
        "why": "A price jump without context cannot be attributed; the strip keeps attribution honest by "
               "listing candidate context rather than asserting a cause.",
        "effort": "low",
        "status": "implemented (candidate context only)",
    },
    {
        "id": "SG3",
        "area": "Data",
        "suggestion": "Store every injury PDF revision locally with its hash and diff consecutive "
                      "reports, then publish a timeline of status changes per player.",
        "why": "Availability is the largest single driver of NBA prices; the diff is the tradeable fact.",
        "effort": "medium",
        "status": "implemented (index + hash + diff scaffold)",
    },
    {
        "id": "SG4",
        "area": "Model",
        "suggestion": "Publish the two estimators side by side and show the blend underneath, with the "
                      "blend weight printed as a measured number.",
        "why": "A single blended rating hides model disagreement, which is the honest confidence signal.",
        "effort": "low",
        "status": "implemented",
    },
    {
        "id": "SG5",
        "area": "Risk",
        "suggestion": "Cap total exposure per game at one unit so a single bad injury headline cannot "
                      "hit several correlated positions at once.",
        "why": "Moneyline and totals on the same game are highly dependent; independent sizing overstates "
               "diversification.",
        "effort": "low",
        "status": "proposed",
    },
    {
        "id": "SG6",
        "area": "Verification",
        "suggestion": "Require a second, independent source for every final score before settlement "
                      "(scoreboard feed plus the season schedule feed).",
        "why": "Settlement is the moment a result becomes money; a single feed has no cross-check.",
        "effort": "low",
        "status": "implemented",
    },
    {
        "id": "SG7",
        "area": "Operations",
        "suggestion": "Move the paper book to a branch that only the workflow writes, and open a pull "
                      "request for each data refresh instead of committing to main.",
        "why": "Keeps the audit trail reviewable and prevents a bad run from publishing directly.",
        "effort": "medium",
        "status": "proposed",
    },
    {
        "id": "SG8",
        "area": "Interface",
        "suggestion": "Add a single 'decision card' per game: price, model probability, disagreement, "
                      "edge after fees, liquidity at the touch, and the gate that would block a bet.",
        "why": "Traders need one screen with the decision inputs and the reason not to act.",
        "effort": "medium",
        "status": "partially implemented (Live board columns)",
    },
    {
        "id": "SG9",
        "area": "Data",
        "suggestion": "Re-read the three official team-stat pages (traditional, opponent, advanced) on a "
                      "schedule and re-cut model inputs when the schema shifts.",
        "why": "The stats endpoints are the least verified part of the pipeline; schema drift must fail loudly.",
        "effort": "medium",
        "status": "gated",
    },
    {
        "id": "SG10",
        "area": "Review",
        "suggestion": "Keep a Flagged-for-Review page that lists every unverified value with its source "
                      "link, and never let one of those values reach the bet surface.",
        "why": "It is the only way to publish promptly without pretending an unverified number is true.",
        "effort": "low",
        "status": "implemented",
    },
]

CHANGELOG = [
    {"date": "2026-12-16", "change": "Replaced the static research scaffold with a working pipeline: "
                                    "Kalshi client with Ed25519 signing, fees, order book parsing, and "
                                    "candlesticks."},
    {"date": "2026-12-16", "change": "Added official NBA scoreboard, schedule, injury-report index and "
                                    "PDF archival with content hashes."},
    {"date": "2026-12-16", "change": "Added two independent estimators with pinned home-court advantage, "
                                    "possessions x PPP totals, top-8 minute redistribution, luck z-scores "
                                    "and tetrachoric parlay pricing."},
    {"date": "2026-12-16", "change": "Added pre-registration freeze files, a hash-chained pick ledger, "
                                    "promotion gates and a walk-forward backtest harness."},
    {"date": "2026-12-16", "change": "Added paper execution on the Kalshi demo account plus a recorded-quote "
                                    "simulator, with settlement from verified official finals."},
    {"date": "2026-12-16", "change": "Rebuilt the site as a dashboard: live board with time-axis price charts, "
                                    "liquidity ladder, strategies, portfolio, validation, injuries, results, "
                                    "questions, suggestions, limitations and a flagged-for-review page."},
]

# --------------------------------------------------------------------------------------------
# Connected-tool limitations (the section the request explicitly asks for)
# --------------------------------------------------------------------------------------------
LIMITATIONS = [
    {
        "tool": "GitHub",
        "connected": "yes",
        "used_for": "Repository, Actions workflow definitions, Pages publishing, coordination board.",
        "limitation": "The session's GitHub integration can push branches and open pull requests but "
                      "cannot create Actions secrets (HTTP 403 on the secrets API) and cannot enable "
                      "Pages itself.",
        "impact": "The demo-account trading half of the pipeline cannot authenticate until a repository "
                  "admin adds the two secrets.",
        "workaround": "Public market data, NBA feeds, modelling, gates, ledger and the site all run without "
                      "secrets. Status is published so the gap is visible, not hidden.",
        "source": "https://docs.github.com/en/rest/actions/secrets",
    },
    {
        "tool": "GitHub Pages",
        "connected": "yes",
        "used_for": "Static hosting of the dashboard from the main branch root.",
        "limitation": "Publishes on push to main and does not run server code; JSON snapshots must be "
                      "committed by a workflow.",
        "impact": "Live updates lag the exchange by one workflow cycle (15 minutes or the schedule you set).",
        "workaround": "Every page shows the snapshot timestamp and the age of each feed; stale data is "
                      "labelled stale rather than presented as current.",
        "source": "https://docs.github.com/en/pages",
    },
    {
        "tool": "GitHub Actions",
        "connected": "yes",
        "used_for": "Scheduled ingest, settlement, paper trading, tests.",
        "limitation": "Scheduled workflows run only on the default branch, can be delayed during peak "
                      "load, and are disabled after 60 days of repository inactivity.",
        "impact": "A quiet repository stops refreshing without an error.",
        "workaround": "The site displays the last successful run time; the freshness gates turn red when "
                      "the pipeline stops.",
        "source": "https://docs.github.com/en/actions/learn-github-actions/events-that-trigger-workflows",
    },
    {
        "tool": "Vercel",
        "connected": "yes (available, not used for the published site)",
        "used_for": "Nothing yet. The request asked to build on the connected tools, but the site is "
                    "published from GitHub Pages so a single source of truth serves the data snapshots.",
        "limitation": "A Vercel deployment would not share the repository snapshot files unless the project "
                      "is connected to this repo; the connector exposes projects/deployments/env vars but "
                      "not the Kalshi secret rotation path.",
        "impact": "None today; a duplicate deployment could drift from Pages.",
        "workaround": "If a Vercel mirror is wanted, connect the project to this repository so both hosts "
                      "read the same committed data/*.json.",
        "source": "https://vercel.com/docs",
    },
    {
        "tool": "Supabase",
        "connected": "no",
        "used_for": "Not used. The pipeline writes JSON snapshots into the repository instead.",
        "limitation": "No database means no server-side query, no row-level security, and no time-series "
                      "indexing beyond the JSON files.",
        "impact": "History is bounded by what is committed; deep tick history would bloat the repo.",
        "workaround": "Keep a rolling window in data/series.json; move to a database before long-horizon "
                      "tick storage.",
        "source": "https://supabase.com/docs",
    },
    {
        "tool": "Linear",
        "connected": "no",
        "used_for": "Not used. Work tracking lives in COORDINATION.md and the Suggestions page.",
        "limitation": "No issue-level assignment, SLA or notification; parallelism is coordinated by a "
                      "markdown table only.",
        "impact": "Two sessions could still collide on a file if they ignore the board.",
        "workaround": "COORDINATION.md task scopes stay non-overlapping and each claim is committed before "
                      "work starts.",
        "source": "https://linear.app/docs",
    },
    {
        "tool": "Notion",
        "connected": "no",
        "used_for": "Not used. The executive summary and question register are pages in this site.",
        "limitation": "No rich document editing or comment threads for reviewers.",
        "impact": "Review decisions land in the repository, not in a workspace doc.",
        "workaround": "Suggestions and questions are versioned in git, which is a stricter audit trail.",
        "source": "https://www.notion.so/help",
    },
    {
        "tool": "Google Docs / Sheets",
        "connected": "no",
        "used_for": "Not used. All tables are generated from data/*.json into HTML.",
        "limitation": "No spreadsheet collaboration; a reviewer cannot pivot the raw table in place.",
        "impact": "Manual analysis means downloading JSON or CSV.",
        "workaround": "Each table page links the underlying JSON so it can be pulled into a spreadsheet.",
        "source": "https://workspace.google.com/products/docs/",
    },
    {
        "tool": "Kalshi Pro Canvas",
        "connected": "linked only",
        "used_for": "Referenced as market/trend context, linked from the Live board.",
        "limitation": "Behind a login; no public API was documented in the pages read, so nothing is "
                      "scraped or asserted about its signals.",
        "impact": "Trend context is a manual click, not a data input.",
        "workaround": "The Live board surfaces the underlying price series itself; Canvas is a convenience "
                      "link, never a signal source.",
        "source": "https://pro.kalshi.com/canvas",
    },
    {
        "tool": "Kalshi demo API",
        "connected": "public endpoints yes, authenticated endpoints blocked",
        "used_for": "Market data, order book, candlesticks (public). Balance, positions, orders (signed).",
        "limitation": "Demo liquidity is simulated; fills there do not prove a production edge. The demo "
                      "key pasted into the request must be rotated.",
        "impact": "Paper results are indicative only and are labelled as such.",
        "workaround": "Every result page prints the demo-environment caveat next to the number.",
        "source": "https://docs.kalshi.com/getting_started/api_environments",
    },
    {
        "tool": "stats.nba.com",
        "connected": "unknown",
        "used_for": "Team traditional/opponent/advanced and player game logs (probed per run).",
        "limitation": "The endpoint shape was not verified in-session and the host may block datacenter IPs.",
        "impact": "The model falls back to score-based estimators; the bet surface stays blocked.",
        "workaround": "The probe result is published as a gate with its HTTP status on every run.",
        "source": "https://www.nba.com/stats",
    },
    {
        "tool": "Agent sandbox network",
        "connected": "restricted",
        "used_for": "Authoring and offline tests only.",
        "limitation": "Outbound sockets are limited to GitHub and package registries, so the pipeline could "
                      "not be executed end to end from the session that wrote it.",
        "impact": "First live proof happens in Actions, not locally.",
        "workaround": "Offline unit tests cover parsing, fees, models, ledger and gates; live verification is "
                      "recorded in COORDINATION.md with run links.",
        "source": "https://docs.github.com/en/actions",
    },
]


# ---------------------------------------------------------------------------------------------
# Additions measured on 2026-12-16 from the runner (see data/probe.json for the raw evidence).
# ---------------------------------------------------------------------------------------------
QUESTIONS.extend([
    {
        "id": "Q-LIVE-1",
        "question": "How do we obtain official NBA finals while the CDN blocks runner egress?",
        "have": "cdn.nba.com returns 403 Access Denied and stats.nba.com times out from GitHub runners; "
                "the same CDN answers a normal browser, so the block is on datacenter clients.",
        "missing": "An official path that a runner may use: a self-hosted runner on a residential "
                   "connection, a licensed NBA data feed, or an official mirror.",
        "how_to_resolve": "Run the ingest on a self-hosted runner, or add a licensed feed with a documented "
                          "licence, and confirm one stored final has quarter scores summing to the final.",
        "status": "blocked",
        "source": "desk/data/probe.json",
    },
    {
        "id": "Q-LIVE-2",
        "question": "Is the exchange's own resolution an acceptable truth source for settlement?",
        "have": "Ledger settlement records truth_source: official_box_score or exchange_resolution, and the "
                "site shows which one settled each market.",
        "missing": "A written policy decision on whether exchange_resolution may count toward the 100-pick "
                   "promotion sample, or only toward bookkeeping.",
        "how_to_resolve": "Decide the rule, write it into the strategy pre-registration, and let the gate "
                          "count only picks settled by the approved source.",
        "status": "open",
        "source": "https://docs.kalshi.com/api-reference/market/get-market",
    },
])

SUGGESTIONS.extend([
    {
        "id": "SG-LIVE-1",
        "area": "Integration",
        "suggestion": "Link this desk from the repository root navigation (or promote it to the root) once "
                      "the other sessions' dashboards settle.",
        "why": "The desk is published at /desk/ and is not linked from the root page, so a reader landing on "
               "the site sees the older static dashboard.",
        "effort": "low",
        "status": "proposed",
    },
    {
        "id": "SG-LIVE-2",
        "area": "Data",
        "suggestion": "Run the ingest on a self-hosted runner (or a licensed feed) so official scoreboard, "
                      "schedule and box scores stop failing at 403.",
        "why": "Everything downstream of official finals - ratings, projections, settlement by box score - "
               "is blocked by egress policy, not by code.",
        "effort": "high",
        "status": "proposed",
    },
    {
        "id": "SG-LIVE-3",
        "area": "Data",
        "suggestion": "Keep the weekly reachability probe and publish it, so a change in CDN policy is "
                      "noticed as a diff instead of a silent data outage.",
        "why": "The probe is what turned 'the pipeline is broken' into 'the CDN blocks runners'.",
        "effort": "low",
        "status": "implemented",
    },
])

LIMITATIONS.extend([
    {
        "tool": "NBA CDN (cdn.nba.com) and stats.nba.com",
        "connected": "no",
        "used_for": "Scoreboard, season schedule, box scores, team/player stat cuts.",
        "limitation": "Both refuse the GitHub runner: cdn.nba.com returns HTTP 403 Access Denied for every "
                      "user agent tried and stats.nba.com times out (measured 2026-12-16T07:17Z, stored in "
                      "data/probe.json).",
        "impact": "Ratings, projections and box-score settlement stay gated; only the one captured official "
                  "final can be used until an allowed egress exists.",
        "workaround": "The official injury page and its PDF host do answer, so injury data is live; the "
                      "gate table names the blocked feeds instead of hiding them.",
        "source": "desk/data/probe.json",
    },
])
