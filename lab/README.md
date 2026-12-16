# Zencoryx2 — Evidence-First NBA Decision Lab & Kalshi Research Suite

Static, offline-safe, zero-CDN research dashboard for the **December 16, 2026** 13-game NBA slate backed by a stdlib-only Python 3.11 pipeline, tamper-evident SHA-256 hash-chained ledger, and strict fail-closed audit gates.

- **Live GitHub Pages:** https://itchywonton558-del.github.io/Zencoryx2/
- **Mode:** Research & paper verification only (**0 / 13 live bets enabled**; zero committed secrets).

## Architecture

| Surface / Module | Purpose |
|---|---|
| `index.html` | Executive overview, measured 2026-27 home-win rate (`51.05%`), SVG NetRtg vs. Luck z-score scatter (`PHI +2.06` flagged), top discrepancies |
| `projection.html` | **Neutral forecast surface** — strictly isolated from wagering UI. Two independent estimators (`A`: Possessions×PPP, `B`: Scoring Margin/Record), headline disagreement (`|A − B|`), Haversine travel miles, B2B flags, rotation availability, and 30-arena SVG travel map |
| `bet.html` | **Separate, fail-closed Bet Surface** — unmet blocker checklist, parlay pricing lab (`measured ρ = null` vs naive product), and public-search Kalshi `KXNBAGAME` rules |
| `live.html` | **Pro Canvas Demo Replay** (`SIMULATED REPLAY` sticky banner) — 2-col/3-col tiled layout, dockable bottom blotter, Seconds/Minutes/Hours chart (`$0.00–$1.00`), `≥ $0.10` jump markers tagged `context_only_not_causation`, and reciprocal Kalshi `orderbook_fp` viewer |
| `injuries.html` | Official Dec 16 `01:30 AM ET` PDF entries (continuation rows merged), automated `Champagnie → Champagne` drift alert, BOS Derrick White top-8 minutes redistribution (`240.0 min`), and 8 ESPN player logs |
| `strategy.html` | Frozen `H1`–`H4` pre-registrations with canonical SHA-256 hashes, direct HTTPS sources (fixing prior audit gaps), and append-only ledger chain refusing `DEN@POR` (`in_progress`) |
| `data.html` | Sortable 30-team 2026-27 stats, Dec 14–15 quarter-score reconciliation (`SAS@CLE` Wembanyama Q4 `29 vs 19`), all 30 Wikipedia-verified arenas (`PHI`/`PHX`/`LAC` renames), and 17-source registry |
| `suggestions.html` | 8 prioritized engineering/data/UX suggestions (`SUG-01`–`SUG-08`) and connected app status matrix |
| `review.html` | 12 flagged discrepancies, blockers, and `REV-01` key-rotation remediation checklist |

## Python Pipeline (stdlib-first, Python 3.11)

```bash
python3 scripts/build_site.py                     # stamp preregs, diff PDFs, compute slate, verify ledger, emit assets/data_bundle.js
python3 -m unittest discover -s tests -v          # 13 unit tests (pytest-compatible)
python3 scripts/check_site.py                     # secret scan, CDN check, surface separation, link & hash-chain audit
python3 scripts/ledger.py --verify                # verify SHA-256 hash chain integrity
```

### Security Rules
- Never paste, commit, or embed API private keys or key IDs in repo files or browser JS.
- `scripts/kalshi_client.py` reads credentials strictly from environment variables: `KALSHI_KEY_ID` and `KALSHI_PRIVATE_KEY_PEM` (or `KALSHI_PRIVATE_KEY_PATH`).
- Optional package `cryptography` is required only for live server-side Ed25519/RSA-PSS request signing; all public checks, tests, and static builds run using Python's standard library alone.
- `Zencoryx1` Vercel projects are untouched.

## Data Caveats (Honest Disclosures)
- **Measured HCA:** `194–186` (`51.05%`, Wilson 95% CI `[46.0%, 56.0%]`) → `+0.36 pts` (scale constant `13.5 pts` disclosed, not fitted to slate).
- **Luck z-score:** `PHI` (`18–9`, Pyth exp `12.66`, `z = +2.06`) is outside the `±1.96` binomial noise band.
- **Unresolved inputs:** `CLE` and `SAS` Dec 16 injury PDFs are `NOT YET SUBMITTED` (B2B2 deadline); `DEN@POR` (`0022600367`) was `Q4 2:45` at retrieval and refused for settlement; no historical OOS backtest or live Kalshi orderbook stream is wired yet.
