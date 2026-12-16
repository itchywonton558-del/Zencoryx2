const test = require('node:test');
const assert = require('node:assert/strict');
const api = require('./review.js');

const teams = 'ATL BOS BKN CHA CHI CLE DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK OKC ORL PHI PHX POR SAC SAS TOR UTA WAS'.split(' ');
const complete = Object.fromEntries(teams.map((team) => [team, { z: 0 }]));

function fakeDocument() {
  const nodes = new Map();
  const get = (id) => { if (!nodes.has(id)) nodes.set(id, { textContent: '', children: [], replaceChildren() { this.children = []; }, appendChild(node) { this.children.push(node); }, get lastChild() { return this.children.at(-1); } }); return nodes.get(id); };
  return { getElementById: get, createElement: () => ({ children: [], appendChild(node) { this.children.push(node); }, get lastChild() { return this.children.at(-1); } }) };
}

test('local seed is never an observed Kalshi account balance', () => {
  const result = api.portfolio({ starting_balance: 1000, balance: 1000, trades: [] });
  assert.equal(result.seed, 1000);
  assert.equal(result.ledger, 1000);
  assert.equal(result.account, null);
  assert.deepEqual(result.trades, []);
  assert.equal(api.currency(result.seed), '$1,000.00');
});

test('account requires an explicit verified demo balance response', () => {
  const valid = { verified: true, balance: 42.5, retrieved_at: '2026-12-16T00:00:00Z', source_url: 'https://external-api.demo.kalshi.co/trade-api/v2/portfolio/balance' };
  assert.equal(api.demoBalance({ demo_account: valid }).value, 42.5);
  assert.equal(api.demoBalance({ demo_account: { ...valid, verified: false } }), null);
  assert.equal(api.demoBalance({ demo_account: { ...valid, source_url: 'https://external-api.kalshi.com/trade-api/v2/portfolio/balance' } }), null);
  assert.equal(api.demoBalance({ demo_account: { ...valid, retrieved_at: '2026-12-16' } }), null);
  assert.equal(api.demoBalance({ demo_account: { ...valid, balance: '42.5' } }), null);
});

test('raw luck pass without scores is flagged and not a pass', () => {
  const status = { built_at: '2026-12-16T07:09:37Z', gates: { gates: [{ gate: 'luck_band', pass: true, detail: 'teams outside: none' }] } };
  const result = api.luck(status);
  assert.equal(result.reported, true);
  assert.equal(result.count, 0);
  assert.equal(result.complete, false);
  assert.equal(result.flagged, true);
  assert.equal(api.luck(null).available, false);
});

test('luck requires 30 distinct canonical teams with finite scores', () => {
  const gate = { gates: { gates: [{ gate: 'luck_band', pass: true }] } };
  assert.equal(api.luck({ ...gate, luck_z: complete }).complete, true);
  assert.equal(api.luck({ ...gate, luck_z: { ...complete, WAS: { z: '0' } } }).complete, false);
  assert.equal(api.luck({ ...gate, luck_z: [{ abbr: 'BOS', z: 0 }, { abbr: 'BOS', z: 1 }, { abbr: 'FAKE', z: 0 }] }).count, 1);
  assert.equal(api.luckScores({ BOS: { z: 'bad', luck_z: 0 } }).BOS, 0);
});

test('settlement sources reject spoofed hosts and insecure URLs', () => {
  assert.equal(api.officialSource('https://www.nba.com/game/example').hostname, 'www.nba.com');
  assert.equal(api.officialSource('https://www.nba.com.evil.test/game/example'), null);
  assert.equal(api.officialSource('http://www.nba.com/game/example'), null);
});

test('portfolio renderer leaves the account cell blank and labels local data', () => {
  const doc = fakeDocument();
  api.renderPortfolio(doc, { starting_balance: 1000, balance: 1000, trades: [] });
  assert.equal(doc.getElementById('paper-seed').textContent, '$1,000.00');
  assert.equal(doc.getElementById('paper-account').textContent, '');
  assert.equal(doc.getElementById('paper-account-label').textContent, 'Not observed — blank by design');
  assert.match(doc.getElementById('portfolio-summary').textContent, /not a Kalshi account balance/);
  assert.equal(doc.getElementById('trade-rows').children.length, 1);
});

test('paper trade rows preserve both fee and PnL alongside their official source', () => {
  const doc = fakeDocument();
  api.renderPortfolio(doc, { trades: [{ strategy_id: 'S1', category: 'single', ticker: 'T', price: 0.5, fee: 0.01, status: 'settled', pnl: -1.25, settlement_source: 'https://www.nba.com/game/example' }] });
  const cells = doc.getElementById('trade-rows').lastChild.children;
  assert.equal(cells[3].textContent, '0.50 · 0.0100');
  assert.equal(cells[4].textContent, 'settled · -1.25');
  assert.equal(cells[5].lastChild.href, 'https://www.nba.com/game/example');
});

test('review renderer flags missing scores even when raw gate says pass', () => {
  const doc = fakeDocument();
  api.renderLuck(doc, { gates: { gates: [{ gate: 'luck_band', pass: true }] } });
  assert.match(doc.getElementById('luck-audit').textContent, /0\/30 finite per-team z-scores/);
  assert.match(doc.getElementById('luck-audit').textContent, /not proof/);
});

test('initialization fetches only local repository artifacts', async () => {
  const doc = fakeDocument();
  doc.getElementById('portfolio-summary');
  doc.getElementById('luck-audit');
  const calls = [];
  const fetcher = async (path) => { calls.push(path); return { ok: true, json: async () => ({}) }; };
  api.init(doc, fetcher);
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(calls.sort(), ['data/paper.json', 'data/status.json']);
});
