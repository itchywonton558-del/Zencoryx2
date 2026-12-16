const root = 'https://external-api.demo.kalshi.co/trade-api/v2/markets';
const list = root + '?series_ticker=KXNBAGAME&status=open&limit=100';
function price(value) {
  return typeof value === 'string' && /^(0(\.\d+)?|1(\.0+)?)$/.test(value) ? Number(value) : null;
}
function jumps(samples) {
  return samples.slice(1).filter(([t,p],i) => t-samples[i][0]<=15000 && Math.abs(p-samples[i][1])>=.1-1e-10);
}
if (typeof module !== 'undefined') module.exports = {price,jumps};
else watch();
function watch() {
  const $ = id => document.getElementById(id);
  const menu = $('market'), canvas = document.querySelector('canvas');
  const history = new Map();
  const clock = t => new Date(t).toLocaleTimeString();
  let timer, generation = 0, discovered = 0;
  $('source').href = list;
  function draw() {
    const end = Date.now(), span = Number($('windowSize').value)*1000;
    const points = (history.get(menu.value)||[]).filter(([t])=>end-t<=span);
    const w = canvas.width = canvas.clientWidth, h = canvas.height = 300;
    const c = canvas.getContext('2d');
    c.font='12px system-ui'; c.fillStyle='#52665d';
    for(let i=0;i<=4;i++) {
      const y=15+i*60;
      c.fillText((1-i/4).toFixed(2),0,y+4);
      c.fillStyle='#e2ebe6'; c.fillRect(40,y,w-50,1); c.fillStyle='#52665d';
    }
    c.fillText(clock(end-span),40,h-10); c.textAlign='right'; c.fillText(clock(end),w-10,h-10);
    c.strokeStyle=c.fillStyle='#087959'; c.lineWidth=2; c.beginPath();
    points.forEach(([t,p],i)=>{
      const x=w-10-(end-t)/span*(w-50), y=255-240*p;
      if(!i || t-points[i-1][0]>15000) c.moveTo(x,y); else c.lineTo(x,y);
      c.fillRect(x-2,y-2,4,4);
    });
    c.stroke(); $('moves').replaceChildren();
    for(const sample of jumps(points).reverse()) {
      const li=document.createElement('li'), prev=points[points.indexOf(sample)-1];
      li.textContent=`${clock(sample[0])} · $${prev[1]} → $${sample[1]}`;
      $('moves').append(li);
    }
    if(!$('moves').children.length) $('moves').textContent='No qualifying observations in this window.';
  }
  async function get(url) {
    const response=await fetch(url,{cache:'no-store',signal:AbortSignal.timeout(8000)});
    if(!response.ok) throw Error();
    return response.json();
  }
  async function refresh() {
    clearTimeout(timer);
    const id=++generation;
    try {
      if(Date.now()-discovered>60000) {
        const data=await get(list).catch(()=>null);
        if(id!==generation) return;
        if(Array.isArray(data?.markets)) {
          for(const m of data.markets) {
            if(!/^KXNBAGAME-[A-Z0-9-]+$/.test(m.ticker)||history.has(m.ticker)) continue;
            if(!history.size) menu.replaceChildren();
            history.set(m.ticker,[]); menu.add(new Option(m.ticker,m.ticker));
          }
          discovered=Date.now();
        }
      }
      const key=menu.value;
      if(!history.has(key)) throw Error();
      const url=root+'/'+key;
      $('source').href=url; $('book').href=url+'/orderbook';
      const {market:m}=await get(url);
      if(id!==generation) return;
      if(m?.ticker!==key) throw Error();
      const now=Date.now(), p=price(m.last_price_dollars);
      if(p!==null) history.set(key,[...history.get(key),[now,p]].slice(-361));
      const result=['yes','no'].includes(m.result)?m.result.toUpperCase():'unverified';
      const size=/^\d+(\.\d+)?$/.test(m.yes_ask_size_fp)?m.yes_ask_size_fp:'unverified';
      $('quote').textContent=`YES last ${p??'unverified'} · Ask ${price(m.yes_ask_dollars)??'unverified'} · Ask contracts ${size} · Result ${result}`;
      $('status').textContent=`Retrieved ${clock(now)} · ${m.status??'unverified'} · demo only`;
    } catch {
      if(id!==generation) return;
      $('quote').textContent=''; $('status').textContent='No readable market · unverified. Historical samples only. Retrying…';
    }
    draw(); timer=setTimeout(refresh,10000);
  }
  menu.onchange=()=>{ $('quote').textContent=''; $('status').textContent='Refreshing…'; draw(); refresh(); };
  $('windowSize').onchange=window.onresize=draw;
  draw(); refresh();
}
