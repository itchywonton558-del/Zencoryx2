/* NBA Market Terminal: public Kalshi data, no credentials or external runtime. */
(() => {
  'use strict';
  const BASE = 'https://external-api.demo.kalshi.co/trade-api/v2';
  const NBA = 'https://www.nba.com/schedule';
  const INJURY = 'https://official.nba.com/nba-injury-report/';
  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const link = (url, label = 'Source') => url && /^https:\/\//.test(url) ? `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(label)} ↗</a>` : '<span class="muted">Unverified</span>';
  const num = (v) => v === null || v === undefined || v === '' || Number.isNaN(Number(v)) ? null : Number(v);
  const money = (v) => num(v) === null ? '—' : '$' + Number(v).toFixed(2);
  const qty = (v) => num(v) === null ? '—' : Number(v).toLocaleString(undefined, {maximumFractionDigits:2});
  const ts = (v) => { const n = Date.parse(v); return Number.isFinite(n) ? n : null; };
  const stamp = (v) => v ? String(v).replace('T',' ').replace('Z',' UTC').replace('+00:00',' UTC') : '—';
  const age = (v) => { const t = ts(v); if (t === null) return null; return Math.max(0, (Date.now()-t)/1000); };
  const ageText = (v) => { const a = age(v); if (a === null) return '—'; if (a < 60) return Math.floor(a)+'s'; if (a < 3600) return Math.floor(a/60)+'m'; if (a < 86400) return Math.floor(a/3600)+'h'; return Math.floor(a/86400)+'d'; };
  const state = {live:null, history:{}, selected:'', event:'', gran:'minutes', window:86400, direct:false, directAt:null, directError:'', loading:false};
  let directTimer = null;

  function market(ticker) { return (state.live?.markets || []).find(m => m.ticker === ticker); }
  function event(ticker) { return (state.live?.events || []).find(e => e.event_ticker === ticker); }
  function resolved(m) { return m?.result === 'yes' || m?.result === 'no' || m?.status === 'settled' || m?.status === 'finalized'; }
  function source(m) { return m?.source_url || (m?.ticker ? BASE + '/markets/' + encodeURIComponent(m.ticker) : BASE); }
  function eventSource(e) { return e?.source_url || (e?.event_ticker ? BASE + '/events/' + encodeURIComponent(e.event_ticker) : BASE); }
  function eventTitle(e) { return e?.title || (e?.away && e?.home ? e.away+' @ '+e.home : e?.event_ticker || 'NBA event'); }
  function price(m) { const last = num(m?.last_price); if (last !== null && last > 0) return last; const bid = num(m?.yes_bid), ask = num(m?.yes_ask); if (bid === null || ask === null || ask <= bid || (bid === 0 && ask === 1)) return null; return (bid+ask)/2; }

  function setNotice(message, kind='') { const el = $('feed-notice'); el.className = 'mt-notice'+(kind ? ' '+kind : ''); el.innerHTML = message; }
  function setFeed() {
    const live = state.live;
    if (!live) return;
    const a = age(live.latest_market_retrieved_at);
    const mode = state.directAt ? 'DIRECT PUBLIC API' : (live.mode === 'live' ? (a !== null && a <= 900 ? 'GITHUB SNAPSHOT' : 'STALE GITHUB SNAPSHOT') : 'HISTORICAL SNAPSHOT');
    const kind = state.directAt ? 'good' : (a !== null && a <= 900 && live.mode === 'live' ? 'good' : 'warn');
    $('feed-mode').className = 'mt-pill '+kind;
    $('feed-mode').textContent = mode;
    $('metric-age').textContent = state.directAt ? ageText(state.directAt) : ageText(live.latest_market_retrieved_at);
    $('metric-timestamp').textContent = state.directAt ? stamp(state.directAt) : stamp(live.latest_market_retrieved_at);
    if (state.directError) setNotice('<strong>Direct API unavailable:</strong> '+esc(state.directError)+' The published GitHub snapshot remains available.');
    else if (state.directAt) setNotice('<strong>Direct public API:</strong> selected contract refreshed '+esc(stamp(state.directAt))+'. The event list remains from the GitHub-published snapshot; no account credentials are used.');
    else if (live.mode !== 'live' || a === null || a > 900) setNotice('<strong>Historical snapshot:</strong> latest market retrieval '+esc(stamp(live.latest_market_retrieved_at))+'. This is not a current quote. The GitHub job publishes new snapshots when it runs; enable direct public API for browser polling where CORS permits.');
    else setNotice('<strong>GitHub-published snapshot:</strong> latest market retrieval '+esc(stamp(live.latest_market_retrieved_at))+'. Static Pages does not stream; direct public API is optional.');
  }

  function renderMetrics() {
    const markets = state.live?.markets || [], events = state.live?.events || [];
    $('metric-events').textContent = events.length.toLocaleString();
    $('metric-contracts').textContent = markets.length.toLocaleString();
    const yes = markets.filter(m => m.result === 'yes').length, no = markets.filter(m => m.result === 'no').length;
    $('metric-resolved').textContent = yes+' / '+no;
    setFeed();
  }

  function renderEvents() {
    const topic = $('topic-filter').value, status = $('state-filter').value, query = $('search').value.trim().toLowerCase();
    const markets = state.live?.markets || [];
    const byEvent = new Map();
    for (const m of markets) { if (!m.event_ticker) continue; if (!byEvent.has(m.event_ticker)) byEvent.set(m.event_ticker, []); byEvent.get(m.event_ticker).push(m); }
    const events = [...(state.live?.events || [])];
    for (const [ticker, list] of byEvent) if (!events.some(e => e.event_ticker === ticker)) events.push({event_ticker:ticker, title:list[0].title, topic:list[0].topic, source_url:list[0].source_url});
    const filtered = events.filter(e => {
      const list = byEvent.get(e.event_ticker) || [];
      const r = list.length > 0 && list.every(resolved);
      if (topic !== 'all' && e.topic !== topic) return false;
      if (status === 'open' && r) return false;
      if (status === 'resolved' && !r) return false;
      return !query || (eventTitle(e)+' '+e.event_ticker+' '+list.map(m=>m.title).join(' ')).toLowerCase().includes(query);
    }).sort((a,b) => (a.topic || '').localeCompare(b.topic || '') || (a.event_ticker || '').localeCompare(b.event_ticker || ''));
    $('event-count').textContent = filtered.length+' / '+events.length;
    if (!filtered.length) { $('event-list').innerHTML = '<p class="mt-empty">No events match these filters.</p>'; return; }
    let currentTopic = '', html = '';
    for (const e of filtered) {
      if (e.topic !== currentTopic) { currentTopic = e.topic; html += '<p class="mt-topic">'+esc(currentTopic || 'NBA')+'</p>'; }
      const list = byEvent.get(e.event_ticker) || [], r = list.length > 0 && list.every(resolved);
      html += `<button type="button" class="mt-event ${state.event===e.event_ticker?'selected':''}" data-event="${esc(e.event_ticker)}"><i class="mt-event-dot ${r?'resolved':''}"></i><span class="mt-event-copy"><strong>${esc(eventTitle(e))}</strong><small>${esc(e.event_ticker)} · ${r?'resolved':'open / tracked'}</small></span><span>${list.length || '—'}</span></button>`;
    }
    $('event-list').innerHTML = html;
    for (const btn of $('event-list').querySelectorAll('[data-event]')) btn.addEventListener('click', () => selectEvent(btn.dataset.event));
  }

  function selectEvent(ticker) {
    state.event = ticker;
    const list = (state.live?.markets || []).filter(m => m.event_ticker === ticker);
    list.sort((a,b) => Number(!!state.history[b.ticker]?.length)-Number(!!state.history[a.ticker]?.length) || (num(b.volume)||0)-(num(a.volume)||0));
    if (list.length) selectMarket(list[0].ticker, false);
    renderEvents();
  }

  function renderMarketSelect() {
    const markets = state.live?.markets || [];
    const list = state.event ? markets.filter(m => m.event_ticker === state.event) : markets;
    const ordered = [...list].sort((a,b) => (a.series_ticker === 'KXNBAGAME' ? 0 : 1)-(b.series_ticker === 'KXNBAGAME' ? 0 : 1) || (num(b.volume)||0)-(num(a.volume)||0));
    if (!ordered.some(m => m.ticker === state.selected)) state.selected = ordered[0]?.ticker || '';
    $('market-select').innerHTML = ordered.length ? ordered.map(m => `<option value="${esc(m.ticker)}">${esc(m.title || m.ticker)} · ${esc(m.ticker)}</option>`).join('') : '<option value="">No contracts available</option>';
    $('market-select').value = state.selected;
  }

  function selectMarket(ticker, refreshEvent=true) {
    if (!ticker || !market(ticker)) return;
    state.selected = ticker; state.directAt = null; state.directError = '';
    const m = market(ticker);
    if (refreshEvent) state.event = m.event_ticker || '';
    renderMarketSelect(); renderSelected(); renderChart(); renderDepth(); renderEvents(); renderJumps(); setFeed();
    if (state.direct) directRefresh();
  }

  function renderSelected() {
    const m = market(state.selected);
    if (!m) { $('selected-title').textContent = 'No contract selected'; return; }
    const e = event(m.event_ticker);
    $('selected-title').textContent = m.title || m.ticker;
    const basis = num(m.last_price) !== null && num(m.last_price) > 0 ? 'last trade' : (num(m.yes_bid) !== null && num(m.yes_ask) !== null && num(m.yes_ask)>num(m.yes_bid) && !(num(m.yes_bid)===0 && num(m.yes_ask)===1) ? 'mid (derived from bid/ask)' : 'price unverified');
    $('selected-meta').innerHTML = `${esc(m.ticker)} · ${esc(m.status || 'state unverified')} · ${esc(m.topic || 'NBA')} · ${esc(basis)} · ${link(source(m),'Kalshi API')}${m.market_url ? ' · '+link(m.market_url,'Kalshi market') : ''}${e?.nba_source_url ? ' · '+link(e.nba_source_url,'NBA game') : ''}`;
    $('selected-price').textContent = money(price(m));
  }

  function seriesFor(ticker) {
    const points = state.history[ticker] || [];
    for (const kind of ['candle','trade-print','quote']) {
      const list = points.filter(p => p.k === kind && num(p.p) !== null && ts(p.t) !== null).sort((a,b)=>ts(a.t)-ts(b.t));
      if (list.length) return {kind, points:list};
    }
    return {kind:'',points:[]};
  }

  function renderChart() {
    const el = $('price-chart'), m = market(state.selected), series = seriesFor(state.selected);
    if (!m || !series.points.length) { el.innerHTML = '<p class="mt-empty">No recorded price history for this contract. The chart never fabricates data.</p>'; $('chart-note').textContent = 'No history available'; return; }
    const latest = ts(series.points[series.points.length-1].t), end = Date.now()-latest < 900000 ? Date.now() : latest;
    const start = end-state.window*1000;
    const filtered = series.points.filter(p => ts(p.t) >= start && ts(p.t) <= end);
    if (!filtered.length) { el.innerHTML = '<p class="mt-empty">No observations in this window. Choose a longer window.</p>'; $('chart-note').textContent = 'No observations in selected window'; return; }
    const interval = state.gran === 'hours' ? 3600 : state.gran === 'minutes' ? 60 : 1;
    const buckets = new Map();
    for (const p of filtered) { const b = Math.floor(ts(p.t)/(interval*1000))*interval*1000; buckets.set(b,p); }
    const pts = [...buckets.values()].sort((a,b)=>ts(a.t)-ts(b.t));
    const w=760,h=245,l=48,r=18,t=18,b=37,pw=w-l-r,ph=h-t-b;
    const minT = pts.length > 1 ? ts(pts[0].t) : start, maxT = pts.length > 1 ? ts(pts[pts.length-1].t) : end;
    const x = (v) => l+(maxT===minT ? .5 : (ts(v)-minT)/(maxT-minT))*pw;
    const y = (v) => t+ph-(v*ph);
    const path = pts.map((p,i)=>(i?'L':'M')+x(p.t).toFixed(1)+','+y(p.p).toFixed(1)).join(' ');
    const grid = [0,.25,.5,.75,1].map(v=>`<line x1="${l}" x2="${w-r}" y1="${y(v)}" y2="${y(v)}" stroke="#243650" stroke-dasharray="3 4"/><text x="${l-7}" y="${y(v)+3}" text-anchor="end" fill="#91a2bc" font-size="9">$${v.toFixed(2)}</text>`).join('');
    const ticks = Array.from({length:Math.min(6,pts.length)},(_,i)=>pts[Math.round(i*(pts.length-1)/Math.max(1,Math.min(6,pts.length)-1))]);
    const labels = ticks.map(p=>{const d=new Date(p.t); const text=state.gran==='hours'?d.toISOString().slice(5,13).replace('T',' '):state.gran==='minutes'?d.toISOString().slice(11,16):d.toISOString().slice(11,19); return `<text x="${x(p.t)}" y="${h-14}" text-anchor="middle" fill="#91a2bc" font-size="9">${esc(text)}</text>`;}).join('');
    const markers = pts.map((p,i)=>{if(!i)return '';const d=Number((p.p-pts[i-1].p).toFixed(4));if(Math.abs(d)+1e-9<.10)return '';const color=d>0?'#41d7a1':'#ff7186';const context=event(m.event_ticker)?.nba_source_url || NBA;return `<a href="${esc(context)}" target="_blank" rel="noopener"><circle cx="${x(p.t)}" cy="${y(p.p)}" r="5" fill="${color}" stroke="#0a0f18" stroke-width="2"><title>${esc(p.t)}: ${d>0?'+':''}$${d.toFixed(2)}; cause unverified; NBA context</title></circle></a>`;}).join('');
    el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Recorded YES price over time; Y axis USD, X axis UTC ${esc(state.gran)}"><defs><linearGradient id="price-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#4f8cff" stop-opacity=".25"/><stop offset="100%" stop-color="#4f8cff" stop-opacity="0"/></linearGradient></defs>${grid}<path d="${path} L${x(pts[pts.length-1].t)},${t+ph} L${x(pts[0].t)},${t+ph} Z" fill="url(#price-fill)"/><path d="${path}" fill="none" stroke="#4f8cff" stroke-width="2"/>${markers}${labels}<text x="${w-r}" y="${h-2}" text-anchor="end" fill="#60738f" font-size="8">UTC / ${esc(state.gran)}</text></svg>`;
    $('chart-note').textContent = series.kind+' · '+pts.length+' observations · as of '+stamp(series.points[series.points.length-1].t)+(state.gran==='seconds' && series.kind==='candle' ? ' · minute candles only' : '');
  }

  function book(ticker) { return state.live?.books?.[ticker] || null; }
  function renderDepth() {
    const b = book(state.selected), m = market(state.selected);
    if (!b || (!b.yes_bids?.length && !b.no_bids?.length)) { $('depth-status').textContent='No book loaded'; $('depth-status').className='mt-pill neutral'; $('depth-rows').innerHTML='<tr><td colspan="4" class="empty">No published order book for this contract.</td></tr>'; $('depth-chart').innerHTML='<p class="mt-empty">No book; quantities are not inferred.</p>'; return; }
    const yes = new Map((b.yes_bids||[]).map(([p,n])=>[Math.round(p*100),n]));
    const asks = new Map((b.no_bids||[]).map(([p,n])=>[Math.round((1-p)*100),n]));
    const prices = [...new Set([...yes.keys(),...asks.keys()])].sort((a,c)=>a-c);
    const rows = prices.slice(-14).reverse();
    $('depth-status').textContent='As of '+ageText(b.retrieved_at); $('depth-status').className='mt-pill '+(age(b.retrieved_at)<=900?'good':'warn');
    $('depth-rows').innerHTML = rows.map(p=>`<tr><td>$${(p/100).toFixed(2)}</td><td class="up">${yes.has(p)?qty(yes.get(p)):'—'}</td><td class="down">${asks.has(p)?qty(asks.get(p)):'—'}</td><td>${link(b.source_url || source(m),'Book')}</td></tr>`).join('');
    const w=420,h=115,l=33,r=8,t=10,bot=28,pw=w-l-r,ph=h-t-bot,max=Math.max(1,...prices.map(p=>Math.max(yes.get(p)||0,asks.get(p)||0)));
    const bars = prices.map((p,i)=>{const x=l+(i+.5)*pw/prices.length,bw=Math.max(2,pw/prices.length-3),yb=(yes.get(p)||0)/max*ph,ab=(asks.get(p)||0)/max*ph;return `<rect x="${x-bw/2}" y="${t+ph-yb}" width="${bw}" height="${yb}" fill="#41d7a1" opacity=".8"><title>$${(p/100).toFixed(2)} YES bids: ${qty(yes.get(p))}</title></rect><rect x="${x-bw/2}" y="${t+ph-ab}" width="${bw}" height="${ab}" fill="#ff7186" opacity=".55"><title>$${(p/100).toFixed(2)} implied YES asks: ${qty(asks.get(p))}</title></rect>`;}).join('');
    $('depth-chart').innerHTML=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Order book quantities at each YES price"><line x1="${l}" x2="${w-r}" y1="${t+ph}" y2="${t+ph}" stroke="#334761"/>${bars}<text x="${l}" y="${h-7}" fill="#60738f" font-size="8">YES price →</text><text x="${w-r}" y="${h-7}" text-anchor="end" fill="#60738f" font-size="8">contracts</text></svg>`;
  }

  function renderJumps() {
    const jumps = state.live?.jumps || [];
    const selected = jumps.filter(j=>j.ticker===state.selected), rest = jumps.filter(j=>j.ticker!==state.selected);
    const rows = [...selected,...rest].slice(0,15);
    if (!rows.length) { $('jump-rows').innerHTML='<tr><td colspan="6" class="empty">No ≥ $0.10 move in the published history; absence is not evidence of no movement outside the captured window.</td></tr>'; return; }
    $('jump-rows').innerHTML=rows.map(j=>{const m=market(j.ticker),e=event(m?.event_ticker);return `<tr><td>${esc(stamp(j.timestamp))}</td><td>${esc(j.title || j.ticker)}<br><small class="muted">${esc(j.ticker)}</small></td><td>${money(j.from_price)} → ${money(j.to_price)}</td><td class="${j.delta>0?'up':'down'}">${j.delta>0?'+':''}${money(j.delta)}</td><td>${esc(j.kind)}${j.interval_seconds>3600?'<br><small class="muted">Gap '+Math.round(j.interval_seconds/3600)+'h</small>':''}</td><td>${link(j.source_url,'Kalshi source')} · ${link(e?.nba_source_url || NBA,e?.nba_source_url?'NBA game':'NBA schedule')} · ${link(INJURY,'Injury context')}<br><small class="muted">Cause unverified</small></td></tr>`;}).join('');
  }

  function renderResolutions() {
    const rows = (state.live?.markets || []).filter(resolved).sort((a,b)=>(b.settlement_ts||'').localeCompare(a.settlement_ts||''));
    if (!rows.length) { $('resolution-rows').innerHTML='<tr><td colspan="6" class="empty">No resolved contracts in the published snapshot.</td></tr>'; return; }
    $('resolution-rows').innerHTML=rows.slice(0,20).map(m=>`<tr><td>${esc(m.title || m.ticker)}<br><small class="muted">${esc(m.ticker)}</small></td><td>${esc(m.status || 'unverified')}</td><td><strong class="${m.result==='yes'?'up':'down'}">${esc(m.result ? m.result.toUpperCase() : '—')}</strong></td><td>${esc(stamp(m.settlement_ts))}</td><td>${m.nba_cross_check==='match'?'Verified match':m.nba_cross_check==='mismatch'?'Mismatch — flagged':'Unverified'}${m.nba_source_url?' · '+link(m.nba_source_url,'NBA final'):''}</td><td>${link(source(m),'Kalshi API')}</td></tr>`).join('');
  }

  async function execution() {
    const [equity,shadow] = await Promise.all([fetch('data/paper/equity.json',{cache:'no-store'}).then(r=>r.ok?r.json():null).catch(()=>null),fetch('data/shadow_performance.json',{cache:'no-store'}).then(r=>r.ok?r.json():null).catch(()=>null)]);
    const sim = equity?.paper_cash_cents !== undefined ? '$'+(equity.paper_cash_cents/100).toFixed(2) : (shadow?.balance !== undefined ? '$'+Number(shadow.balance).toFixed(2) : '—');
    const bal = equity?.kalshi_demo_balance?.balance_dollars ?? (equity?.kalshi_demo_balance?.balance !== undefined ? equity.kalshi_demo_balance.balance/100 : null);
    $('execution-summary').innerHTML=`<div><span>Simulated cash (not demo)</span><strong>${esc(sim)}</strong><small class="muted">${equity?.settled_picks ?? shadow?.settled_trades ?? 0} settled · ${equity?.open_picks ?? shadow?.open_trades ?? 0} open</small></div><div><span>Kalshi demo account</span><strong>${bal===null?'Unavailable':esc('$'+Number(bal).toFixed(2))}</strong><small class="muted">${bal===null?'Rotated credentials required; no order claimed.':'Separate account balance; not pooled.'}</small></div>`;
  }

  function normalizeDirect(raw) {
    const m = raw?.market || raw || {}, ticker = m.ticker || state.selected, old = market(ticker) || {};
    const out = {...old,ticker,source_url:BASE+'/markets/'+encodeURIComponent(ticker),retrieved_at:new Date().toISOString(),status:m.status || old.status,result:m.result || old.result};
    for (const key of ['yes_bid','yes_ask','no_bid','no_ask','last_price']) if (m[key+'_dollars'] !== undefined) out[key]=num(m[key+'_dollars']);
    for (const key of ['yes_bid_size','yes_ask_size','volume','open_interest']) if (m[key+'_fp'] !== undefined) out[key]=num(m[key+'_fp']);
    return out;
  }
  function normalizeBook(raw,ticker) {
    const b=raw?.orderbook_fp || raw?.orderbook || {};
    const levels=(v,legacy=false)=> (v||[]).map(([p,n])=>[Number(p)/(legacy&&Number(p)>1?100:1),Number(n)]).filter(([p,n])=>Number.isFinite(p)&&Number.isFinite(n)&&n>0);
    return {ticker,yes_bids:levels(b.yes_dollars || b.yes,!b.yes_dollars),no_bids:levels(b.no_dollars || b.no,!b.no_dollars),retrieved_at:new Date().toISOString(),source_url:BASE+'/markets/'+encodeURIComponent(ticker)+'/orderbook'};
  }
  async function directRefresh() {
    if (!state.direct || !state.selected) return;
    const ticker=state.selected;
    try {
      const [mr,br]=await Promise.all([fetch(BASE+'/markets/'+encodeURIComponent(ticker),{cache:'no-store'}),fetch(BASE+'/markets/'+encodeURIComponent(ticker)+'/orderbook',{cache:'no-store'})]);
      if (!mr.ok) throw new Error('market HTTP '+mr.status);
      const raw=await mr.json(), m=normalizeDirect(raw), i=(state.live?.markets||[]).findIndex(x=>x.ticker===ticker);
      if (i>=0) state.live.markets[i]=m; else state.live.markets.push(m);
      if (br.ok) { const b=normalizeBook(await br.json(),ticker); state.live.books ||= {}; state.live.books[ticker]=b; }
      const p=price(m); if (p!==null) { const pts=state.history[ticker] ||= []; pts.push({t:m.retrieved_at,p,s:m.source_url,k:'quote'}); state.history[ticker]=pts.slice(-1000); }
      state.directAt=m.retrieved_at; state.directError=''; renderSelected(); renderChart(); renderDepth(); setFeed();
    } catch(e) { state.directError=e.message || 'CORS or network failure'; state.directAt=null; setFeed(); }
  }

  async function load() {
    if (state.loading) return; state.loading=true; $('refresh').disabled=true;
    try {
      const [live,history] = await Promise.all([fetch('data/market-terminal/live.json',{cache:'no-store'}).then(r=>{if(!r.ok)throw new Error('snapshot HTTP '+r.status);return r.json();}),fetch('data/market-terminal/history.json',{cache:'no-store'}).then(r=>r.ok?r.json():{points:{}})]);
      state.live=live; state.history=history.points || {};
      if (!state.selected) {
        const candidates=(live.markets||[]).filter(m=>m.series_ticker==='KXNBAGAME' && !resolved(m));
        candidates.sort((a,b)=>Number(!!state.history[b.ticker]?.length)-Number(!!state.history[a.ticker]?.length)||(num(b.volume)||0)-(num(a.volume)||0));
        state.selected=candidates[0]?.ticker || (live.markets||[])[0]?.ticker || '';
        state.event=market(state.selected)?.event_ticker || '';
      }
      renderMetrics(); renderEvents(); renderMarketSelect(); renderSelected(); renderChart(); renderDepth(); renderJumps(); renderResolutions(); execution();
      if (state.direct) directRefresh();
    } catch(e) { setNotice('<strong>Snapshot unavailable:</strong> '+esc(e.message)+'. No prices are fabricated. Try refresh or open the official '+link(BASE,'Kalshi demo API')+'.'); }
    finally { state.loading=false; $('refresh').disabled=false; }
  }

  $('refresh').addEventListener('click',()=>{load(); if(state.direct)directRefresh();});
  $('topic-filter').addEventListener('change',renderEvents); $('state-filter').addEventListener('change',renderEvents); $('search').addEventListener('input',renderEvents);
  $('market-select').addEventListener('change',e=>selectMarket(e.target.value));
  for (const btn of document.querySelectorAll('[data-gran]')) btn.addEventListener('click',()=>{state.gran=btn.dataset.gran;for(const b of document.querySelectorAll('[data-gran]'))b.classList.toggle('active',b===btn);renderChart();});
  $('time-window').addEventListener('change',e=>{state.window=Number(e.target.value);renderChart();});
  $('direct-toggle').addEventListener('change',e=>{state.direct=e.target.checked;state.directAt=null;state.directError='';if(directTimer)clearInterval(directTimer);if(state.direct){directRefresh();directTimer=setInterval(directRefresh,15000);}else setFeed();});
  document.addEventListener('keydown',e=>{if(e.key==='/' && !['INPUT','SELECT','TEXTAREA'].includes(document.activeElement?.tagName)){e.preventDefault();$('search').focus();}});
  setInterval(load,60000);
  load();
})();
