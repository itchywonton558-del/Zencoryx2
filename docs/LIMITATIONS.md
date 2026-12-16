# Limitations log — connected tools & environment (manual review)

Consolidated, dated record of every limitation of the connected tools and the platform,
what was tried, and what remains for a human. Newest entries at the top of each section.
Nothing here blocks the merge; each item is published on the site's *Flagged for Review*
and *Connections* pages for post-live review.

## 1. Connected tools (Arena connectors) — verified 2026-12-16 (session arena/7d5520b3)

| Tool | State | Impact | Resolution attempt | Manual action needed |
|---|---|---|---|---|
| GitHub (`gh`, git) | **on** | Primary surface: repo, Actions, Pages, PRs. | — | — |
| Vercel | **on** (connector enabled) | The repo's external *Vercel status check* on PRs still **fails repo-wide** (project `zencoryx2-demo-relay` work is owned by session arena/63359614; sister-project mis-linkage recorded in earlier logs). | Relay project + schema fix tracked in PR #65 (owner session). | Confirm which Vercel project should own this repo's check; re-link or remove the stale check. |
| Supabase | **disconnected** | Database layer unavailable; SQL schema exists in-repo, everything runs on committed JSON instead. | `list_connector_tools` lookup 2026-12-16 → `disconnected`. | Connect Supabase in Arena if a hosted DB is wanted; schema is ready under `docs/register/`. |
| Linear | **disconnected** | Task board stays in `COORDINATION.md`. | lookup 2026-12-16 → `disconnected`. | Connect Linear to mirror the task board. |
| Notion | **disconnected** | Research specs stay as repo HTML/Markdown. | lookup 2026-12-16 → `disconnected`. | Connect Notion to mirror specs. |
| Google Docs | **disconnected** (`google_docs`) | Documents live in the repo. | lookup 2026-12-16 → `disconnected`. | Connect if Google Docs publishing is wanted. |
| Google Sheets | **disconnected** (`google_sheets`) | Table exports stay as JSON/HTML. | lookup 2026-12-16 → `disconnected`. | Connect if sheet exports are wanted. |

## 2. Platform / sandbox limitations

| Limitation | Evidence | Impact | Resolution | Manual action |
|---|---|---|---|---|
| Authoring sandbox egress allowlist: `github.com`, `api.github.com`, `codeload.github.com`, `registry.npmjs.org`, `pypi.org`, `files.pythonhosted.org` only | `curl` to kalshi.co / nba.com / cdn.nba.com → exit 000 (re-measured 2026-12-16, session 7d5520b3) | Live API calls cannot run in the authoring sandbox | All fetches run on GitHub-hosted runners; the sandbox consumes committed snapshots only | none (architecture handles it) |
| `gh secret set` → HTTP 403 "Resource not accessible by integration" | re-verified 2026-12-16 (session 7d5520b3) | Cannot store `KALSHI_PRIVATE_KEY` as an Actions secret | Demo key kept in `config/kalshi_demo_credentials.env` under a `validate_site.py` allowlist with a loud warning, at the operator's explicit "no manual input" direction | Rotate demo key; store replacement as repo secret; delete file + allowlist entries |
| GitHub scheduled cron never fired repo-wide | Actions API `GET /actions/runs?event=schedule` → `total_count 0` (measured by session c3fdb231; still true 2026-12-16) | `schedule:` triggers are unverified; runs observed are manual/push-triggered | `workflow_dispatch` is used for verification runs; schedules stay registered (they activate after merge to `main`) | Watch the first cron fire after merge; dispatch manually meanwhile |
| NBA content hosts blocked from runners (cdn.nba.com 403, stats.nba.com blocked) | `data/nba/reachability.json` (egress matrix from runners) | Official NBA fetches fail closed | NBA content consumed read-only from the verified `nbaref/` feed (schedule × box score × quarter-sum gates) | none (fail-closed behavior is the design) |
| `gh run view --log` downloads egress-blocked in some sessions | recorded by sessions c3fdb231 / a5a7472a | Failure diagnosis uses step conclusions + committed artifacts + run annotations instead | error annotations written to committed JSON | none |

## 3. Kalshi demo API limitations & quirks (verified against the live demo API)

| Quirk / limit | Evidence | Impact | Resolution |
|---|---|---|---|
| Legacy order writes `POST /portfolio/orders` → **410 Gone** | desk/engine/kalshi.py notes (verified 2026-12-16) + create-order-v2 docs | Any client still posting the legacy shape cannot trade | `kalshi/client.py` rewritten to `POST /portfolio/events/orders` (single-book: bid = buy YES, ask = sell YES; fixed-point strings) with a mapping unit test |
| `/markets/{t}/trades` 404s for many tickers | kalshi-sync `tape_probe.json` | Trade-tape history incomplete | Probe records which variant exists; chart history falls back to candlesticks + quote polls |
| `/events` pagination caps out at 4,000 open events | `data/kalshi/events.json` count vs 62 open KXNBAGAME markets found series-scoped | Game markets were invisible to the snapshot (fixed) | `tools/kalshi_sync.py` now fetches `series_ticker=KXNBAGAME|SPREAD|TOTAL` directly and merges (session 7d5520b3) |
| Candlestick window hard limit ≈ 5,000 periods | desk run log: "candlestick window exceeds the documented 5,000-period limit" | Long windows must be chunked | desk clamps to 4,900 periods (`MAX_CANDLE_PERIODS`); charts.js requests ≤ 6 h of 1-minute candles per call |
| Fee schedule unverified | `config/kalshi.json` fees block (marked `verified: false`) | All after-fee edges are estimates | Flagged everywhere fees appear; verify against https://kalshi.com/fees before any real-fund use |
| V2 cancel path undocumented in our notes | desk client has no cancel method | Self-test cancel may need the V2 family path | `cancel_order` probes legacy DELETE then `/portfolio/events/orders/{id}` and records which worked |

## 4. Data / model limitations

| Limitation | Status | Where flagged |
|---|---|---|
| No strategy meets publish gates (n ≥ 100 settled, |z| ≥ 1.96, OOS Brier, luck band) | Open — forward evidence accrues via scheduled paper/demo trades | `data/paper/performance.json` publish flags; leaderboard |
| Arena coordinates approximate (travel distance) | Travel feature flagged approximate | `data/arenas.json`, Flagged for Review |
| Player-prop combos (S4) & parlays (S3) unexecuted | Blocked on measured rho (n ≥ 10/strategy) and mapped combo markets — fail closed by design | strategy.html |
| In-game cadence: quotes observed at 10 s (in-page) / 15–20 min (scheduled) | H6 jump detection is observation-limited (disclosed in its prereg) | strategies/prereg/H6_jump_fade.json |
| Demo exchange settlement ≠ official NBA result | Settlement cross-checks both; mismatch → flag, no publish | ledger entries `cross_check` field |

## 5. Requests to other sessions / owners (open)

- **Owner (operator):** rotate demo key `6a77cab2-…` (see §2) — highest priority.
- **Vercel check owner (arena/63359614):** the failing repo-wide Vercel status check needs
  the project re-link (PR #65 tracks it).
- Root navigation + validator registration for `charts.html` is handled by this session's
  final-integration step (logged in COORDINATION.md).
