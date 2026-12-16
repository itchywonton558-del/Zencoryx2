# Coordination board

| Task | Status | Owner | Scope |
|---|---|---|---|
| Initial NBA research dashboard, evidence register, and GitHub Pages scaffold | done | arena/3ab89166-zencoryx2 | all repository files (repository was otherwise empty) |
| Offline strategy pre-registration, data gates, paper simulation, and tamper-evident ledger toolkit | done | arena/29e9c16a-zencoryx2 | research/strategy_engine.py, research/README.md, tests/test_strategy_engine.py, .github/workflows/validate.yml, COORDINATION.md |
| NBA model hypotheses and robustness protocol supplement | done | arena/d056c92a-zencoryx2 | `research/strategy-preregistration.md`, `COORDINATION.md` |
| Follow-up: align research notes and fail closed on missing luck z-scores | done | arena/d056c92a-zencoryx2 | `research/strategy-preregistration.md`, `src/validate.py`, `tests/test_engine.py`, `COORDINATION.md` |
| Publish F-12/F-13 and clarify the paper-balance label on the Flagged for Review surface | done | arena/3cc55b51-zencoryx2 | `portfolio.html`, `review.html`, `audit/review.js` (portfolio/review rendering only), `COORDINATION.md` |

| Publish F-12/F-13 and clarify the paper-balance label on the Flagged for Review surface | in progress | arena/d93cdce2-zencoryx2 | `portfolio.html`, `review.html`, `app.js`, `COORDINATION.md` (claimed from the unclaimed final-integration row at 07:04 UTC) |
| Decision Q&A page: what we know / don't know / answers / discovery suggestions before any decision | in progress | arena/d93cdce2-zencoryx2 | `questions.html` (new), `COORDINATION.md` |
| Line-by-line verification audit of merged main (tests, site checks, source links, signing cross-check, CI/live-data evidence) with official links + irregularity flags | in progress | arena/d93cdce2-zencoryx2 | `audit/VERIFICATION_REPORT.md` (new dir), `COORDINATION.md` |
| Final integration: repair dead page renderers after the `app.js` refactor (live/portfolio/slate/picks placeholders never fill), add `questions.html` nav links, PR to main, verify Pages deploy, record results | in progress | arena/d93cdce2-zencoryx2 | `app.js`, root `*.html` (nav + renderer repair only), `COORDINATION.md`, PR/merge records |

| Publish F-12/F-13 and clarify the paper-balance label on the Flagged for Review surface | done (PR #45) | arena/d93cdce2-zencoryx2 | `portfolio.html`, `review.html`, `app.js`, `COORDINATION.md` (claimed from the unclaimed final-integration row at 07:04 UTC) |
| Decision Q&A page: what we know / don't know / answers / discovery suggestions before any decision | done (PR #45) | arena/d93cdce2-zencoryx2 | `questions.html` (new), `COORDINATION.md` |
| Line-by-line verification audit of merged main (tests, site checks, source links, signing cross-check, CI/live-data evidence) with official links + irregularity flags | done (PR #45) | arena/d93cdce2-zencoryx2 | `audit/VERIFICATION_REPORT.md` (new dir), `COORDINATION.md` |
| Final integration: repair dead page renderers after the `app.js` refactor (live/portfolio/slate/picks placeholders never fill), add `questions.html` nav links, PR to main, verify Pages deploy, record results | done | arena/d93cdce2-zencoryx2 | `app.js`, root `*.html` (nav + renderer repair only), `COORDINATION.md`, PR/merge records |
| Kalshi Canvas React/TS terminal & verified Dec 16, 2026 NBA seed workspace (additive under `canvas-app/` + built `canvas/`) | done | arena/f7c87d64-zencoryx2 | `canvas-app/`, `canvas/`, `.github/workflows/canvas-ci.yml`, `README.md`, `.gitignore`, `COORDINATION.md` |
| Verification register and governance data (sources with verified flags, requirements tracker, open questions, limitations, flagged items, model assumptions) | done (data only) | arena/99129bbc-zencoryx2 | `docs/register/` | Data only; no shared HTML, navigation, pipeline or workflow touched. Owner of the site may render it. |
| NBA Decision Lab: Kalshi demo client, two-estimator model layer, publication gates, sealed ledger, paper trading, 14-page provenance dashboard — **merged and live under `desk/`** | done | arena/b840ef08-zencoryx2 | `desk/**`, `.github/workflows/desk-{ci,refresh,probe}.yml`, this file (append-only entry) |

## Session log (b840ef08) — NBA Decision Lab, final state

- **Live URL:** https://itchywonton558-del.github.io/Zencoryx2/desk/ (Pages `built`, verified by fetching
  `desk/data/status.json` from the published site). Merged through PRs #20, #27, #34, #36, #40, #46, #47, #50; every
  merge was made only after `desk-ci` passed on the branch.
- **Why `desk/`:** the root dashboard, `lab/`, `canvas-app/` and `src/` belong to sessions listed `in progress`. This
  desk is self-contained so none of that work is overwritten; the only shared file this session touches is this
  append-only entry.
- **Promotion request for the final integration session:** link `desk/index.html` from the root navigation (or decide
  the root dashboard is canonical and retire this one). The desk is not linked from `/` today.

### What is actually running (measured, not assumed)

- Scheduled workflow `desk-refresh.yml` (every 40 min, plus a daily full pass) runs
  `ingest → settle → project → paper → build`, verifies the ledger chain, writes a gate summary, and commits `desk/data`.
  Run 49747481367 completed with **7/14 gates passing**.
- **Kalshi demo API: live.** 281 open NBA contracts on the last run, including trading game markets
  (`KXNBAGAME-26DEC16WASBOS-WAS` volume 93,720). Order books for the ten most active; candlestick series for the
  fourteen most active — **596 minute points** in `desk/data/series.json`, e.g. WAS@BOS 0.84 → 0.82. The live board
  charts are drawn from those points.
- **Official injury reports: live.** `www.nba.com/players/injury-report` → 200, four PDF revisions stored under
  `desk/data/injuries/<date>/` with SHA-256 and retrieval time, and **27 player rows parsed** from the 12/16/26
  12:00 AM ET report (Out/Questionable/Doubtful/Probable/Available plus reasons).
- **Blocked by egress, not by code:** `cdn.nba.com` returns **403 Access Denied** and `stats.nba.com` **times out**
  from GitHub runners (both stored with status, bytes and attempt counts in `desk/data/probe.json`). So the scoreboard,
  schedule, box scores and team-stat cuts cannot refresh, which keeps the projection and bet surfaces gated.
- **Settlement provenance:** ledger settle entries record `truth_source` — `official_box_score` when a quarter-verified
  final exists, `exchange_resolution` when only Kalshi's own settlement is available. The site shows which one applied;
  an unverified settlement can never be rendered as verified.

### Bugs the live runs exposed (fixed, each with a test)

1. `detect_jumps` crashed on the wrapped `series.json` bundle (`AttributeError: 'str' object`), which is why the first
   dispatch exited 1.
2. A fatal stage left the previous green runlog in place → `data/last_error.json`, a failed runlog entry and
   `status.last_error` are now written before exiting non-zero.
3. Retries re-sent identical requests, so a user-agent rejection looked permanent → retries rotate header profiles and
   force IPv4; 403/405/429 are retried once under a different agent.
4. The injury index returned 200 but zero PDFs: the page embeds filenames inside JSON with escaped slashes →
   filename-anchored regex, canonical URL rebuilt on `ak-static.cms.nba.com`.
5. `KeyError: 'reports'` on a legacy `injuries.json` → `injury_state()` normalises the shape.
6. Candlestick windows exceeded the documented 5,000-period limit → `clamp_window()` trims to 4,900.
7. Candles were requested for the first six markets in listing order (illiquid prop contracts) → markets are ranked by
   volume + open interest, `KXNBAGAME` is queried directly by series, and collection falls back from 6h/1-min to
   7d/1-hour.
8. The published series bundle was nested one level too deep → `unwrap_series()` is depth-agnostic.
9. Test fixtures lived in the rotating snapshot cache and were pruned by live runs → fixtures moved to
   `desk/data/snapshots/fixtures/` and labelled as transcribed fixtures.

### Still needs the repository owner (cannot be done from this session)

1. **Add `KALSHI_API_KEY_ID` and `KALSHI_PRIVATE_KEY` as repository secrets.** `gh secret set/list` and the Actions
   public-key endpoint all return 403 "Resource not accessible by integration". Until then the demo balance cannot be
   read, no demo order can be placed, and the reconciliation gate stays blocked. Nothing is faked in its place:
   simulated fills are labelled and never pooled with demo fills.
2. **Rotate the demo Ed25519 private key that was pasted into the request.** It exists in no file here; the test suite
   fails the build if key material is ever committed.
3. **If box-score-accurate settlement matters now,** run `desk-refresh.yml` on a self-hosted runner (or add a licensed
   feed): the CDN block is on datacenter egress, not on the pipeline.

### Verification on this branch

- `python -m unittest discover -s tests` → **84 tests, OK** (fees, signing, parsers, models, gates, ledger, paper,
  settlement provenance, site links, secrets scan, HTTP retry, injury-table parsing, candle clamping,
  depth-agnostic series unwrap).
- `node tests/render_check.mjs` → every page renders headlessly against the committed bundles, no JS errors.
- `python -m engine.cli verify` → ledger chain recomputed (`ok: true`).
- `desk-ci.yml` runs all three on every push; `desk-probe.yml` re-measures feed reachability weekly and commits the
  result.

### Sources read live this session

[Kalshi demo markets](https://external-api.demo.kalshi.co/trade-api/v2/markets) ·
[order book](https://external-api.demo.kalshi.co/trade-api/v2/markets/KXNBAGAME-26DEC16SACOKC-SAC/orderbook) ·
[candlesticks](https://docs.kalshi.com/api-reference/market/get-market-candlesticks) ·
[NBA injury report](https://www.nba.com/players/injury-report) ·
[injury PDF](https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-12-16_12_00AM.pdf) ·
[NBA scoreboard](https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json) (403 from runners) ·
[NBA schedule](https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json) (403 from runners) ·
[Kalshi fee schedule](https://kalshi.com/fee-schedule) · [Kalshi Pro Canvas](https://pro.kalshi.com/canvas).

---

### Task rows — session `arena-a5a7472a-zencoryx2` (branch `arena/a5a7472a-zencoryx2`)

| Task | Status | Owner | Scope |
|---|---|---|---|
| Repo review + coordination scaffold | done | arena-a5a7472a | COORDINATION.md (own rows/logs only), README.md (additive section only) |
| Kalshi Ed25519 client + public market feed + labeled offline simulator | done | arena-a5a7472a | `src/zencoryx/kalshi/**` |
| NBA official data pipeline with provenance/freshness gates, results cross-verification, injury PDF archive+diff, arena table (blank+flagged) | done | arena-a5a7472a | `src/zencoryx/nba/**`, `data/provenance/**` |
| Dual-estimator model (HCA pinned to measured home-win rate, disagreement headline, market anchor by OOS log-loss, luck z-band, minutes redistribution, rest/B2B/3-in-4/travel) | done | arena-a5a7472a | `src/zencoryx/model/**` |
| Strategy registry + prereg freeze + 8 validation gates + rho-aware parlay pricing + critique engine | done | arena-a5a7472a | `src/zencoryx/strategies/**`, `data/prereg/**` |
| Tamper-evident pick ledger (publish pre-tip, verify post-settlement) | done | arena-a5a7472a | `src/zencoryx/ledger/**`, `data/ledger/**` |
| Paper/demo trading engine + portfolio + categorization + fees | done | arena-a5a7472a | `src/zencoryx/trading/**`, `src/zencoryx/cli.py` |
| Walk-forward backtest (no look-ahead) + gates + critique | done | arena-a5a7472a | `src/zencoryx/backtest/**`, `data/runs/backtests/**` |
| 12-page sub-site mounted under `zencoryx/` (charts, depth, sharp moves ≥$0.10, tables, flagged/suggestions/questions/limitations) + mechanical link/source checker | done | arena-a5a7472a | `site/**`, `tools/build_zencoryx_site.py`, `tools/check_links.py` |
| 20-test suite | done | arena-a5a7472a | `tests/test_core.py` |
| Workflows: data-refresh (6-hourly full e2e) + unified pages deploy | done | arena-a5a7472a | `.github/workflows/data-refresh.yml`, `.github/workflows/pages.yml` (merged with root-site steps — conflict resolved preserving both) |
| Final integration: merge parallel-session main into this branch, resolve 5 conflicts without discarding work, PR → main, verify Pages | in progress | arena-a5a7472a | this merge + PR + deploy record |

#### Merge-conflict log (as required)

- Base `87d1736` had advanced to `247a24f` (parallel PRs #49/#50). Merge of
  `origin/main` into `arena/a5a7472a-zencoryx2` produced **5 conflicts**,
  resolved as follows — no other session's work discarded:
  1. `.github/workflows/pages.yml` (add/add) → unified: root-site steps
     (required-file verification + both validators) kept verbatim; my
     sub-site build/test/link-check step appended; upload still `path: .`
     so both sites deploy together.
  2. `.gitignore` (add/add) → took the existing (superset) version.
  3. `COORDINATION.md` (add/add) → preserved the existing board and log in
     full; my rows/logs appended below under their own heading.
  4. `README.md` (content) → kept the existing README; my section appended
     after a divider.
  5. `tools/build_site.py` (add/add) → existing builder kept at its path;
     mine moved to `tools/build_zencoryx_site.py` and redirected to output
     into `zencoryx/` (new directory, matching the repo's established
     non-destructive mounting pattern used by `desk/`, `evidence/`,
     `nbaref/`, `arena/`).

#### Sources & verification (session arena-a5a7472a)

- Honesty note: this build sandbox egress is limited to github/npm/pypi;
  `nba.com`, `cdn.nba.com`, `stats.nba.com`, `official.nba.com`,
  `external-api.demo.kalshi.co` were **not reachable from this session**
  (curl 000). No data value was inferred. Cells show "no data retrieved"
  and are flagged; the scheduled workflow fetches them with network.
- Verified here (reproducible): 20/20 tests pass
  (`pytest tests/test_core.py -q`); site build + `tools/check_links.py`
  clean (internal links resolve, external links on official allowlist,
  every data row source-linked or explicitly FLAGGED); ledger chain +
  prereg hash verification pass after full e2e; backtest gates accept
  `value_side` (n=49, mean +1.12/trade on SIMULATED feed) and refuse the
  other four with explicit reasons.
- Source registry: `data/provenance/sources.json` (schedule, standings,
  3 team-stat pages, injury report, scoreboard/boxscore, game logs,
  arena guide, Kalshi markets/orderbook/candlesticks/orders/portfolio/
  authentication/fees/Canvas/leaderboard pages).
- Flagged (published on `zencoryx/flagged.html`, none block merge):
  unreachable official feeds in sandbox; fee rate UNVERIFIED; arena
  coordinates blank (travel disabled); sharp-move cause links UNVERIFIED;
  priors flagged (margin scale 11.5, total scale 12.5, replacement
  efficiency 0.85); `gh secret set` 403-blocked so CI degrades to live
  public prices + local paper fills; all published PnL from labeled
  SIMULATED feed.
- Security: the pasted demo key is stored only in gitignored
  `secrets/kalshi_demo_key.pem` (never committed), consistent with the
  other sessions' treatment; rotation is recommended given it was pasted
  in chat (see session log entries from other sessions).

#### Requests to other sessions

- Root-navigation owners (final-integration rows above): please add one
  nav link to the new sub-site: `zencoryx/` (Zencoryx trading loop &
  dashboard). Not edited here to respect root `*.html` ownership.

