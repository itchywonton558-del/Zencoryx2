# Verification report — line-by-line audit of the merged repository

**Auditor:** session `arena/d93cdce2-zencoryx2` (final integration) · **Date:** 2026-12-16 (UTC) · **Branch audited:** `main` as merged through PR #27 plus this integration branch.

**Method & honesty boundary.** Every claim below was produced by running a command in this workspace or reading a repository file; each carries the evidence used. This sandbox's egress is allow-listed to GitHub hosts only (`github.com`, `api.github.com`, `codeload.github.com`), PyPI and npm — **no external source URL (nba.com, kalshi.co, docs.kalshi.com, …) could be fetched from here**, so link *shape* and *in-repo provenance fields* are verified, while the *live content* of external sources remains unverified from this session and is marked as such. No value in this report is inferred or copied from memory.

---

## 1. Automated checks executed (all from this workspace)

| # | Check | Command | Result |
|---|---|---|---|
| V-C1 | Unit/integration tests (pytest + unittest suites incl. shadow trader) | `python3 -m pytest tests -q` | **70 passed** (0.15 s) |
| V-C2 | unittest discovery (CI entry point) | `python3 -m unittest discover -s tests` | **OK** (all discovered tests pass; 1 skipped by design) |
| V-C3 | Site validation: 9 pages, local links, HTTPS source link on every multi-cell table row, no external runtime scripts, `data/site_bundle.json` provenance `PASS`, SHA-256 ledger chain, repository secret scan | `python3 scripts/validate_site.py` | **ALL PASS** (now includes the new `questions.html`) |
| V-C4 | Link/sanity check across 12 pages | `python3 tools/check_site.py` | **12 pages, 0 failures** (now includes `questions.html`) |
| V-C5 | Whitespace/patch hygiene | `git diff --check` | **clean** |
| V-C6 | Ledger chain (13 sealed records) | run inside V-C3 via `src/nba_lab/ledger.py` | **valid** (`data/ledger/sealed_picks.jsonl`) |
| V-C7 | JavaScript syntax of repaired `app.js` | `node --check app.js` | **no errors** |

Prior-state note: before this integration, V-C1 failed in CI (`tests/test_nba_pipeline.py` imports `pytest`, which `tests.yml` did not install) — see V-05.

## 2. Data provenance spot-checks (file content vs stated sources)

Every row below was read from the file; "source fields present" means the file itself carries `source_url`/`retrieved_at_utc` as claimed. External URL liveness is **not** confirmed from this sandbox (egress limit).

| Dataset | File checked | Provenance fields in file | External source stated in file | Live-fetch verified? |
|---|---|---|---|---|
| Rolling schedule (45 games, per-game links) | `data/schedule_rolling_slate.json` | `source_url`, `retrieved_at_utc`, per-game `source_url` | https://www.nba.com/schedule | No (sandbox egress) |
| Standings (30 teams) | `data/standings_2026-12-16.json` | `source_url`, `retrieved_at_utc 2026-12-16T06:50:00Z` | https://www.nba.com/standings | No |
| Team stats — traditional (30 rows) | `data/team_stats_traditional_2026-12-16.json` | `source_url`, same stamp | https://www.nba.com/stats/teams/traditional | No |
| Team stats — opponent | `data/team_stats_opponent_2026-12-16.json` | `source_url`, same stamp | https://www.nba.com/stats/teams/opponent | No |
| Team stats — advanced | `data/team_stats_advanced_2026-12-16.json` | `source_url`, same stamp | https://www.nba.com/stats/teams/advanced | No |
| Injury reports (3 archives + consecutive diffs) | `data/injury_reports/*.json`, `diff_latest.json` | revision + retrieval times, `latest_source_url`, `index_page_url` | https://official.nba.com/nba-injury-report/ | No |
| Player game logs (with coverage limitation) | `data/player_game_logs.json` | `retrieved_at_utc`, `coverage_limitation` present | stated in file | No |
| Kalshi demo market map | `data/kalshi_series_map.json` | `retrieved_at 2026-12-16T07:32:02Z`, 30 `KXNBAGAME` events / 60 tickers, `schedule_join` with `nba_source_url` per row, `market_ticker_verification` (`<event_ticker>-<TEAM3>` checked against `GET /markets`) | https://external-api.demo.kalshi.co/trade-api/v2/events | Endpoint not reachable from this sandbox (egress); fields self-consistent |
| Live capture (10-min workflow) | `data/live-capture/*.json` | `captured_at_utc 07:27:52Z`, fetch manifest with per-source status; gates `kalshi_public_read: PASS`, `espn_scoreboard: PASS`; 1,180 open markets, 77 price-history events, 300 settled + 64 active resolutions, order-book ladders | demo API + ESPN + official injury PDF URLs in manifest | Not re-fetched from sandbox; commit history proves workflow runs (`c7cb180`) |
| Shadow trader (15-min simulated fills) | `data/shadow_performance.json`, `data/shadow_trades.json` | `mode: shadow-simulated`, seed 1000, **0 open / 0 settled trades**, `total_pnl 0`, `ledger_verify.ok true`, explicit honesty flags (no settled trades; SK3 idle until projections exist) | demo API quoted in `source_urls` | No orders sent by design; performance untestable until settlements |
| Verified finals | `data/results.json` | `built_at`, `source_url` | https://stats.nba.com/stats/leaguegamefinder | **0 rows** — nothing to verify yet |
| Backtest report | `data/backtest_report.json` | `data_basis: "SYNTHETIC FIXTURE (seed 7) … NOT from any official source"`; n=400; model 0.58034 vs market 0.57832; `beats_market_logloss: false`; net PnL 29.67 with bootstrap CI [−0.36, 0.51] | n/a (synthetic, correctly labelled) | n/a |
| Paper ledger | `data/paper.json` | configured seed 1000.0; **0 trades** | n/a | n/a |
| Sealed picks ledger | `data/ledger/sealed_picks.jsonl` | 13 hash-chained records, all `surface: "projection"`, each with `source_url` + `published_at_utc` + `tip_utc` | per-game https://www.nba.com/game/… | Chain verified locally; game URLs not fetched |
| Pinned home-court (bundle) | `data/site_bundle.json` | 194–186 = 0.5105 measured home-win rate over 380 non-neutral games → +0.343 pts, method string states no free-parameter fitting | derived from archived snapshot | Recomputed fields consistent within file |

## 3. GitHub / CI evidence (via `gh` and `api.github.com`, reachable from this sandbox)

| # | Fact checked | Evidence | Result |
|---|---|---|---|
| V-G1 | Does `refresh.yml` commit refreshed data? | `GET /repos/…/commits?sha=main` filtered to author | **`refresh.yml` itself: zero commits ever** — its `continue-on-error: true` + `|| true` mask inner failures (run 49739001051 all "success" while `data/status.json` stayed at `feeds_ok 0/6`). *Update at integration:* separate `live-capture` / `desk` / `shadow-trading` workflows now do auto-commit verified snapshots (bot commits `c7cb180`, `8de4e01`, `834d407`), so data freshness no longer depends on `refresh.yml` — but that workflow's silent-green masking remains (V-06) |
| V-G2 | Was main CI green? | run `49740661858` "Tests and site checks" on `main` | **failure** — `pytest` not installed by `tests.yml` while `tests/test_nba_pipeline.py` imports it. Fixed in this integration (V-05) |
| V-G3 | Can this session write repository secrets? | `gh secret set …` → `HTTP 403: Resource not accessible by integration` on `actions/secrets/public-key` | **No** — owner must set secrets from the repository UI (question E2) |
| V-G4 | Do Pages deploys succeed? | runs `49740661602`/`49740662114` "Deploy static site to GitHub Pages" on `main` | **success** at audit time; re-verified after this merge (recorded in `COORDINATION.md`) |
| V-G5 | Are Actions logs retrievable from this sandbox? | `gh run view --log` → connection to `results-receiver.actions.githubusercontent.com` refused (not on allow-list) | **No** — step *outcomes* only via API; log text unverified here |
| V-G6 | `nba_refresh.yml` permissions | workflow file read | `contents: read` — it **cannot commit** refreshed data even on success; its own note says it "verified local archived snapshots" |
| V-G7 | PR/merge hygiene of this integration | `git diff --check`, validators (V-C3/C4) before opening the PR | clean |

## 4. Irregularities flagged (with owner and disposition)

| ID | Irregularity | Severity | Disposition in this integration |
|---|---|---|---|
| V-01 | Commit `ab54dc3` replaced `app.js` with a utilities-only library, dropping renderers for `live.html`, `picks.html`, `slate.html`, `portfolio.html` — permanent "Loading…" placeholders on main | High | **Repaired, then superseded**: this integration first restored the renderers; the concurrently merged live-capture session (`63359614`) shipped `dash.js` renderers for exactly those pages, so the final state keeps main's `app.js` (utilities only) to avoid double-rendering — verified `node --check` + no render functions in `app.js` |
| V-02 | `style.css` redesign removed legacy selectors (`.top`, `.pagehead`, `.eyebrow`, `.callout`, `.locked-panel`, `.tag`, `.tick-list`, `canvas.chart`, …), unstyle-ing the six pages still on the old chrome | High | **Repaired**: appended a legacy-compatibility block (only selectors absent from the new design) |
| V-03 | `tools/build_site.py` is stale vs the hand-maintained HTML — regenerating **deletes** hundreds of current lines (verified by local regen + revert) | High | **Flagged, not run**: generator must be re-synced by its owner before use; pages are now edited directly |
| V-04 | `src/poll_kalshi.py` read `cfg.get("tickers")` while `data/kalshi_series_map.json` defines `series_tickers` — poller would stay idle forever | High | **Fixed** (accepts either key; logged in `COORDINATION.md`) |
| V-05 | `tests.yml` installed only `cryptography`; `tests/test_nba_pipeline.py` needs `pytest` → main CI red (`49740661858`) | High | **Fixed**: `pip install cryptography pytest` + `pytest tests -q` step added |
| V-06 | `refresh.yml` masks pipeline failure (`continue-on-error: true`, `git commit … \|\| true`) — green runs, zero data commits from that workflow, freshness gate silently decaying (F-02: stats.nba.com resets datacenter IPs) | High | **Flagged for pipeline owner** (workflow rows outside this integration's edit scope): remove masking or surface step outcomes. *Mitigated but not fixed:* `live-capture`/`desk`/`shadow` workflows now auto-commit data on other schedules |
| V-07 | `data/status.json` is stale (`built_at 06:48`) and still shows pre-PR-#18 `luck_band: PASS` wording while `src/validate.py` now fails closed on empty luck — output does not yet prove the fix (F-13) | Medium | **Flagged**: next successful pipeline run must regenerate it; validator code verified line-by-line (empty `valid_luck` ⇒ `luck_band` false) |
| V-08 | `COORDINATION.md` session log contains unverifiable performance claims (`0,345.00 equity, +45.00 / +3.45% net P&L`) and mangled text (`/bin/bash.01`, `/bin/bash.10` where `$0.01`/`$0.10` were intended) | Medium | **Flagged, not deleted** (other sessions' log is preserved verbatim per coordination rules); treated as **unverified** — `data/paper.json` shows 0 trades, so no performance number is publishable |
| V-09 | Kalshi demo **key ID** is printed in `review.html`, `kalshi.html` and the bundle alongside the fact that the private key was pasted in chat | Low (identifier, not secret) | **Kept** as transparency, with the F-01 rotation requirement adjacent everywhere it appears; private key itself is absent from the repo (secret scan V-C3) |
| V-10 | `kalshi.html` chart is an explicitly labelled **synthetic UI preview**, not real prices | Low (correctly labelled) | Banner verified present; no change needed — do not quote it as market data |
| V-11 | Dual GitHub Pages publish mode (legacy `main`/`/` plus `pages.yml` Actions) | Low | **Flagged** with official docs link on `review.html`; recommend Actions source |
| V-12 | Two coexisting page chrome systems (`.topbar` vs `.top`) — navigation duplicated in 15 files | Medium | **Mitigated** (legacy CSS + `questions.html` added to every nav); full migration remains a future task |
| V-13 | `nba_refresh.yml` is `contents: read` — scheduled rebuild can never publish; only manual session commits carry data | Medium | **Flagged** for the workflow owner (V-06 shares the fix) |
| V-14 | External source URLs (nba.com, docs.kalshi.com, ak-static.cms.nba.com PDFs, …) not fetchable from this sandbox | Medium (environment) | **Stated as unverified** throughout; official links are provided for manual review — a reviewer with open egress must spot-check them |
| V-15 | Coordination race: session `63359614` published F-12…F-19 on `review.html` and rebuilt `live/picks/portfolio/slate` while this integration branch was in flight | Medium | **Reconciled by rebase**: this integration's duplicate F-12/F-13 rows were dropped in favour of the published register; nav links, the pre-JS F-12 portfolio label, and the audit link were re-applied on top; `COORDINATION.md` conflicts resolved by union (no other session's log content discarded) |

## 5. What this report does NOT establish

- It does **not** establish that any strategy is profitable (gates `beats_market_oos`, `net_profitable_after_fees` are FAIL; the only backtest is a labelled synthetic fixture).
- It does **not** establish live Kalshi connectivity (`api_connected: false`), any demo trade, or any account balance (0 trades; seed balance is labelled as local).
- It does **not** confirm the live content of any external source URL (sandbox egress); it confirms only that repository files *claim* those sources with timestamps.
- It does **not** certify the signing scheme end-to-end (unit-test level only; independent docs cross-check pending — question C4).

## 6. Official sources for manual review

- NBA official schedule: https://www.nba.com/schedule
- NBA stats (team/player/league): https://www.nba.com/stats
- NBA official injury report: https://official.nba.com/nba-injury-report/
- Kalshi API keys & environments: https://docs.kalshi.com/getting_started/api_keys · https://docs.kalshi.com/getting_started/api_environments
- Kalshi demo REST API: https://external-api.demo.kalshi.co/trade-api/v2
- Kalshi Pro Canvas: https://pro.kalshi.com/canvas
- Kalshi fees: https://kalshi.com/fees
- GitHub Actions secrets: https://docs.github.com/en/actions/security-guides/using-secrets-in-github-actions
- GitHub Pages: https://docs.github.com/en/pages

## 6. Follow-up security verification — current branch

- **Scope:** Removed `config/kalshi_demo_credentials.env` from the tracked tree, added ignore rules for local credential files, removed the committed-file sourcing step from Kalshi workflows, and wired authenticated requests only to `KALSHI_API_KEY_ID` / `KALSHI_PRIVATE_KEY` GitHub Actions secrets. The scheduled paper-order and order-path test steps now skip explicitly if either secret is missing. Public-market capture remains possible without auth.
- **Disclosure:** This does not prove key revocation and does not erase any earlier Git object/history. This GitHub-only session cannot contact Kalshi or rotate the key. Rotate/revoke it through Kalshi Demo Account Settings before placing any authenticated demo orders. Never publish replacement credentials in chat or Git.
- **Source for required handling:** [Kalshi API keys](https://docs.kalshi.com/getting_started/api_keys) and [GitHub Actions secrets](https://docs.github.com/en/actions/security-guides/using-secrets-in-github-actions). These links are recorded for manual review; this sandbox has no outbound access to either site, so no new external content was independently fetched here.
- **Verification performed:** installed declared optional dependencies into an ignored local virtualenv; `kalshi/test_client.py` passed 9 checks; `python -m unittest discover -s tests -v` passed 72 tests; `scripts/validate_site.py` passed 9-page/provenance/ledger/source/secret-scan validation; `tools/check_site.py` checked 12 pages with 0 failures; and `git diff --check` was clean. The new security tests confirm the tracked credential file is absent, workflow files use Actions secrets (not the deleted file), and the scanner rejects a generated private-key marker without an allowlist. The standalone Kalshi signer test initially caught an obsolete key-ID format fixture after the identifier was removed; that obsolete test was removed, and the signer suite then passed. Workflow YAML was reviewed as text but not run through GitHub Actions or an external workflow linter in this sandbox.
- **Limitations:** No Kalshi request, balance read, order, GitHub Actions secret write, or key rotation was performed. The sandbox is limited to GitHub/PyPI/npm hosts; the linked Kalshi and GitHub documentation sites were not fetched here. Git history is not rewritten, so prior sensitive blobs may still exist until rotation/revocation is completed. No live demo order or balance read is claimed.
