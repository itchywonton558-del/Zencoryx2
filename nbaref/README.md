# nbaref — official NBA reference data and situational features

Owner: session `arena/ccf111af-zencoryx2` (see `COORDINATION.md`). Everything here is a **projection surface**.
It is never a bet signal and never mixes with the gated bet surface.

## What it does

`python -m nbaref.build` runs hourly from `.github/workflows/nbaref-refresh.yml` (cron `17 * * * *` on the default branch).
It reads **only official pages that GitHub-hosted runners can reach**. See `evidence/egress/` for the evidence:
stats.nba.com times out from runners, and cdn.nba.com and official.nba.com return 403.

| Source | Used for |
|---|---|
| `https://www.nba.com/team/<id>/<slug>` (server-rendered page data, all 30 teams) | Official W-L, conference/division rank, PTS/REB/AST/OPP PTS per game, roster with player ids, full schedule with venue city/state, neutral-site flag, scores |
| `https://www.nba.com/game/<gameId>/box-score` | Quarter scores, team and player box scores, minutes, DNP/inactive status |
| `https://www.nba.com/players/injury-report` → `ak-static.cms.nba.com/referee/injury/Injury-Report_*.pdf` | Every listed report revision. The build stores parsed rows, SHA-256 and retrieval time, then diffs consecutive revisions |
| U.S. Census Bureau 2024 Gazetteer (places, county subdivisions) | City internal-point coordinates for U.S. venues |
| Natural Resources Canada, Canadian Geographical Names Database (official CITY records) | Coordinates for Toronto and Vancouver |

## Gates (fail closed)

1. **Team pages.** All 30 official team pages must be fetched and parsed in the same run. If not, no table is rebuilt.
   `status.json` records `FAILED CLOSED`, the page banner says so, and the workflow run fails.
2. **Verified finals.** A final is published only when all of these hold:
   - Both teams' official schedules agree on it.
   - The official box score has status 3 with the same team ids and scores.
   - Each team's period scores add up to its final.

   Anything else is withheld and listed in `flags.json`.
3. **Injury report.** The report is marked parsed only when the official PDF text was extracted. Names that don't match an official player id
   are left blank and flagged.
4. **Values are never guessed.** Venues without an exact official gazetteer match get blank coordinates and blank travel legs, and are flagged.

## Outputs

Data is in `data/`; the pages render to `nbaref/*.html`.

| File | Content |
|---|---|
| `results.json` | One row per verified final: date, teams, final score, quarter scores, overtime count, box-score link |
| `standings.json` | Official team-page W-L vs W-L recomputed from verified finals, plus home/road/neutral, last 10 and streak. When the official page has not yet counted the latest final, the row is marked `lag` rather than mismatch |
| `team_stats.json` | Re-cut model inputs from official box scores: possessions, pace, ORtg/DRtg/Net, four factors, plus a cross-check against the official per-game values on the team page |
| `official_comparison.json` | Re-cut vs the official advanced page (`evidence/official_snapshot_*.json`, transcribed in-session), compared on the same games |
| `luck.json` | Pythagorean expected wins (exponent 13.91), luck z-score, noise band, close-game record |
| `totals_walkforward.json` | Out-of-sample test of total = possessions × points per possession, and of the margin and win-probability model |
| `projections_inputs.json` | The same formula applied to games in the next 7 days (projection only) |
| `situational.json`, `situational_all.json` | Rest days, back-to-back, 3-in-4, 4-in-6, games in the last 7 days, and great-circle travel miles from the sourced coordinate table |
| `rotation.json` | Top-8 minutes shares over the last 10 games, joined to the latest injury-report status |
| `injury_report.json`, `injury/*.json` | Latest report rows, stored revisions, and status changes between consecutive revisions |
| `with_without.json`, `prop_correlations.json`, `player_logs.csv` | Player game logs (MIN, PTS, REB, AST, opponent), with/without splits for listed players averaging at least 15 MPG, and prop correlations with 95% confidence intervals |
| `home_court.json`, `game_flow.json` | Measured home win rate and margin with confidence intervals; quarter-score game flow |
| `manifest.json`, `status.json`, `flags.json` | Provenance (URL, HTTP status, retrieval time, bytes, SHA-256), gate results, and items for review |

## Findings so far

These figures come from the build of 2026-12-16 at about 07:30Z, with 383 verified finals.

- **Home court:** home teams won 194 of 381 non-neutral games (50.9%, 95% CI 45.9–55.9%). The mean home margin is +1.36 points (SE 0.80).
- **Totals model:** total = possessions × PPP does **not** beat the naive league-average total out of sample.
  - MAE 15.21 vs 15.07 points over 304 games.
  - Do not use it for totals bets until it beats the baseline.
- **Margin model:** the win-probability model built on the same inputs does beat the measured home-rate baseline.
  - Log-loss 0.6487 vs 0.6956 and Brier 0.2259 vs 0.2512 over 254 games.
  - Accuracy 63.8% (95% CI 57.7–69.4%).
- **Re-cut vs the official advanced page:**
  - eFG% matches exactly on all 28 comparable teams.
  - The box-score possession estimate runs 1.26% high on average (range 0.69–1.85%). As a result, pace reads about 1.2 high and ORtg/DRtg about 1.4 low.
  - OREB% reads about 4.5 points low, because team (non-player) rebounds are not in the payload.
- **Luck gate:** PHI is outside the 95% noise band: 18 wins vs 12.6 expected (z = +2.07). Strategies must not lean on PHI.
- **Official-data irregularities (flagged):**
  - Box scores 0022600231 (DEN) and 0022600260 (MIA, MIL) carry team-total minutes fields that disagree with the period count. Period-based minutes are used instead.
  - The official team pages for DEN and POR lagged the latest verified final at build time.

## Run locally

```
python -m unittest discover -s nbaref/tests -t .   # offline, uses official payload fixtures
python -m nbaref.build --offline                   # re-derive tables from cached official data
python -m nbaref.check_site                        # links, no external scripts, official source on every data row
```
