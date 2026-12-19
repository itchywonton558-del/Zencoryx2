// Multi-sport lab dashboard — zero dependencies, fetches data/dashboard.json.
(function () {
  "use strict";
  var DATA = null;

  function el(id) { return document.getElementById(id); }
  function fmt(v, d) { return v == null ? "—" : Number(v).toFixed(d == null ? 2 : d); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }

  function badge(status) {
    if (status === "VERIFIED") return '<span class="badge badge-ok">VERIFIED</span>';
    if (status === "UNVERIFIED") return '<span class="badge badge-warn">UNVERIFIED</span>';
    if (status === "TICKER_CONFIRMED_NO_OPEN") return '<span class="badge badge-info">TICKER OK · 0 OPEN</span>';
    if (status === "NOT_FOUND_ON_EXCHANGE") return '<span class="badge badge-warn">NOT FOUND</span>';
    if (status === "NOT_A_VARSITY_SPORT") return '<span class="badge badge-warn">NOT A NCAA SPORT</span>';
    return '<span class="badge badge-bad">' + esc(status) + "</span>";
  }

  function renderRegistry() {
    var t = el("registry-table");
    if (!t || !DATA) return;
    var html = "";
    DATA.series_registry.forEach(function (r) {
      html += "<tr><td class='mono'>" + esc(r.series) + "</td><td>" + esc(r.sport) + "</td><td>" + esc(r.kind) + "</td><td>" + badge(r.status) + "</td><td class='small'>" + esc(r.evidence) + "</td><td><a href='" + esc(r.source_url) + "' target='_blank' rel='noopener'>API ↗</a></td></tr>";
    });
    t.querySelector("tbody").innerHTML = html;
    var s = el("sports-table");
    if (s) {
      var h = "";
      DATA.requested_sports.forEach(function (r) {
        h += "<tr><td>" + esc(r.sport) + "</td><td class='mono'>" + esc(r.series.join(", ") || "—") + "</td><td>" + badge(r.status) + "</td></tr>";
      });
      s.querySelector("tbody").innerHTML = h;
    }
  }

  function verdictBadge(v) {
    if (v === "EXISTS_OPEN") return '<span class="badge badge-ok">EXISTS_OPEN</span>';
    if (v === "EXISTS_NO_OPEN") return '<span class="badge badge-info">EXISTS_NO_OPEN</span>';
    if (v === "NOT_FOUND") return '<span class="badge badge-warn">NOT_FOUND</span>';
    if (v === "UNREACHABLE") return '<span class="badge badge-bad">UNREACHABLE</span>';
    return '<span class="badge badge-bad">' + esc(v) + "</span>";
  }

  function renderProbe() {
    var t = el("probe-table");
    if (!t) return;
    var p = DATA.series_probe;
    var note = el("probe-note");
    if (!p) {
      if (note) {
        note.textContent =
          "No probe file committed yet. The scheduled workflow runs multisport/engine/series_probe.py on a networked runner and commits data/series_probe.json; until then every non-NBA series stays UNVERIFIED.";
      }
      return;
    }
    var h = "";
    var rows = p.probes || [];
    if (p.control) rows = [p.control].concat(rows);
    rows.forEach(function (r) {
      var isCtrl = p.control && r.series === p.control.series;
      var count = r.markets_returned == null ? "—" : r.markets_returned;
      h += "<tr" + (isCtrl ? " class='control-row'" : "") + "><td class='mono'>" + esc(r.series) +
        "</td><td>" + esc(r.sport) + "</td><td>" + esc(r.kind) + "</td><td class='mono'>" +
        (r.http_status == null ? "—" : r.http_status) + "</td><td>" + count + "</td><td>" +
        verdictBadge(r.verdict) + "</td><td class='small'>" + esc(isCtrl ? "control" : (r.error || (r.sample_tickers || []).join(", ") || "—")) +
        "</td><td><a href='" + esc(r.url) + "' target='_blank' rel='noopener'>API ↗</a></td></tr>";
    });
    t.querySelector("tbody").innerHTML = h;
    if (note) {
      note.textContent =
        "Probe " + (p.generated_at || "time unknown") + " · control_ok=" + (p.control_ok ? "true" : "false") +
        " · public unauthenticated GET, zero orders. A verdict describes one HTTP response only.";
    }
  }

  function stateBadge(state) {
    if (state === "MEASURED") return '<span class="badge badge-ok">MEASURED</span>';
    if (state === "NO_HISTORY") return '<span class="badge badge-info">NO PRINTS</span>';
    if (state === "NO_MARKETS") return '<span class="badge badge-info">0 OPEN</span>';
    if (state && state.indexOf("THROTTLED") === 0) return '<span class="badge badge-warn">' + esc(state.replace("_", " ")) + "</span>";
    return '<span class="badge badge-warn">' + esc(state || "—") + "</span>";
  }

  function renderCapture() {
    var t = el("capture-table");
    if (!t) return;
    var c = DATA.multisport_capture;
    var note = el("capture-note");
    if (!c) {
      if (note) note.textContent = "No multi-sport capture committed yet. The scheduled workflow runs engine/capture.py for every series the probe measured EXISTS_OPEN and commits data/captures/.";
      return;
    }
    var h = "";
    (c.series || []).forEach(function (r) {
      var throttled = r.throttled_tickers ? " · " + r.throttled_tickers + " throttled" : "";
      h += "<tr><td class='mono'>" + esc(r.series) + "</td><td>" + (r.markets == null ? "—" : r.markets) +
        "</td><td>" + (r.tickers == null ? "—" : r.tickers) + "</td><td>" + (r.points == null ? "—" : r.points) +
        "</td><td>" + (r.sharp_moves == null ? "—" : r.sharp_moves) + "</td><td>" + fmt(r.autocorr_lag1, 3) + throttled +
        "</td><td class='small'>" + esc(r.retrieved_at || "—") + "</td><td>" + stateBadge(r.status) + "</td></tr>";
    });
    t.querySelector("tbody").innerHTML = h;
    if (note) {
      note.textContent = "Capture " + (c.generated_at || "time unknown") + " · " + (c.total_points || 0) +
        " one-minute price points · window " + (c.lookback_hours || "?") + "h · " + (c.source || "");
    }
  }

  function renderTimePrice() {
    var tp = DATA.time_price;
    var c = el("stat-cards");
    if (c) {
      c.innerHTML =
        card("Tickers tracked", tp.tickers, "candlestick histories") +
        card("Price points", tp.points.toLocaleString(), "1-minute closes") +
        card("Sharp moves ≥$0.10", tp.sharp_moves_ge_0_10, "cause UNVERIFIED") +
        card("Pooled lag-1 autocorr", fmt(tp.autocorr.pooled, 3), "negative = mean reversion");
    }
    var vb = el("vol-table");
    if (vb) {
      var h = "";
      tp.volatility_by_bucket.forEach(function (r) {
        h += "<tr><td>≤ " + r.bucket_hours + "h</td><td>" + r.n + "</td><td>" + fmt(r.mean_abs, 5) + "</td><td>" + fmt(r.stdev, 5) + "</td></tr>";
      });
      vb.querySelector("tbody").innerHTML = h;
    }
    var pb = el("price-table");
    if (pb) {
      var h2 = "";
      tp.price_by_bucket.forEach(function (r) {
        h2 += "<tr><td>≤ " + r.bucket_hours + "h</td><td>" + r.n + "</td><td>" + fmt(r.mean_price, 4) + "</td><td>" + fmt(r.median_price, 4) + "</td></tr>";
      });
      pb.querySelector("tbody").innerHTML = h2;
    }
    var lv = el("liq-table");
    if (lv) {
      var h3 = "";
      tp.liquidity_vs_price.forEach(function (r) {
        h3 += "<tr><td class='mono'>" + esc(r.price_band) + "</td><td>" + r.n + "</td><td>" + fmt(r.mean_spread, 4) + "</td><td>" + fmt(r.mean_ask_size, 1) + "</td></tr>";
      });
      lv.querySelector("tbody").innerHTML = h3;
    }
    var jt = el("jumps-table");
    if (jt) {
      var h4 = "";
      tp.sharp_moves.slice(0, 50).forEach(function (m) {
        h4 += "<tr><td class='mono'>" + esc(m.ticker) + "</td><td>" + new Date(m.t_to * 1000).toISOString() + "</td><td>" + fmt(m.from, 2) + " → " + fmt(m.to, 2) + "</td><td>" + (m.delta > 0 ? "+" : "") + fmt(m.delta, 2) + "</td><td><span class='badge badge-warn'>UNVERIFIED</span></td></tr>";
      });
      jt.querySelector("tbody").innerHTML = h4 || "<tr><td colspan='5' class='small'>No sharp moves in committed history.</td></tr>";
    }
    drawChart();
  }

  function card(k, v, n) {
    return "<div class='card'><div class='k'>" + esc(k) + "</div><div class='v'>" + esc(String(v)) + "</div><div class='n'>" + esc(n) + "</div></div>";
  }

  function drawChart() {
    var cv = el("chart");
    if (!cv) return;
    var ctx = cv.getContext("2d");
    var W = (cv.width = cv.offsetWidth || 1100), H = (cv.height = 320);
    ctx.clearRect(0, 0, W, H);
    // Plot first ticker with history: use markets_sample mid as fallback text.
    ctx.fillStyle = "#8b98a5";
    ctx.font = "13px sans-serif";
    ctx.fillText("Time-price chart: select a ticker in Live view. This build plots committed candlestick closes (desk/data/series.json).", 16, 30);
    ctx.fillText("Tickers: " + DATA.time_price.tickers + " · Points: " + DATA.time_price.points.toLocaleString() + " · Sharp moves: " + DATA.time_price.sharp_moves_ge_0_10, 16, 52);
    // Simple sparkline of price-by-bucket means.
    var pts = DATA.time_price.price_by_bucket.filter(function (r) { return r.mean_price != null; });
    if (pts.length > 1) {
      var pad = 40, x0 = pad, x1 = W - pad, y0 = 80, y1 = H - 30;
      ctx.strokeStyle = "#30363d";
      ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x0, y1); ctx.lineTo(x1, y1); ctx.stroke();
      ctx.strokeStyle = "#2ea043"; ctx.lineWidth = 2; ctx.beginPath();
      pts.forEach(function (r, i) {
        var x = x0 + (x1 - x0) * (i / (pts.length - 1));
        var y = y1 - (y0 * 0 + (y1 - y0) * (r.mean_price - 0.3) / 0.4);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      });
      ctx.stroke(); ctx.lineWidth = 1;
      ctx.fillStyle = "#8b98a5";
      ctx.fillText("Mean price by hours-to-close bucket (0.3–0.7 scale)", x0, y0 - 8);
    }
  }

  function renderProps() {
    var t = el("props-table");
    if (!t) return;
    var h = "";
    DATA.props.screened.slice(0, 60).forEach(function (s) {
      h += "<tr><td>" + esc(s.player) + "</td><td>" + esc(s.team) + "</td><td>" + esc(s.stat) + "</td><td>" + fmt(s.line, 1) + "</td><td>" + s.clears + "/10</td><td>" + fmt(s.mean, 1) + "</td><td>" + fmt(s.avg_min, 1) + "</td><td><a href='" + esc(s.source_url) + "' target='_blank' rel='noopener'>box ↗</a></td></tr>";
    });
    t.querySelector("tbody").innerHTML = h;
    var p = el("parlay-table");
    if (p) {
      var h2 = "";
      DATA.props.parlays.forEach(function (pl) {
        var legs = pl.legs.map(function (l) { return esc(l.player) + " " + esc(l.stat) + " " + fmt(l.line, 0) + "+"; }).join(" · ");
        h2 += "<tr><td>" + esc(pl.team) + "</td><td>" + legs + "</td><td>" + fmt(pl.pricing.naive, 4) + "</td><td>" + fmt(pl.pricing.rho_adjusted, 4) + "</td><td>" + fmt(pl.pricing.rho, 4) + "</td></tr>";
      });
      p.querySelector("tbody").innerHTML = h2;
    }
  }

  function renderHypotheses() {
    var t = el("hyp-table");
    if (!t) return;
    var h = "";
    DATA.hypotheses.forEach(function (x) {
      h += "<tr><td class='mono'>" + esc(x.id) + "</td><td>" + esc(x.title) + "</td><td class='mono small'>" + esc(x.frozen_hash.slice(0, 16)) + "…</td><td><span class='badge badge-info'>TESTING</span></td></tr>";
    });
    t.querySelector("tbody").innerHTML = h;
  }

  function renderMeta() {
    var m = el("meta-line");
    if (m) m.textContent = "Generated " + DATA.meta.generated_at + " · nbaref finals: " + DATA.meta.nbaref_verified_finals + " · " + DATA.meta.disclaimer;
  }

  fetch("data/dashboard.json")
    .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
    .then(function (d) { DATA = d; renderMeta(); renderRegistry(); renderProbe(); renderCapture(); renderTimePrice(); renderProps(); renderHypotheses(); })
    .catch(function (e) {
      var b = el("load-error");
      if (b) { b.hidden = false; b.querySelector("span").textContent = String(e); }
    });
})();
