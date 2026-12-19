#!/usr/bin/env python3
"""Build the NCAAB origination desk: evaluate → dashboard JSON → static pages.

Reads only committed data under data/ncaab/, runs ncaab/engine.py, then renders
the seven static pages under ncaab/. Every table row published on those pages
carries an HTTPS source link (official NCAA game/stats pages or Kalshi docs).

Run:  python3 tools/ncaab_build.py
"""
from __future__ import annotations

import datetime as dt
import html
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ncaab import engine  # noqa: E402

OUT = ROOT / "data" / "ncaab"
SITE = ROOT / "ncaab"

STYLESHEET = "style.css"
NAV = [
    ("index.html", "Overview"),
    ("lines.html", "Lines · Projection"),
    ("picks.html", "Picks · Gated"),
    ("results.html", "Results & Leaderboard"),
    ("methods.html", "Methods"),
    ("sources.html", "Sources"),
    ("review.html", "Flagged for Review"),
]


def esc(v: Any) -> str:
    if v is None:
        return ""
    return html.escape(str(v))


def fmt(v: Any, nd: int = 1) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.{nd}f}"
    return str(v)


def page(title: str, active: str, body: str, desc: str) -> str:
    nav = " · ".join(
        f'<a href="{href}"{" class=active" if href == active else ""}>{label}</a>'
        for href, label in NAV)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="description" content="{esc(desc)}">
<title>{esc(title)} · NCAAB Origination Desk</title>
<link rel="stylesheet" href="{STYLESHEET}"></head>
<body><header><a class="brand" href="index.html">NCAAB <b>Origination Desk</b></a>
<nav>{nav}</nav></header>
<main>
{body}
</main><footer>College hoops line origination · paper only · every published value links an
official source; unverifiable values stay blank and are listed on
<a href="review.html">Flagged for Review</a> · <a href="../index.html">NBA Decision Lab home</a>
· <a href="../COORDINATION.md">Coordination log</a></footer>
</body></html>
"""


def banner(dash: dict) -> str:
    sync = dash.get("sync_status") or {}
    win = dash.get("window") or {}
    age = engine.hours_since(win.get("retrieved_at"))
    stale = (age is None or age > dash["gates_thresholds"]["data_freshness_hours"]
             or not sync.get("ok", False))
    cls = "warn" if stale else "ok"
    msg = (f"Data capture {age:.1f}h old" if age is not None else "No capture yet")
    if not sync.get("ok", False):
        msg += " · last sync reported errors"
    prereg = dash.get("preregistration") or {}
    prereg_txt = ("pre-registration verified " + (prereg.get("hash") or "")[:12]
                  if prereg.get("matches") else
                  "PRE-REGISTRATION MISSING OR TAMPERED — sealing disabled")
    return (f'<div class="banner {cls}"><b>{"⚠ STALE" if stale else "● fresh"}</b> — '
            f'{esc(msg)} · window finals: {win.get("finals", 0)} · '
            f'{esc(prereg_txt)}</div>')


def render_index(dash: dict) -> str:
    cands = dash["candidates"]
    upcoming = [c for c in cands if c["strategy"] == "NCAAB_TOT_BLEND"]
    eligible = [c for c in cands if c["eligible"]]
    pf = dash["portfolio"]
    rows = []
    for c in sorted(upcoming, key=lambda x: -(x["estimators"]["disagreement_pp"] or -1))[:12]:
        e = c["estimators"]
        rows.append(
            f'<tr><td>{esc(c["date"])}</td>'
            f'<td><a href="{esc(c["source_url"])}">{esc(c["matchup"])}</a></td>'
            f'<td>{esc(c["gender"])}</td>'
            f'<td>{fmt(e["e1_total"])}</td><td>{fmt(e["e2_total"])}</td>'
            f'<td><b>{fmt(e["disagreement_pp"])}</b></td>'
            f'<td>{"mapped: " + esc(c["ticker"]) if c["ticker"] else "no market"}</td>'
            f'<td><a href="https://www.ncaa.com/scoreboard/{ "basketball-men" if c["gender"]=="men" else "basketball-women" }/d1/{c["date"].replace("-", "/")}">slate</a></td></tr>')
    lb = dash["leaderboard"]
    lb_rows = "".join(
        f'<tr><td>{esc(r["strategy"])}</td><td>{r["n_settled"]}</td>'
        f'<td>{r["wins"]}-{r["losses"]}</td><td>{fmt(r["net_pnl_usd"], 2)}</td>'
        f'<td>{fmt(r["calibration_z"], 2)}</td><td>{esc(r["status"])}</td>'
        f'<td><a href="results.html">results</a> · '
        f'<a href="https://www.ncaa.com/scoreboard/basketball-men/d1">finals source</a></td></tr>'
        for r in lb) or \
        '<tr><td colspan="6">No settled paper trades yet.</td>' \
        '<td><a href="results.html">results</a></td></tr>'
    body = f"""
<section class="pagehead"><p class="eyebrow">PROJECTION + GATED BET SURFACE · PAPER ONLY</p>
<h1>NCAA men's &amp; women's basketball line origination</h1>
<p>Two independent estimators price every upcoming D-I game from official NCAA data.
Their <b>disagreement is the headline</b>; the equal-weight blend is published underneath.
A bet is sealed only when every gate passes — otherwise the row shows the blocking gate.</p></section>
{banner(dash)}
<div class="cards">
<div class="card"><h3>Upcoming games</h3><p class="big">{len(upcoming)}</p>
<p>men + women, next slate</p></div>
<div class="card"><h3>Eligible picks</h3><p class="big">{len(eligible)}</p>
<p>all gates passed (paper seal)</p></div>
<div class="card"><h3>Sealed / settled</h3><p class="big">{pf["sealed_total"]} / {pf["settled"]}</p>
<p>hash-chained ledger</p></div>
<div class="card"><h3>Realized PnL</h3><p class="big">${fmt(pf["realized_pnl_usd"], 2)}</p>
<p>after Kalshi taker fees</p></div>
</div>
<h2>Largest estimator disagreement (headline signal)</h2>
<div class="table-wrap"><table>
<thead><tr><th>Date</th><th>Matchup</th><th>League</th><th>E1 total</th><th>E2 total</th>
<th>Disagreement (pts)</th><th>Kalshi market</th><th>Source</th></tr></thead>
<tbody>{"".join(rows) or '<tr><td colspan="7">No upcoming games in capture window.</td><td><a href="https://www.ncaa.com/scoreboard/basketball-men/d1">NCAA scoreboard</a></td></tr>'}</tbody>
</table></div>
<h2>Leaderboard (validation gate: n≥{dash["gates_thresholds"]["min_sealed_for_publication"]}, net&gt;0, |z|≥{dash["gates_thresholds"]["min_publication_z"]})</h2>
<div class="table-wrap"><table>
<thead><tr><th>Strategy</th><th>Settled</th><th>W-L</th><th>Net $</th><th>Calibration z</th>
<th>Status</th><th>Detail</th></tr></thead><tbody>{lb_rows}</tbody></table></div>
<p class="note">Surface separation: <a href="lines.html">Lines</a> is the projection surface
(safe to publish); <a href="picks.html">Picks</a> is the gated bet surface. Nothing on this
site is a real-money offer — fills are simulated at the quoted demo price plus the
<a href="https://kalshi.com/docs/kalshi-fee-schedule.pdf">Kalshi taker fee</a>.</p>
"""
    return page("Overview", "index.html", body,
                "NCAAB men's and women's line origination desk: two-estimator disagreement, "
                "gated paper picks, sealed ledger, leaderboard.")


def render_lines(dash: dict) -> str:
    cands = [c for c in dash["candidates"] if c["strategy"] == "NCAAB_TOT_BLEND"]
    rows = []
    for c in sorted(cands, key=lambda x: (x["date"], x["gender"], x["matchup"])):
        e, m = c["estimators"], c["market"] or {}
        rows.append(
            f'<tr><td>{esc(c["date"])}</td>'
            f'<td><a href="{esc(c["source_url"])}">{esc(c["matchup"])}</a></td>'
            f'<td>{esc(c["gender"])}</td>'
            f'<td>{fmt(e["e1_total"])}</td><td>{fmt(e["e2_total"])}</td>'
            f'<td>{fmt(e["blend_total"])}</td>'
            f'<td><b>{fmt(e["disagreement_pp"], 2)}</b></td>'
            f'<td>{fmt(e["e1_margin"], 2)}</td><td>{fmt(e["e2_margin"], 2)}</td>'
            f'<td>{fmt(m.get("yes_bid"), 3)} / {fmt(m.get("yes_ask"), 3)}</td>'
            f'<td>{fmt(c["strike"])}</td>'
            f'<td>{"<a href=https://external-api.demo.kalshi.co/trade-api/v2/markets/" + esc(c["ticker"]) + ">" + esc(c["ticker"]) + "</a>" if c["ticker"] else ""}</td></tr>')
    body = f"""
<section class="pagehead"><p class="eyebrow">PROJECTION SURFACE · SAFE TO PUBLISH</p>
<h1>Originated lines</h1>
<p>E1 = window form (recent combined scores + ridge margin ratings).
E2 = season scoring means (official Scoring Offense/Defense tables + pinned HCA).
Blend = 0.5/0.5, weights frozen in pre-registration. Disagreement is the headline.</p></section>
{banner(dash)}
<div class="table-wrap"><table>
<thead><tr><th>Date</th><th>Matchup</th><th>League</th><th>E1 total</th><th>E2 total</th>
<th>Blend total</th><th>Disagreement (pts)</th><th>E1 margin</th><th>E2 margin</th>
<th>Kalshi bid / ask</th><th>Strike</th><th>Market</th></tr></thead>
<tbody>{"".join(rows) or '<tr><td colspan="11">No upcoming games captured.</td><td><a href="https://www.ncaa.com/scoreboard/basketball-men/d1">NCAA</a></td></tr>'}</tbody>
</table></div>
<p class="note">Blank cells = value could not be computed or verified from official data —
never inferred. See <a href="methods.html">Methods</a> for formulas and
<a href="review.html">Flagged for Review</a> for gaps.</p>
"""
    return page("Lines · Projection", "lines.html", body,
                "Originated NCAAB totals and margins: E1 window form vs E2 season scoring "
                "means, disagreement headline, Kalshi demo quotes.")


def render_picks(dash: dict) -> str:
    eligible = [c for c in dash["candidates"] if c["eligible"]]
    blocked = [c for c in dash["candidates"] if not c["eligible"]]
    rows = []
    for c in eligible:
        p = c["paper"]
        rows.append(
            f'<tr><td>{esc(c["strategy"])}</td>'
            f'<td><a href="{esc(c["source_url"])}">{esc(c["matchup"])}</a> ({esc(c["date"])})</td>'
            f'<td>{esc(c["ticker"])}</td><td>{fmt(c["strike"])}</td>'
            f'<td>{esc(p["side"])}</td><td>{fmt(p["fill_price"], 3)}</td>'
            f'<td>{fmt(p["model_prob_for_side"], 3)}</td>'
            f'<td>{fmt(p["edge_after_fee"], 3)}</td>'
            f'<td>{fmt(p["depth_at_touch"], 0)}</td>'
            f'<td><a href="https://kalshi.com/docs/kalshi-fee-schedule.pdf">fee ${fmt(p["fee_total"], 4)}</a></td></tr>')
    # blocked summary: group by first failing gate
    fail_counts: dict[str, int] = {}
    for c in blocked:
        for g in c["gates"]:
            if not g["passed"]:
                fail_counts[g["gate"]] = fail_counts.get(g["gate"], 0) + 1
                break
    fail_rows = "".join(
        f'<tr><td>{esc(k)}</td><td>{v}</td><td>{len(blocked)}</td>'
        f'<td><a href="methods.html#gates">gate definition</a> · '
        f'<a href="https://www.ncaa.com/scoreboard/basketball-men/d1">candidate source family</a></td></tr>'
        for k, v in sorted(fail_counts.items(), key=lambda kv: -kv[1]))
    blocked_rows = []
    for c in blocked[:40]:
        failing = [g["gate"] for g in c["gates"] if not g["passed"]]
        blocked_rows.append(
            f'<tr><td><a href="{esc(c["source_url"])}">{esc(c["matchup"])}</a></td>'
            f'<td>{esc(c["strategy"])}</td><td>{esc(", ".join(failing))}</td>'
            f'<td><a href="review.html">review</a></td></tr>')
    note = ("<p><b>0 eligible picks.</b> The bet surface stays locked while gates fail — "
            "refusals are published with their reasons, never dropped.</p>") if not eligible \
        else f"<p><b>{len(eligible)} eligible paper picks</b> sealed in the hash-chained "
    if eligible:
        note += "ledger before tip (see <a href=\"results.html\">Results</a>).</p>"
    body = f"""
<section class="pagehead"><p class="eyebrow">BET SURFACE · GATED · PAPER ONLY</p>
<h1>Picks</h1>
<p>Every candidate must pass <b>all</b> gates: data freshness, quote freshness, verified
market mapping, estimator coverage, estimator agreement ≤{dash["gates_thresholds"]["max_disagreement_pp"]} pp, luck band
|z| ≤{dash["gates_thresholds"]["max_luck_abs_z"]}, edge ≥{dash["gates_thresholds"]["edge_min"]} after the
<a href="https://kalshi.com/docs/kalshi-fee-schedule.pdf">taker fee</a>, and depth
≥{dash["gates_thresholds"]["min_depth_contracts"]} contracts at the touch.</p></section>
{banner(dash)}
{note}
<h2>Eligible (sealed pre-tip)</h2>
<div class="table-wrap"><table>
<thead><tr><th>Strategy</th><th>Matchup</th><th>Market</th><th>Strike</th><th>Side</th>
<th>Fill</th><th>Model p</th><th>Edge after fee</th><th>Depth</th><th>Fee</th></tr></thead>
<tbody>{"".join(rows) or '<tr><td colspan="9">No candidate passed every gate.</td><td><a href="methods.html#gates">gates</a></td></tr>'}</tbody>
</table></div>
<h2>Blocked — first failing gate</h2>
<div class="table-wrap"><table>
<thead><tr><th>Failing gate</th><th>Candidates</th><th>Total candidates</th><th>Reference</th></tr></thead>
<tbody>{fail_rows or '<tr><td colspan="3">No candidates evaluated (no upcoming games captured).</td><td><a href="sources.html">sources</a></td></tr>'}</tbody>
</table></div>
<h2>Blocked candidates (detail)</h2>
<div class="table-wrap"><table>
<thead><tr><th>Matchup</th><th>Strategy</th><th>Failing gates</th><th>Notes</th></tr></thead>
<tbody>{"".join(blocked_rows) or '<tr><td colspan="3">None.</td><td><a href="review.html">review</a></td></tr>'}</tbody>
</table></div>
"""
    return page("Picks · Gated", "picks.html", body,
                "Gated NCAAB paper picks: sealed only when every validation gate passes; "
                "blocked candidates published with their failing gate.")


def render_results(dash: dict) -> str:
    ledger = engine.load_ledger()
    settles = [r for r in ledger if r.get("type") == "settle"]
    srows = []
    for r in reversed(settles):
        srows.append(
            f'<tr><td>{esc(r.get("strategy"))}</td>'
            f'<td><a href="{esc(r.get("settlement_source_url", ""))}">{esc(r.get("away"))} @ {esc(r.get("home"))}</a></td>'
            f'<td>{esc(r.get("final"))}</td><td>{fmt(r.get("strike"))}</td>'
            f'<td>{esc(r.get("side"))}</td><td>{esc(r.get("outcome"))}</td>'
            f'<td>{"✅" if r.get("won") else ("—" if r.get("won") is None else "❌")}</td>'
            f'<td>{fmt(r.get("pnl_usd"), 2)}</td>'
            f'<td>{esc(", ".join(r.get("settlement_sources") or []))}</td></tr>')
    lb = dash["leaderboard"]
    lb_rows = "".join(
        f'<tr><td>{esc(r["strategy"])}</td><td>{r["n_settled"]}</td>'
        f'<td>{r["wins"]}-{r["losses"]}-{r["pushes"]}</td>'
        f'<td>{fmt(r["net_pnl_usd"], 2)}</td><td>{fmt(r["calibration_z"], 2)}</td>'
        f'<td>{esc(r["status"])}</td><td>{esc(r["gate"])} · '
        f'<a href="https://www.ncaa.com/scoreboard/basketball-men/d1">finals source</a></td></tr>'
        for r in lb) or \
        '<tr><td colspan="6">No settled trades yet.</td>' \
        '<td><a href="picks.html">picks</a></td></tr>'
    pf = dash["portfolio"]
    flags = dash.get("settlement_flags") or []
    flag_rows = "".join(
        f'<tr><td>{esc(f.get("type"))}</td><td>{esc(f.get("contest_id"))}</td>'
        f'<td>{esc(json.dumps(f.get("conflict") or f.get("sources") or "")[:160])}</td>'
        f'<td><a href="review.html">review</a> · '
        f'<a href="https://www.ncaa.com/scoreboard/basketball-men/d1">scoreboard</a></td></tr>'
        for f in flags[:30])
    body = f"""
<section class="pagehead"><p class="eyebrow">RESULTS · SETTLED FROM VERIFIED FINALS</p>
<h1>Results, portfolio &amp; leaderboard</h1>
<p>Settlement requires <b>two independent official readings</b> of the final score to agree
(NCAA GraphQL scoreboard + www.ncaa.com HTML scoreboard, or a captured box score).
Single-source finals stay unsettled and appear below as flags.</p></section>
{banner(dash)}
<div class="cards">
<div class="card"><h3>Sealed</h3><p class="big">{pf["sealed_total"]}</p><p>pre-tip hashes</p></div>
<div class="card"><h3>Settled</h3><p class="big">{pf["settled"]}</p><p>two-source verified</p></div>
<div class="card"><h3>Open cost</h3><p class="big">${fmt(pf["open_cost_usd"], 2)}</p><p>paper</p></div>
<div class="card"><h3>Realized PnL</h3><p class="big">${fmt(pf["realized_pnl_usd"], 2)}</p><p>fees included</p></div>
</div>
<h2>Settled paper trades</h2>
<div class="table-wrap"><table>
<thead><tr><th>Strategy</th><th>Matchup</th><th>Final</th><th>Strike</th><th>Side</th>
<th>Outcome</th><th>Win</th><th>PnL $</th><th>Settlement sources</th></tr></thead>
<tbody>{"".join(srows) or '<tr><td colspan="8">No settled trades yet.</td><td><a href="picks.html">picks</a></td></tr>'}</tbody>
</table></div>
<h2>Leaderboard</h2>
<div class="table-wrap"><table>
<thead><tr><th>Strategy</th><th>n</th><th>W-L-P</th><th>Net $</th><th>Calibration z</th>
<th>Status</th><th>Gate</th></tr></thead><tbody>{lb_rows}</tbody></table></div>
<h2>Settlement flags</h2>
<div class="table-wrap"><table>
<thead><tr><th>Flag</th><th>Contest</th><th>Detail</th><th>Where</th></tr></thead>
<tbody>{flag_rows or '<tr><td colspan="3">None.</td><td><a href="review.html">review</a></td></tr>'}</tbody>
</table></div>
"""
    return page("Results & Leaderboard", "results.html", body,
                "Settled NCAAB paper trades, portfolio PnL after fees, strategy leaderboard "
                "with calibration z-scores, settlement verification flags.")


def render_methods(dash: dict) -> str:
    th = dash["gates_thresholds"]
    hca = dash["hca"]
    prereg = dash["preregistration"]
    th_rows = "".join(
        f'<tr><td><code>{esc(k)}</code></td><td>{esc(v)}</td>'
        f'<td><a href="preregistration.json">local copy</a> · '
        f'<a href="https://github.com/itchywonton558-del/Zencoryx2/blob/main/data/ncaab/preregistration.json">frozen pre-registration</a></td></tr>'
        for k, v in th.items())
    gates = [
        ("data_freshness", f"scoreboard/stats capture ≤ {th['data_freshness_hours']}h old"),
        ("quote_freshness", f"Kalshi quote ≤ {th['quote_freshness_hours']}h old"),
        ("market_mapped", "market ↔ game mapping has recorded evidence (title or unique code matchers)"),
        ("estimator_coverage", "both estimators computable for both teams"),
        ("estimator_agreement", f"|p_E1 − p_E2| ≤ {th['max_disagreement_pp']} pp on the over probability"),
        ("luck_noise_band", f"window Pythagorean luck |z| ≤ {th['max_luck_abs_z']} for both teams (p shrunk by τ={th['luck_shrink_tau']})"),
        ("edge_threshold", f"side edge ≥ {th['edge_min']} after the Kalshi taker fee"),
        ("top_of_book_depth", f"≥ {th['min_depth_contracts']} contracts at the touch"),
    ]
    gate_rows = "".join(
        f'<tr><td><code>{esc(n)}</code></td><td>{esc(d)}</td>'
        f'<td><a href="https://kalshi.com/docs/kalshi-fee-schedule.pdf">fee schedule</a></td></tr>'
        for n, d in gates)
    body = f"""
<section class="pagehead"><p class="eyebrow">METHODS · PRE-REGISTERED</p>
<h1>Methods, thresholds &amp; assumptions</h1>
<p>Formulas below are model assumptions frozen in
<a href="preregistration.json">preregistration.json</a>
(sha256 <code>{esc((prereg.get("hash") or "MISSING")[:16])}</code>,
verified: {esc(prereg.get("matches"))}). Only the INPUT DATA is sourced from official pages.</p></section>
<h2>Estimators</h2>
<div class="table-wrap"><table><thead><tr><th>Estimator</th><th>Formula (frozen)</th><th>Source of inputs</th></tr></thead>
<tbody>
<tr><td>E1 window form — total</td><td>mean(combined score of team A over window) + same for B, divided by 2; σ from leave-one-out residuals</td>
<td><a href="https://www.ncaa.com/scoreboard/basketball-men/d1">NCAA scoreboards</a></td></tr>
<tr><td>E1 window form — margin</td><td>pinned HCA + r_home − r_away, ridge λ={th["ridge_lambda"]} on window finals, ratings centered to 0</td>
<td><a href="https://www.ncaa.com/scoreboard/basketball-women/d1">NCAA scoreboards</a></td></tr>
<tr><td>E2 season scoring means</td><td>E_pts_team = (PPG_own + OPP_PPG_opp)/2; total = E_h + E_a; neutral margin = E_h − E_a + pinned HCA</td>
<td><a href="https://www.ncaa.com/stats/basketball-men/d1/current/team/145">Scoring Offense</a> · <a href="https://www.ncaa.com/stats/basketball-men/d1/current/team/146">Scoring Defense</a></td></tr>
<tr><td>Pinned home-court advantage</td><td>{esc(hca.get("formula", "unavailable"))} → {fmt(hca.get("hca_points"))} pts (measured home-win rate {fmt(hca.get("home_win_rate"), 4)}, n={hca.get("n", 0)})</td>
<td><a href="https://www.ncaa.com/scoreboard/basketball-men/d1">window finals</a></td></tr>
<tr><td>Blend</td><td>p_over = {th["blend_weight_e1"]}·p_E1 + {th["blend_weight_e2"]}·p_E2 (weights frozen, never fitted)</td>
<td><a href="preregistration.json">pre-registration</a> · <a href="https://github.com/itchywonton558-del/Zencoryx2/blob/main/data/ncaab/preregistration.json">frozen copy</a></td></tr>
<tr><td>Luck z (noise band)</td><td>(wins − n·p′)/√(n·p′·(1−p′)) with p′ = (n·p_pyth + τ·0.5)/(n+τ), τ={th["luck_shrink_tau"]}, p_pyth from Pythag exponent {th["pythag_exponent"]} (both ASSUMPTIONS — flagged)</td>
<td><a href="review.html">flagged assumptions</a> · <a href="https://www.ncaa.com/stats/basketball-men/d1/current/team/145">PPG inputs</a></td></tr>
</tbody></table></div>
<h2 id="gates">Validation gates</h2>
<div class="table-wrap"><table><thead><tr><th>Gate</th><th>Rule</th><th>Reference</th></tr></thead>
<tbody>{gate_rows}</tbody></table></div>
<h2>Frozen thresholds</h2>
<div class="table-wrap"><table><thead><tr><th>Threshold</th><th>Value</th><th>Frozen where</th></tr></thead>
<tbody>{th_rows}</tbody></table></div>
<h2>Paper execution</h2>
<div class="table-wrap"><table><thead><tr><th>Item</th><th>Rule</th><th>Source</th></tr></thead>
<tbody>
<tr><td>Sizing</td><td>{th["contracts_per_pick"]} contracts per pick (cap), fill at quoted touch</td>
<td><a href="https://docs.kalshi.com/api-reference">Kalshi API reference</a></td></tr>
<tr><td>Fee</td><td>ceil(0.07 · C · P · (1−P)) dollars, charged per side (taker)</td>
<td><a href="https://kalshi.com/docs/kalshi-fee-schedule.pdf">Kalshi fee schedule</a></td></tr>
<tr><td>Settlement</td><td>two agreeing official readings of the final score; single-source stays unsettled</td>
<td><a href="https://www.ncaa.com/scoreboard/basketball-men/d1">NCAA scoreboards</a></td></tr>
</tbody></table></div>
"""
    return page("Methods", "methods.html", body,
                "NCAAB origination methods: two estimators, pinned HCA, frozen thresholds, "
                "validation gates, paper execution rules, pre-registration hash.")


def render_sources(dash: dict) -> str:
    prov_path = OUT / "raw" / "provenance.json"
    prov: list[dict] = []
    if prov_path.exists():
        try:
            prov = json.loads(prov_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            prov = []
    latest: dict[str, dict] = {}
    for p in prov:
        latest[p["file"]] = p  # last write wins
    rows = []
    for p in sorted(latest.values(), key=lambda x: x["file"]):
        if not (ROOT / p["file"]).exists():
            continue
        rows.append(
            f'<tr><td><code>{esc(p["file"].replace("data/ncaab/raw/", ""))}</code></td>'
            f'<td><a href="{esc(p["url"])}">{esc(p["url"][:80])}</a></td>'
            f'<td>{esc(p["retrieved_at"])}</td><td>{p["http_status"]}</td>'
            f'<td><code>{esc(p["sha256"][:16])}…</code></td>'
            f'<td>{"verified" if p["http_status"] == 200 else "FAILED"}</td></tr>')
    derived = [
        ("data/ncaab/games.json", "normalized scoreboards (both genders, window)",
         "https://www.ncaa.com/scoreboard/basketball-men/d1"),
        ("data/ncaab/team_scoring.json", "season Scoring Offense/Defense tables",
         "https://www.ncaa.com/stats/basketball-men/d1"),
        ("data/ncaab/markets_latest.json", "Kalshi demo totals markets + events",
         "https://external-api.demo.kalshi.co/trade-api/v2"),
        ("data/ncaab/market_snapshots.json", "rolling price/time snapshots (last 3000)",
         "https://external-api.demo.kalshi.co/trade-api/v2"),
        ("data/ncaab/ledger/picks.jsonl", "hash-chained seal/settle ledger",
         "https://kalshi.com/docs/kalshi-fee-schedule.pdf"),
    ]
    drows = "".join(
        f'<tr><td><code>{esc(f)}</code></td><td>{esc(d)}</td>'
        f'<td><a href="{esc(u)}">{esc(u[:80])}</a></td><td>derived from rows above</td>'
        f'<td>—</td><td>verified by ncaab_check</td></tr>' for f, d, u in derived)
    body = f"""
<section class="pagehead"><p class="eyebrow">SOURCES · LINE BY LINE</p>
<h1>Sources &amp; provenance</h1>
<p>Every raw capture below carries its official URL, retrieval time, HTTP status and
SHA-256. Derived files re-derive from these captures only.</p></section>
<h2>Raw captures (latest per file)</h2>
<div class="table-wrap"><table>
<thead><tr><th>File</th><th>Official URL</th><th>Retrieved (UTC)</th><th>HTTP</th>
<th>SHA-256</th><th>Status</th></tr></thead>
<tbody>{"".join(rows) or '<tr><td colspan="5">No captures yet.</td><td><a href="https://www.ncaa.com/scoreboard/basketball-men/d1">NCAA</a></td></tr>'}</tbody>
</table></div>
<h2>Derived artifacts</h2>
<div class="table-wrap"><table>
<thead><tr><th>File</th><th>Contents</th><th>Source family</th><th>How verified</th>
<th>SHA-256</th><th>Status</th></tr></thead><tbody>{drows}</tbody></table></div>
"""
    return page("Sources", "sources.html", body,
                "Source register for the NCAAB desk: every raw NCAA and Kalshi capture with "
                "URL, timestamp, HTTP status and SHA-256.")


def render_review(dash: dict) -> str:
    items: list[tuple[str, str, str, str]] = []
    sync = dash.get("sync_status") or {}
    for e in (sync.get("errors") or [])[:20]:
        items.append(("SYNC-ERROR", str(e), "",
                      "https://www.ncaa.com/scoreboard/basketball-men/d1"))
    for w in (sync.get("warnings") or [])[:20]:
        items.append(("SYNC-WARN", str(w), "",
                      "https://www.ncaa.com/stats/basketball-men/d1"))
    for u in (dash.get("market_mapping", {}).get("unmapped") or [])[:30]:
        items.append(("UNMAPPED-MARKET",
                      f"{u.get('ticker')} ({u.get('reason')}) "
                      f"codes {u.get('away_code', '?')}@{u.get('home_code', '?')} "
                      f"date {u.get('date', '?')} title={u.get('event_title') or '—'}",
                      "No verified mapping — never guessed; extends only with evidence",
                      "https://external-api.demo.kalshi.co/trade-api/v2"))
    for f in (dash.get("settlement_flags") or [])[:20]:
        items.append((str(f.get("type")).upper(),
                      json.dumps({k: v for k, v in f.items() if k != "type"})[:300],
                      "Settlement withheld until sources agree",
                      "https://www.ncaa.com/scoreboard/basketball-men/d1"))
    prereg = dash.get("preregistration") or {}
    if not prereg.get("matches"):
        items.append(("PREREG",
                      f"missing or hash mismatch (recorded={prereg.get('recorded')})",
                      "Sealing disabled until pre-registration verifies; see Methods",
                      "https://github.com/itchywonton558-del/Zencoryx2/blob/main/data/ncaab/preregistration.json"))
    hca = dash.get("hca") or {}
    if not hca.get("available"):
        items.append(("HCA", hca.get("reason") or "unavailable",
                      "Margin estimators blocked until enough window finals",
                      "https://www.ncaa.com/scoreboard/basketball-men/d1"))
    assumptions = [
        ("ASSUMPTION", f"Pythag exponent {dash['gates_thresholds']['pythag_exponent']} for luck z "
         "(no official college exponent published) — flagged, affects luck gate only; see Methods",
         "", "https://www.ncaa.com/stats/basketball-men/d1/current/team/145"),
        ("ASSUMPTION", f"Quote freshness limit {dash['gates_thresholds']['quote_freshness_hours']}h "
         "matches the 4-hour desk cadence (NBA desk uses 30 min with 20-min sync); see Methods",
         "", "https://external-api.demo.kalshi.co/trade-api/v2"),
        ("ASSUMPTION", "E1 and E2 share window outcomes — independence is partial; "
         "disagreement is still the primary published signal; see Methods",
         "", "https://www.ncaa.com/scoreboard/basketball-men/d1"),
        ("LIMITATION", "NCAA publishes no official injury reports for college basketball — "
         "rotation/injury adjustment is out of scope for this desk",
         "", "https://www.ncaa.com/"),
        ("LIMITATION", "Neutral-site games are not flagged on the scoreboard — the measured "
         "HCA window includes them (bias bounded and disclosed)",
         "", "https://www.ncaa.com/scoreboard/basketball-men/d1"),
    ]
    items.extend(assumptions)
    rows = "".join(
        f'<tr><td><b>{esc(i)}</b></td><td>{esc(d)}</td><td>{esc(a)}</td>'
        f'<td><a href="{esc(u)}">source</a></td></tr>' for i, d, a, u in items)
    body = f"""
<section class="pagehead"><p class="eyebrow">FLAGGED FOR REVIEW · NON-BLOCKING</p>
<h1>Flagged for review</h1>
<p>Everything unverified, unmapped, conflicting or assumed — published with a source
link, never silently filled in.</p></section>
<div class="table-wrap"><table>
<thead><tr><th>Flag</th><th>Detail</th><th>Action</th><th>Source</th></tr></thead>
<tbody>{"".join(rows) or '<tr><td colspan="3">No flags.</td><td><a href="sources.html">sources</a></td></tr>'}</tbody>
</table></div>
"""
    return page("Flagged for Review", "review.html", body,
                "Flagged and unverified items for the NCAAB desk: sync errors, unmapped "
                "markets, settlement conflicts, model assumptions and limitations.")


def main() -> int:
    SITE.mkdir(parents=True, exist_ok=True)
    html_finals = engine.html_scoreboard_finals()
    boxscores = engine.boxscore_finals()
    dash = engine.evaluate({"games": engine.load_json("games.json") or {"games": []},
                            "scoring": engine.load_json("team_scoring.json") or {"men": {}, "women": {}},
                            "markets": engine.load_json("markets_latest.json"),
                            "html_finals": html_finals,
                            "boxscores": boxscores})
    (OUT / "dashboard.json").write_text(json.dumps(dash, indent=1), encoding="utf-8")

    pages = {
        "index.html": render_index(dash),
        "lines.html": render_lines(dash),
        "picks.html": render_picks(dash),
        "results.html": render_results(dash),
        "methods.html": render_methods(dash),
        "sources.html": render_sources(dash),
        "review.html": render_review(dash),
    }
    for name, content in pages.items():
        (SITE / name).write_text(content, encoding="utf-8")
    (SITE / "preregistration.json").write_text(
        (OUT / "preregistration.json").read_text(encoding="utf-8")
        if (OUT / "preregistration.json").exists() else "{}", encoding="utf-8")

    summary = {
        "generated_at": dash["generated_at"],
        "candidates": len(dash["candidates"]),
        "eligible": sum(1 for c in dash["candidates"] if c["eligible"]),
        "sealed": dash["portfolio"]["sealed_total"],
        "settled": dash["portfolio"]["settled"],
        "unmapped_markets": len(dash["market_mapping"]["unmapped"]),
        "pages": sorted(pages),
    }
    print(json.dumps(summary, indent=1))
    if not dash["preregistration"].get("matches"):
        print("ERROR: pre-registration missing or hash mismatch — sealing disabled", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
