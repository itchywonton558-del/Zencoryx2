#!/usr/bin/env python3
"""Render verification.html from data/verification.json.

The page is generated, never hand-written, so every number on it is traceable to
scripts/verify_sources.py at a known commit. No network access, no inference:
if the register does not contain a value, the page shows "—".
"""
from __future__ import annotations

import html
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTER = os.path.join(ROOT, "data", "verification.json")
OUT = os.path.join(ROOT, "verification.html")

STATUS_ORDER = ["unverified", "partial_rows", "verified_document", "verified_rows", "internal_record"]
BADGE = {
    "unverified": ("badge-danger", "Unverified"),
    "partial_rows": ("badge-warn", "Partial"),
    "verified_document": ("badge-proj", "Doc-level source"),
    "verified_rows": ("badge-proj", "Row-level source"),
    "internal_record": ("badge-neutral", "Internal record"),
}

NAV = """<a href="index.html">Overview</a>
        <a href="projection.html" class="nav-proj">Projection Surface</a>
        <a href="bet.html" class="nav-bet">Bet Surface (Gated)</a>
        <a href="live.html">Live Markets</a>
        <a href="kalshi.html">Kalshi Demo</a>
        <a href="injuries.html">Injuries &amp; Logs</a>
        <a href="strategy.html">Strategy Lab</a>
        <a href="leaderboard.html">Leaderboard</a>
        <a href="verification.html" class="active">Verified Data</a>
        <a href="questions.html">Questions &amp; Answers</a>
        <a href="review.html">Flagged &amp; Review</a>"""


def esc(v) -> str:
    return html.escape("" if v is None else str(v))


def pct(num: int, den: int) -> str:
    return f"{(100.0 * num / den):.1f}%" if den else "—"


def main() -> int:
    if not os.path.exists(REGISTER):
        print("data/verification.json missing — run scripts/verify_sources.py first", file=sys.stderr)
        return 1
    reg = json.load(open(REGISTER, encoding="utf-8"))
    files = reg["files"]
    totals = reg["totals"]
    counts = reg["status_counts"]
    gen = reg["generated_at"]

    rows = sorted(files, key=lambda f: (STATUS_ORDER.index(f["status"])
                                        if f["status"] in STATUS_ORDER else 9, f["file"]))
    flagged = [f for f in files if f["status"] in ("unverified", "partial_rows")]

    body = []
    add = body.append
    add(f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="description" content="Source verification register — every committed data file, its rows, and whether each row carries an official NBA or Kalshi source.">
<title>Verified Data · NBA Decision Lab</title><link rel="stylesheet" href="style.css"></head>
<body><header class="topbar"><div class="topbar-inner">
<a class="brand" href="index.html"><span class="brand-dot"></span>NBA Decision Lab</a>
<nav class="nav" aria-label="Primary">
        {NAV}
</nav></div></header>
<main class="container">
<div class="page-header"><div>
<h1>Verified Data — source register</h1>
<p class="subtitle">Generated from <code>data/verification.json</code> at <strong>{esc(gen)}</strong> by
<code>scripts/verify_sources.py</code>. Every committed <code>.json</code>/<code>.jsonl</code> file under
<code>data/</code> is parsed and walked; a “row” is any mapping inside a list. A row is counted as sourced only
when it carries a URL on an official NBA or Kalshi host. Rows with no URL are counted as unverified and
listed here — never filled in, never inferred.</p>
</div><div style="display:flex;gap:0.4rem;flex-wrap:wrap">
<span class="badge badge-proj">Reproducible offline</span>
<span class="badge badge-neutral">No network access</span>
</div></div>

<div class="banner banner-info">
<strong>What this page does and does not prove.</strong>
It proves that a value has a recorded official source (or does not).
It does <em>not</em> re-fetch those URLs — this sandbox reaches only github.com, so a link is a
source <em>claim</em> recorded by the pipeline that fetched it, with its retrieval timestamp.
Independent re-verification of a URL requires a client that can reach nba.com / kalshi.com.
</div>

<div class="grid grid-4">
  <div class="card"><div class="kpi-label">Files scanned</div>
    <div class="kpi-value">{totals['files']}</div>
    <div class="kpi-note">every data/*.json + *.jsonl</div></div>
  <div class="card"><div class="kpi-label">Row-level records</div>
    <div class="kpi-value">{totals['rows']:,}</div>
    <div class="kpi-note">{pct(totals['rows_with_source'], totals['rows'])} carry any source URL</div></div>
  <div class="card"><div class="kpi-label">Rows on official hosts</div>
    <div class="kpi-value">{totals['rows_official']:,}</div>
    <div class="kpi-note">nba.com / kalshi.com properties only</div></div>
  <div class="card"><div class="kpi-label">Unverified rows</div>
    <div class="kpi-value">{totals['rows_without_source']:,}</div>
    <div class="kpi-note">{totals['rows_third_party_only']:,} more cite third-party hosts only</div></div>
</div>

<div class="card"><h2>Status of every file</h2>
<p class="panel-desc">
<strong>Row-level source</strong> = every row carries an official URL ·
<strong>Doc-level source</strong> = the table records its source once at document level ·
<strong>Partial</strong> = some rows sourced, some not ·
<strong>Unverified</strong> = no official source recorded ·
<strong>Internal record</strong> = engine state / decision record (ledger chain, paper book, pre-registrations,
run outputs) where trust comes from the hash chain and gates, not from a per-row URL.
</p>
<div class="table-wrap"><table><thead><tr>
<th>File</th><th>Rows</th><th>Official-source rows</th><th>Retrieved</th><th>Status</th><th>Notes / flagged</th>
</tr></thead><tbody>""")

    for f in rows:
        cls, label = BADGE.get(f["status"], ("badge-neutral", f["status"]))
        notes = " · ".join(f["notes"]) if f["notes"] else "—"
        retrieved = ", ".join(f["retrieved_at"][-1:]) or "—"
        add(f"<tr><td><code>{esc(f['file'])}</code></td>"
            f"<td>{f['rows']:,}</td>"
            f"<td>{f['rows_official']:,}</td>"
            f"<td class='small'>{esc(retrieved)}</td>"
            f"<td><span class='badge {cls}'>{esc(label)}</span></td>"
            f"<td class='small'>{esc(notes)}</td></tr>")

    add("""</tbody></table></div></div>""")

    # flagged section
    add(f"""<section class="panel"><h2>Flagged for review — {len(flagged)} file(s)</h2>
<p class="panel-desc">Files that cannot meet the source policy as committed. Nothing here is corrected
on the reader's behalf: a blank stays blank and is listed so it can be fixed at the source or accepted
explicitly.</p><div class="table-wrap"><table><thead><tr>
<th>File</th><th>Status</th><th>Rows without a source</th><th>Third-party hosts</th><th>Why flagged</th>
</tr></thead><tbody>""")
    for f in flagged:
        cls, label = BADGE.get(f["status"], ("badge-neutral", f["status"]))
        add(f"<tr><td><code>{esc(f['file'])}</code></td>"
            f"<td><span class='badge {cls}'>{esc(label)}</span></td>"
            f"<td>{f['rows_without_source']:,} / {f['rows']:,}</td>"
            f"<td class='small'>{esc(', '.join(f['third_party_hosts']) or '—')}</td>"
            f"<td class='small'>{esc(' · '.join(f['notes']) or f.get('parse_error') or '—')}</td></tr>")
    add("</tbody></table></div></section>")

    # method + reproduce
    add(f"""<section class="panel"><h2>Method &amp; how to reproduce</h2>
<pre class="small" style="overflow-x:auto;background:var(--surface-alt);padding:0.75rem;border-radius:8px">python3 scripts/verify_sources.py          # writes data/verification.json + summary
python3 scripts/verify_sources.py --strict # exit 1 if a critical file is unverified
python3 tools/build_verification_page.py   # re-renders this page from the register</pre>
<p class="small">Register generator SHA-256:
<code>{esc(reg['generator']['script_sha256'])}</code><br>
Official hosts accepted: <code>{esc(', '.join(reg['official_hosts']))}</code><br>
Critical files (must verify or the strict build fails): <code>{esc(', '.join(reg['critical_files']))}</code><br>
Critical files unverified in this run: <strong>{esc(', '.join(reg['critical_files_unverified']) or 'none')}</strong></p>
<p class="small">Status counts: {esc(', '.join(f'{k}={v}' for k, v in sorted(counts.items())))}</p>
</section>

<footer class="small">Research dashboard · Paper/demo only · Values without an official-source record are left
blank and flagged, never inferred. · <a href="review.html">Flagged &amp; Review</a> ·
<a href="data.html">Provenance</a> · <a href="COORDINATION.md">Coordination log</a></footer>
</main></body></html>""")

    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(body) + "\n")
    print(f"wrote {os.path.relpath(OUT, ROOT)} ({len(rows)} files, {len(flagged)} flagged)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
