/* Relay Snapshot renderer (session arena/5923f2e2-zencoryx2).
 * Reads committed data/relay/*.json + data/relay/history/*.json; optionally
 * live-refreshes relay health (CORS allows github.io origin in vercel/api/_lib.js).
 * No external scripts. Every table row carries a source link or is marked
 * as an explicit no-data row. */
'use strict';

const RELAY = 'https://zencoryx2-demo-relay.vercel.app/api/demo';
const DATA = '../data/relay';

const esc = (s) => String(s == null ? '' : s)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;');
const usd = (c) => c == null ? '—' : '$' + (c / 100).toFixed(2);
const px = (v) => v == null ? '—' : Number(v).toFixed(2);
const when = (ts) => ts ? String(ts).replace('T', ' ').replace(/\.\d+Z$/, 'Z') : '—';

/* Tolerant timestamp parse: ISO (2026-12-16T17:21:42Z) and compact
 * (20261216T172142Z, used by demo-exec harvests) -> epoch ms or NaN. */
function parseTs(ts) {
  if (ts == null) return NaN;
  const s = String(ts);
  const m = /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z?$/.exec(s);
  if (m) return Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]);
  return Date.parse(s);
}

function badge(el, text, cls) {
  const b = document.getElementById(el);
  if (!b) return;
  b.textContent = text;
  b.className = 'badge' + (cls ? ' ' + cls : '');
}

function card(k, v, sm) {
  return `<div class="card"><div class="k">${esc(k)}</div>` +
         `<div class="v${sm ? ' sm' : ''}">${v}</div></div>`;
}

async function getJson(url) {
  const r = await fetch(url, { cache: 'no-store' });
  if (!r.ok) throw new Error(`${url} -> HTTP ${r.status}`);
  return r.json();
}

/* ---------- health ---------- */
function renderHealth(snap, live) {
  const h = live || snap.relay_health || {};
  const ok = h.ok === true;
  badge('health-badge', ok ? 'OK' : 'DEGRADED', ok ? 'ok' : 'err');
  document.getElementById('health-cards').innerHTML = [
    card('Relay status', ok ? 'ok' : esc(h.error || 'unknown'), !ok),
    card('Environment', esc(h.environment || '—'), true),
    card('Key configured', h.key_configured ? 'yes' : 'no'),
    card('Demo trades enabled', h.trades_enabled ? 'yes' : 'no'),
    card('Markets in snapshot', esc(snap.market_count)),
    card('Snapshot built', esc(when(snap.generated_at)), true),
  ].join('');
  const docs = 'https://docs.kalshi.com/getting_started/api_environments';
  document.getElementById('health-note').innerHTML =
    `Source: <a href="${RELAY}?action=health">relay health endpoint</a> · ` +
    `base <code>${esc(h.base_url || '—')}</code> · ` +
    `<a href="${docs}">API environments (official)</a>` +
    (live ? ' · <strong>live-refreshed in your browser</strong>' : '');
}

async function liveHealth() {
  try {
    const r = await fetch(`${RELAY}?action=health`, { cache: 'no-store' });
    if (r.ok) return await r.json();
  } catch (e) { /* fall back to committed snapshot */ }
  return null;
}

/* ---------- jumps ---------- */
function renderJumps(snap) {
  const jumps = snap.jumps_since_previous || [];
  const stale = snap.jumps_are_stale;
  badge('jump-badge', jumps.length
    ? `${jumps.length} jump${jumps.length > 1 ? 's' : ''}${stale ? ' (stale)' : ''}`
    : 'none', jumps.length ? 'warn' : 'ok');
  const host = document.getElementById('jump-table');
  if (!jumps.length) {
    host.innerHTML = '<p class="empty">No ≥$0.10 moves between the last two ' +
      'snapshots (explicit no-data row — not an assertion that prices were flat).</p>';
    return;
  }
  const rows = jumps.map((j) => {
    const game = j.nba_game_url
      ? `<a href="${esc(j.nba_game_url)}">official game page</a>`
      : `<a href="${esc(j.nba_date_url || '#')}">NBA slate ${esc((j.nba_date_url || '').split('=').pop() || '')}</a>`;
    const delta = (j.delta > 0 ? '+' : '') + j.delta.toFixed(2);
    return `<tr class="jump-${esc(j.direction)}">` +
      `<td>${esc(when(j.detected_at))}</td>` +
      `<td><a href="https://external-api.demo.kalshi.co/trade-api/v2/markets/${encodeURIComponent(j.ticker)}">${esc(j.ticker)}</a></td>` +
      `<td>${esc(j.title || '')}</td>` +
      `<td class="num">${px(j.prev_price)}</td>` +
      `<td class="num">${px(j.price)}</td>` +
      `<td class="num delta">${delta}</td>` +
      `<td>${game}</td>` +
      `<td>${esc(j.close_time || '—')}</td></tr>`;
  }).join('');
  host.innerHTML = '<div class="table-wrap"><table class="data"><thead><tr>' +
    '<th>Detected (UTC)</th><th>Ticker</th><th>Market</th>' +
    '<th class="num">Prev</th><th class="num">Now</th><th class="num">Δ</th>' +
    '<th>Cause (official link)</th><th>Close time</th>' +
    '</tr></thead><tbody>' + rows + '</tbody></table></div>' +
    (stale ? '<p class="empty">jumps_are_stale: no new snapshot jump this cycle; ' +
      'showing the previous detection set.</p>' : '');
}

/* ---------- performance ---------- */
function renderPerformance(perf) {
  const placed = perf.orders_placed || [];
  const errors = perf.fetch_errors || [];
  const placedOk = placed.length;
  badge('perf-badge', placedOk ? `${placedOk} order(s) filled` : 'no fills yet',
    placedOk ? 'ok' : '');
  document.getElementById('perf-cards').innerHTML = [
    card('Harvest runs', esc(perf.runs)),
    card('Orders filled', esc(placedOk)),
    card('Rejected', esc((perf.orders_rejected || []).length)),
    card('Latest balance', usd(perf.latest_balance_cents)),
    card('Mode', esc((perf.engine_performance || {}).mode || 'demo/simulated'), true),
    card('Built', esc(when(perf.generated_at)), true),
  ].join('');

  const oHost = document.getElementById('orders-table');
  if (!placed.length) {
    oHost.innerHTML = '<p class="empty">No demo orders filled yet (explicit ' +
      'no-data row). The execution loop and its gates are documented on ' +
      '<a href="../demo/index.html">demo/index.html</a>.</p>';
  } else {
    const rows = placed.slice().reverse().map((o) =>
      `<tr><td>${esc(when(o.ts))}</td>` +
      `<td>${esc(o.ticker)}</td><td>${esc(o.strategy || '—')}</td>` +
      `<td>${esc(o.side || '—')}</td>` +
      `<td class="num">${esc(o.fill_count || '—')}</td>` +
      `<td class="num">${esc(o.average_fill_price || '—')}</td>` +
      `<td class="num">${o.estimated_fee_usd != null ? '$' + Number(o.estimated_fee_usd).toFixed(2) : '—'}</td>` +
      `<td><a href="../${esc(o.source_file || '#')}">harvest</a></td>` +
      `<td class="mono">${esc((o.order_id || '').slice(0, 8))}</td></tr>`).join('');
    oHost.innerHTML = '<div class="table-wrap"><table class="data"><thead><tr>' +
      '<th>Placed (UTC)</th><th>Ticker</th><th>Strategy</th><th>Side</th>' +
      '<th class="num">Filled</th><th class="num">Avg px</th>' +
      '<th class="num">Fee est.</th><th>Source</th><th>Order</th>' +
      '</tr></thead><tbody>' + rows + '</tbody></table></div>';
  }

  const eHost = document.getElementById('errors-table');
  if (!errors.length) {
    eHost.innerHTML = '<p class="empty">No relay fetch errors in the last harvests.</p>';
  } else {
    const rows = errors.slice().reverse().map((e) =>
      `<tr><td>${esc(when(e.ts))}</td><td class="num">${esc(e.http_status)}</td>` +
      `<td>${esc(e.detail)}</td>` +
      `<td><a href="../${esc(e.source_file || '#')}">harvest</a></td></tr>`).join('');
    eHost.innerHTML = '<div class="table-wrap"><table class="data"><thead><tr>' +
      '<th>At (UTC)</th><th class="num">HTTP</th><th>Detail</th><th>Source</th>' +
      '</tr></thead><tbody>' + rows + '</tbody></table></div>';
  }
  renderBalance(perf.balance_series || []);
}

/* ---------- SVG line chart helper (X: time, Y: value) ---------- */
function lineChart(points, opts) {
  const w = 720, h = 200, pad = { l: 56, r: 12, t: 12, b: 34 };
  points = (points || []).filter((p) => Number.isFinite(p.x) && Number.isFinite(p.y));
  if (!points.length) return '<p class="empty">No data points yet.</p>';
  const xs = points.map((p) => p.x), ys = points.map((p) => p.y);
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  const y0 = Math.min(...ys), y1 = Math.max(...ys);
  const sx = (v) => pad.l + (x1 === x0 ? 0.5 : (v - x0) / (x1 - x0)) * (w - pad.l - pad.r);
  const sy = (v) => h - pad.b - (y1 === y0 ? 0.5 : (v - y0) / (y1 - y0)) * (h - pad.t - pad.b);
  const path = points.map((p, i) =>
    (i ? 'L' : 'M') + sx(p.x).toFixed(1) + ' ' + sy(p.y).toFixed(1)).join(' ');
  const ticks = 4, yTicks = [];
  for (let i = 0; i <= ticks; i++) {
    const v = y0 + (y1 - y0) * i / ticks;
    yTicks.push(`<line x1="${pad.l}" x2="${w - pad.r}" y1="${sy(v).toFixed(1)}" y2="${sy(v).toFixed(1)}" stroke="#e2e8f0"/>` +
      `<text x="${pad.l - 6}" y="${(sy(v) + 4).toFixed(1)}" text-anchor="end" font-size="10" fill="#6b7280">${esc(opts.fmtY(v))}</text>`);
  }
  const t0 = new Date(x0), t1 = new Date(x1);
  const fmtT = (d) => d.toISOString().slice(5, 16).replace('T', ' ');
  return `<svg viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" role="img" aria-label="${esc(opts.aria)}">` +
    yTicks.join('') +
    `<path d="${path}" fill="none" stroke="${opts.color || '#0f4c81'}" stroke-width="2"/>` +
    points.map((p) => `<circle cx="${sx(p.x).toFixed(1)}" cy="${sy(p.y).toFixed(1)}" r="2.5" fill="${opts.color || '#0f4c81'}"><title>${esc(opts.fmtP(p))}</title></circle>`).join('') +
    `<text x="${pad.l}" y="${h - 10}" font-size="10" fill="#6b7280">${esc(fmtT(t0))} UTC</text>` +
    `<text x="${w - pad.r}" y="${h - 10}" text-anchor="end" font-size="10" fill="#6b7280">${esc(fmtT(t1))} UTC</text>` +
    `</svg><p class="chart-legend">${esc(opts.legend)}</p>`;
}

function renderBalance(series) {
  const host = document.getElementById('balance-chart');
  if (!series.length) {
    host.innerHTML = '<p class="empty">No balance points yet.</p>';
    return;
  }
  const pts = series.map((s) => ({ x: parseTs(s.ts), y: s.balance_cents, ts: s.ts }))
    .filter((p) => Number.isFinite(p.x));
  host.innerHTML = lineChart(pts, {
    aria: 'Demo account balance over time',
    fmtY: (v) => '$' + (v / 100).toFixed(0),
    fmtP: (p) => `${p.ts}: $${(p.y / 100).toFixed(2)}`,
    legend: `X: harvest time (UTC) · Y: balance (USD) · n=${pts.length} · source: data/demo_exec/history`,
    color: '#0d6e4f',
  });
}

/* ---------- markets ---------- */
function renderMarkets(snap) {
  const rows = snap.markets || [];
  badge('mkt-badge', `${rows.length} market${rows.length === 1 ? '' : 's'}`);
  const host = document.getElementById('markets-table');
  if (!rows.length) {
    host.innerHTML = '<p class="empty">Snapshot contains no open KXNBAGAME markets.</p>';
    return;
  }
  const body = rows.map((m) =>
    `<tr><td><a href="https://external-api.demo.kalshi.co/trade-api/v2/markets/${encodeURIComponent(m.ticker)}">${esc(m.ticker)}</a></td>` +
    `<td>${esc(m.title || '')}</td>` +
    `<td class="num">${px(m.yes_bid)}</td><td class="num">${px(m.yes_ask)}</td>` +
    `<td class="num">${px(m.spread)}</td>` +
    `<td class="num">${m.depth == null ? '—' : m.depth.toFixed(0)}</td>` +
    `<td class="num">${px(m.last_price)}</td>` +
    `<td class="num">${m.volume_24h == null ? '—' : m.volume_24h.toFixed(0)}</td>` +
    `<td>${esc(when(m.updated_time))}</td></tr>`).join('');
  host.innerHTML = '<div class="table-wrap"><table class="data"><thead><tr>' +
    '<th>Ticker</th><th>Market</th><th class="num">Bid</th><th class="num">Ask</th>' +
    '<th class="num">Spread</th><th class="num">Depth</th><th class="num">Last</th>' +
    '<th class="num">Vol 24h</th><th>Updated (UTC)</th>' +
    '</tr></thead><tbody>' + body + '</tbody></table></div>';
}

/* ---------- price chart from history ---------- */
async function renderPriceChart() {
  const sel = document.getElementById('chart-ticker');
  const host = document.getElementById('price-chart');
  let files = [];
  try {
    files = (await getJson(`${DATA}/index.json`)).history_files || [];
  } catch (e) {
    host.innerHTML = `<p class="empty">history index unavailable: ${esc(e.message)}</p>`;
    return;
  }
  if (!files.length) {
    host.innerHTML = '<p class="empty">No history snapshots yet — the first ' +
      'relay-snapshot run creates them.</p>';
    badge('chart-badge', 'no history');
    return;
  }
  const snaps = await Promise.all(files.map((f) =>
    getJson(`${DATA}/history/${f}`).catch(() => null)));
  const valid = snaps.filter(Boolean);
  // ticker universe: union of prices across snapshots, sorted by presence
  const counts = new Map();
  for (const s of valid) for (const t of Object.keys(s.prices || {}))
    counts.set(t, (counts.get(t) || 0) + 1);
  const tickers = [...counts.entries()]
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .map((e) => e[0]);
  if (!tickers.length) {
    host.innerHTML = '<p class="empty">History snapshots contain no prices.</p>';
    return;
  }
  const keep = sel.value;
  sel.innerHTML = tickers.map((t) =>
    `<option value="${esc(t)}">${esc(t)}</option>`).join('');
  if (keep && tickers.includes(keep)) sel.value = keep;

  const draw = () => {
    const t = sel.value;
    const pts = [];
    for (const s of valid) {
      const v = (s.prices || {})[t];
      if (v != null) pts.push({ x: parseTs(s.ts), y: v, ts: s.ts });
    }
    pts.sort((a, b) => a.x - b.x);
    badge('chart-badge', `${pts.length} pts`);
    host.innerHTML = lineChart(pts, {
      aria: `Price history for ${t}`,
      fmtY: (v) => '$' + Number(v).toFixed(2),
      fmtP: (p) => `${p.ts}: $${p.y.toFixed(2)}`,
      legend: `X: snapshot time (30-min steps, UTC) · Y: last price (USD) · ` +
        `ticker ${t} · source: data/relay/history/*.json`,
      color: '#0f4c81',
    });
  };
  sel.onchange = draw;
  draw();
}

/* ---------- sources & limitations ---------- */
function renderSources(idx) {
  const d = (idx && idx.docs) || {};
  document.getElementById('sources-body').innerHTML = `
  <ul class="sources">
    <li>Relay health: <a href="${RELAY}?action=health">${RELAY}?action=health</a> (official Vercel relay, demo keys stay server-side)</li>
    <li>Markets: <a href="https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&amp;status=open">Kalshi DEMO /markets (KXNBAGAME, open)</a> — <a href="${esc(d.markets || 'https://docs.kalshi.com/api-reference/market/get-markets')}">API reference</a></li>
    <li>Orders: <a href="${esc(d.create_order_v2 || 'https://docs.kalshi.com/api-reference/orders/create-order-v2')}">Create Order (V2) — official docs</a> · <a href="${esc(d.fees || 'https://docs.kalshi.com/trading/fees')}">Fees</a> · <a href="${esc(d.api_environments || 'https://docs.kalshi.com/getting_started/api_environments')}">API environments</a></li>
    <li>Execution harvests (read-only): <a href="../data/demo_exec/latest.json">data/demo_exec/latest.json</a> · engine performance: <a href="../data/demo/latest.json">data/demo/latest.json</a></li>
    <li>Jump "cause" links: <a href="https://www.nba.com/games">NBA.com schedule</a> (game ids from the committed <code>nbaref/data/schedule.json</code> snapshot)</li>
    <li>Snapshot builder: <a href="../relay/build_snapshot.py">relay/build_snapshot.py</a> · workflow: <a href="https://github.com/itchywonton558-del/Zencoryx2/actions/workflows/relay-snapshot.yml">relay-snapshot.yml</a></li>
    <li>Strategy performance &amp; trade log: <a href="../demo/index.html">demo/index.html</a> · coordination: <a href="../COORDINATION.md">COORDINATION.md</a></li>
  </ul>
  <div class="limits"><strong>Limitations (manual review):</strong>
    <ul>
      <li><strong>DEMO only.</strong> All orders use the Kalshi demo environment — play money, no real funds, results are not indicative of live trading.</li>
      <li><strong>30-minute cadence.</strong> Jumps are detected between committed snapshots; a move up and back within one cycle is invisible. <code>jumps_are_stale</code> marks a reused detection set.</li>
      <li><strong>GitHub cron is unreliable repo-wide</strong> (0 <code>event=schedule</code> runs observed historically) — the workflow is also triggered by push/dispatch; freshness degrades until one fires.</li>
      <li><strong>Sandbox egress:</strong> the authoring sandbox cannot reach vercel.app/kalshi.co; snapshots are built on GitHub runners. Offline seed mode: <code>--health-file/--markets-file</code>.</li>
      <li><strong>Read-only over others' data:</strong> <code>data/demo_exec/**</code> and <code>data/demo/**</code> are produced by other sessions; this surface never writes them.</li>
      <li><strong>Connections:</strong> supabase / linear / notion / google docs / google sheets are disconnected in this session — see <a href="../connections.html">connections.html</a> for the full limitations table.</li>
      <li><strong>Depth</strong> is best-level only (top of book), not full-book depth.</li>
    </ul>
  </div>`;
}

/* ---------- boot ---------- */
async function boot() {
  try {
    const [idx, snap, perf] = await Promise.all([
      getJson(`${DATA}/index.json`),
      getJson(`${DATA}/snapshot.json`),
      getJson(`${DATA}/performance.json`),
    ]);
    document.getElementById('top-meta').textContent =
      `built ${snap.generated_at} · ${snap.market_count} markets · ` +
      `${idx.jump_count} jump(s) · ${idx.orders_placed_total} order(s)`;
    renderHealth(snap, null);
    renderJumps(snap);
    renderPerformance(perf);
    renderMarkets(snap);
    renderSources(idx);
    await renderPriceChart();
    const live = await liveHealth();
    if (live) renderHealth(snap, live);
    badge('health-badge', live && live.ok ? 'OK (live)' : undefined);
  } catch (e) {
    document.getElementById('top-meta').textContent = 'failed: ' + e.message;
    const b = document.getElementById('health-badge');
    b.textContent = 'ERROR'; b.className = 'badge err';
    document.getElementById('health-cards').innerHTML =
      `<p class="empty">Could not load committed snapshots: ${esc(e.message)}. ` +
      `Raw files: <a href="../data/relay/index.json">index.json</a>.</p>`;
  }
}

boot();
