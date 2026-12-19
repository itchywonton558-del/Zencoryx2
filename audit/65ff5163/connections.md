# Connection and limitation review

Snapshot: `09caa03573b0be24ac8f2eaf23aa5d3d638bd316`  
Policy: **GitHub only for this session.** No non-GitHub app data was written, replicated, migrated, or used as a system of record.

## What was actually established

Earlier `list_connector_tools` discovery reported the following connectors as `enabled`, and the latest connected-apps note also lists them as on. Schema discovery establishes only that Arena exposes tool schemas; it does **not** prove external-account permissions, quotas, data freshness, deployed behavior, or end-to-end synchronization.

- **GitHub** — used for local git operations, pushes, PR/run metadata, and this audit. The authenticated identity was previously confirmed as `itchywonton558-del`. Limitations encountered: secret enumeration returned HTTP 403; one log archive retrieval ended in EOF; a later API request was rate-limited. These are recorded in `actions_evidence.json`; none is represented as an authentication success or a request to reconnect.
- **Google Docs (`google_docs`)** — enabled at discovery; no document read or write and no export performed. Documents are not a system of record for this session. Account permissions and content freshness were not tested.
- **Google Drive (`google_drive`)** — enabled at discovery; no file listing, upload, download, permission change, or replication performed. No Drive backup is claimed.
- **Google Sheets (`google_sheets`)** — enabled at discovery; no spreadsheet read/write and no row synchronization performed. Versioned GitHub JSON/CSV remains canonical. Formula correctness, sharing, and quota behavior were not tested.
- **Google Slides (`google_slides`)** — enabled at discovery; no presentation read/write or export performed. No slide deck is claimed as a deliverable.
- **Linear (`linear`)** — enabled at discovery; no issue, project, comment, or status write performed. The issue log for this audit is `issues.json` in GitHub, not Linear. Workspace permissions and workflow-state mapping were not tested.
- **Notion (`notion`)** — enabled at discovery; no page/database read or write performed. No Notion mirror or backup is claimed. Permissions and database schema compatibility were not tested.
- **Supabase (`supabase`)** — enabled at discovery; no project inspection, SQL, migration, storage, authentication, or database write performed. No Supabase backend or live synchronization is claimed. Project availability and row-level security were not tested.
- **Vercel (`vercel`)** — enabled at discovery; no deployment, environment-variable, domain, or relay change performed. Historical rate-limit statements in repository pages were not retested. GitHub Pages remains the repository's documented static publish path; this audit did not verify a new deployment.

## Consequences and limitations

1. **Enabled is not integrated.** No connector other than GitHub was used for application data, so no cross-app consistency, durability, or disaster-recovery claim is made.
2. **No silent replication.** Prices, projections, picks, ledgers, issue logs, and coordination records were not copied to Google, Linear, Notion, Supabase, or Vercel.
3. **Secrets remain in GitHub's intended secret boundary.** No connector was asked to store credentials, and no credential value was printed or persisted by this audit.
4. **Documentation correction required.** `multisport/review.html` calls several enabled apps “not connected.” That conflicts with the connector inventory and is logged as AUD-13. The correction should distinguish enabled tool discovery from actual integration.
5. **External verification remains incomplete.** Official sports/market refreshes, current secret presence, current authentication, and external-app quotas/permissions remain unknown unless separately evidenced. A live Pages check found stale directory HTML/JSON (123 pages versus 129 in the repository); final deployment and fetched-content verification remain required. Missing values are not inferred.
6. **Issue log.** See `issues.json` for ownership, affected-surface gates, repair requests, and source links. Flagged items must be carried to the final integration session's “Flagged for Review” surface; they are not silently closed by this document.
