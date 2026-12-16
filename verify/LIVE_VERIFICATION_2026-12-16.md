# Live official-source verification — 2026-12-16 (session `arena/6d1d3025-zencoryx2`)

**Why this report exists.** Every prior session logged that `nba.com`, `official.nba.com`,
`ak-static.cms.nba.com` and the Kalshi DEMO API are unreachable from the authoring sandbox
(curl exit 35 / HTTP 000), so committed data could only be checked for *internal* consistency,
never against the live official pages. This session's web-fetch tool **can** reach those hosts.
Everything below was fetched live on 2026-12-16 between 16:00–16:15 UTC and compared against the
committed files on `main` (`5037389` at the start of this audit).

Nothing in this report is inferred. Where a value could not be confirmed it is marked
**UNVERIFIED** and left out of any claim.

## 1. What was fetched live

| # | Official URL | Result |
|---|---|---|
| L-1 | `https://www.nba.com/schedule?date=2026-12-16` | 200 — 13 games, all 13 game IDs confirmed |
| L-2 | `https://www.nba.com/schedule?date=2026-12-14` | 200 — 11 games, box scores final |
| L-3 | `https://www.nba.com/game/den-vs-por-0022600367` (+ `/box-score`) | 200 — **Final, DEN 120–POR 111** |
| L-4 | `https://www.nba.com/game/den-vs-por-0022600367/box-score` | 200 — box score rendered |
| L-5 | `https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates=20261215` | 200 — DEN Q 24/32/34/30=120, POR 26/19/28/38=111, `STATUS_FINAL` |
| L-6 | `https://www.nba.com/players/injury-report` (canonical index) | 200 — revisions **12:00 AM → 11:00 AM ET** (45 timestamped links); the committed raw snapshot `data/nba/raw/official_injury_page.html` (15:52Z) already had 13 revisions through 03:00 AM |
| L-7 | `https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-12-16_11_00AM.pdf` | 200 — parsed live, includes rows absent at 01:30 |
| L-8 | `https://external-api.demo.kalshi.co/trade-api/v2/events?series_ticker=KXNBAGAME&status=open&limit=200` | 200 — 31 open NBA game events |
| L-9 | `https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=settled&limit=100` | 200 — settled rows present |
| L-10 | `https://www.nba.com/game/tor-vs-cha-0022600355` | 200 — TOR@CHA Dec 14 official ID resolves |
| L-11 | `https://www.nba.com/game/bkn-vs-det-0022600356` | 200 — BKN@DET Dec 14 official ID resolves |
| L-12 | `https://www.nba.com/game/atl-vs-phx-0022600363` | 200 — ATL@PHX Dec 14 official ID resolves |
| L-13 | `https://zencoryx2-demo-relay-vercx.vercel.app/api/demo?action=health` | Vercel login page (Deployment Protection) |
| L-14 | `https://zencoryx2-demo-relay.vercel.app/api/demo?action=health` | fetch failed (no route / no alias) |

## 2. Line-by-line cross-check vs committed data

### 2.1 Schedule (Dec 16) — **matches**

`data/schedule_rolling_slate.json` lists 13 games for 2026-12-16. Compared one by one with L-1
(team pair **and** game ID):

| Game ID | Matchup | Committed | Official (L-1) | Verdict |
|---|---|---|---|---|
| 0022600368 | WAS @ BOS | SCHEDULED | 7:00 PM ET | MATCH |
| 0022600369 | LAC @ CHA | SCHEDULED | 7:00 PM ET | MATCH |
| 0022600370 | PHX @ DET | SCHEDULED | 7:00 PM ET | MATCH |
| 0022600371 | GSW @ IND | SCHEDULED | 7:00 PM ET | MATCH |
| 0022600372 | CLE @ ORL | SCHEDULED | 7:00 PM ET | MATCH |
| 0022600373 | DAL @ BKN | SCHEDULED | 7:30 PM ET | MATCH |
| 0022600374 | SAS @ TOR | SCHEDULED | 7:30 PM ET | MATCH |
| 0022600375 | UTA @ CHI | SCHEDULED | 8:00 PM ET | MATCH |
| 0022600376 | MIA @ MEM | SCHEDULED | 8:00 PM ET | MATCH |
| 0022600377 | NYK @ NOP | SCHEDULED | 8:00 PM ET | MATCH |
| 0022600378 | SAC @ OKC | SCHEDULED | 8:00 PM ET | MATCH |
| 0022600379 | MIL @ HOU | SCHEDULED | 8:30 PM ET | MATCH |
| 0022600380 | LAL @ MIN | SCHEDULED | 9:30 PM ET | MATCH |

### 2.2 `DEN@POR` (0022600367) — **committed result row is stale (already F-21)**

| Field | Committed (`data/game_results.json`, 06:50Z) | Live official |
|---|---|---|
| status | `IN_PROGRESS` | **FINAL** (L-3, L-5) |
| final | null | **DEN 120, POR 111** |
| quarters | null | **DEN 24/32/34/30, POR 26/19/28/38** (L-5; sums check: 120, 111) |
| source URL | `…/den-vs-por-0022600367/box-score` | resolves (L-4) |

This is the **same** finding already published as F-21 on `review.html`; it is not counted as new.
The consequence is real and worth stating plainly: the root results feed still blocks settlement of
any sealed projection on that game, hours after the official final existed. Root data was **not**
edited here — `tests/test_nba_lab.py:50` and `mission/tests/test_mission.py:147` pin
`verified_finals == 5` on the committed snapshot, so changing the row also requires updating two
other sessions' test expectations and the mission ledger. Logged as **F-21 (open, unchanged)**.

### 2.3 Dec 14 slate — **7 of 11 rows use non-official IDs/sources (new: F-46)**

| Matchup | Committed game_id | Committed source | Official ID (from repo's own `nbaref/data/schedule.json`, confirmed on nba.com/game) |
|---|---|---|---|
| TOR @ CHA | `cbss-20261214-TORCHA` | cbssports.com | **0022600355** (L-10) |
| BKN @ DET | `cbss-20261214-BKNDET` | cbssports.com | **0022600356** (L-11) |
| MIA @ CHI | `cbss-20261214-MIACHI` | cbssports.com | **0022600359** |
| MIL @ DAL | `cbss-20261214-MILDAL` | cbssports.com | **0022600360** |
| GSW @ MEM | `cbss-20261214-GSWMEM` | cbssports.com | **0022600361** |
| NYK @ HOU | `cbss-20261214-NYKHOU` | cbssports.com | **0022600362** |
| ATL @ PHX | `cbss-20261214-ATLPHX` | cbssports.com | **0022600363** (L-12) |

The other four Dec 14 rows (PHI@ORL, WAS@BOS, MIN@UTA, NOP@LAL) already carry official IDs, and
their scores/quarters in `data/game_results.json` match the official box scores. F-46 is new.

### 2.4 Injury report archive — **stuck on 01:30 AM ET; bug found and fixed (F-43, F-44)**

Live index (L-6) lists today's revisions from **12:00 a.m. ET through 11:00 a.m. ET** (45 PDFs).
**Every** committed injury artifact (`data/injury_reports/*.json`,
`data/live-capture/nba_injury_latest.json`, `mission/content.json`) reports the newest revision as
**2026-12-16 01:30 AM ET**.

Concrete delta against the live 11:00 AM PDF (L-7): **`Curry, Stephen` (GSW) — Questionable,
Right Elbow Inflammation / Soreness** appears at 11:00 AM and is **absent** from the archived
01:30 AM rows (the 01:30 GSW block lists only Butler III, Green, Moody, Porzingis). Nine other
spot-checked players (Kuzma, White, Pritchard, Martin, Larsson, Grimes, Irving, Duren, Haliburton)
matched status between 01:30 and 11:00.

Root cause (verified by reading the code and running its logic):

1. `pipeline/live_capture.py` picked the day's "latest two" reports with
   `sorted({t for d, t in found ...})[-2:]` where `t` is a 12-hour token like `01_30AM`.
   Lexicographic order puts `12_30AM`/`12_45AM` **last**, not first — reproduced:
   `sorted([...])[-2:] == ['12_30AM', '12_45AM']`, while chronological order is
   `['12_00PM', '12_15PM']` / `['11_00AM', '11_15AM']`.
2. When the index page yielded no links (the short URL `official.nba.com/nba-injury-report/` is a
   redirect to `www.nba.com/players/injury-report`, and the runner got a 200 with no PDF links on
   some attempts) the code fell back to a hard-coded `("2026-12-16", "01_30AM")` **silently** —
   the metadata did not say it was a fallback.
3. `tools/nba_sync.py` used `Injury-Report_[0-9-]+_[0-9]+[AP]M\.pdf`, which matches **0** links
   on the real page (actual shape `Injury-Report_2026-12-16_11_00AM.pdf`); its gate printed
   "0 PDF link(s) on https://official.nba.com/nba-injury-report/" every run (`data/nba/gates.json`).

### 2.5 Kalshi DEMO API — **matches**

Live `GET /events?series_ticker=KXNBAGAME&status=open&limit=200` (L-8) returns **31 open NBA
game events**; `mission/data/live_snapshot.json` (fetched 15:57:30Z) holds **31 events / 62
markets** — identical count, and the event-ticker set matches (`26DEC16`×13, `26DEC18`×12,
`26DEC19`×4, `26DEC20`×1, `26DEC21`×1). Live settled query (L-9) reproduces the known exchange
anomaly F-41: `KXNBAGAME-26DEC17PORIND-IND` → `result: yes`, `settlement_ts 2026-12-15T01:17:41Z`,
days before the Dec 17 tip. Demo settlement is still not ground truth; the code already treats it
as a cross-check only.

### 2.6 Vercel relay — **unreachable, URL mismatch, quota-blocked (F-45)**

* Vercel connector `get_project` (team `vercx`, `prj_rlndvtoANjIkOchofNxzmHgcrZko`) shows
  `ssoProtection: {deploymentType: "all_except_custom_domains"}` and **no custom domain**, so
  every `*.vercel.app` URL — including the READY previews — answers with a Vercel login page
  (L-13). An anonymous browser cannot read the relay at all today.
* `list_deployments` shows all recent builds `ERROR` with
  `should NOT have additional property 'note'`; the two READY deployments are both on an old
  preview branch (`arena/63359614`), and there is **no READY production deployment**.
* The site banner (`tools/build_site.py:159`) documents
  `https://zencoryx2-demo-relay.vercel.app/api/demo?action=health`; the project's production
  alias is `zencoryx2-demo-relay-vercx.vercel.app` (L-14 fails).
* A fresh production deployment from this session was attempted and **refused by Vercel**:
  HTTP 402 `api-deployments-free-per-day` — "Resource is limited - try again in 24 hours (more
  than 100)". The quota was exhausted by the many parallel sessions.

## 3. Code changes made in this session

| File | Change |
|---|---|
| `pipeline/live_capture.py` | Added `revision_minutes()` (chronological minutes), `select_injury_picks()` (chronological, date-aware), fallback index page `www.nba.com/players/injury-report`; metadata now records `index_attempts`, `index_page_retrieved_at_utc`, `fallback_revision_used`, `fallback_pdf_url`. |
| `tools/nba_sync.py` | Added `_injury_link_sort_key()`; regex accepts `Injury-Report_YYYY-MM-DD_HH_MM[AP]M.pdf` (legacy shape kept); falls back to the canonical index page when the short URL has no PDF links. |
| `tests/test_injury_index.py` | 10 new offline regression tests (ordering, PM wrap, date selection, empty page, the committed raw official page, regex before/after). |
| `review.html` | Appended flag rows F-43…F-47 (this report is the evidence column). |
| `verify/LIVE_VERIFICATION_2026-12-16.md` | This report. |

**Not changed on purpose:** shared root data (`data/game_results.json`,
`data/schedule_rolling_slate.json`, `data/injury_reports/*`) — other sessions' tests and the
mission ledger pin the current snapshot; and workflow credential files, which are being edited by
several open PRs (#72/#73/#76/#80) at the same time.

## 4. Flagged for Review (no inferred values)

| ID | Item | Status |
|---|---|---|
| F-21 | `DEN@POR` result row still `IN_PROGRESS` while official final is DEN 120–POR 111 | **open** (pre-existing, reconfirmed live) |
| F-41 | Kalshi DEMO settles future games early (26DEC17PORIND `yes` on Dec 15) | **open / mitigated in code** (reconfirmed live) |
| F-43 | Injury archive stuck on 01:30 AM; lexicographic sort + silent fallback | **fixed in code**, data corrects on next capture run |
| F-44 | `nba_sync` injury regex matched 0 real links | **fixed in code** |
| F-45 | Relay unreachable (Deployment Protection), URL mismatch, deploy blocked by 402 quota | **open** (operator action) |
| F-46 | 7 Dec 14 slate rows use CBS synthetic ids instead of official NBA ids | **open** (data repair needs re-verification) |
| F-47 | Five secret names referenced for one Kalshi demo credential pair | **open** (workflow owners) |

## 5. Verification commands run

```
python3 -m unittest tests.test_injury_index -v   # 10 tests OK
python3 -m unittest discover -s tests            # 115 tests: 111 OK, 1 skipped, 3 errors (pytest missing in this sandbox only; CI installs it)
python3 -m unittest discover -s mission/tests    # 16 OK
python3 scripts/validate_site.py                 # 10 pages, provenance, ledger, secret scan: ALL PASS
python3 tools/check_site.py                      # 13 pages, 0 failures
git diff --check                                 # clean
```

## 6. Questions for the operator

1. **Rotate the chat-exposed Kalshi demo key**, then set **one** canonical secret pair and tell
   which name the workflows should read (`KALSHI_API_KEY_ID`/`KALSHI_PRIVATE_KEY` is what three
   workflows already use).
2. **Relay**: should `zencoryx2-demo-relay` be publicly reachable? If yes, the production alias
   needs a custom domain or Deployment Protection must be relaxed; if no, the banner on
   `portfolio.html` should be removed rather than pointing at a dead URL. Also the daily
   deployment quota has to reset before any deploy can succeed.
3. **`DEN@POR`**: approve updating `data/game_results.json` to the official final and adjusting
   the two pinned test expectations (`verified_finals` 5 → 6, `unsettled_rows` 1 → 0)?
4. **Injury archiving cadence**: 45 revisions/day exist. Should the workflow archive every
   revision of the day (large), or only the latest two per run (current design)?
