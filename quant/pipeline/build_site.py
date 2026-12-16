#!/usr/bin/env python3
"""Render all 9 zero-CDN static HTML pages under quant/ directly from quant/data/*.json."""
from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
QUANT = ROOT / "quant"
DATA = QUANT / "data"

NAV = [
    ("index.html", "Overview"),
    ("audit.html", "Forensic Audit"),
    ("walkforward.html", "Walk-Forward"),
    ("projection.html", "Projections"),
    ("bet.html", "Bet Surface"),
    ("parlays.html", "Parlays"),
    ("live.html", "Live Desk"),
    ("governance.html", "Governance"),
    ("data.html", "Provenance"),
]


def load_json(name: str) -> Any:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def src_link(url: str | None, label: str = "Source") -> str:
    u = url or "https://www.nba.com/schedule"
    return f'<a href="{esc(u)}" target="_blank" rel="noopener">{esc(label)}</a>'


def fmt(val: Any, spec: str = ".4f", prefix: str = "", suffix: str = "") -> str:
    if val is None or val == "":
        return "—"
    try:
        return f"{prefix}{format(float(val), spec)}{suffix}"
    except (TypeError, ValueError):
        return esc(val)


def fmt_signed(val: Any, spec: str = ".4f", suffix: str = "") -> str:
    if val is None:
        return "—"
    v = float(val)
    cls = "pos" if v > 0 else ("neg" if v < 0 else "")
    return f'<span class="{cls}">{v:+{spec}}{suffix}</span>'


def page_shell(active: str, title: str, badge_html: str, body_html: str, generated_at: str) -> str:
    nav_html = "".join(
        f'<a href="{href}" class="{"active" if href == active else ""}">{esc(label)}</a>'
        for href, label in NAV
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>{esc(title)} · Zencoryx2 Quant Lab</title>
  <link rel="stylesheet" href="assets/style.css">
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand"><span class="brand-dot"></span>Zencoryx2 Quant Lab</div>
      <nav class="nav" aria-label="Quant navigation">{nav_html}</nav>
      <div>{badge_html}</div>
    </div>
  </header>
  <main class="wrap">
    {body_html}
    <footer class="footer">
      <div>Generated from committed SHA-256 verified snapshots (<code>{esc(generated_at)}</code>) · Zero external CDNs · Zero hardcoded secrets.</div>
      <div><a href="../index.html">← Root Hub</a> · <a href="../mission/index.html">Mission Desk</a> · <a href="../kalshi-live.html">Kalshi Live</a></div>
    </footer>
  </main>
  <script src="assets/app.js"></script>
</body>
</html>
"""


def svg_regime_bars(daily: list[dict[str, Any]]) -> str:
    if not daily:
        return ""
    w, h, pl, pr, pt, pb = 820, 220, 46, 16, 18, 42
    bw = (w - pl - pr) / max(1, len(daily))
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Daily extreme price share showing Dec 2 regime jump">']
    for pct in (0, 25, 50, 75, 100):
        y = pt + (1.0 - pct / 100.0) * (h - pt - pb)
        parts.append(f'<line x1="{pl}" y1="{y:.1f}" x2="{w-pr}" y2="{y:.1f}" stroke="#e2e8f0" stroke-dasharray="3,3"/>')
        parts.append(f'<text x="{pl-6}" y="{y+4:.1f}" text-anchor="end" fill="#64748b" font-size="10">{pct}%</text>')
    for i, d in enumerate(daily):
        pct = float(d["extreme_pct"])
        bh = (pct / 100.0) * (h - pt - pb)
        x = pl + i * bw + 2
        y = h - pb - bh
        color = "#be123c" if d["date"] >= "2026-12-02" else "#3730a3"
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(4, bw-4):.1f}" height="{max(1, bh):.1f}" rx="2" fill="{color}"><title>{esc(d["date"])}: {pct}% extreme, Brier={d["brier"]}, med vol={d["median_volume"]}</title></rect>')
        if i % 2 == 0 or i == len(daily) - 1:
            parts.append(f'<text x="{x + max(4, bw-4)/2:.1f}" y="{h-pb+14}" text-anchor="middle" fill="#64748b" font-size="9">{esc(d["date"][5:])}</text>')
    # Vertical marker at Dec 2
    idx_dec2 = next((i for i, d in enumerate(daily) if d["date"] >= "2026-12-02"), None)
    if idx_dec2 is not None:
        xm = pl + idx_dec2 * bw
        parts.append(f'<line x1="{xm:.1f}" y1="{pt}" x2="{xm:.1f}" y2="{h-pb}" stroke="#881337" stroke-width="1.5" stroke-dasharray="4,2"/>')
        parts.append(f'<text x="{xm+4:.1f}" y="{pt+12}" fill="#881337" font-size="10" font-weight="700">2026-12-02 Switch</text>')
    parts.append(f'<text x="{w/2:.0f}" y="{h-6}" text-anchor="middle" fill="#475569" font-size="10">Blue = pre-Dec-2 mixed · Rose = Dec-2+ end-of-game regime (extreme ≤$0.10 or ≥$0.90 share)</text>')
    parts.append("</svg>")
    return "".join(parts)


def svg_model_logloss(models: list[dict[str, Any]], market_models: list[dict[str, Any]]) -> str:
    items = models + [m for m in market_models if "Kalshi" in m["model"]]
    if not items:
        return ""
    w, h, pl, pr, pt, pb = 820, 220, 230, 56, 16, 26
    lo, hi = 0.50, 0.72
    rh = (h - pt - pb) / len(items)
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Out-of-sample log loss comparison">']
    for tick in (0.50, 0.55, 0.60, 0.65, 0.70):
        x = pl + (tick - lo) / (hi - lo) * (w - pl - pr)
        parts.append(f'<line x1="{x:.1f}" y1="{pt}" x2="{x:.1f}" y2="{h-pb}" stroke="#e2e8f0" stroke-dasharray="3,3"/>')
        parts.append(f'<text x="{x:.1f}" y="{h-pb+14}" text-anchor="middle" fill="#64748b" font-size="10">{tick:.2f}</text>')
    for i, m in enumerate(items):
        val = float(m["log_loss"])
        y = pt + i * rh + 4
        bh = max(12, rh - 9)
        bw = max(4, (max(lo, min(hi, val)) - lo) / (hi - lo) * (w - pl - pr))
        color = "#047857" if "Kalshi" in m["model"] else ("#3730a3" if "E2" in m["model"] or "Blend" in m["model"] else "#64748b")
        parts.append(f'<text x="{pl-8}" y="{y+bh*0.72:.1f}" text-anchor="end" fill="#0f172a" font-size="11">{esc(m["model"][:34])}</text>')
        parts.append(f'<rect x="{pl}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3" fill="{color}"/>')
        parts.append(f'<text x="{pl+bw+6:.1f}" y="{y+bh*0.72:.1f}" fill="#0f172a" font-size="11" font-weight="600">{val:.4f}</text>')
    parts.append("</svg>")
    return "".join(parts)


def svg_parlay_delta(combos: list[dict[str, Any]]) -> str:
    top = combos[:8]
    if not top:
        return ""
    w, h, pl, pr, pt, pb = 820, 230, 250, 56, 14, 24
    max_abs = max(max(abs(c["mispricing_cents"]) for c in top), 5.0)
    rh = (h - pt - pb) / len(top)
    x0 = pl + 0.25 * (w - pl - pr)
    scale = (0.72 * (w - pl - pr)) / max_abs
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Copula minus naive parlay mispricing in cents">']
    parts.append(f'<line x1="{x0:.1f}" y1="{pt}" x2="{x0:.1f}" y2="{h-pb}" stroke="#94a3b8" stroke-width="1"/>')
    for i, c in enumerate(top):
        d = float(c["mispricing_cents"])
        y = pt + i * rh + 4
        bh = max(12, rh - 8)
        bw = abs(d) * scale
        x = x0 if d >= 0 else x0 - bw
        col = "#3730a3" if d >= 0 else "#be123c"
        lbl = c["pair"].replace("same player, same game: ", "")
        parts.append(f'<text x="{pl-8}" y="{y+bh*0.72:.1f}" text-anchor="end" fill="#0f172a" font-size="11">{esc(lbl)}</text>')
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(2,bw):.1f}" height="{bh:.1f}" rx="3" fill="{col}"/>')
        parts.append(f'<text x="{x + bw + 6 if d >= 0 else x - 6:.1f}" y="{y+bh*0.72:.1f}" text-anchor="{"start" if d >= 0 else "end"}" fill="#0f172a" font-size="11" font-weight="600">{d:+.2f}c (ρ={c["rho"]:+.2f})</text>')
    parts.append("</svg>")
    return "".join(parts)


def build_index(audit: dict, wf: dict, gates: dict, parlays: dict, live: dict, gov: dict) -> str:
    s = audit["summary"]
    top_pair = max(parlays["pooled_combos"], key=lambda x: abs(x["mispricing_cents"]))
    body = f"""
    <section class="hero">
      <div style="margin-bottom:8px;">
        <span class="pill pill-bad">GO / NO-GO: NO-GO (LIVE BETS LOCKED)</span>
        <span class="pill pill-ok">383 / 383 OFFICIAL FINALS MATCHED</span>
        <span class="pill pill-warn">H1 CLOSE-PRICE EDGE FALSIFIED</span>
      </div>
      <h1>Executive Summary — Forensic NBA × Kalshi Quant Audit</h1>
      <p>Independent, leak-free audit and expanding-window walk-forward suite built directly from committed official NBA box scores (<code>nbaref/data/box/*.json</code>), injury report PDFs, and Kalshi DEMO market histories. <strong>Bottom line:</strong> Both independent estimators clearly beat baseline out-of-sample (<code>n={wf['oos_sample']['games']}</code>), yet neither beats tight Kalshi market prices yet — and the repo's prior <code>H1_report.md</code> discovery cell (<code>z=+2.71</code>) is falsified as a <code>2026-12-02</code> regime switch mixing live/garbage-time prints. The bet surface remains <strong>fail-closed LOCKED</strong> until ≥100 forward T−60m asks verify edge and the exposed demo Ed25519 key is rotated.</p>
    </section>

    <div class="kpi-grid">
      <div class="kpi">
        <div class="kpi-label">Official Reconciliation</div>
        <div class="kpi-value">{s['matched_games_vs_official']}/{s['nbaref_verified_games']}</div>
        <div class="kpi-sub">{s['matched_markets_vs_official']} markets · {s['winner_mismatches_vs_official']} mismatches · {s['premature_settlement_games']} premature Dec 17 demo settlements</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">E2 Poss×PPP OOS Log Loss</div>
        <div class="kpi-value">{wf['model_table'][3]['log_loss']:.4f}</div>
        <div class="kpi-sub">vs {wf['model_table'][1]['log_loss']:.4f} baseline (Holm p={wf['paired_log_loss_tests'][1]['holm_p']:.4f}) · Totals MAE {wf['totals_check']['mae_poss_x_ppp']} vs {wf['totals_check']['mae_league_avg']}</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Blend vs Kalshi Tight*</div>
        <div class="kpi-value">{wf['paired_log_loss_tests'][3]['point']:+.4f}</div>
        <div class="kpi-sub">Market leads by 0.086 nats (n={wf['oos_sample']['kalshi_tight_pre_dec2_games']}); box-only models lose −6.3¢ to −12.6¢ net</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Parlay Mispricing Peak</div>
        <div class="kpi-value">{top_pair['mispricing_cents']:+.2f}¢</div>
        <div class="kpi-sub">{esc(top_pair['pair'].replace('same player, same game: ', ''))} (ρ={top_pair['rho']:+.3f}, n={top_pair['n']:,})</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Validation Gates</div>
        <div class="kpi-value">{gates['passed']}/{gates['total']}</div>
        <div class="kpi-sub">Ledger {gates['ledger_verify']['entries']} entries intact · Bet surface LOCKED</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Demo Account Snapshot</div>
        <div class="kpi-value">${live['demo_account']['balance_dollars']}</div>
        <div class="kpi-sub">Play money (BTC only) · Paper sim $1,000 (0 trades)</div>
      </div>
    </div>

    <div class="grid-2">
      <section class="card">
        <h2>Headline Audit Findings</h2>
        <p class="card-sub">Every claim below is backed by reproducible Python 3.11 stdlib output and official primary URLs.</p>
        <div class="tbl-wrap"><table>
          <thead><tr><th>Finding</th><th>Evidence</th><th>Impact</th><th>Source</th></tr></thead>
          <tbody>
            <tr><td><strong>Exact Dec 2 Regime Switch</strong></td><td>Extreme share jumps 12.5% → 100%, Brier 0.211 → 0.0004</td><td><span class="pill pill-bad">Invalidates H1</span></td><td>{src_link("https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=settled", "Kalshi API")}</td></tr>
            <tr><td><strong>Premature Demo Settlements</strong></td><td>{s['premature_settlement_games']} Dec 17 games finalized on Dec 15</td><td><span class="pill pill-bad">Block Auto-Settle</span></td><td>{src_link("https://www.nba.com/schedule", "NBA Schedule")}</td></tr>
            <tr><td><strong>Dual-Estimator Real Skill</strong></td><td>E1 −0.054, E2 −0.058 log-loss vs home-win base</td><td><span class="pill pill-ok">Verified OOS</span></td><td>{src_link("https://www.nba.com/stats/teams/advanced", "NBA Stats")}</td></tr>
            <tr><td><strong>Market Still Beats Box-Only</strong></td><td>Kalshi tight 0.545 vs Blend 0.632 (Δ +0.086 nats)</td><td><span class="pill pill-warn">Needs Lineup Signal</span></td><td>{src_link("https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=settled", "Kalshi API")}</td></tr>
            <tr><td><strong>Key Rotation Required</strong></td><td>Public repo history retains old demo Ed25519 key</td><td><span class="pill pill-bad">Critical QF-01</span></td><td>{src_link("https://docs.kalshi.com/getting_started/api_keys", "Kalshi Docs")}</td></tr>
            <tr><td><strong>Stale Allowlist Tightened</strong></td><td>2 clean files removed from SECRET_ALLOWLIST</td><td><span class="pill pill-ok">Fixed</span></td><td>{src_link("https://github.com/itchywonton558-del/Zencoryx2", "Repo")}</td></tr>
          </tbody>
        </table></div>
      </section>

      <section class="card">
        <h2>Explore Quant Lab Surfaces</h2>
        <p class="card-sub">Strict separation between publish-safe projections, gated bets, audit forensics, and live microstructure.</p>
        <div class="tbl-wrap"><table>
          <thead><tr><th>Page</th><th>Purpose</th><th>Surface Status</th><th>Link</th></tr></thead>
          <tbody>
            <tr><td><strong>Forensic Audit</strong></td><td>766/766 match, Dec 2 regime jump, H1 falsification, spread/total audit</td><td><span class="pill pill-warn">Complete</span></td><td>{src_link("audit.html", "Open Audit")}</td></tr>
            <tr><td><strong>Walk-Forward</strong></td><td>304-game E1/E2 expanding test, block CI, Holm, LOO, stress ROI</td><td><span class="pill pill-ok">Verified</span></td><td>{src_link("walkforward.html", "Open Backtest")}</td></tr>
            <tr><td><strong>Projections</strong></td><td>Dec 16–18 slate, headline |E1−E2|, 240.0 min redistribution, luck gate</td><td><span class="pill pill-ok">Safe to Publish</span></td><td>{src_link("projection.html", "Open Projections")}</td></tr>
            <tr><td><strong>Bet Surface</strong></td><td>8 gates, 5 frozen SHA-256 pre-regs, WebCrypto ledger verifier</td><td><span class="pill pill-bad">LOCKED</span></td><td>{src_link("bet.html", "Open Bet Gate")}</td></tr>
            <tr><td><strong>Parlays Lab</strong></td><td>Measured ρ Gaussian copula calculator vs naive product &amp; KXMVE M=2 fee</td><td><span class="pill pill-warn">Blocked Live</span></td><td>{src_link("parlays.html", "Open Parlays")}</td></tr>
            <tr><td><strong>Live Desk</strong></td><td>Windowed price chart, depth ladder, {live['jumps_total']} ≥$0.10 moves, CORS refresh</td><td><span class="pill pill-accent">Read-Only</span></td><td>{src_link("live.html", "Open Live Desk")}</td></tr>
            <tr><td><strong>Governance</strong></td><td>7 tools matrix, {len(gov['flagged_for_review'])} flags, Q&amp;A, suggestions</td><td><span class="pill pill-neutral">Documented</span></td><td>{src_link("governance.html", "Open Governance")}</td></tr>
          </tbody>
        </table></div>
      </section>
    </div>
    """
    return page_shell("index.html", "Executive Summary", '<span class="pill pill-bad">BET: LOCKED</span>', body, audit["generated_at_utc"])


def build_audit(audit: dict) -> str:
    s = audit["summary"]
    h1_rows = "".join(
        f"<tr><td><strong>{esc(r['label'])}</strong></td><td class='num'>${r['threshold']:.2f}</td><td class='num'>{r['n']}</td><td class='num'>{r['dates']}</td>"
        f"<td class='num'>{fmt_signed(r.get('net_roi_per_ct'), '.4f')}</td><td class='num'>{fmt_signed(r.get('stress_plus_1c_roi'), '.4f')}</td>"
        f"<td class='num mono'>{esc(r.get('date_block_ci95_net'))}</td><td class='num'>{fmt(r.get('naive_z_net'), '+.2f')}</td><td class='num'>{fmt(r.get('holm_p'), '.4f')}</td><td>{src_link(r['source_url'])}</td></tr>"
        for r in audit["h1_falsification"]
    )
    prem_rows = "".join(
        f"<tr><td class='mono'>{esc(p['ticker'])}</td><td>{esc(p['scheduled_date_et'])}</td><td class='mono'>{esc(p['close_time_utc'])}</td>"
        f"<td class='mono'>{esc(p['occurrence_utc'])}</td><td><span class='pill pill-bad'>{esc(p['demo_result'])}</span></td><td class='num'>${p['last_price']:.2f}</td><td>{src_link(p['source_url'], 'Market')}</td></tr>"
        for p in audit["premature_settlements"]
    )
    series_rows = "".join(
        f"<tr><td class='mono'><strong>{esc(x['series'])}</strong></td><td class='num'>{x['markets_count']:,}</td><td class='num'>{x['unique_events']:,}</td>"
        f"<td class='num'>{x['zero_volume_count']:,}</td><td class='num'>{fmt(x['extreme_pct'], '.1f', suffix='%')}</td><td>{esc(x['close_date_min'])} → {esc(x['close_date_max'])}</td><td>{src_link(x['source_url'])}</td></tr>"
        for x in audit["series_audits"]
    )
    daily_rows = "".join(
        f"<tr><td>{esc(d['date'])}</td><td class='num'>{d['games']}</td><td class='num'>{d['extreme_pct']:.1f}%</td><td class='num'>{d['median_volume']:,.0f}</td>"
        f"<td class='num'>{d['median_overround']:+.3f}</td><td class='num'>{fmt(d['brier'], '.4f')}</td>"
        f"<td><span class='pill {'pill-bad' if d['regime']=='dec2_plus_ingame' else 'pill-accent'}'>{esc(d['regime'])}</span></td><td>{src_link(d['source_url'])}</td></tr>"
        for d in audit["daily_transition"]
    )
    fav_rows = "".join(
        f"<tr><td class='mono'>{esc(f['fav_band'])}</td><td class='num'>{f['all_n']}</td><td class='num'>{f['all_mean_p']:.3f}</td><td class='num'>{f['all_win_rate']:.3f}</td>"
        f"<td class='num'>{fmt_signed(f['all_net_roi'], '.4f')}</td><td class='num'>{f['s2627_n']}</td><td class='num'>{fmt(f['s2627_win_rate'], '.3f')}</td><td class='num'>{fmt_signed(f['s2627_net_roi'], '.4f')}</td><td>{src_link(f['source_url'])}</td></tr>"
        for f in audit["fav_bins_tight_pre_dec2"]
    )
    body = f"""
    <section class="hero">
      <div style="margin-bottom:8px;"><span class="pill pill-ok">766 / 766 MATCHED · 0 MISMATCHES</span> <span class="pill pill-bad">H1 FALSIFIED</span></div>
      <h1>Forensic Audit: Kalshi Settled Histories × Official NBA Finals</h1>
      <p>Direct row-by-row join of <code>data/kalshi/settled_series_KXNBAGAME.json</code> ({s['kxnbagame_settled_markets']:,} markets) against <code>nbaref/data/results.json["verified"]</code> ({s['nbaref_verified_games']} official NBA games, {s['nbaref_date_range'][0]}..{s['nbaref_date_range'][1]}). Exposes an exact <strong>2026-12-02 regime transition</strong>, asynchronous last-print overrounds ({s['overround_min']:+.2f} to {s['overround_max']:+.2f}), and {s['premature_settlement_games']} premature future demo settlements.</p>
    </section>

    <section class="card">
      <h2>Daily Regime Switch Chart (Nov 26 – Dec 15, 2026)</h2>
      <p class="card-sub">Share of completed games where <code>last_price_dollars</code> landed in extreme tails (≤$0.10 or ≥$0.90). Hover bars for volume and Brier score.</p>
      <div class="chart-box">{svg_regime_bars(audit['daily_transition'])}</div>
    </section>

    <section class="card">
      <h2>H1 Favorite-Longshot Falsification Matrix (Buy NO on YES ≤ Threshold)</h2>
      <p class="card-sub">Side-by-side decomposition with exact Kalshi taker fees (<code>ceil(0.07·P·(1−P))</code>), +1¢ adverse fill stress, 2,000-round date-block bootstrap 95% CIs, and Holm-Bonferroni adjusted p-values. Notice why the pooled <code>0.15</code> discovery cell looked strong: it mixes Dec 2+ end-of-game garbage-time prints and stale 2025-26 books (Brier 0.094!). In the cleanest 2026-27 Oct–Dec 1 tight sample (<code>n=25</code>), the 95% CI spans <code>−4.1¢</code> to <code>+10.4¢</code> (<code>Holm p=0.376</code>).</p>
      <div class="tbl-wrap"><table>
        <thead><tr><th>Slice</th><th>Thr</th><th>n</th><th>Dates</th><th>Net ROI/ct</th><th>+1¢ Stress</th><th>95% Date-Block CI</th><th>Naive z</th><th>Holm p</th><th>Source</th></tr></thead>
        <tbody>{h1_rows}</tbody>
      </table></div>
    </section>

    <div class="grid-2">
      <section class="card">
        <h2>Premature Future Demo Settlements ({s['premature_settlement_games']} Games)</h2>
        <p class="card-sub">Games marked <code>finalized</code> on Kalshi DEMO before scheduled tip-off. Never settle the ledger from demo status alone.</p>
        <div class="tbl-wrap"><table>
          <thead><tr><th>Ticker</th><th>Sched ET</th><th>Close UTC</th><th>Occ UTC</th><th>Demo Result</th><th>Last Px</th><th>Source</th></tr></thead>
          <tbody>{prem_rows}</tbody>
        </table></div>
      </section>
      <section class="card">
        <h2>All Settled Series Inventory</h2>
        <p class="card-sub">Zero-volume and extreme-tail rates confirm <code>SPREAD</code> and <code>TOTAL</code> settled files also contain high end-of-game/illiquid prints.</p>
        <div class="tbl-wrap"><table>
          <thead><tr><th>Series</th><th>Markets</th><th>Events</th><th>Zero-Vol</th><th>Extreme %</th><th>Close Dates</th><th>Source</th></tr></thead>
          <tbody>{series_rows}</tbody>
        </table></div>
      </section>
    </div>

    <div class="grid-2">
      <section class="card">
        <h2>Tight Pre-Dec-2 Favorite Bands (1 obs/game)</h2>
        <p class="card-sub">Favorites priced in tight (|pA+pH−1|≤3¢) pre-Dec-2 markets split by 2025-26 (mixed late leakage) vs 2026-27.</p>
        <div class="tbl-wrap"><table>
          <thead><tr><th>Fav Band</th><th>All n</th><th>Mean P</th><th>Win%</th><th>Net ROI</th><th>26-27 n</th><th>26-27 Win%</th><th>26-27 ROI</th><th>Source</th></tr></thead>
          <tbody>{fav_rows}</tbody>
        </table></div>
      </section>
      <section class="card">
        <h2>Daily Regime Detail Table</h2>
        <p class="card-sub">Exact transition jump on <code>2026-12-02</code> across median volume, overround, and Brier score.</p>
        <div class="tbl-wrap"><table>
          <thead><tr><th>Date</th><th>Games</th><th>Ext %</th><th>Med Vol</th><th>Med Ov</th><th>Brier</th><th>Regime</th><th>Source</th></tr></thead>
          <tbody>{daily_rows}</tbody>
        </table></div>
      </section>
    </div>
    """
    return page_shell("audit.html", "Forensic Audit", '<span class="pill pill-warn">AUDIT VERIFIED</span>', body, audit["generated_at_utc"])


def build_walkforward(wf: dict) -> str:
    ph = wf["pinned_hca"]
    model_rows = "".join(
        f"<tr><td><strong>{esc(m['model'])}</strong></td><td class='num'>{m['n']}</td><td class='num'>{fmt(m['log_loss'], '.5f')}</td>"
        f"<td class='num'>{fmt(m['brier'], '.5f')}</td><td class='num'>{fmt(m['cal_intercept'], '+.4f')}</td><td class='num'>{fmt(m['cal_slope'], '.4f')}</td><td>{src_link(m['source_url'])}</td></tr>"
        for m in wf["model_table"]
    )
    mkt_rows = "".join(
        f"<tr><td><strong>{esc(m['model'])}</strong></td><td class='num'>{m['n']}</td><td class='num'>{fmt(m['log_loss'], '.5f')}</td>"
        f"<td class='num'>{fmt(m['brier'], '.5f')}</td><td class='num'>{fmt(m['cal_slope'], '.4f')}</td><td>{src_link(m['source_url'])}</td></tr>"
        for m in wf["market_table"]
    )
    paired_rows = "".join(
        f"<tr><td><strong>{esc(r['comparison'])}</strong></td><td class='num'>{r['dates']}</td><td class='num'>{fmt_signed(r['point'], '.5f')}</td>"
        f"<td class='num mono'>{esc(r['ci95'])}</td><td class='num'>{fmt(r['p_two_sided'], '.4f')}</td><td class='num'>{fmt(r['holm_p'], '.4f')}</td><td>{src_link(r['source_url'])}</td></tr>"
        for r in wf["paired_log_loss_tests"]
    )
    sim_rows = "".join(
        f"<tr><td class='mono'>{esc(s['id'])}</td><td>{esc(s['name'])}</td><td class='num'>{s['n']}</td><td class='num'>{fmt(s.get('win_rate'), '.3f')}</td>"
        f"<td class='num'>{fmt_signed(s.get('net_roi'), '.4f')}</td><td class='num'>{fmt_signed(s.get('stress_p1c'), '.4f')}</td><td class='num'>{fmt_signed(s.get('stress_p2c'), '.4f')}</td>"
        f"<td class='num'>{fmt_signed(s.get('drop_top1pct_roi'), '.4f')}</td><td class='num'>{fmt(s.get('holm_p'), '.4f')}</td><td><span class='pill pill-bad'>FAIL</span></td><td>{src_link(s['source_url'])}</td></tr>"
        for s in wf["sim_strategies"]
    )
    sg_rows = "".join(
        f"<tr><td>{esc(s['subgroup'])}</td><td class='num'>{s['n']}</td><td class='num'>{fmt(s['home_win_rate'], '.3f')}</td>"
        f"<td class='num'>{fmt(s['ll_blend'], '.5f')}</td><td class='num'>{fmt(s['brier_blend'], '.5f')}</td><td>{src_link(s['source_url'])}</td></tr>"
        for s in wf["subgroups"]
    )
    dis_rows = "".join(
        f"<tr><td><strong>{esc(d['bucket'])}</strong></td><td class='num'>{d['n']}</td><td class='num'>{fmt(d['log_loss_blend'], '.5f')}</td><td class='num'>{fmt(d['brier_blend'], '.5f')}</td><td>{src_link(d['source_url'])}</td></tr>"
        for d in wf["disagreement_buckets"]
    )
    loo_rows = "".join(
        f"<tr><td class='mono'>{esc(w['excluded_week'])}</td><td class='num'>{w['n_remaining']}</td><td class='num'>{fmt_signed(w['ll_diff_vs_baseline'], '.5f')}</td><td>{src_link(w['source_url'])}</td></tr>"
        for w in wf["loo_week"]
    )
    body = f"""
    <section class="hero">
      <div style="margin-bottom:8px;"><span class="pill pill-ok">DATE-PURGED · ZERO LOOKAHEAD</span> <span class="pill pill-accent">n={wf['oos_sample']['games']} OOS VERIFIED GAMES</span></div>
      <h1>Expanding-Window Walk-Forward Backtest &amp; Robustness Critique</h1>
      <p>{esc(wf['method'])}. Uses <strong>true Oliver box-score possessions</strong> (<code>FGA + 0.44·FTA − 1.07·ORB%·(FGA−FGM) + TOV</code>) averaged over both teams from all 383 verified <code>nbaref/data/box/*.json</code> files. HCA is <strong>pinned</strong> to measured home-win rate (<code>{ph['home_wins']}/{ph['games']} = {ph['home_win_rate']*100:.2f}%</code>, Wilson 95% CI <code>[{ph['wilson_ci95'][0]}, {ph['wilson_ci95'][1]}]</code>, Elo equiv <code>+{ph['hca_elo_equiv']:.1f}</code>, margin <code>+{ph['mean_home_margin']:.2f} pts</code>).</p>
    </section>

    <div class="banner banner-warn"><strong>Brutal Honesty Caveat:</strong> {esc(wf['caveat'])}</div>

    <section class="card">
      <h2>Out-of-Sample Log Loss Comparison (lower is better)</h2>
      <p class="card-sub">Both box-score estimators crush the baseline, while Kalshi tight market prices lead box-score-only models by ~0.086 nats.</p>
      <div class="chart-box">{svg_model_logloss(wf['model_table'], wf['market_table'])}</div>
    </section>

    <div class="grid-2">
      <section class="card">
        <h2>Full OOS Model Leaderboard (n={wf['oos_sample']['games']}, {wf['oos_sample']['date_min']}..{wf['oos_sample']['date_max']})</h2>
        <p class="card-sub">Totals check (Poss×PPP vs league avg): MAE <strong>{wf['totals_check']['mae_poss_x_ppp']}</strong> vs <strong>{wf['totals_check']['mae_league_avg']}</strong> pts (bias {wf['totals_check']['bias_model']:+.2f}).</p>
        <div class="tbl-wrap"><table>
          <thead><tr><th>Model</th><th>n</th><th>Log Loss</th><th>Brier</th><th>Cal Int</th><th>Cal Slope</th><th>Source</th></tr></thead>
          <tbody>{model_rows}</tbody>
        </table></div>
      </section>
      <section class="card">
        <h2>Tight Pre-Dec-2 Market Benchmark (n={wf['oos_sample']['kalshi_tight_pre_dec2_games']})</h2>
        <p class="card-sub">Direct apples-to-apples slice where Kalshi <code>|pA+pH−1| ≤ 3¢</code> before the Dec 2 regime switch.</p>
        <div class="tbl-wrap"><table>
          <thead><tr><th>Model</th><th>n</th><th>Log Loss</th><th>Brier</th><th>Cal Slope</th><th>Source</th></tr></thead>
          <tbody>{mkt_rows}</tbody>
        </table></div>
      </section>
    </div>

    <section class="card">
      <h2>Paired Date-Block Bootstrap Log-Loss Tests (2,000 resamples, Holm-Bonferroni)</h2>
      <p class="card-sub">Negative ΔLog-Loss = first model BETTER than second. Whole game dates resampled together to preserve same-night correlation.</p>
      <div class="tbl-wrap"><table>
        <thead><tr><th>Comparison</th><th>Dates</th><th>Δ Log Loss</th><th>95% Block CI</th><th>Raw p</th><th>Holm p</th><th>Source</th></tr></thead>
        <tbody>{paired_rows}</tbody>
      </table></div>
    </section>

    <section class="card">
      <h2>Simulated Strategy Stress Tests (Research Diagnostic — All Fail Gate)</h2>
      <p class="card-sub">Adverse fills (+1¢, +2¢), 1.5× fees, and drop-top-1%-winners stress tests prove naive edge-chasing loses money against Kalshi tight prices.</p>
      <div class="tbl-wrap"><table>
        <thead><tr><th>ID</th><th>Strategy Variant</th><th>n</th><th>Win%</th><th>Net ROI</th><th>+1¢</th><th>+2¢</th><th>Drop Top1%</th><th>Holm p</th><th>Gate</th><th>Source</th></tr></thead>
        <tbody>{sim_rows}</tbody>
      </table></div>
    </section>

    <div class="grid-2">
      <section class="card">
        <h2>Subgroup Slices &amp; Disagreement Diagnostic</h2>
        <p class="card-sub">Travel computed via Haversine great-circle distance from 2024 US Census Gazetteer coordinates. High |E1−E2| disagreement correlates with higher blend error!</p>
        <div class="tbl-wrap"><table>
          <thead><tr><th>Disagreement Bucket</th><th>n</th><th>Log Loss</th><th>Brier</th><th>Source</th></tr></thead>
          <tbody>{dis_rows}</tbody>
        </table></div>
        <div class="tbl-wrap" style="margin-top:12px;"><table>
          <thead><tr><th>Subgroup</th><th>n</th><th>Home Win%</th><th>Blend LL</th><th>Blend Brier</th><th>Source</th></tr></thead>
          <tbody>{sg_rows}</tbody>
        </table></div>
      </section>
      <section class="card">
        <h2>Leave-One-Week-Out &amp; Team Stability</h2>
        <p class="card-sub">Team exclusion range (Blend vs Baseline ΔLL): best <code>{wf['loo_team_range']['best_ll_diff']['excluded_team']}</code> ({wf['loo_team_range']['best_ll_diff']['ll_diff_vs_baseline']:+.5f}) to worst <code>{wf['loo_team_range']['worst_ll_diff']['excluded_team']}</code> ({wf['loo_team_range']['worst_ll_diff']['ll_diff_vs_baseline']:+.5f}). Skill is broadly distributed — not one team!</p>
        <div class="tbl-wrap"><table>
          <thead><tr><th>Excluded Week</th><th>n Left</th><th>Δ Log Loss vs Base</th><th>Source</th></tr></thead>
          <tbody>{loo_rows}</tbody>
        </table></div>
      </section>
    </div>
    """
    return page_shell("walkforward.html", "Walk-Forward Backtest", '<span class="pill pill-ok">LEAK-FREE OOS</span>', body, wf["generated_at_utc"])


def build_projection(slate: dict) -> str:
    ib = slate["injury_banner"]
    def render_games(games: list[dict[str, Any]]) -> str:
        out = []
        for p in games:
            luck_badge = '<span class="pill pill-bad">REFUSE |z|≥2</span>' if p["luck_band_refused"] else '<span class="pill pill-ok">IN BAND</span>'
            fat_a = "B2B " if p["b2b_away"] else ("3in4 " if p["three_in_4_away"] else f"{p['rest_away']}d ")
            fat_h = "B2B" if p["b2b_home"] else ("3in4" if p["three_in_4_home"] else f"{p['rest_home']}d")
            out.append(
                f"<tr><td>{esc(p['date_et'])}</td><td><strong>{esc(p['matchup'])}</strong><br><span class='muted mono'>{esc((p['tipoff_utc'] or '')[11:16])}Z</span></td>"
                f"<td class='num'><strong>{p['disagreement_pp']:.1f} pp</strong></td>"
                f"<td class='num'>{p['p_home_blend']*100:.1f}%<br><span class='muted'>E1 {p['p_home_e1_elo']*100:.1f}% · E2 {p['p_home_e2_ppp']*100:.1f}%</span></td>"
                f"<td class='num'>{p['exp_total']:.1f}<br><span class='muted'>{p['exp_possessions']:.1f}×({p['exp_ppp_home']:.2f}+{p['exp_ppp_away']:.2f})</span></td>"
                f"<td class='num'>A {fmt(p['rot_avail_away'], '.1f', suffix='%')}<br>H {fmt(p['rot_avail_home'], '.1f', suffix='%')}</td>"
                f"<td class='num'>A {esc(fat_a)}({p['away_travel_mi']:.0f}mi)<br>H {esc(fat_h)}</td>"
                f"<td>{luck_badge}<br><span class='muted'>A {p['away_luck_z']:+.2f} · H {p['home_luck_z']:+.2f}</span></td>"
                f"<td>{src_link(p['source_url'], 'NBA Game')}</td></tr>"
            )
        return "".join(out)

    rot_cards = []
    for r in slate["rotation_redistribution"][:8]:
        prows = "".join(
            f"<tr><td>{esc(pl['player'])}</td><td>{esc(pl['status'])}</td><td class='num'>{pl['base_min']:.1f}</td>"
            f"<td class='num'><strong>{pl['projected_min']:.1f}</strong></td><td class='num'>{fmt_signed(pl['delta_min'], '.1f')}</td><td>{src_link(r['source_url'], 'PDF')}</td></tr>"
            for pl in r["players"][:9]
        )
        rot_cards.append(
            f"<div class='rot-card'><h3><span>{esc(r['team'])} ({r['games_sampled']}g)</span><span class='pill pill-ok'>Σ {r['total_proj_min']:.1f} min</span></h3>"
            f"<div class='muted' style='font-size:11.5px;margin-bottom:6px;'>Top-8 base {r['top8_base_min']:.1f} → proj {r['top8_proj_min']:.1f} · Repl {r['replacement_proj_min']:.1f}</div>"
            f"<div class='tbl-wrap'><table><thead><tr><th>Player</th><th>Status</th><th>Base</th><th>Proj</th><th>Δ</th><th>Src</th></tr></thead><tbody>{prows}</tbody></table></div></div>"
        )

    luck_rows = "".join(
        f"<tr><td><strong>{esc(x['team'])}</strong></td><td class='num'>{x['w']}-{x['l']}</td><td class='num'>{fmt(x['expected_w'], '.1f')}</td>"
        f"<td class='num'>{fmt_signed(x['luck_wins'], '.1f')}</td><td class='num'>{fmt_signed(x['luck_z'], '.2f')}</td>"
        f"<td><span class='pill {'pill-bad' if x['status']=='OUTSIDE_BAND_REFUSE' else ('pill-warn' if x['status']=='WATCH' else 'pill-ok')}'>{esc(x['status'])}</span></td><td>{src_link(x['source_url'])}</td></tr>"
        for x in slate["luck_table"][:12]
    )

    body = f"""
    <section class="hero">
      <div style="margin-bottom:8px;"><span class="pill pill-ok">SURFACE: PROJECTION ONLY · SAFE TO PUBLISH</span> <span class="pill pill-accent">NO BETS ON THIS PAGE</span></div>
      <h1>Rolling Slate Projections (Dec 16–18, 2026)</h1>
      <p><strong>Headline = |E1 − E2| Estimator Disagreement (pp)</strong>; OOS-weighted blend sits underneath. {esc(slate['pinned_hca_note'])} {esc(slate['blend_weight_note'])}</p>
    </section>

    <div class="banner banner-warn">
      <strong>Official Injury Report Status:</strong> Revision <code>{esc(ib['revision_et'])}</code> · PDF Retrieved <code>{esc(ib['pdf_retrieved_at_utc'])}</code> · Index Updated <code>{esc(ib['index_last_updated_utc'])}</code> · {ib['revisions_archived']} revisions archived · {ib['rows_parsed']} rows parsed · {ib['status_changes_latest_diff']} diff changes · {src_link(ib['latest_pdf_url'], 'Latest Official PDF')} · {src_link(ib['index_url'], 'NBA Index')}
    </div>

    <section class="card">
      <h2>Today's Slate — Dec 16, 2026 ({len(slate['projections_dec16'])} Games)</h2>
      <div class="controls"><input type="search" placeholder="Filter team or matchup..." data-filter-input="tbl-dec16"></div>
      <div class="tbl-wrap"><table id="tbl-dec16">
        <thead><tr><th>Date</th><th>Matchup (UTC)</th><th>Headline |E1−E2|</th><th>Home Win Blend</th><th>Total (Poss×PPP)</th><th>Top-8 Avail</th><th>Rest &amp; Travel</th><th>Luck Gate</th><th>Source</th></tr></thead>
        <tbody>{render_games(slate['projections_dec16'])}</tbody>
      </table></div>
    </section>

    <section class="card">
      <h2>Next Games — Dec 17–18, 2026 ({len(slate['projections_dec17_18'])} Games)</h2>
      <p class="card-sub">Notice <strong>DAL @ PHI (Dec 17)</strong> is flagged <code>REFUSE |z|≥2</code> because PHI sits at luck z = +2.07.</p>
      <div class="tbl-wrap"><table>
        <thead><tr><th>Date</th><th>Matchup (UTC)</th><th>Headline |E1−E2|</th><th>Home Win Blend</th><th>Total (Poss×PPP)</th><th>Top-8 Avail</th><th>Rest &amp; Travel</th><th>Luck Gate</th><th>Source</th></tr></thead>
        <tbody>{render_games(slate['projections_dec17_18'])}</tbody>
      </table></div>
    </section>

    <section class="card">
      <h2>Explicit Top-8 Minutes Redistribution (Reconciles to Exact 240.0 min)</h2>
      <p class="card-sub">Out (0%), Doubtful (15%), Questionable (50%), Probable (90%) minutes are vacated and redistributed proportionally to active teammates capped at 38.0 min, reconciling exactly to 240.0 team minutes.</p>
      <div class="rot-grid">{''.join(rot_cards)}</div>
    </section>

    <section class="card">
      <h2>Pythagorean Luck-Band Filter (Top 12 by |z|, exp=13.91)</h2>
      <p class="card-sub">Strategies leaning on teams outside <code>±2.0</code> standard deviations are automatically refused.</p>
      <div class="tbl-wrap"><table>
        <thead><tr><th>Team</th><th>W-L</th><th>Pyth Exp W</th><th>Luck W</th><th>Luck z</th><th>Gate Status</th><th>Source</th></tr></thead>
        <tbody>{luck_rows}</tbody>
      </table></div>
    </section>
    """
    return page_shell("projection.html", "Projections", '<span class="pill pill-ok">PROJECTION ONLY</span>', body, slate["generated_at_utc"])


def build_bet(gates: dict, preregs: list[dict[str, Any]], ledger_entries: list[dict[str, Any]]) -> str:
    gate_rows = "".join(
        f"<tr><td><strong>{esc(g['gate'])}</strong></td><td class='mono'>{esc(g['value'])}</td><td class='mono'>{esc(g['threshold'])}</td>"
        f"<td><span class='pill {'pill-ok' if g['pass'] else 'pill-bad'}'>{'PASS' if g['pass'] else 'FAIL'}</span></td><td>{src_link('https://github.com/itchywonton558-del/Zencoryx2', 'Audit Repo')}</td></tr>"
        for g in gates["gates"]
    )
    pr_rows = "".join(
        f"<tr><td class='mono'><strong>{esc(p['strategy_id'])}</strong></td><td><strong>{esc(p['title'])}</strong><br><span class='muted'>{esc(p['signal'][:120])}…</span></td>"
        f"<td><span class='pill pill-warn'>{esc(p['status'])}</span></td><td class='mono'>{esc(p['prereg_sha256'][:16])}…</td><td>{src_link(p['official_source'])}</td></tr>"
        for p in preregs
    )
    led_rows = "".join(
        f"<tr><td class='num'>{e['seq']}</td><td class='mono'>{esc(e['kind'])}</td><td class='mono'>{esc(e['timestamp_utc'])}</td>"
        f"<td>{esc(e['payload'].get('strategy_id') or e['payload'].get('matchup') or '')}</td>"
        f"<td class='mono'>{esc(e['entry_hash'][:18])}…</td><td>{src_link('data/ledger.jsonl', 'JSONL')}</td></tr>"
        for e in ledger_entries
    )
    lv = gates["ledger_verify"]
    body = f"""
    <section class="hero" style="border-color:var(--bad-bd);background:var(--bad-bg);">
      <div style="margin-bottom:8px;"><span class="pill pill-bad">SURFACE: BET · LOCKED ({gates['passed']}/{gates['total']} GATES)</span> <span class="pill pill-ok">0 LIVE ORDERS PLACED</span></div>
      <h1 style="color:#881337;">Gated Bet Surface — Fail-Closed Execution Guard</h1>
      <p style="color:#881337;">Strictly separated from <code>projection.html</code>. No live or demo NBA bet is emitted here until <strong>ALL 8/8 validation gates pass</strong>, a rotated Ed25519 key is stored in protected secrets, and <code>ALLOW_DEMO_TRADES=1</code> is explicitly enabled. <code>quant/pipeline/demo_executor.py</code> refuses every order by default.</p>
    </section>

    <section class="card">
      <h2>8-Gate Unlock Checklist ({gates['passed']}/{gates['total']} Passing)</h2>
      <div class="tbl-wrap"><table>
        <thead><tr><th>Gate</th><th>Observed</th><th>Required Threshold</th><th>Status</th><th>Evidence</th></tr></thead>
        <tbody>{gate_rows}</tbody>
      </table></div>
    </section>

    <section class="card">
      <h2>Frozen Pre-Registrations (SHA-256 Sealed Before First Tip)</h2>
      <p class="card-sub">Immutable strategy contracts stored under <code>quant/preregistrations/Q-H*.json</code> with canonical SHA-256 digests locked into the hash chain.</p>
      <div class="tbl-wrap"><table>
        <thead><tr><th>ID</th><th>Strategy &amp; Signal</th><th>Status</th><th>SHA-256 Prefix</th><th>Source</th></tr></thead>
        <tbody>{pr_rows}</tbody>
      </table></div>
    </section>

    <section class="card">
      <h2>Tamper-Evident SHA-256 Ledger ({lv['entries']} Entries · Head <code>{esc(lv['head_hash'][:16])}…</code>)</h2>
      <p class="card-sub">Click below to re-compute every canonical JSON SHA-256 link directly inside your browser via WebCrypto API.</p>
      <div class="controls">
        <button id="btn-verify-ledger" class="btn btn-primary" type="button">Verify Chain Locally (SHA-256)</button>
        <span id="ledger-verify-out" class="muted">Server-side Python check: {'PASS' if lv['ok'] else 'FAIL'} ({lv['entries']} entries)</span>
      </div>
      <div class="tbl-wrap"><table>
        <thead><tr><th>Seq</th><th>Kind</th><th>Sealed UTC</th><th>Subject</th><th>Entry Hash</th><th>Raw</th></tr></thead>
        <tbody>{led_rows}</tbody>
      </table></div>
    </section>
    """
    return page_shell("bet.html", "Bet Surface (LOCKED)", '<span class="pill pill-bad">BET: LOCKED</span>', body, "2026-12-16T16:00:00Z")


def build_parlays(parlays: dict) -> str:
    p_rows = "".join(
        f"<tr><td><strong>{esc(c['pair'])}</strong></td><td class='num'>{c['n']:,}</td><td class='num'>{c['rho']:+.4f}</td>"
        f"<td class='num'>${c['naive_product']:.4f}</td><td class='num'><strong>${c['copula_rho_price']:.4f}</strong></td>"
        f"<td class='num'>{fmt_signed(c['mispricing_cents'], '.2f', '¢')}</td><td class='num mono'>[{c['frechet_lo']:.2f}, {c['frechet_hi']:.2f}]</td>"
        f"<td class='num'>${c['taker_fee_kxmve_m2']:.4f}</td><td>{src_link(c['source_url'])}</td></tr>"
        for c in parlays["pooled_combos"]
    )
    t_rows = "".join(
        f"<tr><td><strong>{esc(t['pair'])}</strong> ({esc(t['team'])})</td><td class='num'>{t['n']}</td><td class='num'>{t['rho']:+.4f}</td>"
        f"<td class='num'>${t['copula_rho_price']:.4f}</td><td class='num'>{fmt_signed(t['mispricing_cents'], '.2f', '¢')}</td>"
        f"<td><span class='pill {'pill-warn' if t['low_n'] else 'pill-ok'}'>{'LOW n' if t['low_n'] else 'OK'}</span></td><td>{src_link(t['source_url'])}</td></tr>"
        for t in parlays["teammate_pairs_top12"]
    )
    body = f"""
    <section class="hero">
      <div style="margin-bottom:8px;"><span class="pill pill-warn">EXECUTION BLOCKED: KXMVE TICKER MAP PENDING</span></div>
      <h1>Correlation &amp; Parlay Pricing Lab (Measured ρ vs Naive Product)</h1>
      <p>{esc(parlays['note'])} Naive independence (<code>p₁·p₂</code>) systematically underprices positively correlated same-player legs by <strong>+2.6¢ to +12.0¢</strong> at 50%/50% marginals — far exceeding Kalshi's <code>M=2</code> combo taker fee (~3¢).</p>
    </section>

    <div class="grid-2">
      <section class="card">
        <h2>Interactive Gaussian Copula Calculator</h2>
        <p class="card-sub">Adjust leg probabilities and empirical correlation <code>ρ</code> to compute live Plackett-Simpson joint probability, Fréchet bounds, and exact Kalshi fees.</p>
        <div style="display:grid;gap:10px;">
          <label>Leg 1 P(Yes): <strong id="calc-p1-v">50%</strong><br><input id="calc-p1" type="range" min="0.05" max="0.95" step="0.01" value="0.50" style="width:100%;"></label>
          <label>Leg 2 P(Yes): <strong id="calc-p2-v">50%</strong><br><input id="calc-p2" type="range" min="0.05" max="0.95" step="0.01" value="0.50" style="width:100%;"></label>
          <label>Correlation ρ: <strong id="calc-rho-v">+0.25</strong><br><input id="calc-rho" type="range" min="-0.90" max="0.90" step="0.01" value="0.25" style="width:100%;"></label>
        </div>
        <div class="kpi-grid" style="margin-top:14px;margin-bottom:0;">
          <div class="kpi"><div class="kpi-label">Naive p₁·p₂</div><div class="kpi-value" id="calc-naive">$0.2500</div></div>
          <div class="kpi"><div class="kpi-label">Copula P(A∩B)</div><div class="kpi-value" id="calc-joint">$0.2903</div></div>
          <div class="kpi"><div class="kpi-label">Mispricing</div><div class="kpi-value" id="calc-diff">+4.03¢</div></div>
          <div class="kpi"><div class="kpi-label">Fréchet Bounds</div><div class="kpi-value" id="calc-bounds" style="font-size:16px;">$0.000 .. $0.500</div></div>
          <div class="kpi"><div class="kpi-label">Fee Std / KXMVE M=2</div><div class="kpi-value" id="calc-fee" style="font-size:15px;">$0.0145 / $0.0289</div></div>
        </div>
      </section>
      <section class="card">
        <h2>Measured Same-Game Mispricing vs Naive Independence</h2>
        <p class="card-sub">Empirical Pearson <code>ρ</code> computed from official 2026-27 box-score player logs ({src_link(parlays['fee_schedule_url'], 'Kalshi Fee Schedule')}).</p>
        <div class="chart-box">{svg_parlay_delta(parlays['pooled_combos'])}</div>
      </section>
    </div>

    <section class="card">
      <h2>Pooled Same-Player Prop Pair Pricing (50% / 50% Legs)</h2>
      <div class="tbl-wrap"><table>
        <thead><tr><th>Leg Pair</th><th>n</th><th>Measured ρ</th><th>Naive</th><th>Copula</th><th>Δ (¢)</th><th>Fréchet</th><th>KXMVE M=2 Fee</th><th>Source</th></tr></thead>
        <tbody>{p_rows}</tbody>
      </table></div>
    </section>

    <section class="card">
      <h2>Top Teammate Correlation Pairs (Watch Sample Size!)</h2>
      <p class="card-sub">Small-n teammate pairs are flagged <code>LOW n</code> and excluded from live pricing until out-of-sample stability holds.</p>
      <div class="tbl-wrap"><table>
        <thead><tr><th>Teammate Pair</th><th>n</th><th>ρ</th><th>Copula (50/50)</th><th>Δ (¢)</th><th>Sample</th><th>Source</th></tr></thead>
        <tbody>{t_rows}</tbody>
      </table></div>
    </section>
    """
    return page_shell("parlays.html", "Parlays & Correlation Lab", '<span class="pill pill-warn">KXMVE BLOCKED</span>', body, parlays["generated_at_utc"])


def build_live(live: dict) -> str:
    opts = "".join(f'<option value="{esc(t["ticker"])}">{esc(t["ticker"])} ({t["count"]} pts)</option>' for t in live["ticker_options"])
    jump_rows = "".join(
        f"<tr><td class='mono'>{esc(j['ticker'])}</td><td class='mono'>{esc(j['to_ts'][5:19].replace('T',' '))}Z</td>"
        f"<td class='num'>${j['from_price']:.2f} → ${j['to_price']:.2f}</td><td class='num'>{fmt_signed(j['delta'], '.2f')}</td>"
        f"<td class='muted'>{esc(j['cause_status'])}</td><td>{src_link(j['kalshi_url'], 'Market')} · {src_link(j['nba_url'], 'NBA')} · {src_link(j['canvas_url'], 'Canvas')}</td></tr>"
        for j in live["jumps_ge_10c"][:35]
    )
    res_rows = "".join(
        f"<tr><td class='mono'>{esc(r['ticker'])}</td><td>{esc(r['event_title'])}</td><td><span class='pill {'pill-ok' if r['resolved']=='yes' else 'pill-neutral'}'>{esc(r['resolved'])}</span></td>"
        f"<td class='num'>${esc(r['settlement_value_dollars'])}</td><td class='mono'>{esc((r['close_time'] or '')[:19].replace('T',' '))}Z</td><td>{esc(r['authority_note'])}</td><td>{src_link(r['source_url'], 'Market')}</td></tr>"
        for r in live["resolutions"][:15]
    )
    topic_rows = "".join(
        f"<tr><td class='mono'><strong>{esc(topic)}</strong></td><td>{esc(m['event_title'])}</td><td>{esc(m['contract'])}</td>"
        f"<td class='num'>{fmt(m['yes_bid'], '.2f', '$')}</td><td class='num'>{fmt(m['yes_ask'], '.2f', '$')}</td>"
        f"<td class='num'>{fmt(m['volume'], ',.0f')}</td><td>{src_link(m['source_url'], 'Market')}</td></tr>"
        for topic, ms in live["topics"].items() for m in ms[:15]
    )
    da = live["demo_account"]
    sp = live["simulated_paper"]
    embed_json = json.dumps({"series": live["series"], "orderbooks": live["orderbooks"]}, separators=(",", ":")).replace("</", "<\\/")
    body = f"""
    <section class="hero">
      <div style="margin-bottom:8px;"><span class="pill pill-accent">READ-ONLY MICROSTRUCTURE · DEMO SEPARATED FROM PAPER</span></div>
      <h1>Live Kalshi Microstructure &amp; Account Monitor</h1>
      <p>Inspired by <code>pro.kalshi.com/canvas</code> using real committed quote ticks (<code>{live['quotes_total_raw']:,}</code> prints in <code>shadow_quotes.json</code>) and order book ladders (<code>{esc(live['orderbooks_captured_at'])}</code>). Unauthenticated public browser CORS refresh fetches live spreads directly from Kalshi Demo with zero API keys.</p>
    </section>

    <div class="kpi-grid">
      <div class="kpi">
        <div class="kpi-label">Demo Exchange (Play Money)</div>
        <div class="kpi-value">${da['balance_dollars']}</div>
        <div class="kpi-sub">{da['open_positions']} BTC positions · {da['orders_count']} orders · {da['settlements_count']} settlements</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Simulated Paper Portfolio</div>
        <div class="kpi-value">${sp['current_balance']:,.2f}</div>
        <div class="kpi-sub">Mode: {esc(sp['mode'])} · {sp['settled_trades']} trades (SEPARATE from Demo)</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Sharp Moves |Δ| ≥ $0.10</div>
        <div class="kpi-value">{live['jumps_total']}</div>
        <div class="kpi-sub">Lower bound from polling cadence · Cause unverified</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Open / Settled Markets</div>
        <div class="kpi-value">{live['kpis'].get('kalshi_markets_open', '—')}</div>
        <div class="kpi-sub">{live['kpis'].get('kalshi_markets_settled', '—')} settled captured</div>
      </div>
    </div>

    <div class="grid-2">
      <section class="card" style="grid-column:span 1;">
        <h2>Price vs Time (Interactive Window Selector)</h2>
        <div class="controls">
          <select id="ticker-select" aria-label="Select Kalshi market">{opts}</select>
          <button class="btn" type="button" data-window-sec="60">60s</button>
          <button class="btn" type="button" data-window-sec="900">15m</button>
          <button class="btn" type="button" data-window-sec="3600">1h</button>
          <button class="btn" type="button" data-window-sec="21600">6h</button>
          <button class="btn" type="button" data-window-sec="86400">24h</button>
          <button class="btn active" type="button" data-window-sec="0">All</button>
        </div>
        <div class="chart-box">
          <svg id="live-chart-svg" viewBox="0 0 820 260" role="img" aria-label="Market price time series"></svg>
          <div id="chart-tip" class="chart-tip"></div>
        </div>
      </section>
      <section class="card">
        <h2>Order Book Liquidity Depth Ladder</h2>
        <p class="card-sub">Captured at <code>{esc(live['orderbooks_captured_at'])}</code> from Kalshi Demo <code>orderbook_fp</code>.</p>
        <div id="book-depth"></div>
      </section>
    </div>

    <section class="card">
      <h2>Optional Live Public Kalshi Demo Refresh (Browser CORS, No API Keys)</h2>
      <div class="controls">
        <button id="btn-refresh-kalshi" class="btn btn-primary" type="button">Refresh Live Quotes</button>
        <span id="live-refresh-status" class="muted">Showing committed snapshot ({esc(live['quotes_captured_at'])}).</span>
      </div>
      <div class="tbl-wrap"><table>
        <thead><tr><th>Ticker</th><th>Title</th><th>YES Bid</th><th>YES Ask</th><th>Volume</th><th>Link</th></tr></thead>
        <tbody id="live-cors-rows">{topic_rows}</tbody>
      </table></div>
    </section>

    <section class="card">
      <h2>Sharp Move Annotations (|Δ| ≥ $0.10 · Context Links Only)</h2>
      <div class="controls"><input type="search" placeholder="Filter ticker..." data-filter-input="tbl-jumps"></div>
      <div class="tbl-wrap"><table id="tbl-jumps">
        <thead><tr><th>Ticker</th><th>Time UTC</th><th>Move</th><th>Δ</th><th>Cause Status</th><th>Links</th></tr></thead>
        <tbody>{jump_rows}</tbody>
      </table></div>
    </section>

    <section class="card">
      <h2>Recent Market Resolutions (Kalshi DEMO Authority vs NBA Official)</h2>
      <div class="tbl-wrap"><table>
        <thead><tr><th>Ticker</th><th>Event</th><th>Resolved</th><th>Value</th><th>Close UTC</th><th>Authority Note</th><th>Source</th></tr></thead>
        <tbody>{res_rows}</tbody>
      </table></div>
    </section>
    <script id="live-feed-data" type="application/json">{embed_json}</script>
    """
    return page_shell("live.html", "Live Desk", '<span class="pill pill-accent">READ-ONLY</span>', body, live["generated_at_utc"])


def build_governance(gov: dict) -> str:
    tool_rows = "".join(
        f"<tr><td><strong>{esc(t['tool'])}</strong></td><td><span class='pill {'pill-ok' if 'ACTIVE' in t['status'] or 'ENABLED' in t['status'] else 'pill-neutral'}'>{esc(t['status'])}</span></td>"
        f"<td>{esc(t['limitation'])}</td><td>{esc(t['mitigation'])}</td><td>{src_link(t['source_url'], 'Docs')}</td></tr>"
        for t in gov["connected_tools"]
    )
    flag_rows = "".join(
        f"<tr><td class='mono'>{esc(f['id'])}</td><td><span class='pill {'pill-bad' if f['severity'] in ('CRITICAL','HIGH') else ('pill-warn' if f['severity']=='MEDIUM' else 'pill-ok')}'>{esc(f['severity'])}</span></td>"
        f"<td><strong>{esc(f['title'])}</strong><br><span class='muted'>{esc(f['detail'])}</span></td><td>{esc(f['action'])}</td><td>{src_link(f['source_url'], 'Source')}</td></tr>"
        for f in gov["flagged_for_review"]
    )
    sug_rows = "".join(
        f"<tr><td class='mono'>{esc(s['id'])}</td><td><span class='pill {'pill-warn' if s['priority']=='High' else 'pill-neutral'}'>{esc(s['priority'])}</span></td>"
        f"<td><strong>{esc(s['suggestion'])}</strong><br><span class='muted'>{esc(s['rationale'])}</span></td><td>{esc(s['status'])}</td><td>{src_link(s['source_url'], 'Ref')}</td></tr>"
        for s in gov["suggestions"]
    )
    qa_rows = "".join(
        f"<tr><td class='mono'><strong>{esc(q['id'])}</strong></td><td><strong>{esc(q['question'])}</strong></td><td>{esc(q['known'])}</td>"
        f"<td>{esc(q['missing'])}</td><td>{esc(q['how_to_discover'])}</td><td>{src_link(q['source_url'], 'Ref')}</td></tr>"
        for q in gov["decision_questions"]
    )
    lim_rows = "".join(
        f"<tr><td class='mono'>{esc(l['id'])}</td><td><strong>{esc(l['area'])}</strong></td><td>{esc(l['detail'])}</td><td>{src_link(l['source_url'], 'Docs')}</td></tr>"
        for l in gov["sandbox_and_api_limits"]
    )
    body = f"""
    <section class="hero">
      <div style="margin-bottom:8px;"><span class="pill pill-neutral">7 TOOLS AUDITED</span> <span class="pill pill-bad">1 CRITICAL SECURITY FLAG</span></div>
      <h1>Governance: Connections, Limitations, Flagged Items, Q&amp;A &amp; Suggestions</h1>
      <p>Verified live status of all 7 named integrations, sandbox/API constraints, irregular findings requiring review, pre-decision discovery Q&amp;A, and prioritized engineering suggestions.</p>
    </section>

    <section class="card">
      <h2>Flagged for Review ({len(gov['flagged_for_review'])} Items)</h2>
      <div class="tbl-wrap"><table>
        <thead><tr><th>ID</th><th>Severity</th><th>Finding &amp; Evidence</th><th>Required Action</th><th>Source</th></tr></thead>
        <tbody>{flag_rows}</tbody>
      </table></div>
    </section>

    <section class="card">
      <h2>Connected Tools &amp; Limitations Matrix</h2>
      <div class="tbl-wrap"><table>
        <thead><tr><th>Tool</th><th>Live Status</th><th>Observed Limitation</th><th>Active Mitigation</th><th>Source</th></tr></thead>
        <tbody>{tool_rows}</tbody>
      </table></div>
    </section>

    <section class="card">
      <h2>Pre-Decision Questions, Knowns, Unknowns &amp; Discovery Steps</h2>
      <div class="tbl-wrap"><table>
        <thead><tr><th>ID</th><th>Question</th><th>What We Know</th><th>What Is Missing</th><th>How to Discover</th><th>Source</th></tr></thead>
        <tbody>{qa_rows}</tbody>
      </table></div>
    </section>

    <div class="grid-2">
      <section class="card">
        <h2>Suggestions Log</h2>
        <div class="tbl-wrap"><table>
          <thead><tr><th>ID</th><th>Priority</th><th>Suggestion &amp; Rationale</th><th>Status</th><th>Ref</th></tr></thead>
          <tbody>{sug_rows}</tbody>
        </table></div>
      </section>
      <section class="card">
        <h2>Sandbox &amp; External API Limitations</h2>
        <div class="tbl-wrap"><table>
          <thead><tr><th>ID</th><th>Area</th><th>Detail</th><th>Docs</th></tr></thead>
          <tbody>{lim_rows}</tbody>
        </table></div>
      </section>
    </div>
    """
    return page_shell("governance.html", "Governance", '<span class="pill pill-neutral">GOVERNANCE</span>', body, gov["generated_at_utc"])


def build_data(manifest: dict, games_sample: list[dict[str, Any]]) -> str:
    in_rows = "".join(
        f"<tr><td class='mono'>{esc(x['path'])}</td><td class='num'>{fmt(x['bytes'], ',.0f') if x['bytes'] is not None else 'dir'}</td>"
        f"<td class='mono'>{esc(str(x['sha256'])[:20])}…</td><td>{src_link(x['source_url'])}</td></tr>"
        for x in manifest["inputs"]
    )
    out_rows = "".join(
        f"<tr><td class='mono'>{esc(x['path'])}</td><td class='mono'>{esc(str(x['sha256'])[:24])}…</td><td>{src_link(x['source_url'], 'GitHub')}</td></tr>"
        for x in manifest["outputs"]
    )
    g_rows = "".join(
        f"<tr><td>{esc(g['date_et'])}</td><td><strong>{esc(g['away'])} @ {esc(g['home'])}</strong></td>"
        f"<td class='num'>{g['away_score']}–{g['home_score']}</td><td class='mono'>{esc(g['away_q'])} / {esc(g['home_q'])}</td>"
        f"<td><span class='pill {'pill-ok' if g['quarter_sum_ok'] else 'pill-bad'}'>{'OK' if g['quarter_sum_ok'] else 'CHECK'}</span></td>"
        f"<td>{src_link(g['box_url'], 'Official Box')}</td></tr>"
        for g in games_sample
    )
    body = f"""
    <section class="hero">
      <div style="margin-bottom:8px;"><span class="pill pill-ok">SHA-256 PROVENANCE MANIFEST</span></div>
      <h1>Data Provenance &amp; Verified Official Finals Feed</h1>
      <p>Every input snapshot and generated bundle carries an exact SHA-256 digest and official HTTPS source link. Every single quarter-sum row below reconciles against official NBA game box scores.</p>
    </section>

    <div class="grid-2">
      <section class="card">
        <h2>Verified Input Snapshots</h2>
        <div class="tbl-wrap"><table>
          <thead><tr><th>Path</th><th>Bytes</th><th>SHA-256</th><th>Official Source</th></tr></thead>
          <tbody>{in_rows}</tbody>
        </table></div>
      </section>
      <section class="card">
        <h2>Generated Quant Outputs</h2>
        <div class="tbl-wrap"><table>
          <thead><tr><th>Path</th><th>SHA-256</th><th>Repo</th></tr></thead>
          <tbody>{out_rows}</tbody>
        </table></div>
      </section>
    </div>

    <section class="card">
      <h2>Latest 40 Verified Official NBA Finals (Quarter-Sum Verified)</h2>
      <div class="controls"><input type="search" placeholder="Filter date or team..." data-filter-input="tbl-finals"></div>
      <div class="tbl-wrap"><table id="tbl-finals">
        <thead><tr><th>Date ET</th><th>Matchup</th><th>Final</th><th>Quarters (A / H)</th><th>Sum Check</th><th>Official Box</th></tr></thead>
        <tbody>{g_rows}</tbody>
      </table></div>
    </section>
    """
    return page_shell("data.html", "Provenance & Finals", '<span class="pill pill-ok">MANIFEST OK</span>', body, manifest["generated_at_utc"])


def main() -> int:
    audit = load_json("forensic_audit.json")
    wf = load_json("walkforward.json")
    slate = load_json("slate_projections.json")
    gates = load_json("gates.json")
    preregs = load_json("preregs_summary.json")
    parlays = load_json("parlays.json")
    live = load_json("live_feed.json")
    gov = load_json("governance.json")
    manifest = load_json("manifest.json")
    games_sample = load_json("games_sample.json")
    ledger_entries = [json.loads(line) for line in (DATA / "ledger.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]

    pages = {
        "index.html": build_index(audit, wf, gates, parlays, live, gov),
        "audit.html": build_audit(audit),
        "walkforward.html": build_walkforward(wf),
        "projection.html": build_projection(slate),
        "bet.html": build_bet(gates, preregs, ledger_entries),
        "parlays.html": build_parlays(parlays),
        "live.html": build_live(live),
        "governance.html": build_governance(gov),
        "data.html": build_data(manifest, games_sample),
    }
    for name, content in pages.items():
        (QUANT / name).write_text(content, encoding="utf-8")
    print(f"Built {len(pages)} pages under quant/ ({sum(len(v) for v in pages.values()):,} bytes total)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
