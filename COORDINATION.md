# Coordination board

Status values: `unclaimed`, `in progress`, `done`, `needs review`, `blocked`. Claims name the owning session and the files touched.
Work in this session is on branch `arena/99129bbc-zencoryx2` (session `99129bbc`). Other remote session branches exist (see log); their contents were not readable here, so no shared file was edited on their behalf.

| Task | Status | Owner | Scope (files) | Notes |
|---|---|---|---|---|
| T1 Repo review, irregularity flags, verification register | done | 99129bbc | `data/sources.json`, `data/flagged.json`, `review.html`, `sources.html` | Line-by-line checks limited to what the sandbox could fetch (see L01). |
| T2 Kalshi client: Ed25519 signing, order-book parsing, paper fills, portfolio balance | done (code, tested); live run **blocked** | 99129bbc | `nba_lab/kalshi.py`, `nba_lab/paper.py`, `scripts/run_job.py` | Live auth untested: sandbox cannot reach demo host; secret storage blocked (see log). |
| T3 Scheduled job: snapshots, >= $0.10 moves, resolutions, injury archive, ledger batch hashes | done (code); live run **blocked** | 99129bbc | `scripts/run_job.py`, `.github/workflows/job.yml`, `data/` | Writes status per step; never fabricates values. |
| T4 Injury PDF archive with timestamp, sha256 and consecutive diff | done (code, tested); live run **blocked** | 99129bbc | `nba_lab/injuries.py`, `data/injuries/` | URL pattern verified on official page; PDFs go to workflow artifacts, not git. |
| T5 Model math and validation gates (luck z, home pin, rest, travel, parlay with rho, total = poss x PPP, two-estimator disagreement, market blend, minutes) | done (code, tested) | 99129bbc | `nba_lab/stats.py`, `nba_lab/validation.py`, `tests/test_core.py` | No model output is published; inputs need official data (T6). |
| T6 Official NBA schedule, results, standings, team stats, arena coordinates | **not started / blocked** | — | — | Endpoints not verified; coordinates left blank (unverified). |
| T7 Pre-registration, freeze, hash ledger, bet gate | done (code, tested) | 99129bbc | `nba_lab/prereg.py`, `nba_lab/ledger.py`, `data/prereg/`, `data/ledger/` | No strategy registered yet. |
| T8 Site: landing, category pages, live Kalshi dashboard, projection vs bet split | done | 99129bbc | `scripts/build_site.py`, `scripts/check_site.py`, `app.js`, `style.css`, `*.html` | Generated from `data/*.json`; checked by `scripts/check_site.py`. |
| T9 Repository secrets for the scheduled job | **blocked** (needs owner) | — | GitHub Actions secrets | Token returned 403 when writing secrets. Owner must add `KALSHI_API_KEY_ID` and `KALSHI_PRIVATE_KEY`. |
| T10 Integration: merge, rebuild, link check, PR to main, merge, verify Pages | in progress | 99129bbc | all | See log for PR link and merge result. |

## Session log

- 2026-12-16 — **Starting state.** `origin/main` already held an earlier scaffold (PR #1, "Build evidence-first NBA strategy dashboard"). This session fast-forwarded to it and extended it; no earlier content was discarded.
- 2026-12-16 — **Security irregularity.** A Kalshi demo API key and private key were pasted into the request. The private key was only checked in memory (parsed as Ed25519, a test signature produced). It was not written to any file. **Owner: rotate it in Kalshi.** Treat as exposed.
- 2026-12-16 — **Network limits.** From the sandbox, only `github.com`, `api.github.com`, `codeload.github.com`, `registry.npmjs.org`, `pypi.org`, `files.pythonhosted.org` answered. `external-api.demo.kalshi.co`, `demo-api.kalshi.co`, `cdn.nba.com`, `stats.nba.com`, `pro.kalshi.com` returned no response (HTTP 000). No live values were taken from them.
- 2026-12-16 — **Secrets.** `gh secret set` for `KALSHI_API_KEY_ID` / `KALSHI_PRIVATE_KEY` failed with HTTP 403 (token lacks Actions-secret permission). The scheduled job therefore reports Kalshi as blocked until the owner adds the two secrets. Nothing was committed as a workaround.
- 2026-12-16 — **Connector conflict.** The request says "use only GitHub" and also lists Vercel, Supabase, Linear, Notion, Google Docs and Sheets. This session used GitHub only. Logged for owner decision (Q14).
- 2026-12-16 — **Branch model conflict.** The coordination text asks for `session-<id>/<task>` branches; the platform fixes the working branch to `arena/99129bbc-zencoryx2`. All work is on that branch. Logged.
- 2026-12-16 — **Other remote branches** `arena/4675069f-zencoryx2`, `arena/613405b1-zencoryx2`, `arena/a11b940d-zencoryx2` exist on origin, but their objects could not be fetched. Their claims (if any) are unknown. Check them after the merge.
- 2026-12-16 — **Sources checked** (fetched and read this session): Kalshi docs — quick start (auth), demo environment, get-market (schema fields), get-market-orderbook (bids only; yes-ask = 1 − no-bid); NBA official injury-report page (rules and PDF links). Links in `data/sources.json`. Unverified rows are flagged, not filled.
- 2026-12-16 — **Verification performed:** 19 unit tests (`python -m unittest discover -s tests`); site rebuild and link/required-file check (`scripts/check_site.py`); JSON validity for every `data/*.json`; job run in sandbox confirmed each blocked step records a reason. Browser check of `app.js` chart was **not** performed (no headless browser in sandbox); only a syntax parse.
- 2026-12-16 — **Legacy Pages vs workflow.** Pages is configured as a branch source (main, `/`). `.github/workflows/pages.yml` was changed to validation only (no Actions deploy), to avoid a deploy conflict. Logged in F09.
- 2026-12-16 — **Scheduled job pushes to main** every 15 minutes (`job.yml`). Intentional for automation; it can race with PRs. Logged.

## Irregularities and handoffs

- See `review.html` (Flagged for Review) and `data/flagged.json` for the full list with source links.
- Handoff rule followed: no task claimed by another session was edited. None were visible.

## Pull request and merge

- PR: _pending_ (opened after CI on the branch passes).
- Merge result: _pending_.
- GitHub Pages: _pending verification_ (see log entry after merge).
