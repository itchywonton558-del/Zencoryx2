# Data, model, and testing plan

This is an implementation plan, not a report of collected data or observed profitability. No production feed is configured.

## Per-slate ingestion and freshness gates

1. Capture official NBA rolling schedule and stable game identifiers. Store source URL, retrieval time, source time, raw payload, checksum, parser version and timezone interpretation.
2. Re-read official team traditional, opponent, and advanced-stat pages for the same declared as-of cutoff. Reject the slate if the cutoff differs, required teams are absent, schema changes are unreviewed, or future records enter features.
3. Capture official injury reports as immutable PDFs. Retain original bytes, URL, retrieval time, report revision time, hash and parsed statuses. Diff consecutive revisions; never overwrite a prior report.
4. Capture player game logs (minutes, points, rebounds, assists, opponent, game date) for each reported player; validate identities and missing/zero/DNP semantics.
5. Ingest timestamped Kalshi market metadata, order book, trades and resolutions from the demo account only. Preserve contract wording, event/game mapping, bids, asks, depth, timestamps, fees, fills and API response metadata.
6. Mark a slate fresh only after every required source passes schema, completeness, timestamp, provenance and game-join checks. Otherwise publish a blocked state, not a partial pick.

No current scheduler, ingestion job, feed or credential-backed process exists. The GitHub Pages workflow only validates and deploys static files.

## Model hypotheses

- **Estimator A:** forecast expected possessions from a predeclared pace model; forecast each team's points per possession from official, date-aligned offense/defense inputs; compute expected team points as possessions × points per possession. Include uncertainty.
- **Estimator B:** independently generate the model line, then market-anchor it using a weight learned only from earlier chronological out-of-sample log loss. Freeze that weight for the evaluation interval.
- Publish the estimator disagreement and uncertainty as the primary confidence signal; show any blend underneath. Disagreement is not itself an edge.
- Pin home-court advantage to the observed historical home-win rate on a declared training window; do not fit it freely.
- Calculate rest, back-to-back, and 3-in-4 from the official schedule; travel needs a separately sourced/versioned arena-coordinate table.
- Model rotation availability with top-eight minutes shares and replacement shares for each absent player. Report the availability column separately.
- For parlays/player-prop combinations, estimate joint dependence and uncertainty from training data, print measured rho and naive product side-by-side, and do not publish an unsupported correlation.
- Calculate per-team luck z-scores against a declared noise model. A strategy dependent on a team outside a predeclared noise band is rejected or explicitly suppressed.

## Preregistration and test protocol

Before its first bet, each strategy must publish a frozen record containing schema/version, signal, thresholds, universe, sizing, exact settlement rule, data cutoff, evaluation dates, minimum sample, rejection criteria, and responsible code version. Hash/publish it before tip. Never tune on the holdout.

Use chronological rolling-origin tests, train/validation/untouched test periods, plus season/team/regime blocks. Compare against a market-only baseline and null/placebo strategies. Record every attempted variant and correct for multiple comparisons. Report net realized returns after fees, spreads and slippage; log loss/Brier and calibration; closing-line value; fill rate; drawdown, exposure and tail risk; sample counts; and uncertainty intervals. Test whether performance survives removing the best team, player, season, event, or market regime. A positive backtest alone does not establish skill.

No numeric threshold or minimum sample is specified here because none has been empirically justified; those must be frozen before a test, not selected after seeing results.

## Paper execution and settlement

The current app has no paper execution engine. Any future service must use server-side rotated demo credentials only, an explicit demo-host allowlist, safe key storage, rate limiting, request signing, idempotency keys, account reconciliation, spend/position caps, logging that redacts secrets, and an emergency kill switch. First test quote reads and order lifecycle in demo without relying on a browser.

For each game day, maintain one official result row per game: date, away/home teams, final score, each quarter score, official final status, source URL, retrieval timestamp and payload hash. Settle only after official final verification and exact contract settlement-rule matching. Keep corrections as new ledger events; display settlement stamp and recomputed pick hash.

## What is currently measurable

Nothing about returns, model accuracy, edge, correlation, luck bands, home-win rate, injury effects, liquidity or settlement performance. No data were retrieved; these metrics remain blank until verified data and a complete test exist.
