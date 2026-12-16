#!/usr/bin/env python3
"""Build the Zencoryx sub-site into zencoryx/.

Reads the run artifacts (predictions, signals, portfolio, backtests, prereg,
ledger, provenance) and the NBA official data files (when collected), renders
every table with a source link per row (blank + flagged when unverified),
injects them into site/pages/*.html markers, copies assets, and writes the
dashboard's data/live.json.

Usage:  python tools/build_zencoryx_site.py
Output: zencoryx/  (uploaded to GitHub Pages by .github/workflows/pages.yml)
"""
from __future__ import annotations

import datetime as dt
import html
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

PAGES = ROOT / "site" / "pages"
ASSETS = ROOT / "site" / "assets"
DIST = ROOT / "zencoryx"

UNVERIFIED = '<span class="badge badge-warn">UNVERIFIED</span>'
NO_SOURCE = ('<span class="badge badge-warn">no official source — '
             'FLAGGED</span>')


def load(path: Path, default=None):
    if path.exists():
        try:
            return json.loads(path.read_text())
        except json.JSONDecodeError:
            return default
    return default


def esc(x) -> str:
    if x is None or x == "":
        return '<span class="muted">—</span>'
    return html.escape(str(x))


def table(headers: list[str], rows: list[list[str]], caption: str = "") -> str:
    if not rows:
        rows = [[f'<td colspan="{len(headers)}" class="muted">No data '
                 f'retrieved in this build — see Flagged for Review</td>']]
    cap = f"<caption>{html.escape(caption)}</caption>" if caption else ""
    th = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(r) + "</tr>" for r in rows)
    return (f'<div class="table-wrap"><table class="data">{cap}'
            f"<thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>")


def badge(ok: bool, label: str = "") -> str:
    cls = "badge badge-ok" if ok else "badge badge-bad"
    return f'<span class="{cls}">{label or ("PASS" if ok else "FAIL")}</span>'


# ------------------------------------------------------------------ picks
def build_picks() -> str:
    preds = load(ROOT / "data" / "runs" / "predictions.json", {})
    signals = load(ROOT / "data" / "runs" / "signals.json", {})
    src = "https://www.nba.com/schedule"
    kalshi_src = "https://trading-api.readme.io/reference/getmarkets"
    rows = []
    for r in preds.get("rows", []):
        if r.get("kind") not in ("moneyline", "spread", "total", None):
            continue
        mode = r.get("mode", "simulated")
        mtag = ('<span class="badge badge-sim">SIMULATED</span>'
                if mode == "simulated" else
                '<span class="badge badge-ok">OFFICIAL</span>')
        dis = r.get("disagreement")
        rows.append([
            f"<td>{esc(r.get('home'))} vs {esc(r.get('visitor'))}</td>",
            f"<td>{esc(r.get('kind'))}</td>",
            f"<td>{esc(r.get('market_ticker'))}</td>",
            f"<td>{esc(round(r['p_blend'], 3)) if r.get('p_blend') is not None else esc(None)}</td>",
            f"<td>{esc(round(dis, 3)) if dis is not None else esc(None)}</td>",
            f"<td>{esc(round(r['market_yes_price'], 3)) if r.get('market_yes_price') is not None else esc(None)}</td>",
            f"<td>{esc(round(r['edge_blend_vs_market'], 3)) if r.get('edge_blend_vs_market') is not None else esc(None)}</td>",
            f"<td>{mtag}</td>",
            f'<td><a href="{src}" target="_blank" rel="noopener">NBA schedule</a> · '
            f'<a href="{kalshi_src}" target="_blank" rel="noopener">Kalshi markets</a></td>',
        ])
    head = ["Matchup", "Market", "Ticker", "Model line", "Disagreement",
            "Market yes", "Edge", "Data", "Sources"]
    out = table(head, rows,
                "Upcoming slate — headline signal is estimator disagreement; "
                "blend printed underneath (never a single blended rating)")
    # published signals
    srows = []
    for sid, block in (signals.get("strategies") or {}).items():
        for s in block.get("signals", []):
            srows.append([
                f"<td>{esc(sid)}</td>",
                f"<td>{esc(s.get('ticker'))}</td>",
                f"<td>{esc(s.get('side'))}</td>",
                f"<td>{esc(s.get('price'))}</td>",
                f"<td>{esc(s.get('edge'))}</td>",
                f"<td><code>{esc(str(s.get('ledger_hash', ''))[:16])}…</code></td>",
                f'<td><a href="https://trading-api.readme.io/reference/postorders" '
                f'target="_blank" rel="noopener">Kalshi order API</a></td>',
            ])
    out += table(["Strategy", "Ticker", "Side", "Price", "Edge",
                  "Ledger hash (published pre-tip)", "Source"],
                 srows, "Published picks — hash committed to the ledger "
                        "before tip-off")
    return out


# ------------------------------------------------------------ strategies
def build_strategies() -> str:
    rows = []
    for p in sorted((ROOT / "data" / "prereg").glob("*.json")):
        rec = load(p, {})
        spec = rec.get("spec", {})
        rows.append([
            f"<td>{esc(spec.get('id'))}</td>",
            f"<td>{esc(spec.get('name'))}</td>",
            f"<td class='small'>{esc(spec.get('signal'))}</td>",
            f"<td><code class='small'>{esc(json.dumps(spec.get('thresholds', {})))}</code></td>",
            f"<td class='small'>{esc(json.dumps(spec.get('universe', {})))}</td>",
            f"<td class='small'>{esc(spec.get('settlement_rule'))}</td>",
            f"<td><code class='small'>{esc(str(rec.get('sha256', ''))[:20])}…</code></td>",
            f"<td>{esc(rec.get('frozen_at'))}</td>",
            f'<td><a href="https://trading-api.readme.io/reference" '
            f'target="_blank" rel="noopener">Kalshi docs</a></td>',
        ])
    out = table(["ID", "Name", "Signal", "Thresholds", "Universe",
                 "Settlement rule", "Prereg SHA-256", "Frozen at", "Source"],
                rows, "Pre-registration — frozen before first bet; "
                      "immutable (tamper-evident)")
    # gates
    bt = load(ROOT / "data" / "runs" / "backtests" / "latest.json", {})
    grows = []
    for sid, rep in sorted((bt.get("strategies") or {}).items()):
        gates = {g["id"]: g for g in rep.get("gates", [])}
        grows.append([
            f"<td>{esc(sid)}</td>",
            f"<td>{badge(rep.get('passed'))}</td>",
            f"<td>{esc(rep.get('n_trades'))}</td>",
            f"<td>{esc(rep.get('total_pnl'))}</td>",
            f"<td>{esc(rep.get('mean_pnl'))}</td>",
            f"<td>{' '.join(badge(g['passed'], gid) for gid, g in sorted(gates.items()))}</td>",
            f"<td class='small'>{esc((rep.get('critique') or [{}])[0].get('point', ''))}</td>",
            f'<td><a href="https://trading-api.readme.io/reference" '
            f'target="_blank" rel="noopener">Kalshi settlement</a></td>',
        ])
    out += table(["Strategy", "Publish?", "N", "Total PnL", "Mean PnL",
                  "Gates", "Top critique", "Source"], grows,
                 "Walk-forward backtest validation gates (SIMULATED feed) — "
                 "strategies publish only when every gate passes")
    # critique detail
    crit = ['<h3>Robustness critiques (strongest case AGAINST each strategy)</h3>']
    for sid, rep in sorted((bt.get("strategies") or {}).items()):
        items = "".join(
            f'<li class="sev-{html.escape(c.get("severity","info"))}">'
            f'{html.escape(c.get("point",""))}</li>'
            for c in rep.get("critique", []))
        crit.append(f"<details><summary><b>{html.escape(sid)}</b> — "
                    f"{'PASSED' if rep.get('passed') else 'REFUSED'}"
                    f"</summary><ul>{items}</ul></details>")
    return out + "".join(crit)


# ----------------------------------------------------------- performance
def build_performance() -> str:
    rep = load(ROOT / "data" / "runs" / "report.json", {})
    perf = rep.get("performance", {})
    kpis = [
        ("Cash", perf.get("cash")), ("Realized PnL", perf.get("realized_pnl")),
        ("Trades", perf.get("n_settled")), ("Hit rate", perf.get("hit_rate")),
        ("ROI", perf.get("roi")), ("Fees paid", perf.get("fees_paid")),
        ("z vs price-implied", perf.get("z_vs_price_implied")),
    ]
    kpi_html = "".join(
        f'<div class="kpi"><div class="kpi-v">{esc(v)}</div>'
        f'<div class="kpi-k">{html.escape(k)}</div></div>' for k, v in kpis)
    cats = rep.get("categories", {})
    rows = []
    for section, label in (("by_strategy", "Strategy"), ("by_kind", "Market kind"),
                           ("by_topic", "Topic"), ("by_team", "Team")):
        for k, v in sorted((cats.get(section) or {}).items()):
            rows.append([
                f"<td>{label}</td>", f"<td>{esc(k)}</td>",
                f"<td>{esc(v.get('n'))}</td>",
                f"<td>{esc(v.get('wins'))}</td>",
                f"<td>{esc(v.get('hit_rate'))}</td>",
                f"<td>{esc(v.get('pnl'))}</td>",
                f'<td><a href="https://kalshi.com/fees" target="_blank" '
                f'rel="noopener">fee schedule</a></td>',
            ])
    bt = load(ROOT / "data" / "runs" / "backtests" / "latest.json", {})
    brows = []
    for sid, r in sorted((bt.get("strategies") or {}).items()):
        brows.append([
            f"<td>{esc(sid)}</td>", f"<td>{badge(r.get('passed'))}</td>",
            f"<td>{esc(r.get('n_trades'))}</td>",
            f"<td>{esc(r.get('total_pnl'))}</td>",
            f"<td>{esc(r.get('mean_pnl'))}</td>",
            f'<td><a href="https://pro.kalshi.com/canvas" target="_blank" '
            f'rel="noopener">Kalshi Canvas</a></td>',
        ])
    return (f'<div class="kpis">{kpi_html}</div>' +
            table(["Categorized by", "Category", "N", "Wins", "Hit rate",
                   "PnL", "Source"], rows,
                  "Trade categorization — portfolio performance by strategy, "
                  "market type, topic and team") +
            table(["Strategy", "Publish?", "N", "PnL", "Mean", "Source"],
                  brows, "Backtest performance (SIMULATED — validates "
                         "machinery, not real-market edge)"))


# ----------------------------------------------------------------- data
def build_data() -> str:
    out = []
    # provenance manifest
    man = load(ROOT / "data" / "provenance" / "latest_manifest.json", {})
    rows = []
    for r in man.get("records", []):
        rows.append([
            f"<td>{esc(r.get('feed'))}</td>",
            f"<td>{esc(r.get('source_name'))}</td>",
            f"<td>{badge(bool(r.get('passed')), r.get('status','').upper())}</td>",
            f"<td>{esc(r.get('retrieved_at'))}</td>",
            f"<td>{esc(r.get('age_hours'))} h</td>",
            f"<td>{esc(r.get('freshness_limit_h'))} h</td>",
            (f"<td><code class='small'>{esc(str(r.get('sha256'))[:16])}"
             f"</code></td>" if r.get("sha256") else "<td>—</td>"),
            f'<td><a href="{html.escape(r.get("source_page",""))}" target="_blank" '
            f'rel="noopener">source</a></td>',
        ])
    out.append(table(["Feed", "Official source", "Gate", "Retrieved (UTC)",
                      "Age", "Limit", "SHA-256", "Link"], rows,
                     "Provenance & freshness manifest — the rebuild gate "
                     "blocks publishing unless every required feed passes"))
    # NBA results feed
    res = load(ROOT / "data" / "nba" / "results.json")
    rows = []
    for g in (res or {}).get("verified_finals", []):
        rows.append([
            f"<td>{esc(g.get('date'))}</td>",
            f"<td>{esc(g.get('visitor'))} @ {esc(g.get('home'))}</td>",
            f"<td>{esc(g.get('visitor_score'))} - {esc(g.get('home_score'))}</td>",
            f"<td>{esc(json.dumps(g.get('quarters')))}</td>",
            f"{badge(bool(g.get('verified')),'VERIFIED')}",
            f'<td><a href="{html.escape(g.get("source_schedule",""))}" '
            f'target="_blank" rel="noopener">schedule</a> · '
            f'<a href="{html.escape(g.get("source_boxscore",""))}" '
            f'target="_blank" rel="noopener">boxscore</a></td>',
        ])
    unver = (res or {}).get("unverified_finals", [])
    if unver:
        for g in unver:
            rows.append([
                f"<td>{esc(g.get('date'))}</td>",
                f"<td>{esc(g.get('visitor'))} @ {esc(g.get('home'))}</td>",
                f"<td>{esc(g.get('visitor_score'))} - {esc(g.get('home_score'))}</td>",
                f"<td>—</td>", f"{badge(False,'UNVERIFIED — NOT SETTLED')}",
                f'<td><a href="{html.escape(g.get("source_schedule",""))}" '
                f'target="_blank" rel="noopener">schedule</a></td>',
            ])
    out.append(table(["Date", "Matchup", "Final", "Quarters", "Verified",
                      "Sources"], rows,
                     "Official per-game results — settle only after schedule "
                     "AND boxscore agree on the final score"))
    # standings
    st = load(ROOT / "data" / "nba" / "standings.json")
    rows = []
    for r in (st or {}).get("rows", []):
        rows.append([
            f"<td>{esc(r.get('team'))}</td>", f"<td>{esc(r.get('w'))}</td>",
            f"<td>{esc(r.get('l'))}</td>", f"<td>{esc(r.get('pct'))}</td>",
            f"<td>{esc(r.get('conf'))}</td>", f"<td>{esc(r.get('home_record'))}</td>",
            '<td><a href="https://www.nba.com/standings" target="_blank" '
            'rel="noopener">nba.com/standings</a></td>',
        ])
    out.append(table(["Team", "W", "L", "Pct", "Conf", "Home", "Source"],
                     rows, "Official NBA standings"))
    # injuries
    inj = load(ROOT / "data" / "nba" / "injuries.json")
    rows = []
    for r in (inj or {}).get("rows", []):
        rows.append([
            f"<td>{esc(r.get('player'))}</td>", f"<td>{esc(r.get('team'))}</td>",
            f"<td>{esc(r.get('status'))}</td>", f"<td>{esc(r.get('reason'))}</td>",
            f"<td>{esc(r.get('report_date'))}</td>",
            '<td><a href="https://official.nba.com/nba-injury-report-2026-27-season/" '
            'target="_blank" rel="noopener">official.nba.com injury report</a></td>',
        ])
    pdf = (inj or {}).get("pdf") or {}
    banner = ""
    if inj:
        banner = (f'<p class="banner">Injury report revision: '
                  f'<b>{esc(inj.get("report_date"))}</b> · retrieved: '
                  f'<b>{esc(inj.get("retrieved_at"))}</b>'
                  + (f' · PDF archived: <b>{esc(pdf.get("stored_at"))}</b> · '
                     f'diff: {esc(json.dumps(pdf.get("diff", {}).get("changes", [])))}'
                     if pdf.get("diff") is not None else "")
                  + "</p>")
    out.append(banner + table(
        ["Player", "Team", "Status", "Reason", "Report date", "Source"],
        rows, "Official NBA injury report (PDF archived with timestamp; "
              "consecutive reports diffed for status changes)"))
    # arena coordinates (blank + flagged by policy)
    from zencoryx.nba.arena_coords import arena_table
    rows = []
    for r in arena_table():
        rows.append([
            f"<td>{esc(r['team'])}</td>", f"<td>{esc(r['arena'])}</td>",
            f"<td>{esc(r['lat'])}</td>", f"<td>{esc(r['lon'])}</td>",
            f"<td>{UNVERIFIED}</td>",
            f'<td><a href="{html.escape(r["source"])}" target="_blank" '
            f'rel="noopener">arena guide</a></td>',
        ])
    out.append(table(["Team", "Arena", "Lat", "Lon", "Status", "Source"],
                     rows, "Arena coordinate table — coordinates BLANK until "
                           "confirmed from an official source; travel-distance "
                           "feature stays disabled meanwhile"))
    # sources registry
    srcs = load(ROOT / "data" / "provenance" / "sources.json", {})
    rows = []
    for k, v in sorted(srcs.items()):
        rows.append([
            f"<td>{esc(k)}</td>", f"<td>{esc(v.get('name'))}</td>",
            f"<td>{esc(v.get('operator'))}</td>",
            f'<td><a href="{html.escape(v.get("page",""))}" target="_blank" '
            f'rel="noopener">{esc(v.get("page",""))}</a></td>',
        ])
    out.append(table(["Key", "Feed", "Operator", "Official page"], rows,
                     "Source registry — every table row in this site links "
                     "to one of these official sources"))
    return "".join(out)


# --------------------------------------------------------------- flagged
def build_flagged() -> str:
    items = []
    man = load(ROOT / "data" / "provenance" / "latest_manifest.json", {})
    for f in man.get("failures", []):
        items.append({
            "severity": "high",
            "title": f"Feed unreachable: {f['feed']}",
            "detail": f["reason"],
            "source": f.get("source", ""),
            "action": ("Run the collector in an environment with access to "
                       "the official domain, or review manually."),
        })
    # static known irregularities
    items += [
        {"severity": "high",
         "title": "Exposed Kalshi demo credential — rotation unverified",
         "detail": "The private key pasted in chat was also committed in earlier public Git history; prior session records report authenticated demo use. The current working tree no longer contains the private-key value, but Git history remains exposed. The current GitHub integration returns HTTP 403 when listing Actions secrets, so replacement-secret availability is unknown. No live order was attempted in this remediation session.",
         "source": "https://docs.kalshi.com/getting_started/api_keys",
         "action": "Revoke/rotate the exposed key in Kalshi Demo. Configure only the replacement key ID and private key as GitHub Actions Secrets; never restore credentials to a repository file."},
        {"severity": "high",
         "title": "Kalshi fee rate not verified this session",
         "detail": "fee_rate=0.07*p*(1-p) per contract is a declared constant; "
                   "sandbox cannot reach kalshi.com to confirm the current "
                   "schedule. Fees are included in all PnL but the rate is "
                   "unverified.",
         "source": "https://kalshi.com/fees",
         "action": "Verify the fee formula against the official page before "
                   "any live sizing."},
        {"severity": "high",
         "title": "Arena coordinates blank",
         "detail": "Lat/lon for all 30 arenas are left blank (never inferred). "
                   "Travel-distance feature is therefore disabled and "
                   "travel_km is null everywhere.",
         "source": "https://www.nba.com/arena-guide",
         "action": "Fill coordinates from a sourced table and re-run; each "
                   "row must cite its source before values are shown."},
        {"severity": "medium",
         "title": "All dashboard market values are SIMULATED in this build",
         "detail": "The build sandbox cannot reach external-api.demo.kalshi.co, "
                   "so live.json was generated by the labeled simulated feed. "
                   "Every panel carries a SIMULATED badge until a scheduled "
                   "run with network access replaces it.",
         "source": "https://trading-api.readme.io/reference/getmarkets",
         "action": "The scheduled workflow re-runs the collector with network "
                   "access; verify badges flip to LIVE after it succeeds."},
        {"severity": "medium",
         "title": "News links for sharp price jumps cannot be auto-verified",
         "detail": "Cause URLs for >=$0.10 moves are left null with "
                   "UNVERIFIED status. Causal attribution requires manual "
                   "review; the site never invents a cause.",
         "source": "https://www.nba.com/news",
         "action": "Review each sharp move against the NBA news timeline and "
                   "fill cause_url manually or via a verified RSS pipeline."},
        {"severity": "medium",
         "title": "stats.nba.com JSON endpoints may reject datacenter IPs",
         "detail": "Official stats endpoints sometimes return 403 for "
                   "non-browser clients. The collector records the failure "
                   "with the source link instead of substituting data.",
         "source": "https://www.nba.com/stats/teams/advanced",
         "action": "If the scheduled run shows repeated 403s, review from a "
                   "browser and consider official static JSON mirrors "
                   "(cdn.nba.com)."},
        {"severity": "low",
         "title": "margin_scale (11.5) and TOTAL_SCALE_PRIOR (12.5) are "
                  "declared priors",
         "detail": "The possession estimator's logistic scales are prior "
                   "constants, not yet calibrated out-of-sample on official "
                   "NBA results.",
         "source": "https://www.nba.com/games",
         "action": "Calibrate both scales on verified finals and record the "
                   "measured values with provenance."},
        {"severity": "low",
         "title": "REPLACEMENT_EFFICIENCY = 0.85 is a declared prior",
         "detail": "Minutes-redistribution attenuation for replacement "
                   "players is a prior constant pending calibration from "
                   "official game logs.",
         "source": "https://www.nba.com/stats/player/gamelog",
         "action": "Calibrate from player game logs of players who returned "
                   "from absence."},
    ]
    # player game logs status
    gl = load(ROOT / "data" / "nba" / "player_gamelogs.json")
    if not gl:
        items.append({"severity": "medium",
                      "title": "Player game logs not retrieved",
                      "detail": "No game logs (minutes/points/rebounds/assists"
                                " + opponent) available for injury-report "
                                "players in this build.",
                      "source": "https://www.nba.com/stats/player/gamelog",
                      "action": "Run the collector where stats.nba.com is "
                                "reachable."})
    rows = []
    for it in items:
        src = (f'<a href="{html.escape(it["source"])}" target="_blank" '
               f'rel="noopener">official source</a>' if it["source"]
               else NO_SOURCE)
        rows.append([
            f'<td><span class="badge badge-{ "bad" if it["severity"]=="high" else "warn" }">'
            f'{html.escape(it["severity"].upper())}</span></td>',
            f"<td><b>{html.escape(it['title'])}</b></td>",
            f"<td class='small'>{html.escape(it['detail'])}</td>",
            f"<td class='small'>{html.escape(it['action'])}</td>",
            f"<td>{src}</td>",
        ])
    return table(["Severity", "Irregularity", "Detail", "Recommended action",
                  "Source"], rows,
                 "Flagged for Review — nothing here blocks the site; every "
                 "item has an official source link for manual review")


# ---------------------------------------------------------- suggestions
def build_suggestions() -> str:
    sugs = [
        ("Live feel", "Add a WebSocket connection to "
         "wss://external-api-ws.demo.kalshi.co/trade-api/ws/v2 for tick-level "
         "updates instead of 30-second polling; keep polling as fallback.",
         "https://external-api-ws.demo.kalshi.co/trade-api/ws/v2"),
        ("Decision speed", "One-tap 'model vs market' gauge per market: a "
         "single bar showing disagreement, edge and liquidity at touch so a "
         "trader can decide in seconds.",
         "https://trading-api.readme.io/reference/getmarketorderbook"),
        ("Sharp moves", "Wire a verified NBA news RSS feed and attach the "
         "closest headline to each >=$0.10 move with a 10-minute window; show "
         "headline links only after the source is verified.",
         "https://www.nba.com/news"),
        ("Topic grouping", "Group every market under its topic header "
         "(e.g. NBA/GSW@BKN) with moneyline, spread, total and props as "
         "tabs inside the topic — already implemented; extend to playoff "
         "series topics.",
         "https://pro.kalshi.com/canvas"),
        ("Chart simplicity", "Default the price chart to a 1-hour/1-minute "
         "view with a single 'sharp moves' marker; put advanced windows "
         "(seconds/hours) behind the selector to reduce clutter.",
         "https://pro.kalshi.com/canvas"),
        ("Confidence", "Show the two estimator probabilities side by side "
         "under the disagreement number — traders should see WHY confidence "
         "is low.",
         "https://www.nba.com/stats/teams/advanced"),
        ("Portfolio", "Add an open-position mark-to-market row using the "
         "current orderbook mid so PnL moves live, not only at settlement.",
         "https://trading-api.readme.io/reference/getportfolio"),
        ("Validation", "Require every strategy page to show its prereg hash "
         "and gate table in the same viewport as the PnL chart — no scroll "
         "between claim and evidence.",
         "https://kalshi.com/leaderboard"),
        ("Leaderboard", "Mirror Kalshi's official leaderboard for the demo "
         "account weekly and store the snapshot with provenance so strategy "
         "rewards can be tracked over time.",
         "https://kalshi.com/leaderboard"),
        ("Settlement", "Show the settlement stamp per pick (from the ledger) "
         "next to the official final score so review takes one glance.",
         "https://kalshi.com/markets/settlement"),
    ]
    rows = [[f"<td>{html.escape(c)}</td>", f"<td class='small'>{html.escape(t)}</td>",
             f'<td><a href="{html.escape(u)}" target="_blank" rel="noopener">'
             f'official link</a></td>'] for c, t, u in sugs]
    return table(["Area", "Suggestion", "Reference"], rows,
                 "Suggestions for review — anyone can pick these up; log "
                 "adoption in COORDINATION.md")


# ------------------------------------------------------------ questions
def build_questions() -> str:
    qs = [
        ("Data", "Which official source wins when schedule and boxscore "
         "disagree on a final score?",
         "Neither is auto-trusted: the game is held as UNVERIFIED and not "
         "settled until both agree (implemented). Needs a human ruling if "
         "they stay in conflict.",
         "https://www.nba.com/games"),
        ("Data", "Are stats.nba.com endpoints reliable from GitHub Actions "
         "IPs?",
         "Unknown until a scheduled run completes — first run will answer; "
         "failures are recorded, not hidden.",
         "https://www.nba.com/stats/teams/traditional"),
        ("Fees", "What is the exact current Kalshi fee formula for demo "
         "trades?",
         "Not confirmed this session (network-restricted). PnL uses "
         "0.07*p*(1-p)/contract and is flagged until verified.",
         "https://kalshi.com/fees"),
        ("Strategy", "What sample size is required before a strategy may be "
         "published as 'profitable'?",
         "Gates require >=20 settled trades AND a bootstrap 90% CI of mean "
         "PnL strictly above zero. Review whether 20 is enough for your "
         "risk tolerance (raise min_n in gates.py).",
         "https://kalshi.com/leaderboard"),
        ("Strategy", "How is parlay correlation handled when joint history "
         "is thin?",
         "Rho is measured (phi) from resolved pairs; below 30 joint "
         "outcomes NO parlay is priced or traded. Confirm 30 is acceptable.",
         "https://trading-api.readme.io/reference/getmarkets"),
        ("Risk", "What is the max bankroll share per strategy?",
         "Not yet gated — currently flat size of 10 contracts per signal. "
         "A portfolio-level correlation/cap gate is open work.",
         "https://kalshi.com/fees"),
        ("Ops", "Who reviews the Flagged for Review page and how often?",
         "Unowned. Needs a cadence (e.g., weekly) and an owner recorded in "
         "COORDINATION.md.",
         ""),
        ("Live", "Should live trading (vs paper) ever be enabled in this "
         "repo?",
         "Out of scope for this build: only the demo/paper path exists. Any "
         "live decision needs explicit human approval — never automated.",
         "https://trading-api.readme.io/reference/postorders"),
        ("News", "Which news sources are trusted for sharp-move causal "
         "attribution?",
         "None wired yet; cause links stay UNVERIFIED. Needs a whitelist "
         "decision (e.g., NBA official news only).",
         "https://www.nba.com/news"),
        ("Model", "Should home-court advantage be re-measured per season?",
         "Currently pinned to the measured home-win rate of available "
         "verified finals (rolling). Confirm per-season vs rolling window.",
         "https://www.nba.com/standings"),
    ]
    rows = [[f"<td>{html.escape(a)}</td>", f"<td>{html.escape(q)}</td>",
             f"<td class='small'>{html.escape(ans)}</td>",
             (f'<td><a href="{html.escape(u)}" target="_blank" '
              f'rel="noopener">source</a></td>' if u else
              f"<td>{NO_SOURCE}</td>")] for a, q, ans, u in qs]
    return table(["Area", "Question", "Current answer / gap", "Source"], rows,
                 "Open questions — decisions that cannot reasonably be made "
                 "until these are answered")


def build_exec() -> str:
    bt = load(ROOT / "data" / "runs" / "backtests" / "latest.json", {})
    rep = load(ROOT / "data" / "runs" / "report.json", {})
    perf = rep.get("performance", {})
    passed = [s for s, r in (bt.get("strategies") or {}).items()
              if r.get("passed")]
    refused = [s for s, r in (bt.get("strategies") or {}).items()
               if not r.get("passed")]
    man = load(ROOT / "data" / "provenance" / "latest_manifest.json", {})
    gate_ok = man.get("passed")
    return f"""
<div class="kpis">
  <div class="kpi"><div class="kpi-v">{badge(bool(passed), f"{len(passed)} PASS")}</div>
    <div class="kpi-k">strategies through all gates</div></div>
  <div class="kpi"><div class="kpi-v">{badge(bool(refused), f"{len(refused)} REFUSED")}</div>
    <div class="kpi-k">strategies held back by gates</div></div>
  <div class="kpi"><div class="kpi-v">{esc(perf.get('n_settled'))}</div>
    <div class="kpi-k">settled paper trades</div></div>
  <div class="kpi"><div class="kpi-v">{esc(perf.get('realized_pnl'))}</div>
    <div class="kpi-k">realized PnL ($, simulated fills)</div></div>
  <div class="kpi"><div class="kpi-v">{badge(bool(gate_ok), "GATES " + ("OPEN" if gate_ok else "CLOSED"))}</div>
    <div class="kpi-k">official-data rebuild gate</div></div>
</div>
<h2>What this system does</h2>
<ol class="exec">
<li><b>Two independent estimators</b> (Elo with home-court pinned to the
measured home-win rate; possessions &times; points-per-possession) produce a
game line. The <b>disagreement between them is the headline confidence
signal</b>; the OOS-log-loss-weighted blend is published underneath.</li>
<li><b>Pre-registration</b>: every strategy freezes signal, thresholds,
universe and settlement rule (SHA-256) before its first bet; the ledger
publishes each pick's hash before tip and verifies after settlement.</li>
<li><b>Validation gates</b> (sample size, bootstrap profitability,
drawdown, subperiod consistency, parameter sensitivity, luck z-band,
prereg integrity, fees) must ALL pass before a strategy publishes; a
vigorous critique is stored alongside every result.</li>
<li><b>End-to-end paper trading</b>: signals &rarr; fills (Kalshi demo API
when reachable, labeled simulated otherwise) &rarr; settlement from official
outcomes &rarr; categorized performance with a luck z-score.</li>
<li><b>Official-data pipeline</b> for schedule, standings, three team-stat
pages, injuries (PDF archived + diffed), game logs and per-game results
with quarter scores — each row source-linked, each feed freshness-gated.</li>
</ol>
<h2>Headline numbers (this build)</h2>
<ul>
<li>Strategies passing every gate: <b>{esc(", ".join(passed) or "none")}</b></li>
<li>Strategies refused: <b>{esc(", ".join(refused) or "none")}</b></li>
<li>Official feeds passing the rebuild gate: <b>{badge(bool(gate_ok))}</b>
 (network-restricted build; see Flagged for Review)</li>
</ul>
<p class="banner">All PnL on this build comes from a clearly labeled
SIMULATED feed and validates the machinery, not real-market edge.</p>"""


# ------------------------------------------------------------ dashboard
def build_live_json() -> dict:
    from zencoryx.kalshi.client import KalshiClient, KalshiOffline
    from zencoryx.kalshi.sim_feed import SimFeed
    try:
        c = KalshiClient()
        markets = c.get_markets(status="active", limit=60)["markets"]
        simulated = False
        feed = c
    except KalshiOffline:
        feed = SimFeed()
        markets = feed.get_markets(status="active", limit=60)["markets"]
        simulated = True
    topics: dict[str, list] = {}
    for m in markets:
        topics.setdefault(m.get("topic", "other"), []).append(
            {k: m.get(k) for k in ("ticker", "title", "yes_bid", "yes_ask",
                                   "last_price", "volume", "open_interest",
                                   "kind", "event_ticker", "status")})
    # candlesticks + book for the densest market
    top = sorted(markets, key=lambda m: -m.get("volume", 0))
    detail = {}
    for m in top[:6]:
        t = m["ticker"]
        try:
            cs = feed.get_candlesticks(t, int(dt.datetime.now(dt.timezone.utc).timestamp())
                                       - 6 * 3600,
                                       int(dt.datetime.now(dt.timezone.utc).timestamp()),
                                       "1m")
            book = feed.get_orderbook(t)
        except Exception:  # noqa: BLE001
            continue
        detail[t] = {"candles": cs.get("candles", []),
                     "book": {"bids": book.get("yes_bids", []),
                              "asks": book.get("yes_asks", [])},
                     "title": m.get("title"),
                     "topic": m.get("topic", "")}
    sharp = feed.sharp_moves(10) if hasattr(feed, "sharp_moves") else []
    # trending (Canvas-style): events by volume
    evs = feed.get_events(limit=40).get("events", []) if hasattr(feed, "get_events") else []
    trending = sorted(
        [{"event_ticker": e.get("event_ticker"), "title": e.get("title"),
          "status": e.get("status"),
          "n_markets": len([m for m in markets
                            if m.get("event_ticker") == e.get("event_ticker")])}
         for e in evs],
        key=lambda x: x["event_ticker"] or "")[:12]
    return {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "simulated": simulated,
        "source": ("SIMULATED FEED — not real market data" if simulated
                   else "Kalshi demo API"),
        "source_docs": "https://trading-api.readme.io/reference/getmarkets",
        "canvas": "https://pro.kalshi.com/canvas",
        "topics": topics,
        "detail": detail,
        "sharp_moves": sharp,
        "trending": trending,
        "news_reference": "https://www.nba.com/news",
    }


def build_coord() -> str:
    md = ROOT / "COORDINATION.md"
    if not md.exists():
        return "COORDINATION.md not found in repo root."
    return html.escape(md.read_text())


def main() -> int:
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    (DIST / "data").mkdir()
    (DIST / "assets").mkdir()

    builders = {
        "PICKS": build_picks, "STRATEGIES": build_strategies,
        "PERFORMANCE": build_performance, "DATA": build_data,
        "FLAGGED": build_flagged, "SUGGESTIONS": build_suggestions,
        "QUESTIONS": build_questions, "EXEC": build_exec,
        "COORD": build_coord,
    }
    rendered = {k: fn() for k, fn in builders.items()}
    # build every page, substituting markers
    for page in sorted(PAGES.glob("*.html")):
        text = page.read_text()
        for key, val in rendered.items():
            text = text.replace(f"<!--BUILD:{key}-->", val)
        # leftover markers are a build error
        if "<!--BUILD:" in text:
            left = text[text.index("<!--BUILD:"):]
            raise SystemExit(f"unresolved marker in {page.name}: "
                             f"{left[:60]}")
        (DIST / page.name).write_text(text)

    # live.json for the dashboard
    live = build_live_json()
    (DIST / "data" / "live.json").write_text(json.dumps(live, indent=1))
    # also keep a copy under data/dashboard for review
    dash = ROOT / "data" / "dashboard"
    dash.mkdir(parents=True, exist_ok=True)
    (dash / "live.json").write_text(json.dumps(live, indent=1))

    for a in ASSETS.glob("*"):
        shutil.copy(a, DIST / "assets" / a.name)
    # copy any root-level page (index is in pages/)
    n = len(list(DIST.glob("*.html")))
    print(f"built {n} pages -> zencoryx/ (live.json simulated={live['simulated']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
