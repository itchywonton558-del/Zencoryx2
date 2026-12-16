# Profit hypothesis for NBA/Kalshi strategies — and a rigorous critique of it

**Status: research + forward-test design. No profitability claim.** This
document builds on `research/strategy-hypothesis-and-test-plan.md` (falsification
protocol) with the specific profit hypothesis this project is now testing
forward, the evidence measured so far, and an adversarial review of why that
evidence may be wrong. Every number below is read from a committed artifact in
this repository; every external claim carries an official link.

## H-P1 (the profit hypothesis under test)

> **If** NBA game-winner contracts on Kalshi misprice longshots (favorite–longshot
> bias) **or** the two-estimator model disagrees with the market by more than
> fees + a pre-registered margin on executable liquidity, **then** a frozen,
> gate-checked, fee-inclusive execution of those signals on the Kalshi **demo
> account** produces positive forward PnL with a z-score ≥ 2 before it can be
> called skill. Until that forward threshold clears, the correct statement is
> "candidate edge, unproven".

Two executable signal families are in test:

| ID | Signal (frozen) | Execution path | Registration |
|---|---|---|---|
| H1b | Buy NO when longshot YES ≤ 0.15, estimators agree ≤ 8pp, model edge ≥ 3¢ net, NO depth ≥ 50, ≥ 2 h to close | `tools/paper_trade.py` (paper) | `strategies/prereg/H1b_fav_longshot_015_forward.json` (SHA-256 in `strategies/prereg/REGISTER.json`) |
| M3 | Two-estimator model vs market, net edge ≥ 7¢ after fees, YES-side, ≤ 10 contracts, ≤ $10 per order, one order per cycle | **live demo orders** via Vercel relay `vercel/execute.js` + `.github/workflows/demo-exec.yml` | `mission/strategies/preregistration.json` (M3, frozen 2026-12-16) |

The M3 execution loop is deliberately narrow: the signal source is the
*committed* mission dashboard (`mission/data/dashboard.json` on `main`), the
relay re-checks the edge against the **live** ask with the mission-verified fee
model `fee = 0.07 · p · (1 − p)` per contract, and refuses anything below 7¢
net at execution time. The caller cannot choose ticker, side, or size.

## Evidence measured so far (all committed, all read-only here)

| Evidence | Artifact | Result | What it does NOT show |
|---|---|---|---|
| H1 in-sample backtest, 2,654 settled game-winner markets (12,865 settled NBA markets scanned) | `data/backtest_h1.json`, `strategies/backtests/H1_report.md` | threshold 0.10: n=242, net +1.19¢/contract, z=0.925 → **no edge**; 0.12: n=277, net +2.03¢, z=1.56 → **no edge**; 0.15: n=344, net +3.62¢, z=2.711, bootstrap net 95% CI [+1.65¢, +5.37¢] → **in-sample discovery only** | entry was `last_price_dollars` (close-price approximation) — no spread, no queue, no taker fee at a real fill; the 0.15 cell was selected after seeing 0.10/0.12 fail |
| H1b forward registration (post-discovery, pre-forward) | `strategies/prereg/H1b_fav_longshot_015_forward.json` | frozen; validation = ≥100 forward settlements or 60 days; kill: forward z < 1.96 at n ≥ 100 | forward window has not accrued; in-sample z does not count |
| Shadow portfolio (SK1–SK5) | `data/shadow_performance.json` | 2 open, **0 settled**, balance 998.21 of 1,000 (fees 0.0138), ledger chain verify `ok: true` | zero settled trades ⇒ performance **not evaluable** |
| Mission paper strategies M1–M5 | `mission/data/dashboard.json` → `strategy_gates` | every strategy `publishable: false`, refusal reasons `n_settled=0 < 10`, `|z| < 2.0` | publication gates are working; nothing is publishable yet |
| Live demo execution (this session) | `data/demo_exec/latest.json` (first harvest pending) | starts at n=0 by construction | no PnL, no skill statement |

## Adversarial robustness critique — why H-P1 might be wrong

1. **Multiple testing is already happening.** Three thresholds (0.10/0.12/0.15)
   were run on the same history; the best cell was kept. Correct handling (done)
   = demote it to forward-only (H1b) and report all three cells. Any future
   threshold change restarts the clock with a new strategy ID.
2. **Entry realism.** The backtest enters at the close price. Live M3 execution
   crosses the ask with an IOC order: you pay the spread + taker fee. The
   ≥ 7¢ live-edge re-check exists precisely because paper edges at mid do not
   survive crossing. If fills systematically occur one tick worse than the
   quoted ask, a 7¢ paper edge becomes a 6¢ real edge — below threshold.
3. **Thin demo books.** Depth on many KXNBAGAME contracts is under 50 contracts
   at touch (see `data/live-capture/kalshi_orderbooks.json`). A demonstrated
   edge in a thin simulated book may be an artifact of the demo matching engine
   and may not transfer even to the real-money book with the same rules.
4. **Settlement authority conflict.** The demo exchange has finalized markets
   before official NBA finals were available (flagged F-15; e.g.
   `26DEC17PORIND` premature settlement noted in `COORDINATION.md`). All PnL
   claims must settle against the official final (verified quarter sums), with
   Kalshi `result` only as a cross-check — otherwise a lucky settlement glitch
   becomes fake skill.
5. **Non-independence.** Multiple contracts on the same game/date are
   correlated; a hot night inflates n. Required: date-block bootstrap and the
   ≤ 20%-of-profit-per-team/date rule from the promotion table in
   `research/strategy-hypothesis-and-test-plan.md`.
6. **Luck band.** A strategy riding one team's ±2.5σ streak is noise. The
   per-team z-score band must exclude out-of-band teams before publication
   (kill criterion already encoded in H1b).
7. **Fee-model drift.** `0.07 · p · (1 − p)` was verified against a recorded
   mission `fee_usd` (20 contracts @ 0.43 → 0.34314) but the authoritative
   source is the live fee schedule — re-verify before each frozen test:
   https://kalshi.com/fee-schedule and https://docs.kalshi.com/trading/fees.
8. **Sample-size theater.** Mission's interim gate (n ≥ 10, |z| ≥ 2, net > 0)
   can pass on a lucky 10; H1b's real gate is n ≥ 100 forward. Do not confuse
   the interim gate with proof; both are printed on the site.
9. **Regime dependence.** All evidence is December-2026, one season segment,
   one exchange maturity level. Favorite-longshot bias magnitude varies; a
   forward window spanning ≥ 30 distinct game dates is required.
10. **The honest base rate.** Zero strategies have cleared their gates today
    (every `publishable: false` above). The prior on any single trading
    hypothesis being profitable after costs is low; the process — freeze,
    forward-test, kill criteria, ledger — is the deliverable, not the claim.

## How the hypothesis is being tested now (live loop)

1. `mission-refresh.yml` (every 30 min) rebuilds the committed dashboard:
   estimators, M3 paper signals, gates.
2. `demo-exec.yml` (every 30 min, this session) calls
   `https://zencoryx2-demo-relay.vercel.app/api/demo?action=execute`, which
   places **at most one** capped signed demo order when every frozen gate
   passes, and commits the full response (placed *or refused*) to
   `data/demo_exec/history/`.
3. Settled outcomes are reconciled against official finals; PnL, z-scores and
   per-strategy gates are recomputed by the existing mission/paper pipelines.
4. Promotion only after the pre-registered gates in the table above.

## Official references

- Create Order V2: https://docs.kalshi.com/api-reference/orders/create-order-v2
- Order idempotency (`client_order_id`): https://docs.kalshi.com/getting_started/quick_start_create_order
- API keys / Ed25519 signing: https://docs.kalshi.com/getting_started/api_keys
- Fees: https://kalshi.com/fee-schedule · https://docs.kalshi.com/trading/fees
- API environments (demo vs production): https://docs.kalshi.com/getting_started/api_environments
- NBA schedule (settlement slate): https://www.nba.com/schedule
- NBA official injury report: https://official.nba.com/nba-injury-report/
- Kalshi Pro Canvas (market discovery context only): https://pro.kalshi.com/canvas
