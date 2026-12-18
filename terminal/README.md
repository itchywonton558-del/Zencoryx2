# NBA Decision Terminal

A standalone, GitHub Pages–compatible NBA/Kalshi DEMO research terminal. It is additive to the existing root dashboard and does not modify other sessions' pipelines.

## Surfaces

- `index.html`: overview, interactive public demo chart, order-book depth and strategy leaderboard.
- `markets.html`: topic/event/contract filters, 1m/5m/15m/1h/6h/24h windows, public REST refresh, sharp-move annotations, source links and production benchmark context.
- `projections.html`: independent estimators, disagreement headline, blend, market-anchor gate, fatigue/travel and luck band.
- `strategies.html`: frozen hypotheses, categorized leaderboard and a rho-aware parlay calculator; `strategies.json` is SHA-256 pinned in `prereg.sha256`.
- `picks.html`: gated per-slate status, no unverified recommendation; `portfolio.html`: simulated replay, categorized exposure, authenticated demo account and browser-side ledger verification.
- `injuries.html`: revision vs retrieval, SHA-256, official/local PDF links, consecutive diffs, rotation coverage and player logs.
- `data.html`: source register, official finals and quarter scores, rolling slate and freshness.
- `review.html`, `questions.html`, `suggestions.html`, `connections.html`: governance and integration limitations.

## Data and execution

- The committed `data/snapshot.json` is a GitHub snapshot, not an assertion that browser data is current. The browser polls public Kalshi DEMO REST every five seconds for the selected contract and book; failures are labeled, and no missing observation is interpolated.
- The terminal uses existing `nbaref/` official NBA archives for verified finals and `evidence/` for verified rotation/player logs. The separate `nbaref-refresh.yml` workflow owns rolling NBA refresh. The terminal records retrieval/freshness and does not overwrite official data with an in-progress snapshot.
- `engine.py --seed` builds from committed evidence without network. `engine.py --refresh` is for GitHub Actions: it fetches public demo data, rehydrates the latest committed NBA archive, and attempts to archive the latest official injury PDF under `terminal/data/injury/`.
- The replay is retrospective: 1 contract, 1c adverse assumption, Kalshi taker fees, no historical book-depth proof, and no profitability claim. A replay entry is not an actual demo order.
- An optional capped DEMO order is possible only when a rotated Ed25519 key is present as a GitHub repository secret and `--orders` is explicitly enabled. The old publicly exposed key ID is refused by fingerprint. There are no credentials in browser code or Git. See `demo_execution_policy.json` for the 1-order/1-contract cap and live gates. The GitHub workflow may attempt this safe exploratory arm on scheduled runs or a manual dispatch when enabled; public refresh remains independent. The exposed key is refused, so no order is sent unless a rotated secret is configured and all live gates pass.
- T02 publication and T03/T04 execution remain gated. No forward profitability claim is made from a replay.

## Verification

```bash
python terminal/build.py
python -m unittest discover -s tests -p 'test_terminal_*.py' -v
python -m terminal.check_site
node --check terminal/app.js
npm install --prefix /tmp/sitetest jsdom@24 --no-audit --no-fund
node terminal/render_check.mjs
```

Official references: [NBA](https://www.nba.com), [NBA injury reports](https://www.nba.com/players/injury-report), [Kalshi DEMO REST](https://external-api.demo.kalshi.co/trade-api/v2), [Kalshi API keys](https://docs.kalshi.com/getting_started/api_keys), [Kalshi fees](https://docs.kalshi.com/trading/fees), [GitHub Actions secrets](https://docs.github.com/en/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions).
