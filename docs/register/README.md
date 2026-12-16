# Verification register (session 99129bbc)

Machine-readable registers produced by session `99129bbc` and kept as data only. They do not change the shared site, navigation, or pipeline; the integration owner decides whether and where to render them.

| File | Contents |
|---|---|
| `sources.json` | Every external source with `verified` (true only if the page was fetched and read in the session) and `how_checked`. Unverified rows keep `official_url` for review and carry no value. |
| `requirements.json` | The full requirement list from the request, with status (Done / Partial / Blocked / Not started) and source IDs. |
| `questions.json` | Questions that must be answered before a decision, with how to close each. |
| `suggestions.json` | Suggestions with review status (Open). |
| `limitations.json` | Connected-tool and environment limits. |
| `flagged.json` | Irregularities with source URLs. Items do not block a merge. |
| `model_assumptions.json` | Modelling constants and the basis for each. |
| `retrieved_on.json` | Date of the checks. |

Rules: no value is filled in without an official source; blanks are kept blank and flagged. Source IDs (S01–S20) refer to `sources.json`.

Build history: the earlier, parallel implementation (`nba_lab/`, `scripts/run_job.py`, a separate 16-page generator, and a separate cron job) was superseded by the existing pipeline on `main` and is preserved in commit `10fa4d7` on this branch. It was not merged, to avoid a second scheduled job pushing to `main` and a second site overwriting the current one.
