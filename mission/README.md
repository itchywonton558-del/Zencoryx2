# Mission — canonical live NBA × Kalshi dashboard & strategy lab

One self-contained surface (`mission/`) that aggregates the repository's
already-verified committed snapshots into a single live dashboard, with a
scheduled GitHub Actions pipeline that fetches fresh Kalshi demo data,
evaluates pre-registered strategies, records fee-inclusive paper fills in a
tamper-evident ledger, and — only when explicitly enabled with repository
secrets — places **one capped signed demo order per run**.

It does not replace the sibling sub-sites (`desk/`, `lab/`, `evidence/`,
`zencoryx/`, `canvas/`, root pages); it links to them and reuses their
committed data read-only. Live URL after merge to `main`:
https://itchywonton558-del.github.io/Zencoryx2/mission/

## Hypothesis (pre-registered, frozen before first bet)

File: `strategies/preregistration.json` (SHA-256 published in
`data/dashboard.json` on every build; editing it after trades exist fails
verification). Five strategies:

| ID | Hypothesis | Status |
|---|---|---|
| M1_JUMP_FADE | Fading ≥$0.10 moves within 15 min mean-reverts in thin demo books | Paper-testing |
| M2_DEPTH_IMBALANCE | Displayed bid/ask size imbalance ≥0.35 predicts direction | Paper-testing |
| M3_MODEL_VS_MARKET | Two-estimator blend beats market mid by ≥5c after fees (luck-band + rotation gated) | Paper-testing |
| M4_TOTAL_POSSPPP | Possessions×PPP total beats mapped KXNBATOTAL strike | **Blocked** — strikes unmapped |
| M5_PARLAY_RHO | Naive parlay products misprice correlated legs | **Blocked** — rho unmeasured (<30 pairs) |

**Validation gates (all must pass on settled trades):** n ≥ 10, net PnL
after taker fees > 0, |z| ≥ 2. M1–M5 are tested simultaneously, so the
multiple-testing false-positive risk is disclosed on the dashboard. The
bet surface stays **LOCKED** until at least one strategy passes; refusals
print their reasons. That is the luck-removal mechanism: a strategy that
cannot beat the gates is not published, however good its story sounds.

Robustness critique hooks built in: per-strategy z-score and drawdown
inputs, fee-inclusive fills (`ceil(M·0.07·C·P·(1−P))`, official schedule
https://kalshi.com/docs/kalshi-fee-schedule.pdf), stable signal identity and
one-open-position-per-strategy/ticker enforcement, settlement only on
explicit exchange result cross-checked against verified NBA finals (quarters
re-summed), luck
noise-band exclusion per team, and a hash-chained ledger (buy hashes are
committed before tip; tampering breaks `--verify-ledger`).

## Model rules implemented (from the requirements list)

- **Two independent estimators**, disagreement as the headline, blend
  underneath: A = possessions × PPP ratings; B = empirical-Bayes-shrunk
  traditional/opponent ratings (`data/site_bundle.json`).
- **HCA pinned** to the measured home-win rate (194–186 = 51.05% ⇒
  0.343 pts at the stated 13.0-pt SD assumption, flagged as an assumption).
- **Luck z-score** per team (Pythagorean expectation); teams outside
  |z| ≥ 1.65 are strategy-ineligible (PHI was outside on the Dec 16 cut).
- **Rest / back-to-back / 3-in-4 recomputed** from the official schedule
  dates; **travel miles** from the sourced arena-coordinate table
  (haversine). Recomputed values are cross-checked against the bundle.
- **Minutes redistribution**: top-8 baseline shares, vacated minutes
  reallocated under a per-player cap, replacement tiers shown; totals
  asserted to sum to 240.
- **Market-anchored prior**: shown as `BLOCKED_NO_CLOSING_LINE` until a
  closing line + out-of-sample log-loss weight exists (≥30 settled).
- **Parlay pricing**: naive product printed next to rho; rho = UNVERIFIED
  until ≥30 settled correlated pairs are measured.
- **Rotation availability** is its own projection-table column; the
  injury banner shows **revision time (ET) + retrieval time (UTC)** and
  the latest consecutive-report diff.
- **Official results feed**: one row per game (date, teams, final,
  quarters), settled only when FINAL + verified + quarters sum to final;
  settlement stamp + truth source stay visible per trade. A row whose
  source host is not nba.com is flagged, never silently trusted.

## Run locally (offline, stdlib only)

```bash
python3 mission/pipeline/build.py            # refresh dashboard.json + paper ledger (idempotent)
python3 mission/pipeline/build.py --check    # build in memory, write nothing
python3 mission/pipeline/build.py --verify-ledger
python3 -m unittest discover -s mission/tests -v
python3 -m http.server 8000 --bind 0.0.0.0   # then open /mission/ (see preview)
```

## Scheduled live pipeline (GitHub Actions)

`mission-refresh.yml` (every 30 min + manual dispatch):

1. `kalshi_live.py` fetches public KXNBAGAME markets + 1-minute
   candlesticks from `https://external-api.demo.kalshi.co/trade-api/v2`
   (official docs: https://docs.kalshi.com) into `data/live_snapshot.json`.
   Unreachable hosts are recorded as `http_status: 0` and the builder
   falls back to the last committed snapshot — freshness gates then show
   STALE instead of pretending to be live.
2. `build.py` merges the live snapshot, evaluates M1–M3 signals, appends
   paper fills, settles resolved markets, rebuilds `dashboard.json`.
3. **Signed demo orders (opt-in):** dispatch the workflow with
   `enable_demo_trades = true` **and** repo secrets
   `KALSHI_DEMO_KEY_ID` / `KALSHI_DEMO_PRIVATE_KEY` present **and**
   `ALLOW_DEMO_TRADES=1` in the job env. Even then: at most **one** order,
   ≤10 contracts, M3 YES-side only, net edge ≥7c. Attempts (including
   refusals with reasons) are written to the ledger with mode
   `kalshi-demo-signed` and are **never pooled** with paper PnL.

> ⚠️ **Key hygiene:** a demo Ed25519 key was pasted in chat in an earlier
> session and briefly reached this public repo's history. Treat that key
> as compromised: **rotate it** in the Kalshi demo dashboard, then store
> the *new* key only as a GitHub Actions secret (or Vercel env var).
> This codebase never commits key material and CI scans for it.

## Connected-tool limitations (manual review)

Full table on the dashboard's Limitations section. Short version:
GitHub Actions is the only live runner used here (GitHub-only session
constraint); Vercel is connected and a `zencoryx2-demo-relay` project
exists for this repo (root `vercel/`, server-side env vars set), but its
latest production deployment predates the `vercel.json` schema fix and
Vercel git auto-deploy is disabled. A manual deploy attempt was blocked by
Vercel's `api-deployments-free-per-day` quota (HTTP 402, retry after 24h),
so GitHub Pages is canonical and the relay health must be verified at
`/api/demo?action=health` after the quota resets before relying on it;
Supabase/Linear/Notion/Google services are not
connected in this session and are not needed (registers are versioned
JSON in-repo); Kalshi Pro Canvas is linked as context, data comes from
the REST API; `cdn.nba.com`/`stats.nba.com` have been unreachable from
runners in prior sessions, so NBA-dependent values fail closed.

## Sources (official)

Kalshi demo Trade API v2 · signing docs · fee schedule · create-order and
candlesticks references · NBA schedule / injury report / team-stats pages
/ arena guide — full registry with URLs is rendered in the dashboard's
Data & sources section and in `pipeline/build.py`.
