# COORDINATION.md — Shared Task Board

> Shared task board for all agent sessions working on this repo.
> **Rules:** claim a task by writing your session ID + file scope, then commit and push the claim immediately.
> Never start a task another session has claimed. Keep file scopes non-overlapping.
> Status values: `unclaimed` | `in progress` | `done` | `needs review` (`needs review` = published on the Flagged for Review page; does not block anything).
> Claimed branch naming: `session-<id>/<task>`. (Note: the Arena session branch `arena/0505cf24-zencoryx2` is fixed for session `s1-arena-0505cf24` and cannot be renamed; it is that session's working branch for all its claimed tasks.)
> If a task needs a file owned by another session, log a request below instead of editing it.
> Small, frequent commits. `git pull --rebase` before every push. Resolve conflicts without discarding others' work; log what happened.
> When done: record sources, verification performed, and irregularities below, and mark `done`.
> Never mark anything verified without checking against an official source, and link that source.
> Shared outputs (table data, site index, navigation) are changed only by the final integration session.
> A claim older than 60 minutes with no commits may be taken over by another session (note the handoff).

## Session registry

| Session ID | Branch | Role | Status |
|---|---|---|---|
| `s1-arena-0505cf24` | `arena/0505cf24-zencoryx2` | Build session → final integration session (only session active at start) | active |

## Task board

| # | Task | Status | Owner | Files / scope | Notes |
|---|---|---|---|---|---|
| T01 | Repo scaffolding + this coordination board | done | s1-arena-0505cf24 | `COORDINATION.md`, `README.md` | Initial board created 2026-12-16 |
| T02 | Kalshi demo API client (Ed25519 request signing) + unit tests | in progress | s1-arena-0505cf24 | `kalshi/` | Signing verified locally by sign/verify round-trip; live endpoint verification runs in GitHub Actions (sandbox network blocks kalshi.co — see Limitations) |
| T03 | Kalshi sync workflow: events, markets, orderbooks, trades, portfolio (demo) | in progress | s1-arena-0505cf24 | `.github/workflows/kalshi-sync.yml`, `data/kalshi/` | Provenance: source URL, retrieved_at (UTC), HTTP status, sha256 per file |
| T04 | NBA official data pipeline: schedule, standings, team stats (traditional/opponent/advanced), injuries (PDF + diff), game logs, results | in progress | s1-arena-0505cf24 | `.github/workflows/nba-sync.yml`, `data/nba/`, `tools/nba_sync.py` | Freshness + provenance gates before any rebuild |
| T05 | Strategy framework: hypotheses, pre-registration files, validation gates, correlation, luck z-score, two-estimator disagreement | in progress | s1-arena-0505cf24 | `strategies/`, `engine/` | Frozen JSON per strategy before first bet |
| T06 | Backtester + automated paper/simulated trades on Kalshi demo account | in progress | s1-arena-0505cf24 | `engine/`, `.github/workflows/paper-trade.yml` | Runs in Actions (network), sim ledger local |
| T07 | Tamper-evident pick ledger: hash before tip, verify after settlement | in progress | s1-arena-0505cf24 | `ledger/`, `data/ledger/` | Git history + sha256 chain |
| T08 | Live dashboard: events, price charts (time axis: s/m/h), liquidity/depth, ≥$0.10 jump detection with links | in progress | s1-arena-0505cf24 | `site/` | Static GH Pages + browser-side live polling of Kalshi demo API w/ snapshot fallback |
| T09 | GitHub Pages site: landing + categorized subpages + tables with source links | in progress | s1-arena-0505cf24 | `site/` | Final integration session owns index/nav merge |
| T10 | Flagged for Review page + Limitations of connected tools + Slog (issue log) | in progress | s1-arena-0505cf24 | `site/flagged.html`, `site/limitations.html` | Unverified rows blank + flagged, never inferred |
| T11 | Executive summary, Q&A (open questions), Suggestions sections | in progress | s1-arena-0505cf24 | `site/executive-summary.html`, `site/qa.html`, `site/suggestions.html` | |
| T12 | Line-by-line verification pass with official source links | unclaimed | — | `data/**`, `site/**` | Each table row needs an official source link |
| T13 | Final integration: merge, re-verify, link check, build check, publish GH Pages | unclaimed | — | all | Runs after T01–T11 done |
| T14 | PR to `main`, merge without approval, confirm Pages deploy, record PR link here | unclaimed | — | `COORDINATION.md` | Flagged items do not block merge |
| T15 | Vercel deploy of dashboard (secondary surface) | unclaimed | — | `vercel.json`, `site/` | Vercel connector enabled; GitHub remains primary per user instruction |

## Cross-session requests

| From | To | Request | Status |
|---|---|---|---|
| — | — | (none yet) | — |

## Log

- **2026-12-16 (s1-arena-0505cf24)** — Board created. Session claims T01–T11 (single active session; scopes non-overlapping). T12–T15 remain unclaimed for later/integration sessions.
- **2026-12-16 (s1-arena-0505cf24)** — Environment audit: sandbox outbound network allowlist = `github.com`, `codeload.github.com`, `api.github.com`, `registry.npmjs.org`, `pypi.org`, `files.pythonhosted.org` only. `kalshi.co`, `nba.com`, `vercel.app`, `github.io` all unreachable **from the sandbox** (curl exit 000). Mitigation: all external fetches (Kalshi demo API, official NBA sources) run inside GitHub Actions runners (github.com infrastructure), which commit provenance-stamped JSON into `data/`; the static site reads those snapshots and additionally polls Kalshi directly from the reader's browser. Logged under Limitations → "Connected tools & network".
- **2026-12-16 (s1-arena-0505cf24)** — Connector audit: `vercel` = enabled; `supabase`, `linear`, `notion`, `google_docs`, `google_sheets` = **disconnected** (user must connect in Arena to enable). Recorded in Limitations.
