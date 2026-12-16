# Executive summary — NBA Decision Lab (2026-12-16)

## What was built
An end-to-end, evidence-first system in this repository (GitHub Pages site + GitHub Actions pipeline):

- **Ingestion** (`src/nba_data.py`, `src/injuries.py`): official NBA Stats endpoints (schedule/games, standings, team stats in traditional + opponent + advanced cuts), every official injury-report PDF archived with revision + retrieval timestamps and SHA256, consecutive-report diffs, player game logs for injury-report players, verified finals with quarter scores (one row per game).
- **Features** (`src/features.py`): rest / back-to-back / 3-in-4 from the official schedule; travel miles from a sourced arena-coordinate table (flagged approximate).
- **Two independent estimators** (`src/models.py`): Estimator A (net rating) and Estimator B (point-differential/Pythagorean family). **Disagreement is the headline**; the blend is shown underneath. Home-court edge is pinned to the measured home-win rate. Totals = possessions × points-per-possession. Luck reported as per-team z-scores; strategies leaning on |z|≥2 teams are refused. Minutes redistribution is modelled explicitly (top-8 shares, pro-rata replacement).
- **Market layer** (`src/market.py`): market-anchored blend weight fitted by out-of-sample log-loss (prior folds only); parlay pricing with measured Gaussian-copula rho, naive product always printed beside the adjusted price; verified Kalshi taker-fee formula.
- **Integrity** (`src/ledger.py`): each strategy pre-registration frozen (SHA256) before its first bet; picks hash-chained and published pre-tip; settled only from official verified finals, settlement stamp visible in the chain.
- **Trading** (`src/paper.py`, `src/kalshi_client.py`, `src/poll_kalshi.py`): paper simulator categorised by strategy/type; Kalshi demo client with verified Ed25519/RSA-PSS signing, double-gated (env flag + explicit opt-in); live poller tracking markets until YES/NO resolution, flagging ≥$0.10 jumps.
- **Validation** (`src/backtest.py`, `src/validate.py`): walk-forward folds, market baselines, calibration, bootstrap CIs, Holm correction, drawdown; 8-gate bet-surface lock. Projection and bet surfaces are separate pages.
- **Site** (11 pages): Overview/executive summary, Live Markets (interactive chart with seconds/minutes/hours windows, liquidity book, jump flags), Projection, Picks (gated), Slate & Results, Injuries & Minutes, Strategy Lab (leaderboard competition), Portfolio, Data & Methods (incl. connected-tools limitations log for manual review), Suggestions board, Flagged for Review (open questions register).

## Honest current state
- **No profitability evidence exists yet.** The synthetic engine test (seeded fixture, `data/backtest_report.json`) does not beat the market log-loss — it verifies machinery only.
- **Sandbox limitation:** this development environment cannot reach stats.nba.com or Kalshi (egress allowlist), so the pipeline correctly fails closed here (bet surface LOCKED, blanks, blockers listed). The scheduled GitHub Actions workflow performs the real fetches on GitHub runners; its first post-merge run is the first official-data test (Flagged F-02).
- **Security (critical, open):** the demo private key pasted in the request was also committed to public Git history in an earlier commit; prior session records report it was used for a successful authenticated demo balance request. The current working tree no longer contains the private key, but Git history is not scrubbed and rotation/revocation remains unverified. This session removed the tracked credential fallback and made order submission require rotated GitHub Actions secrets plus a demo-only host. The current GitHub integration cannot read/write Actions secrets (HTTP 403), so live authenticated orders are blocked pending owner-side rotation/configuration (F-01). Signing tests use throwaway keys only.
- **Integrations:** GitHub only, per instruction. Vercel projects found belong to sister repo Zencoryx1; Supabase/Linear/Notion/Google are not connected in this session — limitations and manual actions are logged on the Data & Methods page.

## Immediately next (automated)
1. First scheduled Actions refresh → official snapshots + manifest hashes.
2. Verify Kalshi demo series catalog → populate `data/kalshi_series_map.json`.
3. Walk-forward S1–S4 on official data → gate report decides whether the bet surface ever unlocks.
