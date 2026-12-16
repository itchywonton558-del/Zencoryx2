# Shadow forward-test run log

**Last reviewed:** 2026-12-16 UTC  
**Scope:** public, unauthenticated Kalshi demo market data → simulated fills only. No signed account calls or orders are made. This is not a profitability report.

## Test contract

| Item | Frozen interpretation | Source / verification |
|---|---|---|
| Universe | NBA game winner tickers joined by `(date, away, home)` to rows in the official NBA schedule; no inferred joins. | [Kalshi demo markets](https://external-api.demo.kalshi.co/trade-api/v2/markets) · [NBA schedule](https://www.nba.com/schedule) · each generated map row stores its `nba_source_url` in [`data/kalshi_series_map.json`](../data/kalshi_series_map.json). |
| Capture eligibility | Require exactly one quote row per mapped ticker, and successful market **and** order-book responses for every row. A missing, duplicate, unexpected, failed, or malformed row aborts before quote history, simulated ledger, settlement, or performance output changes. | Implementation: [`quote_capture_problems`](../src/shadow_trader.py) and regression tests: [`test_shadow_workflow.py`](../tests/test_shadow_workflow.py). API endpoints are the public [Kalshi demo Trade API](https://external-api.demo.kalshi.co/trade-api/v2); no credentials are used. |
| Trade mode | SK1–SK4 signal/fill evaluation is simulated against public quotes; this workflow sends no orders and cannot establish demo-account fills. | [Shadow workflow](../.github/workflows/shadow-trading.yml) · [Kalshi API environments](https://docs.kalshi.com/getting_started/api_environments). |
| Promotion | No claim until the registered sample, out-of-sample, fee, calibration, luck, and robustness criteria pass. A run with no resolved fills is not performance evidence. | [Strategy hypothesis and falsification plan](../research/strategy-hypothesis-and-test-plan.md) · [Kalshi fee schedule](https://kalshi.com/fee-schedule). |

## Recorded runs

| UTC time | GitHub run | Outcome | What is established | What is not established |
|---|---|---|---|---|
| 2026-12-16 16:00:48 | [49840233243](https://github.com/itchywonton558-del/Zencoryx2/actions/runs/49840233243) on branch `arena/e50888ae-zencoryx2`, commit `70f2f88` | **Failed closed** in `Map + quote + simulated trade + settle + report`; process exit 2. Ledger verification, tests, and data commit were skipped. | The failure happened in the new complete-quote-capture gate: in this code, exit 2 is returned only when quote capture has one or more completeness/response/schema problems. Because the workflow stopped before its commit step, this run published no partial quote/trade/performance state. The checked-in prior report at 2026-12-16T15:51:09Z still states 0 open trades, 0 settled trades, and $0 reported P&L. | The exact ticker/endpoint causing this first gate failure was **not verified** from its run log: `gh run view --log-failed` returned EOF from GitHub's Actions log-results host in this sandbox. No simulated fills, demo-account orders, or profitability were established by this failed run. |
| 2026-12-16 16:02:53 | [49840713029](https://github.com/itchywonton558-del/Zencoryx2/actions/runs/49840713029) on branch `arena/e50888ae-zencoryx2`, commit `1382bd0` | **Failed closed** with 24 quote-capture issues. Ledger verification, tests, and data commit were skipped. | GitHub check annotations exposed repeated `HTTPError: HTTP Error 429: Too Many Requests` from the public [Kalshi demo markets API](https://external-api.demo.kalshi.co/trade-api/v2/markets) and order-book requests; examples included the Dec 18 SAC–NOP and PHX–MIL contracts. This is evidence the client’s burst of sequential calls was rate-limited. The failure occurred before any shadow state write. | The `gh run watch` view exposed a subset of ticker annotations; the other individual errors were not independently examined. This run did not establish performance or account execution. A conservative 4-requests/second/client pacer plus bounded exponential retry respecting `Retry-After` is now added to the public client, with offline tests. |

## Operational safety note

Push/rebase activity also created [paper-trade run 49840711779](https://github.com/itchywonton558-del/Zencoryx2/actions/runs/49840711779), whose workflow can make authenticated demo orders if protected credentials exist. It was pending and was **canceled before its first step ran**; GitHub reports conclusion `cancelled`. This session did not provide or use any account credential and placed no authenticated order. The separate [Kalshi sync run 49840711524](https://github.com/itchywonton558-del/Zencoryx2/actions/runs/49840711524) completed successfully at 16:04:32 UTC. Its workflow is a read/sync pipeline (market snapshots and portfolio GETs; no order-creation call), but the run summary does not reveal whether protected credentials were available for its authenticated reads. No authenticated account execution is claimed.

## Current conclusion

There is **no demonstrated profitable strategy** in this shadow ledger. The previously committed performance snapshot has zero open and zero settled trades. Both dispatched shadow runs failed the full-universe quote/book gate, so they correctly did not add a partial sample. No strategy is promoted or recommended for betting. The configured tests are research candidates, not a validated leaderboard winner. The 16:02 UTC run identifies public-API rate limiting as a cause; the paced/retry-enabled rerun is still needed to test whether complete coverage can be achieved.

The runs observed a GitHub Actions Node.js 20 deprecation warning for `actions/checkout@v4` and `actions/setup-python@v5`; it was a warning, not the failure cause. The repository-level workflow validator and site checks pass locally; see the linked GitHub Actions runs for branch CI.

## Follow-up / manual review

1. Review the GitHub error annotations on the next dispatched run for the ticker-level capture problem; repair a bad mapping only if the official schedule and Kalshi market details confirm the exact relationship.
2. If a complete snapshot is obtained, keep running the frozen shadow test through settlement. Do not count candle marks or simulated fills as authenticated demo fills.
3. Keep account authentication and order placement disabled until the previously disclosed demo key has been rotated and a replacement is provided through an authorized protected secret store. This session did not retrieve, restore, or use that key.
4. Evaluate strategy skill only on preregistered, genuinely forward observations with fee-adjusted execution and the held-out robustness criteria; report no-result states honestly.

Official review links: [Kalshi demo REST API](https://external-api.demo.kalshi.co/trade-api/v2) · [Kalshi API keys and authentication](https://docs.kalshi.com/getting_started/api_keys) · [Kalshi demo/production environments](https://docs.kalshi.com/getting_started/api_environments) · [NBA official schedule](https://www.nba.com/schedule) · [NBA official injury report](https://official.nba.com/nba-injury-report/).
