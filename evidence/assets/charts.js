/* Pure-SVG interactive price chart for Kalshi Markets (zero external libraries). */
(function () {
  "use strict";

  function fmtTime(pt, mode) {
    var d = pt.t ? new Date(pt.t) : new Date(pt.ts * 1000);
    var hh = String(d.getUTCHours()).padStart(2, "0");
    var mm = String(d.getUTCMinutes()).padStart(2, "0");
    var ss = String(d.getUTCSeconds()).padStart(2, "0");
    if (mode === "seconds") return hh + ":" + mm + ":" + ss;
    if (mode === "hours") {
      var mo = String(d.getUTCMonth() + 1).padStart(2, "0");
      var da = String(d.getUTCDate()).padStart(2, "0");
      return mo + "/" + da + " " + hh + "Z";
    }
    return hh + ":" + mm + "Z";
  }

  function renderPriceChart(container, series, jumps, mode, onJumpSelect) {
    if (!container || !series || !series.points || !series.points.length) return;
    var pts = series.points;
    var W = 880;
    var H = 310;
    var padL = 54;
    var padR = 24;
    var padT = 22;
    var padB = 38;
    var innerW = W - padL - padR;
    var innerH = H - padT - padB;

    var prices = pts.map(function (p) { return p.price; });
    var rawMin = Math.min.apply(null, prices);
    var rawMax = Math.max.apply(null, prices);
    var yMin, yMax;
    if (mode === "minutes") {
      yMin = 0.0;
      yMax = 1.0;
    } else {
      yMin = Math.max(0.0, Math.floor((rawMin - 0.05) * 20) / 20);
      yMax = Math.min(1.0, Math.ceil((rawMax + 0.05) * 20) / 20);
      if (yMax - yMin < 0.16) {
        yMin = Math.max(0.0, +(rawMin - 0.08).toFixed(2));
        yMax = Math.min(1.0, +(rawMax + 0.08).toFixed(2));
      }
    }

    function xOf(i) {
      return pts.length === 1 ? padL + innerW / 2 : padL + (i / (pts.length - 1)) * innerW;
    }
    function yOf(v) {
      return padT + (1 - (v - yMin) / (yMax - yMin || 1)) * innerH;
    }

    var jumpMap = {};
    (jumps || []).forEach(function (j) { jumpMap[j.index] = j; });

    var ns = "http://www.w3.org/2000/svg";
    function el(tag, attrs, text) {
      var node = document.createElementNS(ns, tag);
      for (var k in attrs) node.setAttribute(k, String(attrs[k]));
      if (text !== undefined) node.textContent = text;
      return node;
    }

    container.innerHTML = "";
    var svg = el("svg", { viewBox: "0 0 " + W + " " + H, class: "chart-svg", role: "img", "aria-label": series.label });

    // Horizontal quiet gridlines
    var ticks = 5;
    for (var t = 0; t <= ticks; t++) {
      var val = yMin + (t / ticks) * (yMax - yMin);
      var yy = yOf(val);
      svg.appendChild(el("line", { x1: padL, y1: yy, x2: W - padR, y2: yy, stroke: "#e4ece7", "stroke-width": 1 }));
      svg.appendChild(el("text", { x: padL - 8, y: yy + 4, "text-anchor": "end", fill: "#5a6a63", "font-size": 11 }, "$" + val.toFixed(2)));
    }

    // X-axis tick labels
    var xStep = Math.max(1, Math.floor((pts.length - 1) / 5));
    for (var i = 0; i < pts.length; i += xStep) {
      svg.appendChild(el("text", { x: xOf(i), y: H - 12, "text-anchor": "middle", fill: "#5a6a63", "font-size": 11 }, fmtTime(pts[i], mode)));
    }
    if ((pts.length - 1) % xStep !== 0) {
      var last = pts.length - 1;
      svg.appendChild(el("text", { x: xOf(last), y: H - 12, "text-anchor": "end", fill: "#5a6a63", "font-size": 11 }, fmtTime(pts[last], mode)));
    }

    // Area + line
    var linePts = pts.map(function (p, idx) { return xOf(idx).toFixed(1) + "," + yOf(p.price).toFixed(1); }).join(" ");
    var areaD = "M " + xOf(0).toFixed(1) + " " + (padT + innerH) + " L " +
      pts.map(function (p, idx) { return xOf(idx).toFixed(1) + " " + yOf(p.price).toFixed(1); }).join(" L ") +
      " L " + xOf(pts.length - 1).toFixed(1) + " " + (padT + innerH) + " Z";

    svg.appendChild(el("path", { d: areaD, fill: "rgba(8, 127, 91, 0.08)" }));
    svg.appendChild(el("polyline", { points: linePts, fill: "none", stroke: "#087f5b", "stroke-width": 2.4, "stroke-linejoin": "round", "stroke-linecap": "round" }));

    // Highlight >= $0.10 jump markers
    (jumps || []).forEach(function (j) {
      var cx = xOf(j.index);
      var cy = yOf(j.to_price);
      var col = j.direction === "up" ? "#087f5b" : "#b91c1c";
      var g = el("g", { style: "cursor:pointer" });
      g.appendChild(el("line", { x1: cx, y1: padT, x2: cx, y2: padT + innerH, stroke: col, "stroke-width": 1, "stroke-dasharray": "3 3", opacity: 0.45 }));
      g.appendChild(el("circle", { cx: cx, cy: cy, r: 5.5, fill: col, stroke: "#ffffff", "stroke-width": 2 }));
      var sign = j.delta >= 0 ? "+" : "-";
      g.appendChild(el("text", { x: cx, y: Math.max(padT + 11, cy - 10), "text-anchor": "middle", fill: col, "font-size": 10.5, "font-weight": 700 }, sign + "$" + Math.abs(j.delta).toFixed(2)));
      g.addEventListener("click", function () { if (onJumpSelect) onJumpSelect(j); });
      svg.appendChild(g);
    });

    // Crosshair + interactive overlay
    var cross = el("line", { x1: 0, y1: padT, x2: 0, y2: padT + innerH, stroke: "#17231f", "stroke-width": 1, opacity: 0, "stroke-dasharray": "2 2" });
    var dot = el("circle", { cx: 0, cy: 0, r: 4, fill: "#17231f", stroke: "#ffffff", "stroke-width": 1.5, opacity: 0 });
    svg.appendChild(cross);
    svg.appendChild(dot);

    var tip = document.createElement("div");
    tip.className = "chart-tooltip";
    container.appendChild(svg);
    container.appendChild(tip);

    var overlay = el("rect", { x: padL, y: padT, width: innerW, height: innerH, fill: "transparent", style: "cursor:crosshair" });
    overlay.addEventListener("mousemove", function (ev) {
      var rect = svg.getBoundingClientRect();
      var relX = ((ev.clientX - rect.left) / rect.width) * W;
      var idx = Math.round(((relX - padL) / innerW) * (pts.length - 1));
      idx = Math.max(0, Math.min(pts.length - 1, idx));
      var p = pts[idx];
      var cx = xOf(idx);
      var cy = yOf(p.price);
      cross.setAttribute("x1", cx);
      cross.setAttribute("x2", cx);
      cross.setAttribute("opacity", 0.35);
      dot.setAttribute("cx", cx);
      dot.setAttribute("cy", cy);
      dot.setAttribute("opacity", 1);

      var extra = "";
      if (p.count !== undefined) extra = "<br>Size: " + p.count.toFixed(2) + " (" + p.side.toUpperCase() + ")";
      if (p.vol !== undefined) extra = "<br>Vol: " + p.vol.toFixed(0) + " · H/L: $" + p.high.toFixed(2) + "/$" + p.low.toFixed(2);
      if (jumpMap[idx]) {
        var j = jumpMap[idx];
        extra += "<br><strong>Jump: " + (j.delta >= 0 ? "+" : "-") + "$" + Math.abs(j.delta).toFixed(2) + "</strong>";
      }
      tip.innerHTML = "<strong>$" + p.price.toFixed(2) + "</strong> · " + fmtTime(p, mode) + " UTC" + extra;
      tip.style.display = "block";
      var leftPct = (cx / W) * 100;
      tip.style.left = leftPct > 72 ? "auto" : (leftPct + 1.5) + "%";
      tip.style.right = leftPct > 72 ? (100 - leftPct + 1.5) + "%" : "auto";
      tip.style.top = Math.max(8, (cy / H) * container.clientHeight - 44) + "px";
    });
    overlay.addEventListener("mouseleave", function () {
      cross.setAttribute("opacity", 0);
      dot.setAttribute("opacity", 0);
      tip.style.display = "none";
    });
    svg.appendChild(overlay);
  }

  window.ZencoryxCharts = { renderPriceChart: renderPriceChart };
})();
