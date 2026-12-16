# Zencoryx2 — Evidence-First NBA Decision Lab & Kalshi Demo Tracker

Static GitHub Pages dashboard and zero-dependency Python 3.11 pipeline for 2026-27 NBA line origination, strategy validation, tamper-evident pre-tip SHA-256 logging, and official Kalshi Trade API v2 market tracking.

> **Security notice:** A Kalshi demo Ed25519 private key (key ID `6a77cab2-a10a-41ff-a364-14c9a32fee8d`) was pasted in the originating session prompt. **Treat it as compromised, revoke/rotate it immediately in Kalshi Demo**, and store the replacement solely in environment variables or GitHub Actions secrets. No private key is stored anywhere in this repository.

## Live Site & Pages

All 11 static pages live at the repository root (generated deterministically by `python3 -m pipeline.build_site`, offline-safe with zero external JS/CSS CDNs):

| Page | Purpose |
| --- | --- |
| `index.html` | Executive summary, KPI strip, security & anomaly callouts, strict surface split |
| `projection.html` | **`projection` surface (safe now):** 13 Dec 16 games, dual estimators with headline disagreement `\|A − B\|`, possessions×PPP totals vs naive avg, rotation availability column, luck noise-band check |
| `bet.html` | **`bet` surface (gated — 0 picks):** 7-item release gate checklist and Kalshi demo portfolio tracker by trade category |
| `markets.html` | Interactive SVG price chart (Seconds / Minutes / Hours), `≥ $0.10` jump annotations (`SAS@CLE` Q4), 10-level orderbook ladders, separated topics (`KXNBAGAME`, `KXNBATOTAL`, `KXNFLGAME`), and demo early-settlement anomaly audit |
| `injuries.html` | Official 2026-12-16 01:30 AM ET injury report (114 entries + 8 `NOT YET SUBMITTED`), diff vs 01:15 AM ET (0 status changes, 1 spelling diff), interactive top-8 minutes redistribution (`LAL`/`MIN`/`ORL`), and 5 injured-player game logs |
| `strategy.html` | 4 frozen pre-registrations, 6-gate competition leaderboard (all 4 gated at `N=0` OOS), adversarial critique, and Gaussian-copula parlay calculator (`ρ` blank until measured, shown beside naive `P(A)·P(B)`) |
| `ledger.html` | Tamper-evident SHA-256 ledger (`data/ledger.json`, 17 entries: 4 pre-regs + 13 pre-tip projections + 0 bets), in-browser WebCrypto verifier, and Dec 12–15 official results & quarter scores |
| `standings.html` | 30-team standings & efficiency, pinned HCA (`194–186`, `51.05%`, `~+0.32 pts`), Pythagorean luck z-score gate (`\|z\| ≤ 1.96`), and Dec 16 B2B / 3-in-4 / Haversine travel table |
| `data.html` | Provenance & consistency gate report, dataset inventory, model formulas, and 30-arena coordinate table |
| `suggestions.html` | Connected Tools & Limitations matrix (GitHub, Vercel, Supabase, Linear, Notion, Google Docs, Google Sheets), live/interactive roadmap, chart simplification ideas, and 5 open decision questions |
| `review.html` | Flagged for Review register covering all irregularities, unverified fields, coverage gaps, and discovery paths with official source links |

## Core Guarantees & Source Policy

1. **Every multi-cell table row links to an HTTPS source** (enforced by `scripts/validate_site.py`).
2. **Strict surface separation:** `surfaces.projection` and `surfaces.bet` are separate routes, JSON keys, and ledger tags. Zero bet picks are emitted until all 6 validation gates clear.
3. **No demo-only settlement:** `demo-api.kalshi.co` finalized two future Dec 17 NBA markets (`KXNBAGAME-26DEC17PORIND-IND`, `KXNBAGAME-26DEC17ATLDEN-DEN`) on Dec 15 (~3 days before tip). `pipeline/ledger.py` strictly refuses any settlement except `result_source="nba_official"` with `game_status == 3` (Final).
4. **No fabricated values:** Unmeasured quantities (OOS log-loss weight `w_model`, parlay correlation `ρ`, 27 unfetched team rotations, Dec 12–14 quarter scores, demo account cash) remain explicitly blank (`—` / `null`) and are logged on `review.html`.
5. **Pinned HCA:** Home-court advantage is pinned to the measured 2026-27 non-neutral home-win rate (`σ · Φ⁻¹(p_home)` with `σ = 12.0` prior), not freely fitted.
6. **GitHub-only execution:** Per user instructions, all code, data snapshots, CI, and hosting run on GitHub only. `Vercel` (enabled connector linked to `Zencoryx1`) was left untouched; `Supabase`, `Linear`, `Notion`, `Google Docs`, and `Google Sheets` are disconnected.

## Local Commands (Python 3.11+ Stdlib Only)

```bash
# Build data/ledger.json, data/generated/dashboard.json, and all 11 HTML pages
python3 -m pipeline.build_site

# Verify canonical SHA-256 ledger digests offline
python3 -m pipeline.build_site --verify-ledger

# Run unit tests
python3 -m unittest discover -s tests -v

# Validate required pages, local links/assets, and per-row HTTPS source links
python3 scripts/validate_site.py

# Dry-run live NBA/Kalshi refresh (requires outbound network access)
python3 -m pipeline.ingest --dry-run --archive-pdf
```

## Environment Variables for Kalshi Demo API (Optional, Rotated Key Only)

```bash
export KALSHI_DEMO_KEY_ID="<rotated-key-id>"
export KALSHI_DEMO_PRIVATE_KEY_PATH="/path/to/rotated_demo_key.pem"  # or KALSHI_DEMO_PRIVATE_KEY_PEM
export KALSHI_ALLOW_DEMO_ORDERS="false"  # must explicitly be "true" to submit demo orders; prod hosts are always blocked
```

Configured Kalshi endpoints:
- REST (demo): `https://external-api.demo.kalshi.co/trade-api/v2`, `https://demo-api.kalshi.co/trade-api/v2`
- WebSocket (demo): `wss://external-api-ws.demo.kalshi.co/trade-api/ws/v2`, `wss://demo-api.kalshi.co/trade-api/ws/v2`
- REST (public read-only reference): `https://api.elections.kalshi.com/trade-api/v2`

## Workflows & Known Caveats

- `.github/workflows/pages.yml` — Deploys static root to GitHub Pages on push to `main`. *(Note: repo Pages `build_type` is currently `legacy` alongside this workflow; switching Settings → Pages → Source to **GitHub Actions** removes concurrent duplicate runs.)*
- `.github/workflows/validate.yml` — Runs `scripts/validate_site.py` and `git diff --check`.
- `.github/workflows/test-pipeline.yml` — Runs `unittest`, deterministic build + `--verify-ledger`, and site validation.
- `.github/workflows/refresh-data.yml` — Scheduled (`0 1,10,17,21 * * *` UTC) and manual data refresh that archives the latest 15-min NBA injury PDF, patches live scoreboard & matching Kalshi quotes, checks provenance gates, and aborts without writing on any `FAIL`.
- See `COORDINATION.md` for parallel-session task claims and PR merge logs.
