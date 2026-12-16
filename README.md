# COURTSIDE — NBA Signal Lab

An evidence-first, static GitHub Pages dashboard scaffold for NBA projections and strategy testing. It separates safe-to-publish projections from gated bets, preserves missing values as blanks, and puts strategy hypotheses, data provenance, audit requirements, and open questions in one place.

## Important status

- **Not live-data connected.** This checkout contains no verified NBA schedule, team-stat, injury-report, player-log, Kalshi order-book, trade, or final-score data.
- **No strategy has been tested or shown profitable.** All five candidates in the strategy lab are falsifiable hypotheses, not recommendations or measured results.
- **No orders are placed.** The UI is static and has no Kalshi authentication, backend, or simulated fill engine.
- **Credential warning:** a Kalshi demo private key was pasted into the request. It was not copied into this repository or used. Revoke/rotate it before any future use. Never put a signing key in Git, a browser, an issue, logs, or a public static build.
- All linked official data locations are marked unverified: network access to NBA/Kalshi sites was not available in this session, so the link targets and data contents have not been fetched or checked. Links are provided for manual review, not as evidence that a feed works.

## Pages

- `index.html` — project overview and feed status
- `pages/projection.html` — projection-only surface, model inputs and two-estimator plan
- `pages/strategies.html` — strategy hypotheses and robustness gates
- `pages/bet.html` — hard bet eligibility gates; currently blocked
- `pages/injuries.html` — report revision, retrieval and rotation requirements
- `pages/audit.html` — preregistration, hash and official settlement specification
- `pages/review.html` — missing information, tool limitations, and suggestions

## Run locally

Serve the repository root with any static HTTP server, for example `python3 -m http.server 8000`, then open `http://localhost:8000`. No data or credentials are required. The site intentionally renders blank data until a verified pipeline exists.

## Publish

A GitHub Actions workflow validates internal links and deploys the static site to GitHub Pages on pushes to `main` (and can be run manually). GitHub Pages must be enabled for the repository with GitHub Actions as the build/deployment source. The workflow being added is not itself proof that Pages is enabled or deployed; verify the Actions run and live URL after merge.

## Safety and scope

This repository intentionally uses GitHub only in this session. No Vercel, Supabase, Linear, Notion, Google Docs, or Google Sheets APIs were accessed. Static Pages cannot safely perform signed Kalshi API requests; a future demo-only integration requires a separately secured server-side runner, secret rotation, idempotency, position limits, endpoint allowlisting, and reconciliation. Read `docs/` and `pages/review.html` before implementing any live or paper-order path.
