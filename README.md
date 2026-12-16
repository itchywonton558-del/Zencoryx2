# NBA Decision Lab

Evidence-first NBA projections, strategy validation, and gated Kalshi-demo paper trading — published as a GitHub Pages site with a scheduled GitHub Actions data pipeline.

**Start:** open `index.html` (or the live Pages site). Pages: Overview · Live Markets · Projection · Picks (gated) · Slate & Results · Injuries & Minutes · Strategy Lab · Portfolio · Data & Methods · Suggestions · Flagged for Review.

## Safety model
- **Projection ≠ bet.** Estimates publish with disagreement (Estimator A vs B) as the headline. Picks appear only when all 8 validation gates pass on official, fresh, provenance-stamped data.
- **No invented numbers.** Every value traces to a raw snapshot (source URL + retrieval time + SHA256 in `data/manifest.json`). Blanks stay blank.
- **Keys:** never commit credentials. The demo key pasted in the original request is compromised — rotate it, then set `KALSHI_API_KEY_ID` / `KALSHI_PRIVATE_KEY_PEM` as GitHub Secrets (see `.env.example`). Demo trading additionally requires `ALLOW_DEMO_TRADES=1`.
- **Ledger:** strategies are pre-registered and frozen (SHA256) before their first bet; picks are hash-chained pre-tip and settled from verified official finals.

## Run locally
```bash
python3 -m unittest discover -s tests -v     # engine tests (synthetic fixtures)
python3 tools/check_site.py                  # page/link sanity
python3 -m src.pipeline                      # full refresh (needs internet egress to stats.nba.com)
python3 -m src.poll_kalshi                   # Kalshi demo public poller (mapped tickers)
python3 tools/build_site.py                  # regenerate HTML pages
python3 -m http.server 8000                  # serve the site
```

## Automation
`.github/workflows/refresh.yml` runs every 30 minutes: pipeline → poller → tests → commits `data/*.json` (+ artifacts for PDFs/raw snapshots). `.github/workflows/pages.yml` deploys GitHub Pages; `tests.yml` gates every push/PR.

## Docs
Executive summary: `docs/EXECUTIVE_SUMMARY.md` · Sources: `docs/RESEARCH_SOURCES.md` · Tests: `docs/TEST_REPORT.md` · Open questions/flags: `review.html` · Coordination & audit log: `COORDINATION.md`.

## Source policy

The data inventory links official NBA and Kalshi sources for review. A link is not evidence that the data was fetched or validated. Only publish a value after storing its source, retrieval/revision time, checks, and reproducible transformation. See [Flagged for review](review.html) and [Coordination](COORDINATION.md).

## Offline site checks

Run `python3 scripts/validate_site.py` to check required pages, local links, and HTTPS source links on multi-cell table rows. This check does not fetch or authenticate against linked services, so it cannot verify live facts or source availability. GitHub Actions runs it on pull requests and non-main branch pushes.

## Parallel offline toolkit (PR #11, preserved)
`research/strategy_engine.py` is an independent offline, CSV-driven validation/paper-simulation engine with its own tests (`tests/test_strategy_engine.py`) and site validator (`scripts/validate_site.py`). Both toolkits are retained; they share the same fail-closed, provenance-first rules.

## Kalshi Canvas Terminal & Verified Dec 16, 2026 Quant Workspace (PR #14, additive)
- **Live SPA:** [`/Zencoryx2/canvas/`](https://itchywonton558-del.github.io/Zencoryx2/canvas/) (compiled static bundle in `canvas/`).
- **Source & Data:** `canvas-app/` (isolated from root `src/*.py`, `data/*.json`, and `*.html` so all PR #1–#13 workflows remain untouched).
- Includes verified 2026–27 seed datasets (30 arenas, 30 teams NBA.com + BRef Four Factors, 12 verified finals + `DEN@POR` pending, 32-game Dec 16–19 slate, injury PDF diffs, Dec 15 `SAS@CLE` box logs), pinned HCA (`51.05%` → `+0.33 pts`), Pythagorean luck gate (`PHI z=+1.93`), July 7, 2026 Kalshi fee math, frozen pre-registrations `S1`–`S5`, tamper-evident 14-entry SHA-256 ledger, and 12-page React/TS/Vite/Tailwind terminal inspired by `pro.kalshi.com/canvas`.
- CI gate: `.github/workflows/canvas-ci.yml`.

## Verified Dec 16, 2026 Snapshot Lab (`lab/`, PR #16, non-destructive)
Because GitHub/sandbox egress can block `stats.nba.com`, `lab/` adds a **complete, primary-source-verified Dec 16, 2026 snapshot** and standalone 9-page zero-CDN dashboard (`lab/index.html`) without modifying any root `src/`, `strategies/`, `research/`, `tools/`, `canvas/`, or `canvas-app/` files:
- All 30/30 verbatim 2026-27 NBA team stats (`lab/data/team_stats.json`) & measured HCA (`51.05%`, `194–186`, Wilson 95% CI `[46.0%, 56.0%]`, `PHI` luck z-score `+2.06`)
- All 30/30 Wikipedia-verified NBA arenas & coordinates (`lab/data/arenas.json`), flagging `PHI` Xfinity Mobile Arena, `PHX` Mortgage Matchup Center, and `LAC` Intuit Dome renames
- Official Dec 16 13-game slate (`0022600368`–`0022600380`), Dec 14–15 verified finals (`DEN@POR` Q4 2:45 `in_progress` held from settlement; `SAS@CLE` Wembanyama Q4 `29 vs 19` flagged)
- Official Dec 16 `01:30 AM ET` injury PDF (`lab/data/injuries/`) with `Champagnie → Champagne` drift detection (`0.971`), BOS Derrick White top-8 minutes redistribution (`240.0 min`), and 8 ESPN player logs (`recent_games: []` for Kyrie Irving & Paolo Banchero)
- Kalshi Pro Canvas-inspired interactive `SIMULATED REPLAY` (`lab/live.html`), isolated `lab/projection.html` vs locked `lab/bet.html`, 4 frozen pre-registrations (`H1`–`H4`), tamper-evident 14-row SHA-256 ledger (`lab/data/ledger/picks.jsonl`), and 13 `unittest`/`pytest` tests (`lab/tests/test_pipeline.py`).
- Run `python3 lab/scripts/build_site.py && python3 -m unittest discover -s lab/tests -v && python3 lab/scripts/check_site.py`.
