/* NBA Decision Lab — renders data/*.json (produced by src/pipeline.py in GitHub Actions).
   Every numeric cell comes from those files; when a file is empty/missing the UI
   shows an explicit empty state — values are never invented in the browser. */
const $ = (s, r=document) => r.querySelector(s);
const $$ = (s, r=document) => [...r.querySelectorAll(s)];
const fmt = (v, d=2) => (v === null || v === undefined || v === "") ? "—" : (typeof v === "number" ? v.toFixed(d) : v);
const esc = s => String(s ?? "—").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
async function getJSON(path) { try { const r = await fetch(path + (path.includes("?")?"&":"?") + "t=" + Date.now()); if (!r.ok) return null; return await r.json(); } catch { return null; } }
function emptyRow(cols, msg) { const tr = document.createElement("tr"); tr.innerHTML = `<td colspan="${cols}"><span class="tag warn">${esc(msg)}</span></td>`; return tr; }

async function renderHome() {
  const el = $("#kpis"); if (!el) return;
  const s = await getJSON("data/status.json");
  if (!s) { el.innerHTML = `<article><span>Pipeline status</span><strong>Unknown</strong><small>data/status.json unreachable</small></article>`; return; }
  const gates = s.gates ? `${s.gates.passed}/${s.gates.total}` : "—";
  el.innerHTML = [
    ["Feeds healthy", `${s.feeds_ok ?? 0}/${s.feeds_total ?? 0}`, s.blocked_reasons?.length ? s.blocked_reasons[0] : "all feeds ok"],
    ["Verified finals", s.finals ?? 0, "one row per game · data/results.json"],
    ["Validation gates", gates, `bet surface: ${s.bet_surface ?? "—"}`],
  ].map(([k,v,small]) => `<article><span>${esc(k)}</span><strong>${esc(v)}</strong><small>${esc(small)}</small></article>`).join("");
  const blk = $("#blockers");
  if (blk && s.blocked_reasons?.length) blk.innerHTML = "<strong>Currently blocked — and why (fail-closed):</strong><ul>" + s.blocked_reasons.map(b=>`<li>${esc(b)}</li>`).join("") + "</ul>";
}

async function renderProjection() {
  const tb = $("#proj-rows"); if (!tb) return;
  const banner = $("#injury-banner");
  const p = await getJSON("data/projections.json");
  const latest = p?.rows?.[0];
  if (banner) banner.innerHTML = latest
    ? `Injury report revision: <b>${esc(latest.injury_revision_time ?? "—")}</b> · Retrieved: <b>${esc(latest.injury_retrieved_at ?? "—")}</b> · Built: <b>${esc(p.built_at ?? "—")}</b>`
    : `No projections published yet. Injury revision/retrieval times appear here once the pipeline runs on official feeds.`;
  if (!p?.rows?.length) { tb.appendChild(emptyRow(7, "Awaiting official source data — no projection published (see Flagged for Review)")); return; }
  for (const r of p.rows) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${esc(r.date)}<br><b>${esc(r.away)} @ ${esc(r.home)}</b></td>
      <td>${fmt(r.estimator_a?.win_prob_home,3)}<br><span class="small">margin ${fmt(r.estimator_a?.margin,1)}</span></td>
      <td>${fmt(r.estimator_b?.win_prob_home,3)}<br><span class="small">margin ${fmt(r.estimator_b?.margin,1)}</span></td>
      <td><span class="disagree-big">${fmt(r.disagreement_prob,3)}</span><br><span class="small">prob · ${fmt(r.disagreement_pts,1)} pts</span></td>
      <td>${fmt(r.blend_underneath_display_only,3)}<br><span class="small">blend underneath — not the headline</span></td>
      <td>Rest H ${fmt(r.rest_home?.rest_days,0)}d / A ${fmt(r.rest_away?.rest_days,0)}d<br>${r.rest_home?.back_to_back?"<span class='badge warn'>H B2B</span>":""} ${r.rest_away?.back_to_back?"<span class='badge warn'>A B2B</span>":""}<br><span class="small">total exp ${fmt(r.expected_total?.total_exp,1)} (${fmt(r.expected_total?.possessions,1)} poss)</span></td>
      <td><a href="https://www.nba.com/stats">NBA Stats</a><br><span class="small">${esc(r.provenance?.built_at ?? "")}</span></td>`;
    tb.appendChild(tr);
  }
  const hc = $("#home-court");
  if (hc && p.home_court) hc.innerHTML = `Pinned home-court edge: <b>${fmt(p.home_court.home_edge_pts,2)} pts</b> from measured home-win rate ${fmt(p.home_court.home_win_rate,3)} over n=${p.home_court.n} finals (margin SD ${fmt(p.margin_sd,2)}). Not freely fitted.`;
}

async function renderPicks() {
  const lock = $("#locked"); const tb = $("#pick-rows"); if (!lock) return;
  const s = await getJSON("data/status.json");
  const gates = s?.gates;
  const gl = $("#gate-list");
  if (gl && gates) gl.innerHTML = gates.gates.map(g => `<li>${g.pass ? "✅" : "🔒"} <b>${esc(g.gate)}</b> — ${esc(g.detail)}</li>`).join("");
  if (!gates || gates.surface !== "bet") { lock.style.display = ""; if (tb) tb.appendChild(emptyRow(5, "Bet surface LOCKED — no picks published until every gate passes")); return; }
  lock.style.display = "none";
}

/* ---- Live Kalshi dashboard ---- */
const WINDOWS = [ {label:"60s (seconds)", ms:60_000}, {label:"15m (minutes)", ms:15*60_000}, {label:"1h (minutes)", ms:3_600_000}, {label:"6h (hours)", ms:6*3_600_000}, {label:"24h (hours)", ms:24*3_600_000} ];
let liveState = { ticks: [], jumps: [], markets: [], windowMs: 3_600_000, ticker: null };
function drawChart() {
  const cv = $("#price-chart"); if (!cv) return;
  const ctx = cv.getContext("2d");
  const W = cv.clientWidth || 900, H = cv.clientHeight || 340;
  const dpr = window.devicePixelRatio || 1; cv.width = W*dpr; cv.height = H*dpr; ctx.scale(dpr, dpr);
  ctx.clearRect(0,0,W,H);
  const pad = {l:56, r:16, t:18, b:34};
  const now = Date.now();
  let pts = liveState.ticks.filter(t => (!liveState.ticker || t.ticker === liveState.ticker) && (now - new Date(t.polled_at).getTime()) <= liveState.windowMs);
  ctx.strokeStyle = "#dfe7e2"; ctx.fillStyle = "#65736c"; ctx.font = "11px DM Sans, sans-serif";
  for (let i=0;i<=4;i++){ const y = pad.t + (H-pad.t-pad.b)*i/4; ctx.beginPath(); ctx.moveTo(pad.l,y); ctx.lineTo(W-pad.r,y); ctx.stroke();
    ctx.fillText("$" + (1 - i*0.25).toFixed(2), 12, y+4); }
  ctx.fillText("price ($)", 12, 12);
  if (pts.length < 2) { ctx.fillStyle="#79520c"; ctx.font="14px DM Sans"; ctx.fillText("No price ticks in this window yet — ticks are captured by src/poll_kalshi.py (GitHub Actions) and appear here live.", pad.l+10, H/2); return; }
  pts.sort((a,b)=> new Date(a.polled_at)-new Date(b.polled_at));
  const t0 = now - liveState.windowMs, t1 = now;
  const X = t => pad.l + (W-pad.l-pad.r) * (new Date(t).getTime()-t0)/(t1-t0);
  const Y = p => pad.t + (H-pad.t-pad.b) * (1 - Math.max(0, Math.min(1, p)));
  ctx.fillText(new Date(t0).toLocaleTimeString(), pad.l, H-10);
  ctx.fillText("now →", W-70, H-10);
  ctx.strokeStyle = "#087f5b"; ctx.lineWidth = 2; ctx.beginPath();
  pts.forEach((p,i)=>{ const x=X(p.polled_at), y=Y(p.price); i?ctx.lineTo(x,y):ctx.moveTo(x,y); });
  ctx.stroke();
  ctx.fillStyle = "#b3261e";
  liveState.jumps.filter(j => (!liveState.ticker || j.ticker===liveState.ticker) && (now-new Date(j.at).getTime())<=liveState.windowMs)
    .forEach(j=>{ const x=X(j.at); ctx.beginPath(); ctx.arc(x, Y(j.to), 5, 0, 7); ctx.fill(); ctx.fillText(`Δ ${j.delta>0?"+":""}${j.delta.toFixed(2)}`, x+7, Y(j.to)-8); });
}
async function renderLive() {
  const wrap = $("#live-wrap"); if (!wrap) return;
  const [ticks, snap] = await Promise.all([getJSON("data/ticks.json"), getJSON("data/live_snapshot.json")]);
  liveState.ticks = ticks?.ticks || []; liveState.jumps = ticks?.jumps || [];
  liveState.markets = snap?.markets || [];
  const sel = $("#ticker-select");
  const tickers = [...new Set([...liveState.ticks.map(t=>t.ticker), ...liveState.markets.map(m=>m.ticker)])];
  if (sel) { const cur = sel.value; sel.innerHTML = `<option value="">All tickers</option>` + tickers.map(t=>`<option ${t===cur?"selected":""}>${esc(t)}</option>`).join(""); }
  const tb = $("#market-rows");
  if (tb) { tb.innerHTML = "";
    if (!liveState.markets.length) tb.appendChild(emptyRow(5, "No mapped markets polled yet — see data/kalshi_series_map.json"));
    for (const m of liveState.markets) {
      const res = m.result ? `<span class="badge ${m.result==="yes"?"":"bad"}">Resolved ${esc(m.result.toUpperCase())}</span>` : `<span class="badge warn">Open · unresolved</span>`;
      const tr = document.createElement("tr");
      tr.innerHTML = `<td><b>${esc(m.ticker)}</b><br><span class="small">${esc(m.title ?? "")} ${esc(m.subtitle ?? "")}</span></td>
        <td>${esc(m.status ?? "—")}<br>${res}</td><td>$${fmt(parseFloat(m.yes_bid),2)} / $${fmt(parseFloat(m.yes_ask),2)}</td>
        <td>${esc(m.volume ?? "—")}</td><td><a href="https://external-api.demo.kalshi.co/trade-api/v2">Demo API</a> · <a href="https://pro.kalshi.com/canvas">Pro Canvas</a></td>`;
      tb.appendChild(tr);
    } }
  const book = $("#book-rows");
  if (book) { book.innerHTML = "";
    const m = liveState.markets.find(x=>x.ticker===liveState.ticker) || liveState.markets[0];
    const yes = m?.book?.yes_bids || [], no = m?.book?.no_bids || [];
    if (!yes.length && !no.length) book.appendChild(emptyRow(3, "Order book unavailable — no mapped market snapshot yet"));
    const rows = Math.max(yes.length, no.length);
    for (let i=rows-1;i>=0;i--) { const tr=document.createElement("tr");
      tr.innerHTML = `<td>${yes[i]?("$"+yes[i][0]+" · "+yes[i][1]):"—"}</td><td>${no[i]?("$"+no[i][0]+" · "+no[i][1]):"—"}</td><td>${(yes[i]&&no[i])?"$"+(1-parseFloat(no[i][0])).toFixed(2):"—"}</td>`; book.appendChild(tr); } }
  const jl = $("#jump-list");
  if (jl) jl.innerHTML = liveState.jumps.length ? liveState.jumps.slice(-10).reverse().map(j=>`<li><b>${esc(j.ticker)}</b> $${j.from} → $${j.to} (${j.delta>0?"+":""}${j.delta}) at ${esc(j.at)} — <a href="https://pro.kalshi.com/canvas">check Pro Canvas context</a> <span class="small">(context only, causation not claimed)</span></li>`).join("") : `<li><span class="tag warn">No ≥$0.10 jumps detected yet</span></li>`;
  drawChart();
}

async function renderSlate() {
  const tb = $("#slate-rows"); if (!tb) return;
  const [res, q] = await Promise.all([getJSON("data/results.json"), getJSON("data/quarter_scores.json")]);
  if (!res?.rows?.length) { tb.appendChild(emptyRow(5, "No verified finals yet — results appear only after official final scores verify")); return; }
  for (const g of res.rows.slice(-50).reverse()) {
    const qs = q?.quarters?.[g.game_id];
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${esc(g.date)}</td><td>${esc(g.away)} @ ${esc(g.home)}</td>
      <td><b>${fmt(g.away_pts,0)} – ${fmt(g.home_pts,0)}</b> <span class="badge">FINAL</span></td>
      <td class="small">${qs ? esc(JSON.stringify(qs)) : "— (not fetched)"}</td>
      <td><a href="https://www.nba.com/stats">NBA Stats</a></td>`;
    tb.appendChild(tr);
  }
}

async function renderInjuries() {
  const tb = $("#inj-rows"); if (!tb) return;
  const man = await getJSON("data/manifest.json");
  const list = man?.injuries || [];
  const banner = $("#injury-banner");
  if (banner) { const last = list[list.length-1];
    banner.innerHTML = last ? `Latest report revision: <b>${esc(last.report_revision_time)}</b> · Retrieved: <b>${esc(last.retrieved_at)}</b> · File: <code class="hash">${esc(last.file)}</code> · SHA256 <code class="hash">${esc((last.sha256||"").slice(0,16))}…</code>`
      : `No official injury PDF archived yet — revision and retrieval times will appear here. Source: <a href="https://official.nba.com/nba-injury-report/">NBA Official Injury Report</a>`; }
  if (!list.length) { tb.appendChild(emptyRow(4, "No reports archived yet")); return; }
  for (const m of list.slice(-30)) {
    const tr = document.createElement("tr");
    const mentions = (m.mentions||[]).slice(0,3).map(x=>`${esc(x.status)}: …${esc(x.context||"")}`).join("<br>");
    tr.innerHTML = `<td>${esc(m.report_revision_time)}<br><span class="small">${esc(m.retrieved_at)}</span></td>
      <td><code class="hash">${esc(m.file)}</code><br><span class="small">SHA256 ${esc((m.sha256||"").slice(0,12))}… · ${m.bytes ?? "—"} bytes</span></td>
      <td class="small">${mentions || "—"}</td><td><a href="${esc(m.url)}">Official PDF</a></td>`;
    tb.appendChild(tr);
  }
}

async function renderStrategy() {
  const gl = $("#gate-list"); const bt = $("#backtest-note");
  const s = await getJSON("data/status.json");
  if (gl && s?.gates) gl.innerHTML = s.gates.gates.map(g=>`<li>${g.pass?"✅":"🔒"} <b>${esc(g.gate)}</b> — ${esc(g.detail)}</li>`).join("");
  const rep = await getJSON("data/backtest_report.json");
  if (bt && rep) bt.innerHTML = `<span class="badge warn">${esc(rep.data_basis || "Backtest report")}</span><br>Model log-loss ${fmt(rep.evaluation?.logloss_model,4)} vs market ${fmt(rep.evaluation?.logloss_market,4)} · n=${rep.evaluation?.n ?? "—"} · net PnL ${fmt(rep.evaluation?.net_pnl,2)}. ${esc(rep.warning || "")}`;
}

async function renderPortfolio() {
  const el = $("#portfolio-summary"); if (!el) return;
  const p = await getJSON("data/paper.json");
  if (!p) { el.textContent = "paper.json unreachable"; return; }
  el.innerHTML = `Balance <b>$${fmt(p.balance,2)}</b> · Settled trades: <b>${(p.trades||[]).filter(t=>t.status==="settled").length}</b> · Open: <b>${(p.trades||[]).filter(t=>t.status==="open").length}</b><br><span class="small">${esc(p.note || "")}</span>`;
  const tb = $("#trade-rows");
  if (tb) { if (!(p.trades||[]).length) tb.appendChild(emptyRow(5, "No paper trades yet — bet surface locked until gates pass")); }
  const cv = $("#equity-chart");
  if (cv && p.summary?.equity_path?.length > 1) { /* equity path drawn when trades exist */ }
}

document.addEventListener("DOMContentLoaded", () => {
  renderHome(); renderProjection(); renderPicks(); renderSlate(); renderInjuries(); renderStrategy(); renderPortfolio(); renderLive();
  const sel = $("#ticker-select");
  if (sel) sel.addEventListener("change", () => { liveState.ticker = sel.value || null; renderLive(); });
  $$("#window-controls button").forEach((b,i)=> b.addEventListener("click", () => { $$("#window-controls button").forEach(x=>x.classList.remove("active")); b.classList.add("active"); liveState.windowMs = WINDOWS[i].ms; drawChart(); }));
  if ($("#live-wrap")) setInterval(renderLive, 5000);  // live polling of ticks/snapshot (written by GitHub Actions poller)
  window.addEventListener("resize", drawChart);
});
