# Price jumps — research only

Decision: abstain. At 296af07, `python tools/time_edge.py` on the [demo tape](../data/demo/ticks.jsonl) found four signals, two follow-ups and just one game. Signed continuation averaged −13.5 cents. Removing the best game leaves no estimate. Neither profit nor causation is established.

Hypothesis: a fast repricing continues for five minutes. Take the first absolute move ≥10 cents between consecutive trade prints within 60 seconds per NBA game ticker in the retained window. Compare with the first print 300–360 seconds later, reversing sign for downward moves. Average within game first. Missing pairs remain unscored; inactive contracts can bias results.

## Flagged for review and suggestions

- Are moves executable? Unknown. Capture timestamped depth at entry and exit, simulate delayed fills with fees and reject stale quotes. Plot missing follow-ups alongside observed moves.
- Does the effect persist? Unknown. Freeze a prospective holdout before collecting new games, require at least 100 distinct games and positive lower 95% game-cluster bootstrap bound after costs and after dropping the best game. Do not switch direction based on this sample.
- Is there a verified catalyst? No evidence in this test. Overlay timestamped official game reports only and label temporal matches, not causes.
- GitHub only. No external connector checks. Review targets, not independently verified here: [Kalshi](https://docs.kalshi.com/getting_started/api_keys), [NBA](https://www.nba.com/games).

## Q1 forward test

The [frozen protocol](../research/time-edge/protocol.md) is separate from historical print analysis. [GitHub Actions](https://github.com/itchywonton558-del/Zencoryx2/actions/workflows/time-edge.yml) collects 49 snapshots per run. Scheduled execution depends on integration into the default branch. Download the Q1 artifact and open report.html locally to inspect quotes and simulated outcomes; quotes.json contains the underlying top-of-book observations. Artifact retention is 90 days, not permanent storage. No secret or order endpoint is used. The source link is dynamic, not an immutable copy of past quotes. Missing or invalid books cannot establish an executable price. This experiment does not determine official game results.
