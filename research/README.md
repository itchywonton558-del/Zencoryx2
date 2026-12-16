# Offline strategy experiment (not a betting system)

This is a minimal research harness, **not** a live connection, a validated strategy, or a recommendation. It never connects to Kalshi or submits orders. Do not use outputs as picks. It accepts supplied data without checking that it came from an official source; a URL is not verification. No NBA statistics, outcomes, profitability, correlations, or predictive skill are claimed here.

## Hypothesis and critical tests

When two independently constructed, pre-tip estimators agree, their mean probability minus an executable YES ask and fees may identify underpriced contracts. This is only a hypothesis. Estimator independence, available liquidity, quotes, settlement and fee estimates must be verified separately; selection bias, slippage and stale quotes can erase the edge. The harness does not model partial fills, volume, spreads, actual fee schedules, exposure, dependence or player props. Passing its filters is **not** passing a validation gate.

Before publication or demo execution: freeze methodology and parameters before first bet; capture time-stamped quotes and official outcomes; verify exact market settlement rules; retain provenance and immutable pre-tip public commitments; enforce exposure and loss limits; split chronologically by game day, with a genuinely untouched out-of-sample period; measure log loss and calibration against a market baseline; measure net P&L with fees and slippage, uncertainty intervals clustered by game/day, drawdown, regime and sensitivity tests; account for multiple strategies and selection bias. Report sample size and results even when negative. Parlay correlation requires paired observations and uncertainty estimates, not assumed independence. A positive backtest alone is insufficient. Demo and actual fills require a separately secured backend, credentials, explicit risk controls, reconciliation, and verified API integration; GitHub Pages cannot protect credentials or execute a persistent service.

## Input and execution

Python 3 standard library only. Run `python3 research/experiment.py SPEC.json INPUT.csv --output report.json`. Output must not already exist. Required JSON fields (no extras): `strategy_id`, `created_at` (ISO 8601 with timezone), `universe`, `signal`, `min_edge`, `max_disagreement`, `fee_per_contract` (fixed dollar assumption), `settlement_rule`, `max_contracts_per_pick` (positive integer). The three probability-like numeric fields must be in [0,1]. The text describes the rule but is not programmatically enforced.

CSV header: `ticker,observed_at,tip_at,resolved_at,estimator_1,estimator_2,yes_ask,result,result_source`. Timestamps must include timezones, and creation <= observation < tip < resolution. Price and probabilities are decimal dollars/probabilities from 0 to 1; result is YES or NO. `result_source` must be an HTTPS URL. Each ticker can occur only once. Each qualifying simulated trade purchases the configured number of YES contracts at the supplied ask, with fixed fee per contract; there is no order book or fill check. P&L is payout minus purchase cost and assumed fees, not a real portfolio return. All values are user-supplied and unverified; use synthetic data only until a verified ingestion system exists.

The report hashes canonical JSON and chains entries to detect modifications **relative to a separately trusted hash**. It is generated after results and includes outcomes: it does not publish a hash before tip, prove when a record existed, freeze a strategy, protect against rewriting the entire chain, or verify official results. A real ledger needs externally timestamped, pre-tip commitments and independent settlement verification. `verify_ledger` is a local integrity helper, not proof of authenticity.

## Official references for manual verification

- [Kalshi API documentation](https://docs.kalshi.com/) — verify current endpoints, fees and authentication before implementation.
- [NBA statistics](https://www.nba.com/stats) and [official injury reports](https://official.nba.com/nba-injury-report/) — verify provenance and current availability before use.

These links are reference pointers, not claims that their contents were checked in this session. This session is restricted to GitHub; external NBA/Kalshi endpoints were not accessed.
