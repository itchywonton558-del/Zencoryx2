# NBA strategy hypotheses and robustness protocol

**Status: design only — no strategy is registered, tested, profitable, or approved.** This document supplements the repository's offline pre-registration and fixed-fee paper-simulation utility with NBA-specific falsifiable model hypotheses and the additional walk-forward, uncertainty, multiple-testing, model-disagreement, minutes-redistribution, market-prior, correlation, and luck gates that the utility does not implement. It does not claim that the code is live or production-ready. No usable historical dataset, current market universe, verified fills, or authenticated demo account is present. All parameters marked `UNSET` are hard blockers, not invitations to pick convenient values after seeing results.

Reviewed official reference pages on 2026-12-16 UTC:

- NBA [official schedule](https://www.nba.com/schedule), [standings](https://www.nba.com/standings), [scores](https://www.nba.com/scores), [2026–27 injury report](https://official.nba.com/nba-injury-report-2026-27-season/).
- NBA team [traditional](https://www.nba.com/stats/teams/traditional), [advanced](https://www.nba.com/stats/teams/advanced), and [opponent](https://www.nba.com/stats/teams/opponent) statistics; [NBA Stats FAQ](https://www.nba.com/stats/help/faq). The FAQ says NBA statistics are not available for download for academic or personal use; permitted access, retention, and redistribution must be resolved before ingesting these data.
- Kalshi [API environments](https://docs.kalshi.com/getting_started/api_environments), [API keys](https://docs.kalshi.com/getting_started/api_keys), [WebSocket quick start](https://docs.kalshi.com/getting_started/quick_start_websockets), and [orderbook updates](https://docs.kalshi.com/websockets/orderbook-updates). These explain API mechanics; they are not evidence that a strategy is profitable or that a particular contract settles a particular way.

## Executive decision

There is not enough evidence to make a bet or claim an edge. The repository has no ingested schedule/statistics/injury archive, Kalshi market snapshots, historical fills, official result ledger, model output, or backtest. Do not enable automated paper orders from this design. First resolve data permissions, secure a demo-only backend and replacement key, establish exact market/settlement mappings, and preserve time-stamped pre-game data. The API key disclosed in the request must be treated as compromised and revoked; it is never included or used here.

The work is a leaderboard experiment, not a pick generator yet. A strategy may enter rankings only after its version, universe, signal, thresholds, fee/slippage treatment, outcome definition, and exact market settlement rule are frozen before its first paper order. The test is judged against the market and simple baselines on untouched future data, with uncertainty and all tried variants visible.

## Candidate hypotheses (not findings)

| ID | Falsifiable hypothesis | Unit of analysis | Baselines | What would falsify it | Source basis |
|---|---|---|---|---|---|
| H1 — injury / rotation update | At a timestamped official injury-status change, an availability-aware estimate with explicit minutes redistribution improves the probability forecast versus the contemporaneous market-only baseline, and any resulting paper orders improve net performance after costs. | One eligible event/contract per game at a fixed pre-tip observation time. | Market probability at signal time; predeclared no-injury model; simple availability-only rule. | No positive out-of-sample improvement in proper scoring/calibration, or net paper return fails to beat the market baseline after fees, spread, slippage and unmatched orders. Stale/ambiguous reports are excluded by rule, never imputed. | [NBA injury reports](https://official.nba.com/nba-injury-report-2026-27-season/) · [Kalshi API](https://docs.kalshi.com/) |
| H2 — market-anchored line | A blend of an independently produced model probability and market prior, with weight learned only from earlier walk-forward log loss, calibrates better than either fixed endpoint on later data. | One contract observation at a frozen cutoff before tip. | Market-only, model-only, equal-weight blend (descriptive benchmark only). | Blending worsens later log loss/calibration or the benefit disappears under time-split/season/regime stress. | [NBA Stats](https://www.nba.com/stats) · [Kalshi API](https://docs.kalshi.com/) |
| H3 — total as possessions × efficiency | A possession estimate multiplied by matchup-adjusted points per possession forecasts totals better than a raw average of team points scored. | Game total forecast, with source cutoff before tip. | Market total; simple historical scoring-average baseline. | No reliable improvement in holdout error and calibration, or any apparent advantage depends on a single team/season. | [NBA Stats FAQ](https://www.nba.com/stats/help/faq) · [NBA advanced stats](https://www.nba.com/stats/teams/advanced) |
| H4 — player prop combinations | For combinations of player props, a dependence-aware joint outcome estimate prices the combination more accurately than the naive product of individual probabilities, and paper fills retain positive net value after costs. | Exact set of legs on a single frozen contract or explicitly defined combination. | Naive product; market quote; independent-leg baseline. | Estimated dependence is unstable across time/role/lineup/injury subgroups, joint probabilities are poorly calibrated, or net performance does not exceed baselines. No quote is allowed when the joint support is inadequate. | [NBA Stats](https://www.nba.com/stats) · [Kalshi API](https://docs.kalshi.com/) |

H1 is the primary proposed experiment because it has an observable information timestamp (the report revision), explicit player availability and rotation channels, and a contemporaneous market comparator. It is not selected as the winner; all four hypotheses must be registered before any outcome inspection. Single-game sides/totals, individual props, same-game parlays and cross-game parlays are separate strategy families and may not be pooled into one headline result.

## Frozen pre-registration record

Before the first paper order for a strategy, create an immutable, versioned record with these fields. Every `UNSET` must be resolved and reviewed before the strategy can pass the entry gate.

| Field | Required value | Current value | Source basis |
|---|---|---|---|
| Strategy ID / version / owner | Stable identifier, code hash, and independent reviewer | UNSET | [GitHub repository](https://github.com/itchywonton558-del/Zencoryx2) |
| Hypothesis and primary outcome | One primary claim and one primary metric; secondary analyses explicitly labeled | Candidate hypotheses above; no primary registered | [NBA Stats](https://www.nba.com/stats) |
| Eligible universe | Exact season/type, games, Kalshi market tickers/series, side, and exclusions | UNSET; no verified market list | [NBA schedule](https://www.nba.com/schedule) · [Kalshi API](https://docs.kalshi.com/) |
| Signal | Source fields, transformation, direction, event time and observation cutoff | UNSET; design only | [NBA injury reports](https://official.nba.com/nba-injury-report-2026-27-season/) · [NBA Stats](https://www.nba.com/stats) |
| Thresholds and abstention rules | Numeric boundaries, freshness limits, minimum support, and fail-closed cases | UNSET; no data/power analysis | [NBA schedule](https://www.nba.com/schedule) · [NBA injury reports](https://official.nba.com/nba-injury-report-2026-27-season/) |
| Estimator definitions | Two independent model specifications, feature versions, training window and random seeds | UNSET | [NBA traditional stats](https://www.nba.com/stats/teams/traditional) · [NBA advanced stats](https://www.nba.com/stats/teams/advanced) · [NBA opponent stats](https://www.nba.com/stats/teams/opponent) |
| Market prior and blend | Snapshot convention, probability conversion, fit window, optimization objective, locked weight | UNSET | [Kalshi API environments](https://docs.kalshi.com/getting_started/api_environments) |
| Exact settlement | Archived contract text/version, resolution source, treatment of postponements/cancellations/voids/ties | UNSET; no market selected | [Kalshi API docs](https://docs.kalshi.com/) · [NBA scores](https://www.nba.com/scores) |
| Costs / execution | Kalshi fees, order type, limit-price rule, fill assumptions, spread, slippage and missed-order treatment | UNSET; no demo fills | [Kalshi API environments](https://docs.kalshi.com/getting_started/api_environments) · [Kalshi orderbook](https://docs.kalshi.com/websockets/orderbook-updates) |
| Evaluation | Chronological splits, embargo, primary metrics, uncertainty method, multiplicity correction | UNSET; protocol below is proposed, cut dates need data | [NBA Stats FAQ](https://www.nba.com/stats/help/faq) |
| Risk limits | Per-market/game/day exposure, maximum drawdown, stop conditions and demo-only guard | UNSET | [Kalshi API keys](https://docs.kalshi.com/getting_started/api_keys) |
| Hash / timestamp | Canonical serialized record, SHA-256 digest published before tip, trusted timestamp | Not implemented | [GitHub repository](https://github.com/itchywonton558-del/Zencoryx2) |

No live-trading key, production endpoint, real-money order, or automatic order placement belongs in this protocol. The first execution mode, if approved, is an isolated demo account only.

## Proposed experiment protocol

### 1. Build a point-in-time dataset

- Archive each official schedule snapshot and use official game identifiers; derive calendar date, teams, venue, local tip time, rest days, back-to-back, and 3-in-4 from the schedule, not from manually maintained labels. Travel distance stays unavailable until an arena-coordinate table with a credible source and provenance is approved.
- Store every official injury-report PDF byte-for-byte with report revision time, retrieval time, source URL, content hash, and parsed status. Diff consecutive reports by game/team/player/status/reason. Reject missing, contradictory, stale, or unparseable reports. Show both report revision and retrieval times.
- Record a time-stamped market quote/order book at each signal and pre-tip cutoff, along with ticker, side, exchange time, receive time, visible size by price, and all subsequent paper orders and fills. Kalshi documents authenticated WebSocket orderbook snapshots/deltas and sequence handling; a client must rebuild from the snapshot and detect gaps rather than treating deltas as a complete book.
- Keep one official final-result row per game: game date, home and away team, final score, each quarter score, final-status evidence, source URL, retrieval time, and correction history. The NBA scores/box-score pages are identified as manual review sources; a stable machine-readable result contract remains unestablished. Do not settle early, from a live score, or from an unverified secondary feed.
- Capture player-level game logs (minutes, points, rebounds, assists, opponent) for players who appear on an official injury report, only after approved sourcing/retention is confirmed. Match identities and game IDs explicitly; never infer that a player did not play from a missing row.

Every feature has both **source-revision time** and **retrieval time**. Features must be available by the decision cutoff. Data recorded after tip, final status, or later report revisions cannot be backfilled into a historic pre-game prediction.

### 2. Model rotation and two estimates independently

- Estimator A and estimator B must have separately documented feature sets and training code; sharing raw verified data is fine, sharing a post-hoc blended rating is not. Publish the probability/line from each, their disagreement (primary confidence display), and only then any calibrated blend.
- Represent each team's prior rotation explicitly: minutes played and shares for the top eight active players plus replacement shares. Under each reported-out/questionable scenario, specify which player minutes are released, how that allocation is assigned, and uncertainty bounds. Validate projections against past games using only information available at the chosen cutoff. Do not assume every unavailable player's minutes transfer one-for-one to a single replacement.
- Estimate totals as projected possessions × points per possession. Report pace/efficiency components and uncertainty separately. Use traditional, advanced, and opponent team-stat pages as candidate official review surfaces; re-cut inputs only after the data-access issue and snapshot provenance are resolved.
- Pin home-court advantage to the measured home-win rate on the training window, with the exact games and denominator stored. Do not freely tune a home-court coefficient. The measured rate is a descriptive estimate and still carries sampling uncertainty.
- Compute team luck as standardized outcome residuals from pre-game win probabilities: `z_team = sum(actual_win - p_pre) / sqrt(sum(p_pre * (1-p_pre)))` as a transparent diagnostic, while recognizing repeated-team/date dependence. Publish a block-bootstrap uncertainty/noise band alongside z; predeclare the exclusion band. If a strategy's apparent lift relies on a team outside that band, block publication pending a larger independent sample rather than re-labeling the residual as skill.

### 3. Compare at frozen times and include realistic costs

For each event, compare at fixed time points declared in advance: signal observation, a fixed pre-tip cutoff, and the final available pre-tip market snapshot. Do not select the best point after viewing results. A closing-market comparator must be timestamped before event start and use a consistent market-price convention.

Use proper probability scoring (log loss and Brier score), calibration/reliability diagnostics, forecast error for lines, and net realized paper P&L. Report sample count, turnover, fill rate, average quoted and filled price, fees, spread, slippage, unmatched/cancelled orders, maximum drawdown, and uncertainty. Evaluate a strategy only on actual simulated fills or a separately labeled conservative execution simulation; a signal price is not a fill. Keep market-only, model-only, simple baseline, and no-skill benchmark results side by side.

### 4. Use chronological validation and critique

1. Split by time: training, tuning/validation, and a final untouched forward holdout. When seasons are limited, use expanding-window walk-forward folds. Do not random-shuffle games. Define embargo/purge rules for overlapping games, late injury updates and repeated markets before evaluation.
2. Use nested selection: all tuning, blend weights, thresholds, feature choice and model selection happen inside past data. Lock the final model before opening the final holdout. Keep a complete trial register, including rejected variants, to expose multiple testing and winner selection.
3. Quantify uncertainty with block resampling by slate/date and sensitivity analyses by season, team, home/away, market regime, player role and injury state. Repeated appearances by the same team/player violate naive independence; show this caveat and use appropriately clustered resampling.
4. Stress test stale/missing reports, order-book gaps, delayed fills, wider spreads, worse execution, revised schedules, postponed games, changed market rules, and market/availability disagreement. Remove one season/team/market category at a time; run leave-one-team-out checks. A strategy that depends on one team or a narrow period is not general evidence.
5. Predeclare an economically meaningful minimum edge, uncertainty bound, drawdown ceiling, sample-size/power requirement, freshness limits, noise band and multiple-comparison rule. These numerical gates remain `UNSET` pending data rights, risk policy and power analysis. Do not choose them by inspecting the holdout. An inconclusive or underpowered result means “not validated,” not “profitable.”
6. Require an independent reviewer to reproduce the dataset cut, predictions, costs, scores, settlement, and ledger hash. Publish failures and null results, not just leaderboard winners.

## Market prior and uncertainty display

The market prior is an observed market probability, not unquestioned truth. Define exactly which executable side price or midpoint is used; carry uncertainty/illiquidity flags when a quote is stale or depth is absent. Estimate any model blend weight on previous out-of-sample log loss only, and freeze it before the test period. Keep Estimator A and B disagreement as the headline, the market prior next, and any blend below those. A blended mean must never hide large model disagreement.

## Parlay pricing and correlation

For two Bernoulli legs with estimated marginal probabilities `pA` and `pB`, the independence baseline is `p_naive = pA * pB`. A dependence-adjusted diagnostic can be written `p_joint = pA*pB + rho*sqrt(pA*(1-pA)*pB*(1-pB))`, where `rho` is the measured Pearson correlation of the two leg outcomes on eligible historical observations. This is only mathematically admissible when the resulting joint probability lies in `[max(0,pA+pB-1), min(pA,pB)]`; if the estimated value is outside the bounds, sample support is weak, or the context differs materially, suppress the quote and investigate rather than silently clipping it.

Estimate correlations only from paired, point-in-time-compatible outcomes and report the sample count, interval, season/role/injury context and stability. For more than two legs, same-game combinations and conditional outcomes, estimate the full joint distribution or an explicitly validated multivariate model; multiplying pairwise corrections is not a general solution. Every future quote must print naive product, dependence-adjusted joint probability, market price, correlation estimate and uncertainty together. `rho` is currently unknown; no parlay is priced in the site.

## Settlement, ledger and leaderboard

- For every market, save the exact rule text/revision before the first order. Map it to a game/result source explicitly. The official NBA final is evidence for a game score, not by itself proof of how an exchange contract resolves.
- At pre-tip registration, serialize the pick, strategy/version, source hashes, market rule, cutoff and probability; hash the canonical record and publish the digest/timestamp before tip. After official final verification and market resolution, reveal the record and check the digest. Preserve append-only order, fill, correction and settlement events. A hash does not establish that source data were correct; retain provenance too.
- Settle only after the final score is verified and the precise contract rule is satisfied. Show the settlement stamp, official final/quarter scores, contract resolution source, exchange settlement, reconciliation time, and any mismatch. Keep a failed/void/uncertain resolution unresolved for review.
- Rank only strategies that pass every gate. Present net P&L and uncertainty next to sample size, calibration, drawdown, concentration, fill rate, turnover and all-in costs. Raw win rate and streaks do not establish skill. Do not award a leaderboard result based on a team effect that fails the preregistered noise-band rule.

## Open questions and required discovery

| Blocker | Why it matters | Discovery action | Official manual-review source |
|---|---|---|---|
| Data permission and collection method | NBA Stats states its stats are not available for download for academic or personal use; this blocks an unreviewed bulk-ingest plan. | Establish a permitted feed/license/retention plan with the relevant rights holder before collecting or redistributing values. | [NBA Stats FAQ](https://www.nba.com/stats/help/faq) |
| Exact NBA market universe and rule text | Each contract may have different entities, thresholds, postponement handling and settlement source. | Inventory the actual demo-market tickers and archive full rule text/revisions. No production market or key. | [Kalshi API docs](https://docs.kalshi.com/) |
| Official final-result schema | Visible score pages are not yet an established durable feed of final and quarter scores with revisions. | Verify whether official NBA game/box-score pages expose required final status and quarter data; document exact schema and corrections. | [NBA scores](https://www.nba.com/scores) |
| Arena coordinates and travel data | City names alone do not justify distances or travel burdens. | Find an authoritative arena-coordinate source and record version, effective date, method and coordinate uncertainty. | [NBA schedule](https://www.nba.com/schedule) |
| Demo account key safety | A signing key shared in a prompt is compromised; browser-based signing is unsafe. | Revoke/delete it; only create a replacement after a secure backend and least-privilege demo scope are ready. | [Kalshi API keys](https://docs.kalshi.com/getting_started/api_keys) |
| Minimum sample and risk policy | Numeric thresholds without power analysis or a risk owner would be arbitrary. | Set policy first, simulate power using only development data, then freeze before opening the holdout. | [NBA Stats FAQ](https://www.nba.com/stats/help/faq) |

## Current verification record

- Sources above were checked on official NBA/Kalshi domains; this confirms page content was reviewable at that time only. It does **not** verify any live data values, data-use permission, model output, current Kalshi event, market settlement, fill or edge.
- Official schedule, standings, injury-report policy/current PDF links, scores, traditional/advanced/opponent stats and key Kalshi API mechanics were manually reviewed. No NBA data were ingested, no player logs or injury PDFs were archived/diffed, and no model inputs were recut.
- `rho`, home win rate, team luck z-scores, rotation shares, market blend weights, forecasts, return, slippage and all threshold/sample-size gates remain blank/unknown. No strategy has passed a gate.
- This protocol is research scaffolding. It does not place orders, connect to Vercel/Supabase/Linear/Notion/Google Docs/Sheets, or authenticate to Kalshi.
