"use strict";
/* Dashboard: live.json polling + price chart windows + depth + events. */
const state = { ticker: null, windowSec: 3600, live: null, timer: null };

async function loadLive() {
  try {
    const r = await fetch("data/live.json?ts=" + Date.now());
    state.live = await r.json();
  } catch (e) {
    document.getElementById("live-status").innerHTML =
      '<span class="badge badge-bad">live.json unavailable</span>';
    return;
  }
  renderStatus();
  renderTopics();
  renderTrending();
  renderSharp();
  if (!state.ticker) {
    const first = Object.keys(state.live.detail || {})[0];
    if (first) state.ticker = first;
    const sel = document.getElementById("market-select");
    sel.innerHTML = "";
    Object.entries(state.live.topics || {}).forEach(([topic, ms]) => {
      const g = document.createElement("optgroup");
      g.label = topic;
      ms.forEach(m => {
        const o = document.createElement("option");
        o.value = m.ticker; o.textContent = `${m.title} (${m.ticker})`;
        g.appendChild(o);
      });
      sel.appendChild(g);
    });
    if (state.ticker) sel.value = state.ticker;
    sel.onchange = () => { state.ticker = sel.value; renderChart(); };
  }
  renderChart();
  renderDepth();
}

function renderStatus() {
  const l = state.live;
  const sim = l.simulated;
  document.getElementById("live-status").innerHTML =
    `<span class="badge ${sim ? "badge-sim" : "badge-ok"}">` +
    `${sim ? "SIMULATED FEED" : "LIVE KALSHI"}</span> ` +
    `<span class="muted small">generated ${l.generated_at} · ` +
    `<a href="${l.source_docs}" target="_blank" rel="noopener">source docs</a> · ` +
    `<a href="${l.canvas}" target="_blank" rel="noopener">Kalshi Canvas</a></span>`;
}

function windowLabel() {
  const s = state.windowSec;
  if (s <= 900) return "sec";
  if (s <= 21600) return "min";
  return "hour";
}

function renderChart() {
  const d = (state.live && state.live.detail || {})[state.ticker];
  const canvas = document.getElementById("price-chart");
  if (!d) { drawPriceChart(canvas, []); return; }
  const now = Math.floor(Date.now() / 1000);
  const start = now - state.windowSec;
  let series = d.candles.filter(c => c.ts >= start).map(c => ({ t: c.ts, p: c.price / 100 }));
  if (series.length < 2) series = d.candles.slice(-20).map(c => ({ t: c.ts, p: c.price / 100 }));
  drawPriceChart(canvas, series);
  document.getElementById("chart-title").innerHTML =
    `${d.title || state.ticker} · price · window ${fmtWin(state.windowSec)} ` +
    `<span class="muted small">(x-axis ${windowLabel()} granularity · orange dots = ≥$0.10 jumps)</span>`;
}

function fmtWin(s) {
  if (s < 3600) return (s / 60) + "m";
  if (s < 86400) return (s / 3600) + "h";
  return (s / 86400) + "d";
}

function renderDepth() {
  const d = (state.live && state.live.detail || {})[state.ticker];
  const canvas = document.getElementById("depth-chart");
  if (!d) { drawDepthChart(canvas, [], []); return; }
  drawDepthChart(canvas, d.book.bids, d.book.asks);
  const bid = d.book.bids[0], ask = d.book.asks[0];
  document.getElementById("depth-title").innerHTML =
    `Liquidity · ${d.title || state.ticker} ` +
    `<span class="muted small">best bid ${bid ? bid[0] + "¢" : "—"} × ${bid ? bid[1] : "—"} · ` +
    `best ask ${ask ? ask[0] + "¢" : "—"} × ${ask ? ask[1] : "—"}</span>`;
}

function renderTopics() {
  const box = document.getElementById("topics");
  box.innerHTML = "";
  Object.entries(state.live.topics || {}).forEach(([topic, ms]) => {
    const div = document.createElement("div");
    div.className = "topic-block";
    const isProps = topic.includes("PROPS");
    div.innerHTML =
      `<h3><span>${topic} ` +
      `<span class="badge ${isProps ? "badge-warn" : "badge-ok"}">` +
      `${isProps ? "player props" : "game markets"}</span></span>` +
      `<span class="muted small">${ms.length} markets</span></h3>` +
      `<div class="table-wrap"><table class="data"><thead><tr>` +
      `<th>Market</th><th>Bid</th><th>Ask</th><th>Last</th><th>Vol</th>` +
      `<th>Open int.</th><th>Link</th></tr></thead><tbody>` +
      ms.map(m => `<tr><td>${m.title}<br><code>${m.ticker}</code></td>` +
        `<td>${(m.yes_bid / 100).toFixed(2)}</td>` +
        `<td>${(m.yes_ask / 100).toFixed(2)}</td>` +
        `<td>${(m.last_price / 100).toFixed(2)}</td>` +
        `<td>${m.volume}</td><td>${m.open_interest}</td>` +
        `<td><a href="https://pro.kalshi.com/canvas" target="_blank" ` +
        `rel="noopener">Canvas</a></td></tr>`).join("") +
      `</tbody></table></div>`;
    box.appendChild(div);
  });
}

function renderTrending() {
  const rows = (state.live.trending || []).map(e =>
    `<tr><td>${e.title}</td><td><code>${e.event_ticker}</code></td>` +
    `<td>${e.status}</td><td>${e.n_markets}</td>` +
    `<td><a href="https://pro.kalshi.com/canvas" target="_blank" ` +
    `rel="noopener">Canvas</a></td></tr>`).join("");
  document.getElementById("trending").innerHTML =
    `<table class="data"><thead><tr><th>Event</th><th>Ticker</th>` +
    `<th>Status</th><th>Markets</th><th>Link</th></tr></thead>` +
    `<tbody>${rows || '<tr><td colspan="5" class="muted">none</td></tr>'}</tbody></table>`;
}

function renderSharp() {
  const rows = (state.live.sharp_moves || []).map(m => {
    const when = new Date(m.ts * 1000).toLocaleString();
    const dir = m.delta > 0 ? "▲" : "▼";
    return `<tr><td>${when}</td><td>${m.market_title}<br>` +
      `<code>${m.ticker}</code></td><td>${m.topic}</td>` +
      `<td>${(m.from_price).toFixed(2)} → ${(m.to_price).toFixed(2)}</td>` +
      `<td style="color:${m.delta > 0 ? "#2fbf71" : "#e5484d"}">` +
      `${dir} ${Math.abs(m.delta).toFixed(2)}</td>` +
      `<td><a href="${state.live.news_reference}" target="_blank" ` +
      `rel="noopener">NBA news</a> · <a href="${state.live.canvas}" ` +
      `target="_blank" rel="noopener">Canvas</a></td>` +
      `<td><span class="badge badge-warn">UNVERIFIED</span> ` +
      `<span class="muted small">cause needs manual review</span></td></tr>`;
  }).join("");
  document.getElementById("sharp").innerHTML =
    `<table class="data"><thead><tr><th>Time</th><th>Market</th><th>Topic</th>` +
    `<th>From → To</th><th>Δ (≥ $0.10)</th><th>Reference links</th>` +
    `<th>Cause</th></tr></thead><tbody>` +
    `${rows || '<tr><td colspan="7" class="muted">no ≥$0.10 moves in window</td></tr>'}</tbody></table>`;
}

function setWindow(sec, btn) {
  state.windowSec = sec;
  document.querySelectorAll("button.seg").forEach(b => b.classList.remove("active"));
  btn.classList.add("active");
  renderChart();
}

document.addEventListener("DOMContentLoaded", () => {
  loadLive();
  state.timer = setInterval(loadLive, 30000); // 30s poll; see Suggestions for WS
});
