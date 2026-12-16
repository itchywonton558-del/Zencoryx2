# nbaref — official NBA reference data & situational features

Owner: session `arena/ccf111af-zencoryx2` (see `COORDINATION.md`). Status: in progress.

Scope: standings and team statistics (traditional / opponent / advanced) with re-cut model inputs,
per-player game logs, rest / back-to-back / 3-in-4 and travel distance from a sourced
arena-coordinate table, game-flow (quarter-score) analysis and player-prop correlations.
Every published row carries a link to the official page it came from; values that cannot be
confirmed from an official source are left blank and flagged.

## Evidence collected so far

`evidence/egress/` holds probe summaries written by GitHub-hosted runners on 2026-12-16
(Linux and macOS): HTTP status, byte count and SHA-256 per URL. Summary: `www.nba.com`
server-rendered pages and `ak-static.cms.nba.com` injury PDFs return 200; `stats.nba.com`
times out and `cdn.nba.com` returns 403 from Actions.

`tests/fixtures/` holds trimmed, unmodified subtrees of official `__NEXT_DATA__` payloads
(team page, box score, games-by-date, injury-report index) retrieved by those runs, used
only as unit-test inputs.
