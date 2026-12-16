# NBA Decision Lab (Zencoryx2)

Evidence-first research workspace for NBA projections, Kalshi NBA market tracking, and strategy validation.
**Paper trading only. Not financial advice.** No strategy is validated yet, so no bet is published.

Live site (GitHub Pages, branch `main`, root): https://itchywonton558-del.github.io/Zencoryx2/

## Pages

| Area | Page |
|---|---|
| Overview | `index.html`, `summary.html` |
| Trade (Kalshi) | `kalshi.html` — live chart, liquidity ladder, ≥ $0.10 moves, resolutions |
| Research | `projection.html` (publishable), `bet.html` (gated), `strategy.html`, `requirements.html`, `ledger.html` |
| NBA data | `injuries.html`, `results.html`, `data.html` |
| Governance | `sources.html`, `questions.html`, `suggestions.html`, `limitations.html`, `review.html` (Flagged for Review) |

## Layout

- `nba_lab/` — library: Kalshi client and paper fills, injury archive, model math, validation gates, pre-registration, ledger.
- `scripts/run_job.py` — scheduled job (`.github/workflows/job.yml`, every 15 min in GitHub Actions).
- `scripts/build_site.py` — generates the root `*.html` from `data/*.json`. `scripts/check_site.py` — link and file checks.
- `data/` — source register, requirements, questions, flagged items, Kalshi snapshots, injury index, ledger.
- `tests/` — `python -m unittest discover -s tests`.

## Running

```
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
python -m unittest discover -s tests
python scripts/build_site.py && python scripts/check_site.py
```

Kalshi credentials are read only from the environment (`KALSHI_API_KEY_ID`, `KALSHI_PRIVATE_KEY`). They are never stored in the repository.

## Read first

[COORDINATION.md](COORDINATION.md) (task board, log, handoffs) · [review.html](review.html) (flagged items with sources).
