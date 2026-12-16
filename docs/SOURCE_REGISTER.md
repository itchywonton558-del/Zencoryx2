# Source register and verification status

**Verification boundary (2026-12-16):** the repository was inspected locally. External official sites were not fetched in this session; outbound web access was not available for NBA/Kalshi destinations. Accordingly, every URL below is an intended official-source location only, not a verified working endpoint or retrieved data. No NBA/Kalshi values were filled in. Re-check URL, schema, access terms, timestamps, and provenance before use.

| Data / control | Intended source (official domain) | Status in this repo | What must be verified before use |
|---|---|---|---|
| NBA schedule and game dates | [NBA schedule](https://www.nba.com/schedule) | No rows ingested · unverified | Endpoint/page availability, date/time zone, stable game IDs, postponements and refresh cutoff. |
| Game scores / quarter scores | [NBA scores](https://www.nba.com/scores) | No rows ingested · unverified | Official final status, corrected/replayed records, quarter-score completeness, team/game join. |
| Team traditional statistics | [NBA team traditional](https://www.nba.com/stats/teams/traditional) | No snapshot · unverified | Stat definitions, season/split filters, response time, complete team coverage. |
| Team opponent statistics | [NBA team opponent](https://www.nba.com/stats/teams/opponent) | No snapshot · unverified | Same date cutoff as traditional/advanced; confirm definitions and source response. |
| Team advanced statistics | [NBA team advanced](https://www.nba.com/stats/teams/advanced) | No snapshot · unverified | Possession and efficiency definitions, same cutoff, no future leakage. |
| Player logs | [NBA player traditional statistics](https://www.nba.com/stats/players/traditional) | No rows ingested · unverified | Required minutes, points, rebounds, assists, opponent, date and player/team identities. |
| Injury report publication | [NBA official site](https://www.nba.com/) (locator only) | No PDF, timestamp, or diff · unverified | Identify official publication path, archive original reports, distinguish report revision from retrieval time. The root is not an injury endpoint. |
| Kalshi demo REST market data | [Demo API base provided in request](https://external-api.demo.kalshi.co/trade-api/v2) | No request, market or order · unverified | Authentication, current API paths/schema, market IDs/terms, timestamp semantics, rate limits, demo account and market depth. |
| Kalshi demo alternative base | [Demo API base provided in request](https://demo-api.kalshi.co/trade-api/v2) | No request · unverified | Confirm host is current and equivalent; do not infer equivalence from the URL. |
| Kalshi WebSocket | [WebSocket endpoint provided in request](https://external-api-ws.demo.kalshi.co/trade-api/ws/v2) | No socket connection · unverified | Auth/signature requirements, subscription schema, heartbeat/reconnect behavior, event timestamps. |
| Kalshi API documentation | [Kalshi developer docs](https://docs.kalshi.com/) | Not fetched · unverified | Confirm documentation reflects demo behavior and current auth/order APIs. |
| Arena coordinates / travel | No source selected | Missing · unverified | Identify authoritative arena-coordinate source; version coordinates and distance methodology before computing travel. |

## Conventions

- `—` means missing, not zero.
- A link is not verification. A value is publishable only with archived source payload, retrieval time, source-reported revision time where present, schema/version and validation log.
- Keep the official source URL and payload hash on each ingested record. If the official source cannot confirm a field, leave it blank and flag it for review.
- Do not treat Kalshi contract prices as probabilities without respecting payout, fee, bid/ask, depth, settlement text and executable fills.
