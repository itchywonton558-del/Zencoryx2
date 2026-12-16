# NBA strategy research protocol

**Status:** proposed; no data have been ingested and no empirical result is claimed. This document defines experiments, not picks.

## Objective

Test whether pre-registered NBA event-market signals improve decision quality after uncertainty, execution costs, and selection effects. A strategy earns no promotion based only on in-sample return or a profitable streak. Projection output is published separately from any order-enabled surface.

## Candidate hypotheses

1. **Possession / efficiency game totals.** Model total scoring from estimated possessions multiplied by points per possession rather than averaging team scoring averages. Fit each part using only information available at prediction time. Test against a simple historical baseline and the contemporaneous market line.
2. **Availability and minutes redistribution.** An injury's impact may be better represented by position/role-specific minutes and production redistribution than a binary out flag. Estimate baseline top-eight minutes shares, then conditional replacement shares when a player is unavailable. Archive the official report revision and the time it was retrieved; never backfill a late report into an earlier decision.
3. **Market-anchored prior.** Blend model and closing line only when a strictly out-of-sample, chronological evaluation demonstrates incremental proper-score improvement. Report each estimator separately and put disagreement first; display any blend below the disagreement.
4. **Rest and travel.** Derive rest, back-to-back, and three-games-in-four from the official schedule. Compute travel only from a source-backed arena-coordinate table with provenance. Test incremental predictive value and stability; do not assume a directional effect.
5. **Parlay dependence.** Estimate dependence from held-out joint outcomes. Show a dependence-adjusted joint estimate beside the naive product of marginal probabilities. Report uncertainty and sample size. Do not publish a price when the dependence estimate is unsupported.
6. **Player-prop combinations.** Define the exact legs and settlement semantics before evaluation. Capture per-player game logs (minutes, points, rebounds, assists, opponent) for players appearing in archived official injury reports; do not infer props from incomplete logs.

Every item above is an unverified hypothesis. Empirical coefficients, correlations (rho), home-court value, luck z-scores, thresholds, expected returns, and sample sizes remain **blank** until measured from an auditable dataset.

## Independent estimators and disagreement

Maintain two materially independent estimators with separately versioned features, training data, and evaluation. The headline confidence signal is their disagreement, alongside each estimator's own uncertainty and data coverage. Do not market a single blended rating as the primary signal. The blend is secondary and must use weights determined from held-out, out-of-sample log-loss (or another pre-registered proper score) only.

Pin home-court advantage to an explicitly defined measured home-win rate computed from a declared training-only sample. Do not fit it freely on the evaluation period. Record exclusions, season span, and uncertainty. A measured value is not available yet.

## Pre-registration file (required before the first simulated bet)

Store an immutable, versioned record containing:

- strategy ID, version, authoring timestamp, code revision, and data snapshot identifiers;
- hypothesis and signal formula; decision-time cut-off and all thresholds;
- eligible event/market universe and excluded markets;
- model input definitions, feature transformations, missing-data rules, and two estimator versions;
- exact contract terms, settlement rule, source of resolution, void/tie/postponement handling;
- entry, sizing, cancellation, stop/exit and execution assumptions, including fees/spread;
- primary metric, baselines, chronological train/validation/test periods, and stopping rule;
- planned robustness, multiplicity, subgroup and calibration tests.

Any post-registration modification creates a new strategy version; retain and report failed trials.

## Validation gates

A candidate remains **gated** until each applicable gate is evidenced in the experiment log:

1. **Data provenance and freshness:** official schedule, standings, team traditional/opponent/advanced stats, injury reports, game logs, market quotes, and settlement sources are timestamped and versioned. Reject stale, malformed, or mismatched snapshots.
2. **Leakage-safe evaluation:** chronological walk-forward splits; features are frozen to decision-time availability; never use closing prices or injury revisions that arrived after a pick.
3. **Benchmark value:** compare against a predeclared naive baseline and market close. Report proper scoring rules, calibration, confidence intervals, sample counts, and coverage.
4. **Multiple testing / luck:** retain the full experiment registry, account for tried variants, report team-level luck z-scores with uncertainty, and do not publish a strategy that relies on a team effect outside its pre-defined noise band. The band is a pre-registration choice, not selected after observing outcomes.
5. **Stability:** show performance by season, team, market type, odds/price bucket, injury regime, and slate segment; identify small or missing strata rather than overstate them.
6. **Execution realism:** use demo-account orders only after isolated integration tests; account for fees, spread, available depth, partial fills, cancellations, latency, and settlement treatment. Reconcile order IDs, fill IDs, and account history.
7. **Paper observation:** run forward in time against actual demo quotes and fills with picks sealed before event start; do not call the result live profitability.
8. **Promotion review:** independent human review of preregistration, reproducibility, data lineage, leakage checks, and final settlement reconciliation. This repo does not auto-promote strategies.

No numeric threshold is set here for profitability, minimum sample size, acceptable drawdown, confidence interval, or required paper duration. Those must be determined and frozen before the relevant evaluation, with rationale and source evidence; the current repo cannot calculate them.

## Tamper-evident pick and settlement process

Canonicalize each pre-tip pick payload (strategy version, contract ID and terms, side, quoted price, decision time, data snapshot hashes, and exact settlement rule). Hash the canonical bytes and publish the digest with a trusted timestamp before tip. After settlement, reveal the payload, recompute the digest, and attach the official result and settlement timestamp. Keep immutable append-only records and independently verify every digest. A hash is evidence of integrity, not proof that a strategy is sound or that the initial timestamp was genuine.

## Reporting policy

- Show no pick without all required source, freshness, registration, validation, and settlement fields.
- Display estimator disagreement as headline; expose each model and uncertainty; any market-anchored blend is secondary.
- Leave unavailable data and unmeasured statistics blank; mark them unverified and link their official source.
- Show naive and dependence-adjusted parlay estimates side by side only when dependence evidence passes validation.
- Report rotation availability as its own field, not buried in a single rating.
- Publish an explicit limitations and review queue; never infer a catalyst from a price move.

## Official reference links

| Research input | Official reference | Current project state |
|---|---|---|
| NBA schedule and game universe | [NBA schedule](https://www.nba.com/schedule) | Not ingested |
| Standings | [NBA standings](https://www.nba.com/standings) | Not ingested |
| Team traditional statistics | [NBA team traditional stats](https://www.nba.com/stats/teams/traditional) | Not ingested |
| Team opponent statistics | [NBA team opponent stats](https://www.nba.com/stats/teams/opponent) | Not ingested |
| Team advanced statistics | [NBA team advanced stats](https://www.nba.com/stats/teams/advanced) | Not ingested |
| Player box score logs | [NBA player box scores](https://www.nba.com/stats/players/boxscores) | Not ingested |
| Injury report archive | [NBA official injury report](https://official.nba.com/nba-injury-report/) | No snapshots stored |
| Event contract interface | [Kalshi API overview](https://docs.kalshi.com/api-reference/overview) | No API call made |
| GitHub Pages hosting | [GitHub Pages documentation](https://docs.github.com/en/pages) | Workflow added; deployment pending |

Links are source references for future collection. This work did not fetch or validate the live content behind those links.
