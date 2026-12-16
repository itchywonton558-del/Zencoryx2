# NBA Decision Lab (desk/)

An evidence-first NBA market desk: official NBA feeds, two independent estimators, pre-registered strategies, a
tamper-evident pick ledger, and paper execution against the **Kalshi demo** account — published as a static
dashboard and refreshed by GitHub Actions.

**Dashboard:** https://itchywonton558-del.github.io/Zencoryx2/desk/
**Start at:** [Review](review.html) for everything flagged · [Limits](limitations.html) for tool limitations ·
[Questions](questions.html) for what is still unknown · [Coordination](../COORDINATION.md).

> Paper research only. No production Kalshi key is used, the browser can never place an order, and a number is
> published only when the pipeline holds a source URL, a retrieval timestamp and a content hash for it.

Why this lives in `desk/`: other sessions own the repository-root dashboard (`index.html`, `app.js`, `style.css`,
`data/`). This desk is self-contained so that work is never overwritten — see the promotion request in
[`COORDINATION.md`](../COORDINATION.md).

## Live status (measured 2026-12-16 on GitHub-hosted runners)

| Surface | State | Evidence |
|---|---|---|
| Kalshi demo markets | **live** — 281 open NBA contracts, order books for the 10 most active | `data/markets.json`, `data/probe.json` |
| Price charts | **live** — 14 contracts, 596 minute points from candlesticks | `data/series.json` |
| Official injury reports | **live** — 4 PDF revisions stored with hashes, 27 parsed player rows | `data/injuries.json` |
| NBA scoreboard / schedule / box scores | **blocked** — `cdn.nba.com` 403, `stats.nba.com` timeout | `data/probe.json`, gate table |
| Publication gates | **7 / 14 pass** — bet surface locked | `data/status.json` |
| Demo orders | **blocked** — repository secrets cannot be created by this integration (403) | gate `credentials:kalshi` |

Everything above is regenerated every 40 minutes by `desk-refresh.yml` and committed, so the dashboard is a view of
stored evidence rather than a claim.

## What runs

| Layer | State | Where |
|---|---|---|
| Kalshi demo client: Ed25519 signing, fixed-point parsing, bid-only book, V2 orders | implemented, unit-tested | `engine/kalshi.py` |
| Fee model (taker 0.07 · maker 0.0175, ceil to $0.000001) | implemented, unit-tested | `engine/fees.py` |
| NBA official scoreboard, season schedule, injury-report index + PDF archive with revisions | implemented; parsers tested on a captured official payload | `engine/nba.py`, `data/snapshots/` |
| Two estimators, pinned HCA, possessions × PPP totals, top-8 minutes redistribution, rest/B2B/3-in-4, travel | implemented, unit-tested | `engine/models.py` |
| Luck z-scores, tetrachoric parlay pricing beside the naive product | implemented, unit-tested | `engine/luck.py`, `engine/parlay.py` |
| Gates, pre-registration freeze, hash-chained ledger | implemented, unit-tested | `engine/gates.py`, `engine/ledger.py`, `engine/strategies.py` |
| Walk-forward backtest: calibration, bootstrap, Benjamini–Hochberg | implemented, unit-tested | `engine/backtest.py` |
| Paper trading (demo broker + recorded-quote simulator), settlement from verified finals | implemented, unit-tested | `engine/paper.py`, `engine/settle.py` |
| Scheduled refresh, data commits, Pages publishing | workflows defined | `.github/workflows/desk-refresh.yml`, `desk-ci.yml` |

## What is blocked

1. **Demo authentication.** This session's GitHub integration cannot create Actions secrets (403 on the secrets
   API). Until an admin adds `KALSHI_API_KEY_ID` and `KALSHI_PRIVATE_KEY`, public market data, NBA feeds, models,
   gates and the site all still run — but the demo balance cannot be read and no demo order can be placed. Nothing
   is simulated in place of that; the portfolio page says so and the reconciliation gate stays blocked.
2. **Rotate the exposed key.** A demo Ed25519 private key was pasted into the request that produced this repo. It is
   not stored in any file here. Treat it as compromised: rotate it in Kalshi, then set the new value as the
   `KALSHI_PRIVATE_KEY` secret.
3. **stats.nba.com.** Team and player stat endpoints were unreachable from the authoring sandbox and their shape is
   unverified. Each run probes them and publishes the HTTP status as a gate; failure blocks the bet surface rather
   than silently degrading the model.
4. **Injury PDF text.** The index and the PDF host both answer, and the seven-column table layout has been verified
   against the 12/16/26 report, so rows parse. They stay labelled machine-extracted until a human confirms them, and
   are excluded from the bet gate.
5. **NBA CDN egress.** `cdn.nba.com` returns HTTP 403 and `stats.nba.com` times out from GitHub runners, so official
   finals, schedules, box scores and stat cuts cannot refresh there. Injury data, Kalshi data and charts are unaffected.
   `desk-probe.yml` re-measures this weekly and commits the result to `data/probe.json`.

## Run locally

```bash
cd desk
pip install -r requirements.txt
python -m engine.cli seed       # replay captured official payloads (offline)
python -m engine.cli project
python -m engine.cli build
python -m engine.cli verify
python -m http.server 8000      # http://localhost:8000/
```

Live run needs normal network access (Actions or your machine):

```bash
export KALSHI_ENV=demo
export KALSHI_API_KEY_ID=...            # repository secret in CI
export KALSHI_PRIVATE_KEY="$(cat kalshi-demo.key)"
export ENABLE_PAPER_TRADING=0           # 1 = place real demo orders
python -m engine.cli all
```

## Verification

- `python -m unittest discover -s tests` — offline tests: fees, signing, parsing, models, ledger, paper, gates, site links.
- `node --check app.js` and `node tests/render_check.mjs` — every page renders against the committed bundles.
- `python -m engine.cli verify` — recomputes the ledger hash chain.
- CI runs all three on every push (`desk-ci.yml`).

## Source policy

Every runtime feed row carries URL, HTTP status, retrieval time and SHA-256. A link on [Sources](sources.html) is
not itself evidence: a value appears only after the pipeline stored it. Unverified values are left blank and listed
on [Flagged for review](review.html).
