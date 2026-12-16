# NBA Decision Lab

Evidence-first static research dashboard for NBA projections and strategy validation. Start at `index.html`; pages cover projections, strategy hypotheses, data/method requirements, and items flagged for manual review.

## Current scope and safety

This repository currently has no live data ingestion, model implementation, trading engine, or verified performance history. The dashboard deliberately shows no picks or invented statistics. It is a research scaffold only; simulated/demo trading is not enabled. The key disclosed in the request must be revoked and rotated before any integration.

## Preview / GitHub Pages

Open `index.html` locally or deploy the repository root via GitHub Pages. A Pages Actions workflow is included. Enable Pages using GitHub Actions in repository settings, then confirm the workflow deployment status on GitHub.

## Source policy

The data inventory links official NBA and Kalshi sources for review. A link is not evidence that the data was fetched or validated. Only publish a value after storing its source, retrieval/revision time, checks, and reproducible transformation. See [Flagged for review](review.html) and [Coordination](COORDINATION.md).

## Offline site checks

Run `python3 scripts/validate_site.py` to check required pages, local links, and HTTPS source links on multi-cell table rows. This check does not fetch or authenticate against linked services, so it cannot verify live facts or source availability. GitHub Actions runs it on pull requests and non-main branch pushes.
