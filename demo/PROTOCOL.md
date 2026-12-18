# Demo execution protocol — hypothesis, test, critique

**Status: live executor, 0 settled picks at publication. No profitability claim.**
Companion to the research protocol
[`research/strategy-hypothesis-and-test-plan.md`](../research/strategy-hypothesis-and-test-plan.md)
and the frozen pre-registrations in [`strategies/prereg/`](../strategies/prereg/).

## 1. The hypothesis this executor tests

> **H-EXEC:** NBA game-winner contracts on the Kalshi demo exchange contain
> short-horizon mispricings — (a) ≥ $0.10 jump overshoots (fade), (b)
> deep-longshot overpricing (favorite-longshot bias), and (c) model-vs-market
> gaps the two-estimator disagreement permits — that survive taker fees,
> visible depth, and a 2% per-trade risk cap, so that a portfolio of the
> frozen signals earns a positive, statistically non-trivial net return.

This is a **hypothesis, not a finding.** The bar for changing that sentence is
in §4.

## 2. Why it might be true (and why it might fail)

| For | Against |
|---|---|
| In-game NBA prices move on narrative flow, not only on information; ≥$0.10 one-tick jumps in liquid binaries frequently retrace partway (the SK1 premise). | Kalshi NBA traders are sharp; the earlier H1 backtest at threshold 0.12 reported net z=1.56 — no edge at that cell. |
| Favorite-longshot bias is one of the most replicated effects in betting markets; H1b's 0.15 cell showed in-sample z=2.71 (discovery only, forward-only validation). | Fees are ~0.07·p·(1−p) per contract: a 4¢ raw edge on a 50¢ contract pays ~1¢ of it away; thin edges die. |
| Two independent estimators (Elo with pinned home court; possessions×PPP) plus disagreement gating can identify which model gaps are signal vs noise. | Estimator inputs are gated (cdn/stats egress blocks); SK3 idles without projections — most model-edge strategies are dark right now. |
| The demo exchange gives authentic order books, fills, and settlement — execution risk is measured, not assumed. | n=0: none of this has been demonstrated forward. Single-session fills prove nothing about skill. |

## 3. Test design (as implemented by `tools/demo_trader.py`)

| Dimension | Rule (frozen) |
|---|---|
| Strategies executed | SK1 jump-fade, SK2 depth-imbalance, SK3 model-value (idle until projections exist), SK4 longshot-extreme — parameters **reused verbatim** from `src/shadow_trader.py`; H1b from its frozen pre-registration (hash verified against `REGISTER.json` before any order). |
| Family & multiplicity | 5 strategies tested simultaneously; family size disclosed on every report; per-strategy gates n≥10, \|z\|≥2, net>0 required before any "publishable" label. |
| Decision cadence | Self-dispatched chain, ~5-minute cadence while seeded (hop cap 96); quote freshness ≤ 45 min enforced per frozen SK rules. |
| Sizing | 2% of account equity at risk per trade, capped at `strategies/config.json` limits (5 contracts/trade, $50 open exposure, 3 trades/run). |
| Costs | Taker-fee model `src/market.py::kalshi_taker_fee` (0.07·p·1−p, rounded up) pre-trade; **actual exchange fees from fills** recorded post-trade (flag D-06 documents the reconciliation). |
| Pre-tip sealing | Every pick is appended to `data/demo/ledger.jsonl` with `entry_hash = sha256(prev + canonical(body))` **before** the order request; the chain is verified in CI and in the browser on the dashboard. |
| Settlement | Exchange settlement/result first, cross-checked against the nbaref verified NBA final (schedule × box × quarter sums) when a join exists; disagreements are flagged, never silently resolved. |
| Null for z | Executable price = true probability: `z = Σ(pnl + fees) / √(Σ stake²·p·(1−p))`. |

## 4. Promotion & kill criteria (do not move these)

1. **Promote** a strategy label only at ≥10 settled picks, net > 0, and
   |z| ≥ 2 *after* the disclosed 5-strategy family — and only while no single
   team/date contributes > 20% of profit (luck band check, |luck z| < 2.5).
2. **Kill** a strategy whose forward z stays within ±1.96 at n ≥ 100, or
   whose edge disappears under +25% fee stress or one-tick adverse fills.
3. **Never** re-tune a threshold on the same data it was measured on; a new
   threshold is a new strategy id with its own frozen file.
4. **Never** publish a blended rating as the headline; estimator disagreement
   stays the confidence signal (H4).
5. Parlays/props stay dark until measured rho exists from settled samples.

## 5. Robustness critique performed on this design (pre-mortem)

- **Survivorship:** the chain records rejected signals and their reasons
  (`last_run.rejected`) — a report that only shows fills is a cherry-pick.
- **Execution:** fills are the exchange's own, not mid-price assumptions;
  unfilled resting orders are reported as such, never as completed trades.
- **Route risk:** the order route (v2 vs legacy) is *discovered* by self-test
  and recorded in `route.json`; a route that starts failing is a flag (D-03),
  not a silent no-op.
- **Credential risk:** key material never enters git (D-05); rotation is the
  operator's remediation; a rotated key breaks the chain loudly (probe rc=3
  stops the chain rather than trading unsigned).
- **Data risk:** NBA official feeds are egress-blocked from runners; the
  cross-check path therefore *withholds* verification rather than inferring
  winners (truth_source stays `exchange_*` and the page says so).
- **Multiple testing:** 5 live strategies + historical H1/H2/H3/H4 exploration
  on the same season — disclosed; no single cell may carry the claim.
- **Capitalization:** one account, ~$2.5k demo equity; a short losing streak
  can hit the exposure cap and skew per-run samples — report n, not vibes.

## 6. Current status

See [`dashboard.json`](../data/demo/dashboard.json) and the
[Demo Execution dashboard](index.html): settled n=0 at publication, chain
empty-but-valid, order route pending first self-test. Status changes only via
committed workflow runs — nothing on this page is hand-entered.

## 7. Official references

- Kalshi demo REST API: https://external-api.demo.kalshi.co/trade-api/v2
- Create order v2: https://docs.kalshi.com/api-reference/orders/create-order-v2
- API keys/auth: https://docs.kalshi.com/getting_started/api_keys
- Fees: https://docs.kalshi.com/trading/fees
- NBA schedule: https://www.nba.com/schedule · injuries: https://www.nba.com/players/injury-report
- Pro Canvas (discovery context): https://pro.kalshi.com/canvas
