#!/usr/bin/env python3
"""Build register.html — the public verification register.

Renders docs/register/*.json (session 99129bbc, 2026-12-16) together with the
independent recheck in docs/register/recheck_1129a608.json (session
arena/1129a608-zencoryx2). The original register is preserved verbatim; the
recheck is an overlay that records what could be re-verified from the repository
and from GitHub/Vercel APIs in this session. No external source content is
fetched from the authoring sandbox (egress allowlist), so external rows are
labelled as not re-fetched.

Usage:  python3 tools/build_register.py
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "docs" / "register"
BLOB = "https://github.com/itchywonton558-del/Zencoryx2/blob/main/"

NAV = [
    ("index.html", "Overview"),
    ("projection.html", "Projection Surface"),
    ("bet.html", "Bet Surface (Gated)", "nav-bet"),
    ("kalshi.html", "Kalshi Demo"),
    ("kalshi-live.html", "Kalshi Live"),
    ("injuries.html", "Injuries &amp; Logs"),
    ("strategy.html", "Strategy Lab"),
    ("leaderboard.html", "Leaderboard"),
    ("data.html", "Data &amp; Arenas"),
    ("questions.html", "Questions &amp; Answers"),
    ("suggestions.html", "Suggestions"),
    ("register.html", "Register"),
    ("connections.html", "Connections"),
    ("review.html", "Flagged &amp; Review"),
    ("nbaref/index.html", "NBA Reference"),
]


def load(name: str):
    return json.loads((REGISTER / f"{name}.json").read_text(encoding="utf-8"))


def esc(v) -> str:
    return html.escape("" if v is None else str(v), quote=True)


def badge(status: str) -> str:
    s = (status or "").lower()
    if any(k in s for k in ("done", "closed", "answered")):
        cls = "badge-proj"
    elif "partial" in s:
        cls = "badge-info"
    elif any(k in s for k in ("blocked", "not started")):
        cls = "badge-warn"
    elif "open" in s:
        cls = "badge-danger"
    else:
        cls = "badge-neutral"
    return f'<span class="badge {cls}">{esc(status)}</span>'


def blob(path: str, label: str) -> str:
    return f'<a class="src-link" href="{BLOB + esc(path)}" target="_blank" rel="noopener">{esc(label)} ↗</a>'


PATH_RE = re.compile(r"[A-Za-z0-9_./-]+\.(?:json|jsonl|py|html|csv|md|yml)")


def evidence_links(evidence: str) -> str:
    """Turn repo paths mentioned in an evidence string into GitHub blob links."""
    if not evidence:
        return '<span class="badge badge-warn">Unverified</span>'
    paths = []
    for m in PATH_RE.findall(evidence):
        if m not in paths:
            paths.append(m)
    if not paths:
        return f'<span class="small">{esc(evidence)}</span>'
    return " ".join(blob(p, p) for p in paths[:4])


def official(url: str, label: str = "Official source") -> str:
    if not url or not str(url).startswith(("https://", "wss://")):
        return '<span class="badge badge-warn">Unverified</span>'
    return (f'<a class="src-link" href="{esc(url)}" target="_blank" rel="noopener">'
            f'{esc(label)} ↗</a>')


def table(headers, rows) -> str:
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = []
    for r in rows:
        tds = "".join(f"<td>{c}</td>" for c in r)
        body.append(f"<tr>{tds}</tr>")
    return ('<div class="table-wrap"><table><thead><tr>'
            + head + "</tr></thead><tbody>" + "".join(body) + "</tbody></table></div>")


def build() -> str:
    sources = load("sources")
    reqs = load("requirements")
    questions = load("questions")
    suggestions = load("suggestions")
    flagged = load("flagged")
    limitations = load("limitations")
    assumptions = load("model_assumptions")
    rc = load("recheck_1129a608")
    rc_req = {r["id"]: r for r in rc["requirements"]}
    rc_q = {q["id"]: q for q in rc["questions"]}
    rc_f = {f["id"]: f for f in rc["flagged"]}
    rc_l = {l["id"]: l for l in rc["limitations"]}
    rc_s = {s["id"]: s for s in rc["sources"]}

    nav_html = []
    for item in NAV:
        href, label = item[0], item[1]
        cls = item[2] if len(item) > 2 else None
        active = ' class="active"' if href == "register.html" else ""
        c = f' class="{cls}"' if cls and not active else ""
        nav_html.append(f'<a href="{href}"{active}{c}>{label}</a>')
    nav = "".join(nav_html)

    # Connected tools
    conn_rows = []
    for c in rc["connectors"]:
        conn_rows.append([
            f"<strong>{esc(c['name'])}</strong>", esc(c["slug"]), badge(c["status"].split(" (")[0].title()),
            f'<span class="small">{esc(c["evidence"])}</span>',
            official("https://github.com/itchywonton558-del/Zencoryx2", "Repository ↗"),
        ])
    v = rc["vercel_relay"]
    vercel_rows = [
        ["Project", f"<code>{esc(v['project_name'])}</code> (<code>{esc(v['project_id'])}</code>)",
         official("https://vercel.com/vercx/zencoryx2-demo-relay", "Vercel project ↗")],
        ["Root / branch", f"<code>{esc(v['root_directory'])}</code> · <code>{esc(v['production_branch'])}</code>", blob("vercel/vercel.json", "vercel.json ↗")],
        ["Last production deploy", f"<code>{esc(v['latest_production_deployment'])}</code> @ <code>{esc(v['latest_production_commit'][:12])}</code>", official("https://vercel.com/vercx/zencoryx2-demo-relay", "Deployment ↗")],
        ["Ready state", badge("Error"), blob("vercel/vercel.json", "config ↗")],
        ["Error", f"<span class=\"small\">{esc(v['latest_production_error'])}</span>", official("https://vercel.com/docs/concepts/projects/project-configuration", "Vercel config docs ↗")],
        ["Resolution blocker", f"<span class=\"small\">{esc(v['resolution_blocker'])}</span>", official("https://vercel.com/docs/concepts/deployments", "Vercel deployment docs ↗")],
        ["Owner action", f"<span class=\"small\">{esc(v['action'])}</span>", blob("connections.html", "connections.html ↗")],
    ]

    # Sources
    src_rows = []
    for s in sources:
        r = rc_s.get(s["id"], {})
        src_rows.append([
            f"<code>{esc(s['id'])}</code>", esc(s["category"]), esc(s["item"]),
            f"<span class=\"small\">{esc(s['value'])}</span>",
            badge("Verified" if s.get("verified") else "Unverified"),
            official(s.get("official_url", "")),
            f'<span class="small">{esc(r.get("recheck_note", ""))}</span>',
        ])

    # Requirements
    req_rows = []
    for r in reqs:
        o = rc_req.get(r["id"], {})
        req_rows.append([
            f"<code>{esc(r['id'])}</code>", esc(r["area"]), esc(r["requirement"]),
            badge(r["status"]), badge(o.get("recheck_status", "Unchanged")),
            evidence_links(o.get("evidence", "")),
            blob("docs/register/requirements.json", "register ↗"),
        ])

    # Questions
    q_rows = []
    for q in questions:
        o = rc_q.get(q["id"], {})
        q_rows.append([
            f"<code>{esc(q['id'])}</code>", esc(q["question"]),
            f'<span class="small">{esc(q["current_state"])}</span>',
            f'<span class="small">{esc(o.get("recheck_state", ""))}</span>',
            f'<span class="small">{esc(q["how_to_close"])}</span>',
            blob("docs/register/questions.json", "register ↗"),
        ])

    # Suggestions
    sug_rows = [[f"<code>{esc(s['id'])}</code>", esc(s["suggestion"]),
                 badge(s["review_status"]), f'<span class="small">{esc(s["rationale"])}</span>',
                 blob("docs/register/suggestions.json", "register ↗")] for s in suggestions]

    # Flagged
    flag_rows = []
    for f in flagged:
        o = rc_f.get(f["id"], {})
        flag_rows.append([
            f"<code>{esc(f['id'])}</code>", esc(f["type"]), f'<span class="small">{esc(f["detail"])}</span>',
            f'<span class="small">{esc(f["action"])}</span>',
            badge(o.get("recheck_status", f["status"])),
            f'<span class="small">{esc(o.get("recheck_evidence", ""))}</span>',
            official(f.get("source_url", "")) if f.get("source_url") else blob("docs/register/flagged.json", "register ↗"),
        ])

    # Limitations
    lim_rows = []
    for l in limitations:
        o = rc_l.get(l["id"], {})
        lim_rows.append([
            f"<code>{esc(l['id'])}</code>", esc(l["area"]), f'<span class="small">{esc(l["detail"])}</span>',
            f'<span class="small">{esc(o.get("recheck_note", ""))}</span>',
            blob("docs/register/limitations.json", "register ↗"),
        ])

    # Assumptions
    ass_rows = [[f"<code>{esc(a['id'])}</code>", esc(a["name"]), f"<code>{esc(a['value'])}</code>",
                 f'<span class="small">{esc(a["basis"])}</span>',
                 blob("docs/register/model_assumptions.json", "register ↗")] for a in assumptions]

    # Page coverage
    page_rows = []
    for p in rc["pages"]:
        page_rows.append([
            f'<a href="{esc(p["page"])}">{esc(p["page"])}</a>',
            "yes" if p["in_validate_site"] else "no",
            "yes" if p["in_check_site"] else "no",
            blob("scripts/validate_site.py", "validator ↗"),
        ])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Verification Register &amp; Decision Gate — NBA Decision Lab</title>
  <link rel="stylesheet" href="style.css" />
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <a class="brand" href="index.html"><span class="brand-dot"></span>NBA Decision Lab</a>
      <nav class="nav" aria-label="Primary">{nav}</nav>
    </div>
  </header>

  <main class="container">
    <div class="page-header">
      <div>
        <h1>Verification Register &amp; Decision Gate</h1>
        <p class="subtitle">
          Every requirement, source, question, suggestion, limitation, flagged irregularity and model
          assumption from the request, with an independent recheck of the repository and of the connected
          tools. Rows that cannot be confirmed from an official source stay blank and flagged.
        </p>
      </div>
      <div style="display:flex;gap:0.4rem;flex-wrap:wrap">
        <span class="badge badge-info">Recheck {esc(rc["rechecked_at"])}</span>
        <span class="badge badge-neutral">Base {esc(rc["base_commit"][:12])}</span>
      </div>
    </div>

    <div class="banner banner-info">
      <strong>How to read this page.</strong>
      The register data is session <code>99129bbc</code> (2026-12-16), preserved verbatim. The
      <strong>recheck</strong> column is session <code>{esc(rc["rechecked_by"])}</code> reading the repository at
      base <code>{esc(rc["base_commit"][:12])}</code> plus GitHub/Vercel APIs. External source
      <em>content</em> was not re-fetched from this sandbox (egress allowlist), so external rows are marked
      “not re-fetched”; the official URL is provided for manual review. Recheck evidence:
      {blob("docs/register/recheck_1129a608.json", "recheck_1129a608.json")}
    </div>

    <section class="panel">
      <h2>Connected Tools &amp; Limitations</h2>
      <p class="panel-desc">Ground-truth connector states and the Vercel relay diagnosis. Full review log on
        <a href="connections.html">connections.html</a>.</p>
      {table(["Tool", "Slug", "Status", "Evidence", "Review"], conn_rows)}
      <h3 style="margin-top:1rem">Vercel demo relay — deployment diagnosis</h3>
      {table(["Field", "Value", "Source"], vercel_rows)}
    </section>

    <section class="panel">
      <h2>Sources (S01–S20)</h2>
      <p class="panel-desc">Every external source with its verification flag. “Verified” is the prior session’s claim; the recheck records whether this session could re-fetch it.</p>
      {table(["ID", "Category", "Item", "Value", "Flag", "Official link", "Recheck note"], src_rows)}
    </section>

    <section class="panel">
      <h2>Requirements Tracker (R01–R39)</h2>
      <p class="panel-desc">Register status (session 99129bbc) beside the independent recheck status and its evidence.</p>
      {table(["ID", "Area", "Requirement", "Register", "Recheck", "Evidence", "Source"], req_rows)}
    </section>

    <section class="panel">
      <h2>Questions to Close Before Any Decision (Q01–Q15)</h2>
      <p class="panel-desc">What is known, what is not, and how to close each question.</p>
      {table(["ID", "Question", "Register state", "Recheck state", "How to close", "Source"], q_rows)}
    </section>

    <section class="panel">
      <h2>Suggestions for Review (G01–G08)</h2>
      <p class="panel-desc">Improvement proposals with review status. Add more on the
        <a href="suggestions.html">suggestions page</a>.</p>
      {table(["ID", "Suggestion", "Status", "Rationale", "Source"], sug_rows)}
    </section>

    <section class="panel">
      <h2>Flagged Irregularities (F01–F12)</h2>
      <p class="panel-desc">Irregularities do not block a merge; they are published here for manual review.</p>
      {table(["ID", "Type", "Detail", "Action", "Recheck", "Evidence", "Source"], flag_rows)}
    </section>

    <section class="panel">
      <h2>Limitations (L01–L10)</h2>
      <p class="panel-desc">Connected-tool and environment limits, with the recheck note.</p>
      {table(["ID", "Area", "Limit", "Recheck note", "Source"], lim_rows)}
    </section>

    <section class="panel">
      <h2>Model Assumptions (M01–M06)</h2>
      <p class="panel-desc">Constants and thresholds that are assumptions, not official facts.</p>
      {table(["ID", "Name", "Value", "Basis", "Source"], ass_rows)}
    </section>

    <section class="panel">
      <h2>Page &amp; Validator Coverage</h2>
      <p class="panel-desc">Which root pages are checked by the two validators. <code>register.html</code> and
        <code>connections.html</code> were added to both validators in this session.</p>
      {table(["Page", "validate_site.py", "check_site.py", "Source"], page_rows)}
    </section>

    <section class="panel">
      <h2>How to Review</h2>
      <ul class="clean">
        <li>Open the official link on any row; if the value cannot be confirmed there, leave it blank and flag it.</li>
        <li>Recheck evidence links point at the exact repository file (GitHub blob) that supports the status.</li>
        <li>Repository checks: <code>python3 scripts/validate_site.py</code>, <code>python3 tools/check_site.py</code>, <code>python3 -m unittest discover -s tests</code>, <code>python3 tools/build_register.py</code>.</li>
        <li>Coordination and handoff log: <a href="https://github.com/itchywonton558-del/Zencoryx2/blob/main/COORDINATION.md">COORDINATION.md ↗</a>.</li>
      </ul>
    </section>
  </main>

  <footer class="site-footer">
    NBA Decision Lab · Verification Register · recheck {esc(rc["rechecked_at"])} · external source content not re-fetched from the authoring sandbox.
  </footer>
</body>
</html>
"""


def main() -> int:
    out = ROOT / "register.html"
    out.write_text(build(), encoding="utf-8")
    print(f"wrote {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
