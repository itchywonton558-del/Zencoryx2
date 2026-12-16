# Zencoryx2

Quantitative NBA research dashboard, tamper-evident prediction ledger, and guarded **Kalshi Demo** trading workspace inspired by [pro.kalshi.com/canvas](https://pro.kalshi.com/canvas).

- **Live Dashboard (GitHub Pages):** https://itchywonton558-del.github.io/Zencoryx2/
- **Default Environment:** Kalshi **Demo** API (`https://external-api.demo.kalshi.co/trade-api/v2`) & offline paper replay
- **Secret handling:** API private keys must not be committed to Git, PRs, logs, or built static bundles. The prior demo private key was exposed in public Git history; the current working tree has been scrubbed, but history remains exposed and rotation is unverified. Configure only a replacement key in GitHub Actions Secrets or a local ignored `.env`.

## Key Architecture & Integrity Guarantees

1. **Strict Surface Split (`Projections` vs `Bets`)**
   - **Projections (Safe to Publish):** All 32 Dec 16–19, 2026 games with headline model disagreement (`|Est A − Est B|`) **first**, secondary blended fair probability, `Poss × PPP` vs naive PPG totals, DraftKings lines, rest/B2B/3-in-4 + Haversine arena travel, and Pythagorean luck z-score status.
   - **Bets (Gated):** `0` unlocked in the initial snapshot. Games remain `GATED_NO_PUBLISH` until live Kalshi bid-only order books, Dec 16 official injury report PDFs, full season player logs, and calibrated market anchor weight *w* clear.
2. **Measured 2026–27 Parameters (No Stale Priors)**
   - **Pinned Home-Court Advantage:** Measured from all 30 teams' 2026–27 home W–L (`51.05%` home win rate → **`+0.33 pts`**), replacing legacy `+2.5–3.0 pt` priors.
   - **Pythagorean Luck Gate:** Flags teams outside `±1.50` z-score (`PHI`: 18–9 actual vs 13–14 Pyth, `z=+1.93`, excluded from Bet surface).
   - **July 7, 2026 Kalshi Fee Schedule:** Exact centicent/whole-cent round-up formulas (`Taker = M × 0.07 × C × P × (1−P)`, `Maker = M × 0.0175 × C × P × (1−P)`), `KXNBA*` (`M=1, T=1`), `KXMVE` combos (`M=2, T=1`).
3. **Tamper-Evident SHA-256 Ledger**
   - Append-only `data/ledger.jsonl` with chain root `data/ledger_roots.json`.
   - `scripts/settle_ledger.py` settles commitments **only** from `VERIFIED_FINAL` rows (`DEN@POR 0022600367` held as `PENDING_OFFICIAL_FINAL`).
4. **Frozen Pre-Registrations (`strategies/preregistration/S1`–`S5`)**
   - 5 strategies hashed before first executed trade; leaderboard truthfully displays `real_settled_trades: 0` with zero fabricated backtest PnL.

## Local Development & Verification

```bash
# 1. Python pipeline & integrity gates (pure stdlib Python 3.11)
python3 scripts/model.py
python3 scripts/validate_gates.py
python3 -m unittest discover -s scripts/tests -v

# 2. Frontend dev server / production build
npm install
npm run dev
npm run build
python3 scripts/verify_site.py
```

## Automation (GitHub Actions)

- `.github/workflows/ci.yml` — Unit tests, provenance/ledger/zero-secret gates, TS + Vite build, `dist/` bundle verification.
- `.github/workflows/pages.yml` — Deploys `dist/` to GitHub Pages on pushes to `main`.
- `.github/workflows/nba-refresh.yml` — Every 6h: polls ESPN finals & official NBA injury PDFs, reruns model/ledger settlement/leaderboard, commits updated `data/`.
- `.github/workflows/kalshi-demo-bot.yml` — Hourly guarded Demo/Paper trader (refuses live orders unless `KALSHI_ENABLE_DEMO_TRADING=true` and secrets exist).

## Security Note (`REV-001`)

A Kalshi demo Ed25519 private key was pasted in chat and was also committed in an earlier public Git commit. Prior session records report an authenticated demo-balance request using it. The current working tree no longer contains the private-key value, but Git history remains exposed and rotation is unverified. CI scans current files; it does not erase or certify Git history. The root paper runner now blocks order submission until both replacement Actions secrets are present and the API host is an approved demo host. Revoke/rotate the exposed key before configuring replacement secrets.
