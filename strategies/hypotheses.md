# Strategy Hypotheses — NBA on Kalshi (paper/simulated only)

> Status legend: `draft` → `preregistered` (file frozen + hashed before first
> bet) → `testing` → `active` | `rejected`. A strategy may not place a single
> simulated bet before its pre-registration file exists in `strategies/prereg/`
> and its hash is in the tamper-evident ledger.

All trading in this project targets the **Kalshi demo environment only**
(play money). Nothing here is financial advice.

---

## H1 — Favorite–longshot bias in NBA game markets

**Hypothesis.** On Kalshi NBA single-game winner markets, contracts priced as
longshots (YES price ≤ 0.12) settle at a lower frequency than their price
implies (the classic favorite–longshot bias). Therefore buying the NO side of
such contracts has positive expected value after the 0¢–100¢ price scale.

- **Signal:** market YES price ≤ 12¢ on a single-game NBA winner market with
  ≥ 2 hours to close and non-zero liquidity (best ask on NO ≤ 90¢).
- **Thresholds:** edge estimate = (1 − p_fair) − ask_NO ≥ 3¢ required; if the
  two estimators disagree by > 8pp, no trade (disagreement is the headline
  confidence signal, not a blend).
- **Universe:** Kalshi NBA single-game winner markets for the current season,
  demo account, regular season only.
- **Settlement rule:** the official NBA final score (cdn.nba.com box score,
  gameStatus = 3, quarter sums verified) determines the winner; the Kalshi
  market's own `result` field is used only as a cross-check. Profit per
  contract = (settlement − price paid) in cents, both legs accounted.
- **Why it might fail:** the bias may be absent on Kalshi (its traders are
  more sophisticated than racetrack bettors); fees/spread may eat 3¢ edges.
- **Kill criteria:** out-of-sample Brier score not better than the
  market-implied baseline, or ROI z-score within ±1.96 after ≥ 100 settlements.

## H2 — Rest disadvantage under-priced by the market

**Hypothesis.** Teams on a back-to-back (B2B) — and especially B2B with travel
— perform worse than the market's price implies, because the market under-
weights rest computed from the official schedule.

- **Signal:** model line from estimator E1 (Elo, home-court pinned to the
  measured home-win rate) vs market price; trade when |model − market| ≥ 5¢
  **and** the rest state (B2B / 3-in-4) is the dominant driver of the gap and
  the two estimators agree in direction (disagreement ≤ 6pp).
- **Thresholds:** ≥ 5¢ edge, minimum 10 contracts, liquidity gate (top-of-book
  depth ≥ 50 contracts).
- **Universe:** current-season regular-season NBA games with a Kalshi market.
- **Settlement rule:** official final score; market `result` cross-check.
- **Kill criteria:** same as H1; additionally, per-team luck z-scores must be
  inside the ±2.5 band — if the strategy's PnL leans on a team whose record
  sits outside the noise band, publication is refused.

## H3 — Overreaction to injury-driven price jumps (≥ $0.10)

**Hypothesis.** When a contract moves ≥ $0.10 in either direction within a
short window and the move coincides with an official injury-report status
change, the market overreacts: fading the jump (trading against it) earns
positive EV when our two estimators' fair value has not moved by the same
amount.

- **Signal:** |Δprice| ≥ 10¢ between consecutive snapshots or in the trade
  tape; an official injury-report diff (data/nba/injuries/changes_latest.json)
  shows a status change for a player on one of the two teams within the window;
  fair value (E1, E2 average reported as blend, disagreement shown) moved
  < 4¢.
- **Thresholds:** fade size ≤ 10 contracts; require top-of-book depth ≥ 30.
- **Universe:** NBA markets ≥ 30 minutes from close, regular season.
- **Settlement rule:** official final score; market `result` cross-check.
- **Kill criteria:** as H1; plus the jump-detection false-positive rate
  (jumps with no news link) must stay < 40% or the news-attribution gate fails.

## H4 — Two-estimator disagreement as the confidence signal

**Hypothesis.** PnL concentrated in trades where E1 (schedule/Elo) and
E2 (possessions × PPP) **disagree** is luck; PnLM concentrated where they
**agree** is skill. We publish disagreement as the headline confidence and
gate trade size on it.

- **Signal:** agreement (|E1 − E2| ≤ 4pp) → full size; moderate (4–8pp) →
  half size; large (> 8pp) → no trade.
- **Settlement rule:** as H1.
- **Kill criteria:** rolling out-of-sample log-loss of the agreed-signal
  subset must beat the market-implied baseline; otherwise the strategy is
  demoted to "projection only".

---

## Cross-cutting gates every strategy must pass (engine/validate.py)

1. **Pre-registration frozen** — `strategies/prereg/<id>.json` exists, its
   sha256 is recorded in the ledger before the first simulated bet.
2. **Minimum sample** — ≥ 100 settled markets before any "profitable" claim.
3. **Luck removal** — per-team z-score of results within ±2.5; strategy PnL
   must not depend on teams outside the noise band.
4. **Correlation** — parlays priced with measured rho; naive product printed
   next to the correlation-adjusted price; no parlay published without both.
5. **Market-anchored prior** — model line blended with the closing line, weight
   = measured out-of-sample log-loss ratio; blend published under the
   disagreement headline, never as the headline.
6. **Two estimators** — E1 and E2 remain independent; their disagreement is
   the headline confidence signal; a single blended rating is never headline.
7. **Home court pinned** — home-court advantage = measured home-win rate from
   the official results feed, not a free parameter.
8. **Totals** — modeled as possessions × points-per-possession, never as an
   average of team scoring averages.
9. **Rotation availability** — picks page carries a rotation-availability
   column sourced from the official injury report diff.
10. **Selective publication** — if gates fail, the strategy publishes nothing
    (silence beats a bad pick).

## Independent sources for verification

| Input | Official source |
|---|---|
| Final scores, quarter scores | https://cdn.nba.com/static/json/liveData/boxscore/boxscore_<id>.0.json |
| Schedule / rest / B2B / 3-in-4 | https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json |
| Team stats (traditional/opponent/advanced) | https://www.nba.com/stats/teams/traditional (API: stats.nba.com) |
| Injury reports (PDF, revision-stamped) | https://official.nba.com/nba-injury-report-2026-27-season/ |
| Market prices / settlement | https://external-api.demo.kalshi.co/trade-api/v2 |
