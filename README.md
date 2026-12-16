# NBA Decision Lab (`Zencoryx2`)

Evidence-first 2026-27 NBA projection engine, official injury-report diff archive, tamper-evident SHA-256 pre-tip ledger, Kalshi demo fee/monitoring toolkit, and static GitHub Pages dashboard.

**Live GitHub Pages:** https://itchywonton558-del.github.io/Zencoryx2/

## Core Design Principles

1. **Strict surface separation:** `projection.html` (safe to publish, descriptive modeling) is strictly separated from `bet.html` (fail-closed, gated — 0 active picks until validation gates pass).
2. **Line-by-line provenance:** Every data file and table row links an official HTTPS source (`nba.com`, `ak-static.cms.nba.com`, `kalshi.com`, `docs.kalshi.com`). Unverified/truncated values remain blank/null and flagged on `review.html`.
3. **Zero external runtime dependencies:** Primary 8-page dashboard (`index`, `projection`, `bet`, `kalshi`, `injuries`, `strategy`, `data`, `review`), `style.css`, `app.js`, inline SVG charts, and `src/nba_lab/` run completely offline using Python 3.11+ stdlib only.
4. **Secret hygiene:** A Kalshi demo private key pasted in chat (`6a77cab2-a10a-41ff-a364-14c9a32fee8d`) is treated as compromised, excluded from Git/frontend, and scanned by CI. Live signing loads credentials strictly from environment variables (`KALSHI_DEMO_KEY_ID`, `KALSHI_DEMO_PRIVATE_KEY_PATH` / `_PEM`).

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
