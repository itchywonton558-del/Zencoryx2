# NBA Decision Lab (`Zencoryx2`)

Evidence-first 2026-27 NBA projection engine, official injury-report diff archive, tamper-evident SHA-256 pre-tip ledger, Kalshi demo fee/monitoring toolkit, and static GitHub Pages dashboard.

**Live GitHub Pages:** https://itchywonton558-del.github.io/Zencoryx2/

## Core Design Principles

1. **Strict surface separation:** `projection.html` (safe to publish, descriptive modeling) is strictly separated from `bet.html` (fail-closed, gated — 0 active picks until validation gates pass).
2. **Line-by-line provenance:** Every data file and table row links an official HTTPS source (`nba.com`, `ak-static.cms.nba.com`, `kalshi.com`, `docs.kalshi.com`). Unverified/truncated values remain blank/null and flagged on `review.html`.
3. **Zero external runtime dependencies:** Primary 8-page dashboard (`index`, `projection`, `bet`, `kalshi`, `injuries`, `strategy`, `data`, `review`), `style.css`, `app.js`, inline SVG charts, and `src/nba_lab/` run completely offline using Python 3.11+ stdlib only.
4. **Secret hygiene:** The Kalshi demo private key was pasted in the request and committed in earlier public Git history; the current working tree contains only a blank credential template, and historical Git objects remain exposed. Treat it as compromised and rotate/revoke it. Scheduled sync and trade workflows read only GitHub Actions secrets and use the demo API host; actual order placement also requires the explicit repository variable `ENABLE_DEMO_TRADES=true`, configuration opt-in, and all strategy/risk gates. The current integration cannot list or write Actions secrets (HTTP 403), so replacement-secret status is unknown and no live authenticated-order claim is made. Signing tests use generated throwaway keys. See [Flagged for Review](review.html#security).

## Integrated Repository Architecture

- **Verified 2026-27 Snapshot Dashboard & Engine (`arena/4716ed14-zencoryx2`):**
  - `data/` — 30-team standings, traditional/opponent/advanced stats, 30 sourced arenas, Dec 14–19 schedule, 5 verified final linescores + unsettled `DEN@POR`, `SAS@CLE` box score, Top-14 scoring leaders, 3 archived Dec 16 injury PDF JSONs + diff, 4 frozen pre-registrations (`STRAT-001–004`), RFC 8785-style JCS SHA-256 chained `sealed_picks.jsonl`, `site_bundle.json`, and `data_manifest.json`.
  - `src/nba_lab/` — `provenance.py`, `features.py`, `injury_diff.py`, `models.py`, `ledger.py`, `kalshi_client.py`, `build_pipeline.py`.
  - `scripts/` — `run_pipeline.py`, `validate_site.py`, `kalshi_paper_runner.py`.
  - `tests/test_nba_lab.py` — 15 stdlib `unittest` checks.
  - `index.html`, `projection.html`, `bet.html`, `kalshi.html`, `injuries.html`, `strategy.html`, `data.html`, `review.html`, `style.css`, `app.js`.
- **Preserved Parallel-Session Modules:**
  - `src/*.py`, `tools/`, `docs/`, `strategies/`, `data/status.json`, `live.html`, `picks.html`, `portfolio.html`, `slate.html`, `suggestions.html`, `.github/workflows/{refresh,tests}.yml`, `tests/test_{engine,kalshi_signing}.py` (from PR #12 `arena/dbebf16d-zencoryx2`).
  - `research/strategy_engine.py`, `research/strategy-preregistration.md`, `tests/test_strategy_engine.py` (from PR #10/#11/#13 `arena/29e9c16a-zencoryx2` & `arena/d056c92a-zencoryx2`).

## Local Verification

```bash
python3 scripts/run_pipeline.py
python3 -m unittest discover -s tests -v
python3 scripts/validate_site.py
python3 tools/check_site.py
```

## Preserved Parallel-Session Docs & Add-Ons

- **Automation:** `.github/workflows/nba_refresh.yml` (6h cron verification), `.github/workflows/refresh.yml` (30m cron PR #12 poller), `.github/workflows/pages.yml` (GitHub Pages deploy running both site validators), `.github/workflows/tests.yml`, `.github/workflows/validate.yml`, `.github/workflows/canvas-ci.yml`.
- **Kalshi Canvas Terminal SPA (PR #14, additive):** [`/Zencoryx2/canvas/`](https://itchywonton558-del.github.io/Zencoryx2/canvas/) (source in `canvas-app/`, compiled static bundle in `canvas/`).
- **Docs & Coordination:** `docs/EXECUTIVE_SUMMARY.md` · `docs/RESEARCH_SOURCES.md` · `docs/TEST_REPORT.md` · `review.html` · `COORDINATION.md`.
## Verified Dec 16, 2026 Snapshot Lab (`lab/`, PR #16, non-destructive)
Because GitHub/sandbox egress can block `stats.nba.com`, `lab/` adds a **complete, primary-source-verified Dec 16, 2026 snapshot** and standalone 9-page zero-CDN dashboard (`lab/index.html`) without modifying any root `src/`, `strategies/`, `research/`, `tools/`, `canvas/`, or `canvas-app/` files:
- All 30/30 verbatim 2026-27 NBA team stats (`lab/data/team_stats.json`) & measured HCA (`51.05%`, `194–186`, Wilson 95% CI `[46.0%, 56.0%]`, `PHI` luck z-score `+2.06`)
- All 30/30 Wikipedia-verified NBA arenas & coordinates (`lab/data/arenas.json`), flagging `PHI` Xfinity Mobile Arena, `PHX` Mortgage Matchup Center, and `LAC` Intuit Dome renames
- Official Dec 16 13-game slate (`0022600368`–`0022600380`), Dec 14–15 verified finals (`DEN@POR` Q4 2:45 `in_progress` held from settlement; `SAS@CLE` Wembanyama Q4 `29 vs 19` flagged)
- Official Dec 16 `01:30 AM ET` injury PDF (`lab/data/injuries/`) with `Champagnie → Champagne` drift detection (`0.971`), BOS Derrick White top-8 minutes redistribution (`240.0 min`), and 8 ESPN player logs (`recent_games: []` for Kyrie Irving & Paolo Banchero)
- Kalshi Pro Canvas-inspired interactive `SIMULATED REPLAY` (`lab/live.html`), isolated `lab/projection.html` vs locked `lab/bet.html`, 4 frozen pre-registrations (`H1`–`H4`), tamper-evident 14-row SHA-256 ledger (`lab/data/ledger/picks.jsonl`), and 13 `unittest`/`pytest` tests (`lab/tests/test_pipeline.py`).
- Run `python3 lab/scripts/build_site.py && python3 -m unittest discover -s lab/tests -v && python3 lab/scripts/check_site.py`.

## Live-Verified Kalshi Microstructure & 11-Page Evidence Dashboard (`evidence/`, non-destructive)

Mounted cleanly under `evidence/` ([`/Zencoryx2/evidence/`](https://itchywonton558-del.github.io/Zencoryx2/evidence/)) by `arena/20999152-zencoryx2` without modifying any root dashboard, `src/`, `data/`, `canvas/`, `lab/`, or `desk/` files. Adds real-fetched Kalshi Trade API v2 fixed-point microstructure (`13/13` Dec 16 `KXNBAGAME` production quotes, demo vs prod `LAL@MIN` liquidity comparison, `3` depth-10 `orderbook_fp` snapshots, `25` `SASTOR-SAS` trades, `32` `SASCLE-SAS` 1-min Q4 closes with `5` verified `≥ $0.10` jumps, `25` hourly candles, `KXNBATOTAL-26DEC16CLEORL` & `KXNFLGAME` topic-separated samples), the premature Kalshi demo settlement anomaly catch (`26DEC17PORIND-IND` & `26DEC17ATLDEN-DEN` finalized `yes` on Dec 15 before Dec 17 tip), verified `LAL`/`MIN`/`ORL` top-12 rotation minutes with an interactive redistribution simulator, `5` injured-player NBA.com boxscore logs (`29` games), Dec 12–17 schedule (`43` games), `17`-entry SHA-256 ledger (`0` bets) with WebCrypto verification, `14` stdlib `unittest` checks, and `evidence-ci.yml` + `workflow_dispatch`-only `evidence-refresh.yml` (no competing cron writer).
- Run `cd evidence && python3 -m pipeline.build_site --verify-ledger && python3 -m unittest discover -s tests -v && python3 scripts/validate_site.py`.

---

## Zencoryx sub-site & trading loop (session `arena/a5a7472a-zencoryx2`)

An additional self-contained research + paper-trading surface mounted under
**`zencoryx/`** (built output; source in `site/pages`, `site/assets`,
`tools/build_zencoryx_site.py`) so it never overwrites the root dashboard:

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m zencoryx e2e        # collect → freeze → predict → signals → trade → settle → backtest → report → verify
.venv/bin/python -m pytest tests/test_core.py -q   # 20 tests
.venv/bin/python tools/build_zencoryx_site.py      # build zencoryx/
.venv/bin/python tools/check_links.py              # link + source-row check on zencoryx/
```

- **Two independent estimators** (Elo with home-court pinned to the
  measured home-win rate; possessions × PPP) — disagreement is the
  headline signal, OOS-log-loss-weighted blend underneath, market-anchored
  prior, per-team luck z-band, minutes-redistribution model.
- **5 pre-registered strategies** (SHA-256 frozen before first bet),
  hash-chained pick ledger (publish before tip, verify after settlement),
  8 validation gates + robustness critique; rho-aware parlay pricing with
  the naive product printed alongside.
- **Automated paper/demo loop** — Kalshi demo API when reachable
  (Ed25519), clearly labeled SIMULATED fallback offline; fees included;
  trades categorized by strategy / market kind / topic / team.
- **Pages under `zencoryx/`**: executive summary, live dashboard (price
  chart with 15m/1h/6h/24h/7d windows, liquidity depth, ≥$0.10 sharp-move
  table with UNVERIFIED cause flags), picks, strategies & gates,
  performance, data & sources, Flagged for Review, suggestions, open
  questions, tool limitations, coordination log.
- Backtest on the labeled simulated feed (machinery validation, not
  real-market edge): `value_side` passes all gates; the other four are
  refused with explicit reasons.

## Mission live dashboard (`mission/`, session `arena/80cab560-zencoryx2`)

A single canonical integration page aggregating the repo's verified committed
snapshots: interactive Kalshi demo price chart (x = time with 60s/5m/15m/1h/6h/24h/All
windows, y = contract price, hover crosshair, 30s polling), liquidity/depth panel,
events grouped by topic, ≥$0.10 sharp-move table with UNVERIFIED causes, two-estimator
**projection surface** (disagreement headline, blend underneath, rotation-availability
column, recomputed rest/B2B/3-in-4/travel, luck z-band, pinned HCA, possessions×PPP
totals, naive-vs-rho parlay pricing), and a strictly separate **gated bet surface**
(LOCKED until n≥10 + net>0 + |z|≥2 on settled trades). Five strategies (M1–M5) are frozen
in `mission/strategies/preregistration.json` before any bet; fee-inclusive paper fills
go to a tamper-evident hash-chained ledger (`mission/data/paper_ledger.jsonl`), settled
only on official results cross-checked with verified NBA finals. The scheduled
`mission-refresh` workflow fetches live Kalshi demo data in GitHub Actions every 30 min
and attempts at most one capped (≤10 contracts, M3 YES, ≥7c edge) signed demo order
**only** on explicit dispatch with repo secrets + `ALLOW_DEMO_TRADES=1` — never a
committed key (the chat-pasted demo key is treated as compromised; rotate it, then set
`KALSHI_DEMO_KEY_ID`/`KALSHI_DEMO_PRIVATE_KEY` as Actions secrets). See `mission/README.md`.
Live: https://itchywonton558-del.github.io/Zencoryx2/mission/
