/* Minimal dependency-free canvas charts: price line + liquidity depth. */
"use strict";

function drawPriceChart(canvas, series, opts) {
  // series: [{t: epochSec, p: price0..1}]
  opts = opts || {};
  const dpr = window.devicePixelRatio || 1;
  const W = canvas.clientWidth || 800, H = canvas.clientHeight || 320;
  canvas.width = W * dpr; canvas.height = H * dpr;
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  const padL = 46, padR = 12, padT = 14, padB = 30;
  if (!series || series.length < 2) {
    ctx.fillStyle = "#8b96b0"; ctx.font = "13px sans-serif";
    ctx.fillText("No data", padL, H / 2); return;
  }
  const xs = series.map(s => s.t), ys = series.map(s => s.p);
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  let y0 = Math.min(...ys), y1 = Math.max(...ys);
  if (y1 - y0 < 0.02) { const m = (y0 + y1) / 2; y0 = m - 0.01; y1 = m + 0.01; }
  const X = t => padL + (t - x0) / (x1 - x0 || 1) * (W - padL - padR);
  const Y = p => padT + (1 - (p - y0) / (y1 - y0 || 1)) * (H - padT - padB);
  // grid + y labels (cents)
  ctx.strokeStyle = "#2a3450"; ctx.fillStyle = "#8b96b0";
  ctx.font = "11px sans-serif"; ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const p = y0 + (y1 - y0) * i / 4, y = Y(p);
    ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(W - padR, y); ctx.stroke();
    ctx.fillText((p * 100).toFixed(0) + "¢", 6, y + 4);
  }
  // x labels
  const span = x1 - x0;
  const fmt = span <= 120 ? (t => new Date(t * 1000).toLocaleTimeString())
    : span <= 7200 ? (t => new Date(t * 1000).toLocaleTimeString())
    : (t => new Date(t * 1000).toLocaleDateString() + " " +
        new Date(t * 1000).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"}));
  for (let i = 0; i <= 4; i++) {
    const t = x0 + span * i / 4, x = X(t);
    ctx.fillText(fmt(t), Math.min(x, W - 70), H - 8);
  }
  // sharp-move markers (>= $0.10 jumps between points)
  for (let i = 1; i < series.length; i++) {
    if (Math.abs(series[i].p - series[i-1].p) >= 0.10) {
      ctx.fillStyle = "#f2a93b";
      ctx.beginPath(); ctx.arc(X(series[i].t), Y(series[i].p), 4, 0, 7); ctx.fill();
    }
  }
  // line
  ctx.strokeStyle = "#4f8cff"; ctx.lineWidth = 2;
  ctx.beginPath();
  series.forEach((s, i) => i ? ctx.lineTo(X(s.t), Y(s.p)) : ctx.moveTo(X(s.t), Y(s.p)));
  ctx.stroke();
  // fill under
  ctx.lineTo(X(x1), H - padB); ctx.lineTo(X(x0), H - padB); ctx.closePath();
  ctx.fillStyle = "rgba(79,140,255,.10)"; ctx.fill();
  // last price dot + label
  const last = series[series.length - 1];
  ctx.fillStyle = "#2fbf71";
  ctx.beginPath(); ctx.arc(X(last.t), Y(last.p), 4, 0, 7); ctx.fill();
  ctx.fillStyle = "#e6ebf5"; ctx.font = "bold 12px sans-serif";
  ctx.fillText((last.p * 100).toFixed(1) + "¢",
               Math.min(X(last.t) + 8, W - 60), Y(last.p) - 8);
}

function drawDepthChart(canvas, bids, asks) {
  // bids/asks: [[priceCents, qty], ...]
  const dpr = window.devicePixelRatio || 1;
  const W = canvas.clientWidth || 800, H = canvas.clientHeight || 220;
  canvas.width = W * dpr; canvas.height = H * dpr;
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  const all = (bids || []).concat(asks || []);
  if (!all.length) {
    ctx.fillStyle = "#8b96b0"; ctx.font = "13px sans-serif";
    ctx.fillText("No depth data", 20, H / 2); return;
  }
  const prices = all.map(r => r[0]);
  const p0 = Math.min(...prices) - 1, p1 = Math.max(...prices) + 1;
  const maxQ = Math.max(...all.map(r => r[1]));
  const padL = 46, padR = 12, padT = 12, padB = 26;
  const X = p => padL + (p - p0) / (p1 - p0 || 1) * (W - padL - padR);
  const Y = q => padT + (1 - q / (maxQ || 1)) * (H - padT - padB);
  // cumulative depth
  const cum = arr => { let s = 0; return arr.map(r => (s += r[1])); };
  const bc = cum((bids || []).slice().sort((a, b) => b[0] - a[0]));
  const ac = cum((asks || []).slice().sort((a, b) => a[0] - b[0]));
  const bars = (arr, cumv, color) => {
    arr.forEach((r, i) => {
      const x = X(r[0]), y = Y(cumv[i]);
      ctx.fillStyle = color;
      ctx.fillRect(x - 3, y, 6, H - padB - y);
    });
  };
  bars((bids || []).slice().sort((a, b) => b[0] - a[0]), bc, "rgba(47,191,113,.85)");
  bars((asks || []).slice().sort((a, b) => a[0] - b[0]), ac, "rgba(229,72,77,.85)");
  ctx.fillStyle = "#8b96b0"; ctx.font = "11px sans-serif";
  for (let i = 0; i <= 4; i++) {
    const p = p0 + (p1 - p0) * i / 4, x = X(p);
    ctx.fillText(p.toFixed(0) + "¢", Math.min(x, W - 40), H - 8);
  }
  ctx.fillText("cumulative contracts available per price level (bids green / asks red)",
               padL, 12);
}
