# NBA strategy hypothesis and falsification plan

**Status: research protocol; no profitability claim.** This document is a decision-ready specification for the next forward test, not an endorsement to place orders. The committed evidence currently shows zero settled fills for the live-quote shadow portfolio (`data/shadow_performance.json`) and no credentialed demo order capability in the latest desk gate bundle (`desk/data/status.json`). A simulated or historical result is not live-demo performance.

## Primary hypothesis (H1: market-anchored disagreement, forward only)

For NBA game-winner contracts, a probability forecast that combines (a) an Elo estimator with home-court advantage pinned to a measured historical home-win rate and (b) a separate possessions × points-per-possession estimator will improve held-out, fee-adjusted log loss over the executable Kalshi quote **only** when the estimators agree directionally and both beat the market baseline on prior, non-overlapping validation slates. Material estimator disagreement is a warning signal, not a confidence score. The candidate trade signal is therefore: bet only the side with positive expected value at the executable ask after the applicable fee, a pre-registered minimum edge and spread/depth limits, fresh source data, and all safety gates green.

This is an unproven hypothesis. Model sophistication, apparent backtest ROI, a single winning streak, or a favorable in-sample threshold does not establish predictive skill. Do not use the fixed-prior jump-fade or longshot hypotheses as substitutes for a calibrated probability model.

## Pre-registered test specification

| Dimension | Rule |
|---|---|
| Universe | Kalshi demo `KXNBAGAME` binary winner markets joined one-to-one to official NBA scheduled games by date and teams; exclude ambiguous joins, postponed/cancelled games, non-active contracts, and unresolved settlement. |
| Decision time | Freeze one timestamp per game at T−60 minutes. Use only information retrieved at or before that timestamp. No post-tip features or revised injury information may leak into the pick. |
| Forecasts | Save both estimator probabilities independently, their absolute disagreement, and the market executable probability (ask; include spread/depth). Blend weights are estimated only on earlier chronological folds using log loss; never tune against the evaluation slate. |
| Trade rule | Trade only if both estimators select the same side, the market-anchored estimate exceeds the executable cost plus the preregistered edge threshold, spread ≤ 6¢ and displayed touch depth ≥ 20 contracts. Size is fixed fractional-risk capped at 2% of paper bankroll and the strategy-specific cap; no martingale or loss chasing. |
| Costs | Use the currently documented Kalshi fee model and actual executable quote. Include fees, spread, and observed price slippage. If the applicable series-specific fee is not confirmed, the affected evaluation is blocked (not silently assigned a default). |
| Settlement | Use the market's exact published settlement rule and Kalshi final result; cross-check the NBA game final against an official NBA result feed. Hold discrepancies, cancellations, and unavailable final scores for review; never infer YES/NO from a third-party score. |
| Freeze and ledger | Freeze the exact signal, feature cutoff, thresholds, universe, fee assumptions and settlement rule before first bet. Hash canonical pick content before tip, retain immutable source snapshot hashes, and verify the chain after settlement. A changed definition gets a new strategy ID. |
| Evaluation | Primary metric: paired out-of-sample log-loss difference versus market executable probability, per-game (one observation per game, avoiding duplicate team contracts). Secondary: Brier score, calibration slope/intercept, net ROI after all costs, drawdown, turnover and fill rate. Report confidence intervals and all attempted variants. |
| Promotion | No public profitability claim until at least 100 resolved, genuinely forward observations across ≥30 distinct game dates, positive fee-adjusted net return, 95% block-bootstrap interval for incremental log-loss improvement excluding zero, and no single team/date contributing >20% of profit. Keep all other preregistered gates (freshness/provenance, no leakage, ledger, calibration, luck-band, and drawdown) mandatory. |

## Falsification and robustness challenges

1. Compare to market-only, Elo-only, possession/PPP-only, and a simple season-to-date home/away baseline. H1 fails if it does not beat the market-only forecast out of sample.
2. Use expanding-window walk-forward splits by game date; purge the same game and same date from train/evaluation boundaries. Never random-split rows from the same game.
3. Report all strategy variants and apply a multiple-testing correction (Holm for the declared family; also show unadjusted values). A winning threshold chosen after seeing results remains exploratory and must be assigned a new forward-only strategy ID.
4. Recompute results after excluding each team, each calendar week, the top 1% of winners, and all games with material injury-report revisions. Strong dependency on any one subset fails robustness.
5. Stress fees upward, remove the best quote (one-tick adverse fill), widen spreads, cap available depth, and delay execution by one observed capture interval. Edge that vanishes under modest execution stress is not actionable.
6. Test calibration and ROI by favorite/underdog, home/away, price band, rest/B2B, injury change, and liquidity buckets; disclose small cells and do not promote on subgroup cherry-picking.
7. Use block bootstrap by date (not independent trade bootstrap), report sample size, interval and effective number of game dates. Compare observed team residual/luck z-scores to the predeclared noise band; do not promote signals driven by an out-of-band team.
8. Run parlay / player-prop combinations only as separate strategies after enough paired settled observations to estimate correlations on training folds. Publish measured rho, sample size and naive product beside the rho-aware price. Until then, do not quote or execute a combo edge.

## Current evidence and stop conditions

- `data/shadow_trades.json` reports no fills and `data/shadow_performance.json` reports zero settled trades; therefore there is no measured strategy performance in that ledger.
- `desk/data/status.json` has blocked source/credential gates; that run's `desk/data/portfolio.json` labels itself `simulation` and states credentials are missing. Do not describe it as a Kalshi account balance or demo execution.
- Existing strategy registrations and gates are preserved in `desk/data/preregistrations/` and `desk/data/strategies.json`. This document is a research protocol, not permission to edit those frozen definitions.
- The user's pasted demo credential has been treated as compromised in prior repo records. Never restore it from history, embed it in a workflow, or trade with it. An authorized replacement key belongs only in protected environment/secrets; the current GitHub integration's secret write request returned HTTP 403 according to the existing repo audit. Until a rotated credential is securely provisioned and verified, authenticated balance/order steps must remain disabled. Public market polling and explicitly simulated trades are separate and may continue.
- The demo API's public market response does not by itself prove account authentication, order acceptance, fill, or profitable performance. Capture a request ID / response status and reconcile account fills, positions, balance, and settlement before labeling an execution a demo trade.

## Official references for manual verification

- [Kalshi API environments](https://docs.kalshi.com/getting_started/api_environments) — demo vs production endpoints.
- [Kalshi API keys and authentication](https://docs.kalshi.com/getting_started/api_keys) — credential handling and signing.
- [Kalshi create order V2](https://docs.kalshi.com/api-reference/orders/create-order-v2) — order endpoint/schema.
- [Kalshi portfolio balance](https://docs.kalshi.com/api-reference/portfolio/get-balance) — account reconciliation.
- [Kalshi market candlesticks](https://docs.kalshi.com/api-reference/market/get-market-candlesticks) — market price history.
- [Kalshi fee schedule](https://kalshi.com/fee-schedule) — verify applicable fees before each frozen test.
- [NBA schedule](https://www.nba.com/schedule), [NBA injury report](https://official.nba.com/nba-injury-report/), and [NBA statistics](https://www.nba.com/stats/) — official-source provenance requirements.
- [Kalshi Pro Canvas](https://pro.kalshi.com/canvas) — market discovery/context only, not an authoritative NBA outcome source.

## Review checklist before any decision

| Question | Evidence required | Present state |
|---|---|---|
| Is the upcoming slate current and official? | Fresh schedule payload/hash, retrieval timestamp, game-ID joins | Must pass pipeline freshness/provenance gates; runner access has previously failed. |
| Are both model probabilities reproducible? | Versioned inputs, independent outputs, pre-tip snapshot | Check the run bundle; no inference from the dashboard headline alone. |
| Does the contract match the game and settlement rule? | Kalshi ticker/rules and official NBA game ID | Require an exact join and visible source links. |
| Can the order be filled at the displayed price? | Fresh order book, depth at touch, fee and order response | Not proved by candle midpoints or simulated fills. |
| Is the portfolio performance real? | Authenticated account fills and settlements reconciled to ledger | Currently not established; simulation is explicitly separate. |
| Is the edge skill rather than luck? | Forward sample, market baseline, date-block intervals and robustness suite | No profitability assertion until promotion criteria are satisfied. |

