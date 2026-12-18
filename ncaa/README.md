# NCAA market-data expansion — evidence and test plan

**Status: research/readiness only. No NCAA bets or recommendations are published.** The project’s live capture and established player/rotation pipeline are NBA-focused. NCAA.com official statistics pages were fetched on 2026-12-18; their existence and displayed update stamps do not establish that the dashboard has ingested schedules, complete game logs, availability, or sportsbook prices. The evidence register at [`data-readiness.json`](data-readiness.json) records exactly what was and was not checked. Blank/false means not verified, not “no market exists.”

## Scope that must be pinned before production

The user’s request names NCAA men’s and women’s basketball and “college football men’s.” Division and football subdivision are unspecified. This readiness pass uses Division I men’s basketball, Division I women’s basketball, and FBS football only as a deliberately narrow discovery scope; it does **not** assert that this equals the requested universe. It omits FCS and lower divisions pending a scope decision. The site must label this scope and never silently represent a partial schedule as all NCAA games.

## Source inventory (official links; row-level links also appear on the page)

| Data need | Official source | What this session verified | Limitation / status |
|---|---|---|---|
| Men’s D-I basketball statistics | [NCAA men’s D-I stats](https://www.ncaa.com/stats/basketball-men/d1) | Page fetched; page displayed last-updated Friday, Dec 18, 2026 7:12 am | Individual current season ranking pages do not by themselves supply the needed timestamped historical per-game feed; not ingested. |
| Women’s D-I basketball statistics | [NCAA women’s D-I stats](https://www.ncaa.com/stats/basketball-women/d1) | Page fetched; page displayed last-updated Friday, Dec 18, 2026 1:12 am | Not ingested as game-level history; stats-page presence is not proof of complete player logs. |
| FBS football statistics | [NCAA FBS stats](https://www.ncaa.com/stats/football/fbs) | Page fetched; page displayed last-updated Thursday, Dec 17, 2026 8:12 am | Not ingested as game-level history. User wording does not specify FBS versus FCS. |
| Official schedules (candidate starting points) | [Men’s basketball schedule](https://www.ncaa.com/sports/basketball-men/d1/schedule); [women’s basketball schedule](https://www.ncaa.com/sports/basketball-women/d1/schedule); [FBS football schedule](https://www.ncaa.com/sports/football/fbs/schedule) | URLs recorded for manual review; these pages were not fetched/parsed in this pass | No schedule rows are published here; not verified as complete, machine-readable feeds. |
| Contract markets / timestamps | [Kalshi demo Trade API v2](https://external-api.demo.kalshi.co/trade-api/v2) | Existing committed live capture reports NBA-specific series and timestamps | No NCAA series mapping verified. Public API reachability is not authenticated account access. |
| DraftKings player-prop prices | [DraftKings Sportsbook](https://sportsbook.draftkings.com/) | Not accessed or captured in this pass | No price, line, market existence, odds history, or comparison is claimed. Obtain authorized, compliant feed/access and archive snapshots before attempting value analysis. |

## Frozen experiment registration (design only)

[`preregistration.json`](preregistration.json) freezes four candidate hypothesis definitions (market-anchored prop distribution, a 9/10 screen, quote-movement response, and correlation-aware parlay comparison) with scope, candidate signals, settlement constraints, and minimum evaluation requirements. Its SHA-256 is in [`preregistration.sha256`](preregistration.sha256); verify with `python3 ncaa/verify_preregistration.py`. There are no results or picks and the registration timestamp is intentionally null because no historical registration time can be established. This is a prospective design record only: it must not be represented as having been frozen before prior trades or data inspection. Any modification should create a new version/hash rather than silently changing a historical record.

## Testable strategy hypotheses (not claims of edge)

1. **Player-prop probability calibration:** predict player stat distributions from rolling per-game observations, opponent/context features, and availability-informed minutes/usage; compare the full predictive distribution against the contemporaneous executable sportsbook price. A “9 of last 10” streak is a descriptive filter only; it is not a probability model and must not be treated as a 90% forecast.
2. **Market movement:** test whether price changes following new, time-stamped information predict subsequent movement or settlement residuals after accounting for market spread, liquidity, time-to-start, and stale quotes. Measure features strictly as-of the decision time; prohibit look-ahead and same-game leakage.
3. **Parlay/player-prop combos:** only evaluate after estimating joint outcomes/correlation from historical, out-of-sample paired observations. Compare modeled joint probability and fee/hold-adjusted expected value with the actual offered payout. Do not multiply marginal probabilities as if legs were independent; do not recommend a parlay solely because each leg cleared a line in 9/10 recent games.
4. **Line origination:** maintain separate men’s and women’s basketball models and a football-specific model. Candidate basketball outcomes: points, rebounds, assists, combinations, team totals and spread; football candidates: pass/rush/receiving yards, receptions, and touchdowns. These are research categories, not proof that DraftKings or Kalshi currently lists them.

## Required data contract before any signal

Persist immutable observations with event/game ID, sport/division, player ID, market/selection, line, American/decimal odds or contract price, quote timestamp, retrieval timestamp, source URL, market status, bid/ask or executable price, available size, and rules/settlement text. Preserve every revision rather than overwriting. Join player logs using stable IDs, not display names. Track voids, pushes, DNPs, overtime treatment and stat corrections from the exact market rules. Store result-source and retrieval provenance per game.

The versioned quote contract is [`observation.schema.json`](observation.schema.json). Run the fail-closed structural checks using `python3 ncaa/validate_observations.py SNAPSHOT.json`; unit tests are `python3 -m unittest ncaa.test_validate_observations -v`. A structural pass does **not** certify source authenticity, odds executability, complete market coverage, or predictive edge. Empty snapshots are explicitly rejected; no sample quote data is bundled.

For player-level official box-score rows, [`player-game-log.schema.json`](player-game-log.schema.json) defines stable IDs and provenance and `python3 ncaa/validate_game_logs.py FILE.json` rejects missing identity/source/timestamp, duplicate rows, or empty stats. Tests: `python3 -m unittest ncaa.test_game_logs -v`. The validator checks structure only; official-source authenticity and completeness still require independent verification.

The contract also supports optional binary contract price, bid/ask and depth fields separately from sportsbook decimal odds. `python3 ncaa/market_series.py VERIFIED_QUOTES.json [seconds|minutes|hours|day|week|all]` creates a replay series (`time` x-axis, contract price y-axis), keeps liquidity and source timestamps on each point, and reports absolute price moves of at least 10¢ with `cause_status: UNVERIFIED`. This creates no underlying market data; it rejects empty or invalid observations.

For a future dataset of time-stamped pregame forecasts and verified settled outcomes, [`evaluate.py`](evaluate.py) computes Brier/log loss against a market-probability benchmark, fee-inclusive flat-unit returns, and a deterministic bootstrap resampling game dates as clusters. Usage: `python3 ncaa/evaluate.py VERIFIED_FORECASTS.json`; the supplied file path is never populated by this project with fabricated data. Its default minimum gate is 500 unique game dates and 200 qualifying selections. Below that it returns `INSUFFICIENT_EVIDENCE` and refuses a positive profitability gate. This is a mechanical scorecard, not proof that its caller’s sources are authentic; a market-implied benchmark and odds source must be de-vigged and independently validated before interpretation. Parlays are not evaluated by this single-leg evaluator.

## Validation gates (fail closed)

- **Coverage/freshness:** daily slate completeness checked against official schedule; every listed event and line has a source, timestamp, and legal/authorized retrieval path. Stale or unmatched rows are withheld.
- **As-of integrity:** time-ordered walk-forward splits by date/season; features and injury status must predate the bet. No random row split across the same game/player.
- **Baseline:** compare to market-implied probability and a simple historical/base-rate model; report calibration (Brier/log loss), not accuracy alone. Respect vig/fees and the executable side of the quote.
- **Minimum evidence:** preregister sample size, date window, thresholds, universe and settlement rule before evaluating. Do not unlock from a short hot streak; use confidence intervals and multiple-testing corrections across strategies/markets.
- **Robustness:** report net ROI and uncertainty by sport, market type, season, odds band, liquidity, favorite/underdog, player/team, and time-to-start; bootstrap by game/day rather than treating correlated legs as independent. Stress slippage, line movement, missing starters, model drift, and settlement corrections.
- **Publication:** projection and bet surfaces remain separate. Picks require every source/freshness/validation gate to pass and a reproducible record of the price available at posting time. Otherwise publish “no qualified pick.”
- **Demo execution:** paper first; only attempt a Kalshi demo order when authenticated, mapped to a verified market, preregistered, capped and idempotent. Never route DraftKings wagers. No credential is read or used by this NCAA readiness task.

## Open questions and next discovery work

- Which divisions and football subdivisions are in scope? The current record limits investigation to D-I basketball and FBS.
- Is a compliant, timestamped DraftKings odds feed available to the project, with pregame and in-play updates, historical archives, and depth/executable prices? No such feed was verified here.
- Which leagues/markets are actually listed on Kalshi demo, and what are their official settlement rules? Search all relevant series and validate each event against the league source before claiming coverage.
- Which official NCAA endpoint provides complete player game logs, box scores, schedules and corrections in stable machine-readable form for all requested competitions? The stats landing pages alone do not answer this.
- How will injuries, lineup announcements, football depth charts, and late scratches be sourced consistently and timestamped?
- What bankroll/risk limits and maximum exposure across correlated legs should govern the simulated leaderboard?

## Review flags

- No same-day player props, prices, lines, implied probabilities, injury claims, picks, or active-market counts are included because they were not individually verified from official sources.
- Official NCAA stats pages were fetched; schedule pages were only recorded as candidate URLs. Their linked records must be parsed and independently checked before use.
- “Men’s college football” is interpreted only as a discovery label here; FBS is a narrow working scope, not a confirmed user choice.
- NCAA stats and Kalshi APIs are not evidence of DraftKings prices. DraftKings data access, retention rights, and market rules need manual/legal review.
