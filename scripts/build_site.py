#!/usr/bin/env python3
"""Generates the GitHub Pages site (root *.html) from data/*.json. Stdlib only.

Every table row that carries a value includes an official source link. Unverified values are
shown as UNVERIFIED (never filled in). Run after every data change: python3 scripts/build_site.py
"""
import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
sys.path.insert(0, str(ROOT))
from nba_lab import ledger  # noqa: E402


def J(rel, default=None):
    p = DATA / rel
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def e(x):
    return html.escape("" if x is None else str(x))


SRC = {s["id"]: s for s in J("sources.json", [])}


REPO = "https://github.com/itchywonton558-del/Zencoryx2/blob/main/"


def repo_link(path: str, label: str = "repository record") -> str:
    """Internal records (not official sites) link to their file in the repository, over HTTPS."""
    return f'<a href="{e(REPO + path)}" rel="noopener">{e(label)}</a>'


def src_links(ids: str, fallback: str = "data/sources.json") -> str:
    out = []
    for sid in [x.strip() for x in (ids or "").split(",") if x.strip()]:
        s = SRC.get(sid)
        if s:
            mark = "" if s["verified"] else ' <span class="bad">UNVERIFIED</span>'
            out.append(f'<a href="{e(s["official_url"])}" rel="noopener">{e(sid)}</a>{mark}')
        else:
            out.append(f'{e(sid)} <span class="ref">(internal)</span> ' + repo_link(fallback, "record"))
    return " · ".join(out) if out else repo_link(fallback, "repository record (no external source)")


def ext(url: str, label: str | None = None) -> str:
    return f'<a href="{e(url)}" rel="noopener">{e(label or url)}</a>'


def status_chip(s: str) -> str:
    cls = "ok" if s.startswith("Done") else ("warn" if s.startswith(("Partial", "Not started")) else "bad")
    return f'<span class="chip {cls}">{e(s)}</span>'


def table(headers, rows, empty="No rows yet."):
    if not rows:
        return f'<p class="empty">{e(empty)}</p>'
    th = "".join(f"<th>{e(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="tablewrap"><table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


NAV = [
    ("Overview", [("index.html", "Home"), ("summary.html", "Executive summary")]),
    ("Trade (Kalshi)", [("kalshi.html", "Live markets")]),
    ("Research", [("projection.html", "Projection (publishable)"), ("bet.html", "Bet (gated)"),
                  ("strategy.html", "Strategy lab"), ("requirements.html", "Requirements"),
                  ("ledger.html", "Ledger")]),
    ("NBA data", [("injuries.html", "Injuries"), ("results.html", "Results feed"), ("data.html", "Data & methods")]),
    ("Governance", [("sources.html", "Sources"), ("questions.html", "Open questions"),
                    ("suggestions.html", "Suggestions"), ("limitations.html", "Limitations"),
                    ("review.html", "Flagged for review")]),
]


def page(fname, title, body, lede=""):
    nav = "".join(
        f'<div class="navgroup"><span>{e(g)}</span>' +
        "".join(f'<a href="{f}"{cls}>{e(t)}</a>' for f, t in items for cls in [' class="on"' if f == fname else ""]) + "</div>"
        for g, items in NAV)
    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)} · NBA Decision Lab</title><link rel="stylesheet" href="style.css">
<meta name="description" content="Evidence-first NBA and Kalshi research dashboard. Paper trading only.">
</head><body>
<aside class="side"><a class="brand" href="index.html">NBA <b>Decision Lab</b></a>{nav}
<p class="fine">Paper trading only. Not financial advice.<br>Generated {e(GEN)}</p></aside>
<main><header class="pagehead"><h1>{e(title)}</h1><p class="lede">{e(lede)}</p></header>
{body}
<footer>Values without an official source are shown as UNVERIFIED or left blank. Repository:
<a href="https://github.com/itchywonton558-del/Zencoryx2">github.com/itchywonton558-del/Zencoryx2</a> ·
<a href="COORDINATION.md">Coordination log</a></footer></main></body></html>
"""
    (ROOT / fname).write_text(doc, encoding="utf-8")


def card(label, value, note, href=None):
    inner = f'<span>{e(label)}</span><strong>{e(value)}</strong><small>{e(note)}</small>'
    return f'<a class="card" href="{href}">{inner}</a>' if href else f'<div class="card">{inner}</div>'


GEN = (J("status.json", {}) or {}).get("generated_at", "not yet")
STATUS = J("status.json", {}) or {}
REQS = J("requirements.json", [])
QS = J("questions.json", [])
SUGG = J("suggestions.json", [])
LIM = J("limitations.json", [])
FLAG = J("flagged.json", [])
SAS = J("config/model_assumptions.json", [])
INJ = [json.loads(x) for x in (DATA / "injuries/index.jsonl").read_text().splitlines() if x.strip()] \
    if (DATA / "injuries/index.jsonl").exists() else []


def state_label(block):
    return (block or {}).get("state", "not run")


def build_index():
    k = STATUS.get("kalshi", {})
    inj = STATUS.get("injuries", {})
    unverified = sum(1 for s in SRC.values() if not s["verified"])
    cards = "".join([
        card("Kalshi demo feed", state_label(k).upper(), k.get("reason", "last run status"), "kalshi.html"),
        card("Injury PDFs archived", str(len(INJ)), inj.get("reason") or "official ak-static PDFs, timestamped", "injuries.html"),
        card("Validated strategies", "0", "no pre-registered strategy has passed gates", "strategy.html"),
        card("Paper trades", "0", "none placed: no strategy is frozen", "strategy.html"),
        card("Official NBA results", "0 games", "feed not connected (blocked)", "results.html"),
        card("Flagged for review", str(len(FLAG)), "items needing manual review", "review.html"),
        card("Unverified sources", str(unverified), "rows without a verified official check", "sources.html"),
    ])
    body = f"""
<section class="cards">{cards}</section>
<section class="panel"><h2>Where things stand</h2>
<p>This is a research workspace. It does not yet publish picks or claim profitability. Live Kalshi and
official NBA data could not be retrieved from the build sandbox, so every such value is blank or flagged.
The scheduled job (GitHub Actions) is where live pulls and paper trades run.</p>
<p><a class="button" href="kalshi.html">Open live markets</a> <a class="button secondary" href="summary.html">Read executive summary</a>
<a class="button secondary" href="review.html">See flagged items</a></p></section>
<section class="panel"><h2>Categories</h2>
{table(["Area", "What it covers", "Open", "Source"], [
  ["Trade (Kalshi)", "Live price charts, liquidity, >= $0.10 moves, resolutions", '<a href="kalshi.html">kalshi.html</a>', ext("https://docs.kalshi.com/getting_started/demo_env", "Kalshi demo docs (S01)")],
  ["Research", "Projections (safe to publish), gated bets, strategy pre-registrations, ledger", '<a href="strategy.html">strategy.html</a>', repo_link("research/README.md", "research toolkit README")],
  ["NBA data", "Injury PDF archive, results feed, data and method notes", '<a href="injuries.html">injuries.html</a>', ext("https://official.nba.com/nba-injury-report-2025-26-season/", "NBA official injury report (S13)")],
  ["Governance", "Sources, open questions, suggestions, limitations, flagged items", '<a href="sources.html">sources.html</a>', repo_link("data/sources.json", "source register")]])}</section>"""
    page("index.html", "NBA Decision Lab", body,
         "Evidence-first NBA projections and Kalshi paper-trading research. Start here.")


def build_summary():
    body = f"""
<section class="panel"><h2>Bottom line</h2>
<p><strong>No profitable strategy has been demonstrated.</strong> The repository has the machinery to test one
(pre-registration, paper fills, validation gates, tamper-evident ledger), but it has no verified live data, no
verified official NBA feed, and no settled paper trades yet.</p></section>
<section class="panel"><h2>What exists</h2>{table(["Component", "State", "Source"], [
  ["Kalshi client (Ed25519 signing, order-book parsing, paper fills)", "Written and unit-tested; not run against live demo", src_links("S01,S05,S09")],
  ["Injury PDF archive with diff", "Written and tested on synthetic PDF lines; live retrieval blocked in sandbox", src_links("S13,S14")],
  ["Pre-registration + freeze + bet refusal", "Written and tested", repo_link("nba_lab/prereg.py", "code")],
  ["Validation gates (bootstrap CI, permutation, BH-FDR, luck z)", "Written and tested", repo_link("nba_lab/validation.py", "code")],
  ["Hash-chain ledger", "Written and tested", repo_link("nba_lab/ledger.py", "code")],
  ["Official NBA schedule / results / team stats", "Not connected", src_links("S16,S17")],
  ])}</section>
<section class="panel"><h2>Decisions that cannot yet be made</h2>
<p>See the <a href="questions.html">open questions</a>. The key blockers are: the Kalshi live listing has not been
verified, no official results feed is connected, no fee schedule is verified, and no model output has been tested out of sample.</p></section>
<section class="panel"><h2>Next steps (automated)</h2><ol>
<li>Run the scheduled job in GitHub Actions to confirm Kalshi demo authentication and capture snapshots.</li>
<li>Connect the official NBA schedule and final-score pages, with the exact URLs recorded in sources.</li>
<li>Pre-register at most a few hypotheses before any bet, then accumulate out-of-sample paper results.</li>
</ol></section>"""
    page("summary.html", "Executive summary", body, "What we know, what we do not, and the next steps.")


def build_projection():
    rows = []
    for t, note, ids in [("Team ratings (two estimators)", "Blocked: needs official team stats", "S17"),
                    ("Home-win rate (pinned)", "Blocked: needs official final scores", "S16"),
                    ("Rest / back-to-back / 3-in-4", "Code ready; needs official schedule", "S16"),
                    ("Travel distance", "Blocked: arena coordinates unverified", "S18"),
                    ("Injury-adjusted minutes", "Code ready; needs player minutes", "S17"),
                    ("Projected total (possessions x PPP)", "Code ready; needs official pace/PPP", "S17")]:
        rows.append([e(t), '<span class="bad">blank (no verified value)</span>', e(note), src_links(ids)])
    body = f"""
<section class="panel notice"><strong>Projection surface</strong> — safe to publish. Contains estimates only, with no
betting recommendations. Values stay blank until they come from a verified official source.</section>
<section class="panel"><h2>Projection inputs and status</h2>{table(["Input", "Value", "Status / blocker", "Source"], rows)}</section>"""
    page("projection.html", "Projection (publishable)", body, "Model inputs and estimates. No bets are offered here.")


def build_bet():
    gates = [
        ["Frozen pre-registration exists", "Locked", "No strategy file in data/prereg/"],
        ["Pre-registration hash verified", "Locked", "Depends on the above"],
        ["Validation gates passed", "Locked", "No strategy has been evaluated out of sample"],
        ["Provenance verified (official sources)", "Locked", "Official NBA feed not connected (S16)"],
        ["Team luck within noise band", "Locked", "No team data yet"],
        ["Kalshi demo connection verified", "Locked", "Not run from sandbox (L01)"],
    ]
    gates = [g + [src_links(sid, "data/config/model_assumptions.json")] for g, sid in zip(gates, ["S16", "S20", "", "S16", "S17", "S05"])]
    body = f"""
<section class="panel notice bad-border"><strong>Bet surface is locked.</strong> No picks, parlays, or
player-prop combinations are published. Each gate below must pass before any pick appears on this page.</section>
<section class="panel"><h2>Gates</h2>{table(["Gate", "State", "Reason", "Source"], gates)}</section>
<section class="panel"><h2>Picks</h2>{table(["Slate", "Matchup", "Pick", "Rotation availability", "Model vs market", "Ledger hash", "Settled", "Source"], [], empty="No picks: all gates locked.")}</section>"""
    page("bet.html", "Bet (gated)", body, "Gated surface. Kept separate from projections.")


def build_strategy():
    preg = []
    pdir = DATA / "prereg"
    for p in sorted(pdir.glob("*.json")):
        rec = json.loads(p.read_text())
        preg.append([e(rec["spec"]["strategy_id"]), e(rec["frozen_at"]), e(rec["spec_sha256"][:16]) + "…",
                     e(", ".join(rec["spec"].get("bet_types", []))), src_links(",".join(rec["spec"].get("sources", [])) or "", "data/prereg/" + p.name)])
    hyps_src = ["S16", "S14", "S16", "S17", "S16"]
    hyps = [
        ["H1 Market-anchored model", "Blend model line with closing line; weight by out-of-sample log-loss", "Closing lines + official results", "untested", "S16"],
        ["H2 Injury minutes redistribution", "Star-out replacement shares mispriced by market", "Injury PDFs (S13,S14) + minutes", "untested", "S14"],
        ["H3 Rest / back-to-back fatigue", "Rest flags shift win probability beyond market", "Official schedule", "untested", "S16"],
        ["H4 Total via possessions x PPP", "Totals line mispriced vs possessions x PPP", "Official team stats", "untested", "S17"],
        ["H5 Parlay correlation", "Correlated legs priced naively by market", "Measured rho from settled data", "untested", "S16"],
    ]
    hyps = [h[:4] + [src_links(h[4], "data/requirements.json")] for h in hyps]
    body = f"""
<section class="panel"><h2>Pre-registered strategies</h2>
<p>A strategy is frozen (signal, thresholds, universe, settlement rule) before its first bet. Edits after freezing
break the hash and block betting.</p>{table(["Strategy", "Frozen at (UTC)", "Spec sha256", "Bet types", "Sources"], preg, empty="No strategies pre-registered yet.")}</section>
<section class="panel"><h2>Hypotheses under test (none tested yet)</h2>{table(["Hypothesis", "Claim to falsify", "Data needed", "Status", "Source"], hyps)}</section>
<section class="panel"><h2>Leaderboard</h2>{table(["Rank", "Strategy", "OOS bets", "Mean return / $1", "95% CI lower", "Permutation p", "Gates"], [], empty="Empty: no strategy has been evaluated.")}</section>
<section class="panel"><h2>Validation gates applied to every strategy</h2>
<ul><li>Pre-registration frozen before the first bet</li><li>Every input has a verified official source</li>
<li>Team luck within |z| &le; 2 (noise band)</li><li>Enough out-of-sample bets (set per strategy)</li>
<li>Bootstrap 95% CI of return excludes zero</li><li>Permutation p &lt; 0.05</li><li>Benjamini-Hochberg q &lt; 0.10 across the family</li></ul></section>"""
    page("strategy.html", "Strategy lab", body, "Hypotheses, frozen pre-registrations, and validation gates.")


def build_requirements():
    rows = [[e(r["id"]), e(r["area"]), e(r["requirement"]), status_chip(r["status"]), e(r["notes"]), src_links(r["source_ids"])]
            for r in REQS]
    body = f"""<section class="panel"><p>Full requirement list from the project brief, with status. Status is what the repository
can show today, not a promise.</p>{table(["ID", "Area", "Requirement", "Status", "Notes", "Sources"], rows)}</section>"""
    page("requirements.html", "Requirements tracker", body, "Every requirement, its current state, and the sources behind it.")


def build_ledger():
    entries = ledger.load(DATA / "ledger/ledger.jsonl")
    v = J("ledger/verify.json", {}) or {}
    rows = [[e(x["seq"]), e(x["recorded_at"]), e(x["kind"]), e(x["entry_hash"][:16]) + "…", e(x["prev_hash"][:16]) + "…", repo_link("data/ledger/ledger.jsonl", "ledger file")] for x in entries[-200:]]
    chk = "OK" if v.get("ok") else ("not run" if not v else "FAILED")
    body = f"""<section class="panel"><h2>Verification</h2>
<p>Result: <strong>{e(chk)}</strong> · entries: {e(v.get('count', 0))} · head hash: <code>{e(str(v.get('head', ''))[:32])}…</code></p>
<p>Each entry hashes its payload and links to the previous entry. Publishing the head hash in a git commit before tip-off
fixes the time; re-running verification after settlement detects any edit.</p></section>
<section class="panel"><h2>Entries (latest 200)</h2>{table(["Seq", "Recorded (UTC)", "Kind", "Entry hash", "Prev hash", "Source"], rows, empty="Ledger is empty: no picks have been published.")}</section>"""
    page("ledger.html", "Tamper-evident ledger", body, "Hash-chained record of published picks and data batches.")


def build_injuries():
    ban = (STATUS.get("injuries", {}) or {}).get("banner", {})
    rows = []
    for r in INJ[-200:]:
        d = r.get("diff_vs_previous", {})
        rows.append([e(r.get("report_revision_label") or "unknown"), e(r["retrieved_at_utc"]), e(r["sha256"][:16]) + "…",
                     e(d.get("n_added", "")), e(d.get("n_removed", "")), e("first archive" if d.get("changed") is None and "note" in d else ("changed" if d.get("changed") else "no change")),
                     f'<a href="{e(r["url"])}">PDF</a> <span class="ref">(S14)</span>'])
    banner = (f'Latest revision: <strong>{e(ban.get("latest_revision") or "none")}</strong> · '
              f'Retrieved (UTC): <strong>{e(ban.get("latest_retrieval") or "none")}</strong> · '
              f'Status: {e(ban.get("status", "no official report archived yet"))}')
    body = f"""<section class="panel banner">{banner}</section>
<section class="panel notice"><p>Official rules and PDF location: <a href="https://official.nba.com/nba-injury-report-2025-26-season/">official.nba.com injury report</a> (S13). Every archived PDF is stored with its retrieval time and sha256; consecutive reports are diffed line by line.</p></section>
<section class="panel"><h2>Archived reports</h2>{table(["Report revision (ET, from file name)", "Retrieved (UTC)", "sha256", "Lines added", "Lines removed", "Change vs previous", "Official link"], rows, empty="No injury PDF archived yet. The scheduled job retrieves the official PDFs; the last attempt was blocked in this sandbox (see status).")}</section>
<section class="panel"><h2>Player status changes</h2><p class="empty">None yet.</p></section>"""
    page("injuries.html", "Injuries", body, "Official injury report archive with revision and retrieval times.")


def build_results():
    games = J("games.json", {"games": []})["games"]
    rows = [[e(g.get("date")), e(g.get("away")), e(g.get("home")), e(g.get("final_score")), e(g.get("quarters")), src_links(g.get("source_ids", ""))] for g in games]
    body = f"""<section class="panel notice"><p>One row per game: date, teams, final score, quarter scores. A row is added only
after the official final score is verified. Settlement of the sealed ledger waits for these rows. Official schedule endpoint: <span class="ref">S16 (not yet verified)</span>.</p></section>
<section class="panel">{table(["Date", "Away", "Home", "Final", "Quarters", "Source"], rows, empty="No verified final scores yet. The official results feed is not connected (R08).")}</section>"""
    page("results.html", "Results feed", body, "Official per-game results. Settled only from verified finals.")


def build_data():
    rows = [[e(a["id"]), e(a["name"]), e(a["value"]), e(a["basis"]), src_links(a["ref"] if a["ref"].startswith("S") else "", "data/config/model_assumptions.json")] for a in SAS]
    body = f"""<section class="panel"><h2>Model assumptions (for review)</h2>{table(["ID", "Name", "Value", "Basis", "Ref"], rows)}</section>
<section class="panel"><h2>Method summary</h2><ul>
<li><strong>Luck:</strong> z = (actual wins - expected) / sqrt(sum p(1-p)); outside |z| &gt; 2 blocks picks that lean on the team.</li>
<li><strong>Home court:</strong> pinned to the measured home-win rate, not fitted.</li>
<li><strong>Parlays:</strong> P(A and B) = pA·pB + rho·sqrt(pA(1-pA)pB(1-pB)); the naive product is always shown beside it.</li>
<li><strong>Total:</strong> possessions x points-per-possession, per team, summed.</li>
<li><strong>Market blend:</strong> weight on the closing line chosen to minimise out-of-sample log-loss.</li>
<li><strong>Minutes:</strong> top-8 shares; a player out has their share redistributed proportionally to remaining top-8 players.</li>
<li><strong>Paper fills:</strong> buy-YES fills only against displayed depth within the limit price; unfilled size is recorded.</li></ul></section>"""
    page("data.html", "Data & methods", body, "How numbers are produced and which assumptions they rest on.")


def build_sources():
    rows = []
    for s in SRC.values():
        v = '<span class="chip ok">verified</span>' if s["verified"] else '<span class="chip bad">UNVERIFIED</span>'
        rows.append([e(s["id"]), e(s["category"]), e(s["item"]), e(s["value"]), v, e(s["how_checked"]),
                     f'<a href="{e(s["official_url"])}">{e(s["official_url"])}</a>'])
    body = f"""<section class="panel"><p>Every source row links to an official site. "Verified" means the page itself was fetched and
read in this session. Unverified rows remain blank in the data and are not used for any calculation.</p>
{table(["ID", "Category", "Item", "Value", "Verified", "How checked", "Official link"], rows)}</section>"""
    page("sources.html", "Sources", body, "Every external source, what it supports, and whether it was checked.")


def build_questions():
    rows = [[e(q["id"]), e(q["question"]), e(q["current_state"]), e(q["how_to_close"]), src_links(q["source_or_ref"] if q["source_or_ref"][:1] in "SR" and q["source_or_ref"][1:2].isdigit() else "", "data/questions.json")] for q in QS]
    body = f"""<section class="panel"><p>Questions that must be answered before any decision can reasonably be made, and how to close each.</p>
{table(["ID", "Question", "Current state", "How to close", "Source"], rows)}</section>"""
    page("questions.html", "Open questions", body, "What we know, what we do not, and how to find the missing information.")


def build_suggestions():
    rows = [[e(s["id"]), e(s["suggestion"]), e(s["review_status"]), e(s["rationale"]), repo_link("data/suggestions.json")] for s in SUGG]
    body = f"""<section class="panel"><p>Site and process suggestions. Status changes are made by editing data/suggestions.json in a reviewed change.</p>
{table(["ID", "Suggestion", "Review status", "Why", "Source"], rows)}</section>"""
    page("suggestions.html", "Suggestions", body, "Ideas to improve decision-making, for review and change requests.")


def build_limitations():
    rows = [[e(x["id"]), e(x["area"]), e(x["detail"]), e(x["action"]), repo_link("data/limitations.json")] for x in LIM]
    body = f"""<section class="panel"><p>Limits of the connected tools and this session, for manual review.</p>
{table(["ID", "Area", "Detail", "Action", "Source"], rows)}</section>"""
    page("limitations.html", "Limitations", body, "Connected-tool and environment limits, logged for review.")


def build_review():
    rows = []
    for f in FLAG:
        rows.append([e(f["id"]), e(f["type"]), e(f["detail"]), e(f["action"]),
                     f'<a href="{e(f["source_url"])}">{e(f["source_url"])}</a>' if f["source_url"] else repo_link("data/flagged.json", "flag record (no external source)"),
                     e(f["status"])])
    body = f"""<section class="panel notice"><strong>Flagged for Review.</strong> These irregularities and unverified items do not
block the site. They are listed here with source links for manual review and change requests.</section>
<section class="panel">{table(["ID", "Type", "Detail", "Action", "Source", "Status"], rows)}</section>"""
    page("review.html", "Flagged for review", body, "Irregularities, unverified items, and open risks, with source links.")


def build_static_kalshi():
    body = """<section class="panel" id="status"><p class="empty">Loading live data…</p></section>
<section class="panel"><h2>Price chart</h2>
<div class="controls">
<label>Market <select id="ticker"></select></label>
<label>Window <select id="window">
<option value="60">Last 60 seconds</option><option value="900" selected>Last 15 minutes</option>
<option value="21600">Last 6 hours</option><option value="86400">Last 24 hours</option><option value="0">All</option>
</select></label><span class="fine">Snapshots arrive on the job schedule, so the finest step is one snapshot, not one second.</span></div>
<div id="chart"></div></section>
<section class="panel"><h2>Liquidity at the top of the book</h2><div id="liq"></div></section>
<section class="panel"><h2>Live markets, grouped by event</h2><div id="markets"></div></section>
<section class="panel"><h2>Moves of $0.10 or more</h2><p class="fine">Cause attribution is UNATTRIBUTED until a verified source link is added.</p><div id="moves"></div></section>
<section class="panel"><h2>Resolved markets (official result)</h2><div id="resolved"></div></section>
<script src="app.js"></script>"""
    page("kalshi.html", "Live markets (Kalshi demo)", body,
         "Tracks Kalshi NBA-related markets from the demo account until they resolve. Auto-refreshes every 60 seconds.")


def main():
    build_index(); build_summary(); build_projection(); build_bet(); build_strategy(); build_requirements()
    build_ledger(); build_injuries(); build_results(); build_data(); build_sources(); build_questions()
    build_suggestions(); build_limitations(); build_review(); build_static_kalshi()
    print("site built")


if __name__ == "__main__":
    main()
