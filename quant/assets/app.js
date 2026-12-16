/* Zencoryx2 Quant Lab — zero-CDN interactive charts, WebCrypto ledger verifier & copula calculator */
(function () {
  "use strict";

  // 1. Live search filter for any table with data-filter-input="tableId"
  document.querySelectorAll("[data-filter-input]").forEach(function (inp) {
    var tableId = inp.getAttribute("data-filter-input");
    var tbl = document.getElementById(tableId);
    if (!tbl) return;
    inp.addEventListener("input", function () {
      var q = inp.value.trim().toLowerCase();
      tbl.querySelectorAll("tbody tr").forEach(function (tr) {
        tr.style.display = !q || tr.textContent.toLowerCase().indexOf(q) !== -1 ? "" : "none";
      });
    });
  });

  // 2. Client-side WebCrypto SHA-256 ledger verifier (bet.html)
  var verifyBtn = document.getElementById("btn-verify-ledger");
  if (verifyBtn) {
    verifyBtn.addEventListener("click", async function () {
      var out = document.getElementById("ledger-verify-out");
      if (!out) return;
      out.textContent = "Verifying SHA-256 hash chain in browser via WebCrypto...";
      try {
        var resp = await fetch("./data/ledger.jsonl", { cache: "no-store" });
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        var text = await resp.text();
        var lines = text.trim().split(/\r?\n/).filter(Boolean);
        var prev = "0".repeat(64);
        var problems = [];
        for (var i = 0; i < lines.length; i++) {
          var row = JSON.parse(lines[i]);
          if (row.seq !== i) problems.push("seq mismatch at " + i);
          if (row.prev_hash !== prev) problems.push("prev_hash break at " + i);
          var body = {
            kind: row.kind,
            payload: row.payload,
            prev_hash: row.prev_hash,
            seq: row.seq,
            timestamp_utc: row.timestamp_utc
          };
          var canon = canonicalJSON(body);
          var buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(canon));
          var hex = Array.from(new Uint8Array(buf)).map(function (b) { return b.toString(16).padStart(2, "0"); }).join("");
          if (hex !== row.entry_hash) problems.push("hash tamper at seq " + i);
          prev = row.entry_hash;
        }
        if (problems.length === 0) {
          out.innerHTML = '<span class="pill pill-ok">CHAIN INTACT</span> Verified ' + lines.length + "/" + lines.length + " entries locally. Head: <code>" + prev.slice(0, 16) + "...</code>";
        } else {
          out.innerHTML = '<span class="pill pill-bad">TAMPER DETECTED</span> ' + problems.join("; ");
        }
      } catch (err) {
        out.textContent = "Could not verify ledger: " + err.message;
      }
    });
  }

  function canonicalJSON(obj) {
    if (obj === null || typeof obj !== "object") return JSON.stringify(obj);
    if (Array.isArray(obj)) return "[" + obj.map(canonicalJSON).join(",") + "]";
    var keys = Object.keys(obj).sort();
    return "{" + keys.map(function (k) { return JSON.stringify(k) + ":" + canonicalJSON(obj[k]); }).join(",") + "}";
  }

  // 3. Interactive Gaussian Copula Parlay Calculator (parlays.html)
  var p1El = document.getElementById("calc-p1");
  var p2El = document.getElementById("calc-p2");
  var rhoEl = document.getElementById("calc-rho");
  if (p1El && p2El && rhoEl) {
    function erf(x) {
      var s = x >= 0 ? 1 : -1;
      x = Math.abs(x);
      var t = 1 / (1 + 0.3275911 * x);
      var y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x);
      return s * y;
    }
    function normCdf(z) { return 0.5 * (1 + erf(z / Math.SQRT2)); }
    function normPpf(p) {
      p = Math.max(1e-9, Math.min(1 - 1e-9, p));
      var a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.357751867269, -30.66479806614716, 2.506628277459239];
      var b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572];
      var c = [-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783];
      var d = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416];
      var q, r;
      if (p < 0.02425) {
        q = Math.sqrt(-2 * Math.log(p));
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1);
      }
      if (p <= 0.97575) {
        q = p - 0.5; r = q * q;
        return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5]) * q / (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1);
      }
      q = Math.sqrt(-2 * Math.log(1 - p));
      return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1);
    }
    function copula(p1, p2, rho) {
      var z1 = normPpf(p1), z2 = normPpf(p2);
      var base = p1 * p2;
      if (Math.abs(rho) < 1e-6) return base;
      var n = 60, h = rho / n, sum = 0;
      for (var i = 0; i <= n; i++) {
        var u = i * h;
        var den = 1 - u * u;
        var f = Math.exp(-(z1*z1 - 2*u*z1*z2 + z2*z2) / (2*den)) / (2*Math.PI*Math.sqrt(den));
        sum += (i === 0 || i === n ? 1 : (i % 2 === 1 ? 4 : 2)) * f;
      }
      var val = base + (h / 3) * sum;
      return Math.max(Math.max(0, p1 + p2 - 1), Math.min(Math.min(p1, p2), val));
    }
    function fee(p, mult) { return Math.ceil(0.07 * mult * p * (1 - p) * 10000 - 1e-12) / 10000; }
    function updateCalc() {
      var p1 = parseFloat(p1El.value), p2 = parseFloat(p2El.value), rho = parseFloat(rhoEl.value);
      var naive = p1 * p2;
      var joint = copula(p1, p2, rho);
      var diff = (joint - naive) * 100;
      var fMve = fee(joint, 2.0);
      var fStd = fee(joint, 1.0);
      document.getElementById("calc-p1-v").textContent = (p1 * 100).toFixed(0) + "%";
      document.getElementById("calc-p2-v").textContent = (p2 * 100).toFixed(0) + "%";
      document.getElementById("calc-rho-v").textContent = (rho >= 0 ? "+" : "") + rho.toFixed(2);
      document.getElementById("calc-naive").textContent = "$" + naive.toFixed(4);
      document.getElementById("calc-joint").textContent = "$" + joint.toFixed(4);
      document.getElementById("calc-diff").textContent = (diff >= 0 ? "+" : "") + diff.toFixed(2) + "c";
      document.getElementById("calc-bounds").textContent = "$" + Math.max(0, p1 + p2 - 1).toFixed(3) + " .. $" + Math.min(p1, p2).toFixed(3);
      document.getElementById("calc-fee").textContent = "$" + fStd.toFixed(4) + " / $" + fMve.toFixed(4);
    }
    [p1El, p2El, rhoEl].forEach(function (el) { el.addEventListener("input", updateCalc); });
    updateCalc();
  }

  // 4. Interactive Live Price-vs-Time Chart & Orderbook Depth (live.html)
  var chartRoot = document.getElementById("live-chart-svg");
  var dataNode = document.getElementById("live-feed-data");
  if (chartRoot && dataNode) {
    var feed = JSON.parse(dataNode.textContent);
    var sel = document.getElementById("ticker-select");
    var tip = document.getElementById("chart-tip");
    var winBtns = document.querySelectorAll("[data-window-sec]");
    var activeWindowSec = 0; // 0 = All

    function renderSeries() {
      var ticker = sel.value;
      var raw = (feed.series && feed.series[ticker]) || [];
      if (!raw.length) {
        chartRoot.innerHTML = '<text x="20" y="40" fill="#64748b" font-size="13">No print history captured for ' + ticker + '.</text>';
        return;
      }
      var parsed = raw.map(function (pt) { return { ms: Date.parse(pt[0]), ts: pt[0], p: pt[1] }; }).filter(function (x) { return !isNaN(x.ms); });
      var tMax = parsed[parsed.length - 1].ms;
      var pts = activeWindowSec > 0 ? parsed.filter(function (x) { return x.ms >= tMax - activeWindowSec * 1000; }) : parsed;
      if (pts.length < 2) pts = parsed.slice(-Math.min(10, parsed.length));
      var W = 820, H = 260, padL = 48, padR = 16, padT = 18, padB = 34;
      var xMin = pts[0].ms, xMax = Math.max(pts[pts.length - 1].ms, xMin + 1000);
      function xOf(ms) { return padL + (ms - xMin) / (xMax - xMin) * (W - padL - padR); }
      function yOf(p) { return padT + (1 - p) * (H - padT - padB); }
      var svg = [];
      // Grid lines at 0.00, 0.25, 0.50, 0.75, 1.00
      [0, 0.25, 0.5, 0.75, 1].forEach(function (v) {
        var y = yOf(v);
        svg.push('<line x1="' + padL + '" y1="' + y + '" x2="' + (W - padR) + '" y2="' + y + '" stroke="#e2e8f0" stroke-dasharray="3,3"/>');
        svg.push('<text x="' + (padL - 8) + '" y="' + (y + 4) + '" text-anchor="end" fill="#64748b" font-size="11">$' + v.toFixed(2) + '</text>');
      });
      var dStr = pts.map(function (pt, i) { return (i === 0 ? "M" : "L") + xOf(pt.ms).toFixed(1) + "," + yOf(pt.p).toFixed(1); }).join(" ");
      svg.push('<path d="' + dStr + '" fill="none" stroke="#3730a3" stroke-width="2.2"/>');
      // Highlight sharp moves >= $0.10
      for (var i = 1; i < pts.length; i++) {
        if (Math.abs(pts[i].p - pts[i - 1].p) >= 0.10) {
          svg.push('<circle cx="' + xOf(pts[i].ms).toFixed(1) + '" cy="' + yOf(pts[i].p).toFixed(1) + '" r="5" fill="#fff1f2" stroke="#be123c" stroke-width="2"/>');
        }
      }
      // Last point dot
      var last = pts[pts.length - 1];
      svg.push('<circle cx="' + xOf(last.ms).toFixed(1) + '" cy="' + yOf(last.p).toFixed(1) + '" r="4" fill="#3730a3"/>');
      // X-axis endpoints
      svg.push('<text x="' + padL + '" y="' + (H - 10) + '" fill="#64748b" font-size="10.5">' + pts[0].ts.slice(5, 19).replace("T", " ") + 'Z</text>');
      svg.push('<text x="' + (W - padR) + '" y="' + (H - 10) + '" text-anchor="end" fill="#64748b" font-size="10.5">' + last.ts.slice(5, 19).replace("T", " ") + 'Z</text>');
      chartRoot.innerHTML = svg.join("");
      tip.textContent = ticker + " | " + pts.length + " prints shown | Last: $" + last.p.toFixed(4) + " at " + last.ts + " | Red rings = >=$0.10 jumps";
    }

    function renderBook() {
      var ticker = sel.value;
      var box = document.getElementById("book-depth");
      if (!box) return;
      var bk = (feed.orderbooks || []).find(function (b) { return b.ticker === ticker; }) || (feed.orderbooks || [])[0];
      if (!bk) { box.textContent = "No order book snapshot available."; return; }
      var allSz = (bk.yes_bids || []).concat(bk.no_bids || []).map(function (x) { return Number(x[1]); });
      var maxSz = Math.max.apply(null, allSz.concat([1]));
      var html = '<div style="margin-bottom:8px;font-size:12px;"><strong>' + bk.ticker + '</strong> · Best YES Bid: <b>$' + (bk.best_yes_bid != null ? bk.best_yes_bid.toFixed(2) : "—") + '</b> · Ask: <b>$' + (bk.best_yes_ask != null ? bk.best_yes_ask.toFixed(2) : "—") + '</b> · Spread: <b>' + (bk.spread != null ? (bk.spread * 100).toFixed(1) + "c" : "—") + '</b></div>';
      html += '<div style="font-size:11px;font-weight:700;color:#047857;margin:6px 0 2px;">YES Bids (contracts)</div>';
      (bk.yes_bids || []).forEach(function (lvl) {
        var w = Math.max(2, (Number(lvl[1]) / maxSz) * 100);
        html += '<div class="depth-row"><span>$' + Number(lvl[0]).toFixed(2) + '</span><div class="depth-bar-track"><div class="depth-bar-yes" style="width:' + w.toFixed(1) + '%"></div></div><span class="num">' + Number(lvl[1]).toFixed(0) + '</span></div>';
      });
      html += '<div style="font-size:11px;font-weight:700;color:#be123c;margin:8px 0 2px;">NO Bids (contracts)</div>';
      (bk.no_bids || []).forEach(function (lvl) {
        var w = Math.max(2, (Number(lvl[1]) / maxSz) * 100);
        html += '<div class="depth-row"><span>$' + Number(lvl[0]).toFixed(2) + '</span><div class="depth-bar-track"><div class="depth-bar-no" style="width:' + w.toFixed(1) + '%"></div></div><span class="num">' + Number(lvl[1]).toFixed(0) + '</span></div>';
      });
      box.innerHTML = html;
    }

    sel.addEventListener("change", function () { renderSeries(); renderBook(); });
    winBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        winBtns.forEach(function (b) { b.classList.remove("active"); });
        btn.classList.add("active");
        activeWindowSec = parseInt(btn.getAttribute("data-window-sec"), 10) || 0;
        renderSeries();
      });
    });
    renderSeries();
    renderBook();

    // Optional live CORS refresh button (unauthenticated public Kalshi Demo GET)
    var refreshBtn = document.getElementById("btn-refresh-kalshi");
    if (refreshBtn) {
      refreshBtn.addEventListener("click", async function () {
        var st = document.getElementById("live-refresh-status");
        st.textContent = "Fetching live public Kalshi Demo quotes...";
        try {
          var r = await fetch("https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=open&limit=12");
          if (!r.ok) throw new Error("HTTP " + r.status);
          var j = await r.json();
          var mkts = j.markets || [];
          st.innerHTML = '<span class="pill pill-ok">LIVE</span> Loaded ' + mkts.length + " open KXNBAGAME markets directly from Kalshi Demo API at " + new Date().toISOString();
          var grid = document.getElementById("live-cors-rows");
          if (grid) {
            grid.innerHTML = mkts.map(function (m) {
              var ev = m.event_ticker.toLowerCase();
              return '<tr><td class="mono">' + m.ticker + '</td><td>' + (m.title || "") + '</td><td class="num">$' + (m.yes_bid_dollars || "0.00") + '</td><td class="num">$' + (m.yes_ask_dollars || "0.00") + '</td><td class="num">' + (m.volume_fp || "0") + '</td><td><a href="https://kalshi.com/markets/kxnbagame/x/' + ev + '" target="_blank" rel="noopener">Market</a></td></tr>';
            }).join("");
          }
        } catch (err) {
          st.innerHTML = '<span class="pill pill-warn">OFFLINE</span> Live CORS fetch unavailable (' + err.message + "); showing committed snapshot.";
        }
      });
    }
  }
})();
