/* Lightweight client-side interactivity (no external dependencies, offline-safe). */
(function () {
  "use strict";

  // 1. Mobile navigation toggle
  var toggle = document.getElementById("nav-toggle");
  var nav = document.getElementById("main-nav");
  if (toggle && nav) {
    toggle.addEventListener("click", function () {
      var open = nav.classList.toggle("open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  // 2. Parse optional inline JSON payload
  function readPageData(id) {
    var el = document.getElementById(id || "page-data");
    if (!el) return null;
    try { return JSON.parse(el.textContent); } catch (e) { return null; }
  }

  // 3. Generic table search + filter
  document.querySelectorAll("[data-filter-table]").forEach(function (ctrl) {
    var tableId = ctrl.getAttribute("data-filter-table");
    var table = document.getElementById(tableId);
    if (!table) return;
    function apply() {
      var controls = document.querySelectorAll('[data-filter-table="' + tableId + '"]');
      var rows = table.querySelectorAll("tbody tr");
      rows.forEach(function (tr) {
        var show = true;
        controls.forEach(function (c) {
          var kind = c.getAttribute("data-filter-kind") || "text";
          var val = (c.value || "").trim().toLowerCase();
          if (!val || val === "all") return;
          if (kind === "text") {
            if (tr.textContent.toLowerCase().indexOf(val) === -1) show = false;
          } else {
            var attr = (tr.getAttribute("data-" + kind) || "").toLowerCase();
            if (attr !== val) show = false;
          }
        });
        tr.classList.toggle("is-hidden", !show);
      });
    }
    ctrl.addEventListener("input", apply);
    ctrl.addEventListener("change", apply);
  });

  // 4. Generic table column sorting
  document.querySelectorAll("th[data-sort]").forEach(function (th) {
    th.addEventListener("click", function () {
      var table = th.closest("table");
      var tbody = table.querySelector("tbody");
      var idx = Array.prototype.indexOf.call(th.parentNode.children, th);
      var type = th.getAttribute("data-sort");
      var asc = th.getAttribute("data-dir") !== "asc";
      th.parentNode.querySelectorAll("th").forEach(function (h) { h.removeAttribute("data-dir"); });
      th.setAttribute("data-dir", asc ? "asc" : "desc");
      var rows = Array.prototype.slice.call(tbody.querySelectorAll("tr"));
      rows.sort(function (a, b) {
        var av = a.children[idx] ? (a.children[idx].getAttribute("data-val") || a.children[idx].textContent.trim()) : "";
        var bv = b.children[idx] ? (b.children[idx].getAttribute("data-val") || b.children[idx].textContent.trim()) : "";
        if (type === "num") {
          var an = parseFloat(av.replace(/[^0-9.\-]/g, ""));
          var bn = parseFloat(bv.replace(/[^0-9.\-]/g, ""));
          if (isNaN(an)) an = -1e18;
          if (isNaN(bn)) bn = -1e18;
          return asc ? an - bn : bn - an;
        }
        return asc ? av.localeCompare(bv) : bv.localeCompare(av);
      });
      rows.forEach(function (r) { tbody.appendChild(r); });
    });
  });

  // 5. Generic tab switcher (e.g., Markets topic separation)
  document.querySelectorAll("[data-tab-group]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var group = btn.getAttribute("data-tab-group");
      var target = btn.getAttribute("data-tab-target");
      document.querySelectorAll('[data-tab-group="' + group + '"]').forEach(function (b) {
        b.classList.toggle("active", b === btn);
      });
      document.querySelectorAll('[data-tab-panel="' + group + '"]').forEach(function (p) {
        p.classList.toggle("is-hidden", p.getAttribute("data-panel-id") !== target);
      });
    });
  });

  // 6. Markets page: interactive price chart + depth ladder + optional public quote fetch
  var chartEl = document.getElementById("kalshi-price-chart");
  if (chartEl && window.ZencoryxCharts) {
    var mdata = readPageData("markets-data");
    if (mdata) {
      var chartTitle = document.getElementById("chart-series-label");
      var chartSource = document.getElementById("chart-series-source");
      var currentMode = "minutes";

      function draw(mode) {
        currentMode = mode;
        var map = {
          seconds: { s: mdata.series.seconds_trades, j: mdata.jumps.seconds },
          minutes: { s: mdata.series.minutes_candles, j: mdata.jumps.minutes },
          hours: { s: mdata.series.hours_candles, j: mdata.jumps.hours }
        };
        var item = map[mode];
        if (!item) return;
        if (chartTitle) chartTitle.textContent = item.s.label;
        if (chartSource) {
          chartSource.href = item.s.source_url;
          chartSource.textContent = "Official Kalshi API source";
        }
        document.querySelectorAll("[data-chart-mode]").forEach(function (b) {
          b.classList.toggle("active", b.getAttribute("data-chart-mode") === mode);
        });
        window.ZencoryxCharts.renderPriceChart(chartEl, item.s, item.j, mode, function (jump) {
          document.querySelectorAll("#jumps-table tbody tr").forEach(function (r) {
            r.classList.toggle("highlight-row", r.getAttribute("data-jump-idx") === String(jump.index));
          });
        });
      }

      document.querySelectorAll("[data-chart-mode]").forEach(function (b) {
        b.addEventListener("click", function () { draw(b.getAttribute("data-chart-mode")); });
      });
      draw("minutes");

      // Orderbook depth ladder switcher
      var obWrap = document.getElementById("orderbook-ladder");
      var obSelect = document.getElementById("orderbook-select");
      var obLink = document.getElementById("orderbook-source");
      function renderOB(ticker) {
        if (!obWrap || !mdata.series.orderbooks[ticker]) return;
        var ob = mdata.series.orderbooks[ticker];
        if (obLink) obLink.href = ob.source_url;
        var yes = ob.yes_dollars.slice().reverse();
        var no = ob.no_dollars.slice().reverse();
        var maxY = Math.max.apply(null, yes.map(function (r) { return r[1]; })) || 1;
        var maxN = Math.max.apply(null, no.map(function (r) { return r[1]; })) || 1;
        function col(title, rows, maxV, cls, showAskEquiv) {
          var html = "<div><h3>" + title + "</h3>";
          rows.forEach(function (r) {
            var pct = Math.max(2, (r[1] / maxV) * 100).toFixed(1);
            var lbl = showAskEquiv ? "$" + (1 - r[0]).toFixed(2) + " ask" : "$" + r[0].toFixed(2);
            html += '<div class="depth-row"><span class="mono">' + lbl + '</span>' +
              '<div class="depth-bar-wrap"><div class="' + cls + '" style="width:' + pct + '%"></div></div>' +
              '<span class="num">' + r[1].toLocaleString(undefined, { maximumFractionDigits: 0 }) + '</span></div>';
          });
          return html + "</div>";
        }
        obWrap.innerHTML = col("YES Bids (contracts)", yes, maxY, "depth-bar-yes", false) +
          col("Implied YES Asks (from NO bids)", no, maxN, "depth-bar-no", true);
      }
      if (obSelect) {
        obSelect.addEventListener("change", function () { renderOB(obSelect.value); });
        renderOB(obSelect.value);
      }

      // Optional read-only public quote ping (honest CORS fallback)
      var pingBtn = document.getElementById("refresh-live-btn");
      var pingMsg = document.getElementById("refresh-live-status");
      if (pingBtn && pingMsg) {
        pingBtn.addEventListener("click", function () {
          pingMsg.textContent = "Checking public Kalshi endpoint (read-only, no credentials)...";
          fetch("https://api.elections.kalshi.com/trade-api/v2/markets/KXNBAGAME-26DEC16LALMIN-MIN")
            .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
            .then(function (d) {
              var m = d.market || {};
              pingMsg.textContent = "Live check OK (" + new Date().toISOString().slice(11, 19) + " UTC): LAL@MIN MIN bid $" +
                (m.yes_bid_dollars || "?") + " / ask $" + (m.yes_ask_dollars || "?") + " (last $" + (m.last_price_dollars || "?") + ").";
            })
            .catch(function (err) {
              pingMsg.textContent = "Direct browser fetch blocked or unavailable (" + err.message + " — typically CORS). Showing verified static snapshot from " + mdata.retrieved_utc + ".";
            });
        });
      }
    }
  }

  // 7. Strategy page: Gaussian-copula parlay calculator (no fabricated default rho)
  var pA = document.getElementById("calc-pa");
  var pB = document.getElementById("calc-pb");
  var rhoIn = document.getElementById("calc-rho");
  if (pA && pB && rhoIn) {
    function normPPF(p) {
      p = Math.min(1 - 1e-12, Math.max(1e-12, p));
      var a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.357751867269, -30.66479806614716, 2.506628277459239];
      var b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572];
      var c = [-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783];
      var d = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416];
      var plow = 0.02425, q, r;
      if (p < plow) {
        q = Math.sqrt(-2 * Math.log(p));
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1);
      }
      if (p <= 1 - plow) {
        q = p - 0.5; r = q * q;
        return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1);
      }
      q = Math.sqrt(-2 * Math.log(1 - p));
      return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1);
    }
    function copula(pa, pb, rho) {
      var a = normPPF(pa), b = normPPF(pb), n = 100, h = rho / n;
      function f(r) { var om = 1 - r*r; return Math.exp(-(a*a - 2*r*a*b + b*b)/(2*om)) / (2*Math.PI*Math.sqrt(om)); }
      var s = f(0) + f(rho);
      for (var k = 1; k < n; k++) s += (k % 2 ? 4 : 2) * f(k * h);
      return Math.min(Math.min(pa, pb), Math.max(Math.max(0, pa + pb - 1), pa * pb + (h / 3) * s));
    }
    function updateCalc() {
      var a = parseFloat(pA.value), b = parseFloat(pB.value), rRaw = rhoIn.value.trim();
      var outN = document.getElementById("calc-naive");
      var outC = document.getElementById("calc-copula");
      var outD = document.getElementById("calc-diff");
      if (isNaN(a) || isNaN(b) || a <= 0 || a >= 1 || b <= 0 || b >= 1) {
        outN.textContent = "—"; outC.textContent = "Enter 0 < p < 1"; outD.textContent = "—"; return;
      }
      var naive = a * b;
      outN.textContent = (naive * 100).toFixed(2) + "% ($" + naive.toFixed(3) + ")";
      if (rRaw === "") {
        outC.textContent = "Enter measured rho";
        outD.textContent = "Unmeasured (blank)";
        return;
      }
      var rho = parseFloat(rRaw);
      if (isNaN(rho) || rho < -0.99 || rho > 0.99) {
        outC.textContent = "rho in [-0.99, 0.99]"; outD.textContent = "—"; return;
      }
      var joint = copula(a, b, rho);
      var diff = joint - naive;
      outC.textContent = (joint * 100).toFixed(2) + "% ($" + joint.toFixed(3) + ")";
      outD.textContent = (diff >= 0 ? "+" : "") + (diff * 100).toFixed(2) + " pp";
    }
    pA.addEventListener("input", updateCalc);
    pB.addEventListener("input", updateCalc);
    rhoIn.addEventListener("input", updateCalc);
    updateCalc();
  }

  // 8. Injuries page: interactive Questionable/Doubtful scenario simulator
  var rotData = readPageData("rotations-data");
  var rotSel = document.getElementById("rot-team-select");
  var rotBody = document.getElementById("rot-sim-body");
  var rotSummary = document.getElementById("rot-sim-summary");
  var rotOverrides = {};
  if (rotData && rotSel && rotBody) {
    var weights = { Active: 0, Available: 0, Probable: 0.10, Questionable: 0.50, Doubtful: 0.75, Out: 1.0 };
    function renderRot(team) {
      var t = rotData[team];
      if (!t) return;
      var players = t.players.map(function (p) {
        var st = (rotOverrides[team] && rotOverrides[team][p.name]) || p.status;
        var disc = weights[st] !== undefined ? weights[st] : 0;
        var kept = p.base_min * (1 - disc);
        return { p: p, status: st, kept: kept, adj: kept, removed: p.base_min - kept };
      });
      var rem = players.reduce(function (s, x) { return s + x.removed; }, 0);
      for (var it = 0; it < 10 && rem > 1e-6; it++) {
        var elig = players.filter(function (x) { return (x.status === "Active" || x.status === "Available" || x.status === "Probable") && x.adj < 41.999; });
        var wsum = elig.reduce(function (s, x) { return s + x.p.base_min * (x.p.is_top8 ? 1.0 : 1.35); }, 0);
        if (!wsum) break;
        var used = 0;
        elig.forEach(function (x) {
          var add = rem * (x.p.base_min * (x.p.is_top8 ? 1.0 : 1.35)) / wsum;
          var take = Math.min(add, 42 - x.adj);
          x.adj += take; used += take;
        });
        rem -= used;
      }
      var top8Base = players.filter(function (x) { return x.p.is_top8; }).reduce(function (s, x) { return s + x.p.base_min; }, 0);
      var top8Kept = players.filter(function (x) { return x.p.is_top8; }).reduce(function (s, x) { return s + x.kept; }, 0);
      var benchAdd = players.filter(function (x) { return !x.p.is_top8; }).reduce(function (s, x) { return s + (x.adj - x.kept); }, 0);
      if (rotSummary) {
        rotSummary.textContent = team + " top-8 availability: " + (top8Base ? (top8Kept / top8Base * 100).toFixed(1) : "0") +
          "% · Removed top-8 min: " + (top8Base - top8Kept).toFixed(1) +
          " · Added to bench (#9–#12): +" + benchAdd.toFixed(1) + " min";
      }
      rotBody.innerHTML = players.map(function (x) {
        var delta = x.adj - x.p.base_min;
        var dStr = (delta >= 0 ? "+" : "") + delta.toFixed(1);
        var opts = ["Active", "Available", "Probable", "Questionable", "Doubtful", "Out"].map(function (o) {
          return '<option value="' + o + '"' + (o === x.status ? " selected" : "") + ">" + o + "</option>";
        }).join("");
        return "<tr>" +
          "<td>" + (x.p.is_top8 ? '<span class="tag tag-green">Top 8</span>' : '<span class="tag tag-neutral">Repl #' + x.p.rank_min + "</span>") + "</td>" +
          '<td><a href="' + x.p.source_url + '" target="_blank" rel="noopener noreferrer">' + x.p.name + "</a><div class=\"cell-sub\">GP " + x.p.gp + " · " + x.p.pts + " PPG</div></td>" +
          '<td><select class="select" data-rot-player="' + x.p.name + '">' + opts + "</select></td>" +
          '<td class="num">' + x.p.raw_mpg.toFixed(1) + "</td>" +
          '<td class="num">' + x.p.base_min.toFixed(1) + " (" + x.p.base_share_pct.toFixed(1) + "%)</td>" +
          '<td class="num"><strong>' + x.adj.toFixed(1) + "</strong> (" + (x.adj / 240 * 100).toFixed(1) + "%)</td>" +
          '<td class="num">' + dStr + "</td>" +
          "<td><a href=\"" + x.p.source_url + "\" target=\"_blank\" rel=\"noopener noreferrer\">NBA stats</a></td>" +
          "</tr>";
      }).join("");
      rotBody.querySelectorAll("[data-rot-player]").forEach(function (sel) {
        sel.addEventListener("change", function () {
          rotOverrides[team] = rotOverrides[team] || {};
          rotOverrides[team][sel.getAttribute("data-rot-player")] = sel.value;
          renderRot(team);
        });
      });
    }
    rotSel.addEventListener("change", function () { renderRot(rotSel.value); });
    var resetBtn = document.getElementById("rot-reset-btn");
    if (resetBtn) resetBtn.addEventListener("click", function () { rotOverrides = {}; renderRot(rotSel.value); });
    renderRot(rotSel.value);
  }

  // 9. Ledger page: client-side WebCrypto SHA-256 verification
  var verifyBtn = document.getElementById("verify-ledger-btn");
  var verifyOut = document.getElementById("verify-ledger-out");
  if (verifyBtn && verifyOut) {
    verifyBtn.addEventListener("click", function () {
      var ldata = readPageData("ledger-data");
      if (!ldata || !window.crypto || !window.crypto.subtle) {
        verifyOut.textContent = "WebCrypto unavailable in this browser context; verify offline with `cd evidence && python3 -m pipeline.build_site --verify-ledger`.";
        return;
      }
      Promise.all(ldata.entries.map(function (e) {
        var bytes = new TextEncoder().encode(e.canonical);
        return crypto.subtle.digest("SHA-256", bytes).then(function (buf) {
          var hex = Array.from(new Uint8Array(buf)).map(function (b) { return b.toString(16).padStart(2, "0"); }).join("");
          return { id: e.entry_id, ok: hex === e.sha256 };
        });
      })).then(function (res) {
        var bad = res.filter(function (r) { return !r.ok; });
        verifyOut.textContent = bad.length === 0
          ? "Verified " + res.length + "/" + res.length + " SHA-256 canonical digests match in-browser (0 tampered)."
          : "MISMATCH on " + bad.map(function (b) { return b.id; }).join(", ");
      });
    });
  }
})();
