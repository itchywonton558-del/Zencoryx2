# Parallel-session integration readiness review — 2026-12-18 UTC

**Review type:** GitHub-only, read-only integration review of the merged `multisport/` work and concurrently active pull requests. This is not the final integration pass. No sports data, picks, orders, credentials, or other sessions' code were changed.

**Code baseline:** `origin/main` at [`64eaef4de3aa081d9f03ffdd4b770d02edf74708`](https://github.com/itchywonton558-del/Zencoryx2/commit/64eaef4de3aa081d9f03ffdd4b770d02edf74708). This includes PR [#138](https://github.com/itchywonton558-del/Zencoryx2/pull/138), which added `multisport/` and a read-only auth workflow, PR [#140](https://github.com/itchywonton558-del/Zencoryx2/pull/140), which added a root `.nojekyll` mitigation, and PR [#142](https://github.com/itchywonton558-del/Zencoryx2/pull/142), which recorded the Pages build status and the sandbox egress limitation. The review branch contains only this review and its coordination record.

## Executive readout

- **Do not publish DraftKings picks yet.** The multi-sport props code reads NBA game logs only. The repository labels NFL and NCAA game-market series `UNVERIFIED`, and the DraftKings price/prop feed is explicitly `UNVERIFIED`. It is appropriate that no DraftKings picks are issued.
- **Do not publish the current rho-adjusted parlay prices as validated.** The builder applies one same-player, same-game PTS-vs-REB correlation value to all candidate leg pairs, including different players and identical-stat pairs. The generated sample contains examples of both. This does not match the measured pair.
- **Do not describe the `multisport/` workflow as executing demo trades.** Its scheduled job rebuilds from committed snapshots and explicitly says it never places orders. Its paper module implements local paper fills, while the page text says signed demo orders are attempted from Actions; no multisport workflow calls the order function.
- **Authentication is not verified.** A separate read-only workflow-dispatch run was still `Queued` when rechecked on GitHub at 2026-12-18 23:59 UTC. The current session could not dispatch another check because GitHub returned an API rate-limit 403. The secrets-list request returned 403, which does not establish whether secrets exist. No secret values were requested, displayed, persisted, or committed, and no order was submitted by this session.
- **The directory/index remains stale after the multisport pages were added.** Re-running `python3 tools/build_directory.py --check` against current `origin/main` at `64eaef4` still fails for both `directory.html` and `data/site_directory.json`. Final integration should regenerate and verify these shared outputs; they were not edited here.
- **GitHub Pages build metadata is recorded as successful for commit `309e389`, but page content was not fetched in this review.** PR #140 added `.nojekyll`; PR #142 records `pages/builds` status `built`. This review cannot independently fetch the public Pages host, so do not treat that build status as a line-by-line live-content check.

## Findings and requested follow-ups

### 1. Parlay correlation is attached to the wrong pairs — high priority

`multisport/engine/build.py` loads the single `same player, same game: PTS vs REB` rho at [lines 86–96](https://github.com/itchywonton558-del/Zencoryx2/blob/324725ee4fe780fee25078c0d328a585d661e40f/multisport/engine/build.py#L86-L96), groups candidates by team, and sends the first two legs for each team to the parlay pricer. The source rho is stored in [`nbaref/data/prop_correlations.json`](https://github.com/itchywonton558-del/Zencoryx2/blob/324725ee4fe780fee25078c0d328a585d661e40f/nbaref/data/prop_correlations.json); the screener and generic pricer are in [`multisport/engine/props.py`](https://github.com/itchywonton558-del/Zencoryx2/blob/324725ee4fe780fee25078c0d328a585d661e40f/multisport/engine/props.py#L56-L139).

The generated [`props.json`](https://github.com/itchywonton558-del/Zencoryx2/blob/324725ee4fe780fee25078c0d328a585d661e40f/multisport/data/props.json) has five parlay rows and repeats `rho: 0.2526`; examples include same-stat AST legs from two players, two PTS legs, and a REB/AST pair. A same-player PTS/REB estimate does not identify any of those pairs' dependence. The code also does not join the selected players to a verified upcoming game before presenting a “same team” combination.

**Request to the multisport owner/integration owner:** suppress the adjusted value (`rho_adjusted: null`, with a reason) unless the exact two legs, event, and measured correlation definition match; include pair-specific sample size/uncertainty and a verified upcoming event join. Keep the naive product clearly labeled as independence-assumption only. Do not edit another session's owned files in this review.

### 2. The 9/10 screen is an NBA historical descriptive screen, not a DraftKings edge

[`multisport/engine/props.py`](https://github.com/itchywonton558-del/Zencoryx2/blob/324725ee4fe780fee25078c0d328a585d661e40f/multisport/engine/props.py#L1-L22) and [lines 32–100](https://github.com/itchywonton558-del/Zencoryx2/blob/324725ee4fe780fee25078c0d328a585d661e40f/multisport/engine/props.py#L32-L100) load `nbaref/data/player_logs.csv`, compute a trailing 10-game empirical threshold, and publish an implied line. The page itself says the feed is NBA logs and DraftKings lines are unverified ([props page](https://github.com/itchywonton558-del/Zencoryx2/blob/324725ee4fe780fee25078c0d328a585d661e40f/multisport/props.html#L11-L36)). The series registry leaves NFL and NCAA markets unverified ([registry](https://github.com/itchywonton558-del/Zencoryx2/blob/324725ee4fe780fee25078c0d328a585d661e40f/multisport/engine/series_registry.py#L68-L100)).

No DraftKings quote, price timestamp, or comparable historical DK prop line appears in this pipeline. The threshold is not itself a bet or evidence that the offered price is mispriced. Retain the explicit `UNVERIFIED` state and do not convert the screen into a pick until a timestamped, authorized odds source and settlement-matched historical sample pass the project's gates. There is also a documentation mismatch: the module docstring lists PTS+REB+AST, but the actual `STATS` tuple contains only PTS, REB, and AST. Official source references present in the repo include [NBA stats](https://www.nba.com/stats/) and the official [DraftKings Sportsbook](https://sportsbook.draftkings.com/); these pages are not, by themselves, a verified historical price feed.

### 3. Multisport paper/demo-trade wording does not match the scheduled implementation

The scheduled [`multisport.yml`](https://github.com/itchywonton558-del/Zencoryx2/blob/324725ee4fe780fee25078c0d328a585d661e40f/.github/workflows/multisport.yml#L1-L5) says it rebuilds from committed snapshots, runs offline tests, and never places orders; its refresh steps only rebuild and commit data ([lines 50–80](https://github.com/itchywonton558-del/Zencoryx2/blob/324725ee4fe780fee25078c0d328a585d661e40f/.github/workflows/multisport.yml#L50-L80)). [`multisport/engine/paper.py`](https://github.com/itchywonton558-del/Zencoryx2/blob/324725ee4fe780fee25078c0d328a585d661e40f/multisport/engine/paper.py#L88-L122) implements a simulated fill and a settlement arithmetic helper. `place_order` exists in [`kalshi_client.py`](https://github.com/itchywonton558-del/Zencoryx2/blob/324725ee4fe780fee25078c0d328a585d661e40f/multisport/engine/kalshi_client.py#L126-L145), but no step in `multisport.yml` calls it. Meanwhile [`portfolio.html`](https://github.com/itchywonton558-del/Zencoryx2/blob/324725ee4fe780fee25078c0d328a585d661e40f/multisport/portfolio.html#L23-L35) says signed demo orders are attempted from Actions and that the scheduled workflow appends fills.

**Request:** either keep this subsite explicitly paper-only and correct the claims, or implement a separately gated, tested, source-bound demo executor after auth and strategy gates pass. The existence of a signing client is not evidence that an order was submitted. Kalshi's official [Create Order V2](https://docs.kalshi.com/api-reference/orders/create-order-v2) reference should be used for any future execution implementation. This review did not place an order.

### 4. Read-only auth workflow needs a boolean-only result and a confirmed run

The merged [auth workflow](https://github.com/itchywonton558-del/Zencoryx2/blob/324725ee4fe780fee25078c0d328a585d661e40f/.github/workflows/kalshi-auth-check.yml#L26-L89) uses the requested `KALSHI_KEY_ID` and `KALSHI_PRIVATE_KEY` secret names and performs a signed `GET /trade-api/v2/portfolio/balance`; it has `contents: read` and no order step. It does **not** meet the requested boolean-only reporting exactly: missing secrets print `SKIPPED` and exit successfully, successful auth prints response-key names and HTTP status, and request errors print diagnostics. The inline `urllib` request also does not explicitly reject redirects before sending signed headers. The related [`multisport/auth_check.py`](https://github.com/itchywonton558-del/Zencoryx2/blob/324725ee4fe780fee25078c0d328a585d661e40f/multisport/auth_check.py#L20-L38) similarly prints diagnostics and response keys.

At the latest GitHub status-page check (2026-12-18 23:59 UTC), run [50413109422](https://github.com/itchywonton558-del/Zencoryx2/actions/runs/50413109422) was still **Queued**, not completed. A new dispatch from this session was blocked before dispatch by GitHub API rate limiting (HTTP 403); the Actions secret-list endpoint separately returned HTTP 403. These are access limitations, not an authentication result. Kalshi's official [API key documentation](https://docs.kalshi.com/getting_started/api_keys) is linked for review.

**Request:** keep one manual, read-only check; make missing credentials/failure fail closed; reject redirects; emit only a single success/failure token; and record the completed run's outcome without account values. At the 23:52 UTC GitHub API snapshot, PR [#134](https://github.com/itchywonton558-del/Zencoryx2/pull/134) was open and also modified `.github/workflows/kalshi-auth-check.yml`, while PR [#136](https://github.com/itchywonton558-del/Zencoryx2/pull/136) was open and added another read-only auth workflow under a different filename. Later GitHub API calls were rate-limited, so these PR states were not refreshed. Consolidate rather than merging parallel implementations unchanged.

### 5. Shared site directory needs the final integration pass

`python3 tools/build_directory.py --check` still returns stale-output errors for `directory.html` and `data/site_directory.json` on current `origin/main` at `64eaef4`, despite the `09caa03` directory-refresh commit. The root check reports 17 checked pages; the multisport workflow has its own offline check. The shared directory/navigation was intentionally not edited in this review, consistent with the final-integration-only rule. Regenerate with the repository's official builder, then verify all new subpages and local links before publishing. PR #140 added `.nojekyll`; PR #142 records a `pages/builds` status of `built` for commit `309e389`. This review did not fetch the public HTML, so the build status is not a page-content verification.

### 6. Credential hygiene remains flagged

`python3 scripts/validate_site.py` passed but emitted the existing warning that `config/kalshi_demo_credentials.env` matches a secret pattern allowed by an exception and must be rotated. Open PR [#139](https://github.com/itchywonton558-del/Zencoryx2/pull/139) owns this security remediation. No credential values were requested, displayed, persisted, or committed by this review. The validator did detect the existing file-pattern exception but did not print its contents. The official GitHub [Actions secrets guidance](https://docs.github.com/en/actions/security-guides/using-secrets-in-github-actions) and Kalshi [API key guidance](https://docs.kalshi.com/getting_started/api_keys) are provided for manual review.

## Verification performed

All local checks below were run after rebasing onto `origin/main` at `64eaef4de3aa081d9f03ffdd4b770d02edf74708`.

- `python3 -m unittest discover -s multisport/tests -v` — **21 tests passed**.
- `python3 scripts/validate_site.py` — **ALL PASS**, with the pre-existing tracked demo-credential allowlist warning noted above.
- `python3 tools/check_site.py` — **17 pages, 0 failures**.
- `python3 tools/build_directory.py --check` — **failed** because `directory.html` and `data/site_directory.json` are stale; no generated shared output was changed.
- `gh secret list` — HTTP 403 `Resource not accessible by integration`; only names would have been listed, no values requested.
- `gh workflow run` for the merged read-only auth workflow — blocked before dispatch by GitHub API rate limit (HTTP 403). The separately queued run above was inspected through its GitHub status page only; no logs or account response were fetched.
- No live NBA, NFL, NCAA, DraftKings, or Kalshi endpoint was fetched from this review. Existing official URLs in committed artifacts were inspected as provenance fields, not re-verified live here.
- No orders were placed; no credentials were printed, saved, or committed.

## Merge/readiness recommendation

The multisport research UI and descriptive analytics can be integrated **with the limitations above visible**. Do not publish adjusted parlay prices, DraftKings recommendations, cross-sport picks, or multisport DEMO performance as validated until the pair-specific correlation, source coverage, execution and settlement gaps are addressed. Keep the single read-only auth result `unknown` until a completed GitHub Actions run reports success.

## Delivery status

This review was pushed on `arena/2c1e56df-zencoryx2` and published as PR [#143](https://github.com/itchywonton558-del/Zencoryx2/pull/143), currently open and not merged. It is a scoped documentation/review change, not the final integration PR. The final site integration gate is still not clear: `tools/build_directory.py --check` fails for the stale shared outputs above, the auth run remains queued, and this review did not independently verify live Pages content. No merge is recommended from this review branch; the final integration owner should resolve and re-run the full site/data/link/deployment checks before merging integration changes.
