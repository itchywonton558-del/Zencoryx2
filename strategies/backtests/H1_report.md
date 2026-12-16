# H1 Backtest Report — Favorite-longshot bias (KXNBAGAME)

- **Run date:** 2026-12-16 (UTC) · **Tool:** `tools/backtest_h1.py` ·
  **Output:** `data/backtest_h1.json`
- **Data:** 12,865 settled NBA markets fetched from the Kalshi demo API
  (`GET /trade-api/v2/markets?series_ticker=KXNBAGAME&status=settled`, plus
  KXNBASPREAD/KXNBATOTAL and settled-event details), of which **2,654**
  single-game winner markets carry an explicit `result` of yes/no.
  Provenance: `data/kalshi/settled_series_*.json` (source URL, HTTP status,
  retrieved_at, response sha256 per file).
- **Settlement authority:** Kalshi `market.result`; official NBA finals are
  cross-checked separately by `tools/nba_sync.py` (results feed).

## Results (entry = last recorded price, i.e. close-price approximation)

| Threshold (YES ≤) | n | Bias gap (¢) | Gross ROI (¢/ct) | **Net ROI after fees (¢/ct)** | z (net, vs fee-incl. break-even) | Claim |
|---|---|---|---|---|---|---|
| 0.10 | 242 | 1.48 | 1.48 | 1.19 | 0.93 | no edge / within noise |
| **0.12 (H1 preregistered)** | 277 | 2.38 | 2.38 | 2.03 | **1.56** | **no edge / within noise — kill criterion NOT cleared** |
| 0.15 (discovery cell) | 344 | 4.07 | 4.07 | 3.62 | **2.71** | in-sample beyond noise → forward test H1b only |

Bootstrap 95% CI of net ROI (2,000 resamples, seed 20261216):
0.10 → [−1.0, +3.5]¢ · 0.12 → [+0.3, +4.3]¢ · 0.15 → [+2.1, +5.8]¢.

## Fees

Net columns use the verified Kalshi taker-fee formula from `src/market.py`
(fee schedule dated 2026-07-07): `fee = ceil-centi-cent(0.07 · C · P · (1−P))`
≈ 0.9¢ per contract at P = 0.15/0.85. Slippage is **not** modeled (limit-fill
at close assumed).

## Robustness critique (mandatory gates)

1. **Sample size:** all three cells clear n ≥ 100 (claim-capable).
2. **Luck:** H1's own threshold (0.12) does **not** reach |z| ≥ 1.96 net of
   fees → H1 as preregistered is reported as *no edge*, not as profitable.
3. **Multiplicity:** three thresholds were pre-specified; the 0.15 cell passes
   in-sample but was selected after seeing results — it is registered as
   **H1b forward-only** (`strategies/prereg/H1b_fav_longshot_015_forward.json`)
   and can only be validated by forward paper trading (≥100 settled picks).
4. **Liquidity split (0.12 cell):** low-volume quartile net ROI +0.46¢ vs
   high-volume quartile +3.09¢ — the edge does **not** come from illiquid
   games; at 0.10 the low-volume quartile is negative (−0.87¢).
5. **Entry realism:** close-price approximation; real fills need tick data.
   The demo market-tape route is unverified (`data/kalshi/tape_probe.json`
   shows `/markets/{t}/trades`, `/trades`, `/trade-history` all 404 on demo).
6. **Baseline:** market-implied Brier recorded per cell
   (`market_brier_in_sample`); the kill criterion requires forward OOS Brier
   to beat the market baseline — not evaluated in-sample.
7. **Fees/spread:** taker fees included; bid-ask spread at entry not modeled.

## Sources (manual review)

- Kalshi demo API: https://external-api.demo.kalshi.co/trade-api/v2
- Kalshi fee schedule (as implemented/verified on main): https://kalshi.com/fee-schedule
- Pre-registration: `strategies/prereg/H1_fav_longshot.json` (hash in REGISTER.json)
- Hypothesis: `strategies/hypotheses.md`
