# Origination desk — verified NBA lines, gated picks, sealed ledger

Live site: **https://itchywonton558-del.github.io/Zencoryx2/origination/**

A paper-only NBA research desk that (1) originates its own lines from official NBA
data, (2) prices them against live Kalshi **demo** quotes, (3) refuses to bet unless
every frozen gate passes, (4) seals each eligible pick in a SHA-256 chain before
tip-off, and (5) settles only against official finals whose quarter scores sum to
the final score.

## Why this section exists

The repository already had several surfaces. Verification of them (see
`origination/review.html`, items **F-31 … F-37**) found that a number of published
values were not derived from any source:

| Defect | Where | Repair |
|---|---|---|
| Pre-registration hashes were literals (one was `sha256("")`), gate metrics asserted | `src/tamper_ledger.py` | hashes computed from the frozen spec; audit fails the build if a hash does not re-derive |
| "Sealed" picks referenced game IDs absent from the official results, with invented quarter scores | `src/tamper_ledger.py` | ledger starts empty; settlement refuses any final not in `nbaref/data/results.json` |
| Team records/ratings and a "Dec 16 slate" that did not match official pages (CLE 23-5 vs 10-16) | `src/nba_pipeline.py` | module is now a verified loader over `nbaref/data/*` |
| "Market-anchored prior" computed from the model itself (`blend*0.95+0.2`) | `src/line_originator.py` | anchor requires a real quote **and** measured log-loss on both sides, else `UNAVAILABLE` |
| Rotation availability hard-coded per team ("BOS: KP OUT…") | `src/line_originator.py` | minutes-weighted from rotation shares × official injury report |
| Home court hard-coded at 58.2% / +2.85 pts, enforced by a test | `src/nba_pipeline.py`, tests | pinned to the measured 50.92% / +1.36 pts from `nbaref/data/home_court.json` |
| Invented trades on invented tickers producing a synthetic portfolio | `src/run_pipeline.py` | rewritten; no order is created without a sealed pick and a verified final |

## Data flow

```
nbaref/data/*            official NBA pages, refreshed hourly by the nbaref job
        │                (30 team pages, 1298 schedule rows, 383 verified finals,
        │                 injury report, rotation, luck, prop correlations)
        ▼
tools/origination_refresh.py   public Kalshi demo quotes (GET /markets, /orderbook)
        │                      or --from-capture (committed Actions capture)
        ▼
origination/engine.py     E1 possessions×PPP, E2 scoring means, disagreement,
        │                 gates, sealing, settlement, leaderboard, portfolio
        ▼
tools/origination_build.py     data/origination/*.json + the static site
        │
        ▼
tools/origination_check.py     links, sources, ledger, no third-party scripts
```

## The two estimators

* **E1** possessions × points-per-possession: `poss = pace_h·pace_a / league pace`,
  `PPP_t = (ORtg_t/100)·(DRtg_opp/league DRtg)`, total `= poss·(PPP_h+PPP_a)`.
* **E2** scoring means: `PTS_h` averaged with `OPP_PTS_a` (and vice versa).

Their **disagreement in points and percentage points is the headline**; the blend is
published underneath. Win probability uses a normal margin model with σ derived from
the measured walk-forward margin MAE (11.92 pts, n = 304), not a fitted constant.

## Gates (frozen before any bet)

`market_quote` · `quote_freshness` (≤30 min) · `edge_threshold` (≥5¢ moneyline) ·
`estimator_agreement` (≤3.0 pp) · `luck_noise_band` (|z| ≤ 2.0 both teams) ·
`top_of_book_depth` (≥50 contracts) · settlement only from verified finals ·
publication needs n ≥ 30 settled, net of fees > 0, z ≥ 2.

A candidate that fails any gate is published **as blocked, with the gate named** —
never dropped, never upgraded.

## Trading

Paper only. Fills are simulated at the quoted ask plus the Kalshi taker fee
(`fee = ceil(0.07·C·P·(1−P))`). No order is sent to Kalshi: the demo key pasted in
chat is treated as compromised and this session cannot write repository secrets.
Demo account reconciliation therefore stays unverified and is listed as such.

## Commands

```bash
python tools/origination_refresh.py --from-capture   # normalise committed capture (offline)
python tools/origination_refresh.py                  # live public fetch (needs network)
python tools/origination_build.py                    # originate + render site
python tools/origination_check.py                    # links, sources, ledger
python -m pytest tests -q                            # 126 tests
```

## Sources

* Schedule / box scores — https://www.nba.com/schedule , https://www.nba.com/game/&lt;id&gt;/box-score
* Team pages — https://www.nba.com/team/&lt;id&gt;/&lt;slug&gt; , https://www.nba.com/standings
* Injury report — https://www.nba.com/players/injury-report , https://official.nba.com/nba-injury-report/
* Player box scores — https://www.nba.com/stats/players/boxscores
* Kalshi demo markets — https://external-api.demo.kalshi.co/trade-api/v2/markets
* Kalshi fees — https://docs.kalshi.com/trading/fees
* SHA-256 — https://csrc.nist.gov/publications/detail/fips/180-4/final
