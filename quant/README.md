# Zencoryx2 Quant Lab (`quant/`)

Self-contained, zero-dependency (Python 3.11+ stdlib + vanilla HTML/CSS/SVG/JS, zero CDNs) forensic audit, leak-free expanding-window walk-forward backtest, rolling slate projection engine, measured-`rho` Gaussian-copula parlay pricing lab, live Kalshi microstructure viewer, frozen pre-registrations, tamper-evident SHA-256 ledger, fail-closed Kalshi demo executor, and governance hub.

## Reproduce in one command

```bash
python3 quant/pipeline/analyze.py \
  && python3 quant/pipeline/build_site.py \
  && python3 quant/scripts/check_site.py \
  && python3 -m unittest discover -s quant/tests -v \
  && python3 quant/pipeline/demo_executor.py
```

## Key verified results (as of 2026-12-16)

- **Official NBA × Kalshi reconciliation:** `766/766` `KXNBAGAME` markets (`383/383` games, `2026-10-20..2026-12-15`) matched `nbaref/data/results.json["verified"]` with `0` mismatches and `0` unmatched; `3` future Dec 17 games (`6` markets) were prematurely finalized on Dec 15.
- **H1 falsification:** `H1_report.md`'s pooled `<= $0.15` discovery cell (`z=+2.71`) mixes an exact `2026-12-02` regime shift (extreme share `12.5% → 100%`, Brier `0.211 → 0.0004`) and asynchronous last-print overround (`-0.90` to `+0.98`). Cleanest 2026-27 tight sample (`n=25`): 95% date-block CI `[-0.041, +0.104]`, Holm `p=0.376`.
- **Expanding walk-forward (`n=304` verified box scores, true Oliver possessions):**
  - Expanding home-win baseline: LL `0.69498`, Brier `0.25092`
  - E1 Elo (pinned HCA `50.92%` / `+6.4`): LL `0.64141`, Brier `0.22486` (ΔLL `−0.05357`, Holm `p=0.0000`)
  - E2 Possessions × PPP (EB `m=10`): LL `0.63699`, Brier `0.22278` (ΔLL `−0.05800`, Holm `p=0.0000`; totals MAE `14.68` vs `15.18` league avg)
  - Market benchmark (`n=153` tight pre-Dec-2 Kalshi `last_price_dollars` norm): LL `0.54546` vs Blend `0.63163` (ΔLL `+0.08617` — box-only models trail the market; simulated edge strategies lose `-6.3¢` to `-12.6¢` net).
- **Measured-`rho` parlays (`n=6,204` player-games):** `PTS vs FG3M` (`rho=+0.6834`) prices at `36.97¢` vs naive `25.00¢` (`+11.97¢`) at 50/50 marginals (`KXMVE` `M=2` taker fee `3.27¢`).
- **Execution safety:** Bet surface remains **LOCKED** (`4/8` gates passing). `demo_executor.py` defaults to `dry_run`, rejects production hosts, requires `ALLOW_DEMO_TRADES=1` + `bet_surface=UNLOCKED` + env-only Ed25519 credentials.
