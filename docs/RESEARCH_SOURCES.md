# Verified sources used (checked 2026-12-16)

| Claim / interface | Official source | How verified |
|---|---|---|
| Kalshi signing: headers, timestamp+method+path (query stripped), Ed25519 direct / RSA-PSS-SHA256, ±30s tolerance | https://docs.kalshi.com/getting_started/api_keys | Fetched docs; reproduced signature with throwaway Ed25519 key and verified against public key |
| Kalshi taker fee `round_up(M·0.07·C·P·(1−P))`; maker 0.0175·M | https://kalshi.com/docs/kalshi-fee-schedule.pdf (2026-07-07) | Fee schedule text retrieved and cross-checked |
| Demo REST/WS bases; orderbook `yes_dollars/no_dollars` ladders | https://docs.kalshi.com/welcome + API reference search results | Cross-checked; public GET shape coded defensively (`*_dollars` preferred) |
| Injury reports every 15 min on game days; PDF URL pattern `<date>_<time>.pdf` on ak-static.cms.nba.com | https://official.nba.com/nba-injury-report/ | Page fetched 2026-12-16: listed Dec 16 reports from 12:00 a.m. ET at 15-min intervals (e.g. 12:00AM, 12:15AM …) |
| NBA Stats endpoint host + leaguegamefinder/leaguestandingsv3/leaguedashteamstats/playergamelog parameters | https://www.nba.com/stats (endpoint docs mirrored at github.com/swar/nba_api) | Parameter lists cross-checked; endpoints are on official stats.nba.com host |
| GitHub Pages via Actions | https://docs.github.com/en/pages | Existing workflow already deployed successfully (run 49737486749) |

Not verified yet (flagged): scheduleleaguev2 response shape (F-02), Kalshi NBA series tickers (F-03),
arena coordinates (F-11), Pythagorean exponent value (F-08).
