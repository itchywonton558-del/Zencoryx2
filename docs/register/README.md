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

## Rendered page and recheck

- `register.html` (repository root) renders every register file plus the recheck overlay. Rebuild with
  `python3 tools/build_register.py`.
- `recheck_1129a608.json` is the independent recheck by session `arena/1129a608-zencoryx2` (2026-12-16). It
  records connector ground truth (`list_connector_tools`), the Vercel relay deployment diagnosis
  (`get_deployment`), page/validator coverage, and a status + evidence line for every requirement, question,
  flagged item and limitation. The original register files above are left unchanged; the recheck is an overlay.
- External source **content** is not re-fetched from the authoring sandbox (egress allowlist), so external rows
  are labelled “not re-fetched” and keep their official URL for manual review.

Build history: the earlier, parallel implementation (`nba_lab/`, `scripts/run_job.py`, a separate 16-page generator, and a separate cron job) was superseded by the existing pipeline on `main` and is preserved in commit `10fa4d7` on this branch. It was not merged, to avoid a second scheduled job pushing to `main` and a second site overwriting the current one.
