# Offline strategy validation toolkit

This is a local, offline **research and paper-simulation** utility. It makes no network calls, does not contact Kalshi, and cannot submit, cancel, or reconcile orders. Do not treat its output as a recommendation or proof of a profitable strategy.

## Data contract and gates

The CLI consumes a frozen JSON pre-registration and a caller-supplied CSV of already-settled observations. It fails closed on missing fields, unknown strategy/ticker, invalid probabilities/prices, duplicate event-ticker-strategy tuples, non-UTC timestamps, settlement before decision, or decision timestamps before the declared experiment start. The registration includes the strategy ID, signal, thresholds, universe, decision-time definition, exact settlement-rule text, registration time, fixed holdout start, and max paper quantity. It is created with exclusive file creation and a canonical SHA-256 digest. Any later edit invalidates the digest.

Required CSV columns:

```text
event_id,contract_ticker,strategy_id,decided_at_utc,market_quote_at_utc,market_source_retrieved_at_utc,market_source_url,settled_at_utc,outcome_verified_at_utc,outcome_source_url,market_yes_ask_cents,model_yes_probability,outcome
```

Times must be ISO-8601 with UTC timezone (`Z` accepted). Quote timestamp and retrieval timestamp must be no later than the decision; their age must fit the frozen `max_quote_age_seconds`. The source URL must be HTTPS on `kalshi.com` or `kalshi.co`. Outcome verification time must be at or after settlement, and its source URL must be HTTPS on `nba.com`. These are hostname/format gates only: they do not fetch the URL, verify its path/content/official status, or prove the source was trustworthy at that time. Prices must be whole cents in [1, 99], probabilities in [0, 1], and outcome exactly `yes` or `no`. CSV strings are parsed, but values are not independently sourced or verified by this tool. Rows are expected to represent a single contract/outcome mapping and an already-verified final resolution.

## Example commands

Create a registration once; preserve the output and publish its digest before any real decision time through an independently timestamped, public GitHub artifact/release if appropriate:

```sh
python3 research/strategy_engine.py freeze --spec preregistration.json --output frozen/strategy.json
python3 research/strategy_engine.py verify-freeze --file frozen/strategy.json
python3 research/strategy_engine.py evaluate --frozen frozen/strategy.json --csv settled_observations.csv --fee-cents-per-contract 0 --output report.json
```

`fee-cents-per-contract` is deliberately mandatory. Zero is an explicit test assumption, **not** a claim about actual fees. Evaluation compares Brier score and log-loss for the frozen model probabilities with the recorded YES ask treated as a raw as-quoted baseline (not a fair probability). The simplified paper simulator buys the registered fixed quantity of YES contracts when model probability minus recorded YES ask reaches the frozen threshold. It assumes every order fills fully at the ask and charges the supplied fixed fee. It does not model variable exchange fees, bid/ask crossing, queue position, partial fills, liquidity, order limits, market impact, portfolio exposure, or correlated combinations. The as-quoted baseline can be biased and should not be mistaken for market calibration.

No rows, player props, parlays, prediction probabilities, NBA schedules, injury reports, market prices, outcomes, or actual performance data are bundled. Tests use explicitly synthetic fixtures only to exercise code paths; they are not NBA evidence or strategy results. No performance conclusion is permitted unless the source, retrieval time, settlement rule, sample size, pre-registration timing, and all costs/fill assumptions have been independently established.

## Tamper-evident local ledger

Append canonical, hash-chained JSON records and verify them:

```sh
python3 research/strategy_engine.py ledger-append --ledger ledger.jsonl --type published_pick_hash --recorded-at-utc 2026-12-16T00:00:00Z --payload pick-hash.json
python3 research/strategy_engine.py ledger-verify --ledger ledger.jsonl
```

A local chain detects accidental or unsophisticated edits, but is not immutable: a person who can rewrite the file can recompute all hashes. To substantiate “published before tip,” publish each digest to a separately timestamped immutable public record before the decision cutoff. For production, use independent storage/access controls and verify the timestamp externally. A settlement record still requires an independently verified official final and precise contract terms. Hashing cannot authenticate NBA facts, Kalshi resolutions, or source provenance.

## Current gates and blocked work

- Live schedule/standings/team-stat and official injury-report ingestion, report archival/diffs, per-game official final/quarter-score store, player game logs, and source-freshness gates: not implemented here.
- Projection estimators, calibration and walk-forward benchmark design: not implemented; no actual NBA lines or picks are generated.
- Kalshi market discovery/order book/WebSocket, authenticated demo account, order execution/fills, actual fees and settlements: not implemented; no key is read and no trade is placed.
- CI is offline and uses synthetic fixtures. CI passing demonstrates these checks only, not real-world data validity, strategy skill, or deployment status.

Manual source review remains required against the official NBA and Kalshi documentation linked from the main dashboard. User-supplied key material was exposed in the request and must be revoked. Do not add a replacement key to this repository or browser code. This toolkit was deliberately scoped to avoid credentials and non-GitHub connections.
