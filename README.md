# Baseline — NBA Research Desk

A static GitHub Pages dashboard shell for NBA slate research, strategy validation, and provenance-aware market monitoring. It is intentionally conservative: no live feed, market data, player data, orders, fills, final results, or performance records are present. The interface leaves these fields blank rather than inventing values.

## Preview locally

Open `index.html` in a browser, or serve this folder with any static-file server. There is no build step or dependency install.

## GitHub Pages

`.github/workflows/pages.yml` deploys the static site from `main` with GitHub Pages after Actions is enabled and Pages is configured to use GitHub Actions. Deployment has not been verified until the workflow completes successfully.

## What is included

- Overview and executive summary, with the projection surface kept separate from gated betting.
- Slate, market chart placeholder, topic/search controls, and explicit empty states.
- Strategy hypotheses, independent-estimator disagreement headline, a candidate registry, and validation gates.
- Injury-report and rotation data requirements; official score and sealed-ledger design.
- Source register, freshness/provenance gates, connected-tool limitations, and a **Flagged for Review** page.
- Official reference links beside research entries; no unverified metrics or claims of profitability.

## Safety and credentials

A private demo signing key was included in the request that initiated this work. Treat it as compromised and revoke/rotate it before any use. It was not added to the repository, used, or sent to an API. Do not put signing keys in Git, static HTML/JavaScript, client-side browser code, or logs. This static project does not execute orders or connect to a demo account.

## Research notes

See [`docs/RESEARCH.md`](docs/RESEARCH.md) for the hypothesis and validation framework, and [`docs/FLAGGED.md`](docs/FLAGGED.md) for unresolved questions, limitations, and source references. The current implementation is a research UI, not financial advice or a strategy proven to have positive expected value.
