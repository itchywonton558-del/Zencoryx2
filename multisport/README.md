# Multi-sport time-price lab (`multisport/`)

Live site: **https://itchywonton558-del.github.io/Zencoryx2/multisport/**

Studies the **relationship between time and price** for Kalshi contracts across
NBA, NFL, NCAA football (men's), and NCAA basketball (men's and women's),
screens **player props that cleared the line in 9 of the last 10 games** from
official game logs, and tests pre-registered hypotheses with **automated paper
trading on the Kalshi demo account**. Only a few strong picks should survive
each day — the full ranked screen is published so the shortlist is auditable.

## Honest scope (read first)

| Sport | Kalshi series | Status |
|---|---|---|
| NBA | KXNBAGAME, KXNBATOTAL, KXNBASPREAD, KXNBAPTS | **VERIFIED** (live demo quotes in `data/origination/board.json`) |
| NFL | KXNFLGAME / TOTAL / SPREAD | **UNVERIFIED** — absent from committed open-market snapshots |
| NCAAF men's | KXNCAAF | **UNVERIFIED** — only coach/futures series in snapshots |
| NCAAF women's | — | **NOT A VARSITY SPORT** (flagged, never silently dropped) |
| NCAAB men's | KXNCAAB | **UNVERIFIED** |
| NCAAW women's | KXNCAAW | **UNVERIFIED** |

The framework is sport-agnostic: when a live fetch confirms a series, it flows
through the same time-price, props, and paper-trading pipeline. Until then,
nothing is traded there. See [Flagged for review](review.html).

## What runs

| Layer | Where |
|---|---|
| Verified series registry | `engine/series_registry.py` |
| Kalshi demo client (Ed25519, public + signed) | `engine/kalshi_client.py` |
| Time-price analysis (volatility/price by time-to-close, sharp moves, liquidity, autocorr) | `engine/time_price.py` |
| Props 9/10 screener + rho-aware parlay pricing | `engine/props.py` |
| Hypotheses (frozen SHA-256) + robustness critique (BH, luck band) | `engine/hypothesis.py` |
| Paper fills + hash-chained ledger + official-only settlement | `engine/paper.py` |
| Dashboard builder (committed snapshots → `data/dashboard.json`) | `engine/build.py` |

## Commands

```bash
cd multisport
python3 -m unittest discover -s tests -v   # 26 offline tests
python3 engine/series_probe.py --dry-run   # public series probe, prints only
python3 engine/build.py                    # rebuild data/dashboard.json
python3 -m http.server 8000                # http://localhost:8000/
```

## Workflows

- `.github/workflows/kalshi-auth-check.yml` — **read-only** auth check with
  `KALSHI_KEY_ID` / `KALSHI_PRIVATE_KEY` secrets. Reports only whether
  authentication succeeded. Places no orders. Never prints secrets.
- `.github/workflows/multisport.yml` — scheduled rebuild + tests + commit.
  The `refresh` job first runs `engine/series_probe.py` (public, unauthenticated
  `GET /markets?series_ticker=<t>&status=open`, control = `KXNBAGAME`) and
  commits `data/series_probe.json`. A probe verdict is a statement about one
  HTTP response — `EXISTS_NO_OPEN` (200, zero markets) and `NOT_FOUND` (404)
  are recorded as such and never count as verification.

## Sources

- Kalshi API: https://docs.kalshi.com/api-reference/market/get-markets
- Demo base: https://external-api.demo.kalshi.co/trade-api/v2
- API keys: https://docs.kalshi.com/getting_started/api_keys
- Fee schedule: https://kalshi.com/docs/kalshi-fee-schedule.pdf
- Official game logs: `nbaref/data/player_logs.csv` (NBA.com box scores)
- Correlations: `nbaref/data/prop_correlations.json`
