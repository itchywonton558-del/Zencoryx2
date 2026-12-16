/* Zencoryx2 Kalshi DEMO capped auto-trade engine (server-side key only).
 *
 * Hypothesis under test (frozen, mission M3): a two-estimator model vs the
 * market price with net edge >= 7c after fees is positive-EV on KXNBAGAME.
 * This engine executes AT MOST ONE signed DEMO order per call, only when
 * every frozen gate passes. Demo/play money only — no real funds.
 *
 * Gates (all enforced here, not just documented):
 *   1. ENABLE_DEMO_TRADES === '1'          (Vercel env)
 *   2. credentials configured              (KALSHI_KEY_ID + KALSHI_PRIVATE_KEY env)
 *   3. signal source bound                 (committed mission dashboard from
 *      raw.githubusercontent.com — caller cannot choose ticker/side/size)
 *   4. strategy/size frozen                (M3_MODEL_VS_MARKET, YES-side only,
 *      paper net_edge_usd >= 0.07, contracts <= 10, cost <= $10)
 *   5. live edge re-check                  (model prob vs LIVE yes_ask,
 *      fee = 0.07 * p * (1 - p) per contract — mission's verified fee model,
 *      live net edge must still be >= 0.07)
 *   6. market state                        (status active, yes_ask in (0,1),
 *      close_time > now + 5 min, signal quote_ts <= 12 h old)
 *   7. dedup                               (client_order_id derived from the
 *      signal id is idempotent server-side; tickers already held are skipped)
 *   8. risk caps                           (<= 12 open market positions,
 *      >= $20 free balance)
 *
 * Sources (verified 2026-12-16):
 *   https://docs.kalshi.com/api-reference/orders/create-order-v2
 *   https://docs.kalshi.com/getting_started/quick_start_create_order
 *   https://docs.kalshi.com/getting_started/api_keys
 *   https://docs.kalshi.com/trading/fees
 *   https://raw.githubusercontent.com/itchywonton558-del/Zencoryx2/main/mission/data/dashboard.json
 */
'use strict';
const crypto = require('node:crypto');
const { call, configured, tradesEnabled, env } = require('./api/_lib');

const DASHBOARD_URL =
  'https://raw.githubusercontent.com/itchywonton558-del/Zencoryx2/main/mission/data/dashboard.json';
const MIN_NET_EDGE = 0.07;        // frozen M3 demo rule (mission kalshi_live.py)
const MAX_CONTRACTS = 10;         // frozen mission demo cap
const MAX_ORDER_COST_USD = 10;    // hard dollar cap per order
const MAX_OPEN_POSITIONS = 12;    // portfolio cap
const MIN_FREE_BALANCE_CENTS = 2000; // keep >= $20 free
const MAX_SIGNAL_AGE_H = 12;      // reject stale model probabilities
const MIN_CLOSE_BUFFER_S = 300;   // market must close > 5 min from now
const FEE_RATE = 0.07;            // 7% x p x (1-p) per contract (mission-verified)

function nowIso() { return new Date().toISOString(); }

function sha12(s) { return crypto.createHash('sha256').update(String(s)).digest('hex').slice(0, 12); }

function clientOrderIdFor(signalId, ticker) {
  // Allowed charset: letters, digits, _ - : + = / .  (docs: up to 64 chars)
  const raw = `m3exec-${ticker}-${sha12(signalId)}`;
  return raw.replace(/[^A-Za-z0-9._:+=/-]/g, '-').slice(0, 64);
}

function feePerContract(price) { return FEE_RATE * price * (1 - price); }

function num(v) { const x = Number(v); return Number.isFinite(x) ? x : null; }

function heldTickers(positionsJson) {
  const held = new Set();
  const rows = (positionsJson && (positionsJson.market_positions || positionsJson.positions)) || [];
  for (const r of rows) {
    const t = r.ticker || r.market_ticker;
    const p = num(r.position_fp !== undefined ? r.position_fp : r.position);
    if (t && p !== null && Math.abs(p) > 0.0001) held.add(t);
  }
  return held;
}

function usedClientOrderIds(ordersJson) {
  const used = new Set();
  const rows = (ordersJson && (ordersJson.orders || [])) || [];
  for (const r of rows) if (r.client_order_id) used.add(r.client_order_id);
  return used;
}

async function fetchJson(url, timeoutMs = 12000) {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    const r = await fetch(url, { signal: ctl.signal, headers: { Accept: 'application/json' } });
    const text = await r.text();
    let json = null; try { json = JSON.parse(text); } catch (e) { /* not json */ }
    return { status: r.status, json };
  } finally { clearTimeout(t); }
}

/**
 * Evaluate + optionally place one capped demo order.
 * @param {object} opts { dryRun?: boolean, fetchImpl?: fn, callImpl?: fn }
 */
async function runExecute(opts = {}) {
  const dryRun = Boolean(opts.dryRun);
  const doFetch = opts.fetchImpl || fetchJson;
  const doCall = opts.callImpl || ((m, p, b, o) => call(m, p, b, o));

  const out = {
    ok: false,
    mode: 'kalshi-demo-signed',
    dry_run: dryRun,
    executed_at: nowIso(),
    strategy: {
      id: 'M3_MODEL_VS_MARKET',
      preregistration: 'mission/strategies/preregistration.json (M3, frozen 2026-12-16)',
      demo_rule: 'YES-side, net edge >= 0.07 after fees, <= 10 contracts, <= $10, one order per call',
    },
    gates: {},
    source: {},
    candidates: [],
    order: null,
    portfolio: null,
    docs: {
      create_order_v2: 'https://docs.kalshi.com/api-reference/orders/create-order-v2',
      quick_start: 'https://docs.kalshi.com/getting_started/quick_start_create_order',
      api_keys: 'https://docs.kalshi.com/getting_started/api_keys',
      fees: 'https://docs.kalshi.com/trading/fees',
      mission_dashboard: DASHBOARD_URL,
    },
    notes: 'DEMO/play money only. Signals come from the committed mission dashboard; this endpoint cannot be steered by the caller.',
  };

  // Gate 1 + 2: switches and credentials.
  out.gates.trades_enabled = tradesEnabled();
  out.gates.credentials_configured = configured();
  if (!out.gates.trades_enabled) { out.detail = 'ENABLE_DEMO_TRADES != 1'; return out; }
  if (!out.gates.credentials_configured) { out.detail = 'KALSHI_KEY_ID/KALSHI_PRIVATE_KEY not configured in Vercel env'; return out; }

  // Source: committed mission dashboard (public raw URL, no auth).
  const dash = await doFetch(DASHBOARD_URL + '?v=' + Date.now());
  out.source.dashboard_status = dash.status;
  out.source.dashboard_url = DASHBOARD_URL;
  if (dash.status !== 200 || !dash.json) { out.detail = `mission dashboard fetch failed (HTTP ${dash.status})`; return out; }
  const d = dash.json;
  out.source.dashboard_built_at = (d.meta && (d.meta.built_at || d.meta.generated_at)) || null;
  out.source.dashboard_freshness = Array.isArray(d.freshness) ? d.freshness.slice(0, 3) : null;
  out.source.surface_bet = d.meta && d.meta.surface_bet;

  // Signed portfolio reads (also prove auth works).
  const posRes = await doCall('GET', '/portfolio/positions?limit=200');
  const ordRes = await doCall('GET', '/portfolio/orders?limit=200');
  const balRes = await doCall('GET', '/portfolio/balance');
  out.gates.signed_reads_ok = posRes.status < 300 && ordRes.status < 300 && balRes.status < 300;
  if (!out.gates.signed_reads_ok) {
    out.detail = `signed portfolio read failed (positions=${posRes.status} orders=${ordRes.status} balance=${balRes.status})`;
    out.portfolio = { positions_status: posRes.status, orders_status: ordRes.status, balance_status: balRes.status };
    return out;
  }
  const held = heldTickers(posRes.json || {});
  const usedIds = usedClientOrderIds(ordRes.json || {});
  const balanceCents = num((balRes.json || {}).balance);
  out.portfolio = {
    balance_cents: balanceCents,
    open_market_positions: held.size,
    held_tickers: [...held].slice(0, 20),
    recent_client_order_ids: [...usedIds].slice(-10),
  };

  // Gate 8: portfolio caps.
  out.gates.positions_cap_ok = held.size < MAX_OPEN_POSITIONS;
  out.gates.balance_ok = balanceCents !== null && balanceCents >= MIN_FREE_BALANCE_CENTS;
  if (!out.gates.positions_cap_ok) { out.detail = `open positions ${held.size} >= cap ${MAX_OPEN_POSITIONS}`; return out; }
  if (!out.gates.balance_ok) { out.detail = `balance ${balanceCents}c < floor ${MIN_FREE_BALANCE_CENTS}c`; return out; }

  // Candidates: frozen M3 YES-side with paper net edge >= 7c.
  const opens = (d.portfolio_paper && d.portfolio_paper.open_trades) || [];
  const raw = opens.filter((t) =>
    t && t.strategy === 'M3_MODEL_VS_MARKET' && t.side === 'YES' && t.status === 'OPEN' &&
    num(t.net_edge_usd) !== null && num(t.net_edge_usd) >= MIN_NET_EDGE && t.ticker);
  // De-duplicate identical signal_ids, best paper edge first.
  const seen = new Set();
  const cands = [];
  for (const t of raw.sort((a, b) => (num(b.net_edge_usd) || 0) - (num(a.net_edge_usd) || 0))) {
    if (seen.has(t.signal_id)) continue;
    seen.add(t.signal_id);
    cands.push(t);
  }
  out.source.paper_candidates = cands.length;

  for (const sig of cands.slice(0, 8)) {
    const rec = {
      ticker: sig.ticker, signal_id: sig.signal_id, quote_ts: sig.quote_ts || null,
      paper_net_edge_usd: num(sig.net_edge_usd), paper_price: num(sig.price),
      model_prob_home: num(sig.model_prob_home), home: sig.home || null, away: sig.away || null,
      decision: 'evaluating',
    };
    out.candidates.push(rec);

    // Dedup: already held or already ordered under this signal.
    const cid = clientOrderIdFor(sig.signal_id, sig.ticker);
    rec.client_order_id = cid;
    if (held.has(sig.ticker)) { rec.decision = 'skip_already_held'; continue; }
    if (usedIds.has(cid)) { rec.decision = 'skip_already_ordered'; continue; }

    // Signal freshness (model probability age).
    const qAgeH = sig.quote_ts ? (Date.now() - Date.parse(sig.quote_ts)) / 3.6e6 : null;
    rec.signal_age_hours = qAgeH === null ? null : Math.round(qAgeH * 10) / 10;
    if (qAgeH === null || qAgeH > MAX_SIGNAL_AGE_H || qAgeH < -1) { rec.decision = 'skip_stale_signal'; continue; }

    // Live market state.
    const mk = await doCall('GET', `/markets/${encodeURIComponent(sig.ticker)}`);
    if (mk.status !== 200 || !mk.json || !mk.json.market) { rec.decision = 'skip_market_fetch_failed'; rec.http_status = mk.status; continue; }
    const m = mk.json.market;
    const ask = num(m.yes_ask_dollars);
    rec.market_status = m.status || null;
    rec.live_yes_ask = ask;
    rec.close_time = m.close_time || null;
    if (m.status && m.status !== 'active') { rec.decision = 'skip_market_not_active'; continue; }
    if (ask === null || !(ask > 0.005 && ask < 0.995)) { rec.decision = 'skip_no_live_ask'; continue; }
    const closeTs = m.close_time ? Date.parse(m.close_time) : null;
    if (closeTs !== null && closeTs - Date.now() < MIN_CLOSE_BUFFER_S * 1000) { rec.decision = 'skip_closing_soon'; continue; }

    // Live edge: YES prob from the model (suffix team = the YES contract team).
    const suffix = sig.ticker.split('-').pop() || '';
    const probYes = suffix === sig.home ? num(sig.model_prob_home)
      : suffix === sig.away ? (num(sig.model_prob_home) !== null ? 1 - num(sig.model_prob_home) : null)
      : null;
    if (probYes === null) { rec.decision = 'skip_cannot_map_yes_side'; continue; }
    const fee = feePerContract(ask);
    const liveNet = probYes - ask - fee;
    rec.yes_probability = probYes;
    rec.fee_per_contract = Math.round(fee * 1e6) / 1e6;
    rec.live_net_edge_usd = Math.round(liveNet * 1e4) / 1e4;
    if (liveNet < MIN_NET_EDGE) { rec.decision = 'skip_live_edge_below_7c'; continue; }

    // Size: frozen caps.
    let contracts = Math.min(MAX_CONTRACTS, Math.floor(num(sig.contracts) || MAX_CONTRACTS));
    contracts = Math.min(contracts, Math.floor(MAX_ORDER_COST_USD / ask));
    if (contracts < 1) { rec.decision = 'skip_size_below_1'; continue; }
    const costUsd = Math.round(contracts * ask * 100) / 100;
    const feeUsd = Math.round(contracts * fee * 100) / 100;
    if (balanceCents !== null && costUsd * 100 + feeUsd * 100 + MIN_FREE_BALANCE_CENTS > balanceCents) {
      rec.decision = 'skip_insufficient_free_balance'; continue;
    }
    rec.contracts = contracts;
    rec.estimated_cost_usd = costUsd;
    rec.estimated_fee_usd = feeUsd;

    if (dryRun) { rec.decision = 'dry_run_would_place'; out.ok = true; continue; }

    // Place ONE capped order (V2 shape, official docs).
    const payload = {
      ticker: sig.ticker,
      client_order_id: cid,
      side: 'bid', // bid = buy YES (V2 quotes the YES leg)
      count: contracts.toFixed(2),
      price: ask.toFixed(4),
      time_in_force: 'immediate_or_cancel',
      self_trade_prevention_type: 'taker_at_cross',
      post_only: false,
      cancel_order_on_pause: false,
      reduce_only: false,
      subaccount: 0,
    };
    const res = await doCall('POST', '/portfolio/events/orders', payload);
    rec.http_status = res.status;
    const body = res.json || {};
    const ord = body.order || body;
    if (res.status >= 200 && res.status < 300) {
      rec.decision = 'ORDER_PLACED';
      out.ok = true;
      out.order = {
        status: 'PLACED',
        ticker: sig.ticker, side: 'YES', strategy: 'M3_MODEL_VS_MARKET',
        client_order_id: cid, order_id: ord.order_id || null,
        requested_count: contracts.toFixed(2),
        fill_count: ord.fill_count !== undefined ? ord.fill_count : null,
        remaining_count: ord.remaining_count !== undefined ? ord.remaining_count : null,
        average_fill_price: ord.average_fill_price !== undefined ? ord.average_fill_price : ask.toFixed(4),
        price_limit: ask.toFixed(4),
        estimated_fee_usd: feeUsd,
        http_status: res.status,
        placed_at: nowIso(),
        signal_id: sig.signal_id,
        dashboard_url: DASHBOARD_URL,
        docs: 'https://docs.kalshi.com/api-reference/orders/create-order-v2',
      };
      out.detail = `placed ${contracts} YES @ <=${ask.toFixed(4)} on ${sig.ticker} (live net edge ${rec.live_net_edge_usd})`;
      break;
    }
    rec.decision = 'order_rejected';
    rec.rejection = typeof body === 'object' ? body : String(res.text || '').slice(0, 300);
    if (res.status === 409) { rec.decision = 'skip_conflict_409'; continue; } // idempotency: try next
    out.order = { status: 'REJECTED', http_status: res.status, client_order_id: cid, ticker: sig.ticker, rejection: rec.rejection };
    out.detail = `order rejected HTTP ${res.status}`;
    break;
  }

  if (!out.order && out.ok && dryRun) out.detail = 'dry run complete: at least one candidate would place';
  if (!out.order && !out.ok) {
    const dec = out.candidates.map((c) => `${c.ticker}:${c.decision}`);
    out.detail = out.candidates.length ? `no order placed (${dec.join(', ')})` : 'no qualifying M3 YES-side paper signal in mission dashboard';
  }

  // Refresh portfolio snapshot after the attempt (post-state).
  const bal2 = await doCall('GET', '/portfolio/balance');
  if (bal2.status < 300) out.portfolio.balance_cents_after = num((bal2.json || {}).balance);
  return out;
}

module.exports = { runExecute, clientOrderIdFor, feePerContract, MIN_NET_EDGE, MAX_CONTRACTS, DASHBOARD_URL };
