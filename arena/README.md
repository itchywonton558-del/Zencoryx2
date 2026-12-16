# Independent NBA / Kalshi decision cockpit

This is an additive, zero-CDN cockpit at [`dashboard.html`](../dashboard.html). It does not edit the shared root dashboard, backend, workflow, `monitor.*`, or another session’s files. The root index link is a final-integration request recorded in [`COORDINATION.md`](../COORDINATION.md).

## What is verified

- Six official NBA Dec 14–15 finals were independently read from the NBA game pages. Quarter scores sum to each final; `DEN@POR` is `120–111 FINAL` in this audit, superseding the older shared in-progress snapshot. The NBA CDN box-score response independently reports `gameStatus: 3` and `Final`.
- The NBA game page for `LAL@MIN` shows Dec 16 at 9:30 PM ET (`2026-12-17T02:30:00Z`). The Kalshi public demo market reports occurrence `2026-12-17T05:30:00Z` and an exchange update of `2026-12-13T03:06:03.221651Z`. The three-hour conflict excludes that quote from executable signals. The public order book has YES bids `.40/.41/.42` and NO bids `.54/.55/.56`, with explicit per-price quantities. The book itself supplies no timestamp; it is not a live history.
- The NBA injury index linked seven timestamped PDFs for Dec 16 (12:00, 12:15, 12:30, 12:45, 01:00, 01:15 and 01:30 ET). Three shared JSON transcriptions exist; the four intervening PDFs were viewed through the official fetch tool but not archived as raw bytes by this cockpit. No complete consecutive diff is claimed. The optional collector below archives all linked raw bytes and hashes them when run in a network environment with NBA egress; `pypdf` enables normalized text diffs.
- The selected official team-stat examples come from NBA’s advanced stats page; this is not a claim that all 30 teams’ inputs or all feeds were independently checked here. Six official player-log rows were also independently read for three injury-listed players (Luka Dončić, Paolo Banchero and Anthony Edwards); this is not complete player coverage. Shared upstream projection outputs are labeled as such and are not independently certified.

## Strategy / paper boundary

`research.json` pre-registers a fixed 60% home probability (`A-HOME-60`), a fixed 50% benchmark, a 3-pair parlay diagnostic and a blocked player-prop category. The 60% and 50% baselines are **not market predictions**. Six historical finals are retrospective: home wins 3/6, A-HOME-60 log loss `0.713558` / Brier `0.260000`, benchmark `0.693147` / `0.250000`. No forward market edge or reliable production parlay rho is claimed. The naive product for two fixed .60 legs is `.36`; measured rho remains blank. The paper replay uses a hypothetical `.50` quote and a clearly labeled general-formula fee scenario (`M=1`, `0.0175` per contract), not a verified NBA-specific fee. Six fixture fills net `−$0.105` from a configured `$100` seed; this is not an account balance or real trade.

`experiment.json` also contains three SHA-256 chained **research-only** forward records for WAS@BOS, LAL@MIN and LAL@DEN. The publication timestamp is before all three NBA tips; no betting picks were issued. Rebuilding preserves that timestamp when source/research hashes have not changed. The browser recomputes the chain with WebCrypto. The shared root engine’s 13 projection seals are separate and not claimed by this cockpit.

## Reproduce

From the repository root:

```bash
python3 arena/engine.py --verify
python3 -m unittest discover -s arena -p 'test_*.py'
node --check assets/arena.js
python3 -m http.server 4173 --bind 0.0.0.0
# Open http://127.0.0.1:4173/dashboard.html
```

Optional PDF archive (no signing key, raw PDFs and SHA-256 manifest in `arena/archive/`):

```bash
python3 -m pip install pypdf==5.9.0
python3 arena/collect.py --output arena/archive
```

Optional headless UI check (temporary npm installation outside Git):

```bash
npm install --prefix /tmp/arena-browser --no-save playwright-core @sparticuz/chromium
NODE_PATH=/tmp/arena-browser/node_modules LD_LIBRARY_PATH=/tmp/al2023/lib node arena/browser_check.cjs
```

On Linux images lacking NSS, the bundled `al2023.tar.br` can be extracted once via `@sparticuz/chromium`’s exported `inflate` helper; the command above uses that library path. Alternatively set `CHROMIUM_EXECUTABLE` to an installed Chromium binary. The browser check tests nine views, source links, chart controls, replay, hash verification and mobile navigation. `?offline=1` suppresses public polling in automated tests; normal mode attempts public Kalshi REST refresh every 60 seconds while the chart is visible. No WebSocket credentials, private keys, demo orders or live orders are used.

## Integration limitations

GitHub-only work takes precedence. Vercel was inspected for connector availability only; no operation was performed. Supabase, Linear, Notion, Google Docs and Google Sheets reported disconnected and were not used. The cockpit includes an explicit integration-limitation log and links to public vendor documentation. The exposed Kalshi demo private key was never stored or used; it must be rotated before authenticated access. GitHub Actions secrets are the only intended replacement location.

## Official sources

- [NBA schedule](https://www.nba.com/schedule), [NBA standings](https://www.nba.com/standings), [NBA traditional](https://www.nba.com/stats/teams/traditional?Season=2026-27), [NBA opponent](https://www.nba.com/stats/teams/opponent?Season=2026-27), [NBA advanced](https://www.nba.com/stats/teams/advanced?Season=2026-27)
- [NBA injury index](https://www.nba.com/players/injury-report), [DEN@POR final](https://www.nba.com/game/den-vs-por-0022600367), [DEN@POR official CDN box score](https://cdn.nba.com/static/json/liveData/boxscore/boxscore_0022600367.json)
- [Kalshi demo market](https://external-api.demo.kalshi.co/trade-api/v2/markets/KXNBAGAME-26DEC16LALMIN-LAL), [Kalshi order book](https://external-api.demo.kalshi.co/trade-api/v2/markets/KXNBAGAME-26DEC16LALMIN-LAL/orderbook), [Kalshi fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf), [Kalshi API keys](https://docs.kalshi.com/getting_started/api_keys), [Kalshi environments](https://docs.kalshi.com/getting_started/api_environments), [Kalshi WebSockets](https://docs.kalshi.com/getting_started/quick_start_websockets), [Pro Canvas](https://pro.kalshi.com/canvas) (reference only)
- [GitHub Pages custom workflows](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages), [GitHub Actions secrets](https://docs.github.com/en/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions)
