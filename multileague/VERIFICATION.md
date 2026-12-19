# Independent verification — multisport and read-only authentication

**Reviewed `main` commit:** [`64eaef4de3aa081d9f03ffdd4b770d02edf74708`](https://github.com/itchywonton558-del/Zencoryx2/commit/64eaef4de3aa081d9f03ffdd4b770d02edf74708)  
**Review time:** 2026-12-19T00:00Z  
**Reviewer scope:** `arena/053e002e-zencoryx2`; read-only review of PRs [#135](https://github.com/itchywonton558-del/Zencoryx2/pull/135), [#137](https://github.com/itchywonton558-del/Zencoryx2/pull/137), [#138](https://github.com/itchywonton558-del/Zencoryx2/pull/138), [#140](https://github.com/itchywonton558-del/Zencoryx2/pull/140), and [#142](https://github.com/itchywonton558-del/Zencoryx2/pull/142).

## Executive decision

**NEEDS REVIEW — do not use the multisport lab's current outputs for bet selection, strategy promotion, or production-order wiring.** Nine offline defect probes reproduced. The most serious are an order client without enforceable Demo-host/risk guards and a publication function that can return `publishable=True` without the evidence its own page says is mandatory.

This is not a claim that every module is defective. PR #135's historical time-edge note explicitly says **abstain**, separates its prospective protocol, and makes no profit or causation claim. PR #135's authentication check also has better host/output discipline than PR #137's. Those positive facts are recorded below.

**Authentication succeeded:** **NO successful authentication has been verified.** The strict PR #135 executions [`50412938706`](https://github.com/itchywonton558-del/Zencoryx2/actions/runs/50412938706) and [`50413434286`](https://github.com/itchywonton558-del/Zencoryx2/actions/runs/50413434286) failed with exit 1, so their boolean result is **false**; the public pages do not reveal whether the cause was credentials, dependency, network, or response validation. PR #137's green runs [`50413387287`](https://github.com/itchywonton558-del/Zencoryx2/actions/runs/50413387287) and [`50413433208`](https://github.com/itchywonton558-del/Zencoryx2/actions/runs/50413433208) are **inconclusive**, because that workflow exits 0 when secrets are missing. This review's run [`50413109422`](https://github.com/itchywonton558-del/Zencoryx2/actions/runs/50413109422) remained queued. No account balance or credential value is included here.

**Real orders placed by this review:** **0.** Order behavior was tested only with mocked signing and mocked transport. No real market, account, or order endpoint was called by the probes.

## Evidence rules and limitations

- Code findings were checked line by line against the immutable commit linked above. Source links below use that commit, not a moving branch.
- Offline reproduction: `python multileague/review_probes.py`. The intended audit result at this commit is exit **1** with `audit_defects_reproduced=9`. Exit 0 would mean only that these specific probes no longer reproduce; it would not certify safety or profitability.
- Existing lab tests: `python -m unittest discover -s multisport/tests -q` → **21 tests passed**. Those tests do not cover the reproduced failures.
- Isolated `HEAD` site verification, with known credential-like paths excluded: both site validators passed; `tests/test_core.py` passed **20/20**; the canonical builder produced **12 pages**; and `tools/check_links.py` passed all 12 pages with resolved internal links, allowlisted external links, and source-linked data rows. Temporary build artifacts were removed and shared outputs were not modified.
- No secret file was opened, printed, copied, or used. No current DraftKings line, NFL/NCAA market value, account value, or official final was inferred.
- External official pages were not live-fetched from this sandbox. Their links are supplied for manual review, not represented as freshly retrieved evidence. Current external values are therefore **blank / UNVERIFIED**.
- Some GitHub API status queries encountered a shared secondary rate limit and signed-in logs were unavailable. Public Actions pages did establish the run statuses quoted above. PR #142 records a successful legacy Pages build for `309e389`; the build for reviewed commit `64eaef4` and live HTML retrieval remain unverified here.

## Activation and claim status

| Class | Findings | What the evidence does—and does not—establish |
|---|---|---|
| **Active published build/site** | MSR-03; the two-leg/team-grouping part of MSR-04; MSR-06, MSR-07, MSR-08, MSR-10, MSR-11, MSR-12 | `multisport.yml` calls `engine/build.py`, which writes the committed dashboard consumed by the pages. These findings affect current data or page claims. |
| **Latent helpers, not wired into the lab workflow** | MSR-01, MSR-02, MSR-02B, MSR-05, the >2-leg part of MSR-04, MSR-13, MSR-14 | The functions were called directly by offline probes/tests, but no production caller was found in the reviewed build/workflow. Their defects do **not** prove that this lab placed orders or recorded fills; they block safe future wiring. |
| **Separate external/manual paths** | MSR-09, MSR-15, MSR-16 | Public Actions or merged-repository evidence is reported per exact run/commit. A queued, skipped, or differently configured path is not promoted into a success claim. |
| **Unverified external values** | Current DraftKings lines/prices, NFL/NCAA availability, exact fees, account values, current official finals, current Pages HTML | Not retrieved or not independently confirmed here; left blank/unverified rather than inferred. |

## Findings register

| ID | Severity | Finding | Direct evidence | Required disposition |
|---|---|---|---|---|
| MSR-01 | **Critical** | Order client does not enforce Demo host, contract cap, notional cap, or explicit execution enablement | [`kalshi_client.py` L29, L132–145][order-code]; [mocked probe](#reproduction-output) | Disable order capability until guards are inside the client and tested |
| MSR-02 | **Critical** | `publishable=True` is possible without preregistration, walk-forward, luck evidence, or actual multiple-testing correction | [`hypothesis.py` L110–139][gate-code] | Fail closed until every required evidence field is present and valid |
| MSR-02B | **High** | Benjamini–Hochberg implementation is not the step-up procedure | [`hypothesis.py` L97–107][gate-code] | Correct the algorithm and add ordered-p-value regression cases |
| MSR-03 | **High** | The 9/10 prop line is fitted and evaluated on the same ten games; it is not an independent DraftKings-line result | [`props.py` L56–101][props-code]; [`props.html` L23–33][props-page] | Remove “strong pick”/bet framing until a timestamped external line and prior-only holdout exist |
| MSR-04 | **High** | Parlay legs are grouped by team, not verified same game; one pooled PTS/REB rho is applied to arbitrary legs; >2-leg output labels naive as rho-adjusted | [`build.py` L84–96][build-code]; [`props.py` L115–139][props-code] | Withhold adjusted price unless exact game/leg-pair rho and sample support are measured |
| MSR-05 | **High** | Paper fills accept zero, negative, and >1 prices and negative contracts, producing zero/negative cost | [`paper.py` L88–109][paper-code]; [mocked probe](#reproduction-output) | Reject invalid inputs; never clamp them into apparently valid fills |
| MSR-06 | **High** | Time-series statistics do not enforce equal spacing or independent event clusters | [`time_price.py` L26–37, L130–146][time-code] | Regularize time, disclose gaps, deduplicate complementary contracts, cluster inference by event |
| MSR-07 | **High** | `occurrence_datetime` is used as market close; build time is not quote retrieval time and market rows lack per-source freshness provenance | [`build.py` L59–68, L101–117][build-code]; [offline probe](#reproduction-output) | Use verified `close_time`; publish per-source retrieval time/hash and stale banners |
| MSR-08 | **High** | Portfolio text claims signal evaluation, signed orders, and a live ledger that the workflow does not wire | [`portfolio.html` L23–34][portfolio-page]; [`build.py` L77–127][build-code]; [`multisport.yml`][multi-workflow] | Correct the page now; implement only after critical guards and end-to-end tests pass |
| MSR-09 | **High** | Three auth implementations have inconsistent failure semantics and output; one can exit 0 when secrets are missing | [`kalshi-auth-check.yml` L40–45][auth-137]; [`auth_check.py` L20–38][auth-script]; [`demo-readonly.yml` L17–40][auth-135] | Consolidate on one strict boolean-only, nonzero-on-failure, exact-host Ed25519 check |
| MSR-10 | **Medium** | The live page's header promises controls/resolution tracking that its chart and tables do not implement | [`live.html` L11–39][live-page]; [`app.js` L83–110][app-code] | Correct the header or implement the controls; retain its disclosures/links and verify linked boards separately |
| MSR-11 | **High** | Several published table rows lack row-level official links; multisport pages are absent from the root validators | [`review.html` L20–60][review-page]; [`props.py` L97][props-code]; [`multisport.yml` L40–48][multi-workflow] | Add mechanical per-row source/freshness checks; leave unsupported values blank |
| MSR-12 | **Medium** | Hashes are recomputed from mutable in-source hypothesis dictionaries at build time; pre-first-bet freezing is not yet proven | [`build.py` L98–113][build-code] | Freeze versioned spec files in Git before the first fill; never edit a parent spec after fills |
| MSR-13 | **High** | Exact fee and official-settlement correctness are not established end to end | [`paper.py` L11–15, L34–38, L112–122][paper-code] | Retrieve/hash the official fee schedule, reconcile actual fills, and reject unknown settlement inputs |
| MSR-14 | **Medium** | A local hash chain has no external pre-tip head anchor, so truncation is not detectable from the chain alone | [`paper.py` L49–85][paper-code] | Publish pick + head in an immutable pre-tip Git commit and verify that head after settlement |
| MSR-15 | **Medium** | PR #135 is appropriately cautious, but its forward data are 90-day artifacts rather than a permanent published dataset | [`time-edge.md` L14–16][time-doc]; [`time-edge.yml` L18–27][time-workflow] | Preserve bounded raw snapshots with provenance and publish the resulting report |
| MSR-16 | **Medium** | Legacy Pages builds were intermittent; PR #142 records `309e389` as built, but the reviewed commit and live HTML are not verified here | [PR #142](https://github.com/itchywonton558-del/Zencoryx2/pull/142); [F-49][pages-review]; [`.nojekyll`][nojekyll] | Confirm the reviewed commit's build and fetch the published page before calling it live |

## Detailed critique and required tests

### MSR-01 — order guards must be enforced by the order function itself

[`BASE` is environment-configurable][order-code] without an exact HTTPS Demo-host allowlist. [`place_order`][order-code] says the caller enforces caps, but no cap or enablement check appears in the function. No call site was found in `multisport/**` or its workflow, so this review did **not** find an active order path in that lab. The danger is the reusable client being wired later under the page's claimed behavior.

The offline probe replaced signing and transport with mocks, set the base to `https://example.invalid`, and submitted a synthetic count of `999`. The mocked transport received both values. No network request occurred.

**Required before any order call:** exact scheme/host/path allowlist for Demo only; Ed25519 key-type check; explicit execution flag; `0 < count <= 10`; `0 < price < 1`; fee-inclusive notional cap; valid `bid`/`ask` side; unique idempotency key; open-order/position deduplication; and a kill switch. Tests must prove rejection **before transport** for every invalid case. Official references for manual review: [Kalshi API keys](https://docs.kalshi.com/getting_started/api_keys), [Demo environments](https://docs.kalshi.com/getting_started/api_environments), and [Create Order V2](https://docs.kalshi.com/api-reference/orders/create-order-v2).

### MSR-02 / MSR-02B — publication and multiple-testing gates fail open

The module docstring lists `preregistration_frozen` and walk-forward stability among its gates, but the implemented gate table hard-codes `multiple_testing.pass=True` and the final `all(...)` contains no preregistration-frozen or walk-forward gate. `luck_outside_band=False` is the default, which treats missing luck evidence as inside the band. A synthetic 30-trade PnL vector returned `publishable=True` without any of those inputs. This is a documentation/implementation mismatch in a currently unwired helper, not evidence that a strategy was actually promoted.

Separately, for p-values `[0.04, 0.03]` with two tests and alpha `0.05`, standard BH step-up finds the largest passing rank is 2 and rejects both. The current function returns `[True, False]` in original order.

**Required tests:** missing prereg hash, missing walk-forward, missing luck vector, missing family-wise p-values, and missing independent-cluster count must all fail closed. Add BH cases with unsorted inputs, ties, zero tests, one test, and a later-rank pass that requires all higher-priority hypotheses to be rejected.

### MSR-03 — the prop screen is self-referential

The function chooses the second-smallest outcome from the same ten values and then counts how many of those values clear it. A synthetic sequence `1..10` therefore produces line `2` and `9/10` clears by construction. This does not show that a player cleared an independently offered DraftKings line in 9 of 10 games.

The page does disclose that DraftKings lines are unverified, which is appropriate. However, “strong picks are the top rows” and “Daily parlays” go beyond what the evidence supports. Each output row also carries only the latest game's box-score URL although ten games contributed to the calculation.

**Required design:** capture the sportsbook's player/stat/line/price and retrieval timestamp before the slate; freeze that line; evaluate only games prior to the decision timestamp; then score a later, untouched holdout from official box scores. Publish no pick unless price/implied probability, fees, correlation, and all robust gates pass. Until then, DraftKings line and price cells remain blank. Manual source: [DraftKings Sportsbook](https://sportsbook.draftkings.com/) — **no current line retrieved**.

### MSR-04 — parlay pair identity and rho must match

The builder groups legs by `team`, not by a verified game/event ID, and applies pooled same-player PTS-vs-REB rho to the first two arbitrary screened legs. That does not establish same-game membership, matching stat pairs, matching players, or adequate pair-specific sample size. For more than two legs, `rho_adjusted` is assigned the naive product while still returning a non-null rho.

**Required design:** join every leg to the same verified event; measure threshold-event correlation for the exact leg pair with its sample count and time window; print naive product beside a rho-adjusted estimate only when supported. Otherwise print the adjusted cell as blank/`UNVERIFIED`. For >2 legs, do not label the naive product as adjusted. Validate `0 <= |rho| <= 1` and use out-of-sample calibration rather than an arbitrary marginal cap presented as a measured probability.

### MSR-05 — simulator inputs must be rejected, not normalized into fills

The probe observed:

- price `0.0`, 10 contracts → 10 contracts, cost `0.0`;
- price `-0.2`, 10 contracts → cost `-2.0`;
- price `0.5`, input `-5` contracts → output `-5`, cost `-2.5`;
- price `1.2`, 10 contracts → accepted and resized.

These are invalid contract inputs, not conservative paper fills. `settle` also needs explicit allowed result/side validation rather than treating an unknown result as a loss.

**Required tests:** NaN/infinity, zero/negative/>1 price, zero/negative/fractional contracts where disallowed, unknown side/result, missing ticker/strategy, stale quote, insufficient depth, and fee-inclusive cap breaches must all raise a clear rejection and append no fill.

### MSR-06 — time-price inference needs a time and independence model

`sharp_moves` compares adjacent points without requiring a maximum elapsed interval. `pooled_autocorr` discards timestamps when forming lag-1 pairs and pools all tickers, so irregular candles and complementary team contracts can be treated as equivalent independent observations. The reported pooled autocorrelation is therefore not endorsed by this review as a tradable mean-reversion estimate.

**Required design:** use a explicit regular interval or elapsed-time buckets; record gap/missingness; select one oriented contract per event or model both sides jointly; compute event/date-clustered uncertainty; and pre-register entry/exit execution before evaluating continuation or reversal.

### MSR-07 — occurrence is not a verified close timestamp

With a mocked market containing different `occurrence_datetime` and `close_time` values, `load_series()` selected the occurrence value. The two epochs differed by one hour in the probe. Separately, `generated_at=now_iso()` changes on each build even though the workflow rebuilds from committed snapshots rather than fetching a fresh official market feed. `markets_sample` omits per-row retrieval time and source hash.

**Required design:** use the exchange's verified close field and keep occurrence as a separate field; if close is absent, leave time-to-close blank. Every price row needs `source_url`, `retrieved_at`, and payload hash. A rebuild timestamp must not be presented as a quote timestamp. Stale inputs must produce a visible stale banner and close the bet surface.

### MSR-08 — actual automation state versus page claims

The workflow runs unit tests and `engine/build.py`, then commits data. The builder computes descriptive outputs. No `paper_fill(`, `place_order(`, or `critique(` call is wired in that builder/workflow, and `multisport/data/paper_ledger.jsonl` is absent at the reviewed commit.

Accordingly, the verified current state is: **0 recorded lab paper fills, no lab signed-order call wired, and no lab ledger file**. The portfolio page's statements that scheduled runs evaluate signals/appends fills and that signed orders are attempted on dispatch are not implemented by the reviewed workflow. Correct the text before adding more features.

### MSR-09 — consolidate authentication on one strict implementation

- PR #137's inline workflow prints `SKIPPED` and exits **0** when either secret is missing. Missing configuration must not look like a successful check. Its standalone counterpart prints response key names, exceeding boolean-only output. Its `urllib.request.urlopen` path also does not explicitly disable redirects or enforce the Ed25519 key class.
- PR #135 uses exact-host `http.client`, does not follow redirects automatically, prints only success/failure, and exits nonzero on failure. It does not install or verify `cryptography`, however, and accepts RSA as well as the requested Ed25519. A false result can therefore include a missing dependency, not just rejected credentials.

| Run | Public evidence | Authentication boolean |
|---|---|---|
| PR #135 branch [`50412938706`](https://github.com/itchywonton558-del/Zencoryx2/actions/runs/50412938706) | Failed; auth step exit 1 | **false** for this execution; cause not visible |
| PR #135 `main` [`50413434286`](https://github.com/itchywonton558-del/Zencoryx2/actions/runs/50413434286) | Failed; auth step exit 1 | **false** for this execution; cause not visible |
| PR #137 [`50413387287`](https://github.com/itchywonton558-del/Zencoryx2/actions/runs/50413387287) and [`50413433208`](https://github.com/itchywonton558-del/Zencoryx2/actions/runs/50413433208) | Jobs succeeded, but logs are unavailable and missing secrets take exit-0 path | **unknown**, not success evidence |
| This review [`50413109422`](https://github.com/itchywonton558-del/Zencoryx2/actions/runs/50413109422) | Still queued when last checked | **unknown** |

The exit-path source was also inspected at the exact run commits: PR #135 [`d1769f0`](https://github.com/itchywonton558-del/Zencoryx2/blob/d1769f0c8b0172f75e2a37952049610e334647d1/.github/workflows/demo-readonly.yml#L17-L40), PR #137 [`f161bcd`](https://github.com/itchywonton558-del/Zencoryx2/blob/f161bcd53e0e1a7f1346a995f572d1812ec314d1/.github/workflows/kalshi-auth-check.yml#L40-L45), and PR #135's `main` merge [`9a2f0cc`](https://github.com/itchywonton558-del/Zencoryx2/blob/9a2f0cc67924427a3b5df39ea8b68d3f43e92d17/.github/workflows/demo-readonly.yml#L17-L40). The relevant behavior matches the table; it is not inferred solely from the latest source.

A red strict check is not proof that the credentials themselves are invalid; it proves only that the check did not establish authentication. Conversely, a green PR #137 job is not proof of authentication because its skip path also exits 0.

**Required canonical behavior:** install a pinned signing dependency; require exactly `KALSHI_KEY_ID` and `KALSHI_PRIVATE_KEY`; require Ed25519; sign only `GET /trade-api/v2/portfolio/balance` on an exact Demo HTTPS host; refuse redirects; never read credentials from Git; never print/save/commit secret values or account data; print only `authentication_succeeded=true|false`; exit nonzero for every false result; and contain no order function. Record only the completed Actions run URL and boolean result.

### MSR-10 — UI claims must match rendered behavior

The header advertises seconds-to-all-history x-axis choices, topic grouping, and YES/NO resolution tracking. The reviewed HTML has no corresponding selector/resolution table, and `drawChart()` plots aggregate bucket means rather than a selectable timestamped contract series. No order-book ladder is rendered on this page. The data fetch occurs once on load.

The page does disclose that it uses committed candlesticks, fetches `data/dashboard.json` on load, and links to the Mission dashboard and browser-direct Kalshi board for live polling. Those disclosures and links are positive and are not findings. This finding is limited to the unsupported header/chart claims on this page; it does not assert that live functionality is absent everywhere else in the repository. Correct the header or implement the claimed controls with headless render tests, and verify any linked live board independently before calling it live.

### MSR-11 — row-level provenance and validator coverage

Several F-MS rows name files or organizations but provide no clickable official source. F-MS-03's NCAA sports claim has no official URL; this review leaves that external claim **UNVERIFIED** rather than repeating it as established fact. The multisport workflow checks file existence and external scripts, not row-level sources, internal links, freshness, or numerical provenance. Root validator files contain no `multisport` registration.

**Required check:** every published data row must have an official source URL and retrieval timestamp, or blank value + `UNVERIFIED` + reason. Check every internal link and every table row mechanically in CI. Official manual-review roots: [NBA](https://www.nba.com/), [NFL](https://www.nfl.com/), [NCAA](https://www.ncaa.com/), [Kalshi](https://docs.kalshi.com/), and [DraftKings](https://sportsbook.draftkings.com/). No current values were retrieved from them for this report.

### MSR-12 — pre-registration requires timing evidence, not only a hash

Recomputing a hash from mutable in-source hypothesis dictionaries at each build proves internal consistency at that build, not that the specification existed before the first bet. No lab bets were found, so the before-first-bet requirement has not yet been violated; it is also not yet satisfied for future bets.

Freeze each signal/threshold/universe/settlement rule as a versioned file, commit it before the first fill, and record the commit URL. After the first fill, any change requires a new strategy version and a new forward sample.

### MSR-13 — fee and settlement verification remains open

The code states a 0.07 formula rounded upward to six decimal places, but the reviewed workflow does not retrieve the official schedule or reconcile the estimate to actual fill fees. This review does **not** declare the formula wrong without a freshly verified official source; it marks exact fee correctness **UNVERIFIED**.

Settlement must reject unknown results and join only to verified official finals with per-game final and quarter scores. Demo finalization alone is not official truth. Manual references: [Kalshi fee schedule](https://kalshi.com/fee-schedule) and [NBA official site](https://www.nba.com/).

### MSR-14 — anchor the ledger head before tip

The local chain detects edited sequence/hash links, but a verifier given only a truncated chain cannot know that suffix entries were removed. Publish each pick and chain head in an immutable Git commit before tip, then verify that exact head and append the official settlement stamp afterward. No current lab ledger entries were available to audit.

### MSR-15 — preserve PR #135's cautious design, improve retention

PR #135's [historical note][time-doc] says **Decision: abstain**, reports a tiny sample, and disclaims profit/causation. Its [protocol][time-protocol] is separate and labels costs hypothetical. Those are good practices to retain.

Its forward workflow uploads `quotes.json` and `report.html` as 90-day artifacts with `contents: read`; the report is not a permanent GitHub Pages dataset, and the schedule covers three 12-minute windows per day rather than every morning's full slate. Preserve bounded raw observations with source URL, retrieval timestamp, and hash in GitHub-native storage, publish the aggregate report, and keep the prospective event-clustered holdout closed until its gates pass.

### MSR-16 — Pages build evidence must match the reviewed commit

PR #140 added an empty root `.nojekyll` after several legacy Pages failures. Merged PR #142 and its [F-49 correction][pages-review] subsequently record a `pages/builds` result of `built` for `309e389` at 23:54Z, while retaining the earlier failures as unexplained. That is repository-reported API evidence, not a fresh live-HTML fetch by this review.

The file exists at reviewed commit `64eaef4`, but no build result for that exact commit or fetched published page was verified here. **Current live deployment status is therefore UNVERIFIED, not assumed broken or healthy.** Record the completed build for the exact merge commit and fetch the deployed page before further integration.

## Reproduction output

```text
MSR-01: reproduced=true — mocked transport received base=https://example.invalid, count=999
MSR-02: reproduced=true — publishable=True without prereg/walk-forward/BH evidence
MSR-02B: reproduced=true — observed=[True, False]; standard step-up=[True, True]
MSR-03: reproduced=true — self-derived line=2.0, clears=9 from values 1..10
MSR-04: reproduced=true — three-leg output={'naive': 0.729, 'rho_adjusted': 0.729, 'rho': 0.25}
MSR-05: reproduced=true — price,input-contracts,output-contracts,cost=[(0.0, 10, 10.0, 0.0), (-0.2, 10, 10.0, -2.0), (0.5, -5, -5.0, -2.5), (1.2, 10, 8.333333333333334, 10.0)]
MSR-07: reproduced=true — selected=1797638400, occurrence=1797638400, actual_close_field=1797642000
MSR-08: reproduced=true — trading_function_wired=False; paper_ledger_exists=False
MSR-09: reproduced=true — missing_secrets_can_exit_zero=True; standalone_prints_response_keys=True
audit_defects_reproduced=9
Audit reproduction only; exit 0 is not a safety or profitability certification.
```

Observed process exit status: **1**, as intended while these findings reproduce.

## Recommended order of remediation

1. **Immediately disable** the multisport order function and correct unsupported portfolio/“strong pick” claims.
2. Make publication, luck, multiple-testing, and simulator input gates fail closed; add the regression cases above.
3. Consolidate authentication, repair the strict check's dependency/configuration handling without weakening its boolean result, and obtain a completed **true** read-only result before any execution discussion. Do not treat PR #137's green jobs as authentication evidence.
4. Replace self-fitted props and unsupported parlay prices with timestamped external lines and exact-pair, out-of-sample measurements.
5. Repair timestamp/freshness provenance and row-level site validation.
6. Only then wire capped Demo paper execution, pre-tip ledger anchoring, official settlement, and performance attribution.
7. Verify the exact reviewed commit's Pages build and published HTML before merging additional site changes.

## Source links

[order-code]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/multisport/engine/kalshi_client.py#L29-L145
[gate-code]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/multisport/engine/hypothesis.py#L1-L139
[props-code]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/multisport/engine/props.py#L56-L139
[props-page]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/multisport/props.html#L23-L33
[build-code]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/multisport/engine/build.py#L52-L127
[paper-code]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/multisport/engine/paper.py#L11-L122
[time-code]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/multisport/engine/time_price.py#L26-L146
[portfolio-page]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/multisport/portfolio.html#L23-L34
[multi-workflow]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/.github/workflows/multisport.yml#L29-L80
[auth-137]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/.github/workflows/kalshi-auth-check.yml#L26-L90
[auth-script]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/multisport/auth_check.py#L20-L38
[auth-135]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/.github/workflows/demo-readonly.yml#L17-L40
[live-page]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/multisport/live.html#L11-L39
[app-code]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/multisport/app.js#L83-L110
[review-page]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/multisport/review.html#L20-L60
[time-doc]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/docs/time-edge.md#L1-L16
[time-protocol]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/research/time-edge/protocol.md#L1-L4
[time-workflow]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/.github/workflows/time-edge.yml#L18-L27
[nojekyll]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/.nojekyll
[pages-review]: https://github.com/itchywonton558-del/Zencoryx2/blob/64eaef4de3aa081d9f03ffdd4b770d02edf74708/review.html#L104-L112
