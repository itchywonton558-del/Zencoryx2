
// Time-window filtering + sparklines for the live board. Reads the embedded
// window.HISTORY array; no network calls, no third-party scripts.
(function(){
  var HIST = [];
  fetch('data/history.json', {cache:'no-store'}).then(function(r){return r.ok?r.json():null;})
    .then(function(j){ HIST = (j && j.points) || []; render(); })
    .catch(function(){ render(); });
  var WINDOWS = {'5m':5,'15m':15,'1h':60,'6h':360,'1d':1440,'all':1e9};
  var current = 'all';
  function cut(win){
    if(!HIST.length) return [];
    var t = Date.parse(HIST[HIST.length-1].t);
    if(isNaN(t)) return HIST;
    return HIST.filter(function(p){var d=Date.parse(p.t); return !isNaN(d) && (t-d)/60000 <= WINDOWS[win];});
  }
  function series(ticker, pts){
    return pts.filter(function(p){return p.market_ticker===ticker;})
              .sort(function(a,b){return Date.parse(a.t)-Date.parse(b.t);})
              .map(function(p){return p.price;});
  }
  function spark(el, vals){
    if(!vals.length){ el.innerHTML='<span class="note">no captured points in window</span>'; return; }
    var w=260,h=44,min=Math.min.apply(null,vals),max=Math.max.apply(null,vals);
    if(max-min<0.01){max=min+0.01;}
    var d=vals.map(function(v,i){
      var x=(vals.length===1?0:i*(w/(vals.length-1)));
      var y=h-((v-min)/(max-min))*(h-4)-2;
      return (i?'L':'M')+x.toFixed(1)+' '+y.toFixed(1);
    }).join(' ');
    el.innerHTML='<svg class="spark" viewBox="0 0 '+w+' '+h+'" preserveAspectRatio="none">'+
      '<path d="'+d+'" fill="none" stroke="#0b7a58" stroke-width="1.6"/></svg>'+
      '<span class="note">'+min.toFixed(2)+' → '+max.toFixed(2)+' ('+vals.length+' pts)</span>';
  }
  function render(){
    var pts = cut(current);
    document.querySelectorAll('[data-ticker]').forEach(function(el){
      spark(el, series(el.getAttribute('data-ticker'), pts));
    });
    var lbl=document.getElementById('win-label');
    if(lbl){lbl.textContent = current==='all' ? 'all captured points' : 'last '+current;}
  }
  document.querySelectorAll('.controls button[data-win]').forEach(function(b){
    b.addEventListener('click', function(){
      document.querySelectorAll('.controls button[data-win]').forEach(function(x){x.classList.remove('on');});
      b.classList.add('on'); current=b.getAttribute('data-win'); render();
    });
  });
  render();
})();
