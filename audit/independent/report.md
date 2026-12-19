# Independent adversarial audit — PRs #135 and #138

**Snapshot:** `2026-12-19T00:03:00Z` · **Mode:** committed-snapshot/offline
**Live/current verification:** **NO**. This report recomputes pinned committed inputs; it does not assert current prices, credentials, market states, or prospective performance.

> Safety: no credentials read, no orders placed, no auditor network calls, no audited engine edits, and no shared navigation/generated-output edits. Order capture was stubbed; the auth branch was credential-free and network-blocked. External documentation and the single NBA box-score check were performed separately and are not rerun by the offline tool.

Machine-readable evidence: [`evidence.json`](evidence.json). Counts: **17 reproduced defects**, **13 independent passes**, **10 missing-evidence items**, **5 unverified official-rule items**.

## Scope and commit pins

| Label | Pinned commit | Object present | Ancestor of HEAD | Ancestry required |
|---|---|---:|---:|---:|
| branch_base | `296af07f8da426307cf68755f1eb9b7ed2fb225e` | True | True | True |
| pr_135_merge | `9a2f0cc67924427a3b5df39ea8b68d3f43e92d17` | True | True | True |
| pr_138_merge | `4d093e105e35560559e104901719a8b1340d46ba` | True | True | True |
| previous_main | `324725ee4fe780fee25078c0d328a585d661e40f` | True | None | False |
| main_at_analysis | `64eaef4de3aa081d9f03ffdd4b770d02edf74708` | True | None | False |

Pinned main comparison changed audited files: `[]`.

**Input snapshot:** `324725ee4fe780fee25078c0d328a585d661e40f` · **Analysis worktree HEAD:** `12cfedb6d6d17373332d7123e28160410b03b0ac`
Input reading: Pinned Git objects materialized in a temporary directory; current-worktree files are not substituted. Integration HEAD and current-worktree drift are separate; use `--current-status` for an informational current comparison.

Git blob/SHA identity proves fixed-snapshot integrity only, not source-feed completeness or current truth. `main_at_analysis` is a comparison object and need not already be an ancestor before integration.

## Input SHA-256 pins

| File | SHA-256 | Status |
|---|---|---|
| `data/demo/ticks.jsonl` | `4e9fbea35d0ccede2bd43a5843e64b3135b0f0d4c57439ffe89c502c056902ad` | match |
| `src/shadow_trader.py` | `c441268a385d3d35e2331db517da1077d616c3023b82945236da9a699a74b201` | match |
| `tools/time_edge.py` | `b00467f6c9546bfa25166d5cf0063ec93555734b01951e91a5904212f7355ce5` | match |
| `tools/time_edge_forward.py` | `c86603f320ca7130d86772bbebc9f4b68ad801bc97a3b08e79eb992d294b0faa` | match |
| `tests/test_time_edge.py` | `aaebda509a895c5f993fa4ae4116b45f31b4b9fb9840a6e6d1ea34712b302c81` | match |
| `docs/time-edge.md` | `5387f5908230558a6cf28904ee91d7d97a363bb93892db139baef66471ed3120` | match |
| `research/time-edge/protocol.md` | `2815a5126dc7bac20a63c7e2acbc2517ad65bcd9d373374e6d85db5a1a7d6748` | match |
| `research/time-edge/report.template` | `0c03d35d6df4606bda75013203dcd5e92bbec040fd6920682edb2e0ff7d4a6b3` | match |
| `.github/workflows/time-edge.yml` | `cae54c8e6877666c3c58e81a1a441c6e60d731626ac458c37abf06afc9570317` | match |
| `multisport/engine/props.py` | `e23576e8f429a96ca1cc211ebc9e08056f9108daab6adf22897ad65ae88f4088` | match |
| `multisport/engine/build.py` | `637f81cb2f602384b691759e03e5f7bb58fd258c20c6f62005e8397e74bda094` | match |
| `multisport/engine/hypothesis.py` | `3677c620d1849b985bd7a80e1f744d44590b0acdf5f41c89cceb0c4d2d50fa1a` | match |
| `multisport/engine/paper.py` | `20b5062f627e90cd3447298b6815e2755b7953babb92939bbb3a3120425a8e0d` | match |
| `multisport/engine/time_price.py` | `9765b5fbcbad4c02dc3c5fafd480ff26837e291c9cc14279709968133119e69c` | match |
| `multisport/engine/series_registry.py` | `295921bb37745e94e678d0f5ec6d4dbe0d9145dad685ae48301e0525a03208ec` | match |
| `multisport/engine/kalshi_client.py` | `fa41f294fa85802df821092e3a91bd36a0aaec637d656cc577cc06eda59ab7a8` | match |
| `multisport/app.js` | `2ea1a96e049fe3004f480688b6c4796285bd861e56e1eec6d06e3c3a3dc83f10` | match |
| `multisport/index.html` | `3ca149e09054ad482a3425b9c567dfb3b711362c5f763667cf1a3159211f9f38` | match |
| `multisport/live.html` | `486d21f4e15f307f646a4d77fa360e35b5620a0bfcb13d188f670293d4ecf1b9` | match |
| `multisport/props.html` | `bd2558047e0a504eae9f4839bce1ae58230a4d6efa9920dfd74f0ee1b4afe94b` | match |
| `multisport/hypothesis.html` | `46a8bce328c8a348b749fd9fa6317f70fee665966aec829d0d9549da238d8e50` | match |
| `multisport/portfolio.html` | `f96830123bfece35a791826d96b2cb6edde883f69458513c16ef6a679e825b24` | match |
| `multisport/review.html` | `a1de0254c8b73630fdd550b9189b9727560b5099ab0c15bf77946edeea2a8ae6` | match |
| `multisport/data/dashboard.json` | `9b2e81417ad2b1600b6e33fab93ee8ad0bbaac1fd8149aceb5e769485d27b309` | match |
| `multisport/data/series_registry.json` | `c6a3d0be30d5e38d4c106140fe6cbb709d6a85c33131c0b76d1a5fd1a351772d` | match |
| `multisport/data/time_price.json` | `e91ee5f5ecde2a6cb30c0f8bb0fbed0fdd3b37608710664d1ef9f897eae2b819` | match |
| `multisport/data/props.json` | `e674f3039717bfefc3ee6befa6170b4980cffe90d7fe95808eb7867b11033582` | match |
| `multisport/data/hypothesis.json` | `0cefa0beef5ef1536ccf4e06e45dffb3dd83dab17b0db513083c477423e14bd5` | match |
| `multisport/tests/test_multisport.py` | `2339b704618c2e8f654caed64c8100cfcead495291f27b4a680d528a8f02110c` | match |
| `.github/workflows/multisport.yml` | `b59d1b87a488c50f455b037cfe7438e2ad0eae946b19124b20545d5780b6d0e7` | match |
| `.github/workflows/kalshi-auth-check.yml` | `f570ef3ef82ac3625b98bc5e6cb2449a1352877f08467dd87cdc867d5fa7ace1` | match |
| `nbaref/data/player_logs.csv` | `87f4b893199f523ccee83f9557f81560ff429b06396fa37f55276db0ac3ac21d` | match |
| `nbaref/data/prop_correlations.json` | `07c125b919adc083cecd86f15496c473abd0fb3c285ba9aec91c57646df16a9e` | match |
| `nbaref/data/injury_report.json` | `c782fad9e132e3a29244a8245d3df7c8a9d6dd2d1afe14283adfe41522a7155d` | match |
| `nbaref/data/status.json` | `24d0285d21c1c12f1d8e63a2483d2ad57339918269af895f1e97df09c8baead9` | match |
| `nbaref/analysis.py` | `cab980116dc46d48a577f8cca357fb3587a770333e41fde8fb88479edf0346b9` | match |
| `desk/data/markets.json` | `6097b301d645c692877fe15986342dbcfdd4f71cde5431f9e548efd93e9372af` | match |
| `desk/data/series.json` | `13aa9f0c789aa7bd799726d9be8d80afb3f7e73df86722ee9db566b75e4339d7` | match |
| `desk/engine/site_data.py` | `f61959d2dab19973779383362df2ef70ef226585ce0515f7191b82c60237e750` | match |
| `desk/engine/parlay.py` | `0220efeeaa91929b078069e259fdd88de52b454906e4b0b44d96cc3b12868c6b` | match |
| `mission/data/dashboard.json` | `17d8002a6145ad2509797f86583cbabd6830244087540a7aefdf45defe4945af` | match |
| `data/origination/board.json` | `ce59c9cc4f032d37a54c3679339546589479802ded823cbce52954534554dd50` | match |
| `multisport/auth_check.py` | `3e987bec90757124ae1ffda9e3dcfb6807213ee5b310c0be819712fa9717325d` | match |
| `multisport/engine/__init__.py` | `b1dab2d1ff05d15046d3bb7db76681a5cb852ec9dd7a13ec33532b0ed05331bd` | match |
| `tests/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | match |
| `tools/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | match |

## Findings

### Reproduced defects

#### D-01 — Prop screen is self-constructed and is not joined to exact offered markets, rules, prices, or slate dates

- **Class:** high
- **Result:** Independent reconstruction gives 339 positive lines; strict value>line 9/10 passes 0/339 (displayed 0/100). Current desk KXNBAPTS has 8 rows and 0 exact player/PTS/strike joins; the historical board has 5 all-qualifier joins and 1 displayed join. Committed Kalshi rules say X+, so >= may be valid there; strict-over failure is a semantics sensitivity, not a universal loss rule.
- **Machine evidence:** `/analysis/props/market_join`
- **Requested owner change / evidence needed:** Join every candidate to market/event ticker, game ID, slate date, exact strike and rules, and timestamped bid/ask. Define equality/push behavior per offered market before claiming a 9/10 edge; label historical board joins as non-current.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-KALSHI-LIFECYCLE](https://docs.kalshi.com/getting_started/market_lifecycle.md), [SRC-DK-GENERAL](https://sportsbook.draftkings.com/help/general-betting-rules/general-rules), [SRC-DK-BASKETBALL](https://sportsbook.draftkings.com/help/sport-rules/basketball)

#### D-02 — The prop engine has no as-of or injury eligibility gate

- **Class:** high
- **Result:** A synthetic 2099 row marked OUT still qualifies. The unchanged injury snapshot has 7 OUT-associated constructed rows by stable player ID, including 3 displayed rows (Aaron Wiggins AST; Coby White REB/AST). The engine does not read the injury file. No precise historical game exclusion is inferred because slate/game dates are absent.
- **Machine evidence:** `/analysis/props/injury`
- **Requested owner change / evidence needed:** Add an explicit as-of timestamp, stable player/game IDs, played-game/missing-data semantics, and a dated injury-status join; add future-row and OUT regression tests.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-NBA-INJURY](https://www.nba.com/players/injury-report)

#### D-03 — Name-based identity grouping changes the prop population

- **Class:** medium
- **Result:** Name grouping yields 339 qualifiers versus 336 in the stable-ID sensitivity diagnostic; 18 IDs have multiple name spellings. Luka Dončić (1629029) has played/inactive rows split across accented/unaccented names and changes qualifier behavior. The 336 figure is not an authoritative correction until missing-data semantics are decided.
- **Machine evidence:** `/analysis/props/identity`
- **Requested owner change / evidence needed:** Group by stable player ID, preserve name variants as aliases, and decide whether inactive/blank rows end a played-game window rather than silently dropping or qualifying them.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-NBA-BOX](https://cdn.nba.com/static/json/liveData/boxscore/boxscore_0022600383.json)

#### D-04 — Published parlay legs and the pooled rho do not establish the advertised same-game dependence model

- **Class:** high
- **Result:** All 5 selections reproduce, but 0/5 are same-player PTS/REB pairs; selection is same-team only and game_id is absent. Every row uses pooled rho=0.2526, independently reproduced from within-group z-scored raw PTS/REB Pearson input (n=6510), not strike-specific binary outcomes.
- **Machine evidence:** `/analysis/parlays`
- **Requested owner change / evidence needed:** Select explicit same-game legs with game/market IDs and estimate the dependence parameter for the actual binary strike outcomes on leakage-free training data; otherwise withhold rho-adjusted prices.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-NBA-BOX](https://cdn.nba.com/static/json/liveData/boxscore/boxscore_0022600383.json)

#### D-05 — Three-or-more-leg pricing labels the naive product as rho-adjusted

- **Class:** medium
- **Result:** Synthetic three-leg probe returns naive=0.729, rho_adjusted=0.729, rho=0.2526; no approximation warning is present in the returned pricing object.
- **Machine evidence:** `/analysis/parlays/three_leg_probe`
- **Requested owner change / evidence needed:** Return rho_adjusted=null with an explicit unsupported-leg-count flag for 3+ legs, or implement and validate the multivariate model.
- **Owner lane:** PR #138 owner

#### D-06 — Robustness/publication gates fail open

- **Class:** high
- **Result:** BH probe target=[True, False, True] versus step-up reference=[True, True, True]. critique() hard-codes multiple_testing pass and has no preregistration or walk-forward gate; 40 alternating PnLs [0.01,0.02] produce net=$0.6, z=18.973665961010276, publishable=True.
- **Machine evidence:** `/analysis/robustness`
- **Requested owner change / evidence needed:** Implement true BH step-up and fail closed on missing preregistration, multiple-testing, walk-forward, and freshness evidence; add the alternating-PnL and tied-pvalue counterexamples as tests.
- **Owner lane:** PR #138 owner

#### D-07 — Synthetic paper fills and settlement accept invalid economic inputs without official-result binding

- **Class:** high
- **Result:** A zero-price 10-contract YES fill costs $0.0 and synthetic YES settlement produces +$10.0 PnL. Negative prices/counts, arbitrary sides, and arbitrary results are accepted. push returns notional but leaves PnL=-0.035 after fees. These are synthetic probes, not executed trades.
- **Machine evidence:** `/analysis/paper`
- **Requested owner change / evidence needed:** Validate finite 0<price<1, positive integer contracts, yes/no sides and recognized results; bind settlement to official market/status/result IDs and define binary versus scalar/push behavior before use.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-KALSHI-SETTLEMENT](https://docs.kalshi.com/getting_started/market_settlement.md), [SRC-NBA-BOX](https://cdn.nba.com/static/json/liveData/boxscore/boxscore_0022600383.json)

#### D-08 — The latent order client sends an invalid time_in_force value

- **Class:** high
- **Result:** Fully stubbed capture shows POST /portfolio/events/orders with time_in_force='gtc'; the official enum is ['fill_or_kill', 'good_till_canceled', 'immediate_or_cancel']. No network or order was used, and no production caller was found.
- **Machine evidence:** `/analysis/paper/order_capture`
- **Requested owner change / evidence needed:** Use the exact official enum (good_till_canceled for GTC), validate the response/remaining_count, and keep the path disabled until an owned, capped, read-only-reviewed execution workflow exists.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-KALSHI-ORDER](https://docs.kalshi.com/api-reference/orders/create-order-v2)

#### D-09 — Portfolio execution/settlement documentation is not wired to the workflow

- **Class:** high
- **Result:** AST scan found 0 production calls to paper_fill/PaperLedger/settle/place_order; advertised ledger exists=False; multisport workflow contains fill/settlement calls=False. The workflow only tests/builds/commits snapshots. This is a latent documentation/wiring gap, not evidence that an order ran.
- **Machine evidence:** `/analysis/paper/production_call_sites`
- **Requested owner change / evidence needed:** Either implement an owned, explicitly dispatched, capped paper-only evaluation/append/settlement path with evidence, or remove the claims until it exists; never imply signed orders from the auth-check workflow.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-KALSHI-ORDER](https://docs.kalshi.com/api-reference/orders/create-order-v2)

#### D-10 — occurrence_datetime is used as trading close and materially changes time-price buckets

- **Class:** high
- **Result:** All 80 markets with both timestamps have close_time-occurrence_datetime values {'162000': 80} seconds (45 hours). Using actual close_time changes 6h n 1146→0, 24h 2554→0, 72h 2601→3960, and 168h 699→3032.
- **Machine evidence:** `/analysis/time_price`
- **Requested owner change / evidence needed:** Use the officially defined trading close_time (with revision history), keep occurrence/start time as a separate field, and regenerate all time-to-close claims from the corrected timestamp.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-KALSHI-LIFECYCLE](https://docs.kalshi.com/getting_started/market_lifecycle.md)

#### D-11 — Pooled autocorrelation and volatility are not elapsed-time normalized

- **Class:** medium
- **Result:** 10795 adjacent pairs span 293 distinct intervals; autocorr pools 10728 return pairs. Identical synthetic prices one second versus one hour apart both return -0.9919; raw 0.10 alternating moves over one versus 60 minutes produce identical bucket volatility=[{'bucket_hours': 168, 'n': 11, 'mean_abs': 0.1, 'stdev': 0.09959}].
- **Machine evidence:** `/analysis/time_price/elapsed_time_probe`
- **Requested owner change / evidence needed:** Stratify by observed sampling interval, use elapsed-time returns/volatility per minute, and avoid a single pooled fixed-interval interpretation across mixed cadences.
- **Owner lane:** PR #138 owner

#### D-12 — Missing auth credentials produce a successful SKIPPED workflow result

- **Class:** medium
- **Result:** Network-blocked, credential-free probe returned exit 0 with 'AUTH_CHECK: SKIPPED (KALSHI_KEY_ID and/or KALSHI_PRIVATE_KEY not configured)'. SKIPPED/exit 0 is not authentication success; the current PR #138 auth outcome remains unknown.
- **Machine evidence:** `/analysis/auth_probe`
- **Requested owner change / evidence needed:** Exit nonzero (or a distinct blocked status) when secrets are absent and require an explicit AUTH_CHECK: SUCCEEDED log tied to run ID, commit, and timestamp before reporting auth success.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-KALSHI-KEYS](https://docs.kalshi.com/getting_started/api_keys), [SRC-KALSHI-ENV](https://docs.kalshi.com/getting_started/api_environments)

#### D-13 — The Live view does not implement its advertised raw-history/topic/resolution/depth views

- **Class:** medium
- **Result:** Chart uses bucket means=True, raw series=False; ticker selectors=0; all-history/topic/resolution claims=True/True/True; resolution table=False, depth ladder=False.
- **Machine evidence:** `/analysis/ui`
- **Requested owner change / evidence needed:** Wire selectable raw timestamp/close histories and the advertised topic/resolution/depth data, or narrow the page text to the bucket aggregates actually rendered.
- **Owner lane:** PR #138 owner

#### D-14 — The props page claims a full auditable list but truncates both snapshot and rendering

- **Class:** low
- **Result:** Full qualifiers=339, published snapshot rows=100, browser slice=60; page claims full list=True. Displayed rows also lack player_id/game_id/market_ticker/slate_date/yes_bid/yes_ask fields.
- **Machine evidence:** `/analysis/ui`
- **Requested owner change / evidence needed:** Publish the complete snapshot or a documented paginated export with stable IDs and market joins; correct the full-list wording and add count reconciliation tests.
- **Owner lane:** PR #138 owner

#### D-15 — Registry evidence contains a stale desk-market count

- **Class:** low
- **Result:** Registry text claims 281 open NBA contracts while the pinned desk file has 167 market rows. The separate older board does reconcile to 1019 rows/44 topics generated 2026-12-17T03:21:28+00:00; VERIFIED is defined from committed snapshots, not fresh current metadata.
- **Machine evidence:** `/analysis/ui`
- **Requested owner change / evidence needed:** Generate registry evidence counts from the pinned files, record each snapshot timestamp, and rename current-looking VERIFIED labels to committed-snapshot verification unless a fresh fetch is joined.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-KALSHI-LIFECYCLE](https://docs.kalshi.com/getting_started/market_lifecycle.md)

#### D-16 — Historical tape timestamp conflicts prevent a unique print sequence

- **Class:** medium
- **Result:** The tape has 7720 prints, 7720 with fractional seconds, and 100 same-ticker/quoted_at groups with conflicting prices; study suppresses ambiguous points. Collector maps created_time to quoted_at at lines [936]. This is a provenance/data-quality finding, not proof of fabricated trades.
- **Machine evidence:** `/analysis/time_edge`
- **Requested owner change / evidence needed:** Preserve exchange trade IDs, raw timestamps and ingestion sequence; define duplicate/conflict resolution and verify completeness against public trade history before interpreting markouts.
- **Owner lane:** PR #135 owner
- **Sources:** [SRC-KALSHI-TRADES](https://docs.kalshi.com/api-reference/market/get-trades), [SRC-KALSHI-HISTORY](https://docs.kalshi.com/getting_started/historical_data)

#### D-17 — The fee implementation stops before documented account-level rounding/rebate mechanics

- **Class:** medium
- **Result:** The raw quadratic ceil-6dp probe matches (0.046431), but account-precision rounding fees, per-order rebate accumulation, and exact market/series multipliers are not modeled. Exact dollar impact is unverified without the specific account/market fee evidence.
- **Machine evidence:** `/analysis/paper/fee_probe`
- **Requested owner change / evidence needed:** Join exact series/market fee rules and account precision, model rounding/rebates per order, and reconcile simulated fees to official fee responses before calling PnL fee-complete.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-KALSHI-FEES](https://docs.kalshi.com/getting_started/fee_rounding.md), [SRC-KALSHI-FEE-SCHEDULE](https://kalshi.com/fee-schedule), [SRC-KALSHI-SERIES-FEES](https://docs.kalshi.com/api-reference/exchange/get-series-fee-changes.md)

### Independent passes (narrow scope)

#### P-01 — PR #135 historical arithmetic independently reproduces

- **Class:** info
- **Result:** Separate reference implementation exactly matches target and documented abstain: {'signals': 4, 'paired': 2, 'games': 1, 'continuation_cents': -13.5, 'without_best': None}. This validates arithmetic only, not executable quotes, causation, or forward profitability.
- **Machine evidence:** `/analysis/time_edge/reference_study`
- **Sources:** [SRC-KALSHI-TRADES](https://docs.kalshi.com/api-reference/market/get-trades)

#### P-02 — Pinned snapshot integrity and tape identity reproduce

- **Class:** info
- **Result:** All 46 pinned input hashes match; reviewed merge commits are ancestors. Tape blob set across base/PR #135/PR #138/input snapshot/analysis HEAD has 1 unique value(s): ['74abfe2a8f7fc46c1c86d147de5a14936041c74b']. No pinned audited file changed between the two main comparison commits.
- **Machine evidence:** `/integrity`

#### P-03 — Prop counts and displayed raw values independently reproduce

- **Class:** info
- **Result:** Raw rows=13954, eligible player-stat histories=441, positive qualifiers=339; independent full output equals audited=True and top100 equals published=True. Displayed CSV cells matched=1000/1000.
- **Machine evidence:** `/analysis/props`

#### P-04 — One official NBA box-score spot check matched

- **Class:** info
- **Result:** Separate external fetch of game 0022600383 matched Aaron Wiggins 2 PTS/0 REB/1 AST/11:18, ATL 122–DEN 115, final status and quarter sums. This is one-row/one-game verification, not blanket validation of all logs; the offline auditor does not rerun the fetch.
- **Machine evidence:** `/analysis/manual_observations/nba_box_sample`
- **Sources:** [SRC-NBA-BOX](https://cdn.nba.com/static/json/liveData/boxscore/boxscore_0022600383.json)

#### P-05 — Parlay selection and two-leg copula arithmetic reproduce

- **Class:** info
- **Result:** Selection exact=True for all 5 rows; maximum independent Simpson versus target two-leg copula absolute difference=2.390333268e-06. This numerical pass does not validate leg assignment or rho provenance.
- **Machine evidence:** `/analysis/parlays/copula_checks`

#### P-06 — Published raw-stat correlation arithmetic reproduces

- **Class:** info
- **Result:** Independent within-(player_id,team) z-score Pearson gives rho=0.2526, n=6510, groups=288, matching the published row. It remains raw-stat correlation, not binary strike dependence.
- **Machine evidence:** `/analysis/parlays/correlation_reproduction`

#### P-07 — Committed occurrence-based time-price arithmetic reproduces

- **Class:** info
- **Result:** Independent series load gives 68 series/10863 points; occurrence price and volatility buckets match target/published=True/True; pooled autocorr=-0.3123 on 10728 pairs matches target/published=-0.3123/-0.3123. The timestamp defect is separate.
- **Machine evidence:** `/analysis/time_price`

#### P-08 — Synthetic ledger hash chaining and tamper detection work

- **Class:** info
- **Result:** Independent chain valid before tamper=True; independent and target both detect tamper=True/True. No production ledger is implied.
- **Machine evidence:** `/analysis/paper/ledger_probe`

#### P-09 — Published hypothesis hashes match current canonical specs

- **Class:** info
- **Result:** Independent SHA-256 recomputation matches=True; build recomputes hashes=True. This does not prove pre-tip immutability.
- **Machine evidence:** `/analysis/robustness/frozen_hashes`

#### P-10 — Forward simulation's controlled price/cost/filter arithmetic passes

- **Class:** info
- **Result:** Valid book probe returns [{'ticker': 'A', 'signal': 15, 'jump': 10.0, 'entry': 30, 'yes': 53.0, 'no': 49.0, 'exit': 330, 'trend': 3.0, 'fade': -15.0}] with trend=3/fade=-15 as independently calculated; wide and thin simulations produce 0/0 trades. quote() retains wide/thin observations while simulate() rejects them, reconciled with the protocol rather than reported as a defect. Workflow uses public GETs and 90-day artifacts.
- **Machine evidence:** `/analysis/time_edge/forward_valid_probe`

#### P-11 — Existing audited unit suites pass

- **Class:** info
- **Result:** python3 -m unittest discover -s multisport/tests -v: pass (21 tests); python3 -m unittest tests.test_time_edge -v: pass (5 tests). These tests do not cover the counterexamples above.
- **Machine evidence:** `/analysis/existing_tests`

#### P-12 — Adversarial non-findings were explicitly reconciled

- **Class:** info
- **Result:** Desk candlestick point index 1 is close; time-price buckets are disjoint first-upper-bound buckets, not cumulative; both Kalshi demo hosts are officially supported; subsecond/conflicting timestamps are provenance concerns rather than proof of fabrication; quote retention versus simulate filtering is not called a defect.
- **Machine evidence:** `/analysis/non_findings`
- **Sources:** [SRC-KALSHI-ENV](https://docs.kalshi.com/getting_started/api_environments)

#### P-13 — Several uncertain labels are honestly exposed in the UI

- **Class:** info
- **Result:** All 11 sharp-move rows lack contemporaneous source links, but the app labels causes UNVERIFIED=True; DraftKings lines and NFL/NCAA game series are also labeled UNVERIFIED in the audited pages. Missing evidence remains missing.
- **Machine evidence:** `/analysis/ui`

### Missing evidence

#### M-01 — Current PR #138 authentication outcome is unverified

- **Class:** evidence-gap
- **Result:** Sanitized Actions log retrieval for run 50413584411 failed with GitHub HTTP 403 API rate limiting at 2026-12-19T00:01:56Z. No success/failure inference is made; connector enablement and historical auth_ok artifacts are not credentials validation.
- **Machine evidence:** `/analysis/manual_observations/actions_auth`
- **Requested owner change / evidence needed:** Provide a sanitized log with explicit AUTH_CHECK: SUCCEEDED, run ID, commit and timestamp; SKIPPED is insufficient.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-KALSHI-KEYS](https://docs.kalshi.com/getting_started/api_keys)

#### M-02 — No committed prospective Q1 quotes/report exists

- **Class:** evidence-gap
- **Result:** Committed forward quotes=False, report=False; workflow artifacts expire after 90 days. Forward performance is therefore unaudited even though controlled simulation arithmetic passes.
- **Machine evidence:** `/analysis/time_edge`
- **Requested owner change / evidence needed:** Attach an immutable prospective quotes/report snapshot with protocol hash, collection timestamps, errors and event-clustered holdout results.
- **Owner lane:** PR #135 owner

#### M-03 — Exact offered player-prop market/price/rule evidence is absent

- **Class:** evidence-gap
- **Result:** Current desk exact joins=0; historical board joins=5 are not live prices. No current DraftKings bet-slip price or live Kalshi market/API response was fetched.
- **Machine evidence:** `/analysis/props/market_join`
- **Requested owner change / evidence needed:** Add timestamped exact market/bet-slip responses and rule text joined by stable player/game/strike IDs.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-DK-PROPS](https://sportsbook.draftkings.com/page/nba-player-props), [SRC-KALSHI-LIFECYCLE](https://docs.kalshi.com/getting_started/market_lifecycle.md)

#### M-04 — As-of injury and played-game history cannot be reconstructed from displayed props

- **Class:** evidence-gap
- **Result:** Displayed rows lack slate/game dates and player IDs; the committed injury PDF was not independently re-read. Stable-ID snapshot associations do not prove what status was known before any historical game.
- **Machine evidence:** `/analysis/props/injury`
- **Requested owner change / evidence needed:** Preserve slate/as-of timestamps, stable IDs, injury PDF hash/revision and played/inactive semantics for each screened row.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-NBA-INJURY](https://www.nba.com/players/injury-report)

#### M-05 — Pre-tip preregistration and walk-forward evidence is absent

- **Class:** evidence-gap
- **Result:** Current-spec hashes match, but no immutable pre-tip timestamp, prospective settled-trade ledger, walk-forward input, or strike-specific binary dependence study was found.
- **Machine evidence:** `/analysis/robustness`
- **Requested owner change / evidence needed:** Supply timestamped frozen specs before data/tips, versioned training/holdout splits, and settled official-result evidence.
- **Owner lane:** PR #138 owner

#### M-06 — No production paper fill/settlement ledger evidence exists

- **Class:** evidence-gap
- **Result:** Advertised ledger exists=False; no production call sites were found. Synthetic ledger and settlement probes are not account history.
- **Machine evidence:** `/analysis/paper`
- **Requested owner change / evidence needed:** If paper trading is claimed, provide the append-only ledger, signal/spec hashes, official result IDs, fee evidence and independent chain verification.
- **Owner lane:** PR #138 owner

#### M-07 — Sharp-move catalysts lack contemporaneous official evidence

- **Class:** evidence-gap
- **Result:** 11 sharp moves have 0 contemporaneous source links. UNVERIFIED labels are appropriate; no causal story is supported.
- **Machine evidence:** `/analysis/ui`
- **Requested owner change / evidence needed:** Join timestamped official game/injury/market artifacts inside each move window, or leave cause null/UNVERIFIED.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-NBA-INJURY](https://www.nba.com/players/injury-report)

#### M-08 — Committed VERIFIED snapshots are not current live verification

- **Class:** evidence-gap
- **Result:** Registry explicitly uses committed snapshots; desk has 167 rows and the older board was generated 2026-12-17T03:21:28+00:00. No fresh competition metadata, close_time revision, finalized state or result was fetched.
- **Machine evidence:** `/analysis/ui`
- **Requested owner change / evidence needed:** Record a fresh public GET response and retrieval timestamp before using VERIFIED as a current/live claim.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-KALSHI-LIFECYCLE](https://docs.kalshi.com/getting_started/market_lifecycle.md)

#### M-09 — Official NBA log verification is only a spot check

- **Class:** evidence-gap
- **Result:** One official box score matched; all 13,954 committed rows were not independently re-fetched. URL presence and matching displayed last-10 cells do not prove source completeness or accuracy.
- **Machine evidence:** `/analysis/manual_observations/nba_box_sample`
- **Requested owner change / evidence needed:** Retain official response hashes and verification status per game; expand independent box-score checks before calling the full log verified.
- **Owner lane:** shared nbaref owner
- **Sources:** [SRC-NBA-BOX](https://cdn.nba.com/static/json/liveData/boxscore/boxscore_0022600383.json)

#### M-10 — External connector state is not audit evidence

- **Class:** evidence-gap
- **Result:** Eight named connectors reported enabled and GitHub reported unsupported during tool discovery; no connector objects were read or written and no connector credentials were validated.
- **Machine evidence:** `/analysis/manual_observations/connectors`
- **Requested owner change / evidence needed:** Use only explicitly authorized, relevant source objects with recorded IDs and timestamps; do not treat enablement as verification.
- **Owner lane:** shared owner

### Unverified official rules

#### U-01 — Exact DraftKings offered player-prop rules remain unverified

- **Class:** unverified-rule
- **Result:** General pages support push-not-win/loss language and official-box-score participation, but the fetched general page was West Virginia-specific and market/bet-slip language can control. No exact offered player line/price/rule was joined.
- **Machine evidence:** `/analysis/manual_observations/official_rule_reviews`
- **Requested owner change / evidence needed:** Retrieve the exact event/market/bet-slip rules for equality, participation, injury, voiding and settlement.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-DK-GENERAL](https://sportsbook.draftkings.com/help/general-betting-rules/general-rules), [SRC-DK-BASKETBALL](https://sportsbook.draftkings.com/help/sport-rules/basketball), [SRC-DK-PROPS](https://sportsbook.draftkings.com/page/nba-player-props)

#### U-02 — Exact Kalshi fee amounts for any proposed order remain unverified

- **Class:** unverified-rule
- **Result:** Official rounding mechanics are documented, but exact market/series multipliers, account precision and rebates were not joined to a current order/market response.
- **Machine evidence:** `/analysis/paper/fee_probe`
- **Requested owner change / evidence needed:** Fetch public series/market fee data and account-specific precision through an authorized read-only path; never infer exact fees from the quadratic alone.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-KALSHI-FEES](https://docs.kalshi.com/getting_started/fee_rounding.md), [SRC-KALSHI-FEE-SCHEDULE](https://kalshi.com/fee-schedule), [SRC-KALSHI-SERIES-FEES](https://docs.kalshi.com/api-reference/exchange/get-series-fee-changes.md)

#### U-03 — Current offered Kalshi rules, prices and lifecycle states remain unverified

- **Class:** unverified-rule
- **Result:** Committed X+ prop rules show why >= may be valid for those snapshot markets; they do not establish current rules or prices. Official docs say close_time may move and finalized is terminal, but no current ticker state was fetched.
- **Machine evidence:** `/analysis/props/market_join`
- **Requested owner change / evidence needed:** Join current public market/rule/response snapshots by ticker and retrieval time; inspect remaining_count after any future authorized order, though none is requested here.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-KALSHI-LIFECYCLE](https://docs.kalshi.com/getting_started/market_lifecycle.md), [SRC-KALSHI-ORDER](https://docs.kalshi.com/api-reference/orders/create-order-v2)

#### U-04 — Tape conflict ordering and completeness remain unresolved

- **Class:** unverified-rule
- **Result:** Official docs identify trades_created_ts as trade fill time and created_time as a trade timestamp, but do not resolve this tape's 100 conflicting same-ticker/timestamp groups, fractional-second ordering, or live/historical completeness.
- **Machine evidence:** `/analysis/time_edge`
- **Requested owner change / evidence needed:** Obtain raw trade IDs/public trade history and document exchange/collector ordering and duplicate semantics; do not infer fabrication.
- **Owner lane:** PR #135 owner
- **Sources:** [SRC-KALSHI-TRADES](https://docs.kalshi.com/api-reference/market/get-trades), [SRC-KALSHI-HISTORY](https://docs.kalshi.com/getting_started/historical_data)

#### U-05 — Generic push/scalar settlement mapping is not established for the synthetic engine

- **Class:** unverified-rule
- **Result:** Official binary YES/NO winners receive $1 per contract and scalar settlement differs. The engine's generic push branch and arbitrary result strings have no official market/result binding; no exact scalar or market-specific push rule was joined.
- **Machine evidence:** `/analysis/paper`
- **Requested owner change / evidence needed:** Define settlement per official market type/result and reject unsupported results rather than applying a generic push payout.
- **Owner lane:** PR #138 owner
- **Sources:** [SRC-KALSHI-SETTLEMENT](https://docs.kalshi.com/getting_started/market_settlement.md)

## Requested changes logged for owners

No audited implementation was edited in this lane. These are requests, not applied fixes.

| Finding | Owner | Request |
|---|---|---|
| D-01 | PR #138 owner | Join every candidate to market/event ticker, game ID, slate date, exact strike and rules, and timestamped bid/ask. Define equality/push behavior per offered market before claiming a 9/10 edge; label historical board joins as non-current. |
| D-02 | PR #138 owner | Add an explicit as-of timestamp, stable player/game IDs, played-game/missing-data semantics, and a dated injury-status join; add future-row and OUT regression tests. |
| D-03 | PR #138 owner | Group by stable player ID, preserve name variants as aliases, and decide whether inactive/blank rows end a played-game window rather than silently dropping or qualifying them. |
| D-04 | PR #138 owner | Select explicit same-game legs with game/market IDs and estimate the dependence parameter for the actual binary strike outcomes on leakage-free training data; otherwise withhold rho-adjusted prices. |
| D-05 | PR #138 owner | Return rho_adjusted=null with an explicit unsupported-leg-count flag for 3+ legs, or implement and validate the multivariate model. |
| D-06 | PR #138 owner | Implement true BH step-up and fail closed on missing preregistration, multiple-testing, walk-forward, and freshness evidence; add the alternating-PnL and tied-pvalue counterexamples as tests. |
| D-07 | PR #138 owner | Validate finite 0<price<1, positive integer contracts, yes/no sides and recognized results; bind settlement to official market/status/result IDs and define binary versus scalar/push behavior before use. |
| D-08 | PR #138 owner | Use the exact official enum (good_till_canceled for GTC), validate the response/remaining_count, and keep the path disabled until an owned, capped, read-only-reviewed execution workflow exists. |
| D-09 | PR #138 owner | Either implement an owned, explicitly dispatched, capped paper-only evaluation/append/settlement path with evidence, or remove the claims until it exists; never imply signed orders from the auth-check workflow. |
| D-10 | PR #138 owner | Use the officially defined trading close_time (with revision history), keep occurrence/start time as a separate field, and regenerate all time-to-close claims from the corrected timestamp. |
| D-11 | PR #138 owner | Stratify by observed sampling interval, use elapsed-time returns/volatility per minute, and avoid a single pooled fixed-interval interpretation across mixed cadences. |
| D-12 | PR #138 owner | Exit nonzero (or a distinct blocked status) when secrets are absent and require an explicit AUTH_CHECK: SUCCEEDED log tied to run ID, commit, and timestamp before reporting auth success. |
| D-13 | PR #138 owner | Wire selectable raw timestamp/close histories and the advertised topic/resolution/depth data, or narrow the page text to the bucket aggregates actually rendered. |
| D-14 | PR #138 owner | Publish the complete snapshot or a documented paginated export with stable IDs and market joins; correct the full-list wording and add count reconciliation tests. |
| D-15 | PR #138 owner | Generate registry evidence counts from the pinned files, record each snapshot timestamp, and rename current-looking VERIFIED labels to committed-snapshot verification unless a fresh fetch is joined. |
| D-16 | PR #135 owner | Preserve exchange trade IDs, raw timestamps and ingestion sequence; define duplicate/conflict resolution and verify completeness against public trade history before interpreting markouts. |
| D-17 | PR #138 owner | Join exact series/market fee rules and account precision, model rounding/rebates per order, and reconcile simulated fees to official fee responses before calling PnL fee-complete. |
| M-01 | PR #138 owner | Provide a sanitized log with explicit AUTH_CHECK: SUCCEEDED, run ID, commit and timestamp; SKIPPED is insufficient. |
| M-02 | PR #135 owner | Attach an immutable prospective quotes/report snapshot with protocol hash, collection timestamps, errors and event-clustered holdout results. |
| M-03 | PR #138 owner | Add timestamped exact market/bet-slip responses and rule text joined by stable player/game/strike IDs. |
| M-04 | PR #138 owner | Preserve slate/as-of timestamps, stable IDs, injury PDF hash/revision and played/inactive semantics for each screened row. |
| M-05 | PR #138 owner | Supply timestamped frozen specs before data/tips, versioned training/holdout splits, and settled official-result evidence. |
| M-06 | PR #138 owner | If paper trading is claimed, provide the append-only ledger, signal/spec hashes, official result IDs, fee evidence and independent chain verification. |
| M-07 | PR #138 owner | Join timestamped official game/injury/market artifacts inside each move window, or leave cause null/UNVERIFIED. |
| M-08 | PR #138 owner | Record a fresh public GET response and retrieval timestamp before using VERIFIED as a current/live claim. |
| M-09 | shared nbaref owner | Retain official response hashes and verification status per game; expand independent box-score checks before calling the full log verified. |
| M-10 | shared owner | Use only explicitly authorized, relevant source objects with recorded IDs and timestamps; do not treat enablement as verification. |
| U-01 | PR #138 owner | Retrieve the exact event/market/bet-slip rules for equality, participation, injury, voiding and settlement. |
| U-02 | PR #138 owner | Fetch public series/market fee data and account-specific precision through an authorized read-only path; never infer exact fees from the quadratic alone. |
| U-03 | PR #138 owner | Join current public market/rule/response snapshots by ticker and retrieval time; inspect remaining_count after any future authorized order, though none is requested here. |
| U-04 | PR #135 owner | Obtain raw trade IDs/public trade history and document exchange/collector ordering and duplicate semantics; do not infer fabrication. |
| U-05 | PR #138 owner | Define settlement per official market type/result and reject unsupported results rather than applying a generic push payout. |

## Existing test execution

| Command | Result | Tests |
|---|---|---:|
| `python3 -m unittest discover -s multisport/tests -v` | pass | 21 |
| `python3 -m unittest tests.test_time_edge -v` | pass | 5 |

The new independent regression suite is run separately with `python3 -m unittest tests.test_independent_audit -v`. Passing legacy tests do not negate the synthetic counterexamples.

## External source register

External pages were reviewed on 2026-12-18/19. They are evidence about documented rules or the single stated spot check, not live responses rerun by this tool.

| ID | Official/source URL | Use | Limit |
|---|---|---|---|
| SRC-KALSHI-ENV | [https://docs.kalshi.com/getting_started/api_environments](https://docs.kalshi.com/getting_started/api_environments) | Both documented demo hosts are supported; demo/prod credentials are separate. | Documentation review, not a credential test. |
| SRC-KALSHI-KEYS | [https://docs.kalshi.com/getting_started/api_keys](https://docs.kalshi.com/getting_started/api_keys) | Signature pre-image and timestamp tolerance. | No key or signature was generated for a live request. |
| SRC-KALSHI-ORDER | [https://docs.kalshi.com/api-reference/orders/create-order-v2](https://docs.kalshi.com/api-reference/orders/create-order-v2) | V2 order path and time_in_force enum; HTTP 201 is acceptance, not proof of a resting order. | No order was sent. |
| SRC-KALSHI-LIFECYCLE | [https://docs.kalshi.com/getting_started/market_lifecycle.md](https://docs.kalshi.com/getting_started/market_lifecycle.md) | close_time is trading stop and may move; finalized is terminal. | No current market state was fetched. |
| SRC-KALSHI-SETTLEMENT | [https://docs.kalshi.com/getting_started/market_settlement.md](https://docs.kalshi.com/getting_started/market_settlement.md) | Binary YES/NO and scalar settlement are different. | No official result was joined to a synthetic fill. |
| SRC-KALSHI-FEES | [https://docs.kalshi.com/getting_started/fee_rounding.md](https://docs.kalshi.com/getting_started/fee_rounding.md) | Trade-fee ceil-6dp is followed by account-precision rounding/rebate mechanics. | Exact market/series multipliers and account precision remain unjoined. |
| SRC-KALSHI-FEE-SCHEDULE | [https://kalshi.com/fee-schedule](https://kalshi.com/fee-schedule) | Official fee schedule starting point. | No current fee quote was obtained. |
| SRC-KALSHI-SERIES-FEES | [https://docs.kalshi.com/api-reference/exchange/get-series-fee-changes.md](https://docs.kalshi.com/api-reference/exchange/get-series-fee-changes.md) | Series fee changes require exact series/market evidence. | No current series fee response was fetched. |
| SRC-KALSHI-TRADES | [https://docs.kalshi.com/api-reference/market/get-trades](https://docs.kalshi.com/api-reference/market/get-trades) | Trade object contains created_time; min_ts/max_ts use seconds. | Does not resolve this tape's duplicate-timestamp conflicts. |
| SRC-KALSHI-HISTORY | [https://docs.kalshi.com/getting_started/historical_data](https://docs.kalshi.com/getting_started/historical_data) | trades_created_ts is documented as trade fill time; live/historical tiers differ. | Does not establish tape completeness or conflict ordering. |
| SRC-DK-GENERAL | [https://sportsbook.draftkings.com/help/general-betting-rules/general-rules](https://sportsbook.draftkings.com/help/general-betting-rules/general-rules) | General push and participation language; fetched page was West Virginia-specific. | Exact offered player-prop/bet-slip rules were not joined. |
| SRC-DK-BASKETBALL | [https://sportsbook.draftkings.com/help/sport-rules/basketball](https://sportsbook.draftkings.com/help/sport-rules/basketball) | Basketball participation, official statistics, injury/void rules. | Market-specific language can control. |
| SRC-DK-PROPS | [https://sportsbook.draftkings.com/page/nba-player-props](https://sportsbook.draftkings.com/page/nba-player-props) | Categories/event links were retrieved. | No usable player line/price join was extracted. |
| SRC-NBA-INJURY | [https://www.nba.com/players/injury-report](https://www.nba.com/players/injury-report) | Official injury-report page and update cadence. | The committed PDF snapshot was not independently re-read. |
| SRC-NBA-BOX | [https://cdn.nba.com/static/json/liveData/boxscore/boxscore_0022600383.json](https://cdn.nba.com/static/json/liveData/boxscore/boxscore_0022600383.json) | One official sample matched Aaron Wiggins and ATL/DEN final/quarter scores. | One game is not blanket verification of all 13,954 rows. |

## Reproduce

```bash
python3 tools/independent_audit.py
python3 tools/independent_audit.py --check
python3 tools/independent_audit.py --current-status
python3 -m unittest tests.test_independent_audit -v
python3 -m unittest discover -s multisport/tests -v
python3 -m unittest tests.test_time_edge -v
```

`--check` is read-only and fails on pinned snapshot/commit drift or evidence mismatch. `--current-status` separately reports current-worktree drift without relabeling historical evidence. Full numerical details, all 293 sampling intervals, conflict examples, identity diagnostics, synthetic outputs, and test statuses are in `evidence.json`.
