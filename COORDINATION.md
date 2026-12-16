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
| 1 | Repo review + coordination scaffold | in progress | arena-a5a7472a | COORDINATION.md, README.md | Initial commit only had README |
| 2 | Kalshi demo API client (Ed25519 auth) + public market data feed | claimed | arena-a5a7472a | src/zencoryx/kalshi/* | Offline simulator fallback when network blocked |
| 3 | NBA official data pipeline (schedule, standings, team stats, injuries, game logs, finals) with freshness/provenance gates | claimed | arena-a5a7472a | src/zencoryx/nba/*, data/provenance/* | Every row carries source URL |
| 4 | Dual-estimator model (disagreement headline), pinned home-court, luck z-score, minutes redistribution, travel/rest/B2B features | claimed | arena-a5a7472a | src/zencoryx/model/* | Two independent estimators, blend underneath |
| 5 | Strategy registry + pre-registration freeze + validation gates + correlation/parlay rho pricing | claimed | arena-a5a7472a | src/zencoryx/strategies/*, prereg/* | Hash-frozen before first bet |
| 6 | Tamper-evident pick ledger (hash before tip, verify after settlement) | claimed | arena-a5a7472a | src/zencoryx/ledger/*, data/ledger/* | Hash chain |
| 7 | Automated paper/simulated trading engine + portfolio tracking + trade categorization | claimed | arena-a5a7472a | src/zencoryx/trading/* | Uses Kalshi demo API key when reachable |
| 8 | Backtest + robustness critique harness (bootstrap, sensitivity, subperiod, z-band gate) | claimed | arena-a5a7472a | src/zencoryx/backtest/* | No strategy publishes without passing gates |
| 9 | GitHub Pages site: landing + dashboard (live charts, time-axis selector, liquidity depth) + subpages | claimed | arena-a5a7472a | site/*, tools/build_site.py, .github/workflows/* | Vanilla JS charts, no external CDN |
| 10 | Verification tables (source link per row), Flagged for Review page | claimed | arena-a5a7472a | site/pages/*, data/tables/* | Blank + flag if unverified |
| 11 | Suggestions, Questions & Answers, Executive Summary, Connected-tools limitations | claimed | arena-a5a7472a | site/pages/* | |
| 12 | Integration: build, link check, PR to main, merge, Pages deploy confirmation | claimed | arena-a5a7472a | all | Final integration session |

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

## Sources & verification (per finished task)

(filled in as tasks complete)

## Requests to other sessions

(none yet)

## Merge / deploy record

(pending final integration)
