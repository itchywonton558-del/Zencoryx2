/* Unit tests for vercel/execute.js — mocked Kalshi + dashboard, no network.
 * Run: node --test vercel/tests/execute.test.js
 */
'use strict';
const test = require('node:test');
const assert = require('node:assert');
const path = require('node:path');

const { runExecute, clientOrderIdFor, feePerContract, MIN_NET_EDGE, MAX_CONTRACTS } =
  require(path.join(__dirname, '..', 'execute.js'));

const NOW = Date.now();
const iso = (msAgo) => new Date(NOW - msAgo).toISOString();
const CLOSE = new Date(NOW + 6 * 3600 * 1000).toISOString();

function dashboardFixture() {
  return {
    meta: { built_at: iso(60_000), surface_bet: 'LOCKED — publishable strategies: 0' },
    freshness: [{ label: 'Kalshi desk markets snapshot', retrieved_at: iso(60_000), fresh_36h: true }],
    portfolio_paper: {
      open_trades: [
        { // qualifying YES candidate
          strategy: 'M3_MODEL_VS_MARKET', side: 'YES', status: 'OPEN',
          ticker: 'KXNBAGAME-26DEC16MIAMEM-MEM', signal_id: 'M3_MODEL_VS_MARKET|KXNBAGAME-26DEC16MIAMEM-MEM|YES|t1',
          quote_ts: iso(30 * 60_000), net_edge_usd: 0.182, price: 0.45, contracts: 20,
          model_prob_home: 0.6493, home: 'MEM', away: 'MIA',
        },
        { // NO side — must be ignored by the frozen YES-only demo rule
          strategy: 'M3_MODEL_VS_MARKET', side: 'NO', status: 'OPEN',
          ticker: 'KXNBAGAME-26DEC16LACCHA-CHA', signal_id: 'M3|LACCHA|NO|t1',
          quote_ts: iso(30 * 60_000), net_edge_usd: 0.0702, price: 0.43, contracts: 20,
          model_prob_home: 0.4826, home: 'CHA', away: 'LAC',
        },
        { // below edge threshold — ignored
          strategy: 'M3_MODEL_VS_MARKET', side: 'YES', status: 'OPEN',
          ticker: 'KXNBAGAME-26DEC16DALBKN-BKN', signal_id: 'M3|DALBKN|YES|t1',
          quote_ts: iso(30 * 60_000), net_edge_usd: 0.0575, price: 0.3, contracts: 20,
          model_prob_home: 0.4, home: 'BKN', away: 'DAL',
        },
      ],
    },
  };
}

function marketFixture(ticker, ask = '0.4500') {
  return { market: { ticker, status: 'active', yes_ask_dollars: ask, close_time: CLOSE } };
}

function makeMocks(opts = {}) {
  const posts = [];
  const callImpl = async (method, p, body) => {
    if (method === 'GET' && p.startsWith('/markets/')) {
      return { status: 200, json: marketFixture(decodeURIComponent(p.slice('/markets/'.length)), opts.marketAsk || '0.4500') };
    }
    if (method === 'GET' && p.startsWith('/portfolio/positions')) {
      return { status: 200, json: { market_positions: (opts.heldTickers || []).map((t) => ({ ticker: t, position_fp: '5.00' })) } };
    }
    if (method === 'GET' && p.startsWith('/portfolio/orders')) {
      return { status: 200, json: { orders: (opts.usedIds || []).map((id) => ({ client_order_id: id })) } };
    }
    if (method === 'GET' && p.startsWith('/portfolio/balance')) {
      return { status: 200, json: { balance: opts.balance === undefined ? 256733 : opts.balance } };
    }
    if (method === 'POST' && p === '/portfolio/events/orders') {
      posts.push(body);
      return { status: opts.postStatus || 201, json: { order: { order_id: 'ord-1', fill_count: '10.00', remaining_count: '0.00', average_fill_price: '0.4500' } } };
    }
    return { status: 500, json: { error: `unrouted ${method} ${p}` } };
  };
  const fetchImpl = async () => ({ status: 200, json: dashboardFixture() });
  return { callImpl, fetchImpl, posts };
}

function withEnv(fn) {
  const prev = { ENABLE: process.env.ENABLE_DEMO_TRADES, KEY: process.env.KALSHI_KEY_ID, PEM: process.env.KALSHI_PRIVATE_KEY };
  return fn().finally(() => {
    for (const [k, v] of Object.entries({ ENABLE_DEMO_TRADES: prev.ENABLE, KALSHI_KEY_ID: prev.KEY, KALSHI_PRIVATE_KEY: prev.PEM })) {
      if (v === undefined) delete process.env[k]; else process.env[k] = v;
    }
  });
}

test('gate: disabled when ENABLE_DEMO_TRADES != 1', () => withEnv(async () => {
  delete process.env.ENABLE_DEMO_TRADES;
  process.env.KALSHI_KEY_ID = 'x'; process.env.KALSHI_PRIVATE_KEY = 'y';
  const m = makeMocks();
  const out = await runExecute({ fetchImpl: m.fetchImpl, callImpl: m.callImpl });
  assert.strictEqual(out.ok, false);
  assert.strictEqual(out.gates.trades_enabled, false);
  assert.match(out.detail, /ENABLE_DEMO_TRADES/);
  assert.strictEqual(m.posts.length, 0);
}));

test('gate: refuses without credentials', () => withEnv(async () => {
  process.env.ENABLE_DEMO_TRADES = '1';
  delete process.env.KALSHI_KEY_ID; delete process.env.KALSHI_PRIVATE_KEY;
  const m = makeMocks();
  const out = await runExecute({ fetchImpl: m.fetchImpl, callImpl: m.callImpl });
  assert.strictEqual(out.ok, false);
  assert.strictEqual(out.gates.credentials_configured, false);
  assert.strictEqual(m.posts.length, 0);
}));

test('dry run evaluates the YES candidate without POSTing', () => withEnv(async () => {
  process.env.ENABLE_DEMO_TRADES = '1'; process.env.KALSHI_KEY_ID = 'x'; process.env.KALSHI_PRIVATE_KEY = 'y';
  const m = makeMocks();
  const out = await runExecute({ dryRun: true, fetchImpl: m.fetchImpl, callImpl: m.callImpl });
  assert.strictEqual(m.posts.length, 0, 'dry run must not POST');
  assert.strictEqual(out.ok, true);
  const mem = out.candidates.find((c) => c.ticker === 'KXNBAGAME-26DEC16MIAMEM-MEM');
  assert.ok(mem, 'MIA@MEM candidate evaluated');
  assert.strictEqual(mem.decision, 'dry_run_would_place');
  assert.ok(mem.live_net_edge_usd >= MIN_NET_EDGE, `live edge ${mem.live_net_edge_usd} >= ${MIN_NET_EDGE}`);
  // NO-side and sub-threshold signals must not be candidates at all
  assert.ok(!out.candidates.some((c) => c.ticker === 'KXNBAGAME-26DEC16LACCHA-CHA'), 'NO-side excluded');
  assert.ok(!out.candidates.some((c) => c.ticker === 'KXNBAGAME-26DEC16DALBKN-BKN'), 'edge < 7c excluded');
}));

test('places exactly one capped V2 order on a qualifying signal', () => withEnv(async () => {
  process.env.ENABLE_DEMO_TRADES = '1'; process.env.KALSHI_KEY_ID = 'x'; process.env.KALSHI_PRIVATE_KEY = 'y';
  const m = makeMocks();
  const out = await runExecute({ fetchImpl: m.fetchImpl, callImpl: m.callImpl });
  assert.strictEqual(m.posts.length, 1, 'exactly one POST');
  const payload = m.posts[0];
  assert.strictEqual(payload.side, 'bid');
  assert.strictEqual(payload.time_in_force, 'immediate_or_cancel');
  assert.strictEqual(payload.self_trade_prevention_type, 'taker_at_cross');
  assert.ok(Number(payload.count) <= MAX_CONTRACTS, `count ${payload.count} <= ${MAX_CONTRACTS}`);
  assert.ok(Number(payload.count) * Number(payload.price) <= 10.0001, 'cost <= $10');
  assert.match(payload.client_order_id, /^[A-Za-z0-9._:+=/-]{1,64}$/, 'client_order_id charset/length');
  assert.strictEqual(payload.client_order_id, clientOrderIdFor('M3_MODEL_VS_MARKET|KXNBAGAME-26DEC16MIAMEM-MEM|YES|t1', 'KXNBAGAME-26DEC16MIAMEM-MEM'));
  assert.strictEqual(out.order.status, 'PLACED');
  assert.strictEqual(out.order.order_id, 'ord-1');
  assert.strictEqual(out.ok, true);
}));

test('skips tickers already held (dedup)', () => withEnv(async () => {
  process.env.ENABLE_DEMO_TRADES = '1'; process.env.KALSHI_KEY_ID = 'x'; process.env.KALSHI_PRIVATE_KEY = 'y';
  const m = makeMocks({ heldTickers: ['KXNBAGAME-26DEC16MIAMEM-MEM'] });
  const out = await runExecute({ fetchImpl: m.fetchImpl, callImpl: m.callImpl });
  assert.strictEqual(m.posts.length, 0, 'no order when already held');
  const mem = out.candidates.find((c) => c.ticker === 'KXNBAGAME-26DEC16MIAMEM-MEM');
  assert.strictEqual(mem.decision, 'skip_already_held');
}));

test('skips when client_order_id already used (idempotency)', () => withEnv(async () => {
  process.env.ENABLE_DEMO_TRADES = '1'; process.env.KALSHI_KEY_ID = 'x'; process.env.KALSHI_PRIVATE_KEY = 'y';
  const cid = clientOrderIdFor('M3_MODEL_VS_MARKET|KXNBAGAME-26DEC16MIAMEM-MEM|YES|t1', 'KXNBAGAME-26DEC16MIAMEM-MEM');
  const m = makeMocks({ usedIds: [cid] });
  const out = await runExecute({ fetchImpl: m.fetchImpl, callImpl: m.callImpl });
  assert.strictEqual(m.posts.length, 0);
  const mem = out.candidates.find((c) => c.ticker === 'KXNBAGAME-26DEC16MIAMEM-MEM');
  assert.strictEqual(mem.decision, 'skip_already_ordered');
}));

test('rejects when live edge drops below 7c (live re-check)', () => withEnv(async () => {
  process.env.ENABLE_DEMO_TRADES = '1'; process.env.KALSHI_KEY_ID = 'x'; process.env.KALSHI_PRIVATE_KEY = 'y';
  // ask 0.60 vs prob 0.6493: net = 0.0493 - 0.07*0.6*0.4 = 0.0329 < 0.07
  const m = makeMocks({ marketAsk: '0.6000' });
  const out = await runExecute({ fetchImpl: m.fetchImpl, callImpl: m.callImpl });
  assert.strictEqual(m.posts.length, 0, 'no order when live edge < 7c');
  const mem = out.candidates.find((c) => c.ticker === 'KXNBAGAME-26DEC16MIAMEM-MEM');
  assert.strictEqual(mem.decision, 'skip_live_edge_below_7c');
}));

test('refuses when open-position cap reached', () => withEnv(async () => {
  process.env.ENABLE_DEMO_TRADES = '1'; process.env.KALSHI_KEY_ID = 'x'; process.env.KALSHI_PRIVATE_KEY = 'y';
  const held = Array.from({ length: 12 }, (_, i) => `KXNBAGAME-26DEC16T${i}X`);
  const m = makeMocks({ heldTickers: held });
  const out = await runExecute({ fetchImpl: m.fetchImpl, callImpl: m.callImpl });
  assert.strictEqual(m.posts.length, 0);
  assert.strictEqual(out.gates.positions_cap_ok, false);
}));

test('stale signals (>12h) are skipped', () => withEnv(async () => {
  process.env.ENABLE_DEMO_TRADES = '1'; process.env.KALSHI_KEY_ID = 'x'; process.env.KALSHI_PRIVATE_KEY = 'y';
  const dash = dashboardFixture();
  dash.portfolio_paper.open_trades[0].quote_ts = iso(13 * 3600_000);
  const m = makeMocks();
  const fetchImpl = async () => ({ status: 200, json: dash });
  const out = await runExecute({ fetchImpl, callImpl: m.callImpl });
  assert.strictEqual(m.posts.length, 0);
  const mem = out.candidates.find((c) => c.ticker === 'KXNBAGAME-26DEC16MIAMEM-MEM');
  assert.strictEqual(mem.decision, 'skip_stale_signal');
}));

test('fee model matches mission-verified formula', () => {
  assert.ok(Math.abs(feePerContract(0.43) - 0.07 * 0.43 * 0.57) < 1e-12);
  // mission record: 20 contracts @0.43 -> fee_usd 0.34314
  assert.ok(Math.abs(20 * feePerContract(0.43) - 0.34314) < 1e-9);
});
