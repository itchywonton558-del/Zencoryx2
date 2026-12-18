/* Mission dashboard renderer. Data: data/dashboard.json (built by
 * pipeline/build.py from committed official snapshots + optional CI live
 * snapshot). No external scripts, no secrets, no order placement from the
 * browser. Polls every 30s when enabled (GitHub Pages data changes when
 * the scheduled Actions workflow commits a refresh). */
'use strict';
const $ = (s, r) => (r || document).querySelector(s);
const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
const esc = (v) => String(v == null ? '' : v).replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt$ = (v) => (v == null || v === '') ? '—' : '$' + Number(v).toFixed(2);
const fmtN = (v) => (v == null || v === '') ? '—' : Number(v).toLocaleString('en-US');
const fmtTs = (ts) => ts ? new Date(ts * 1000).toISOString().replace('T', ' ').slice(0, 19) + ' UTC' : '—';
const WINDOWS = [
  ['60s', 60], ['5m', 300], ['15m', 900], ['1h', 3600], ['6h', 21600], ['24h', 86400], ['All', null],
];

let DATA = null;
let selectedTicker = null;
let selectedWindow = 86400;
let polling = true;
let pollTimer = null;
let hoverPoint = null;

function tableRows(tbody, rowsHtml) { tbody.innerHTML = rowsHtml || '<tr><td colspan="12" class="small">None recorded yet.</td></tr>'; }

function renderSummary(d) {
  $('#exec-points').innerHTML = '<ul class="tight">' + (d.content.executive_summary_points || []).map(p => `<li>${esc(p)}</li>`).join('') + '</ul>';
  const publishable = Object.values(d.strategy_gates || {}).filter(g => g.publishable).length;
  const stale = (d.freshness || []).filter(f => !f.fresh_36h);
  const cards = [
    ['Markets tracked', fmtN(d.counts.markets), (d.topics || []).join(' · ')],
    ['Price history', fmtN(d.counts.price_points) + ' pts', fmtN(d.counts.tickers_with_price_history) + ' tickers'],
    ['Sharp moves ≥ $0.10', fmtN(d.counts.jumps_ge_0_10), 'cause UNVERIFIED by design'],
    ['Verified finals', fmtN(d.counts.verified_finals), 'quarters re-summed at build'],
    ['Paper trades', fmtN(d.counts.paper_open) + ' open', fmtN(d.counts.paper_settled) + ' settled · SIMULATED'],
    ['Bet surface', publishable ? 'OPEN' : 'LOCKED', publishable + ' publishable strateg' + (publishable === 1 ? 'y' : 'ies')],
  ];
  $('#stat-cards').innerHTML = cards.map(c => `<div class="card"><div class="k">${esc(c[0])}</div><div class="v">${esc(c[1])}</div><div class="n">${esc(c[2])}</div></div>`).join('');
  $('#data-asof').textContent = `Dashboard built ${d.meta.generated_at} · projection surface: ${d.meta.surface_projection} · bet surface: ${d.meta.surface_bet}`;
  $('#freshness-warn').innerHTML = stale.length
    ? `<div class="warnbox"><b>Freshness gate:</b> ${stale.length} source(s) older than 36h at build time (${stale.map(s => esc(s.label)).join('; ')}). Values from those sources are shown with their retrieved_at stamps — treat them as stale, not live.</div>` : '';
  $('#footer-meta').textContent = `Mission dashboard · built ${d.meta.generated_at} · ledger ${d.meta.ledger_verify.ok ? 'chain OK (' + d.meta.ledger_verify.entries + ' entries)' : 'CHAIN BROKEN'} · preregistration SHA-256 ${d.meta.preregistration_sha256.slice(0, 12)}…`;
}

function marketByTicker(d) { return Object.fromEntries((d.markets || []).map(m => [m.ticker, m])); }

function renderTickerSelect(d) {
  const sel = $('#ticker-select');
  const byTopic = {};
  (d.markets || []).forEach(m => { (byTopic[m.topic] = byTopic[m.topic] || []).push(m); });
  sel.innerHTML = Object.keys(byTopic).sort().map(topic =>
    `<optgroup label="${esc(topic)}">` + byTopic[topic].map(m =>
      `<option value="${esc(m.ticker)}">${esc(m.ticker)}${m.title ? ' — ' + esc(m.title) : ''}</option>`).join('') + '</optgroup>'
  ).join('');
  const hasTicker = Array.from(sel.options).some(o => o.value === selectedTicker);
  if (!selectedTicker || !hasTicker) {
    const firstSeries = (d.markets || [])[0];
    selectedTicker = firstSeries ? firstSeries.ticker : null;
  }
  if (selectedTicker) sel.value = selectedTicker;
}

function renderWindowButtons() {
  $('#window-buttons').innerHTML = WINDOWS.map(([label, secs]) =>
    `<button type="button" data-window="${secs == null ? '' : secs}" class="${String(selectedWindow) === String(secs) ? 'active' : ''}">${label}</button>`).join('');
  $$('#window-buttons button').forEach(b => b.addEventListener('click', () => {
    selectedWindow = b.dataset.window === '' ? null : Number(b.dataset.window);
    renderWindowButtons(); drawChart();
  }));
}

function chartPoints(d) {
  const pts = (d.series_points || {})[selectedTicker] || [];
  if (!pts.length) return [];
  const end = pts[pts.length - 1][0];
  return selectedWindow == null ? pts : pts.filter(p => p[0] >= end - selectedWindow);
}

function drawChart() {
  try { drawChartInner(); } catch (err) {
    const l = $('#chart-legend');
    if (l) l.textContent = 'Chart rendering failed (' + err.message + '); tabular data below remains complete.';
  }
}

function drawChartInner() {
  const canvas = $('#chart');
  const dpr = window.devicePixelRatio || 1;
  const W = canvas.clientWidth || 1100, H = 340;
  canvas.width = W * dpr; canvas.height = H * dpr;
  const ctx = canvas.getContext && canvas.getContext('2d');
  if (!ctx) { const l = $('#chart-legend'); if (l) l.textContent = 'Canvas 2D unavailable in this browser; tabular data below remains complete.'; return; }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  const padL = 52, padR = 14, padT = 14, padB = 34;
  const iw = W - padL - padR, ih = H - padT - padB;
  ctx.font = '11px system-ui, sans-serif'; ctx.fillStyle = '#5b6b7c'; ctx.strokeStyle = '#d9e2ec'; ctx.lineWidth = 1;
  for (let i = 0; i <= 10; i++) {
    const y = padT + ih - (i / 10) * ih;
    ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(padL + iw, y); ctx.stroke();
    ctx.fillText('$' + (i / 10).toFixed(1), 8, y + 4);
  }
  const pts = DATA ? chartPoints(DATA) : [];
  const legend = $('#chart-legend');
  if (!pts.length) {
    ctx.fillStyle = '#9a6700'; ctx.font = '14px system-ui, sans-serif';
    ctx.fillText('No price history recorded for this contract in committed/CI snapshots yet.', padL + 10, padT + 30);
    legend.textContent = selectedTicker + ' — no points. History appears here after the refresh workflow fetches candlesticks/trade prints.';
    return;
  }
  const t0 = pts[0][0], t1 = pts[pts.length - 1][0];
  const span = Math.max(1, t1 - t0);
  const xOf = (t) => padL + ((t - t0) / span) * iw;
  const yOf = (p) => padT + ih - p * ih;
  // x ticks (<=6)
  ctx.fillStyle = '#5b6b7c'; ctx.font = '11px system-ui, sans-serif';
  const ticks = 6;
  for (let i = 0; i <= ticks; i++) {
    const t = t0 + (span * i) / ticks;
    const label = new Date(t * 1000).toISOString().slice(5, 16).replace('T', ' ');
    ctx.fillText(label, Math.min(padL + (iw * i) / ticks - 24, W - 110), H - 12);
  }
  ctx.strokeStyle = '#0b6e4f'; ctx.lineWidth = 2; ctx.beginPath();
  pts.forEach((p, i) => { const x = xOf(p[0]), y = yOf(Math.max(0, Math.min(1, p[1]))); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
  ctx.stroke();
  if (pts.length === 1) { ctx.fillStyle = '#0b6e4f'; ctx.beginPath(); ctx.arc(xOf(pts[0][0]), yOf(pts[0][1]), 4, 0, 7); ctx.fill(); }
  if (hoverPoint) {
    ctx.strokeStyle = '#175cd3'; ctx.lineWidth = 1; ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(xOf(hoverPoint[0]), padT); ctx.lineTo(xOf(hoverPoint[0]), padT + ih); ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = '#175cd3'; ctx.beginPath(); ctx.arc(xOf(hoverPoint[0]), yOf(hoverPoint[1]), 5, 0, 7); ctx.fill();
  }
  canvas._geom = { t0, span, padL, iw, pts };
  const first = pts[0][1], last = pts[pts.length - 1][1];
  const chg = last - first;
  legend.textContent = `${selectedTicker} · ${pts.length} points · window ${fmtTs(t0)} → ${fmtTs(t1)} · first ${fmt$(first)} · last ${fmt$(last)} · change ${chg >= 0 ? '+' : ''}${chg.toFixed(2)}`;
}

function renderDepth(d) {
  const m = marketByTicker(d)[selectedTicker];
  const el = $('#depth-panel');
  if (!m) { el.innerHTML = '<p class="small">Contract not in latest snapshot.</p>'; return; }
  const resultBadge = m.result
    ? `<span class="badge ok">Resolved: ${esc(String(m.result).toUpperCase())}</span>`
    : `<span class="badge info">${esc(m.status || 'open')}</span>`;
  el.innerHTML = `<table><tbody>
    <tr><th>Yes bid / ask</th><td>${fmt$(m.yes_bid)} / ${fmt$(m.yes_ask)} <span class="small">(mid ${fmt$(m.mid)})</span></td></tr>
    <tr><th>No bid / ask</th><td>${fmt$(m.no_bid)} / ${fmt$(m.no_ask)}</td></tr>
    <tr><th>Displayed size (contracts)</th><td>Bid ${fmtN(m.yes_bid_size)} · Ask ${fmtN(m.yes_ask_size)} <span class="small">— contracts available at the touch; full book levels arrive with the CI orderbook snapshot when fetched.</span></td></tr>
    <tr><th>Volume / 24h / Open interest</th><td>${fmtN(m.volume)} / ${fmtN(m.volume_24h)} / ${fmtN(m.open_interest)}</td></tr>
    <tr><th>Close time</th><td>${esc(m.close_time || '—')}</td></tr>
    <tr><th>Status</th><td>${resultBadge}</td></tr>
    <tr><th>Source</th><td><a href="${esc(m.source_url)}" target="_blank" rel="noopener">${esc(m.source_url)}</a><br><span class="small">${esc(m.provenance || '')} · updated ${esc(m.updated_time || '—')}</span></td></tr>
    </tbody></table>`;
}

function renderTopics(d) {
  const byTopic = {};
  (d.markets || []).forEach(m => { (byTopic[m.topic] = byTopic[m.topic] || []).push(m); });
  $('#topic-groups').innerHTML = Object.keys(byTopic).sort().map(topic => {
    const rows = byTopic[topic].map(m =>
      `<tr class="marketrow" data-ticker="${esc(m.ticker)}"><td class="mono">${esc(m.ticker)}</td><td>${esc(m.title || '')}</td><td>${fmt$(m.mid)}</td><td>${fmt$(m.yes_bid)}–${fmt$(m.yes_ask)}</td><td>${fmtN(m.volume)}</td><td>${m.result ? '<span class="badge ok">Resolved ' + esc(String(m.result).toUpperCase()) + '</span>' : esc(m.status || '')}</td></tr>`).join('');
    return `<details ${topic.includes('moneyline') ? 'open' : ''}><summary>${esc(topic)} (${byTopic[topic].length})</summary>
      <div class="scroll"><table><thead><tr><th>Ticker</th><th>Contract</th><th>Mid</th><th>Yes bid–ask</th><th>Volume</th><th>Status</th></tr></thead><tbody>${rows}</tbody></table></div></details>`;
  }).join('') || '<p class="small">No markets in snapshot.</p>';
  $$('#topic-groups .marketrow').forEach(tr => tr.addEventListener('click', () => selectTicker(tr.dataset.ticker)));
}

function selectTicker(ticker) {
  selectedTicker = ticker;
  const sel = $('#ticker-select');
  if (sel) sel.value = ticker;
  hoverPoint = null;
  drawChart(); if (DATA) renderDepth(DATA);
  const liveEl = document.querySelector('#live');
  if (liveEl && liveEl.scrollIntoView) liveEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function renderJumps(d) {
  $('#jump-count').textContent = d.jumps.length ? `(${d.jumps.length})` : '';
  const rows = d.jumps.map(j =>
    `<tr class="marketrow" data-ticker="${esc(j.ticker)}"><td>${esc(j.to_iso || fmtTs(j.to_ts))}</td><td class="mono">${esc(j.ticker)}</td><td>${fmt$(j.from_price)} → ${fmt$(j.to_price)}</td><td><b>${j.delta > 0 ? '+' : ''}${Number(j.delta).toFixed(2)}</b></td><td><span class="badge warn">${esc(j.cause)}</span></td><td>${(j.context_urls || []).map(u => `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(u.replace('https://www.nba.com', 'nba.com'))} ↗</a>`).join(' · ')}</td></tr>`).join('');
  tableRows($('#jumps-table tbody'), rows);
  $$('#jumps-table .marketrow').forEach(tr => tr.addEventListener('click', () => selectTicker(tr.dataset.ticker)));
}

function renderProjections(d) {
  const hca = d.pinned_hca || {};
  $('#hca-card').innerHTML = `<b>${fmtN(hca.measured_home_win_rate ? (hca.measured_home_win_rate * 100).toFixed(2) + '%' : null)}</b> (${fmtN(hca.home_wins)}–${fmtN(hca.home_losses)}, n=${fmtN(hca.total_non_neutral_games)}) ⇒ <b>${hca.pinned_hca_pts ?? '—'} pts</b><br><span class="small">${esc(hca.method || '')}</span>`;
  const b = d.baselines || {};
  $('#baselines-card').innerHTML = `League pace <b>${esc(b.league_pace ?? '—')}</b> poss · ORtg <b>${esc(b.league_ortg ?? '—')}</b> · DRtg <b>${esc(b.league_drtg ?? '—')}</b> · PPP <b>${esc(b.league_ppp ?? '—')}</b><br><span class="small">Total model = possessions × points-per-possession (not an average of team scoring averages). ${fmtN(b.total_team_games)} team-games · ${fmtN(b.total_team_possessions)} possessions.</span>`;
  const rows = (d.projections || []).map(p => {
    const hd = p.headline_disagreement || {}, bl = p.blend || {}, a = p.estimator_a || {}, bb = p.estimator_b || {};
    const ma = p.market_anchor || {};
    const rot = p.rotation_availability || {};
    const fat = p.fatigue_recomputed || {};
    const luckA = p.luck_away || {}, luckH = p.luck_home || {};
    const fatTxt = (f) => f && f.team ? `${f.team}: rest ${f.rest_days ?? '—'}d${f.is_b2b ? ' B2B' : ''}${f.is_3_in_4 ? ' 3-in-4' : ''} · travel ${f.travel_miles == null ? '—' : fmtN(f.travel_miles) + ' mi'}` : '—';
    const rotTxt = (r) => r ? `${esc(r.status || '—')}${(r.key_flags || []).length ? '<br><span class="small">' + esc(r.key_flags.join('; ')) + '</span>' : ''}` : '—';
    const luckTxt = (l) => l && l.luck_z != null ? `z=${Number(l.luck_z) > 0 ? '+' : ''}${Number(l.luck_z).toFixed(2)} ${l.outside_noise_band ? '<span class="badge lock">OUTSIDE BAND</span>' : '<span class="badge ok">in band</span>'}` : '—';
    return `<tr><td><b>${esc(p.matchup || ((p.away || '') + '@' + (p.home || '')))}</b><br><span class="small">${esc(p.date || '')} tip ${esc(p.tip_et || '')} ${esc(p.tip_utc || '')}<br>${esc(p.arena || '')}</span></td>
      <td><b>${hd.margin_pts ?? '—'} pts margin · ${hd.total_pts ?? '—'} pts total · Δprob ${hd.win_prob_delta ?? '—'}</b><br><span class="badge warn">${esc(hd.tier || '—')}</span></td>
      <td>Home ${fmt$(bl.home_win_prob)} win<br><span class="small">${esc(bl.away_pts ?? '—')}–${esc(bl.home_pts ?? '—')} · total ${esc(bl.total ?? '—')} · margin ${esc(bl.home_margin ?? '—')}</span></td>
      <td><span class="small">${esc(a.home_pts ?? '—')}–${esc(a.away_pts ?? '—')} · tot ${esc(a.total ?? '—')} · poss ${esc(a.projected_possessions ?? '—')}</span></td>
      <td><span class="small">${esc(bb.away_pts ?? '—')}–${esc(bb.home_pts ?? '—')}</span></td>
      <td><span class="badge ${ma.status === 'BLOCKED_NO_CLOSING_LINE' ? 'warn' : 'info'}">${esc(ma.status || '—')}</span></td>
      <td>${rotTxt(rot.away)}<br>${rotTxt(rot.home)}</td>
      <td><span class="small">${fatTxt(fat.away)}<br>${fatTxt(fat.home)}</span></td>
      <td>${luckTxt(luckA)}<br>${luckTxt(luckH)}</td>
      <td><a href="${esc(p.source_url || '#')}" target="_blank" rel="noopener">NBA game ↗</a></td></tr>`;
  }).join('');
  tableRows($('#proj-table tbody'), rows);
  const par = d.parlay || {};
  $('#parlay-card').innerHTML = `<div class="card"><div class="k">Example 2-leg parlay (illustration, execution blocked)</div>
    <p>${(par.legs || []).map(l => `${esc(l.matchup)} home YES p=${esc(l.model_prob)}`).join(' × ') || 'No legs available.'}</p>
    <p>Naive product (independence): <b>${par.naive_product == null ? '—' : par.naive_product}</b> &nbsp;|&nbsp; Measured rho: <b>${par.rho == null ? 'UNVERIFIED' : par.rho}</b> &nbsp;|&nbsp; Rho-adjusted: <b>${par.rho_adjusted_probability == null ? 'UNVERIFIED' : par.rho_adjusted_probability}</b></p>
    <p class="small">${esc(par.note || '')} ${esc(par.rho_status || '')}</p></div>`;
  const luckRows = (d.luck_table || []).map(t =>
    `<tr><td><b>${esc(t.abbr)}</b> <span class="small">${esc(t.name || '')}</span>${t.strategy_eligible === false ? ' <span class="badge lock">not eligible</span>' : ''}</td><td>${fmtN(t.gp)}</td><td>${fmtN(t.w)}–${fmtN(t.l)}</td><td>${esc(t.pyth_win_pct ?? '—')}</td><td>${esc(t.expected_w ?? '—')}</td><td>${esc(t.luck_wins ?? '—')}</td><td><b>${t.luck_z == null ? '—' : (Number(t.luck_z) > 0 ? '+' : '') + Number(t.luck_z).toFixed(2)}</b></td><td>${t.outside_noise_band ? '<span class="badge lock">OUTSIDE |z|≥' + esc(t.z_band) + '</span>' : '<span class="badge ok">in band</span>'}</td></tr>`).join('');
  tableRows($('#luck-table tbody'), luckRows);
}

function renderBet(d) {
  const publishable = Object.values(d.strategy_gates || {}).filter(g => g.publishable);
  $('#bet-banner').innerHTML = publishable.length
    ? `<div class="okbox"><b>Bet surface OPEN for ${publishable.length} strateg${publishable.length === 1 ? 'y' : 'ies'}:</b> ${publishable.map(g => esc(g.strategy)).join(', ')}. Paper results below remain simulated; signed demo fills are reported separately.</div>`
    : `<div class="lockbox"><b>🔒 Bet surface LOCKED.</b> No strategy passes all validation gates (n≥10 settled, net &gt; 0 after fees, |z|≥2) yet. Paper testing continues below; nothing here is a published pick.</div>`;
  const gateRows = Object.values(d.strategy_gates || {}).sort((x, y) => x.strategy.localeCompare(y.strategy)).map(g =>
    `<tr><td><b>${esc(g.strategy)}</b></td><td>${fmtN(g.n_open)}</td><td>${fmtN(g.n_settled)}</td><td>${g.n_settled ? fmt$(g.net_pnl_usd) : '—'}</td><td>${fmt$(g.fees_usd)}</td><td>${g.z_score == null ? '—' : g.z_score}</td><td>${g.publishable ? '<span class="badge ok">PUBLISHABLE</span>' : '<span class="badge lock">REFUSED</span><br><span class="small">' + esc((g.refusal_reasons || []).join(' · ')) + '</span>'}</td></tr>`).join('');
  tableRows($('#gates-table tbody'), gateRows);
  const da = d.demo_account || {};
  $('#demo-card').innerHTML = `<div class="card"><div class="k">Signed Kalshi demo status</div>
    <p><span class="badge ${da.status === 'ok' ? 'ok' : 'warn'}">${esc(da.status || 'unknown')}</span> <span class="small">${esc(da.detail || '')}</span></p>
    ${da.balance_snapshot ? `<p class="small">Balance snapshot: <span class="mono">${esc(JSON.stringify(da.balance_snapshot))}</span></p>` : ''}
    <p class="small">Demo order attempts recorded in ledger: ${fmtN(d.demo_order_attempts ? d.demo_order_attempts.length : 0)} (kept separate from paper PnL). Attempts succeed only via the scheduled workflow with repo secrets + explicit dispatch enable — a committed private key is never used.</p></div>`;
  const allTrades = [...((d.portfolio_paper || {}).open_trades || []), ...((d.portfolio_paper || {}).settled_trades || [])];
  const rows = allTrades.map(t =>
    `<tr><td>${esc(t.quote_ts || '—')}${t.legacy_duplicate_count_collapsed ? `<br><span class="badge warn">${fmtN(t.legacy_duplicate_count_collapsed)} legacy duplicate(s) collapsed from open view</span>` : ''}</td><td>${esc(t.strategy)}</td><td class="mono">${esc(t.ticker)}</td><td>${esc(t.side)} <span class="badge info">SIMULATED</span></td><td>${fmt$(t.price)}</td><td>${fmtN(t.contracts)}</td><td>${fmt$(t.fee_usd)}</td><td>${esc(t.status)}${t.result ? ' · ' + esc(String(t.result).toUpperCase()) : ''}</td><td>${t.pnl_usd == null ? '—' : fmt$(t.pnl_usd)}</td><td class="small">${t.settlement_source_url ? `<a href="${esc(t.settlement_source_url)}" target="_blank" rel="noopener">${esc(t.truth_source || 'settled')}</a>` : '—'}<br>${esc(t.settled_at || '')}</td></tr>`).join('');
  tableRows($('#trades-table tbody'), rows);
}

function renderStrategies(d) {
  $('#prereg-note').innerHTML = `Pre-registration file SHA-256 (frozen before first mission bet): <span class="mono">${esc(d.meta.preregistration_sha256)}</span>. Fee model: taker <span class="mono">ceil(M×0.07×C×P×(1−P))</span> — see <a href="https://kalshi.com/docs/kalshi-fee-schedule.pdf" target="_blank" rel="noopener">official fee schedule ↗</a>. Threshold changes require a new versioned file; editing the frozen file breaks verification.`;
  $('#strategy-cards').innerHTML = (d.strategies || []).map(s =>
    `<details open><summary>${esc(s.strategy_id)} — ${esc(s.title)}</summary>
     <p><b>Signal:</b> ${esc(s.signal)}</p>
     <p><b>Thresholds:</b> <span class="mono">${esc(JSON.stringify(s.thresholds || {}))}</span></p>
     <p><b>Universe:</b> ${esc(s.universe)}</p>
     <p><b>Settlement:</b> ${esc(s.settlement_rule)}</p>
     <p class="small"><b>Claim (null until gates pass):</b> ${esc(s.claim || '')}</p></details>`).join('');
}

function renderPortfolio(d) {
  const p = d.portfolio_paper || {};
  const cards = [
    ['Paper bankroll', fmt$(p.bankroll_after_settled_usd), 'after settled trades only'],
    ['Open risk (stake)', fmt$(p.open_risk_usd), fmtN((p.open_trades || []).length) + ' open positions'],
    ['Settled trades', fmtN((p.settled_trades || []).length), 'SIMULATED fills'],
    ['Demo signed attempts', fmtN((d.demo_order_attempts || []).length), esc((d.demo_account || {}).status || '—')],
  ];
  $('#portfolio-cards').innerHTML = cards.map(c => `<div class="card"><div class="k">${esc(c[0])}</div><div class="v">${esc(c[1])}</div><div class="n">${esc(c[2])}</div></div>`).join('');
  $('#equity-note').innerHTML = `<p class="small">${esc(p.note || '')}</p>`;
}

function renderInjuries(d) {
  const b = d.injury_banner || {};
  const diff = b.latest_consecutive_diff || {};
  $('#injury-banner').innerHTML = `<div class="warnbox"><b>Injury report banner</b><br>
    Report revision (ET): <b>${esc(b.report_revision_et || '—')}</b> · Retrieved (UTC): <b>${esc(b.retrieved_at_utc || '—')}</b> · Entries in snapshot: <b>${fmtN(b.entries_count)}</b><br>
    Official PDF: <a href="${esc(b.source_pdf_url || '#')}" target="_blank" rel="noopener">${esc(b.source_pdf_url || '—')} ↗</a> · Index: <a href="${esc(b.index_page_url || '#')}" target="_blank" rel="noopener">nba.com/players/injury-report ↗</a><br>
    <span class="small">Latest consecutive diff (${esc(diff.from_revision_et || '—')} → ${esc(diff.to_revision_et || '—')}): ${fmtN(diff.total_status_changes)} status changes. Archived revisions with SHA-256 are listed in the data file (data/injury_reports/).</span></div>`;
  $('#minutes-cards').innerHTML = Object.entries(d.minutes_redistribution || {}).filter(([, v]) => v && Array.isArray(v.players)).map(([key, scen]) => {
    const rows = scen.players.filter(p => p.tier === 'top8').map(p =>
      `<tr><td>${esc(p.player)}${p.is_out ? ' <span class="badge lock">OUT</span>' : ''}</td><td>${esc(p.baseline_min ?? '—')}</td><td>${esc(p.projected_min ?? '—')}</td><td>${esc(p.delta_min ?? '—')}</td></tr>`).join('');
    const repl = scen.players.filter(p => p.tier !== 'top8').map(p =>
      `<tr><td>${esc(p.player)}${p.is_out ? ' <span class="badge lock">OUT</span>' : ''}</td><td>${esc(p.baseline_min ?? '—')}</td><td>${esc(p.projected_min ?? '—')}</td><td>${esc(p.delta_min ?? '—')}</td></tr>`).join('');
    return `<details open><summary>${esc(key)} — vacated ${esc(scen.vacated_minutes)} min · projected total ${esc(scen.projected_total_check)} ${scen.sums_to_240 ? '<span class="badge ok">sums to 240 ✓</span>' : '<span class="badge lock">SUM CHECK FAILED</span>'}</summary>
      <div class="scroll"><table><thead><tr><th>Top-8 player</th><th>Baseline min</th><th>Projected min</th><th>Δ</th></tr></thead><tbody>${rows}</tbody></table></div>
      ${repl ? `<div class="scroll"><table><thead><tr><th>Replacement</th><th>Baseline min</th><th>Projected min</th><th>Δ</th></tr></thead><tbody>${repl}</tbody></table></div>` : ''}</details>`;
  }).join('') || '<p class="small">No redistribution scenarios in committed data.</p>';
  const rows = (d.injury_entries_sample || []).map(e =>
    `<tr><td>${esc(e.date || '')}</td><td>${esc(e.matchup || '')}</td><td>${esc(e.team || '')}</td><td>${esc(e.player || '—')}</td><td>${esc(e.status || '')}</td><td>${esc(e.reason || '')}</td></tr>`).join('');
  tableRows($('#injury-table tbody'), rows);
  $('#playerlogs-note').innerHTML = `<p class="small">${esc(d.player_logs_coverage || 'Coverage limitation not recorded.')}</p>`;
}

function renderResults(d) {
  const rows = (d.results || []).map(g =>
    `<tr><td>${esc(g.date || '')}</td><td class="mono">${esc(g.game_id || '')}</td><td>${esc(g.away || '')} @ ${esc(g.home || '')}</td>
     <td><b>${esc(g.final_away ?? '—')}–${esc(g.final_home ?? '—')}</b> <span class="small">${esc(g.status || '')}</span></td>
     <td>${esc((g.quarters_away || []).join(' · ') || '—')}</td><td>${esc((g.quarters_home || []).join(' · ') || '—')}</td>
     <td>${g.mission_verified ? '<span class="badge ok">VERIFIED</span>' : '<span class="badge warn">NOT VERIFIED</span>'}${g.flag ? '<br><span class="small">' + esc(g.flag) + '</span>' : ''}</td>
     <td>${g.source_url ? `<a href="${esc(g.source_url)}" target="_blank" rel="noopener">source ↗</a>` : '—'}</td></tr>`).join('');
  tableRows($('#results-table tbody'), rows);
}

function renderData(d) {
  const rows = (d.freshness || []).map(f =>
    `<tr><td>${esc(f.label)}</td><td>${esc(f.retrieved_at || '—')}</td><td>${f.age_hours_at_build == null ? '—' : f.age_hours_at_build + 'h'}</td><td>${f.fresh_36h ? '<span class="badge ok">PASS</span>' : '<span class="badge warn">STALE/UNKNOWN</span>'}</td><td>${f.source_url ? `<a href="${esc(f.source_url)}" target="_blank" rel="noopener">${esc(f.source_url)} ↗</a>` : '—'}</td></tr>`).join('');
  tableRows($('#fresh-table tbody'), rows);
  $('#sources-list').innerHTML = (d.sources || []).map(s => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.label)} ↗</a> <span class="mono small">${esc(s.url)}</span></li>`).join('');
  $('#ledger-note').innerHTML = `Tamper-evident paper ledger: <span class="mono">mission/data/paper_ledger.jsonl</span> · verify: <span class="mono">python3 mission/pipeline/build.py --verify-ledger</span> · chain status: <b>${d.meta.ledger_verify.ok ? 'OK' : 'BROKEN'}</b> (${fmtN(d.meta.ledger_verify.entries)} entries, head <span class="mono">${esc((d.meta.ledger_verify.head_hash || '').slice(0, 16))}…</span>). Each pick hash is published (committed) before tip and verifiable after settlement.`;
}

function renderReview(d) {
  $('#flags-box').innerHTML = '<div class="warnbox"><b>Flagged for review</b><ul class="tight">' + (d.flags || []).map(f => `<li>${esc(f)}</li>`).join('') + '</ul></div>';
  $('#questions-list').innerHTML = ((d.content || {}).questions || []).map((q, i) =>
    `<details open><summary>Q${i + 1}. ${esc(q.q)}</summary>
     <p><b>Known:</b> ${esc(q.known)}</p><p><b>Answer:</b> ${esc(q.answer)}</p>
     <p><b>Discovery suggestion:</b> ${esc(q.discovery)}</p></details>`).join('');
  const sug = (((d.content || {}).suggestions || []).map(s =>
    `<tr><td>${esc(s.id)}</td><td><b>${esc(s.title)}</b></td><td>${esc(s.detail)}</td><td><span class="badge info">${esc(s.status)}</span></td></tr>`).join(''));
  tableRows($('#sug-table tbody'), sug);
  const lim = (((d.content || {}).limitations || []).map(l =>
    `<tr><td><b>${esc(l.tool)}</b></td><td>${esc(l.limitation)}</td><td>${esc(l.workaround)}</td></tr>`).join(''));
  tableRows($('#limit-table tbody'), lim);
}

function renderAll(d) {
  DATA = d;
  renderSummary(d); renderTickerSelect(d); renderWindowButtons();
  drawChart(); renderDepth(d); renderTopics(d); renderJumps(d);
  renderProjections(d); renderBet(d); renderStrategies(d); renderPortfolio(d);
  renderInjuries(d); renderResults(d); renderData(d); renderReview(d);
}

async function loadData() {
  try {
    const resp = await fetch('data/dashboard.json?t=' + Date.now(), { cache: 'no-store' });
    if (!resp.ok) throw new Error('HTTP ' + resp.status);
    const d = await resp.json();
    $('#load-error').hidden = true;
    const keepTicker = selectedTicker;
    renderAll(d);
    if (keepTicker && keepTicker !== selectedTicker) { /* select reset inside render */ }
    return d;
  } catch (err) {
    $('#load-error').hidden = false;
    $('#load-error-detail').textContent = String(err);
    return null;
  }
}

function schedulePolling() {
  if (pollTimer) clearInterval(pollTimer);
  let countdown = 30;
  const note = $('#refresh-note');
  pollTimer = setInterval(async () => {
    if (!polling) { if (note) note.textContent = 'polling paused'; return; }
    countdown -= 1;
    if (note) note.textContent = DATA ? `next refresh in ${Math.max(0, countdown)}s · data as of ${DATA.meta.generated_at}` : '';
    if (countdown <= 0) { countdown = 30; await loadData(); }
  }, 1000);
}

document.addEventListener('DOMContentLoaded', async () => {
  $('#ticker-select').addEventListener('change', (e) => { selectedTicker = e.target.value; hoverPoint = null; drawChart(); if (DATA) renderDepth(DATA); });
  $('#refresh-toggle').addEventListener('click', (e) => {
    polling = !polling;
    e.target.textContent = polling ? 'Pause polling' : 'Resume polling';
    e.target.classList.toggle('active', !polling);
  });
  const canvas = $('#chart');
  canvas.addEventListener('mousemove', (e) => {
    const g = canvas._geom; const tip = $('#tooltip');
    if (!g || !g.pts.length) return;
    const rect = canvas.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const t = g.t0 + ((x - g.padL) / g.iw) * g.span;
    let best = null, bd = Infinity;
    g.pts.forEach(p => { const dd = Math.abs(p[0] - t); if (dd < bd) { bd = dd; best = p; } });
    hoverPoint = best;
    if (best) {
      tip.style.display = 'block';
      tip.style.left = (e.clientX + 12) + 'px'; tip.style.top = (e.clientY + 10) + 'px';
      tip.textContent = `${fmtTs(best[0])} · ${fmt$(best[1])}`;
    }
    drawChart();
  });
  canvas.addEventListener('mouseleave', () => { hoverPoint = null; $('#tooltip').style.display = 'none'; drawChart(); });
  let resizeT = null;
  window.addEventListener('resize', () => { clearTimeout(resizeT); resizeT = setTimeout(drawChart, 120); });
  await loadData();
  schedulePolling();
});
