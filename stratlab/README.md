# stratlab — Kalshi NBA market-efficiency lab

Pre-registered hypotheses, live Kalshi **demo** data captured on GitHub Actions
runners, walk-forward backtests with robustness gates, a hash-chained paper-trade
ledger, and a static dashboard. **DEMO / SIMULATED only** — no orders, no real
funds, not financial advice.

## Pages

| page | what it shows |
|---|---|
| `index.html` | KPIs, hypothesis verdicts, interactive hourly price chart |
| `results.html` | per-hypothesis statistics + the full robustness critique |
| `trades.html` | paper-trade ledger with `entry_hash` / `settle_hash` / `chain_hash` |
| `sources.html` | official endpoints and capture provenance |
| `flagged.html` | flagged limitations for manual review |

## Hypotheses (frozen, hashed)

| id | hypothesis | verdict |
|---|---|---|
| H-Z1 | favorite–longshot bias at the first hourly print (buy NO at T0 ≤ 0.15) | gated |
| H-Z2 | sharp-move (≥ $0.10) continuation on 1-minute candles | gated |
| H-Z3 | closing-line value benchmark (the efficiency null) | gated |

Each hypothesis record carries a SHA-256 over its canonical JSON (signal,
thresholds, universe, settlement rule). Editing any field changes the hash and
invalidates the pre-registration; `python3 -m stratlab_src.hypotheses` prints the
registry and `stratlab_src/ledger.py` verifies the trade chain.

## Run

```bash
python3 -m stratlab_src.run            # collect -> backtest -> report -> build
python3 -m stratlab_src.run --verify   # verify the ledger chain
python3 -m stratlab_src.validate_site  # link / source / blank-cell checks
python3 -m unittest tests.test_stratlab -v
```

The scheduled workflow `.github/workflows/stratlab.yml` runs the same loop on a
runner (the authoring sandbox cannot reach `kalshi.co`), verifies the chain,
runs the unit tests, and commits refreshed artifacts.

## Honest limitations (also on `flagged.html`)

- Demo prices and demo settlements are not official NBA truth; the demo exchange
  has been observed resolving markets before the real final.
- No authenticated demo orders: the GitHub App token cannot read or write
  repository secrets (HTTP 403), so no private key reaches the runner. Every
  trade is a paper fill at the candle quote.
- Entries use the candlestick YES bid/ask at the period close, not a live REST
  book; slippage and queue position are not modelled.
- The universe is the most recent settled `KXNBAGAME` events — a convenience
  sample, not a random sample.

## Sources

Kalshi demo REST <https://external-api.demo.kalshi.co/trade-api/v2> ·
[candlesticks](https://docs.kalshi.com/api-reference/market/get-market-candlesticks) ·
[order book](https://docs.kalshi.com/getting_started/orderbook_responses) ·
[fee schedule](https://kalshi.com/fee-schedule) ·
[Pro Canvas](https://pro.kalshi.com/canvas) ·
[NBA schedule](https://www.nba.com/schedule)
