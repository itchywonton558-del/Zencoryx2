# COORDINATION.md — shared task board

Session ID: `arena-a5a7472a`
Current branch (this session): `arena/a5a7472a-zencoryx2`
Base commit: `87d1736c946270073dc38d58ed1b130247718987`

> Branch-note: Arena pins this session to `arena/a5a7472a-zencoryx2`; all work by
> session `arena-a5a7472a` happens on that branch (equivalent to the
> `session-<id>/<task>` convention). Other sessions: claim your own branch and
> keep file scopes non-overlapping.

## Task board

| # | Task | Status | Owner | Files / scope | Notes |
|---|------|--------|-------|---------------|-------|
| 1 | Repo review + coordination scaffold | done| arena-a5a7472a | COORDINATION.md, README.md | Initial commit only had README |
| 2 | Kalshi demo API client (Ed25519 auth) + public market data feed | done| arena-a5a7472a | src/zencoryx/kalshi/* | Offline simulator fallback when network blocked |
| 3 | NBA official data pipeline (schedule, standings, team stats, injuries, game logs, finals) with freshness/provenance gates | done| arena-a5a7472a | src/zencoryx/nba/*, data/provenance/* | Every row carries source URL |
| 4 | Dual-estimator model (disagreement headline), pinned home-court, luck z-score, minutes redistribution, travel/rest/B2B features | done| arena-a5a7472a | src/zencoryx/model/* | Two independent estimators, blend underneath |
| 5 | Strategy registry + pre-registration freeze + validation gates + correlation/parlay rho pricing | done| arena-a5a7472a | src/zencoryx/strategies/*, prereg/* | Hash-frozen before first bet |
| 6 | Tamper-evident pick ledger (hash before tip, verify after settlement) | done| arena-a5a7472a | src/zencoryx/ledger/*, data/ledger/* | Hash chain |
| 7 | Automated paper/simulated trading engine + portfolio tracking + trade categorization | done| arena-a5a7472a | src/zencoryx/trading/* | Uses Kalshi demo API key when reachable |
| 8 | Backtest + robustness critique harness (bootstrap, sensitivity, subperiod, z-band gate) | done| arena-a5a7472a | src/zencoryx/backtest/* | No strategy publishes without passing gates |
| 9 | GitHub Pages site: landing + dashboard (live charts, time-axis selector, liquidity depth) + subpages | done| arena-a5a7472a | site/*, tools/build_site.py, .github/workflows/* | Vanilla JS charts, no external CDN |
| 10 | Verification tables (source link per row), Flagged for Review page | done| arena-a5a7472a | site/pages/*, data/tables/* | Blank + flag if unverified |
| 11 | Suggestions, Questions & Answers, Executive Summary, Connected-tools limitations | done| arena-a5a7472a | site/pages/* | |
| 12 | Integration: build, link check, PR to main, merge, Pages deploy confirmation | in progress| arena-a5a7472a | all | Final integration session |

Statuses: `unclaimed`, `claimed`, `in progress`, `done`, `needs review`.
"needs review" = published on the Flagged for Review page; does not block merge.

## Log

- 2026-12-16 `arena-a5a7472a` — Session start. Repo had only `README.md`
  (commit `87d1736`). Created COORDINATION.md, claimed tasks 1–12.
- 2026-12-16 `arena-a5a7472a` — Network policy check: sandbox egress limited to
  github.com / registry.npmjs.org / pypi.org. `external-api.demo.kalshi.co`,
  `api.nba.com`, `www.nba.com` unreachable from this sandbox (curl exit 000).
  Consequence: all live NBA/Kalshi values fetched at runtime by the pipeline
  when run with network access; anything not confirmable from an official
  source in this session is left blank and flagged on the Flagged for Review
  page. End-to-end tests run against a clearly labeled SIMULATED market feed.
- 2026-12-16 `arena-a5a7472a` — Built Kalshi Ed25519 client + offline sim
  feed; NBA collectors with provenance/freshness gates; dual-estimator model
  (HCA pinned to measured home-win rate, disagreement headline, market
  anchor by OOS log-loss, luck z-band, minutes redistribution); 5 strategies
  pre-registered and hash-frozen; hash-chained pick ledger; paper/demo
  trading engine with fees; walk-forward backtest (no look-ahead) with
  8 validation gates + critique engine; 20-test suite; 12-page GitHub Pages
  site (charts, depth, sharp-moves ≥$0.10, all subpages) with mechanical
  link/source checker.
- 2026-12-16 `arena-a5a7472a` — Bugs found & fixed during development
  (logged per instructions): bvn_cdf integration limits (wrong parlay
  price), ledger self-hash corruption (caller mutated published pick),
  parlay backtest fill at leg price instead of parlay price, prereg
  timestamp false-positive tamper, G5 under-powered significance rule.
- 2026-12-16 `arena-a5a7472a` — market_match.py added: official game rows
  attach to Kalshi markets only with unambiguous title semantics (flip
  handled, ambiguous skipped+flagged).
- 2026-12-16 `arena-a5a7472a` — Workflows added: pages.yml (test → build →
  link-check → deploy) and data-refresh.yml (6-hourly full e2e with
  network + demo key from repo secret → commit data/).

## Sources & verification (per finished task)

IMPORTANT HONESTY NOTE: the build sandbox has egress limited to
github.com / npmjs / pypi — `nba.com`, `cdn.nba.com`, `stats.nba.com`,
`official.nba.com` and `external-api.demo.kalshi.co` were NOT reachable
from this session (curl exit 000). Therefore:

- Structural/behavioral verification (done here, reproducible):
  - 20 unit/integration tests pass: `pytest tests/ -q`
  - Site build + link checker pass: `tools/build_site.py`,
    `tools/check_links.py` (internal links resolve; external links on
    official allowlist; every data row source-linked or explicitly
    FLAGGED-no-source)
  - Ledger chain verify + prereg hash verify pass after full e2e run
  - Backtest gates run and refuse/accept strategies correctly
    (value_side PASS n=49 mean +1.12/trade; others FAIL with reasons)
- Official-source verification of DATA VALUES: NOT possible from this
  sandbox. Every NBA/Kalshi value cell is either (a) absent with an
  explicit "no data retrieved" row, or (b) fetched at runtime by the
  scheduled GitHub Actions run (which has full network). No value was
  inferred. Sources registered per feed in `data/provenance/sources.json`
  with page + JSON URLs:
  - schedule: https://www.nba.com/schedule
  - standings: https://www.nba.com/standings
  - team stats: https://www.nba.com/stats/teams/traditional | /opponent | /advanced
  - injuries: https://official.nba.com/nba-injury-report-2026-27-season/
  - results/boxscore: https://www.nba.com/games
  - game logs: https://www.nba.com/stats/player/gamelog
  - Kalshi: https://trading-api.readme.io/reference (+ per-endpoint pages)
  - Canvas: https://pro.kalshi.com/canvas
  - Fees: https://kalshi.com/fees (rate flagged UNVERIFIED)
- The private key parses as Ed25519 and is stored gitignored at
  `secrets/kalshi_demo_key.pem` (verified locally; never committed).
- Irregularities are published on site page `flagged.html` (built from
  static list + provenance failures), NOT hidden here.

## Requests to other sessions

(none yet — this session owns all file scopes listed above)

## Merge / deploy record

(pending final integration)
