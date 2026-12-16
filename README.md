# NBA Decision Lab (`Zencoryx2`)

Evidence-first 2026-27 NBA projection engine, official injury-report diff archive, tamper-evident SHA-256 pre-tip ledger, Kalshi demo fee/monitoring toolkit, and static GitHub Pages dashboard.

**Live GitHub Pages:** https://itchywonton558-del.github.io/Zencoryx2/

## Core Design Principles

1. **Strict surface separation:** `projection.html` (safe to publish, descriptive modeling) is strictly separated from `bet.html` (fail-closed, gated — 0 active picks until validation gates pass).
2. **Line-by-line provenance:** Every data file and table row links an official HTTPS source (`nba.com`, `ak-static.cms.nba.com`, `kalshi.com`, `docs.kalshi.com`). Unverified/truncated values remain blank/null and flagged on `review.html`.
3. **Zero external runtime dependencies:** All 8 HTML pages, `style.css`, `app.js`, inline SVG charts, and the Python 3.11+ pipeline/test suite run completely offline without third-party CDNs or packages.
4. **Secret hygiene:** A Kalshi demo private key pasted in chat (`6a77cab2-a10a-41ff-a364-14c9a32fee8d`) is treated as compromised, excluded from Git/frontend, and checked by CI secret scanning. Live signing loads credentials strictly from environment variables (`KALSHI_DEMO_KEY_ID`, `KALSHI_DEMO_PRIVATE_KEY_PATH` / `_PEM`).

## Repository Structure

- `data/` — Verified 2026-27 NBA standings, traditional/opponent/advanced team stats (30 teams), 30 arenas with coordinates, Dec 14–19 schedule, verified final results + unsettled `DEN@POR`, `SAS@CLE` box score, Top-14 scoring leaders, 3 archived Dec 16 injury PDF JSONs + diff, 4 frozen strategy pre-registrations, SHA-256 chained `sealed_picks.jsonl`, `site_bundle.json`, and `data_manifest.json`.
- `src/nba_lab/` — `provenance.py`, `features.py`, `injury_diff.py`, `models.py`, `ledger.py`, `kalshi_client.py`, `build_pipeline.py`.
- `scripts/` — `run_pipeline.py`, `validate_site.py`, `kalshi_paper_runner.py`.
- `tests/` — `test_nba_lab.py` (15 stdlib `unittest` checks).
- `*.html`, `style.css`, `app.js` — 8-page dashboard (`index`, `projection`, `bet`, `kalshi`, `injuries`, `strategy`, `data`, `review`).
- `.github/workflows/` — `pages.yml`, `validate.yml`, `nba_refresh.yml`.

## Local Verification

```bash
python3 scripts/run_pipeline.py
python3 -m unittest discover -s tests -v
python3 scripts/validate_site.py
```

## Optional Live Kalshi Dependencies

Core modeling, validation, and tests use Python 3.11+ stdlib only. For live Ed25519 signing against Kalshi demo APIs:

```bash
pip install -r requirements.txt
export KALSHI_DEMO_KEY_ID="your-rotated-demo-key-id"
export KALSHI_DEMO_PRIVATE_KEY_PATH="/path/outside/repo/kalshi_demo.pem"
python3 scripts/kalshi_paper_runner.py --check-auth
```

See `COORDINATION.md` for parallel-session logs and `review.html` for flagged irregularities, connector limitations, and open questions.
