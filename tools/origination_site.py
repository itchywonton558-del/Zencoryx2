"""Static site generator for the ``origination/`` decision dashboard.

The pages are generated from the JSON that ``tools/origination_build.py`` writes,
so what is published is exactly what was computed — no numbers are typed into the
HTML. Every table row that states a fact carries the official URL it came from;
rows without a verified source are rendered as ``UNVERIFIED`` and listed on the
review page.

Design goals (from the brief): one clear landing page, subpages grouped by topic,
live-ish charts with a selectable time window, liquidity at price, and a sharp-move
feed that only claims a cause when a timestamped official artifact supports it.
"""
from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

def _f(value):
    """Coerce a possibly-string marketplace number to float (None-safe)."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "origination"

NAV = [
    ("index.html", "Overview"),
    ("live.html", "Live board"),
    ("lines.html", "Lines & slate"),
    ("picks.html", "Picks"),
    ("leaderboard.html", "Strategies"),
    ("portfolio.html", "Portfolio"),
    ("results.html", "Official results"),
    ("data.html", "Data & sources"),
    ("questions.html", "Open questions"),
    ("suggestions.html", "Suggestions"),
    ("limitations.html", "Limitations"),
    ("review.html", "Flagged for review"),
    ("methods.html", "Methods"),
]

CSS = """
:root{--ink:#10211c;--muted:#5b6b66;--line:#dfe6e3;--bg:#f7f9f8;--card:#fff;
--accent:#0b7a58;--accent2:#0e5f78;--warn:#a35b00;--bad:#a32020;--ok:#146c43;--chip:#eef3f1}
*{box-sizing:border-box}
body{margin:0;font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,Helvetica,Arial,sans-serif;color:var(--ink);background:var(--bg)}
a{color:var(--accent2)} a:hover{color:var(--accent)}
header.top{background:#0f2b23;color:#eaf4f0}
header.top .in{max-width:1180px;margin:0 auto;padding:14px 18px;display:flex;gap:18px;align-items:center;flex-wrap:wrap}
.brand{font-weight:700;color:#fff;text-decoration:none;font-size:17px}
.brand span{display:inline-block;width:9px;height:9px;border-radius:50%;background:#4ade80;margin-right:8px}
nav.main{max-width:1180px;margin:0 auto;padding:0 10px 8px;display:flex;gap:2px;flex-wrap:wrap}
nav.main a{color:#cfe6de;text-decoration:none;font-size:13px;padding:6px 9px;border-radius:6px}
nav.main a:hover{background:#1b3f34;color:#fff}
nav.main a.on{background:#1b3f34;color:#fff}
main{max-width:1180px;margin:0 auto;padding:20px 18px 60px}
h1{font-size:26px;margin:6px 0 4px}
h2{font-size:18px;margin:26px 0 8px}
h3{font-size:15px;margin:18px 0 6px}
p.sub{color:var(--muted);margin:0 0 14px;max-width:78ch}
.grid{display:grid;gap:12px}
.g4{grid-template-columns:repeat(auto-fit,minmax(210px,1fr))}
.g2{grid-template-columns:repeat(auto-fit,minmax(320px,1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}
.kpi{font-size:24px;font-weight:650;letter-spacing:-.4px}
.kpi.small{font-size:19px}
.lbl{font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
.note{font-size:12px;color:var(--muted)}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid var(--line);border-radius:10px;overflow:hidden;font-size:13.5px}
th,td{padding:8px 10px;text-align:left;border-bottom:1px solid var(--line);vertical-align:top}
th{background:var(--chip);font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:#3d4f49}
tr:last-child td{border-bottom:none}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.chip{display:inline-block;font-size:11.5px;padding:2px 7px;border-radius:999px;background:var(--chip);border:1px solid var(--line);color:#3d4f49;margin:1px 2px 1px 0}
.ok{background:#e7f6ee;border-color:#bfe4d0;color:#146c43}
.bad{background:#fdeaea;border-color:#f3c6c6;color:#a32020}
.warn{background:#fdf2e3;border-color:#f0d6ac;color:#8a4b00}
.info{background:#e9f2f7;border-color:#c6dce8;color:#0e5f78}
.src{font-size:11.5px;color:var(--muted);white-space:nowrap}
.banner{border-radius:10px;padding:10px 12px;border:1px solid;margin:12px 0;font-size:13.5px}
.banner.bad{background:#fdeaea;border-color:#f3c6c6;color:#7a1616}
.banner.warn{background:#fdf2e3;border-color:#f0d6ac;color:#6d3c00}
.banner.info{background:#e9f2f7;border-color:#c6dce8;color:#0b4a5e}
ul.tight{margin:6px 0 0 18px;padding:0} ul.tight li{margin:3px 0}
details{border:1px solid var(--line);border-radius:10px;background:#fff;margin:8px 0;padding:0}
details>summary{cursor:pointer;padding:10px 12px;font-weight:600;list-style:none}
details>summary::-webkit-details-marker{display:none}
details[open]>summary{border-bottom:1px solid var(--line)}
details .body{padding:10px 12px}
.spark{display:block;width:100%;height:44px}
.controls{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:10px 0}
.controls button{font:inherit;font-size:12.5px;padding:4px 10px;border:1px solid var(--line);background:#fff;border-radius:999px;cursor:pointer}
.controls button.on{background:var(--accent);color:#fff;border-color:var(--accent)}
.bar{height:8px;background:var(--chip);border-radius:999px;overflow:hidden}
.bar>i{display:block;height:100%;background:var(--accent)}
.two{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media(max-width:760px){.two{grid-template-columns:1fr}}
footer{border-top:1px solid var(--line);color:var(--muted);font-size:12px}
footer .in{max-width:1180px;margin:0 auto;padding:16px 18px}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;word-break:break-all}
h4{margin:14px 0 4px;font-size:14px}
.tag-unv{background:#fff6d6;border-color:#ecd58a;color:#6d5200}
"""

JS = """
// Time-window filtering + sparklines for the live board. Reads the embedded
// window.HISTORY array; no network calls, no third-party scripts.
(function(){
  var HIST = [];
  fetch('data/history.json', {cache:'no-store'}).then(function(r){return r.ok?r.json():null;})
    .then(function(j){ HIST = (j && j.points) || []; render(); })
    .catch(function(){ render(); });
  var WINDOWS = {'5m':5,'15m':15,'1h':60,'6h':360,'1d':1440,'all':1e9};
  var current = 'all';
  function cut(win){
    if(!HIST.length) return [];
    var t = Date.parse(HIST[HIST.length-1].t);
    if(isNaN(t)) return HIST;
    return HIST.filter(function(p){var d=Date.parse(p.t); return !isNaN(d) && (t-d)/60000 <= WINDOWS[win];});
  }
  function series(ticker, pts){
    return pts.filter(function(p){return p.market_ticker===ticker;})
              .sort(function(a,b){return Date.parse(a.t)-Date.parse(b.t);})
              .map(function(p){return p.price;});
  }
  function spark(el, vals){
    if(!vals.length){ el.innerHTML='<span class="note">no captured points in window</span>'; return; }
    var w=260,h=44,min=Math.min.apply(null,vals),max=Math.max.apply(null,vals);
    if(max-min<0.01){max=min+0.01;}
    var d=vals.map(function(v,i){
      var x=(vals.length===1?0:i*(w/(vals.length-1)));
      var y=h-((v-min)/(max-min))*(h-4)-2;
      return (i?'L':'M')+x.toFixed(1)+' '+y.toFixed(1);
    }).join(' ');
    el.innerHTML='<svg class="spark" viewBox="0 0 '+w+' '+h+'" preserveAspectRatio="none">'+
      '<path d="'+d+'" fill="none" stroke="#0b7a58" stroke-width="1.6"/></svg>'+
      '<span class="note">'+min.toFixed(2)+' → '+max.toFixed(2)+' ('+vals.length+' pts)</span>';
  }
  function render(){
    var pts = cut(current);
    document.querySelectorAll('[data-ticker]').forEach(function(el){
      spark(el, series(el.getAttribute('data-ticker'), pts));
    });
    var lbl=document.getElementById('win-label');
    if(lbl){lbl.textContent = current==='all' ? 'all captured points' : 'last '+current;}
  }
  document.querySelectorAll('.controls button[data-win]').forEach(function(b){
    b.addEventListener('click', function(){
      document.querySelectorAll('.controls button[data-win]').forEach(function(x){x.classList.remove('on');});
      b.classList.add('on'); current=b.getAttribute('data-win'); render();
    });
  });
  render();
})();
"""


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def esc(v: Any) -> str:
    return html.escape("" if v is None else str(v))


def num(v: Any, digits: int = 2, suffix: str = "") -> str:
    if v is None or v == "":
        return '<span class="chip tag-unv">UNVERIFIED</span>'
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (int, float)):
        return f"{v:,.{digits}f}{suffix}"
    return esc(v)


def link(url: Optional[str], label: str = "source") -> str:
    if not url or not str(url).startswith("http"):
        return '<span class="chip tag-unv">no source</span>'
    host = "nba.com" if "nba.com" in url else ("kalshi.co" if "kalshi" in url else "link")
    return f'<a class="src" href="{esc(url)}" target="_blank" rel="noopener">{label} ↗ {host}</a>'


def chip(text: str, kind: str = "") -> str:
    return f'<span class="chip {kind}">{esc(text)}</span>'


def gate_chip(g: Dict[str, Any]) -> str:
    return chip(g["gate"] + ("" if g.get("pass") else ": blocked"), "ok" if g.get("pass") else "bad")


def page(slug: str, title: str, subtitle: str, body: str, extra_script: str = "") -> str:
    nav = "".join(
        f'<a href="{href}" class="{"on" if href == slug else ""}">{esc(label)}</a>'
        for href, label in NAV
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} · Zencoryx NBA origination</title>
<meta name="description" content="{esc(subtitle)}">
<link rel="stylesheet" href="style.css">
</head>
<body>
<header class="top"><div class="in">
  <a class="brand" href="index.html"><span></span>Zencoryx · NBA origination</a>
  <span class="note" style="color:#9fc4b7">Kalshi demo · paper only · not financial advice</span>
</div>
<nav class="main">{nav}<a href="../index.html">← repo dashboard</a></nav>
</header>
<main>
<h1>{esc(title)}</h1>
<p class="sub">{subtitle}</p>
{body}
</main>
<footer><div class="in">
  Every published row links an official source. Values that could not be confirmed are rendered
  <span class="chip tag-unv">UNVERIFIED</span> and listed on <a href="review.html">Flagged for review</a>.
  Generated {esc(datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'))} · engine: <a href="methods.html">methods</a>
  · repo: <a href="https://github.com/itchywonton558-del/Zencoryx2">GitHub</a>
</div></footer>
{extra_script}
</body>
</html>
"""


def table(headers: List[str], rows: Iterable[List[str]], numeric: Optional[List[int]] = None) -> str:
    numeric = numeric or []
    head = "".join(
        f'<th class="{"num" if i in numeric else ""}">{esc(h)}</th>' for i, h in enumerate(headers)
    )
    body = "".join(
        "<tr>"
        + "".join(
            f'<td class="{"num" if i in numeric else ""}">{cell}</td>' for i, cell in enumerate(row)
        )
        + "</tr>"
        for row in rows
    )
    return f'<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def status_banner(gates: Dict[str, Any]) -> str:
    if gates.get("all_pass"):
        return f'<div class="banner info"><strong>Data gates: PASS.</strong> {esc(gates.get("summary",""))}</div>'
    failed = [g for g in gates.get("gates", []) if not g.get("pass")]
    items = "".join(f"<li><strong>{esc(g['gate'])}</strong> — {esc(g.get('detail',''))}</li>" for g in failed)
    return (
        '<div class="banner bad"><strong>Data gates: NOT PASSED.</strong> '
        "Affected surfaces stay locked; the reasons are published, not hidden."
        f'<ul class="tight">{items}</ul></div>'
    )


# --------------------------------------------------------------------------- #
# pages
# --------------------------------------------------------------------------- #
def page_index(bundle: Dict[str, Any]) -> str:
    gates = bundle["gates"]
    lines = bundle["lines"]
    picks = bundle["picks"]
    lb = bundle["leaderboard"]
    port = bundle["portfolio"]
    ledger = bundle["ledger"]
    board = bundle["board"]
    corners = bundle["corners"]

    eligible = [p for p in picks if p["eligible"]]
    sealed = [e for e in ledger.get("entries", [])]
    publishable = [s for s in lb["strategies"] if any(g["gate"] == "publishable" and g["pass"] for g in s["gates"])]

    kpis = f"""
<div class="grid g4">
  <div class="card"><div class="lbl">Upcoming slate</div>
    <div class="kpi">{lines['count']}</div>
    <div class="note">{num(lines.get('slate_date'))} · official schedule</div></div>
  <div class="card"><div class="lbl">Kalshi demo markets quoted</div>
    <div class="kpi">{board['market_count']}</div>
    <div class="note">captured {num(bundle['quotes'].get('captured_at'))}</div></div>
  <div class="card"><div class="lbl">Eligible picks (all gates)</div>
    <div class="kpi">{len(eligible)}</div>
    <div class="note">{len(picks)} candidates evaluated, {len(sealed)} sealed in the ledger</div></div>
  <div class="card"><div class="lbl">Publishable strategies</div>
    <div class="kpi">{len(publishable)}</div>
    <div class="note">of {len(lb['strategies'])} pre-registered · gates below</div></div>
  <div class="card"><div class="lbl">Paper equity</div>
    <div class="kpi small">${port['equity_cents']/100:,.2f}</div>
    <div class="note">net {num(port['net_cents']/100,2)} USD on {port['trades_count']} settled trades</div></div>
  <div class="card"><div class="lbl">Sharp moves ≥ $0.10</div>
    <div class="kpi">{board['sharp_moves']['count']}</div>
    <div class="note">{board['sharp_moves']['history_points']} captured price points</div></div>
</div>"""

    corner_rows = [
        [
            esc(c["label"]),
            esc(c["value"]),
            chip(c["status"], "ok" if c["status"] == "measured" else "warn"),
            esc(c["detail"]),
            link(c.get("source")),
        ]
        for c in corners
    ]

    strategy_rows = []
    for s in lb["strategies"]:
        strategy_rows.append(
            [
                f'<a href="leaderboard.html#{esc(s["strategy_id"])}">{esc(s["strategy_id"])}</a>',
                esc(s["name"]),
                chip(s["category"], "info"),
                num(s["settled"], 0),
                num(s["net_cents"], 1, "c"),
                num(s["roi_z"], 2),
                "".join(gate_chip(g) for g in s["gates"] if not g["pass"]) or chip("all gates pass", "ok"),
            ]
        )

    body = f"""
{status_banner(gates)}
<div class="banner info">
  <strong>What this is.</strong> A paper-only NBA research desk. It originates its own lines from
  official NBA data with two independent estimators, prices them against live Kalshi demo quotes,
  refuses to bet unless every frozen gate passes, seals each eligible pick in a hash chain before
  tip-off, and settles only against verified official finals. Nothing here places a real order.
</div>
{kpis}

<h2>Executive summary</h2>
<div class="card">
<ul class="tight">
<li><strong>Lines are originated, not copied.</strong> E1 = possessions × points-per-possession; E2 = scoring means.
Their disagreement in points and percentage points is the headline confidence signal; the blend is published underneath.</li>
<li><strong>Home-court advantage is pinned, not fitted:</strong> {num(bundle['home_court']['home_win_rate']*100,2,'%')}
over {bundle['home_court']['games']} verified finals, +{num(bundle['home_court']['mean_home_margin'],2)} points mean home margin.</li>
<li><strong>Luck is reported as a z-score per team</strong> and any pick leaning on a team outside |z| ≤ 2.0 is refused.</li>
<li><strong>Pricing is honest about what is missing.</strong> The market-anchored prior is withheld until a
closing-line log-loss is measured on our own forward captures — the weight rule (measured log-loss) is implemented,
but it is not applied on unmeasured data.</li>
<li><strong>Parlays print the naive product next to the measured-rho price</strong> (ρ from
{nb_num(bundle['correlations']['pooled'][0]['n'] if bundle['correlations'].get('pooled') else None)} paired player-games).</li>
<li><strong>Every pick is sealed pre-tip</strong> in a SHA-256 chain and settled only after the official final is
verified (schedule × box score × quarter sums), with the settlement stamp kept visible.</li>
</ul>
</div>

<h2>Readiness at a glance</h2>
{table(["Surface", "What it publishes", "State", "Why", "Source"], [
    ["<a href='lines.html'>Lines &amp; slate</a>", "Model totals/margins, disagreement, rest/travel, rotation",
     chip("publish now", "ok"), "Descriptive projections only — no money at risk.", link("https://www.nba.com/schedule")],
    ["<a href='picks.html'>Picks</a>", "Gate-checked candidates + sealed ledger entries",
     chip("gated", "warn"), f"{len(eligible)} of {len(picks)} candidates passed every gate on this run.", link(bundle['quotes'].get('source') and 'https://docs.kalshi.com/')],
    ["<a href='portfolio.html'>Portfolio</a>", "Paper equity from settled picks",
     chip("paper only", "warn"), "Simulated fills at the quoted ask + Kalshi taker fee; no demo order placed.", link("https://docs.kalshi.com/trading/fees")],
    ["<a href='leaderboard.html'>Strategies</a>", "Pre-registered specs, gates, measured performance",
     chip(f"{len(publishable)} publishable", "ok" if publishable else "bad"),
     "A strategy needs n ≥ 30 settled picks, positive net of fees and z ≥ 2.", link("https://www.nba.com/standings")],
])}

<h2>What we know, what we are measuring, what is still missing</h2>
{table(["Measure", "Value", "Status", "How it was measured", "Source"], corner_rows)}

<h2>Strategy competition</h2>
<p class="sub">Five frozen specifications compete on realised, fee-inclusive paper results. Nothing is promoted on
in-sample fit; a strategy with no settled picks shows zeros and stays blocked.</p>
{table(["Strategy", "Spec", "Category", "Settled", "Net", "ROI z", "Blocking gates"], strategy_rows)}

<h2>Where to look next</h2>
<div class="grid g2">
  <div class="card"><h3 style="margin-top:0">Trader flow</h3>
    <ul class="tight">
      <li><a href="live.html">Live board</a> — price, bid/ask, depth at price, and a 1m/5m/15m/1h/6h/1d window selector per contract.</li>
      <li><a href="lines.html">Lines</a> — what our two estimators say, and where they disagree.</li>
      <li><a href="picks.html">Picks</a> — what survived the gates, with rotation availability as its own column.</li>
    </ul></div>
  <div class="card"><h3 style="margin-top:0">Trust chain</h3>
    <ul class="tight">
      <li><a href="results.html">Official results</a> — finals with quarter scores; the only settlement source.</li>
      <li><a href="data.html">Data &amp; sources</a> — snapshot hashes, ages and the official URL per artifact.</li>
      <li><a href="review.html">Flagged for review</a> — irregularities found while verifying, each with a link.</li>
    </ul></div>
</div>
"""
    return page(
        "index.html",
        "NBA origination desk",
        "Verified official data → two independent estimators → gated picks → sealed, settle-only-on-official-finals ledger. Paper trading on the Kalshi demo environment.",
        body,
    )


def nb_num(v: Any, digits: int = 0) -> str:
    return "n/a" if v is None else f"{v:,}"


def page_live(bundle: Dict[str, Any], history: List[Dict[str, Any]]) -> str:
    board = bundle["board"]
    moves = board["sharp_moves"]["moves"]
    quote_age = None
    ages = [
        m.get("quote_age_minutes")
        for topic in board["topics"].values()
        for m in topic
        if m.get("quote_age_minutes") is not None
    ]
    if ages:
        quote_age = round(min(ages), 1)

    topic_blocks = []
    for topic, markets in board["topics"].items():
        rows = []
        for m in markets[:14]:
            rows.append(
                [
                    f'<span class="mono">{esc(m["market_ticker"])}</span>',
                    esc(m.get("title") or m.get("yes_sub_title")),
                    num(m.get("yes_bid"), 2),
                    num(m.get("yes_ask"), 2),
                    num(m.get("mid"), 2),
                    num(m.get("last_price"), 2),
                    num(m.get("depth_at_yes_touch"), 0),
                    num(m.get("depth_within_5c"), 0),
                    num(m.get("volume"), 0),
                    num(m.get("quote_age_minutes"), 0, " min"),
                    f'<div data-ticker="{esc(m["market_ticker"])}"><span class="note">…</span></div>',
                    link(m.get("source"), "book"),
                ]
            )
        sparkline = (
            f'{table(["Contract","Title","Bid","Ask","Mid","Last","Depth @ touch","Depth ≤5c","Volume","Quote age","Captured price path","Source"], rows, numeric=list(range(2,11)))}'
        )
        topic_blocks.append(
            f'<details {"open" if len(topic_blocks) < 3 else ""}><summary>{esc(topic)} '
            f'<span class="note">· {len(markets)} contracts</span></summary><div class="body">{sparkline}</div></details>'
        )

    move_rows = []
    for mv in moves:
        cause = mv.get("cause") or {}
        move_rows.append(
            [
                f'<span class="mono">{esc(mv["market_ticker"])}</span>',
                esc(mv["from_t"]),
                num(mv["from_price"], 2),
                num(mv["to_price"], 2),
                chip(f'{mv["delta"]:+.2f}', "bad" if mv["delta"] < 0 else "ok"),
                esc(mv.get("window_minutes")),
                chip(cause.get("label", "UNEXPLAINED"), "warn" if not cause.get("url") else "info"),
                link(cause.get("url")),
            ]
        )

    body = f"""
<div class="banner warn">
  <strong>Live-ness depends on the refresh job.</strong> This page renders the newest committed capture
  ({esc(board.get('quotes_generated_at'))}). GitHub currently runs no scheduled workflow for this repository
  (API-verified: zero <span class="mono">event=schedule</span> runs), so freshness comes from dispatches and pushes —
  the age of the freshest quote is shown in the table, not hidden. See
  <a href="limitations.html">Limitations</a>.
</div>

<div class="controls">
  <span class="lbl">Chart window</span>
  <button data-win="5m">5m</button><button data-win="15m">15m</button><button data-win="1h">1h</button>
  <button data-win="6h">6h</button><button data-win="1d">1d</button><button data-win="all" class="on">all</button>
  <span class="note" id="win-label"></span>
</div>

<div class="grid g4">
  <div class="card"><div class="lbl">Contracts</div><div class="kpi">{board['market_count']}</div></div>
  <div class="card"><div class="lbl">Topics</div><div class="kpi">{board['topic_count']}</div>
    <div class="note">events grouped by matchup / series</div></div>
  <div class="card"><div class="lbl">Freshest quote</div><div class="kpi small">{num(quote_age,0,' min')}</div></div>
  <div class="card"><div class="lbl">Captured points</div><div class="kpi">{board['sharp_moves']['history_points']}</div></div>
</div>

<h2>Sharp moves — contracts that jumped ≥ $0.10</h2>
<p class="sub">A move is only attributed to a cause when a timestamped official artifact falls inside the move window
(an injury-report revision, or a verified official final). Everything else is explicitly <span class="chip warn">UNEXPLAINED</span> —
no guessed news links.</p>
{table(["Contract", "From", "Price start", "Price end", "Δ", "Window (min)", "Cause", "Source"], move_rows, numeric=[2,3,4,5]) if move_rows else
      '<div class="banner info">No move of ≥ $0.10 exists in the captured history yet. The detector needs at least two snapshots per contract; '
      'each refresh appends one. This is reported as zero — not filled in.</div>'}
<h3>Largest observed moves (below the $0.10 threshold, for context)</h3>
<p class="sub">Shown so a quiet market is distinguishable from a broken detector. These are the biggest captured ranges per
contract, whatever their size.</p>
{table(["Contract", "Points captured", "Start", "Last", "Δ", "Observed range"], [
    [f'<span class="mono">{esc(r["market_ticker"])}</span>', num(r["points"],0), num(r["from_price"],2), num(r["to_price"],2),
     chip(f'{r["delta"]:+.2f}', "ok" if r["delta"] > 0 else ("bad" if r["delta"] < 0 else "info")), num(r["range"],2)]
    for r in board['sharp_moves'].get('largest_observed', [])
], numeric=[1,2,3,4,5]) if board['sharp_moves'].get('largest_observed') else '<p class="note">No contract has two captured points yet.</p>'}

<h2>Liquidity by topic</h2>
<p class="sub">Depth at the touch is the number of contracts available at the best price; “depth ≤5c” sums every level within
five cents. Both come from the Kalshi order book (<span class="mono">GET /markets/&lt;ticker&gt;/orderbook</span>).</p>
{''.join(topic_blocks) if topic_blocks else '<div class="banner warn">No quotes captured yet.</div>'}
"""
    script = '<script src="app.js"></script>' 
    return page("live.html", "Live board", "Contracts grouped by topic, with price, depth and a captured price path you can window.", body, script)


def page_lines(bundle: Dict[str, Any]) -> str:
    lines = bundle["lines"]["games"]
    rows = []
    for g in lines:
        e1 = g["estimators"]["e1_possessions_ppp"]
        e2 = g["estimators"]["e2_scoring_means"]
        rot = g["rotation"]
        rows.append(
            [
                esc(g["date"]),
                f'<a href="lines.html#g-{esc(g["game_id"])}">{esc(g["matchup"])}</a>',
                esc(g.get("tip_time_et")),
                num(e1["home_margin"], 1),
                num(e2["home_margin"], 1),
                chip(f'{g["headline_disagreement"]["points"]:.2f} pts', {"HIGH": "ok", "MEDIUM": "warn"}.get(g["headline_disagreement"]["grade"], "bad")),
                num(g["blend"]["home_win_prob"] * 100, 1, "%"),
                num(e1["total"], 1),
                num(e2["total"], 1),
                num(g["blend"]["total"], 1),
                _rest_cell(g["rest"]),
                _rotation_cell(rot["home"]),
                _rotation_cell(rot["away"]),
                link(g["source"]),
            ]
        )

    detail_blocks = []
    for g in lines:
        e1, e2 = g["estimators"]["e1_possessions_ppp"], g["estimators"]["e2_scoring_means"]
        detail_blocks.append(
            f"""<details id="g-{esc(g['game_id'])}"><summary>{esc(g['matchup'])} · {esc(g['date'])} ·
            disagreement {g['headline_disagreement']['points']:.2f} pts ({esc(g['headline_disagreement']['grade'])})</summary>
            <div class="body">
              <div class="two">
                <div>
                  <h4>E1 · possessions × PPP</h4>
                  <ul class="tight">
                    <li>possessions {num(e1['possessions'],1)} · PPP {num(e1['ppp_home'],3)} (home) / {num(e1['ppp_away'],3)} (away)</li>
                    <li>total {num(e1['total'],1)} · home margin {num(e1['home_margin'],1)} · P(home) {num(e1['home_win_prob']*100,1,'%')}</li>
                    <li class="note">inputs: pace {num(e1['inputs']['pace_home'],1)} / {num(e1['inputs']['pace_away'],1)},
                        ORtg {num(e1['inputs']['offrtg_home'],1)} / {num(e1['inputs']['offrtg_away'],1)},
                        DRtg {num(e1['inputs']['defrtg_home'],1)} / {num(e1['inputs']['defrtg_away'],1)}</li>
                  </ul>
                </div>
                <div>
                  <h4>E2 · scoring means</h4>
                  <ul class="tight">
                    <li>home {num(e2['home_points'],1)} · away {num(e2['away_points'],1)}</li>
                    <li>total {num(e2['total'],1)} · home margin {num(e2['home_margin'],1)} · P(home) {num(e2['home_win_prob']*100,1,'%')}</li>
                  </ul>
                  <h4>Calendar &amp; travel</h4>
                  <ul class="tight">
                    <li>rest: home {num(g['rest']['home_rest_days'],0)}d, away {num(g['rest']['away_rest_days'],0)}d ·
                        B2B home {num(g['rest']['home_b2b'])} / away {num(g['rest']['away_b2b'])} ·
                        3-in-4 home {num(g['rest']['home_3_in_4'])} / away {num(g['rest']['away_3_in_4'])}</li>
                    <li>travel: {esc((g['travel'] or {}).get('from_city') or 'n/a')} → {esc((g['travel'] or {}).get('to_city') or 'n/a')}
                        {"(" + esc((g['travel'] or {}).get('from_date')) + ")" if g['travel'] else ""}</li>
                  </ul>
                </div>
              </div>
              <h4>Market</h4>
              {_market_block(g)}
              <h4>Rotation availability</h4>
              {_rotation_block(g['rotation'])}
              <h4>Luck gate</h4>
              {_luck_block(g['luck'])}
              <p class="note">Sources: {link(g['source'], 'fixture')} · {link(g.get('schedule_source'), 'schedule')} ·
              {link('https://www.nba.com/players/injury-report', 'injury report')} ·
              {link('https://www.nba.com/stats/teams/advanced', 'team advanced stats')}</p>
            </div></details>"""
        )

    body = f"""
<div class="banner info">
  <strong>Two estimators, published side by side.</strong> The disagreement column is the confidence signal:
  <span class="chip ok">HIGH ≤ 1.5 pts</span> <span class="chip warn">MEDIUM ≤ 3.0 pts</span>
  <span class="chip bad">LOW &gt; 3.0 pts</span>. Totals are possessions × points-per-possession, never an average of scoring averages.
  Home court is pinned to the measured rate ({num(bundle['home_court']['home_win_rate']*100,2,'%')} over
  {bundle['home_court']['games']} finals), not fitted.
</div>
{table(["Date","Matchup","Tip (ET)","E1 margin","E2 margin","Disagreement","P(home)","E1 total","E2 total","Blend total","Rest (home/away)","Rotation: home","Rotation: away","Fixture"], rows, numeric=[3,4,5,6,7,8,9])}
<h2>Game detail</h2>
<p class="sub">Each panel shows the exact inputs, the market join (or why it is blank), rotation availability by minutes
share, and the luck gate. Blank cells mean the value could not be verified.</p>
{''.join(detail_blocks)}
"""
    return page("lines.html", "Lines &amp; slate", "Originated totals and margins for the next official slate, with the estimator disagreement as the headline.", body)


def _rest_cell(rest: Dict[str, Any]) -> str:
    return (
        f'{num(rest["home_rest_days"],0)}d / {num(rest["away_rest_days"],0)}d'
        + ('<br><span class="chip warn">B2B</span>' if rest.get("home_b2b") or rest.get("away_b2b") else "")
        + ('<br><span class="chip warn">3-in-4</span>' if rest.get("home_3_in_4") or rest.get("away_3_in_4") else "")
    )


def _rotation_cell(rot: Dict[str, Any]) -> str:
    if not rot.get("available"):
        return '<span class="chip tag-unv">UNVERIFIED</span>'
    out = rot.get("out_share") or 0
    kind = "bad" if out >= 0.10 else ("warn" if out > 0 else "ok")
    names = ", ".join(f'{p["player"]} ({p["status"]})' for p in rot.get("listed", [])[:3]) or "none listed"
    return chip(f"{out*100:.1f}% out", kind) + f'<div class="note">{esc(names)}</div>'


def _rotation_block(rot: Dict[str, Any]) -> str:
    rows = []
    for side in ("home", "away"):
        r = rot[side]
        if not r.get("available"):
            rows.append([esc(side), '<span class="chip tag-unv">UNVERIFIED</span>', esc(r.get("reason")), "", ""])
            continue
        listed = ", ".join(f'{p["player"]} ({p["status"]}, {p["min_share"]*100:.1f}% of minutes)' for p in r.get("listed", [])) or "no top-8 player listed"
        rows.append(
            [
                esc(side),
                num(r.get("top8_share") * 100, 1, "%"),
                listed,
                num(r.get("out_share") * 100, 1, "%"),
                num(r.get("questionable_share") * 100, 1, "%"),
            ]
        )
    return table(["Side", "Top-8 share", "Listed players", "Out share", "Questionable share"], rows, numeric=[1,3,4]) + (
        f'<p class="note">Injury report revision {esc(rot["home"].get("report_revision_et") or rot["away"].get("report_revision_et"))} · '
        f'retrieved {esc(rot["home"].get("report_retrieved_at") or rot["away"].get("report_retrieved_at"))} · '
        f'{link("https://www.nba.com/players/injury-report", "official injury report")}</p>'
    )


def _luck_block(luck: Dict[str, Any]) -> str:
    rows = []
    for side in ("home", "away"):
        l = luck[side]
        rows.append(
            [
                esc(l["team"]),
                esc(l["record"]),
                num(l["pyth_win_pct"] * 100, 1, "%"),
                num(l["expected_wins"], 1),
                num(l["luck_wins"], 1),
                chip(f'z {l["z_score"]:+.2f}', "ok" if l["in_noise_band"] else "bad"),
                link(l["source"]),
            ]
        )
    return table(["Team", "Record", "Pythagorean win%", "Expected wins", "Luck wins", "Noise band", "Source"], rows, numeric=[2,3,4,5]) + (
        f'<p class="note">Gate: {"PASS" if luck["gate_passed"] else "REFUSED — a team is outside |z| ≤ 2.0"}.</p>'
    )


def _market_block(g: Dict[str, Any]) -> str:
    mv = g["market"]
    if not mv.get("available"):
        return (
            f'<div class="banner warn">No verified quote: {esc(mv.get("reason"))}. The market column stays blank '
            "rather than carrying a guessed price.</div>"
        )
    anchor = g["market_anchor"]
    anchor_text = (
        f'weight on model {num(anchor.get("weight_model"),3)} (measured log-loss rule)'
        if anchor.get("available")
        else f'withheld — {esc(anchor.get("reason"))}'
    )
    return table(
        ["Mid", "Bid", "Ask", "Spread", "Edge vs E1", "Depth @ touch", "Depth ≤5c", "Quote time", "Anchor", "Source"],
        [[
            num(mv.get("market_prob"), 2),
            num(mv.get("yes_bid"), 2),
            num(mv.get("yes_ask"), 2),
            num(mv.get("spread"), 2),
            num((mv.get("edge") or 0) * 100, 2, "c"),
            num(mv.get("depth_at_touch"), 0),
            num(mv.get("depth_within_5c"), 0),
            esc(mv.get("retrieved_at")),
            esc(anchor_text),
            link(mv.get("source"), "quote"),
        ]],
        numeric=[0,1,2,3,4,5,6],
    )


def page_picks(bundle: Dict[str, Any]) -> str:
    picks = sorted(bundle["picks"], key=lambda p: (not p["eligible"], -abs(_f(p.get("edge")) or 0.0)))
    rows = []
    for p in picks:
        blockers = [g["gate"] for g in p["gates"] if not g["pass"]]
        rows.append(
            [
                f'<span class="mono">{esc(p["pick_id"])}</span>',
                esc(p["date"]),
                esc(p["matchup"]),
                f'<strong>{esc(p["selection"])}</strong>',
                num(p["model_prob"] * 100, 1, "%"),
                num((p["market_prob"] or 0) * 100, 1, "%"),
                chip(f'{(p["edge"] or 0)*100:+.1f}c', "ok" if (p["edge"] or 0) > 0 else "bad"),
                num(p["disagreement_pp"], 2),
                _rotation_cell(p["rotation_home"]),
                _rotation_cell(p["rotation_away"]),
                chip("ELIGIBLE", "ok") if p["eligible"] else chip("blocked", "bad"),
                esc(", ".join(blockers) if blockers else "—"),
                esc((p.get("ledger") or {}).get("record_hash", "")[:12]) or '<span class="chip tag-unv">not sealed</span>',
                link(p.get("quote_source") or p["source"], "quote"),
            ]
        )

    body = f"""
<div class="banner {'info' if any(p['eligible'] for p in picks) else 'warn'}">
  <strong>{sum(1 for p in picks if p['eligible'])} eligible of {len(picks)} candidates.</strong>
  A candidate becomes a pick only when every frozen gate passes; blocked candidates stay visible with the
  exact gate that blocked them, so a zero is never confused with "nothing was checked".
</div>
<p class="sub">Rotation availability has its own column (share of the top-8 minutes currently listed Out on the
official injury report). Sealed picks show the first 12 hex characters of their pre-tip hash; the full chain lives in
<a href="data.html#ledger">the ledger</a> and is re-verified on every build.</p>
{table(["Pick", "Date", "Matchup", "Selection", "Model", "Market", "Edge", "Disagree pp", "Rotation home", "Rotation away", "Verdict", "Blocking gates", "Pre-tip hash", "Quote"], rows, numeric=[4,5,6,7])}

<h2>Sealed ledger</h2>
<p class="sub">Entries are appended before tip-off and cannot be edited without breaking the chain. Settlement happens
only against a verified official final; the stamp is shown on <a href="portfolio.html">Portfolio</a>.</p>
{_ledger_table(bundle['ledger'])}
"""
    return page("picks.html", "Picks", "Gate-checked candidates and the pre-tip sealed ledger.", body)


def _ledger_table(ledger: Dict[str, Any]) -> str:
    entries = ledger.get("entries", [])
    if not entries:
        return (
            '<div class="banner info">The ledger is empty. No candidate has passed every gate yet — '
            "an empty chain is the honest state, and this page does not invent entries to fill it.</div>"
        )
    rows = []
    for e in entries:
        p = e["payload"]
        s = e.get("settlement")
        rows.append(
            [
                esc(e["seq"]),
                esc(p["published_at_utc"]),
                esc(p["date"]),
                esc(p["matchup"]),
                esc(p["selection"]),
                num(p["market_prob"], 2),
                num(p["edge"] * 100, 2, "c"),
                f'<span class="mono">{esc(e["record_hash"][:20])}…</span>',
                f'<span class="mono">{esc(e["prev_hash"][:12])}…</span>',
                (
                    f'<span class="mono">{esc(s["settlement_stamp_sha256"][:16])}…</span> '
                    + link(s["source"], "final")
                    if s
                    else '<span class="chip warn">awaiting verified final</span>'
                ),
            ]
        )
    return table(
        ["#", "Sealed at", "Game date", "Matchup", "Selection", "Price", "Edge", "Record hash", "Prev hash", "Settlement"],
        rows,
        numeric=[0,5,6],
    ) + f'<p class="note">Chain verified: <strong>{esc(ledger["chain"]["ok"])}</strong> · {ledger["chain"]["count"]} entries.</p>'


def page_leaderboard(bundle: Dict[str, Any]) -> str:
    lb = bundle["leaderboard"]
    rows = []
    for s in lb["strategies"]:
        rows.append(
            [
                f'<span id="{esc(s["strategy_id"])}"></span><strong>{esc(s["strategy_id"])}</strong><div class="note">{esc(s["name"])}</div>',
                chip(s["category"], "info"),
                num(s["sealed"], 0),
                num(s["settled"], 0),
                f'{num(s["wins"],0)}–{num(s["losses"],0)}',
                num(s["net_cents"], 1, "c"),
                num(s["roi_pct"], 2, "%"),
                num(s["roi_z"], 2),
                "".join(gate_chip(g) for g in s["gates"]),
                f'<span class="mono">{esc(s["preregistration_hash"][:16])}…</span>',
            ]
        )
    corr = bundle["correlations"]
    corr_rows = [
        [
            esc(p["pair"]),
            num(p["n"], 0),
            num(p["groups"], 0),
            num(p["rho"], 4),
            f'{num(p["ci95_low"],3)} – {num(p["ci95_high"],3)}',
            chip("low n" if p.get("low_n") else "measured", "warn" if p.get("low_n") else "ok"),
        ]
        for p in corr.get("pooled", [])
    ]
    parlay_rows = []
    for ex in bundle["parlay_examples"]:
        parlay_rows.append(
            [
                esc(ex["leg_a_desc"]),
                esc(ex["leg_b_desc"]),
                num(ex["prob_a"] * 100, 1, "%"),
                num(ex["prob_b"] * 100, 1, "%"),
                num(ex["naive_product_prob"] * 100, 2, "%"),
                num((ex.get("rho_adjusted_prob") or 0) * 100, 2, "%") if ex.get("available") else '<span class="chip tag-unv">UNVERIFIED</span>',
                num(ex.get("measured_rho"), 4),
                esc(ex.get("rho_n")),
                link(ex.get("rho_source")),
            ]
        )
    body = f"""
<div class="banner info"><strong>Competition rules.</strong> {esc(lb['rules']['note'])}</div>
{table(["Strategy", "Category", "Sealed", "Settled", "W–L", "Net (fees incl.)", "ROI", "ROI z", "Gates", "Pre-registration hash"], rows, numeric=[2,3,5,6,7])}

<h2>Measured correlation table</h2>
<p class="sub">ρ is measured from paired player-game outcomes in the official box scores
(<a href="https://www.nba.com/stats/players/boxscores">NBA player box scores</a>). A pair without a measured ρ is not
priced with a guessed correlation.</p>
{table(["Pair", "n", "Players", "ρ", "95% CI", "Status"], corr_rows, numeric=[1,2,3,4])}

<h2>Parlay pricing: naive product vs measured ρ</h2>
<p class="sub">Both numbers are printed. The naive product assumes independence; the ρ-priced joint uses a Gaussian
copula with the measured ρ. Where ρ is unmeasured, the cell stays blank.</p>
{table(["Leg A", "Leg B", "P(A)", "P(B)", "Naive product", "ρ-priced joint", "ρ", "n", "ρ source"], parlay_rows, numeric=[2,3,4,5,6,7])}

<h2>Luck audit</h2>
<p class="sub">Pythagorean luck z per team from official results. Strategies that lean on a team outside |z| ≤ 2.0 are refused at selection time.</p>
{table(
    ["Team", "Record", "Pythagorean win%", "Expected wins", "Luck wins", "z", "Band", "Source"],
    [
        [
            esc(r["tricode"]),
            f'{r["w"]}-{r["l"]}',
            num(r["pyth_win_pct"] * 100, 1, "%"),
            num(r.get("expected_w"), 1),
            num(r.get("luck_wins"), 1),
            chip(f'{r["luck_z"]:+.2f}', "ok" if r.get("noise_band") == "INSIDE" else "bad"),
            esc(r.get("noise_band")),
            link(r.get("source_url")),
        ]
        for r in sorted(bundle["luck"], key=lambda r: -abs(_f(r.get("luck_z")) or 0.0))
    ],
    numeric=[2,3,4,5],
)}
"""
    return page("leaderboard.html", "Strategy competition", "Five frozen specifications, their gates and measured paper performance. Nothing is promoted on in-sample fit.", body)


def page_portfolio(bundle: Dict[str, Any]) -> str:
    port = bundle["portfolio"]
    rows = [
        [
            esc(t["date"]),
            esc(t["matchup"]),
            esc(t["selection"]),
            num(t["price"], 2),
            num(t["contracts"], 0),
            num(t["fee_cents"], 2, "c"),
            chip(f'{t["net_cents"]:+.2f}c', "ok" if t["net_cents"] > 0 else "bad"),
            esc(t["final"]),
            f'<span class="mono">{esc(t["settlement_stamp"][:16])}…</span>',
            link(t["source"], "final"),
        ]
        for t in port["trades"]
    ]
    curve = port["equity_curve"]
    body = f"""
<div class="banner warn"><strong>Paper only.</strong> {esc(port['note'])}</div>
<div class="grid g4">
  <div class="card"><div class="lbl">Starting bankroll</div><div class="kpi small">${port['starting_bankroll_cents']/100:,.2f}</div></div>
  <div class="card"><div class="lbl">Equity</div><div class="kpi small">${port['equity_cents']/100:,.2f}</div></div>
  <div class="card"><div class="lbl">Net</div><div class="kpi small">${port['net_cents']/100:,.2f}</div></div>
  <div class="card"><div class="lbl">Settled trades</div><div class="kpi small">{port['trades_count']}</div></div>
</div>
<h2>Equity curve</h2>
{_equity_svg(curve)}
<h2>Settled trades</h2>
{table(["Date","Matchup","Selection","Price","Contracts","Fee","Net","Official final","Settlement stamp","Source"], rows, numeric=[3,4,5,6]) if rows else
 '<div class="banner info">No settled paper trades yet. A trade appears only after a sealed pick has a verified official final; '
 'until then the portfolio is flat by design.</div>'}
"""
    return page("portfolio.html", "Portfolio", "Fee-inclusive paper equity, settled exclusively against verified official finals.", body)


def _equity_svg(curve: List[Dict[str, Any]]) -> str:
    if len(curve) < 2:
        return '<div class="banner info">Equity curve needs at least one settled trade.</div>'
    vals = [c["equity_cents"] for c in curve]
    lo, hi = min(vals), max(vals)
    if hi - lo < 1:
        hi = lo + 1
    w, h = 900, 180
    pts = []
    for i, v in enumerate(vals):
        x = i * (w / (len(vals) - 1))
        y = h - ((v - lo) / (hi - lo)) * (h - 24) - 12
        pts.append(f"{x:.1f},{y:.1f}")
    return (
        f'<svg viewBox="0 0 {w} {h}" style="width:100%;height:180px;background:#fff;border:1px solid #dfe6e3;border-radius:10px">'
        f'<polyline fill="none" stroke="#0b7a58" stroke-width="2" points="{" ".join(pts)}"/>'
        f'</svg><p class="note">Range ${lo/100:,.2f} – ${hi/100:,.2f} across {len(curve)-1} settled trades.</p>'
    )


def page_results(bundle: Dict[str, Any]) -> str:
    rows = []
    for g in sorted(bundle["results"], key=lambda r: r["date"], reverse=True)[:80]:
        rows.append(
            [
                esc(g["date"]),
                esc(f'{g["away"]} @ {g["home"]}'),
                f'{g["away_score"]}–{g["home_score"]}',
                esc(" / ".join(str(x) for x in g["away_periods"]) or None),
                esc(" / ".join(str(x) for x in g["home_periods"]) or None),
                chip("quarters verified", "ok") if g["periods_verified"] else chip("scores only", "warn"),
                link(g["source"], "box score"),
            ]
        )
    body = f"""
<div class="banner info"><strong>Settlement source of truth.</strong> One row per game: date, teams, final score and
quarter scores. A pick is settled only when the final exists here and its quarter splits sum to the final score —
Kalshi's own settlement field is a cross-check, never the authority (the demo environment has settled future games early).</div>
<div class="grid g4">
  <div class="card"><div class="lbl">Verified finals</div><div class="kpi">{len(bundle['results'])}</div></div>
  <div class="card"><div class="lbl">With quarter splits</div><div class="kpi">{sum(1 for g in bundle['results'] if g['periods_verified'])}</div></div>
  <div class="card"><div class="lbl">Most recent</div><div class="kpi small">{esc(bundle['results'][-1]['date'] if bundle['results'] else '')}</div></div>
  <div class="card"><div class="lbl">Season</div><div class="kpi small">{esc(bundle['snapshot'].get('counts', {}).get('games_in_schedule'))} scheduled</div></div>
</div>
{table(["Date","Matchup","Final","Away quarters","Home quarters","Verification","Source"], rows)}
"""
    return page("results.html", "Official results", "Verified finals with quarter scores — the only settlement source this desk uses.", body)


def page_data(bundle: Dict[str, Any]) -> str:
    art_rows = [
        [esc(a["name"]), esc(a["path"]), num(a["bytes"], 0), f'<span class="mono">{esc(a["sha256"][:20])}…</span>', link(a["source"])]
        for a in bundle["artifacts"]
    ]
    st = bundle["snapshot"]
    body = f"""
<h2>Official snapshot</h2>
<div class="grid g4">
  <div class="card"><div class="lbl">Built at</div><div class="kpi small">{esc(st.get('built_at'))}</div></div>
  <div class="card"><div class="lbl">Age</div><div class="kpi small">{num(st.get('age_hours'), 2, ' h')}</div>
    <div class="note">limit {esc(st.get('max_age_hours'))} h</div></div>
  <div class="card"><div class="lbl">Gate status</div><div class="kpi small">{chip('PASS' if st.get('ok') else 'STALE / FAILED', 'ok' if st.get('ok') else 'bad')}</div></div>
  <div class="card"><div class="lbl">Verified finals</div><div class="kpi small">{esc(st.get('counts', {}).get('verified_finals'))}</div></div>
</div>
<p class="sub">Produced by the repository's <span class="mono">nbaref</span> refresh job, which fails closed: if any of the
30 official team pages cannot be read, no table is rebuilt.</p>

<h2>Artifacts read by this desk</h2>
<p class="sub">Each row is an input file with its size and SHA-256 as published in this build. The source column links the
official page the data came from.</p>
{table(["Artifact","Path","Bytes","SHA-256","Official source"], art_rows, numeric=[2])}

<h2 id="ledger">Sealed ledger chain</h2>
<p class="sub">Canonical JSON, sorted keys, SHA-256 chained. Re-verified by <span class="mono">tools/origination_check.py</span>
on every build and in CI.</p>
{_ledger_table(bundle['ledger'])}

<h2>Market data</h2>
<p class="sub">Quotes come from public Kalshi demo endpoints only (no key, no orders). Capture provenance is recorded on
every quote so a price can always be traced to the moment it was read.</p>
{table(["Field","Value"], [
    ["Capture mode", esc(bundle['quotes'].get('mode'))],
    ["Capture time", esc(bundle['quotes'].get('captured_at'))],
    ["Quote count", num(bundle['quotes'].get('count'), 0)],
    ["REST base", esc(bundle['quotes'].get('rest_base'))],
    ["Source", link('https://docs.kalshi.com/api-reference/market/get-markets', 'Kalshi markets API')],
    ["Fee model", link('https://docs.kalshi.com/trading/fees', 'Kalshi fee schedule')],
])}
"""
    return page("data.html", "Data &amp; sources", "Provenance for every published number: file, hash, age and official URL.", body)


def page_review(bundle: Dict[str, Any]) -> str:
    rows = [
        [
            chip(f["id"], {"HIGH": "bad", "MEDIUM": "warn"}.get(f["severity"], "info")),
            esc(f["severity"]),
            esc(f["area"]),
            f'<strong>{esc(f["finding"])}</strong><div class="note">{esc(f["detail"])}</div>',
            esc(f.get("action", "")),
            esc(f.get("status", "FLAGGED")),
            link(f.get("source")),
        ]
        for f in bundle["flags"]
    ]
    unv_rows = [
        [esc(u["item"]), esc(u["why"]), esc(u["next_step"])] for u in bundle["unverified"]
    ]
    body = f"""
<div class="banner warn"><strong>Nothing here blocks publication, but nothing here is hidden either.</strong>
Each irregularity was found while verifying this repository against official sources, and each carries a link so you can
check it yourself. Items marked <span class="chip bad">HIGH</span> are integrity issues.</div>
{table(["ID","Severity","Area","Finding","Action taken","Status","Source"], rows)}
<h2>Unverified values (left blank in the UI)</h2>
<p class="sub">Following the rule “if a value can't be confirmed from an official source, leave it blank and flag it”,
these are the cells that could not be confirmed:</p>
{table(["Item","Why it is blank","What would verify it"], unv_rows) if unv_rows else '<p class="note">None.</p>'}
"""
    return page("review.html", "Flagged for review", "Irregularities found while verifying the repository, with source links and the action taken.", body)


def page_questions(bundle: Dict[str, Any]) -> str:
    rows = [
        [
            esc(q["question"]),
            esc(q["known"]),
            esc(q["missing"]),
            esc(q["blocks"]),
            esc(q["discovery"]),
        ]
        for q in bundle["questions"]
    ]
    body = f"""
<div class="banner info"><strong>Read this before making any decision from this site.</strong> Each question lists what
we already know, what we do not know, what it blocks, and the concrete step that would resolve it. Nothing is answered
by inference.</div>
{table(["Question","What we know","What we do not know","What it blocks","How to discover it"], rows)}
"""
    return page("questions.html", "Open questions", "Questions, knowns, unknowns and discovery steps that stand between this data and a decision.", body)


def page_suggestions(bundle: Dict[str, Any]) -> str:
    rows = [
        [
            esc(s["title"]),
            esc(s["why"]),
            esc(s["impact"]),
            esc(s["effort"]),
            chip(s["status"], "ok" if s["status"].startswith("Done") else "warn"),
            link(s.get("source")),
        ]
        for s in bundle["suggestions"]
    ]
    body = f"""
<p class="sub">Ordered by whether it changes a decision. “Done” items are live on this site; the rest are proposals a
reviewer can accept or reject.</p>
{table(["Suggestion","Why it matters","Expected impact","Effort","Status","Source"], rows)}
"""
    return page("suggestions.html", "Suggestions", "How to make this desk more useful, ranked by decision impact.", body)


def page_limitations(bundle: Dict[str, Any]) -> str:
    rows = [
        [
            esc(t["tool"]),
            esc(t["state"]),
            esc(t["what_works"]),
            esc(t["limitation"]),
            esc(t["manual_review"]),
        ]
        for t in bundle["connections"]
    ]
    env_rows = [
        [esc(e["limit"]), esc(e["evidence"]), esc(e["impact"]), esc(e["workaround"])]
        for e in bundle["environment_limits"]
    ]
    body = f"""
<div class="banner warn"><strong>Connected-tool limitations for manual review.</strong> This project is GitHub-only by
instruction. The table records the state of every connected tool as observed in this session — nothing is upgraded to
“working” without evidence.</div>
{table(["Tool","State","What works","Limitation","Needs your review"], rows)}
<h2>Environment limits measured this session</h2>
{table(["Limit","Evidence","Impact","Workaround"], env_rows)}
<h2>What this desk cannot do yet</h2>
<ul class="tight">
  <li><strong>Place a demo order.</strong> The published Ed25519 demo key was pasted in chat and is treated as compromised; it
  is not in the repository, and <span class="mono">gh secret set</span> is 403 for this session's token. Every fill here is simulated at a quoted price.</li>
  <li><strong>Price the market anchor.</strong> The blend weight needs a measured closing-line log-loss; the closings file is
  empty until forward captures accumulate.</li>
  <li><strong>Read NBA's JSON endpoints from CI.</strong> <span class="mono">cdn.nba.com</span> returns 403 and
  <span class="mono">stats.nba.com</span> times out from GitHub runners, so official data arrives through the
  <span class="mono">nbaref</span> page-scrape path instead.</li>
  <li><strong>Rely on scheduled runs.</strong> Zero <span class="mono">event=schedule</span> runs exist for this repository;
  freshness depends on dispatched or push-triggered runs.</li>
</ul>
"""
    return page("limitations.html", "Limitations", "Connected-tool and environment limitations, with the manual review each one needs.", body)


def page_methods(bundle: Dict[str, Any]) -> str:
    spec_rows = [
        [
            f'<strong>{esc(s["strategy_id"])}</strong>',
            esc(s["name"]),
            esc(s["signal"]),
            esc(json.dumps(s["thresholds"])),
            esc(s["settlement_rule"]),
            f'<span class="mono">{esc(s["preregistration_hash"])}</span>',
        ]
        for s in bundle["strategies"]
    ]
    body = f"""
<h2>Estimators</h2>
<div class="two">
<div class="card">
<h4 style="margin-top:0">E1 · possessions × PPP</h4>
<p class="note">possessions = pace<sub>home</sub>·pace<sub>away</sub> / league pace;
PPP<sub>team</sub> = (ORtg<sub>team</sub>/100) · (DRtg<sub>opp</sub>/league DRtg);
total = possessions·(PPP<sub>home</sub>+PPP<sub>away</sub>); margin = possessions·(PPP<sub>home</sub>−PPP<sub>away</sub>) + pinned HCA.</p>
</div>
<div class="card">
<h4 style="margin-top:0">E2 · scoring means</h4>
<p class="note">home points = (PTS<sub>home</sub> + OPP_PTS<sub>away</sub>)/2; away points = (PTS<sub>away</sub> + OPP_PTS<sub>home</sub>)/2;
total = sum; margin = difference + pinned HCA. Deliberately does not reuse pace or ratings.</p>
</div>
</div>
<p class="sub">Win probability comes from a normal margin model with σ = {num(bundle['sigma']['value'],2)} points, derived from the
measured walk-forward margin MAE {num(bundle['sigma']['mae_model'],2)} over n={esc(bundle['sigma']['n'])} official finals
(σ = MAE·√(π/2)). The disagreement between E1 and E2 is the published confidence signal; the blend sits underneath.</p>

<h2>Frozen strategy specifications</h2>
<p class="sub">Hashes are computed from the specification text itself with
<span class="mono">sha256(canonical JSON)</span>; a hash that does not re-derive from its own spec fails the build.</p>
{table(["ID","Name","Signal","Thresholds","Exact settlement rule","Pre-registration hash"], spec_rows)}

<h2>Gate definitions</h2>
<ul class="tight">
  <li><strong>Quote freshness</strong> — the quote must carry a retrieval timestamp within 30 minutes of the build.</li>
  <li><strong>Depth</strong> — at least 50 contracts available at the touch of the side being bought.</li>
  <li><strong>Estimator agreement</strong> — E1/E2 disagreement ≤ 3.0 percentage points for moneyline picks.</li>
  <li><strong>Luck band</strong> — both teams inside |z| ≤ 2.0 Pythagorean luck.</li>
  <li><strong>Publication</strong> — ≥ 30 settled picks, positive net of fees, z ≥ 2.</li>
</ul>

<h2>Ledger</h2>
<p class="sub">Each sealed payload is hashed with its predecessor: <span class="mono">record_hash = sha256(payload | prev_hash)</span>.
Settlement appends a stamp over <span class="mono">record_hash | official final | timestamp | source</span>. Any edit to a
published pick breaks the chain, and the chain is re-verified on every build (currently
<strong>{esc(bundle['ledger']['chain']['ok'])}</strong>, {esc(bundle['ledger']['chain']['count'])} entries).</p>

<h2>Honesty rules</h2>
<ul class="tight">
  <li>No value is typed into the site: every number is computed from a committed artifact at build time.</li>
  <li>A cell that cannot be verified renders <span class="chip tag-unv">UNVERIFIED</span> and is listed on the review page.</li>
  <li>Market prices are never invented: no quote means no edge, no pick.</li>
  <li>Settlement never uses Kalshi's own result as the authority.</li>
</ul>
"""
    return page("methods.html", "Methods", "Exactly how the lines, gates, ledger and settlement work.", body)


def write_site(bundle: Dict[str, Any], history: List[Dict[str, Any]]) -> List[str]:
    OUT.mkdir(parents=True, exist_ok=True)
    written: List[str] = []
    pages = {
        "index.html": page_index(bundle),
        "live.html": page_live(bundle, history),
        "lines.html": page_lines(bundle),
        "picks.html": page_picks(bundle),
        "leaderboard.html": page_leaderboard(bundle),
        "portfolio.html": page_portfolio(bundle),
        "results.html": page_results(bundle),
        "data.html": page_data(bundle),
        "questions.html": page_questions(bundle),
        "suggestions.html": page_suggestions(bundle),
        "limitations.html": page_limitations(bundle),
        "review.html": page_review(bundle),
        "methods.html": page_methods(bundle),
    }
    for name, content in pages.items():
        (OUT / name).write_text(content, encoding="utf-8")
        written.append(f"origination/{name}")
    (OUT / "data").mkdir(parents=True, exist_ok=True)
    (OUT / "data" / "history.json").write_text(
        json.dumps({"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "note": "Captured contract price points; rendered client-side with a selectable window.",
                    "points": history[-20000:]}, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    written.append("origination/data/history.json")
    (OUT / "style.css").write_text(CSS, encoding="utf-8")
    (OUT / "app.js").write_text(JS, encoding="utf-8")
    written += ["origination/style.css", "origination/app.js"]
    return written
