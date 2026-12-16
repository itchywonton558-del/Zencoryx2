# Test report (2026-12-16)

- **Unit tests:** 19 stdlib tests + 1 Kalshi signing test (requires `cryptography`, installed in CI) — observed in-session run: 19/19 pass; Ed25519 signature verified against the documented pre-sign string with a throwaway key.
- **Synthetic backtest (engine verification only):** seeded fixture, 400 out-of-sample records. Model log-loss 0.58034 vs market 0.57832 — the harness correctly reports the model does *not* beat the market on this fixture. Labelled synthetic in `data/backtest_report.json`; never quote as strategy evidence.
- **Pipeline dry run (sandbox):** egress to NBA/Kalshi blocked → 0/6 feeds, gates 3/8 pass, bet surface LOCKED, `data/status.json` records blockers. Fail-closed behaviour verified.
- **Site checks:** `tools/check_site.py` — 11 pages, 0 broken local links.
- **Not yet done:** first GitHub Actions live fetch (post-merge), authenticated Kalshi demo read (needs rotated key in Secrets), any official-data backtest.
