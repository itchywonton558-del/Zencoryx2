# Zencoryx2

NBA line origination · strategy research · Kalshi **paper** trading —
collect, organize and analyze, with every value linked to an official
source and anything unverifiable left blank and flagged.

## What this repo does

| Layer | What it does | Entry point |
|---|---|---|
| **Official data pipeline** | Schedule, standings, 3 team-stat pages, injury report (PDF archived + consecutive diff), player game logs, per-game results with quarter scores — cross-verified (schedule ⇄ boxscore) before anything settles. Freshness + provenance gates block publishing when a feed fails. | `python -m zencoryx collect` |
| **Model** | Two **independent** estimators: Elo (home-court **pinned** to the measured home-win rate) and possessions × PPP. The **disagreement is the headline** signal; the OOS-log-loss-weighted blend is published underneath. Market-anchored prior weights model vs closing line by measured OOS log-loss. Luck reported as per-team z-scores; teams outside the noise band block publication. | `src/zencoryx/model/` |
| **Strategies** | Pre-registration freeze (signal, thresholds, universe, settlement rule → SHA-256) **before first bet**; tamper-evident pick ledger (hash published before tip, verified after settlement); validation gates (sample, bootstrap CI, drawdown, subperiod, parameter sensitivity, luck band, prereg integrity, fees); rigorous critique stored with every result. Parlays priced with **measured rho** — naive product always printed next to it. | `python -m zencoryx backtest` |
| **Trading loop** | Signals → fills on the Kalshi **demo** API (Ed25519) when reachable, labeled simulated fills otherwise → settlement from official outcomes → categorized performance + luck z-score. | `python -m zencoryx e2e` |
| **Site** | GitHub Pages dashboard: price charts with time-window selector, liquidity depth, ≥$0.10 sharp-move table with reference links, picks, strategies/gates, performance, data & sources, Flagged for Review, suggestions, open questions, tool limitations, coordination log. | `python tools/build_site.py` |

## Quick start

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m zencoryx e2e      # full loop (falls back to SIMULATED offline)
.venv/bin/python -m pytest tests/ -q  # 20 tests
.venv/bin/python tools/build_site.py  # build dist/
.venv/bin/python tools/check_links.py # link + source-row verification
```

Secrets: put the demo Ed25519 key in `secrets/kalshi_demo_key.pem`
(gitignored) or `KALSHI_DEMO_PRIVATE_KEY_PEM`. Never commit it.

## Verification policy

1. Every table row carries a link to an official source
   (nba.com / official.nba.com / Kalshi trade-api docs).
2. If a value cannot be confirmed from an official source in the current
   environment, the cell stays **blank** and the item appears on the
   **Flagged for Review** page — values are never inferred or filled in.
3. `tools/check_links.py` enforces (1) and (2) mechanically; CI runs it
   on every build.

## Automation

- `.github/workflows/pages.yml` — tests → build → link check → deploy
  GitHub Pages on every push to `main`.
- `.github/workflows/data-refresh.yml` — every 6 hours: tests + full
  e2e (official collectors with network access, demo-API paper trading)
  + site build proof, then commits refreshed `data/` artifacts.

## Coordination

See [COORDINATION.md](COORDINATION.md) — the shared task board, sources
& verification log, and merge/deploy record.
