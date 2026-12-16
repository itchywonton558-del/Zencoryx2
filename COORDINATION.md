# Coordination board

This repository was empty apart from `README.md` at the time this board was initialized. No prior claims or parallel-session activity were present.

| Task | Status | Owner / session | File scope |
|---|---|---|---|
| NBA evidence-first strategy dashboard, static GitHub Pages site, and research/audit documentation | done (static scope) | `arena/4675069f-zencoryx2` | `index.html`, `assets/`, `pages/`, `docs/`, `scripts/`, `.github/workflows/pages.yml`, `README.md`, `COORDINATION.md` |
| Live NBA/Kalshi ingestion, secure demo paper trading, model calibration, verified settlements | needs review / not implemented | `arena/4675069f-zencoryx2` | Requires authorized server-side credentials, official feed verification, persistent backend, and historical data; static Pages is not suitable. |

## Session log

- 2026-12-16 — Claim created after checking the repository root and this board (which did not previously exist). Working on the active Arena branch `arena/4675069f-zencoryx2`; branch names are controlled by the session environment. No other claims or parallel-session activity were visible.
- The initial `git pull --rebase origin arena/4675069f-zencoryx2` could not find a remote branch because the session branch was new. Fetched remote refs, rebased against `origin/main`, and pushed the claim to the required active branch. No branch switch or alternate branch was used.
- 2026-12-16 — Built a static overview, projection surface, strategy lab, bet gates, injury/rotation board, audit ledger spec, and Flagged for Review page. Added a GitHub Pages deployment workflow and local navigation/table-link validation.
- Safety: a Kalshi demo private key was pasted in the request. It was intentionally not copied into repository files, commands, logs, or a live integration. Treat it as compromised and revoke/rotate it in Kalshi before any future use. No API authentication, market request, or order placement was attempted.
- Scope limitation: user instructed “Use only github for these sessions”; no Vercel, Supabase, Linear, Notion, Google Docs/Sheets or external connector/API was used. Their access/scope/limits remain unverified and are called out for manual review.

## Sources and verification

- Source register: [`docs/SOURCE_REGISTER.md`](docs/SOURCE_REGISTER.md); linked official locations include NBA schedule, scores, team/player statistics and Kalshi demo API endpoints supplied in the request. The dashboard pages include official links on every table data row, and mark all external data/feed values unverified.
- External official websites were not fetched in this environment; URL availability, content, schemas, timestamps, API auth, contract terms, injury-report locator and all numeric NBA/Kalshi facts remain unverified. Links are references for manual review, not proof of a functioning feed. No fabricated stats, picks, odds, correlations, returns, injuries, or settlements were added.
- Local verification: `python3 scripts/check_site.py` passed (7 HTML pages; internal links/fragments, table source/reference links, and secret/local-host guards). `git diff --check` is required before push. No live GitHub Pages deployment has been confirmed yet.
- Product/source irregularities flagged: static Pages cannot safely sign Kalshi requests or protect a private key; no secured backend, scheduler, database, historical data, source archive, immutable timestamp service, or demo account connection exists. The pasted private key must be rotated. A stable official NBA injury PDF feed and official arena-coordinate source still need to be identified and verified. Strategies remain hypotheses with zero observed performance.

## Delivery

- Current session branch: `arena/4675069f-zencoryx2` (fixed by Arena). Do not create or switch to a separate integration branch.
- PR, merge, workflow and Pages deployment status: to be recorded after GitHub checks.
