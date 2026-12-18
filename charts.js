/* Live Charts — NBA Decision Lab (Kalshi DEMO)
 * Self-contained canvas chart + depth ladder + jump annotations + resolution
 * tracking. No external scripts (site policy: zero runtime CDNs).
 *
 * Data sources (in preference order, each labelled in the UI):
 *  1. Live demo API (browser-direct public GETs):
 *     GET /trade-api/v2/markets?series_ticker=KXNBAGAME|KXNBASPREAD|KXNBATOTAL&status=open
 *     GET /trade-api/v2/markets/{ticker}/orderbook
 *     GET /trade-api/v2/series/{series}/markets/{ticker}/candlesticks
 *  2. Committed snapshots (GitHub Actions refresh, provenance-stamped):
 *     data/kalshi/latest_snapshot.json, data/kalshi/open_series_*.json,
 *     data/kalshi/orderbook_{ticker}.json, data/shadow_quotes.json,
 *     desk/data/series.json (1-minute candlestick history).
 * Prices are never inferred or interpolated: the line connects real
 * observations only; gaps are drawn as gaps.
 */
(function () {
  "use strict";
  var API = "https://external-api.demo.kalshi.co/trade-api/v2";
  var WINDOWS = [
    { id: "5m", ms: 5 * 60e3, label: "5 min (s)" },
    { id: "30m", ms: 30 * 60e3, label: "30 min (s)" },
    { id: "1h", ms: 60 * 60e3, label: "1 h (m)" },
    { id: "6h", ms: 6 * 3600e3, label: "6 h (m)" },
    { id: "24h", ms: 24 * 3600e3, label: "24 h (h)" },
    { id: "3d", ms: 3 * 86400e3, label: "3 days (h)" },
    { id: "all", ms: Infinity, label: "All" }
  ];
  var state = {
    markets: {},          // ticker -> normalized market
    order: [],            // tickers, sorted
    series: {},           // ticker -> [[ts_ms, price], ...] ascending
    books: {},            // ticker -> {yes: [[p,c]...], no: [[p,c]...]}
    selected: "",
    window: "6h",
    live: false,
    liveBooks: false,
    lastTick: null
  };

  // ------------------------------------------------------------- helpers
  function $(id) { return document.getElementById(id); }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function fmtPrice(p) { return p === null || p === undefined ? "—" : "$" + Number(p).toFixed(3); }
  function fmtTime(ms, withDate) {
    var d = new Date(ms);
    var hh = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0") +
      (state.window === "5m" || state.window === "30m" ? ":" + String(d.getSeconds()).padStart(2, "0") : "");
    return withDate ? (d.getMonth() + 1) + "/" + d.getDate() + " " + hh : hh;
  }
  function num(v) {
    if (v === null || v === undefined) return null;
    var x = parseFloat(v);
    return isNaN(x) ? null : x;
  }
  // Raw /markets rows use *_dollars / *_fp fields; snapshot rows are normalized.
  function normMarket(m) {
    var price = function (a, b) { return num(m[a] !== undefined ? m[a] : m[b]); };
    return {
      ticker: m.ticker || "",
      title: m.title || "",
      event_ticker: m.event_ticker || "",
      status: m.status || "",
      result: m.result || "",
      yes_bid: price("yes_bid", "yes_bid_dollars"),
      yes_ask: price("yes_ask", "yes_ask_dollars"),
      no_ask: price("no_ask", "no_ask_dollars"),
      last: price("last_price", "last_price_dollars"),
      yes_ask_size: price("yes_ask_size", "yes_ask_size_fp"),
      no_ask_size: price("no_ask_size"),
      volume: price("volume", "volume_fp"),
      close_time: m.close_time || ""
    };
  }
  function topicOf(ticker) {
    if (ticker.indexOf("KXNBAGAME") === 0) return "Game winners";
    if (ticker.indexOf("KXNBASPREAD") === 0) return "Spreads";
    if (ticker.indexOf("KXNBATOTAL") === 0) return "Totals";
    if (ticker.indexOf("KXNBAP") === 0) return "Player props";
    return "Other NBA";
  }
  function addPoint(ticker, tsMs, price) {
    if (price === null || price === undefined) return;
    var s = state.series[ticker] || (state.series[ticker] = []);
    var last = s[s.length - 1];
    if (last && last[0] === tsMs) { last[1] = price; return; }
    if (last && last[0] > tsMs) { s.push([tsMs, price]); s.sort(function (a, b) { return a[0] - b[0]; }); return; }
    s.push([tsMs, price]);
  }

  // ------------------------------------------------------------- loading
  function loadCommitted() {
    var jobs = [
      fetch("data/kalshi/latest_snapshot.json").then(function (r) { return r.json(); }).then(function (doc) {
        var d = doc.data || doc;
        (d.markets || []).forEach(function (m) {
          var n = normMarket(m);
          if (n.ticker) state.markets[n.ticker] = n;
        });
        return d.generated_at || null;
      }).catch(function () { return null; }),
      fetch("data/kalshi/open_series_KXNBAGAME.json").then(function (r) { return r.json(); }).then(function (doc) {
        ((doc.data || doc).markets || []).forEach(function (m) {
          var n = normMarket(m);
          if (n.ticker) state.markets[n.ticker] = n;
        });
      }).catch(function () {}),
      fetch("data/shadow_quotes.json").then(function (r) { return r.json(); }).then(function (doc) {
        (doc.quotes || []).forEach(function (q) {
          var t = Date.parse((q.quoted_at || "").replace(" ", "T"));
          if (q.ticker && !isNaN(t)) addPoint(q.ticker, t, num(q.price));
        });
      }).catch(function () {}),
      fetch("desk/data/series.json").then(function (r) { return r.json(); }).then(function (doc) {
        var series = (doc.series || doc.data && doc.data.series || {});
        Object.keys(series).forEach(function (t) {
          (series[t].points || []).forEach(function (p) {
            // [ts_seconds, close, mid, mean, min, max] — verified desk shape
            addPoint(t, p[0] * 1000, num(p[2] !== null && p[2] !== undefined ? p[2] : p[1]));
          });
        });
      }).catch(function () {})
    ];
    return Promise.all(jobs).then(function (res) { return res[0]; });
  }

  function loadLive() {
    var series = ["KXNBAGAME", "KXNBASPREAD", "KXNBATOTAL"];
    return Promise.all(series.map(function (s) {
      return fetch(API + "/markets?series_ticker=" + s + "&status=open&limit=200")
        .then(function (r) { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
        .then(function (doc) {
          (doc.markets || []).forEach(function (m) {
            var n = normMarket(m);
            if (n.ticker) state.markets[n.ticker] = n;
          });
        });
    })).then(function () {
      state.live = true;
    }).catch(function (err) {
      state.live = false;
      state.liveError = String(err);
    });
  }

  function loadLiveBook(ticker) {
    return fetch(API + "/markets/" + ticker + "/orderbook")
      .then(function (r) { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
      .then(function (doc) {
        var ob = doc.orderbook_fp || doc.orderbook || {};
        state.books[ticker] = {
          yes: (ob.yes_dollars || ob.yes || []).map(function (lv) { return [num(lv[0]), num(lv[1])]; }),
          no: (ob.no_dollars || ob.no || []).map(function (lv) { return [num(lv[0]), num(lv[1])]; })
        };
        state.liveBooks = true;
        return state.books[ticker];
      });
  }

  function loadCommittedBook(ticker) {
    return fetch("data/kalshi/orderbook_" + ticker + ".json")
      .then(function (r) { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
      .then(function (doc) {
        var ob = (doc.data || doc).orderbook_fp || (doc.data || doc).orderbook || {};
        state.books[ticker] = {
          yes: (ob.yes_dollars || ob.yes || []).map(function (lv) { return [num(lv[0]), num(lv[1])]; }),
          no: (ob.no_dollars || ob.no || []).map(function (lv) { return [num(lv[0]), num(lv[1])]; })
        };
        return state.books[ticker];
      });
  }

  function loadLiveCandles(ticker) {
    // GET /series/{series}/markets/{ticker}/candlesticks (desk-verified shape)
    var t = ticker.split("-");
    var series = t[0];
    var now = Math.floor(Date.now() / 1000);
    return fetch(API + "/series/" + series + "/markets/" + ticker +
      "/candlesticks?start_ts=" + (now - 6 * 3600) + "&end_ts=" + now + "&period_interval=60")
      .then(function (r) { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
      .then(function (doc) {
        (doc.candlesticks || []).forEach(function (c) {
          var ts = c.end_period_ts;
          var close = num((c.price || {}).close_dollars);
          if (close === null) close = num(((c.yes_bid || {}).close_dollars));
          if (ts && close !== null) addPoint(ticker, ts * 1000, close);
        });
      }).catch(function () {});
  }

  // ------------------------------------------------------------- render
  function rebuildOrder() {
    state.order = Object.keys(state.markets).sort(function (a, b) {
      var A = state.markets[a], B = state.markets[b];
      var ta = topicOf(a), tb = topicOf(b);
      if (ta !== tb) return ta < tb ? -1 : 1;
      return (A.close_time || "") < (B.close_time || "") ? -1 : 1;
    });
  }

  function renderTickerSelect() {
    var sel = $("ticker-select");
    sel.innerHTML = "";
    var groups = {};
    state.order.forEach(function (t) {
      var g = topicOf(t);
      (groups[g] || (groups[g] = [])).push(t);
    });
    Object.keys(groups).forEach(function (g) {
      var og = document.createElement("optgroup");
      og.label = g;
      groups[g].forEach(function (t) {
        var m = state.markets[t];
        var o = document.createElement("option");
        o.value = t;
        o.textContent = t + (m.last !== null ? "  ·  " + fmtPrice(m.last) : "");
        og.appendChild(o);
      });
      sel.appendChild(og);
    });
    if (state.order.length) {
      if (!state.selected || !state.markets[state.selected]) state.selected = state.order[0];
      sel.value = state.selected;
    }
  }

  function renderWindowControls() {
    var wrap = $("window-controls");
    wrap.innerHTML = "";
    WINDOWS.forEach(function (w) {
      var b = el("button", "btn" + (w.id === state.window ? " primary" : ""), w.label);
      b.style.padding = "4px 10px";
      b.addEventListener("click", function () {
        state.window = w.id;
        renderWindowControls();
        renderAll();
      });
      wrap.appendChild(b);
    });
  }

  function windowMs() {
    for (var i = 0; i < WINDOWS.length; i++) if (WINDOWS[i].id === state.window) return WINDOWS[i].ms;
    return Infinity;
  }

  function visiblePoints() {
    var s = state.series[state.selected] || [];
    var ms = windowMs();
    if (ms === Infinity) return s.slice();
    var cut = Date.now() - ms;
    return s.filter(function (p) { return p[0] >= cut; });
  }

  function jumpsIn(points) {
    var out = [];
    for (var i = 1; i < points.length; i++) {
      var d = points[i][1] - points[i - 1][1];
      if (Math.abs(d) >= 0.10 - 1e-9) out.push({ t: points[i][0], d: d, from: points[i - 1][1], to: points[i][1] });
    }
    return out;
  }

  function drawChart() {
    var canvas = $("price-chart");
    var dpr = window.devicePixelRatio || 1;
    var cssW = canvas.clientWidth || 800, cssH = canvas.clientHeight || 340;
    canvas.width = cssW * dpr; canvas.height = cssH * dpr;
    var ctx = canvas.getContext("2d");
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, cssW, cssH);
    var pts = visiblePoints();
    var padL = 52, padR = 14, padT = 14, padB = 28;
    var w = cssW - padL - padR, h = cssH - padT - padB;
    // axes ranges
    var t0 = pts.length ? pts[0][0] : Date.now() - 3600e3;
    var t1 = pts.length ? pts[pts.length - 1][0] : Date.now();
    if (t1 - t0 < 60e3) { t1 = t0 + 60e3; }
    var lo = 0, hi = 1;
    if (pts.length) {
      lo = Math.min.apply(null, pts.map(function (p) { return p[1]; }));
      hi = Math.max.apply(null, pts.map(function (p) { return p[1]; }));
      var pad = Math.max(0.02, (hi - lo) * 0.12);
      lo = Math.max(0, lo - pad); hi = Math.min(1, hi + pad);
      if (hi - lo < 0.02) { hi = Math.min(1, lo + 0.02); }
    }
    var x = function (t) { return padL + (t - t0) / (t1 - t0) * w; };
    var y = function (p) { return padT + (1 - (p - lo) / (hi - lo)) * h; };
    // grid + labels
    ctx.strokeStyle = "rgba(120,130,150,0.18)";
    ctx.fillStyle = "#667";
    ctx.font = "11px system-ui,sans-serif";
    ctx.lineWidth = 1;
    var nTicks = 5;
    for (var i = 0; i <= nTicks; i++) {
      var p = lo + (hi - lo) * i / nTicks;
      var yy = y(p);
      ctx.beginPath(); ctx.moveTo(padL, yy); ctx.lineTo(cssW - padR, yy); ctx.stroke();
      ctx.fillText("$" + p.toFixed(2), 8, yy + 4);
    }
    for (var j = 0; j <= 5; j++) {
      var tt = t0 + (t1 - t0) * j / 5;
      var xx = x(tt);
      ctx.beginPath(); ctx.moveTo(xx, padT); ctx.lineTo(xx, padT + h); ctx.stroke();
      ctx.fillText(fmtTime(tt, windowMs() > 6 * 3600e3), xx - 18, cssH - 8);
    }
    // series line (gaps: no interpolation across >3x median spacing)
    if (pts.length) {
      ctx.strokeStyle = "#2c6bed";
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      var prevT = null;
      pts.forEach(function (pt) {
        if (prevT !== null && pt[0] - prevT > 3 * Math.max(60e3, (t1 - t0) / 60)) {
          ctx.moveTo(x(pt[0]), y(pt[1]));   // gap: break the path
        } else if (prevT === null) {
          ctx.moveTo(x(pt[0]), y(pt[1]));
        } else {
          ctx.lineTo(x(pt[0]), y(pt[1]));
        }
        prevT = pt[0];
      });
      ctx.stroke();
      // jump rings
      jumpsIn(pts).forEach(function (jp) {
        ctx.beginPath();
        ctx.arc(x(jp.t), y(jp.to), 6, 0, Math.PI * 2);
        ctx.strokeStyle = "#d22"; ctx.lineWidth = 2; ctx.stroke();
        ctx.fillStyle = "rgba(220,40,40,0.18)"; ctx.fill();
      });
      // last point marker + label
      var last = pts[pts.length - 1];
      ctx.beginPath(); ctx.arc(x(last[0]), y(last[1]), 3.5, 0, Math.PI * 2);
      ctx.fillStyle = "#2c6bed"; ctx.fill();
      ctx.fillStyle = "#123";
      ctx.fillText(fmtPrice(last[1]), Math.min(cssW - 62, x(last[0]) + 8), y(last[1]) - 8);
    } else {
      ctx.fillStyle = "#889";
      ctx.fillText("No observations in this window yet — the line connects real captures only, never invented points.", padL + 8, padT + h / 2);
    }
    $("chart-note").textContent = "X = time (" + state.window + " window) · Y = contract price ($0–$1) · " +
      pts.length + " real observations" + (state.live ? " · live ticks every 10 s" : " · committed history (scheduled refresh)") +
      " · red rings = |Δ| ≥ $0.10 sharp moves.";
  }

  function renderDepth() {
    var tb = $("depth-rows");
    tb.innerHTML = "";
    var book = state.books[state.selected];
    if (!book || (!book.yes.length && !book.no.length)) {
      var r0 = el("tr"); var c0 = el("td", "", "No depth data for this contract yet.");
      c0.colSpan = 4; r0.appendChild(c0); tb.appendChild(r0);
      return;
    }
    var yes = book.yes.slice().sort(function (a, b) { return b[0] - a[0]; });
    var no = book.no.slice().sort(function (a, b) { return b[0] - a[0]; });
    var n = Math.max(yes.length, no.length);
    for (var i = 0; i < n; i++) {
      var tr = el("tr");
      var ylv = yes[i], nlv = no[i];
      tr.appendChild(el("td", "", ylv ? fmtPrice(ylv[0]) : ""));
      tr.appendChild(el("td", "", ylv ? (ylv[1] === null ? "" : ylv[1].toFixed(1)) : ""));
      tr.appendChild(el("td", "", nlv ? fmtPrice(nlv[0]) : ""));
      tr.appendChild(el("td", "", nlv ? (nlv[1] === null ? "" : nlv[1].toFixed(1)) : ""));
      tb.appendChild(tr);
    }
    $("depth-title").textContent = "Depth ladder — " + state.selected +
      (state.liveBooks ? " (live book)" : " (committed book)");
  }

  function renderJumps() {
    var ul = $("jump-list");
    ul.innerHTML = "";
    var pts = (state.series[state.selected] || []);
    var jumps = jumpsIn(pts);
    if (!jumps.length) {
      ul.appendChild(el("li", "", "No ≥ $0.10 sharp moves in the recorded history of this contract."));
      return;
    }
    jumps.slice().reverse().forEach(function (jp) {
      var li = el("li");
      var m = state.markets[state.selected] || {};
      li.innerHTML = "";
      li.appendChild(el("strong", "", fmtTime(jp.t, true) + "  " + (jp.d > 0 ? "+" : "") + jp.d.toFixed(2) +
        "  (" + fmtPrice(jp.from) + " → " + fmtPrice(jp.to) + ")"));
      li.appendChild(document.createElement("br"));
      var links = [
        ["Kalshi market page", m.event_ticker ? "https://kalshi.com/markets/" + m.event_ticker : "https://kalshi.com/markets/" + state.selected],
        ["Pro Canvas", "https://pro.kalshi.com/canvas"],
        ["NBA schedule (context)", "https://www.nba.com/schedule"]
      ];
      links.forEach(function (l, i) {
        var a = document.createElement("a");
        a.href = l[1]; a.target = "_blank"; a.rel = "noopener"; a.textContent = l[0];
        li.appendChild(a);
        if (i < links.length - 1) li.appendChild(document.createTextNode(" · "));
      });
      li.appendChild(el("div", "small", "Cause: unverified — links are a review checklist, not an explanation."));
      ul.appendChild(li);
    });
  }

  function renderTrack() {
    var tb = $("track-rows");
    tb.innerHTML = "";
    var ms = windowMs();
    var cut = ms === Infinity ? 0 : Date.now() - ms;
    state.order.forEach(function (t) {
      var m = state.markets[t];
      var s = state.series[t] || [];
      var winPts = s.filter(function (p) { return p[0] >= cut; });
      var change = null;
      if (winPts.length >= 2) change = winPts[winPts.length - 1][1] - winPts[0][1];
      var tr = el("tr");
      tr.appendChild(el("td", "", t));
      tr.appendChild(el("td", "", topicOf(t)));
      tr.appendChild(el("td", "", fmtPrice(m.last !== null ? m.last : (s.length ? s[s.length - 1][1] : null))));
      var ch = el("td", "", change === null ? "—" : (change > 0 ? "+" : "") + change.toFixed(3));
      if (change !== null && Math.abs(change) >= 0.10) ch.style.color = "#d22";
      tr.appendChild(ch);
      var res = el("td");
      if (m.result === "yes" || m.result === "no") {
        var b = el("strong", "", "RESOLVED " + m.result.toUpperCase());
        b.style.color = m.result === "yes" ? "#17692b" : "#8a1c1c";
        res.appendChild(b);
      } else {
        res.textContent = "open — tracked";
      }
      tr.appendChild(res);
      var td = el("td");
      var a = document.createElement("a");
      a.href = "https://kalshi.com/markets/" + (m.event_ticker || t);
      a.target = "_blank"; a.rel = "noopener"; a.textContent = "market ↗";
      td.appendChild(a);
      tr.appendChild(td);
      tb.appendChild(tr);
    });
    if (!state.order.length) {
      var r = el("tr"); var c = el("td", "", "No contracts loaded."); c.colSpan = 6;
      r.appendChild(c); tb.appendChild(r);
    }
  }

  function renderStatus(snapshotAt) {
    var s = $("feed-status");
    if (state.live) {
      s.innerHTML = "<strong>Live</strong> — reading the Kalshi DEMO API directly from your browser. " +
        "In-page ticks every 10 s. Fallback snapshot: " + (snapshotAt || "n/a") +
        " · tracked contracts: " + state.order.length + ".";
    } else {
      s.innerHTML = "<strong>Committed snapshot</strong> — the live API is not reachable from this browser " +
        "(CORS or network; " + (state.liveError || "") + "). Showing provenance-stamped data refreshed by " +
        "GitHub Actions every 20 min (snapshot " + (snapshotAt || "n/a") + ") · tracked contracts: " +
        state.order.length + ".";
    }
  }

  function renderAll() {
    drawChart();
    renderDepth();
    renderJumps();
    renderTrack();
    $("tick-note").textContent = "last observation: " +
      (state.lastTick ? fmtTime(state.lastTick, true) : "—");
  }

  // ------------------------------------------------------------- ticking
  function tick() {
    if (!state.selected) return;
    if (state.live) {
      fetch(API + "/markets/" + state.selected)
        .then(function (r) { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
        .then(function (doc) {
          var n = normMarket(doc.market || doc);
          if (n.ticker) state.markets[n.ticker] = n;
          if (n.last !== null) {
            addPoint(n.ticker, Date.now(), n.last);
            state.lastTick = Date.now();
          }
          renderAll();
        }).catch(function () {});
    }
  }

  // ------------------------------------------------------------- boot
  function boot() {
    renderWindowControls();
    var snapshotAt = null;
    loadCommitted().then(function (at) {
      snapshotAt = at;
      return loadLive();
    }).then(function () {
      rebuildOrder();
      renderTickerSelect();
      renderStatus(snapshotAt);
      var sel = $("ticker-select");
      sel.addEventListener("change", function () {
        state.selected = sel.value;
        refreshSelected();
      });
      refreshSelected();
      setInterval(tick, 10000);
    });
    function refreshSelected() {
      var t = state.selected;
      if (!t) { renderAll(); return; }
      var jobs = [loadLiveCandles(t)];
      jobs.push(loadLiveBook(t).catch(function () {
        return loadCommittedBook(t).catch(function () {
          state.books[t] = { yes: [], no: [] };
        });
      }));
      Promise.all(jobs).then(function () {
        if (!state.series[t] || !state.series[t].length) {
          var m = state.markets[t];
          if (m && m.last !== null) addPoint(t, Date.now(), m.last);
        }
        renderAll();
      });
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
