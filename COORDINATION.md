# Coordination board — Zencoryx2 (NBA / Kalshi demo desk)

Shared task board. Session IDs are the Arena branch names (branch names are fixed by the environment).

## Task board

| Task | Status | Owner session | File scope |
|---|---|---|---|
| NBA official-data + Kalshi demo pipeline, live dashboard, strategy validation, pre-registration + ledger, projection/bet split, executive summary, questions, suggestions, limitations, Flagged-for-Review page | in progress | `arena/63359614-zencoryx2` | `COORDINATION.md`, `README.md`, `*.html`, `assets/**`, `data/**`, `docs/**`, `pipeline/**`, `vercel/**`, `tests/**`, `.github/workflows/**`, `.nojekyll` |

## Session log

- 2026-12-16 (UTC) — `arena/63359614-zencoryx2` reviewed the repository: `main` at `d648ab5` (PR #1 merged, evidence-first static scaffold, 9 files). Parallel branches `arena/4675069f`, `arena/a11b940d`, `arena/613405b1`, `arena/d056c92a`, `arena/d260a1cb`, `arena/f7ca0db6` each contain only a claim commit (no files) and are stale/no-op; nothing to merge. Claimed the full repository scope above (no other active claims).
- Reference-only sibling repo `itchywonton558-del/Zencoryx1` (public) was read for prior conventions (Vercel relay naming, key-never-in-git rule, CORS probe results). No files were copied from it; no state is shared with it.
- SECURITY: the Kalshi demo Ed25519 private key was pasted in the request. It is **never** written to Git, logs, docs, or browser code. It is stored only as a Vercel *sensitive* environment variable on a Zencoryx2-scoped project for the demo-only trading endpoint. Because the key was exposed in chat, rotation in the Kalshi demo account is recommended; a rotated key must be set in the same Vercel env var. Logged as F-01.
- Architecture: GitHub Pages (legacy build from `main` root) hosts the static dashboard; GitHub Actions runs the scheduled data/model/ledger pipeline and commits refreshed JSON; a Vercel serverless endpoint (Zencoryx2 project) holds the demo key server-side to read the demo account and execute *only* pre-registered, capped, idempotent demo orders from the sealed manifest.

## Verification and sources

(Recorded below as work completes: official source links checked, unverified items, irregularities, PR/merge/deploy result.)
