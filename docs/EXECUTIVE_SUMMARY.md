# Executive summary — NBA Decision Lab (security remediation updated 2026-12-18, session arena/417204c1)

## What this is
An end-to-end, evidence-first NBA prediction-and-trading research system: official-data
pipelines with freshness/provenance gates, two independent estimators whose **disagreement
is the headline confidence signal**, pre-registered strategies with kill criteria, a
tamper-evident pick ledger, and automated paper + real **demo-account** trading on Kalshi
(pay money only — never real funds). Published at
https://itchywonton558-del.github.io/Zencoryx2/ (GitHub Pages, from `main`).

## Hypothesis → test → robustness (the core loop)
1. **Hypothesis.** Each strategy is stated as a falsifiable claim (e.g. H1: favourite–longshot
   bias makes buying NO on ≤ $0.12 longshots profitable after fees; H5: top-of-book depth
   imbalance ≥ 35 % with a ≥ 3 c value filter predicts short-horizon direction; H6: ≥ $0.10
   jumps within 60 minutes overreact and can be faded at ≥ 2 c after fees).
2. **Test.** Every strategy is frozen in `strategies/prereg/*.json` (SHA-256 in
   `REGISTER.json`) **before its first bet**; signals are gated by freshness, disagreement,
   depth and edge thresholds; picks are hash-chained pre-tip in
   `data/paper/ledger.jsonl`; settlement happens only against verified finals with a
   Kalshi-result cross-check; performance is reported with per-strategy ROI, z-scores and
   publish gates (n ≥ 10 to evaluate, n ≥ 100 and |z| ≥ 1.96 to claim).
3. **Robustness critique.** Kill criteria are written in the prereg file before the data
   (no goalpost-moving — H1 at 0.12 was reported as *no edge*, z = 1.56, and the 0.15 cell
   was re-registered as H1b forward-only); luck is removed via per-team z-scores (|z| ≥ 2.5
   refuses publication); multiple testing is disclosed (H1/H1b/H5/H6 + SK1–SK4 family,
   Bonferroni-adjusted claims only); two estimators (E1 Elo over verified finals, E2
   possessions × PPP over official box scores) stay independent and their disagreement is
   published as the headline; home court is pinned to the measured home-win rate (50.91 %),
   not fitted; parlay legs are priced with measured rho and the naive product is always
   printed beside it.

## Live execution status (Kalshi DEMO account — actual, not claimed)
- Ed25519 signing verified end-to-end against the demo API (`/portfolio/balance` → HTTP 200,
  balance **$2,567.33** observed 2026-12-16).
- Order path: legacy `POST /portfolio/orders` is **410 Gone** on the demo exchange (verified);
  orders now use the V2 `POST /portfolio/events/orders` single-book shape (bid = buy YES,
  ask = sell YES; buy NO @ p ≡ sell YES @ 1−p), documented in `kalshi/client.py`.
- `tools/paper_trade.py` runs every 30 min from GitHub Actions: verify prereg hashes →
  verify ledger → freshness gates → settle open picks → generate H1/H5/H6 signals →
  hash the pick pre-tip → place the demo order (risk caps: 10 contracts/trade, $200 open
  exposure, 6 trades/run — operator directed risk-taking toward profit) → order-path
  self-test (place + cancel 1 contract) → `tools/execute_trades.py` syncs the live account
  (balance/orders/positions/fills) and writes `data/paper/performance.json` with
  categorisation (single / parlay / prop-combo), per-team luck z, and pairwise rho
  (published at n ≥ 10 per pair; naive parlay product printed next to rho-adjusted price).
- **No profitability claim is made or permitted yet**: settled n is far below the 100-market
  gate on every strategy. Current published H1 backtest: +2.03 c/contract, z = 1.56 at the
  preregistered 0.12 threshold → reported as no edge.

## Data pipelines (all on GitHub Actions — the sandbox cannot reach nba.com/kalshi.co)
- `tools/kalshi_sync.py` every 20 min: events/markets/orderbooks/trades/portfolio snapshots
  with per-artifact provenance (URL, HTTP status, retrieved_at, sha256). Game-series
  (KXNBAGAME/SPREAD/TOTAL) open markets are fetched series-scoped (fix: /events pagination
  cap hid them).
- `tools/nba_sync.py` + `tools/check_gates.py`: schedule, standings, three team-stat cuts,
  injury PDFs (archived per revision, consecutive diffs), player game logs for injured
  players, quarter-verified final scores (one row per game) — rebuild only after freshness
  and provenance gates pass. Runners' egress matrix is published (`data/nba/reachability.json`):
  www.nba.com reachable; cdn.nba.com/stats.nba.com 403 — NBA content is consumed read-only
  from the verified `nbaref/` feed.
- Shadow trading (`src/shadow_trader.py`, 15 min): four frozen simulated strategies
  (SK1–SK4) against live quotes with fee-inclusive fills and its own hash chain.

## Site surfaces (GitHub Pages)
Overview · Live Markets (tables + chart + jump flags) · **Live Charts (new)** — one-screen
per contract: time windows 5m/30m/1h/6h/24h/3d (short windows render 10-second in-page
ticks), depth ladder (contracts available at each price), ≥ $0.10 jump rings with source
links for manual cause review, resolution tracking until YES/NO · Projection (safe to
publish) vs Bet (gated — never mixed) · Picks · Slate & Results · Injuries & Minutes
(revision + retrieval timestamps in the banner) · Strategy Lab · Leaderboard (competition
with reward points by category) · Portfolio (paper equity + live demo mirror) ·
Data & Methods · Questions & Answers · Suggestions · Flagged for Review · sub-sites:
`desk/` (14-page provenance desk), `zencoryx/` (trading loop), `nbaref/` (official feed),
`canvas/` (Kalshi Pro-Canvas-style terminal), `lab/`, `evidence/`.

## Honest current state / open risks (full log: `docs/LIMITATIONS.md`, site: Flagged for Review)
- **No strategy is publishable as profitable.** Sample sizes are below every gate.
- **Demo key exposure (F-01, CRITICAL):** the operator-supplied demo Ed25519 key is in the
  public git history of this repo and (re-instated for automation at the operator's explicit
  direction) in `config/kalshi_demo_credentials.env`. `gh secret set` is 403 for this
  session's token. **Rotate the key in the Kalshi demo UI, store the replacement as repo
  secret `KALSHI_PRIVATE_KEY`, delete the file and the `validate_site.py` allowlist.**
  Demo funds only; the account is take-over-able while unrotated. A fail-closed
  `tools/demo_auth_gate.py` (merged from main) additionally requires the strategy toggle,
  signing credentials, and an HTTPS demo-host URL before any order can be submitted.
- **GitHub scheduled cron has not fired repo-wide** (Actions API `event=schedule` →
  `total_count 0`); manual dispatch is the verified path and the schedules remain registered.
- Fee schedule (0.07 · p · (1−p)) is **unverified** (flagged) and applied as an estimate.
- Arena travel coordinates are approximate; player-prop and parlay execution stays blocked
  until measured rho and mapped combo markets exist (S3/S4 gates).
- Connected tools: this remediation honored the GitHub-only scope and did not use or
  re-verify Arena connectors; see the current session note and `docs/LIMITATIONS.md`
  for the manual-review checklist.

## Immediately next (automated)
1. Forward evidence accrual: H1b + H5 + H6 paper/demo trades every 30 min; gates decide
   whether any claim may ever publish.
2. In-game slate nights are the volume test for H6 jump-fade and H5 depth signals.
3. After n ≥ 10 per pair: publish measured rho; enable S3 parlay pricing (rho-adjusted
   with naive product printed beside it).
4. Operator manual items (review page): rotate demo key → secrets; reconnect wanted
   connectors; verify fee schedule PDF.
