# Zencoryx2 Coordination & Task Board

> **Branch Constraint Notice (`REV-008`):** Arena tracks this session strictly on branch `arena/f7c87d64-zencoryx2` (branched from `main` @ `87d1736`). All work is committed and pushed to `arena/f7c87d64-zencoryx2` and merged via PR into `main`.

## Task Board

| ID | Area | Deliverable | Status |
|---|---|---|---|
| T01 | Data & Provenance | 30 arenas, 30 teams (NBA.com + BRef w/ lag flags), 12 verified finals + 1 pending (`DEN@POR`), 32-game slate (Dec 16–19), injury reports & diffs, SAS@CLE box logs | `DONE` |
| T02 | Kalshi Specs | Demo/Prod REST/WS metadata, Ed25519/RSA signer, July 7, 2026 fee schedule formulas & verification, bid-only DOM orderbook math, separated market topics | `DONE` |
| T03 | Modeling Engine | Pinned HCA (`51.05% → +0.33 pts`), Est A (Efficiency) vs Est B (SRS) disagreement-first headline, `Poss×PPP` totals, luck z-score gate (`PHI +1.93` excluded), rest/B2B/Haversine travel, Gaussian copula parlay pricer, strict Projection vs Bet split | `DONE` |
| T04 | Ledger & Settlement | Append-only SHA-256 hash-chained `data/ledger.jsonl` (14 entries), `data/ledger_roots.json`, `settle_ledger.py` (blocks pending finals) | `DONE` |
| T05 | Pre-Registrations & Governance | 5 frozen strategies (`S1`–`S5`), `strategies_leaderboard.json` (0 real trades, no fake PnL), `REV-001`–`REV-009`, `Q1`–`Q7`, `SUG-001`–`SUG-007`, `tools_status.json` | `DONE` |
| T06 | Verification & CI | `validate_gates.py`, `verify_site.py`, 13/13 unit tests (`scripts/tests/test_pipeline.py`), `.github/workflows/{ci,pages,nba-refresh,kalshi-demo-bot}.yml` | `DONE` |
| T07 | Frontend Dashboard | React 18 + Vite + TS + Tailwind (12 pages, Kalshi Pro Canvas-inspired workspace, dark/light toggle, CSV exports, localStorage paper blotter, zero localhost/secrets) | `DONE` |
| T08 | GitHub Pages & PR | Set Pages `build_type=workflow`, push branch, open PR to `main`, verify CI green, merge PR, confirm HTTP 200 on GitHub Pages | `IN_PROGRESS` |

## Active Review Items Summary

- **REV-001 (CRITICAL):** Rotate Kalshi demo Ed25519 key pasted in chat; never stored in repo (`validate_gates.py` 0 hits).
- **REV-002 (MEDIUM):** BRef advanced ratings lag 1 game for Dec 15 SAS/CLE slate.
- **REV-003 (HIGH):** `DEN@POR` (`0022600367`) conflicting live/final sources — held as `PENDING_OFFICIAL_FINAL`.
- **REV-004 (INFO):** Connector scope audit (Vercel enabled, Supabase/Linear/Notion/Docs/Sheets disconnected, GitHub via CLI).
- **REV-005 (INFO):** Sandbox egress restricted to GitHub/npm/PyPI; live polling executes in GitHub Actions.
- **REV-006 (MEDIUM):** Kalshi Dec 16 search-snippet timestamp anomalies excluded except `1:17 AM ET` `SAS@TOR`.
- **REV-007 (HIGH):** Unverified live inputs gate Bet surface (`0` bets unlocked).
- **REV-008 (INFO):** Single-branch Arena policy variance logged transparently.
- **REV-009 (LOW):** Wembanyama Q4 recap typo noted vs verified official box score (39/12/1).
