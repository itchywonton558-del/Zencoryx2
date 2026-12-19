# Evidence-first baseline audit — session `arena/65ff5163-zencoryx2`

## Scope and snapshot

This is a **read-only audit of `origin/main` at `09caa03573b0be24ac8f2eaf23aa5d3d638bd316`** (committed 2026-12-18T23:53:12Z), not a claim about every later commit. The final integration session must rebase and rerun the combined checks.

The audit session's initial authentication claim overlapped earlier/concurrent claims. It yielded that lane, removed only its duplicate files during conflict resolution, preserved incoming work, and recorded the conflict in `COORDINATION.md`. **No authentication or trading workflow was dispatched by this session; no live authentication result, order, deployment, or non-GitHub write is claimed.**

All test execution used disposable `git archive` copies. An earlier baseline run changed two tracked files; those test side effects were restored, and the cause is now isolated in AUD-11. No real Actions credential was used, printed, or persisted.

## Executive summary

- **Main unittest:** 235 ran, 0 failures.
- **Main pytest, both CI-order and independent fresh archive:** 312 passed, 1 skipped, 1 failed. The distinct remaining defect is unsupported same-day final attribution in `tests/test_origination.py::test_move_cause_is_unexplained_without_official_artifact` (AUD-03).
- **Mission:** 18 passed. **Multisport:** 21 passed. Passing tests do not cure the contract gaps below.
- **Site checks:** `tools/check_site.py` passed 17 pages; `scripts/validate_site.py` passed 14 pages but retained an explicit tracked-credential exception. The repository directory is current at 129 pages, with 95 organically reachable and 34 flagged as unreachable.
- **Live Pages:** stale at the 2026-12-18T23:59:57Z check. Live HTML and JSON both reported 123 pages/28 unreachable versus the repository's 129/34; multisport fetches failed without an exposed HTTP status (AUD-17).
- **Authentication:** unknown. Three merged implementations conflict with the exact Ed25519/secrets-only/GET-only/boolean-only contract; missing secrets can even produce a green “skipped” result in one. See AUD-01. Secret presence is also unknown because GitHub secret enumeration returned HTTP 403.
- **Credentials:** the scanner's zero exit relies on an allowlist for tracked demo credential material. PR #139 already owns remediation; it was open and unverified at the snapshot (AUD-02).
- **Props/parlays:** not qualified for automatic publication. All 100 published screen rows derive their line from the same ten outcomes, no offered-line field exists, all five parlays reuse one PTS-REB rho, and the documented OUT-injury filter is absent (AUD-04…06).
- **Performance:** no profitability claim is validated. The synthetic fee model omits current balance-alignment mechanics and applies separate output rounding (AUD-07). Portfolio automation text exceeds what the workflow implements (AUD-08).
- **Publication evidence:** the repository's own static-row rule flags 945 rows across 23 of 129 pages without an HTTPS source. Dynamic rows need additional schema checks (AUD-09). A clean source-register rebuild found 696 files and 85 unverified records versus 550 and 75 in the committed register; the workflow discards that semantic drift (AUD-10).
- **Test integrity:** the relay test passes 14/14 yet deletes `data/relay/index.json`, changing a later unverified count from 85 to 84. Backtest tests also write a tracked report (AUD-11).

Seventeen findings, owners, affected-surface gates, repair requests, and source links are in [`issues.json`](issues.json). Per the user's merge policy, flags do not block a static-site merge, but they **do block the affected auth/bet/performance/publication claim** and must be carried to “Flagged for Review.”

## Known / unknown decision Q&A

**Did Kalshi authentication succeed?**
Unknown. This session obtained no live result. Other sessions' failed runs are not proof of missing credentials, and public-data successes are not authenticated-access evidence.

**Are `KALSHI_KEY_ID` and `KALSHI_PRIVATE_KEY` configured?**
Unknown. `gh secret list` returned HTTP 403. No names or values were retrieved locally, and no fallback is approved.

**Were any orders placed by this audit?**
No. No auth, paper, demo, shadow, or mission execution workflow was dispatched.

**Are the published props beating DraftKings' offered price?**
Unknown and currently untestable from the published data. No offered-line fields exist; the derived second-smallest line is circular, not an independent offered-line test.

**Are the rho-adjusted parlay numbers validated?**
No. Every published parlay uses the same pooled PTS-REB rho despite different leg pairs, and pair-specific sample gates are not met.

**Is the system profitable?**
Not established. This audit found no robust forward/out-of-sample evidence supporting such a claim and found fee-model and automation-reporting gaps. Simulated, paper, and real demo results must remain separate.

**Are NFL and NCAA markets currently verified?**
No new verification was performed. The audited multisport registry marks them UNVERIFIED; missing tickers, prices, and liquidity remain blank rather than inferred.

**Does a green site validator prove every published row is sourced?**
No. It covers 14 registered pages; the expanded static scan covers 129 and finds 945 flagged rows. Existing links also still require content verification.

**Does `verify_sources.py --strict` prove the committed register is fresh?**
No. It reports no critical unverified files, but the workflow restores the old register before its page comparison and discards semantic drift.

**Is GitHub Pages currently deployed and correct?**
No current-content check passed. At 23:59:57Z the live directory HTML and JSON reported 123 pages/28 unreachable while the repository reported 129/34. Deployment lag, caching, or another cause is unknown. Final integration must confirm the actual run and fetched live content after merging the combined result.

## Prioritized repair requests

1. **Consolidate authentication through recorded handoffs (AUD-01/02).** One isolated manual-dispatch Ed25519 GET check, exact secret names, no fallback or order-capable import, boolean-only output, and offline protocol tests. Review PR #139 rather than duplicating it. No trading enablement before a true result.
2. **Fix attribution rather than weakening its test (AUD-03).** Require an official timestamp inside the move window; otherwise keep UNEXPLAINED.
3. **Gate props and parlays (AUD-04…06).** Require independent offered lines, pair-specific correlation evidence, and as-of-slate official injury/rotation availability. Unknowns stay blank/UNVERIFIED.
4. **Correct performance accounting and claims (AUD-07/08).** Implement official fee-rounding components and describe only automation that actually exists. Never convert simulated fills into demo fills by wording.
5. **Make publication evidence comprehensive (AUD-09/10).** Validate all static and dynamic rows, compare semantic register content before restoring files, and regenerate shared outputs only in final integration.
6. **Isolate tests (AUD-11).** Fix the `Path`/string cleanup bug, use temporary backtest outputs, and fail CI on tracked-tree changes after tests.
7. **Complete the product, publication, and observability gaps (AUD-12…17).** Implement genuinely selectable/refreshed charts, accurate connection limitations, retrievable Actions diagnostics, intentional navigation, fresh official multi-sport provenance, and verified live Pages content.

## Reproduction

No credentials are needed. Use an isolated environment with the repository requirements plus pytest:

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt pytest
PYTHON=.venv/bin/python bash audit/65ff5163/reproduce.sh \
  09caa03573b0be24ac8f2eaf23aa5d3d638bd316
```

The script uses disposable archives and removes them unless `KEEP_TMP=1` is set. It exits 1 while any check fails. At this snapshot the expected result is two failed **checks** because the same origination test fails in both the CI-order and independent fresh pytest runs; there is one distinct defect.

Run the focused static checks against an exact clean archive:

```bash
tmp=$(mktemp -d)
git archive 09caa03573b0be24ac8f2eaf23aa5d3d638bd316 | tar -x -C "$tmp"

.venv/bin/python audit/65ff5163/scan_source_rows.py \
  --root "$tmp" --snapshot 09caa03573b0be24ac8f2eaf23aa5d3d638bd316 \
  --out audit/65ff5163/source_row_scan.json

.venv/bin/python audit/65ff5163/check_props.py \
  --root "$tmp" --snapshot 09caa03573b0be24ac8f2eaf23aa5d3d638bd316 \
  --out audit/65ff5163/props_audit.json

.venv/bin/python audit/65ff5163/check_fee.py \
  --root "$tmp" --snapshot 09caa03573b0be24ac8f2eaf23aa5d3d638bd316 \
  --out audit/65ff5163/fee_audit.json
```

The source-row scanner measures absence of links, not the truth of existing links, and does not execute JavaScript. The props script recomputes published arrays and inspects the qualification path; it does not fetch offered lines or injury reports. The fee script uses a synthetic in-memory fill and makes no network request or ledger write.

## Evidence files

- `baseline.json` — exact commands, exit codes, counts, environment, and isolation notes.
- `actions_evidence.json` — failed-run metadata and log-retrieval limitations; no inferred root causes.
- `pages_evidence.json` — live-versus-repository Pages counts and fetch limitations.
- `paper_execution_audit.json` — full-module AST/source-hash verification of the multisport execution-claim gap; not a repository-wide absence claim.
- `issues.json` — 17 findings with severity, owner, affected-surface gate, repair, and sources.
- `source_row_scan.json` — all-page static source-link results and per-page parser row indices.
- `props_audit.json` — circular-line, source-field, shared-rho, and injury-path measurements.
- `fee_audit.json` — synthetic code result versus official rounding examples; actual account net fee is null.
- `verification_drift.json` — committed, clean-regenerated, and post-test register counts.
- `source_hashes.json` — SHA-256 and byte length for key audited source files.
- `connections.md` — full connector review and GitHub-only limitations.
- `reproduce.sh`, `scan_source_rows.py`, `check_props.py`, `check_fee.py` — read-only reproduction tools.

## Official references

- [Kalshi API keys and Ed25519 signing](https://docs.kalshi.com/getting_started/api_keys)
- [Kalshi Get Balance](https://docs.kalshi.com/api-reference/portfolio/get-balance)
- [Kalshi fee rounding](https://docs.kalshi.com/getting_started/fee_rounding)
- [Kalshi fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf)
- [NBA schedule](https://www.nba.com/schedule), [standings](https://www.nba.com/standings), and [injury report](https://www.nba.com/players/injury-report)
- [Official NBA injury-report index](https://official.nba.com/nba-injury-report/)
- [GitHub Actions secrets](https://docs.github.com/en/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions)

Exact source-file evidence uses immutable commit links in `issues.json` and `source_hashes.json`.

## Final integration remains required

This audit did not edit shared site indexes/navigation, merge a PR, or deploy Pages. Final integration must rebase onto the latest `main`, preserve every session's work, rerun combined tests and official-link checks, regenerate shared outputs under integration ownership, publish all flags on “Flagged for Review,” create and merge the required PR without waiting, confirm the Pages deployment and live links, fix/retry failures, and record the PR/merge/run evidence.
