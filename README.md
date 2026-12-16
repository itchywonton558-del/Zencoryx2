# NBA Decision Lab

Evidence-first quantitative research, NBA line origination, Kalshi simulated trading, and tamper-evident ledger dashboard.

Start at `index.html` or navigate across the seven primary surfaces:
- **Overview & Executive Summary (`index.html`)**: Core methodology, KPI ribbon, surface architecture.
- **Projection Board (`projection.html`)**: Dual independent estimators, headline disagreement, totals modeled as Possessions &times; PPP, pinned home-court advantage, rest/travel, and rotation availability column.
- **Strategy Lab & Leaderboard (`strategy.html`)**: Gated bet surface, pre-registered strategies, out-of-sample log-loss rankings, team luck z-scores, and copula-priced parlay rho engine.
- **Kalshi Live Trading Canvas (`kalshi.html`)**: Built upon Kalshi Pro Canvas; interactive timescale price movement charts (seconds, minutes, hours), order book liquidity depth ladder, sharp price jump alerts (&ge; $0.10 moves), and demo portfolio tracking.
- **Data & Methods (`data.html`)**: Standings, 3 official team stat tables, verified game results with quarter scores, timestamped injury PDF diffing, player game logs, explicit minutes redistribution, and sealed pre-tip SHA-256 ledger.
- **Connected Tools & Limitations (`connections.html`)**: Systematic audit of GitHub, Vercel, Kalshi API, Supabase, Linear, Notion, and Google Workspace with complete limitations logging.
- **Flagged & Suggestions (`review.html`)**: Decision matrix (what we have vs. what we need), clear questions & operating rules, discovery suggestions, continuous platform improvements, and credential hygiene notice.

## Architecture & Mathematical Formulations

1. **Dual Independent Estimators**:
   - *Estimator A (Four Factors Poisson Model)*: Dean Oliver's Four Factors (eFG%, TOV%, ORB%, FTR) combined with expected pace and scoring possessions.
   - *Estimator B (Schedule-Adjusted Net Rating Matrix)*: Rolling net rating differentials, altitude adjustments (Denver/Utah +1.4 pts), rest days, and haversine travel miles.
   - *Headline Disagreement*: The primary confidence signal is the spread delta $|Line_A - Line_B|$. Calibrated blend is presented underneath.

2. **Possessions &times; Points-per-Possession (PPP) Totals**:
   - `Expected Pace = (Pace_home * Pace_away) / League_Pace`
   - `Home PPP = (OffRtg_home / 100) * (DefRtg_away / League_DefRtg)`
   - `Away PPP = (OffRtg_away / 100) * (DefRtg_home / League_OffRtg)`
   - `Originated Total = Expected Pace * (Home PPP + Away PPP)`

3. **Pinned Home-Court Advantage**:
   - Measured directly from long-term NBA historical home winning rate (58.2%, equivalent to +2.85 points), eliminating free parameter overfitting.

4. **Team Luck Z-Scores**:
   - Pythagorean expected win rate: `PTS^13.91 / (PTS^13.91 + OPP_PTS^13.91)`
   - Residual z-score: `(Actual_Win_Pct - Pyth_Win_Pct) / Std_Dev`
   - Any strategy leaning on a team outside the noise band ($|z| > 2.0$) is gated.

5. **Copula-Priced Correlated Parlays**:
   - Bivariate normal copula calculates true joint probability alongside the naive product $P(A) \times P(B)$.

6. **Tamper-Evident SHA-256 Ledger**:
   - Canonical JSON pick formatting hashed before scheduled game tip-off. Post-game settlement verification stamps generated upon verified final scores.

7. **Kalshi Ed25519 Paper-Trading Simulation Engine**:
   - Ed25519 signing for Kalshi Trade API v2 (`KALSHI-ACCESS-KEY`, `KALSHI-ACCESS-TIMESTAMP`, `KALSHI-ACCESS-SIGNATURE`).
   - High-fidelity offline simulation engine executing paper orders, tracking slippage, exchange fees ($0.01/contract), cash balance, and P&L.

## Testing & Offline Validation

- Run the full data and trading pipeline:
  ```bash
  PYTHONPATH=. python3 src/run_pipeline.py
  ```
- Run the test suite:
  ```bash
  PYTHONPATH=. pytest tests/
  ```
- Validate all HTML pages, internal links, and HTTPS table row source links:
  ```bash
  python3 scripts/validate_site.py
  ```
- Check patch whitespace:
  ```bash
  git diff --check
  ```
