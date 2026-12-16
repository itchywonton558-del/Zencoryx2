/* Live Kalshi dashboard. Reads committed JSON written by scripts/run_job.py.
   No credentials are used in the browser. Refreshes every 60 s. */
(function () {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const usd = (x) => (x == null || isNaN(x)) ? "—" : "$" + Number(x).toFixed(2);
  const pct = (x) => (x == null || isNaN(x)) ? "—" : (Number(x) * 100).toFixed(0) + "¢";
  let snaps = [], latest = {}, books = {}, moves = [], resolved = [], status = {};

  async function getJSON(p) { try { const r = await fetch(p + "?t=" + Date.now()); return r.ok ? r.json() : null; } catch (e) { return null; } }
  async function getText(p) { try { const r = await fetch(p + "?t=" + Date.now()); return r.ok ? r.text() : ""; } catch (e) { return ""; } }

  async function load() {
    status = (await getJSON("data/status.json")) || {};
    latest = (await getJSON("data/kalshi/markets_latest.json")) || {markets: []};
    books = ((await getJSON("data/kalshi/orderbooks_latest.json")) || {books: {}}).books;
    moves = ((await getJSON("data/kalshi/moves.json")) || {moves: []}).moves;
    const rtxt = await getText("data/kalshi/resolutions.jsonl");
    resolved = rtxt.split("\n").filter(Boolean).map((l) => JSON.parse(l));
    const stxt = await getText("data/kalshi/snapshots.jsonl");
    snaps = stxt.split("\n").filter(Boolean).map((l) => JSON.parse(l));
    render();
  }

  function render() {
    const k = status.kalshi || {};
    $("status").innerHTML = `<h2>Feed status</h2><p>State: <strong>${esc((k.state || "not run").toUpperCase())}</strong>
      ${k.reason ? " · " + esc(k.reason) : ""} · Last job run (UTC): <strong>${esc(status.generated_at || "never")}</strong>
      · Markets in view: <strong>${(latest.markets || []).length}</strong> · Snapshots: <strong>${snaps.length}</strong></p>`;
    renderSelect();
    renderChart();
    renderLiquidity();
    renderMarkets();
    renderMoves();
    renderResolved();
  }

  function tickerList() {
    const t = new Set([...(latest.markets || []).map((m) => m.ticker), ...snaps.map((s) => s.ticker)]);
    return [...t].filter(Boolean).sort();
  }

  function renderSelect() {
    const sel = $("ticker");
    const prev = sel.value;
    const list = tickerList();
    sel.innerHTML = list.length ? list.map((t) => `<option value="${esc(t)}">${esc(t)}</option>`).join("")
      : '<option value="">No markets yet</option>';
    if (prev && list.includes(prev)) sel.value = prev;
  }

  function renderChart() {
    const t = $("ticker").value;
    const win = Number($("window").value);
    const now = Date.now();
    const pts = snaps.filter((s) => s.ticker === t && s.last != null)
      .map((s) => ({x: Date.parse(s.ts), y: s.last}))
      .filter((p) => win === 0 || now - p.x <= win * 1000);
    const box = $("chart");
    if (pts.length < 2) { box.innerHTML = '<p class="empty">Not enough snapshots for this window yet (need at least two).</p>'; return; }
    const W = 900, H = 320, P = 48;
    const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
    const x0 = Math.min(...xs), x1 = Math.max(...xs) || x0 + 1;
    const y0 = 0, y1 = 1;
    const X = (x) => P + (x - x0) / Math.max(1, x1 - x0) * (W - 2 * P);
    const Y = (y) => H - P - (y - y0) / (y1 - y0) * (H - 2 * P);
    const path = pts.map((p, i) => (i ? "L" : "M") + X(p.x).toFixed(1) + " " + Y(p.y).toFixed(1)).join(" ");
    const grid = [0, 0.25, 0.5, 0.75, 1].map((v) => `<line x1="${P}" x2="${W - P}" y1="${Y(v)}" y2="${Y(v)}" class="g"/><text x="6" y="${Y(v) + 4}" class="ax">$${v.toFixed(2)}</text>`).join("");
    const span = (x1 - x0) / 1000;
    const fmt = (ms) => new Date(ms).toISOString().replace("T", " ").slice(0, 19) + "Z";
    const moveDots = moves.filter((m) => m.ticker === t).map((m) => {
      const ts = Date.parse(m.ts);
      const p = pts.find((q) => q.x === ts);
      return p ? `<circle cx="${X(p.x)}" cy="${Y(p.y)}" r="5" class="mv"><title>${esc(m.change)} at ${esc(m.ts)} — UNATTRIBUTED</title></circle>` : "";
    }).join("");
    box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Contract price over time">${grid}
      <path d="${path}" class="line"/>${moveDots}
      <text x="${P}" y="${H - 10}" class="ax">${esc(fmt(x0))}</text>
      <text x="${W - P}" y="${H - 10}" text-anchor="end" class="ax">${esc(fmt(x1))}</text>
      <text x="${W / 2}" y="${H - 10}" text-anchor="middle" class="ax">time (UTC) · span ${span.toFixed(0)} s</text></svg>
      <p class="fine">Y axis: YES contract price (last trade), $0 to $1. Red dots mark moves of $0.10 or more (unattributed).</p>`;
  }

  function renderLiquidity() {
    const t = $("ticker").value;
    const b = books[t];
    if (!b) { $("liq").innerHTML = '<p class="empty">No order book captured for this market yet.</p>'; return; }
    const lvl = (arr) => arr.length ? arr.map((l) => `<tr><td>${usd(l.price)}</td><td>${Number(l.contracts).toFixed(0)}</td></tr>`).join("")
      : '<tr><td colspan="2" class="empty">none</td></tr>';
    $("liq").innerHTML = `<p>Best YES bid <strong>${usd(b.best_yes_bid)}</strong> · Best YES ask <strong>${usd(b.best_yes_ask)}</strong>
      · Spread <strong>${b.spread == null ? "—" : usd(b.spread)}</strong></p>
      <div class="two"><div><h3>YES bids (buyers)</h3><table><thead><tr><th>Price</th><th>Contracts</th></tr></thead><tbody>${lvl(b.yes_bid_depth)}</tbody></table></div>
      <div><h3>YES asks (sellers)</h3><table><thead><tr><th>Price</th><th>Contracts</th></tr></thead><tbody>${lvl(b.yes_ask_depth)}</tbody></table></div></div>
      <p class="fine">Asks are derived from NO bids (a NO bid at X is a YES ask at 1−X), per Kalshi order-book docs.</p>`;
  }

  function renderMarkets() {
    const ms = latest.markets || [];
    if (!ms.length) { $("markets").innerHTML = '<p class="empty">No live markets captured yet. The scheduled job writes this table.</p>'; return; }
    const groups = {};
    ms.forEach((m) => { const g = (m.ticker || "").split("-")[0] || "other"; (groups[g] = groups[g] || []).push(m); });
    $("markets").innerHTML = Object.keys(groups).sort().map((g) => `<h3>${esc(g)}</h3>
      <div class="tablewrap"><table><thead><tr><th>Ticker</th><th>Title</th><th>Last</th><th>Bid</th><th>Ask</th><th>Book bid</th><th>Book ask</th><th>Volume</th><th>Status</th><th>Source</th></tr></thead><tbody>
      ${groups[g].map((m) => `<tr data-t="${esc(m.ticker)}"><td><button class="link" data-t="${esc(m.ticker)}">${esc(m.ticker)}</button></td><td>${esc(m.title)}</td>
      <td>${usd(m.last)}</td><td>${usd(m.yes_bid)}</td><td>${usd(m.yes_ask)}</td><td>${usd(m.best_yes_bid_book)}</td><td>${usd(m.best_yes_ask_book)}</td>
      <td>${m.volume == null ? "—" : Number(m.volume).toFixed(0)}</td><td>${esc(m.status)}</td></tr>`).join("")}
      </tbody></table></div>`).join("") +
      `<p class="fine">Source: Kalshi REST <code>GET /markets</code> and <code>GET /markets/{ticker}/orderbook</code> (docs: docs.kalshi.com/api-reference/market/get-market). Click a ticker to chart it.</p>`;
    document.querySelectorAll("button.link[data-t]").forEach((b) => b.addEventListener("click", () => { $("ticker").value = b.dataset.t; render(); }));
  }

  function renderMoves() {
    const rows = moves.slice(-100).reverse().map((m) => `<tr><td>${esc(m.ts)}</td><td>${esc(m.ticker)}</td><td>${usd(m.from)}</td><td>${usd(m.to)}</td>
      <td>${m.change > 0 ? "+" : ""}${usd(m.change)}</td><td><span class="chip warn">UNATTRIBUTED</span></td></tr>`).join("");
    $("moves").innerHTML = rows ? `<div class="tablewrap"><table><thead><tr><th>Time (UTC)</th><th>Ticker</th><th>From</th><th>To</th><th>Change</th><th>Cause</th></tr></thead><tbody>${rows}</tbody></table></div>`
      : '<p class="empty">No move of $0.10 or more recorded yet.</p>';
  }

  function renderResolved() {
    const rows = resolved.slice(-200).reverse().map((r) => `<tr><td>${esc(r.ticker)}</td><td>${esc(r.title)}</td>
      <td><span class="chip ${r.result === "yes" ? "ok" : "warn"}">${esc(r.result).toUpperCase()}</span></td><td>${esc(r.close_time)}</td><td>${esc(r.settled_seen_at)}</td></tr>`).join("");
    $("resolved").innerHTML = rows ? `<div class="tablewrap"><table><thead><tr><th>Ticker</th><th>Title</th><th>Result</th><th>Close time</th><th>Seen (UTC)</th></tr></thead><tbody>${rows}</tbody></table></div>`
      : '<p class="empty">No resolved markets captured yet. A market appears here only with an official YES or NO result.</p>';
  }

  $("ticker").addEventListener("change", render);
  $("window").addEventListener("change", render);
  load();
  setInterval(load, 60000);
})();
