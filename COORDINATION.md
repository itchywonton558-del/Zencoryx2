# Coordination board

| Task | Status | Owner | Scope |
|---|---|---|---|
| Initial NBA research dashboard, evidence register, and GitHub Pages scaffold | done | arena/3ab89166-zencoryx2 | all repository files (repository was otherwise empty) |
| Offline strategy experiment and tamper-evident pick ledger | in progress | arena/8e8187a2-zencoryx2 | research/, tests/, COORDINATION.md |

## Session log

- 2026-12-16 — Initial inspection: repository contained only a minimal README and no app, data, tests, or existing coordination board. No other task claims were present.
- Security irregularity: a Kalshi demo private key was pasted into the request. It is not reproduced or used here. Revoke/rotate it in Kalshi before any use; treat it as compromised. Never commit private keys; configure secrets outside the repository.
- Evidence boundary: no live Kalshi account data, NBA feed, injury report, schedule, model, backtest, or trade records were available in this checkout. Numeric sports/trading values and performance conclusions remain blank; the site labels hypotheses and missing inputs rather than presenting invented findings.
- Implemented static landing page and category pages: projection, strategy validation, data/methods, and Flagged for Review. Added a Pages Actions workflow and source/provenance caveats. No external app integration or API calls were made.
- Source references for manual review: [NBA Stats](https://www.nba.com/stats), [NBA Official Injury Report](https://official.nba.com/nba-injury-report/), [Kalshi API docs](https://docs.kalshi.com/), [Kalshi demo API](https://external-api.demo.kalshi.co/trade-api/v2), [Kalshi Pro Canvas](https://pro.kalshi.com/canvas), [GitHub Pages docs](https://docs.github.com/en/pages). These are source links, not assertions that their current contents or feeds were fetched/verified.
- Verification performed: parsed all five HTML pages with Python's HTMLParser; checked local links list manually against files; `git diff --check` passed. No data rows with unverified values are presented. Remote sources/API and GitHub Pages deployment were not tested.
- Limitation: request says use GitHub only; other requested connections (Vercel, Supabase, Linear, Notion, Google Docs/Sheets) were not accessed. The site is static and does not yet provide live charts, automated updates, trades, account tracking, or final-score settlement.
