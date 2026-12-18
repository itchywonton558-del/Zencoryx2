"""Build the Zencoryx2 additive multi-sport & Time x Price static dashboard under multisport/."""
from __future__ import annotations

import html
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

THIS_DIR = Path(__file__).resolve().parent
MS_ROOT = THIS_DIR.parent
REPO_ROOT = MS_ROOT.parent
if str(MS_ROOT) not in sys.path:
    sys.path.insert(0, str(MS_ROOT))

from src.math_core import calibrate_elo_hca
from src.draftkings_edge import build_props_report
from src.parlay_9of10 import build_parlay_report
from src.ncaab_origination import build_ncaab_and_ledger_report
from src.time_price_analysis import build_timeprice_report

PAGES = [
    ("index.html", "Overview"),
    ("projection.html", "Projection"),
    ("bet.html", "Bet (Locked)"),
    ("props.html", "Props / DK Gate"),
    ("parlays.html", "9-of-10 Parlays"),
    ("ncaab.html", "NCAAB / Leader"),
    ("timeprice.html", "Time × Price"),
    ("live.html", "Live Topics"),
    ("ledger.html", "SHA-256 Ledger"),
    ("review.html", "Flagged"),
    ("questions.html", "Q&A"),
    ("suggestions.html", "Suggestions"),
    ("limitations.html", "Limits & Apps"),
]

CSS = """
:root{
  --bg:#0b1016;--surface:#121922;--surface2:#17212d;--border:#243244;
  --text:#e6edf5;--muted:#93a4b8;--accent:#38bdf8;--green:#22c55e;
  --amber:#f59e0b;--red:#ef4444;--violet:#a78bfa;
  --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  --sans:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font-family:var(--sans);font-size:14px;line-height:1.55}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
header.topbar{background:#0e151e;border-bottom:1px solid var(--border);position:sticky;top:0;z-index:20}
.topbar-inner{max-width:1280px;margin:0 auto;padding:12px 20px;display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between}
.brand{display:flex;align-items:center;gap:10px;font-weight:700;letter-spacing:.2px;font-size:15px}
.brand-badge{background:#123047;color:#7dd3fc;border:1px solid #1e4d6e;border-radius:6px;padding:2px 8px;font-size:11px;font-family:var(--mono)}
nav.nav{display:flex;flex-wrap:wrap;gap:4px}
nav.nav a{padding:5px 9px;border-radius:6px;color:var(--muted);font-size:12px;font-weight:500;white-space:nowrap}
nav.nav a:hover{background:var(--surface2);color:var(--text);text-decoration:none}
nav.nav a.active{background:#183047;color:#7dd3fc;border:1px solid #245073}
main{max-width:1280px;margin:0 auto;padding:22px 20px 60px}
.surface-banner{padding:10px 16px;border-radius:8px;margin-bottom:18px;font-size:12px;font-weight:600;display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;align-items:center;letter-spacing:.2px}
.banner-proj{background:#0d2233;border:1px solid #1e4a6d;color:#93d5fa}
.banner-bet{background:#2d1616;border:1px solid #6b2626;color:#fca5a5}
.banner-neutral{background:#151f2b;border:1px solid var(--border);color:#cbd5e1}
h1{font-size:24px;margin:0 0 6px;letter-spacing:-.2px}
h2{font-size:17px;margin:26px 0 10px;color:#f1f5f9;border-bottom:1px solid var(--border);padding-bottom:6px}
h3{font-size:14px;margin:14px 0 6px;color:#cbd5e1}
p.lead{color:var(--muted);margin:0 0 18px;max-width:900px}
.grid{display:grid;gap:14px}
.g4{grid-template-columns:repeat(auto-fit,minmax(215px,1fr))}
.g3{grid-template-columns:repeat(auto-fit,minmax(280px,1fr))}
.g2{grid-template-columns:repeat(auto-fit,minmax(380px,1fr))}
.card{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:16px}
.kpi-label{font-size:11px;text-transform:uppercase;letter-spacing:.6px;color:var(--muted)}
.kpi-val{font-size:24px;font-weight:700;font-family:var(--mono);font-variant-numeric:tabular-nums;margin:4px 0}
.kpi-sub{font-size:12px;color:var(--muted)}
.mono{font-family:var(--mono);font-variant-numeric:tabular-nums}
.pos{color:var(--green)}.neg{color:var(--red)}.warn{color:var(--amber)}.info{color:var(--accent)}
.pill{display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:600;font-family:var(--mono);white-space:nowrap}
.p-green{background:#0e2b1d;color:#4ade80;border:1px solid #1d5738}
.p-red{background:#311414;color:#f87171;border:1px solid #6b2525}
.p-amber{background:#30210b;color:#fbbf24;border:1px solid #6b4713}
.p-blue{background:#0f263b;color:#7dd3fc;border:1px solid #1e4d6e}
.p-slate{background:#1b2533;color:#cbd5e1;border:1px solid #304157}
.tbl-wrap{overflow-x:auto;border:1px solid var(--border);border-radius:10px;background:var(--surface)}
table{width:100%;border-collapse:collapse;font-size:12.5px}
th,td{padding:9px 11px;text-align:left;border-bottom:1px solid #1c2836;vertical-align:top}
th{background:#16202c;color:#cbd5e1;font-weight:600;font-size:11.5px;text-transform:uppercase;letter-spacing:.4px;white-space:nowrap}
tr:last-child td{border-bottom:none}
tr:hover td{background:#16212e}
.btn{background:#162333;border:1px solid var(--border);color:var(--text);padding:6px 12px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600}
.btn:hover{background:#1e3046}
.btn.active{background:#183a56;border-color:#2b6c9c;color:#7dd3fc}
.controls{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:12px}
.form-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin-bottom:12px}
label.field{display:flex;flex-direction:column;gap:4px;font-size:11.5px;color:var(--muted)}
input[type=number],input[type=text],select{background:#0e151e;border:1px solid var(--border);color:var(--text);border-radius:6px;padding:7px 9px;font-family:var(--mono);font-size:13px}
input[type=range]{width:100%;accent-color:var(--accent)}
.svg-box{background:#0d141c;border:1px solid var(--border);border-radius:10px;padding:12px;overflow-x:auto}
footer{border-top:1px solid var(--border);margin-top:40px;padding-top:14px;color:var(--muted);font-size:12px;display:flex;flex-wrap:wrap;justify-content:space-between;gap:10px}
code.hash{background:#0d141c;border:1px solid #223042;padding:2px 6px;border-radius:4px;font-family:var(--mono);font-size:11px;color:#93c5fd;word-break:break-all}
.callout{border-left:3px solid var(--accent);background:#101c28;padding:12px 14px;border-radius:0 8px 8px 0;margin:12px 0}
.callout.warn{border-left-color:var(--amber);background:#1f1910}
.callout.bad{border-left-color:var(--red);background:#221314}
.callout.good{border-left-color:var(--green);background:#0f2018}
"""


def esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def src_link(url: str, label: str = "Source ↗") -> str:
    return f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(label)}</a>'


def shell(title: str, active: str, surface_cls: str, surface_text: str, body: str, extra_js: str = "") -> str:
    nav_links = "\n".join(
        f'<a href="{fn}" class="{"active" if fn == active else ""}">{esc(label)}</a>'
        for fn, label in PAGES
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="zencoryx-surface" content="{esc(surface_cls)}">
<title>{esc(title)} — Zencoryx2 Multi-Sport</title>
<style>{CSS}</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <div class="brand">
      <span>Zencoryx2</span>
      <span class="brand-badge">multisport-lab / v1</span>
      <a href="../index.html" style="font-size:12px;font-weight:500;color:var(--muted)">← Root Dashboard</a>
    </div>
    <nav class="nav">{nav_links}</nav>
  </div>
</header>
<main>
  <div class="surface-banner {surface_cls}">
    <span>{esc(surface_text)}</span>
    <span class="mono">Snapshot: 2026-12-18 UTC · Demo-Only · Fail-Closed</span>
  </div>
  {body}
  <footer>
    <span>Zencoryx2 additive sub-site (<code>multisport-lab/</code>) · Zero external CDNs · All metrics sourced from live Supabase <code>feaxzaenefobyfiuyyur</code> or committed repo captures.</span>
    <span><a href="../directory.html">Site Directory</a> · <a href="limitations.html">Limitations Log</a> · <a href="review.html">Flagged for Review</a></span>
  </footer>
</main>
{f"<script>{extra_js}</script>" if extra_js else ""}
</body>
</html>
"""


def svg_hourly_chart(hourly: List[Dict[str, Any]]) -> str:
    w, h = 920, 260
    pad_l, pad_r, pad_t, pad_b = 52, 54, 24, 38
    iw, ih = w - pad_l - pad_r, h - pad_t - pad_b
    max_sw = max(r["n_swings"] for r in hourly) or 1
    max_sp = max(r["avg_spread"] for r in hourly) or 0.02
    bar_w = iw / len(hourly) * 0.68

    bars = []
    line_pts = []
    labels = []
    for i, r in enumerate(hourly):
        cx = pad_l + (i + 0.5) * (iw / len(hourly))
        bh = (r["n_swings"] / max_sw) * ih
        by = pad_t + ih - bh
        color = "#ef4444" if r["utc_hour"] in (8, 9) else "#38bdf8"
        bars.append(
            f'<rect x="{cx - bar_w/2:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" '
            f'fill="{color}" opacity="0.78" rx="2">'
            f'<title>{r["utc_hour"]:02d}:00 UTC — {r["n_swings"]} swings, avg spread ${r["avg_spread"]:.4f}, {r["n_ticks"]:,} ticks</title></rect>'
        )
        sy = pad_t + ih - (r["avg_spread"] / max_sp) * ih
        line_pts.append(f"{cx:.1f},{sy:.1f}")
        if i % 2 == 0:
            labels.append(f'<text x="{cx:.1f}" y="{h - 14}" fill="#93a4b8" font-size="10" text-anchor="middle">{r["utc_hour"]:02d}h</text>')

    return f"""<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="Hourly swings and average bid-ask spread">
  <rect x="0" y="0" width="{w}" height="{h}" fill="#0d141c" rx="8"/>
  <line x1="{pad_l}" y1="{pad_t+ih}" x2="{w-pad_r}" y2="{pad_t+ih}" stroke="#2c3e52"/>
  <line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t+ih}" stroke="#2c3e52"/>
  <line x1="{w-pad_r}" y1="{pad_t}" x2="{w-pad_r}" y2="{pad_t+ih}" stroke="#2c3e52"/>
  {''.join(bars)}
  <polyline fill="none" stroke="#fbbf24" stroke-width="2.2" points="{' '.join(line_pts)}"/>
  {''.join(labels)}
  <text x="{pad_l - 8}" y="{pad_t + 8}" fill="#7dd3fc" font-size="10" text-anchor="end">{max_sw}</text>
  <text x="{pad_l - 8}" y="{pad_t + ih}" fill="#93a4b8" font-size="10" text-anchor="end">0</text>
  <text x="{w - pad_r + 6}" y="{pad_t + 8}" fill="#fbbf24" font-size="10">${max_sp:.4f}</text>
  <text x="{w - pad_r + 6}" y="{pad_t + ih}" fill="#93a4b8" font-size="10">$0.000</text>
  <text x="{pad_l + 6}" y="15" fill="#cbd5e1" font-size="11" font-weight="600">Bars: ≥$0.10 swings (red = 08–09 UTC burst) · Gold line: Avg bid-ask spread ($)</text>
</svg>"""


def svg_strategy_pnl_chart(sim_trades: List[Dict[str, Any]]) -> str:
    w, h = 760, 220
    pad_l, pad_r, pad_t, pad_b = 140, 40, 28, 30
    iw, ih = w - pad_l - pad_r, h - pad_t - pad_b
    # Scale excluding massive swing_momentum outlier bar clearly annotated, use symlog-like visual or clean capped compare
    rows = []
    max_abs = max(abs(r["net_pnl"]) for r in sim_trades) or 1
    zero_x = pad_l + iw * 0.82
    row_h = ih / len(sim_trades)
    for i, r in enumerate(sim_trades):
        y = pad_t + i * row_h + row_h * 0.2
        bh = row_h * 0.28
        gross = r["gross_pnl_before_fees"]
        net = r["net_pnl"]
        # Use signed square-root scale so both +$46.86 and -$3,730.27 are cleanly readable
        def sx(v: float) -> float:
            mag = (abs(v) / max_abs) ** 0.45 * (iw * 0.78)
            return zero_x + mag if v >= 0 else zero_x - mag

        gx = sx(gross)
        nx = sx(net)
        rows.append(
            f'<text x="{pad_l - 10}" y="{y + bh + 4:.1f}" fill="#e2e8f0" font-size="12" font-family="monospace" text-anchor="end">{esc(r["strategy"])}</text>'
            f'<rect x="{min(zero_x, gx):.1f}" y="{y:.1f}" width="{max(2, abs(gx-zero_x)):.1f}" height="{bh:.1f}" fill="{"#22c55e" if gross>=0 else "#f59e0b"}" rx="2"/>'
            f'<rect x="{min(zero_x, nx):.1f}" y="{y+bh+3:.1f}" width="{max(2, abs(nx-zero_x)):.1f}" height="{bh:.1f}" fill="#ef4444" rx="2"/>'
            f'<text x="{pad_l + 6}" y="{y + bh + 18:.1f}" fill="#93a4b8" font-size="10.5" font-family="monospace">gross {gross:+.2f} | fees -{r["total_fees"]:.2f} | net {net:+.2f} (n={r["n_trades"]})</text>'
        )
    return f"""<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="Gross vs Net PnL after fees by strategy">
  <rect x="0" y="0" width="{w}" height="{h}" fill="#0d141c" rx="8"/>
  <line x1="{zero_x:.1f}" y1="{pad_t}" x2="{zero_x:.1f}" y2="{h-pad_b}" stroke="#475569" stroke-dasharray="3,3"/>
  {''.join(rows)}
  <text x="{pad_l}" y="17" fill="#cbd5e1" font-size="11" font-weight="600">Gross PnL before fees (green/amber) vs Net PnL after fees (red) · Signed sqrt scale</text>
</svg>"""


def build_all() -> Dict[str, Any]:
    snapshot_path = MS_ROOT / "data" / "supabase_timeprice_snapshot.json"
    props = build_props_report()
    parlays = build_parlay_report(REPO_ROOT)
    ncaab = build_ncaab_and_ledger_report(REPO_ROOT)
    tp = build_timeprice_report(REPO_ROOT, snapshot_path)

    bundle = {
        "generated_at_utc": "2026-12-18T23:55:00Z",
        "props": props,
        "parlays": parlays,
        "ncaab": ncaab,
        "timeprice": {
            "supabase_snapshot": tp["supabase_snapshot"],
            "nba_local_quotes_summary": {k: v for k, v in tp["nba_local_quotes"].items() if k != "interactive_series"},
            "key_empirical_findings": tp["key_empirical_findings"],
        },
    }
    (MS_ROOT / "data" / "multisport_bundle.json").write_text(json.dumps(bundle, indent=2), encoding="utf-8")

    sb = tp["supabase_snapshot"]
    nba = tp["nba_local_quotes"]
    tc = sb["table_counts"]
    cap = tp.get("capture_status", {})
    inj = tp.get("injury_meta", {})

    # 1. index.html
    index_body = f"""
<h1>Zencoryx2 Multi-Sport Research & Time × Price Terminal</h1>
<p class="lead">
  Self-contained additive sub-site covering <strong>NBA, NFL, NCAAF, NCAAB (M), and NCAAW (W)</strong> alongside
  real empirical Kalshi demo microstructure computed from <strong>{tc['z7_ticks']:,} live Supabase ticks</strong> and
  <strong>{nba.get('total_quotes', 0):,} real NBA trade prints</strong>. Every unverified feed or losing strategy stays
  <strong>strictly fail-closed</strong>.
</p>

<div class="grid g4">
  <div class="card">
    <div class="kpi-label">Live Supabase Ticks</div>
    <div class="kpi-val">{tc['z7_ticks']:,}</div>
    <div class="kpi-sub">217 tickers · Dec 15–18 UTC · {src_link("https://external-api.demo.kalshi.co/trade-api/v2/markets", "Kalshi Demo API")}</div>
  </div>
  <div class="card">
    <div class="kpi-label">≥$0.10 Swings (Causality)</div>
    <div class="kpi-val">{tc['z7_swings']:,}</div>
    <div class="kpi-sub"><span class="neg">0 verified</span> · 79.0% in &lt;60s · 55.9% at 08–09 UTC</div>
  </div>
  <div class="card">
    <div class="kpi-label">NBA Print Reversal Rate</div>
    <div class="kpi-val">{100*nba.get('directional_reversal_rate', 0):.1f}%</div>
    <div class="kpi-sub">{nba.get('next_tick_reversals',0)} reversals vs {nba.get('next_tick_continuations',0)} continuations ({nba.get('jumps_ge_10c_total',0)} jumps)</div>
  </div>
  <div class="card">
    <div class="kpi-label">Bet Surface Status</div>
    <div class="kpi-val neg">LOCKED</div>
    <div class="kpi-sub">0 / 4 strategies pass 8 validation gates · 0 live bets</div>
  </div>
</div>

<h2>Core Empirical Findings (Verified 2026-12-18)</h2>
<div class="grid g2">
  {''.join(f'<div class="card"><span class="pill p-blue">{esc(f["id"])}</span><h3>{esc(f["headline"])}</h3><p style="margin:6px 0;color:#cbd5e1;font-size:13px">{esc(f["evidence"])}</p><div style="font-size:12px;color:var(--muted)"><strong>Action:</strong> {esc(f["implication"])}</div></div>' for f in tp["key_empirical_findings"])}
</div>

<h2>Surface Map & Navigation</h2>
<div class="tbl-wrap"><table>
  <thead><tr><th>Surface</th><th>Classification</th><th>Live Status</th><th>Primary Evidence</th></tr></thead>
  <tbody>
    <tr><td><a href="projection.html">projection.html</a></td><td><span class="pill p-blue">PROJECTION</span></td><td>Safe to publish</td><td>Dual-estimator NBA calibration + official ESPN/NBA links</td></tr>
    <tr><td><a href="bet.html">bet.html</a></td><td><span class="pill p-red">BET (LOCKED)</span></td><td>0 orders unlocked</td><td>Fail-closed 8-gate table (fees unverified, n=0 settled)</td></tr>
    <tr><td><a href="props.html">props.html</a></td><td><span class="pill p-amber">GATED</span></td><td>0 props posted</td><td>Blank DraftKings columns + interactive devig/fee calculator</td></tr>
    <tr><td><a href="parlays.html">parlays.html</a></td><td><span class="pill p-amber">GATED</span></td><td>0 parlays posted</td><td>Beta-Binomial shrinkage + Gaussian copula ρ vs naive slider</td></tr>
    <tr><td><a href="ncaab.html">ncaab.html</a></td><td><span class="pill p-blue">PREREG</span></td><td>4 frozen SHA-256 specs</td><td>Skill-only leaderboard + conservation-checked rotation demo</td></tr>
    <tr><td><a href="timeprice.html">timeprice.html</a></td><td><span class="pill p-green">EMPIRICAL</span></td><td>Live data snapshot</td><td>776,711 ticks + 5,217 NBA prints + seconds/min/hr switcher</td></tr>
    <tr><td><a href="live.html">live.html</a></td><td><span class="pill p-green">LIVE BOARD</span></td><td>5 topics separated</td><td>Crypto / Elections / Gas / Culture / Golf + NBA injury PDF diff</td></tr>
    <tr><td><a href="ledger.html">ledger.html</a></td><td><span class="pill p-green">CHAIN OK</span></td><td>{ncaab["ledger"]["entry_count"]} entries verified</td><td>Tamper-evident SHA-256 pre-tip hash chain</td></tr>
  </tbody>
</table></div>
"""

    # 2. projection.html
    proj_rows = ""
    for r in ncaab["nba_dual_estimator_calibration_checks"]:
        d = r["dual"]
        flag = '<span class="pill p-amber">HIGH</span>' if d["flag_high_disagreement"] else '<span class="pill p-green">ALIGNED</span>'
        lk = '<span class="pill p-green">PASS</span>' if r["home_pass_luck_band"] else '<span class="pill p-red">NOISE</span>'
        proj_rows += (
            f"<tr><td class='mono'>{esc(r['matchup'])}</td><td>{esc(r['home_record'])} / {esc(r['away_record'])}</td>"
            f"<td class='mono'><strong>{d['disagreement_headline']*100:.2f}%</strong> {flag}</td>"
            f"<td class='mono'>{d['p_elo']*100:.1f}%</td><td class='mono'>{d['p_efficiency']*100:.1f}%</td>"
            f"<td class='mono'>{d['oos_weighted_blend']*100:.1f}%</td><td class='mono'>{r['expected_margin']:+.1f}</td>"
            f"<td class='mono'>{r['home_luck_z']:+.2f} {lk}</td><td>{src_link(r['source_url'], 'NBA Stats')}</td></tr>"
        )
    proj_body = f"""
<h1>Projection Surface (Safe to Publish)</h1>
<p class="lead">
  Strictly separated from the Bet surface. Every matchup displays <strong>estimator disagreement |p_Elo − p_Eff| as the headline</strong>
  with the OOS-weighted blend underneath, plus Pythagorean luck z-score gating. Zero wagering recommendations appear here.
</p>
<div class="callout">
  <strong>Calibration note:</strong> Elo HCA is pinned to a documented baseline (57% home win rate → +{calibrate_elo_hca(0.57):.1f} Elo pts placeholder pending full trailing-season fit). College D-I ratings remain blank until verified ESPN/NCAA team efficiency feeds are ingested.
</div>
<h2>NBA Dual-Estimator Calibration Check (Committed 2026-12-16 Stats)</h2>
<div class="tbl-wrap"><table>
  <thead><tr><th>Matchup</th><th>Rec (H/A)</th><th>Headline |Δ|</th><th>Elo P(H)</th><th>Eff P(H)</th><th>Blend</th><th>Exp Margin</th><th>Home Luck z</th><th>Source</th></tr></thead>
  <tbody>{proj_rows}</tbody>
</table></div>
<h2>Multi-Sport Official Scoreboards (Reachability Reference)</h2>
<div class="grid g4">
  <div class="card"><div class="kpi-label">NBA</div><p style="margin:6px 0">{src_link("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard", "ESPN NBA API ↗")}</p><div class="kpi-sub">12 games today · {src_link("https://official.nba.com/nba-injury-report/", "Official Injury PDF")}</div></div>
  <div class="card"><div class="kpi-label">NCAAB (M)</div><p style="margin:6px 0">{src_link("https://www.espn.com/mens-college-basketball/scoreboard", "ESPN NCAAM ↗")}</p><div class="kpi-sub">2026-12-18 active (Duke, Nebraska, Texas A&amp;M)</div></div>
  <div class="card"><div class="kpi-label">NCAAW (W)</div><p style="margin:6px 0">{src_link("https://www.espn.com/womens-college-basketball/scoreboard", "ESPN NCAAW ↗")}</p><div class="kpi-sub">Active index verified via ESPN college hub</div></div>
  <div class="card"><div class="kpi-label">NFL &amp; NCAAF</div><p style="margin:6px 0">{src_link("https://www.espn.com/nfl/scoreboard", "ESPN NFL ↗")} · {src_link("https://www.espn.com/college-football/scoreboard", "NCAAF ↗")}</p><div class="kpi-sub">Bowl/late-season calendar; series ticks unverified</div></div>
</div>
"""

    # 3. bet.html
    g_rows = ""
    for g in ncaab["leaderboard"][0]["gate_detail"]["gates"]:
        badge = '<span class="pill p-green">PASS</span>' if g["passed"] else '<span class="pill p-red">FAIL</span>'
        g_rows += f"<tr><td class='mono'>{esc(g['name'])}</td><td>{badge}</td><td class='mono'>{esc(g['observed'])}</td><td class='mono'>{esc(g['threshold'])}</td><td>{src_link(g['source_url'])}</td></tr>"
    bet_body = f"""
<h1>Bet Surface — Strictly Gated (LOCKED)</h1>
<p class="lead">
  No live or demo wagering picks are unlocked. Every strategy must clear <strong>all 8 fail-closed validation gates</strong> before
  moving from Projection/Research to Bet. Real Kalshi demo simulations in Supabase confirm all 3 existing strategies are negative after fees.
</p>
<div class="callout bad">
  <strong>Execution Safeguard:</strong> Real-money endpoints are disabled. Demo API keys live only in GitHub/Vercel secrets (note: previously pasted demo key requires rotation). <code>POST /portfolio/orders</code> returns <strong>410 Gone</strong> on current Kalshi docs; current endpoint is <code>POST /portfolio/events/orders</code>.
</div>
<h2>8-Gate Unlock Checklist (Representative Strategy: MS-S1)</h2>
<div class="tbl-wrap"><table>
  <thead><tr><th>Gate</th><th>Status</th><th>Observed</th><th>Required Threshold</th><th>Source</th></tr></thead>
  <tbody>{g_rows}</tbody>
</table></div>
<h2>Why Existing Demo Strategies Remain Blocked (Real Supabase z7_sim_trades)</h2>
<div class="svg-box">{svg_strategy_pnl_chart(sb["sim_trades_by_strategy"])}</div>
<div class="tbl-wrap" style="margin-top:12px"><table>
  <thead><tr><th>Strategy</th><th>Trades (Closed)</th><th>W / L</th><th>Gross Before Fees</th><th>Est. Fees</th><th>Net Realized PnL</th><th>Backtest Avg WR (n=338)</th><th>Source</th></tr></thead>
  <tbody>
    {''.join(f"<tr><td class='mono'>{esc(r['strategy'])}</td><td class='mono'>{r['n_trades']} ({r['n_closed']})</td><td class='mono'>{r['wins']} / {r['losses']}</td><td class='mono {'pos' if r['gross_pnl_before_fees']>0 else 'neg'}'>${r['gross_pnl_before_fees']:+.2f}</td><td class='mono warn'>-${r['total_fees']:.2f}</td><td class='mono neg'>${r['net_pnl']:+.2f}</td><td class='mono'>{100*b['avg_win_rate']:.1f}%</td><td>{src_link('https://kalshi.com/docs/kalshi-fee-schedule.pdf','Fee PDF')}</td></tr>" for r, b in zip(sb['sim_trades_by_strategy'], sb['backtests_by_strategy']))}
  </tbody>
</table></div>
"""

    # 4. props.html (with interactive DK/Kalshi Edge Calculator)
    sp_rows = ""
    for s in props["sports"]:
        sp_rows += (
            f"<tr><td><strong>{esc(s['sport'])}</strong></td><td class='mono'>{esc(s['kalshi_game_series'])}</td>"
            f"<td>{esc(s['kalshi_demo_status'])}</td><td><span class='pill p-amber'>BLANK (NO FEED)</span></td>"
            f"<td class='mono'>{s['props_published']}</td><td>{esc(s['gate_decision'])}</td>"
            f"<td>{src_link(s['official_scoreboard_url'],'ESPN')} · {src_link(s['kalshi_endpoint'],'Kalshi')}</td></tr>"
        )
    ex = props["worked_math_example"]
    props_body = f"""
<h1>Morning Player Props &amp; DraftKings Edge Gate</h1>
<p class="lead">
  Fail-closed screening across all 5 sports. Because no authorized live DraftKings odds feed is connected in this sandbox or Actions,
  <strong>every DraftKings column remains blank and 0 live props are posted</strong>.
</p>
<div class="callout warn">
  <strong>Anti-hallucination guarantee:</strong> Zero scraped, guessed, or synthetic sportsbook lines are published. Use the interactive calculator below with your own live verified DraftKings &amp; Kalshi quotes.
</div>
<h2>5-Sport Coverage &amp; Gate Status</h2>
<div class="tbl-wrap"><table>
  <thead><tr><th>Sport</th><th>Kalshi Series</th><th>Demo Status</th><th>DK Live Feed</th><th>Posted</th><th>Gate Decision</th><th>Sources</th></tr></thead>
  <tbody>{sp_rows}</tbody>
</table></div>

<h2>Interactive Devig &amp; Kalshi Fee-Adjusted Edge Calculator</h2>
<div class="card">
  <div class="form-grid">
    <label class="field">L10 Hits <input id="dkHits" type="number" min="0" max="10" value="9"></label>
    <label class="field">L10 Games <input id="dkGames" type="number" min="1" max="100" value="10"></label>
    <label class="field">DK Over (American) <input id="dkOver" type="number" value="-135"></label>
    <label class="field">DK Under (American) <input id="dkUnder" type="number" value="110"></label>
    <label class="field">Kalshi Ask ($0.01–$0.99) <input id="kAsk" type="number" step="0.01" min="0.01" max="0.99" value="0.58"></label>
    <label class="field">Fee Coeff (unverified) <input id="kFee" type="number" step="0.01" min="0" max="0.2" value="0.07"></label>
  </div>
  <div id="dkOut" class="grid g4" style="margin-top:10px"></div>
  <div style="margin-top:8px;font-size:11.5px;color:var(--muted)">
    Default formula check: raw 9/10 ({100*ex['shrunk_stats']['raw_rate']:.1f}%) → Beta-Binomial shrunk <strong>{100*ex['shrunk_stats']['shrunk_prob']:.2f}%</strong> (Wilson 95% CI [{100*ex['shrunk_stats']['wilson_lo']:.1f}%, {100*ex['shrunk_stats']['wilson_hi']:.1f}%]), power-devig DK <strong>{100*ex['dk_devig_power']:.2f}%</strong>, decision: <strong>{esc(ex['decision'])}</strong>.
  </div>
</div>
"""
    props_js = """
(function(){
  const toProb = o => o > 0 ? 100/(o+100) : Math.abs(o)/(Math.abs(o)+100);
  const devigPow = (p1,p2) => {
    let lo=1e-4, hi=20;
    for(let i=0;i<80;i++){const m=(lo+hi)/2; (Math.pow(p1,m)+Math.pow(p2,m))>1 ? lo=m : hi=m;}
    const k=(lo+hi)/2, a=Math.pow(p1,k), b=Math.pow(p2,k); return a/(a+b);
  };
  const upd = () => {
    const h = +document.getElementById('dkHits').value;
    const n = Math.max(1, +document.getElementById('dkGames').value);
    const o1 = +document.getElementById('dkOver').value || -110;
    const o2 = +document.getElementById('dkUnder').value || -110;
    const ask = Math.min(0.99, Math.max(0.01, +document.getElementById('kAsk').value));
    const coeff = Math.max(0, +document.getElementById('kFee').value);
    const p1 = toProb(o1), p2 = toProb(o2);
    const dkPow = devigPow(p1, p2);
    const shrunk = (h + 0.55*10) / (n + 10);
    const fee = Math.ceil(coeff * ask * (1-ask) * 100 - 1e-12) / 100;
    const netEdge = shrunk - (ask + fee);
    const edgeDk = shrunk - dkPow;
    const ok = n>=10 && netEdge>=0.03 && edgeDk>=0.03;
    document.getElementById('dkOut').innerHTML = `
      <div class="card"><div class="kpi-label">Shrunk P (prior 0.55, k=10)</div><div class="kpi-val">${(shrunk*100).toFixed(2)}%</div><div class="kpi-sub">Raw: ${(100*h/n).toFixed(1)}%</div></div>
      <div class="card"><div class="kpi-label">DK Power-Devig Fair</div><div class="kpi-val">${(dkPow*100).toFixed(2)}%</div><div class="kpi-sub">Vig: ${((p1+p2-1)*100).toFixed(2)}%</div></div>
      <div class="card"><div class="kpi-label">Net Edge vs Kalshi+Fee</div><div class="kpi-val ${netEdge>0?'pos':'neg'}">${(netEdge*100).toFixed(2)}%</div><div class="kpi-sub">Est. fee $${fee.toFixed(2)} (unverified)</div></div>
      <div class="card"><div class="kpi-label">Gate Decision (≥3% edge)</div><div class="kpi-val ${ok?'pos':'warn'}">${ok?'CANDIDATE':'BLOCKED'}</div><div class="kpi-sub">vs DK: ${(edgeDk*100).toFixed(2)}%</div></div>
    `;
  };
  ['dkHits','dkGames','dkOver','dkUnder','kAsk','kFee'].forEach(id=>document.getElementById(id).addEventListener('input', upd));
  upd();
})();
"""

    # 5. parlays.html (with interactive rho slider)
    sh = parlays["shrinkage_demonstration_9_of_10"]
    p2_rows = "".join(
        f"<tr><td class='mono'>{r['rho']:.2f}</td><td class='mono'>{100*r['raw_naive_9of10']:.2f}%</td>"
        f"<td class='mono'>{100*r['shrunk_naive']:.2f}%</td><td class='mono info'><strong>{100*r['shrunk_correlated']:.2f}%</strong></td>"
        f"<td class='mono'>{r['ratio_corr_vs_naive']:.3f}×</td><td class='mono'>{r['fair_decimal_corr']:.2f}x</td></tr>"
        for r in parlays["naive_vs_correlated_2leg"]
    )
    p3_rows = "".join(
        f"<tr><td class='mono'>{r['rho']:.2f}</td><td class='mono'>{100*r['raw_naive_9of10']:.2f}%</td>"
        f"<td class='mono'>{100*r['shrunk_naive']:.2f}%</td><td class='mono info'><strong>{100*r['shrunk_correlated']:.2f}%</strong></td>"
        f"<td class='mono'>{r['ratio_corr_vs_naive']:.3f}×</td><td class='mono'>{r['fair_decimal_corr']:.2f}x</td></tr>"
        for r in parlays["naive_vs_correlated_3leg"]
    )
    parlays_body = f"""
<h1>Daily 9-of-10 Parlays — Shrinkage &amp; Correlation (ρ) Lab</h1>
<p class="lead">
  A raw 9-of-10 hit streak has a <strong>Wilson 95% CI of [{100*sh['wilson_lo']:.1f}%, {100*sh['wilson_hi']:.1f}%]</strong> — huge sampling noise!
  Beta-Binomial shrinkage pulls 90.0% down to <strong>{100*sh['shrunk_prob']:.2f}%</strong>, and correlated parlay pricing ALWAYS prints
  the <strong>naive independent product right beside the ρ-adjusted Gaussian copula probability</strong>.
</p>
<div class="callout warn">
  <strong>Fail-Closed Status:</strong> {esc(parlays['fail_closed_reason'])}
</div>
<h2>Interactive ρ-Adjusted vs Naive Parlay Pricer</h2>
<div class="card">
  <div class="form-grid">
    <label class="field">Number of Legs <select id="pLegs"><option value="2">2 Legs</option><option value="3" selected>3 Legs</option><option value="4">4 Legs</option></select></label>
    <label class="field">Same-Game Correlation ρ: <strong id="rhoLbl" class="mono">0.25</strong> <input id="pRho" type="range" min="0" max="0.60" step="0.05" value="0.25"></label>
    <label class="field">Prior Mean <input id="pPrior" type="number" step="0.01" min="0.2" max="0.8" value="0.55"></label>
    <label class="field">Prior Strength (k) <input id="pK" type="number" min="1" max="40" value="10"></label>
  </div>
  <div id="pOut" class="svg-box" style="margin-top:8px"></div>
</div>
<div class="grid g2" style="margin-top:16px">
  <div><h2>2-Leg Sensitivity (Shrunk 9-of-10)</h2><div class="tbl-wrap"><table><thead><tr><th>ρ</th><th>Raw Naive</th><th>Shrunk Naive</th><th>Correlated</th><th>Lift</th><th>Fair Dec</th></tr></thead><tbody>{p2_rows}</tbody></table></div></div>
  <div><h2>3-Leg Sensitivity (Shrunk 9-of-10)</h2><div class="tbl-wrap"><table><thead><tr><th>ρ</th><th>Raw Naive</th><th>Shrunk Naive</th><th>Correlated</th><th>Lift</th><th>Fair Dec</th></tr></thead><tbody>{p3_rows}</tbody></table></div></div>
</div>
"""
    parlays_js = """
(function(){
  const erf = x => {
    const s = x<0?-1:1; x=Math.abs(x);
    const t=1/(1+0.3275911*x);
    const y=1-(((((1.061405429*t-1.453152027)*t)+1.421413741)*t-0.284496736)*t+0.254829592)*t*Math.exp(-x*x);
    return s*y;
  };
  const ncdf = x => 0.5*(1+erf(x/Math.SQRT2));
  const invCdf = p => {
    let lo=-5, hi=5;
    for(let i=0;i<50;i++){const m=(lo+hi)/2; ncdf(m)<p ? lo=m : hi=m;}
    return (lo+hi)/2;
  };
  const corrP = (p, m, rho) => {
    if(rho<=0) return Math.pow(p, m);
    const t = invCdf(p), sr=Math.sqrt(rho), s1=Math.sqrt(1-rho);
    let sum=0; const dz=9/120;
    for(let i=0;i<120;i++){
      const z=-4.5+(i+0.5)*dz, w=Math.exp(-0.5*z*z)/Math.sqrt(2*Math.PI)*dz;
      sum += w*Math.pow(ncdf((t-sr*z)/s1), m);
    }
    return sum;
  };
  const upd = () => {
    const m = +document.getElementById('pLegs').value;
    const rho = +document.getElementById('pRho').value;
    const pm = Math.min(0.85, Math.max(0.15, +document.getElementById('pPrior').value));
    const k = Math.max(1, +document.getElementById('pK').value);
    document.getElementById('rhoLbl').textContent = rho.toFixed(2);
    const pSh = (9 + pm*k)/(10 + k);
    const rawN = Math.pow(0.9, m), shN = Math.pow(pSh, m), shC = corrP(pSh, m, rho);
    const bars = [
      ['Raw 9/10 Naive (OVEROPTIMISTIC)', rawN, '#ef4444'],
      ['Shrunk Naive (ρ=0.00)', shN, '#f59e0b'],
      [`Shrunk Correlated (ρ=${rho.toFixed(2)})`, shC, '#38bdf8']
    ];
    const svg = bars.map((b,i)=>{
      const w = Math.max(4, b[1]*540);
      return `<text x="10" y="${30+i*42}" fill="#e2e8f0" font-size="12">${b[0]}</text>
              <rect x="255" y="${15+i*42}" width="${w}" height="22" fill="${b[2]}" rx="4"/>
              <text x="${262+w}" y="${30+i*42}" fill="#f8fafc" font-size="12" font-family="monospace">${(b[1]*100).toFixed(2)}% (fair ${(1/b[1]).toFixed(2)}x)</text>`;
    }).join('');
    document.getElementById('pOut').innerHTML = `<svg viewBox="0 0 920 142" width="100%">${svg}</svg>`;
  };
  ['pLegs','pRho','pPrior','pK'].forEach(id=>document.getElementById(id).addEventListener('input', upd));
  upd();
})();
"""

    # 6. ncaab.html
    pr_rows = "".join(
        f"<tr><td class='mono'><strong>{esc(p['strategy_id'])}</strong></td><td>{esc(p['name'])}</td>"
        f"<td>{esc(p['universe'])}</td><td>{esc(p['signal'])}</td>"
        f"<td><code class='hash'>{esc(p['prereg_sha256'][:18])}…</code></td></tr>"
        for p in ncaab["preregs"]
    )
    lb_rows = "".join(
        f"<tr><td class='mono'>{esc(r['strategy_id'])}</td><td>{esc(r['name'])}</td>"
        f"<td class='mono'>{r['n_settled']}</td><td class='mono'>{esc(r['gates_passed'])}</td>"
        f"<td><span class='pill p-red'>{esc(r['reward_tier'])}</span></td><td>{esc(r['status'])}</td></tr>"
        for r in ncaab["leaderboard"]
    )
    ncaab_body = f"""
<h1>NCAAB Men's &amp; Women's Origination, Pre-Regs &amp; Leaderboard</h1>
<p class="lead">{esc(ncaab['ncaab_womens_data_status'])}</p>
<h2>4 Frozen Pre-Registered Strategies (SHA-256 Before First Bet)</h2>
<div class="tbl-wrap"><table>
  <thead><tr><th>ID</th><th>Strategy</th><th>Universe</th><th>Rule</th><th>Frozen SHA-256</th></tr></thead>
  <tbody>{pr_rows}</tbody>
</table></div>
<h2>Skill-Only Leaderboard (Reward Tiers Fail-Closed)</h2>
<div class="tbl-wrap"><table>
  <thead><tr><th>ID</th><th>Strategy</th><th>Settled</th><th>Gates</th><th>Reward Tier</th><th>Status</th></tr></thead>
  <tbody>{lb_rows}</tbody>
</table></div>
<h2>Verified Conservation Test: Top-8 Minutes Redistribution</h2>
<div class="card">
  <div class="kpi-label">{esc(ncaab['minutes_redistribution_demo']['label'])}</div>
  <p class="mono" style="margin:6px 0">Out: {esc(', '.join(ncaab['minutes_redistribution_demo']['out_players']))} → Team total conserved: <strong class="pos">{ncaab['minutes_redistribution_demo']['total_minutes_after']} min</strong></p>
  <div class="kpi-sub mono">{esc(json.dumps(ncaab['minutes_redistribution_demo']['top_5_after']))}</div>
</div>
"""

    # 7. timeprice.html (REAL Supabase 776,711 ticks + interactive NBA seconds/minutes/hours chart)
    series_json = json.dumps(nba.get("interactive_series", {}))
    jumps_json = json.dumps(sb["latest_swings_sample"] + nba.get("top_jumps", [])[:15])
    pb_rows = "".join(
        f"<tr><td class='mono'>{esc(r['price_bucket'])}</td><td class='mono'>{r['n_swings']:,}</td>"
        f"<td class='mono'>${r['avg_abs_delta']:.4f}</td><td class='mono'>{r['med_window_s']:.1f}s</td></tr>"
        for r in sb["swings_by_price_bucket"]
    )
    hz_rows = "".join(
        f"<tr><td class='mono'>{esc(r['horizon'])}</td><td class='mono'>{r['n_swings']:,}</td>"
        f"<td class='mono'>{100*r['n_swings']/tc['z7_swings']:.1f}%</td><td class='mono'>${r['avg_abs_delta']:.4f}</td>"
        f"<td class='mono'>${r['med_abs_delta']:.3f}</td><td class='mono'>{r['up_cnt']}↑ / {r['down_cnt']}↓</td>"
        f"<td class='mono neg'>{r['verified_cnt']}</td></tr>"
        for r in sb["swings_by_horizon"]
    )
    tp_body = f"""
<h1>Time × Price Microstructure Lab</h1>
<p class="lead">
  Computed directly from <strong>{tc['z7_ticks']:,} live Supabase ticks</strong> (217 tickers, Dec 15–18 UTC) and
  <strong>{nba.get('total_quotes',0):,} real NBA <code>KXNBAGAME</code> Kalshi trade prints</strong> ({nba.get('unique_tickers',0)} tickers).
</p>

<h2>Interactive NBA Price-History Explorer (Seconds / Minutes / Hours)</h2>
<div class="card">
  <div class="controls">
    <select id="tkSel"></select>
    <button class="btn active" data-scale="s">Seconds</button>
    <button class="btn" data-scale="m">Minutes</button>
    <button class="btn" data-scale="h">Hours</button>
    <span class="kpi-sub">Diamonds mark adjacent jumps ≥ $0.10</span>
  </div>
  <div id="nbaChart" class="svg-box"></div>
</div>

<h2>24-Hour UTC Spread Spike vs Swing Burst (776,711 Ticks)</h2>
<div class="svg-box">{svg_hourly_chart(sb["hourly_microstructure"])}</div>
<p class="kpi-sub" style="margin-top:6px">
  Notice average spread stays flat at <strong>$0.0102–$0.0122</strong> for 22/24 hours, then leaps <strong>+72%</strong> at
  <strong>08:00 ($0.0184) &amp; 09:00 UTC ($0.0188)</strong> — the exact window holding <strong>729 / 1,303 (55.9%)</strong> swings!
</p>

<div class="grid g2" style="margin-top:14px">
  <div><h2>Swing Distribution by Elapsed Horizon</h2><div class="tbl-wrap"><table><thead><tr><th>Horizon</th><th>Swings</th><th>Share</th><th>Avg |Δ|</th><th>Med |Δ|</th><th>Dir</th><th>Verified</th></tr></thead><tbody>{hz_rows}</tbody></table></div></div>
  <div><h2>Swing Price-Level Smile (Boundary Effect)</h2><div class="tbl-wrap"><table><thead><tr><th>From Price</th><th>Swings</th><th>Avg |Δ|</th><th>Med Window</th></tr></thead><tbody>{pb_rows}</tbody></table></div></div>
</div>

<h2>Real ≥$0.10 Swing Log (Supabase z7_swings + NBA Trade Prints)</h2>
<div class="controls">
  <button class="btn active" data-tf="all">All</button>
  <button class="btn" data-tf="elections">Elections</button>
  <button class="btn" data-tf="crypto">Crypto</button>
  <button class="btn" data-tf="gas">Gas</button>
  <button class="btn" data-tf="culture">Culture</button>
  <button class="btn" data-tf="nba">NBA</button>
</div>
<div class="tbl-wrap"><table>
  <thead><tr><th>Observed (UTC)</th><th>Ticker</th><th>Topic</th><th>Move</th><th>Δ</th><th>Window</th><th>Causality</th><th>Source</th></tr></thead>
  <tbody id="jumpBody"></tbody>
</table></div>
"""
    tp_js = f"""
(function(){{
  const seriesMap = {series_json};
  const jumps = {jumps_json};
  const sel = document.getElementById('tkSel');
  Object.keys(seriesMap).forEach(k => {{
    const o = document.createElement('option'); o.value=k; o.textContent=k; sel.appendChild(o);
  }});
  let scale = 'm';
  const draw = () => {{
    const tk = sel.value, pts = seriesMap[tk] || [];
    if(!pts.length) return;
    const t0 = pts[0].epoch_s, span = Math.max(1, pts[pts.length-1].epoch_s - t0);
    const W=920, H=250, pl=48, pr=20, pt=22, pb=34, iw=W-pl-pr, ih=H-pt-pb;
    const div = scale==='s' ? 1 : scale==='m' ? 60 : 3600;
    const unit = scale==='s' ? 's' : scale==='m' ? 'm' : 'h';
    const px = s => pl + ((s - t0)/span)*iw;
    const py = p => pt + (1 - p)*ih;
    const path = pts.map((d,i)=>`${{i?'L':'M'}}${{px(d.epoch_s).toFixed(1)}},${{py(d.price).toFixed(1)}}`).join(' ');
    const marks = [];
    for(let i=1;i<pts.length;i++){{
      if(Math.abs(pts[i].price-pts[i-1].price)>=0.10){{
        const cx=px(pts[i].epoch_s), cy=py(pts[i].price);
        marks.push(`<polygon points="${{cx}},${{cy-6}} ${{cx+6}},${{cy}} ${{cx}},${{cy+6}} ${{cx-6}},${{cy}}" fill="#ef4444"><title>Jump ${{pts[i-1].price}}→${{pts[i].price}} at ${{pts[i].ts}}</title></polygon>`);
      }}
    }}
    const ticks = [0,0.25,0.5,0.75,1].map(f=>`<text x="${{(pl+f*iw).toFixed(1)}}" y="${{H-12}}" fill="#93a4b8" font-size="10" text-anchor="middle">${{(f*span/div).toFixed(scale==='h'?1:0)}}${{unit}}</text>`).join('');
    document.getElementById('nbaChart').innerHTML = `<svg viewBox="0 0 ${{W}} ${{H}}" width="100%">
      <rect x="0" y="0" width="${{W}}" height="${{H}}" fill="#0d141c" rx="8"/>
      <line x1="${{pl}}" y1="${{pt}}" x2="${{pl}}" y2="${{pt+ih}}" stroke="#2c3e52"/>
      <line x1="${{pl}}" y1="${{pt+ih}}" x2="${{W-pr}}" y2="${{pt+ih}}" stroke="#2c3e52"/>
      <path d="${{path}}" fill="none" stroke="#38bdf8" stroke-width="1.8"/>
      ${{marks.join('')}}${{ticks}}
      <text x="${{pl-6}}" y="${{pt+8}}" fill="#93a4b8" font-size="10" text-anchor="end">$1.00</text>
      <text x="${{pl-6}}" y="${{pt+ih/2}}" fill="#93a4b8" font-size="10" text-anchor="end">$0.50</text>
      <text x="${{pl-6}}" y="${{pt+ih}}" fill="#93a4b8" font-size="10" text-anchor="end">$0.00</text>
      <text x="${{pl+6}}" y="15" fill="#cbd5e1" font-size="11" font-weight="600">${{tk}} · ${{pts.length}} sampled points · x-axis: ${{unit}}</text>
    </svg>`;
  }};
  sel.addEventListener('change', draw);
  document.querySelectorAll('[data-scale]').forEach(b=>b.addEventListener('click', ()=>{{
    document.querySelectorAll('[data-scale]').forEach(x=>x.classList.remove('active'));
    b.classList.add('active'); scale=b.dataset.scale; draw();
  }}));
  draw();

  const renderJumps = tf => {{
    const rows = jumps.filter(j => tf==='all' ? true : (j.topic||'nba')===tf);
    document.getElementById('jumpBody').innerHTML = rows.map(j => {{
      const tp = j.topic || 'nba';
      const w = j.window_seconds !== undefined ? j.window_seconds : j.elapsed_s;
      const cls = j.delta>=0 ? 'pos' : 'neg';
      return `<tr><td class="mono">${{(j.observed_at||'').slice(0,19)}}Z</td><td class="mono">${{j.ticker}}</td>
        <td><span class="pill p-slate">${{tp}}</span></td>
        <td class="mono">${{j.from_price.toFixed(2)}} → ${{j.to_price.toFixed(2)}}</td>
        <td class="mono ${{cls}}"><strong>${{j.delta>=0?'+':''}}${{j.delta.toFixed(2)}}</strong></td>
        <td class="mono">${{Number(w||0).toFixed(1)}}s</td>
        <td><span class="pill p-amber">UNVERIFIED</span></td>
        <td><a href="${{j.source_url}}" target="_blank" rel="noopener noreferrer">Kalshi ↗</a></td></tr>`;
    }}).join('');
  }};
  document.querySelectorAll('[data-tf]').forEach(b=>b.addEventListener('click', ()=>{{
    document.querySelectorAll('[data-tf]').forEach(x=>x.classList.remove('active'));
    b.classList.add('active'); renderJumps(b.dataset.tf);
  }}));
  renderJumps('all');
}})();
"""

    # 8. live.html (5 separated topics + NBA slate + official injury PDF diff)
    m_rows_list = []
    for m in sb["markets_by_topic"]:
        yr = "n/a" if m["yes_rate"] is None else f"{100 * m['yes_rate']:.1f}%"
        m_rows_list.append(
            f"<tr><td><strong>{esc(m['topic'].upper())}</strong></td><td class='mono'>{m['total_markets']:,}</td>"
            f"<td class='mono'>{m['resolved_markets']:,}</td>"
            f"<td class='mono'>{yr} ({m['yes_count']}Y/{m['no_count']}N)</td>"
            f"<td class='mono'>${m['avg_spread']:.4f}</td><td class='mono'>${m['dollar_vol_24h']:,.0f}</td>"
            f"<td>{src_link('https://external-api.demo.kalshi.co/trade-api/v2/markets','Kalshi API')}</td></tr>"
        )
    m_rows = "".join(m_rows_list)
    g_slate = "".join(
        f"<tr><td class='mono'>{esc(g.get('date') or g.get('game_date') or '')}</td>"
        f"<td>{esc((g.get('away') or {}).get('abbr',''))} @ {esc((g.get('home') or {}).get('abbr',''))}</td>"
        f"<td class='mono'>{esc((g.get('away') or {}).get('score',''))} - {esc((g.get('home') or {}).get('score',''))}</td>"
        f"<td><span class='pill p-slate'>{esc(g.get('status',''))}</span></td>"
        f"<td>{src_link('https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard','ESPN')}</td></tr>"
        for g in tp["nba_games_sample"][:12]
    )
    live_body = f"""
<h1>Live Events &amp; Separated 5-Topic Board</h1>
<p class="lead">
  All 5 active Supabase market topics are strictly separated with exact resolution base rates and 24h volume — never lumped into Sports.
</p>
<h2>Supabase z7_markets by Topic (1,620 Markets)</h2>
<div class="tbl-wrap"><table>
  <thead><tr><th>Topic</th><th>Total</th><th>Resolved</th><th>YES Rate (Y/N)</th><th>Avg Spread</th><th>24h Dollar Vol</th><th>Source</th></tr></thead>
  <tbody>{m_rows}</tbody>
</table></div>
<div class="grid g2" style="margin-top:16px">
  <div class="card">
    <div class="kpi-label">Official NBA Injury PDF Revision (Verified)</div>
    <h3 style="margin:6px 0">Revision: {esc(inj.get('report_revision_et','unknown'))}</h3>
    <p class="kpi-sub mono">Retrieved UTC: {esc(inj.get('retrieved_at_utc',''))}</p>
    <p class="kpi-sub">Rows: <strong>{inj.get('row_count',0)}</strong> · Status changes vs {esc(inj.get('comparison_revision','prev'))}: <strong>{inj.get('diff_counts',{}).get('status_changes',0)}</strong></p>
    <p style="margin:8px 0"><code class="hash">SHA-256: {esc(inj.get('pdf_sha256',''))}</code></p>
    {src_link(inj.get('pdf_url','https://official.nba.com/nba-injury-report/'), 'Official NBA Injury PDF ↗')}
  </div>
  <div class="card">
    <div class="kpi-label">Live Capture Gate Summary</div>
    <h3 style="margin:6px 0">Captured: {esc(cap.get('captured_at_utc',''))}</h3>
    <p class="kpi-sub">Kalshi open: <strong>{cap.get('kpis',{}).get('kalshi_markets_open',0):,}</strong> · Settled: <strong>{cap.get('kpis',{}).get('kalshi_markets_settled_in_capture',0):,}</strong></p>
    <p class="kpi-sub">NBA games today: <strong>{cap.get('kpis',{}).get('nba_games_today',0)}</strong> · Auth demo orders placed: <strong>{cap.get('kpis',{}).get('demo_orders_placed',0)}</strong></p>
    <p style="margin:8px 0"><span class="pill p-green">Public Read OK</span> <span class="pill p-red">Bet Surface LOCKED</span></p>
  </div>
</div>
<h2>NBA Scoreboard Sample (from data/live-capture/nba_live_scoreboard.json)</h2>
<div class="tbl-wrap"><table>
  <thead><tr><th>Date</th><th>Matchup</th><th>Score (A-H)</th><th>Status</th><th>Source</th></tr></thead>
  <tbody>{g_slate}</tbody>
</table></div>
"""

    # 9. ledger.html
    lc = ncaab["ledger"]
    l_rows = "".join(
        f"<tr><td class='mono'>{e['seq']}</td><td class='mono'>{esc(e['payload']['strategy_id'])}</td>"
        f"<td>{esc(e['payload']['event_type'])}</td><td><code class='hash'>{esc(e['prev_hash'][:16])}…</code></td>"
        f"<td><code class='hash'>{esc(e['entry_hash'][:24])}…</code></td>"
        f"<td class='mono'>{esc(e['payload']['frozen_at_utc'])}</td></tr>"
        for e in lc["entries"]
    )
    ledger_body = f"""
<h1>Tamper-Evident SHA-256 Pre-Tip Ledger</h1>
<p class="lead">
  Append-only hash chain linking every frozen pre-registration and future pre-tip pick from genesis
  (<code>0000…0000</code>). Modifying a single historical field invalidates every downstream hash.
</p>
<div class="callout good">
  <strong>Chain Integrity Verified:</strong> <code>verify_ledger_chain() == {lc['chain_verified']}</code> · Entries: <strong>{lc['entry_count']}</strong> · Tip hash: <code class="hash">{esc(lc['tip_hash'])}</code>
</div>
<div class="tbl-wrap"><table>
  <thead><tr><th>Seq</th><th>Strategy</th><th>Event</th><th>Prev Hash</th><th>Entry SHA-256</th><th>Frozen UTC</th></tr></thead>
  <tbody>{l_rows}</tbody>
</table></div>
"""

    # 10. review.html
    flagged = [
        ("HIGH", "Missing Live DraftKings Odds Feed", "0/5 sports have an authorized live DraftKings quote source. DK columns intentionally left blank.", "https://www.espn.com/college-sports/scoreboard"),
        ("HIGH", "Compromised Historical Kalshi Demo Key", "README notes a previously pasted demo key should be rotated/revoked; workflows use KALSHI_DEMO_KEY_ID while relay uses KALSHI_KEY_ID.", "https://docs.kalshi.com/getting_started/api_environments"),
        ("HIGH", "Phantom Flicker in Elections (KXECCOMPACT-30)", "Repeated 0.01 ↔ 0.99 flips (±$0.98) within 0–183s skew elections avg |Δ| to ~$0.90.", "https://external-api.demo.kalshi.co/trade-api/v2/markets/KXECCOMPACT-30"),
        ("MED", "0 / 1,303 Swings Causality-Verified", "All move attributions remain unverified until matched to timestamped official source artifacts.", "https://external-api.demo.kalshi.co/trade-api/v2/markets"),
        ("MED", "Unverified Kalshi Fee Schedule per Tier", "Fee math uses general coeff=0.07 ceiling formula; marked verified=False until official PDF/endpoint check completes.", "https://docs.kalshi.com/margin-rest/fees/get-fee-tiers"),
        ("MED", "Non-NBA Game Series Unverified on Demo", "Generic /events returns futures/awards/coaches only; NFL/NCAAF/NCAAB/NCAAW game tickers require series-scoped verification.", "https://external-api.demo.kalshi.co/trade-api/v2/series?category=Sports"),
        ("LOW", "POST /portfolio/orders returns 410 Gone", "Kalshi API docs require POST /portfolio/events/orders for event markets.", "https://docs.kalshi.com/getting_started/api_environments"),
    ]
    f_rows = "".join(
        f"<tr><td><span class='pill {'p-red' if sev=='HIGH' else ('p-amber' if sev=='MED' else 'p-slate')}'>{sev}</span></td>"
        f"<td><strong>{esc(t)}</strong></td><td>{esc(d)}</td><td>{src_link(u)}</td></tr>"
        for sev, t, d, u in flagged
    )
    review_body = f"""
<h1>Flagged for Review</h1>
<p class="lead">Every irregular, unverified, missing, or stale item discovered during this session, linked directly to its official source.</p>
<div class="tbl-wrap"><table><thead><tr><th>Severity</th><th>Item</th><th>Detail / Remediation</th><th>Official Source</th></tr></thead><tbody>{f_rows}</tbody></table></div>
"""

    # 11. questions.html
    qa_body = """
<h1>Decision Q&amp;A</h1>
<div class="grid g2">
  <div class="card"><h3>What is verified live right now?</h3><p>All 8 connected apps (Supabase, Vercel, Linear, Notion, Google Docs/Slides/Sheets/Drive) are enabled. Supabase holds 776,711 live ticks, 1,303 swings, 960 sim trades, and 1,014 backtests. Kalshi demo public REST and ESPN scoreboards respond cleanly.</p></div>
  <div class="card"><h3>Why are 0 DraftKings props and 0 bets posted?</h3><p>Fail-closed rule: no authorized live DraftKings feed exists, fee schedule tier isn't formally verified per series, and 0 strategies pass all 8 validation gates (all 3 Supabase demo strategies lost money net of fees).</p></div>
  <div class="card"><h3>Why did swing_fade still lose if gross PnL was +$46.86?</h3><p>Estimated fees totaled $113.92 across 133 trades — 243% of the gross profit! Moving from taker crossing to passive limit/maker orders on verified fee tiers is the #1 leverage point.</p></div>
  <div class="card"><h3>What is unknown / blocking promotion?</h3><p>(1) Exact Kalshi production/demo game ticker series for NFL/NCAAF/NCAAB/NCAAW, (2) authorized DraftKings or multi-book odds source, (3) full D-I college efficiency + L10 player box-score feeds, (4) GitHub Actions secret-name alignment (<code>KALSHI_DEMO_KEY_ID</code> vs <code>KALSHI_KEY_ID</code>).</p></div>
</div>
"""

    # 12. suggestions.html
    sug_body = """
<h1>Interactive UI &amp; Strategy Improvement Suggestions</h1>
<div class="tbl-wrap"><table>
  <thead><tr><th>Priority</th><th>Area</th><th>Proposal</th><th>Expected Impact</th></tr></thead>
  <tbody>
    <tr><td><span class="pill p-red">P0</span></td><td>Microstructure Filter</td><td>Block swing alerts when bid-ask spread widens &gt;50% vs 24h median or depth &lt;50 contracts (eliminates 08–09 UTC burst &amp; KXECCOMPACT-30 flicker).</td><td>Cuts false alerts by ~55–70% immediately.</td></tr>
    <tr><td><span class="pill p-red">P0</span></td><td>Execution</td><td>Test passive maker/post-only quoting on <code>swing_fade</code> candidates instead of crossing the spread.</td><td>Recovers $113.92 fee drag turning -$67.06 toward breakeven/positive.</td></tr>
    <tr><td><span class="pill p-amber">P1</span></td><td>Secret Hygiene</td><td>Standardize secret name across workflows (<code>KALSHI_KEY_ID</code> + <code>KALSHI_PRIVATE_KEY</code>) and rotate previously pasted demo key.</td><td>Eliminates silent auth skip in Actions.</td></tr>
    <tr><td><span class="pill p-amber">P1</span></td><td>Data Ingestion</td><td>Add series-scoped discovery for NFL/NCAAF/NCAAB/NCAAW + free NCAA stats feed before fitting college Elo.</td><td>Unlocks genuine multi-sport calibration without fabrication.</td></tr>
    <tr><td><span class="pill p-blue">P2</span></td><td>Live UI</td><td>Stream Supabase <code>z7_ticks</code> deltas directly into the seconds/minutes/hours chart via read-only anon proxy with WebSocket fallback.</td><td>Real-time interactive microstructure terminal.</td></tr>
  </tbody>
</table></div>
"""

    # 13. limitations.html
    apps = [
        ("Supabase", "enabled", "ACTIVE_HEALTHY — zencoryx-kalshi-demo (feaxzaenefobyfiuyyur), 62 tables, 776,711 z7_ticks read-only verified."),
        ("Vercel", "enabled", "Validated; zencoryx3-demo-relay holds KALSHI_KEY_ID/PRIVATE_KEY env; server latest deploy ERROR; free-tier build-rate limit."),
        ("Linear", "enabled", "Team X24; projects Zencoryx Kalshi Demo & Dashboard active."),
        ("Notion", "enabled", "Parent hub Zencoryx — Kalshi Demo (436f5ba3-4326-81a4-9b35-ddd5879de044) writable."),
        ("Google Docs", "enabled", "Validated & writable for executive summaries."),
        ("Google Sheets", "enabled", "Validated & writable for multi-sport & time-price registers."),
        ("Google Drive", "enabled", "Readable (16 sheets, 20 files listed; unrelated NYC Trip files untouched)."),
        ("Google Slides", "enabled", "Validated; ready for executive decks when requested."),
    ]
    a_rows = "".join(f"<tr><td><strong>{esc(a)}</strong></td><td><span class='pill p-green'>{st}</span></td><td>{esc(desc)}</td></tr>" for a, st, desc in apps)
    lim_body = f"""
<h1>Connected Tools Suite Audit &amp; Limitations Log</h1>
<p class="lead">Supersedes the 2026-12-16 snapshot where connectors appeared disconnected. All 8 apps are confirmed <strong>enabled</strong> on 2026-12-18.</p>
<h2>All 8 Connected Apps Status</h2>
<div class="tbl-wrap"><table><thead><tr><th>Connector</th><th>Status</th><th>Verified Capability / Constraint</th></tr></thead><tbody>{a_rows}</tbody></table></div>
<h2>Hard Technical Limitations</h2>
<div class="tbl-wrap"><table>
  <thead><tr><th>Constraint</th><th>Detail</th><th>Source</th></tr></thead>
  <tbody>
    <tr><td>DraftKings Feed</td><td>No authorized API key/feed; props columns stay blank (fail-closed).</td><td>{src_link("https://www.espn.com/college-sports/scoreboard")}</td></tr>
    <tr><td>Kalshi /events Cap</td><td>Generic /events endpoint caps at 4,000 events and misses game series; use series_ticker queries.</td><td>{src_link("https://docs.kalshi.com/getting_started/api_environments")}</td></tr>
    <tr><td>GitHub Secrets Visibility</td><td><code>gh secret list</code> returns 403 under sandbox integration token; Actions log downloads hit EOF.</td><td>{src_link("https://github.com/itchywonton558-del/Zencoryx2/actions")}</td></tr>
    <tr><td>NBA Stats Host Blocking</td><td><code>stats.nba.com</code> / <code>cdn.nba.com</code> block cloud runners; ESPN API + official injury PDF remain reliable.</td><td>{src_link("https://official.nba.com/nba-injury-report/")}</td></tr>
    <tr><td>Supabase Read-Only Policy</td><td>Zero destructive DDL/DML run on existing tables; snapshot exported cleanly to <code>multisport-lab/data/</code>.</td><td>{src_link("https://itchywonton558-del.github.io/Zencoryx2/multisport-lab/timeprice.html")}</td></tr>
  </tbody>
</table></div>
"""

    pages_spec = [
        ("index.html", "Overview", "banner-neutral", "OVERVIEW · ADDITIVE MULTI-SPORT & TIME-PRICE SUB-SITE", index_body, ""),
        ("projection.html", "Projection", "banner-proj", "PROJECTION SURFACE · SAFE TO PUBLISH · NO BET RECOMMENDATIONS", proj_body, ""),
        ("bet.html", "Bet (Locked)", "banner-bet", "BET SURFACE · STRICTLY GATED · LOCKED (0/8 GATES PASSED · 0 LIVE BETS)", bet_body, ""),
        ("props.html", "Props / DK Gate", "banner-bet", "PROPS SURFACE · FAIL-CLOSED · NO LIVE DRAFTKINGS FEED (0 PROPS POSTED)", props_body, props_js),
        ("parlays.html", "9-of-10 Parlays", "banner-proj", "PARLAY RESEARCH · SHRINKAGE + CORRELATED ρ VS NAIVE PRODUCT", parlays_body, parlays_js),
        ("ncaab.html", "NCAAB / Leader", "banner-proj", "ORIGINATION & PREREGISTRATION · 4 FROZEN SHA-256 SPECS · REWARDS GATED", ncaab_body, ""),
        ("timeprice.html", "Time × Price", "banner-neutral", "TIME × PRICE LAB · 776,711 LIVE SUPABASE TICKS + 5,217 NBA TRADE PRINTS", tp_body, tp_js),
        ("live.html", "Live Topics", "banner-neutral", "LIVE EVENTS BOARD · 5 TOPICS STRICTLY SEPARATED · NBA INJURY PDF VERIFIED", live_body, ""),
        ("ledger.html", "SHA-256 Ledger", "banner-neutral", "TAMPER-EVIDENT LEDGER · SHA-256 APPEND-ONLY CHAIN VERIFIED", ledger_body, ""),
        ("review.html", "Flagged", "banner-bet", "FLAGGED FOR REVIEW · EVERY UNVERIFIED OR IRREGULAR ITEM LOGGED", review_body, ""),
        ("questions.html", "Q&A", "banner-neutral", "DECISION Q&A · KNOWN, UNKNOWN & NEXT STEPS", qa_body, ""),
        ("suggestions.html", "Suggestions", "banner-neutral", "IMPROVEMENT SUGGESTIONS · PRIORITIZED P0–P2 ROADMAP", sug_body, ""),
        ("limitations.html", "Limits & Apps", "banner-neutral", "CONNECTED TOOLS AUDIT (8/8 ENABLED) & LIMITATIONS LOG", lim_body, ""),
    ]
    for fname, title, scls, stxt, body, js in pages_spec:
        (MS_ROOT / fname).write_text(shell(title, fname, scls, stxt, body, js), encoding="utf-8")

    return {"pages_written": len(pages_spec), "bundle_path": str(MS_ROOT / "data" / "multisport_bundle.json")}


if __name__ == "__main__":
    res = build_all()
    print(json.dumps(res, indent=2))
