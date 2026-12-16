/* NBA Decision Lab — dashboard runtime.
 * Reads only committed data/*.json files. No keys, no external calls, no trade execution.
 * Every value is rendered with its source or marked unverified. */
"use strict";

const NAV = [
  ["index.html", "Overview", "overview"],
  ["live.html", "Live board", "live"],
  ["projection.html", "Projections", "projection"],
  ["strategies.html", "Strategies", "strategies"],
  ["portfolio.html", "Portfolio", "portfolio"],
  ["validation.html", "Validation", "validation"],
  ["injuries.html", "Injuries", "injuries"],
  ["results.html", "Results", "results"],
  ["questions.html", "Questions", "questions"],
  ["suggestions.html", "Suggestions", "suggestions"],
  ["review.html", "Review", "review"],
  ["sources.html", "Sources", "sources"],
  ["data.html", "Methods", "data"],
  ["limitations.html", "Limits", "limitations"],
];

const DEMO = new URLSearchParams(location.search).get("demo") === "1";
const cache = new Map();

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = (v, d = 1) => (v == null ? "—" : `${(v * 100).toFixed(d)}%`);
const cents = (v) => (v == null ? "—" : `$${Number(v).toFixed(2)}`);
const money = (c) => (c == null ? "—" : `$${(Number(c) / 100).toFixed(2)}`);
const num = (v, d = 0) => (v == null ? "—" : Number(v).toLocaleString(undefined, { maximumFractionDigits: d }));
const shortHash = (h) => (h ? `${String(h).slice(0, 10)}…${String(h).slice(-6)}` : "—");
const ts = (iso) => {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d)) return esc(iso);
  return d.toISOString().replace("T", " ").replace("Z", "Z");
};
const ago = (iso) => {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d)) return "—";
  const s = Math.max(0, (Date.now() - d) / 1000);
  if (s < 90) return `${Math.round(s)}s ago`;
  if (s < 5400) return `${Math.round(s / 60)}m ago`;
  if (s < 172800) return `${(s / 3600).toFixed(1)}h ago`;
  return `${(s / 86400).toFixed(1)}d ago`;
};
const tag = (kind, text) => `<span class="tag ${kind}">${esc(text)}</span>`;
const pill = (kind, text) => `<span class="pill ${kind}">${esc(text)}</span>`;

async function load(name, fallback = null) {
  if (cache.has(name)) return cache.get(name);
  const url = DEMO && ["series", "jumps"].includes(name) ? `data/demo/${name}.json` : `data/${name}.json`;
  try {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const json = await res.json();
    cache.set(name, json);
    return json;
  } catch (err) {
    const wrapped = fallback ?? { __error: `${url}: ${err.message}` };
    cache.set(name, wrapped);
    return wrapped;
  }
}

function section(title, body, sub = "") {
  return `<section class="card"><h2>${esc(title)}</h2>${sub ? `<p class="sub">${sub}</p>` : ""}${body}</section>`;
}
function table(headers, rows, opts = {}) {
  if (!rows || !rows.length) return `<div class="empty">${esc(opts.empty || "No verified rows yet.")}</div>`;
  const th = headers.map((h) => `<th class="${h.num ? "num" : ""}">${esc(h.label ?? h)}</th>`).join("");
  const body = rows.map((r) => `<tr>${r.cells.map((c, i) => {
    const h = headers[i] || {};
    return `<td class="${h.num ? "num" : ""} ${h.mono ? "mono" : ""}">${c}</td>`;
  }).join("")}</tr>`).join("");
  return `<div class="table-wrap"><table><thead><tr>${th}</tr></thead><tbody>${body}</tbody></table>${
    opts.note ? `<div class="tbl-note">${opts.note}</div>` : ""}</div>`;
}
function metric(label, value, note = "", kind = "") {
  return `<div class="metric ${kind}"><div class="label">${esc(label)}</div><div class="value">${value}</div><div class="note">${note}</div></div>`;
}
function src(link, label = "source") {
  return link ? `<a href="${esc(link)}" target="_blank" rel="noopener">${esc(label)} ↗</a>` : `<span class="small">no source</span>`;
}
function banner(kind, html, icon = "•") {
  return `<div class="banner ${kind}"><span class="ico">${icon}</span><div>${html}</div></div>`;
}

/* ---------------------------------------------------------------- charts */
const RANGES = [["15m", 900], ["1h", 3600], ["6h", 21600], ["24h", 86400], ["All", Infinity]];

function mountChart(root, series, opts = {}) {
  if (!series || !series.length || !series.some((s) => (s.points || []).length)) {
    root.innerHTML = `<div class="empty">No stored price history for this contract yet. The scheduled ingest adds one
      candlestick point per minute per tracked market (source: Kalshi candlesticks endpoint).</div>`;
    return;
  }
  const colors = ["#0b7a58", "#b4232a", "#1d5fa8", "#8a5a00"];
  const all = series.flatMap((s) => s.points || []).filter((p) => p && p[0]);
  const lastTs = Math.max(...all.map((p) => p[0]));
  let rangeKey = opts.defaultRange || "6h";
  const jumps = (opts.jumps || []).slice();

  root.innerHTML = `
    <div class="chart-head">
      <div><h3>${esc(opts.title || "Contract price")}</h3>
      <div class="price" id="chart-price">—</div>
      <div class="small">${esc(opts.subtitle || "YES price in dollars; x = time, y = price")}</div></div>
      <div class="chart-tools">${RANGES.map(([k]) => `<button data-r="${k}" class="${k === rangeKey ? "on" : ""}">${k}</button>`).join("")}</div>
    </div>
    <div class="chart-box"><canvas></canvas><div class="tooltip"></div></div>
    <div class="chart-legend">${series.map((s, i) => `<span><i style="background:${colors[i % colors.length]}"></i>${esc(s.name)}</span>`).join("")}
      ${jumps.length ? `<span><i style="background:#b4232a;border-radius:50%"></i>jump ≥ $0.10</span>` : ""}</div>
    <div class="chart-caption">${esc(opts.caption || "Range is measured back from the latest stored point, not from this browser's clock.")}</div>`;

  const canvas = root.querySelector("canvas");
  const tip = root.querySelector(".tooltip");
  const priceEl = root.querySelector("#chart-price");
  let hover = null;
  let view = { xs: [], series: [] };

  function windowed() {
    const span = (RANGES.find(([k]) => k === rangeKey) || RANGES[2])[1];
    const from = span === Infinity ? -Infinity : lastTs - span;
    return series.map((s) => ({
      name: s.name,
      color: colors[series.indexOf(s) % colors.length],
      points: (s.points || []).filter((p) => p[0] >= from),
    }));
  }

  function draw() {
    const dpr = window.devicePixelRatio || 1;
    const w = canvas.clientWidth || 600;
    const h = canvas.clientHeight || 240;
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const pad = { l: 46, r: 12, t: 12, b: 26 };
    const data = windowed().filter((s) => s.points.length);
    if (!data.length) {
      ctx.fillStyle = "#6b7d74";
      ctx.font = "12px ui-sans-serif";
      ctx.fillText("No points in this range — try a wider range.", pad.l, 40);
      return;
    }
    const xs = data.flatMap((s) => s.points.map((p) => p[0]));
    const ys = data.flatMap((s) => s.points.map((p) => p[1]));
    let minX = Math.min(...xs), maxX = Math.max(...xs);
    let minY = Math.min(...ys), maxY = Math.max(...ys);
    if (maxX === minX) { maxX = minX + 60; }
    const padY = Math.max(0.02, (maxY - minY) * 0.18);
    minY = Math.max(0, minY - padY); maxY = Math.min(1, maxY + padY);
    if (maxY - minY < 0.04) { const mid = (maxY + minY) / 2; minY = Math.max(0, mid - 0.02); maxY = Math.min(1, mid + 0.02); }
    const X = (t) => pad.l + ((t - minX) / (maxX - minX)) * (w - pad.l - pad.r);
    const Y = (v) => h - pad.b - ((v - minY) / (maxY - minY)) * (h - pad.t - pad.b);
    view = { xs: [minX, maxX], series: data, X, Y };

    // grid + y labels
    ctx.font = "10px ui-monospace,monospace";
    ctx.textAlign = "right";
    for (let i = 0; i <= 4; i++) {
      const v = minY + ((maxY - minY) * i) / 4;
      const y = Y(v);
      ctx.strokeStyle = "#eef2ef"; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
      ctx.fillStyle = "#6b7d74";
      ctx.fillText(`$${v.toFixed(2)}`, pad.l - 6, y + 3);
    }
    // x labels
    const span = maxX - minX;
    const tick = (t) => {
      const d = new Date(t * 1000);
      if (span <= 1800) return d.toISOString().slice(11, 19);
      if (span <= 172800) return d.toISOString().slice(11, 16);
      return d.toISOString().slice(5, 16).replace("T", " ");
    };
    ctx.textAlign = "center";
    for (let i = 0; i <= 4; i++) {
      const t = minX + (span * i) / 4;
      ctx.fillStyle = "#6b7d74";
      ctx.fillText(tick(t), X(t), h - 8);
      ctx.strokeStyle = "#f4f7f4";
      ctx.beginPath(); ctx.moveTo(X(t), pad.t); ctx.lineTo(X(t), h - pad.b); ctx.stroke();
    }

    // series lines
    data.forEach((s) => {
      ctx.strokeStyle = s.color; ctx.lineWidth = 1.8; ctx.beginPath();
      s.points.forEach((p, i) => { const x = X(p[0]), y = Y(p[1]); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
      ctx.stroke();
      const last = s.points[s.points.length - 1];
      ctx.fillStyle = s.color; ctx.beginPath(); ctx.arc(X(last[0]), Y(last[1]), 3, 0, Math.PI * 2); ctx.fill();
    });
    priceEl.textContent = `$${Number(data[0].points[data[0].points.length - 1][1]).toFixed(2)}`;

    // jump markers
    jumps.forEach((j) => {
      if (j.ts < minX || j.ts > maxX) return;
      const px = X(j.ts);
      const near = data[0].points.filter((p) => p[0] <= j.ts).pop();
      if (!near) return;
      const py = Y(near[1]);
      ctx.fillStyle = j.direction === "up" ? "#b4232a" : "#1d5fa8";
      ctx.beginPath(); ctx.moveTo(px, py - 9); ctx.lineTo(px - 4, py - 3); ctx.lineTo(px + 4, py - 3); ctx.closePath(); ctx.fill();
    });

    // hover crosshair
    if (hover != null) {
      const hx = X(hover);
      ctx.strokeStyle = "#c9d5cf"; ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.moveTo(hx, pad.t); ctx.lineTo(hx, h - pad.b); ctx.stroke(); ctx.setLineDash([]);
    }
  }

  function nearest(t) {
    let best = null;
    windowed().forEach((s) => s.points.forEach((p) => {
      const d = Math.abs(p[0] - t);
      if (!best || d < best.d) best = { d, p, name: s.name };
    }));
    return best;
  }

  canvas.addEventListener("mousemove", (e) => {
    const rect = canvas.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const [minX, maxX] = view.xs || [0, 1];
    const t = minX + ((x - 46) / Math.max(1, rect.width - 58)) * (maxX - minX);
    const n = nearest(t);
    if (!n) return;
    hover = n.p[0];
    tip.classList.add("on");
    tip.style.left = `${Math.min(rect.width - 60, Math.max(70, x))}px`;
    tip.style.top = `${e.clientY - rect.top}px`;
    tip.innerHTML = `<strong>${esc(n.name)}</strong> $${Number(n.p[1]).toFixed(2)}<br>${esc(ts(new Date(n.p[0] * 1000).toISOString()))}`;
    draw();
  });
  canvas.addEventListener("mouseleave", () => { hover = null; tip.classList.remove("on"); draw(); });
  root.querySelectorAll(".chart-tools button").forEach((b) => {
    b.addEventListener("click", () => {
      rangeKey = b.dataset.r;
      root.querySelectorAll(".chart-tools button").forEach((x) => x.classList.toggle("on", x === b));
      draw();
    });
  });
  if (window.ResizeObserver) new ResizeObserver(draw).observe(canvas);
  else window.addEventListener("resize", draw);
  requestAnimationFrame(draw);
}

/* ---------------------------------------------------------------- header */
async function boot() {
    const nav = document.querySelector("nav.main");
  const page = document.body.dataset.page;
  if (nav) {
    nav.innerHTML = NAV.map(([href, label, key]) =>
      `<a href="${href}" class="${key === page ? "active" : ""}">${label}</a>`).join("");
  }
  const status = await load("status");
  const meta = document.getElementById("top-meta");
  if (meta) {
    const surfaces = status.surfaces || {};
    const bet = surfaces.bet || {};
    const proj = surfaces.projection || {};
    meta.innerHTML = [
      DEMO ? pill("bad", "DEMO FIXTURE") : "",
      pill(proj.enabled ? "ok" : "warn", `projection ${proj.enabled ? "on" : "gated"}`),
      pill(bet.enabled ? "ok" : "bad", `bet ${bet.enabled ? "enabled" : "disabled"}`),
      `<span class="mono">${esc(ago(status.generated_at))}</span>`,
    ].filter(Boolean).join("");
  }
  const body = document.getElementById("app");
  const render = RENDER[page];
  if (!render || !body) return;
  try {
    await render(body, status);
  } catch (err) {
    body.innerHTML = `<div class="err"><strong>Render error:</strong> ${esc(err.message)}</div>`;
    console.error(err);
  }
}

function demoBanner() {
  return DEMO ? banner("synthetic", `<strong>SYNTHETIC UI FIXTURE.</strong> This is generated demo data for interface testing,
    not market data. Never trade or reason from it. <a href="live.html" style="color:#ffd6ff">Leave demo mode</a>.`, "⚠") : "";
}
function noData(obj, what) {
  return obj && obj.__error ? banner("warn", `<strong>${esc(what)} unavailable.</strong>
    The pipeline has not produced <code>${esc(obj.__error)}</code> on this branch yet. The scheduled workflow writes it.`, "!") : "";
}

/* ---------------------------------------------------------------- overview */
const RENDER = {};
RENDER.overview = async (root, status) => {
  const [exec, results, markets, portfolio] = await Promise.all([
    load("exec-summary"), load("results"), load("markets"), load("portfolio")]);
  const counts = status.counts || {};
  const surfaces = status.surfaces || {};
  const failed = (status.gates || []).filter((g) => !g.passed);
  const facts = (exec.facts || []).map((f) => metric(f.label, esc(String(f.value)), "")).join("");
  const summary = (exec.summary || []).map((block) => `
    <article class="card"><h3>${esc(block.heading)}</h3>
    <ul class="tight">${(block.points || []).map((p) => `<li>${esc(p)}</li>`).join("")}</ul></article>`).join("");
  const feeds = (status.feeds || []).slice(0, 6).map((f) => ({
    cells: [esc(f.feed), f.http_status != null ? tag(f.http_status === 200 ? "ok" : "bad", `HTTP ${f.http_status}`) : tag("muted", "n/a"),
      `<span class="small">${esc(ago(f.retrieved_at))}</span>`, `<span class="mono small">${esc(shortHash(f.sha256))}</span>`,
      src(f.url, "open")],
  }));
  root.innerHTML = `
    ${demoBanner()}
    ${banner(surfaces.bet && surfaces.bet.enabled ? "ok" : "warn",
      `<strong>${surfaces.bet && surfaces.bet.enabled ? "Bet surface enabled" : "Bet surface is disabled."}</strong>
      ${surfaces.bet && surfaces.bet.enabled ? "Every gate passed." :
      `Blocked by ${(surfaces.bet.blocked_by || []).length} gates. Nothing on this site is a recommendation, and no order
       is placed without a passing gate. <a href="validation.html">See the gate table</a>.`}`,
      surfaces.bet && surfaces.bet.enabled ? "✓" : "!")}
    <div class="page-head">
      <div class="kicker">Evidence-first · Kalshi demo · paper only</div>
      <h1>NBA Decision Lab</h1>
      <p>A live research desk for NBA markets: official feeds with hashes, two independent estimators whose
      disagreement is the headline, pre-registered strategies, a sealed pick ledger, and paper execution on the
      Kalshi demo account. Numbers appear only when a source and a timestamp back them.</p>
      <div class="flex" style="margin-top:12px">
        <a class="pill info" href="live.html">Open the live board →</a>
        <a class="pill muted" href="questions.html">${(counts.markets || 0)} markets · ${(counts.verified_results || 0)} verified finals · ${(counts.ledger_entries || 0)} ledger entries</a>
      </div>
    </div>
    <div class="grid g4" style="margin-bottom:16px">
      ${metric("Gates passed", `${status.gates_passed || 0}/${status.gates_total || 0}`, "publication gates", status.gates_passed === status.gates_total ? "accent" : "danger")}
      ${metric("Tracked markets", num(counts.markets), "Kalshi demo NBA series")}
      ${metric("Verified finals", num(counts.verified_results), "quarter scores sum to final")}
      ${metric("Paper trades resolved", num(counts.resolved_trades), portfolio.performance ? `P&L ${money(portfolio.performance.realized_pnl_cents)}` : "no trades")}
    </div>
    <div class="grid g4" style="margin-bottom:18px">${facts}</div>
    <div class="grid g2" style="margin-bottom:18px">${summary}</div>
    <div class="stack">
      ${section("Feeds on this snapshot", table(
        [{ label: "Feed" }, { label: "Status" }, { label: "Age" }, { label: "SHA-256", mono: true }, { label: "Link" }],
        feeds, { empty: "No feeds recorded yet. Run the ingest workflow." }),
        "A feed row exists only for a URL the pipeline actually requested.")}
      ${section("Gates currently blocking publication", table(
        [{ label: "Gate" }, { label: "State" }, { label: "Detail" }],
        failed.map((g) => ({ cells: [`<span class="mono">${esc(g.id)}</span>`, tag("bad", "failing"), esc(g.detail)] })),
        { empty: "Every gate passes." }),
        "Gates are the only thing that decides whether the bet surface opens. They never grade a strategy's quality.")}
    </div>
    <div class="card" style="margin-top:16px">
      <h3>Latest pipeline run</h3>
      ${renderRun(status.last_run)}
    </div>`;
};

function renderRun(run) {
  if (!run) return `<p class="small">No run recorded on this branch yet. The scheduled workflow records each step here.</p>`;
  return `<p class="small">${esc(run.command)} · started ${esc(ts(run.started_at))} ·
    ${run.ok ? tag("ok", "all steps ok") : tag("warn", "some steps failed")}</p>
    <div class="table-wrap"><table><thead><tr><th>Step</th><th>Result</th><th>Detail</th><th>Source</th></tr></thead>
    <tbody>${(run.steps || []).map((s) => `<tr><td>${esc(s.step)}</td>
      <td>${s.ok ? tag("ok", "ok") : tag("bad", "failed")}</td>
      <td>${esc(s.detail)}${s.error ? `<div class="small">${esc(s.error)}</div>` : ""}</td>
      <td>${src(s.source, "source")}</td></tr>`).join("")}</tbody></table></div>`;
}

/* ---------------------------------------------------------------- live */
RENDER.live = async (root) => {
  const [markets, series, jumps, status] = await Promise.all(
    [load("markets"), load("series"), load("jumps"), load("status")]);
  const rows = markets.markets || [];
  const allSeries = series.series || series;
  const jumpList = (jumps.jumps || []).filter((j) => !markets.markets || true);

  if (!rows.length) {
    root.innerHTML = `${demoBanner()}${noData(markets, "Market snapshot")}
      ${banner("warn", `<strong>No open NBA markets in the stored snapshot.</strong>
      The pipeline looks for open markets whose ticker starts with <code>KXNBA</code>.
      If the demo exchange has none listed right now, there is nothing to show — an empty board is a fact, not a bug.
      ${src("https://docs.kalshi.com/api-reference/market/get-markets", "market discovery docs")}`, "!")}`;
    return;
  }

  const events = {};
  rows.forEach((m) => { (events[m.event_ticker] = events[m.event_ticker] || { rows: [], book: null }).rows.push(m); });

  const age = (status.feeds || []).find((f) => f.feed === "kalshi markets");
  const totalPoints = Object.values(allSeries).reduce((n, s) => n + ((s.points || []).length), 0);
  root.innerHTML = `
    ${demoBanner()}
    <div class="page-head"><div class="kicker">Live board · prices are fixes on a snapshot</div>
      <h1>Live events</h1>
      <p>Each event groups its legs together. Select a leg to plot its YES price against time and to read the
      order-book ladder: how many contracts rest at each price. Jumps of $0.10 or more are flagged with candidate
      context links — never with an asserted cause.</p></div>
    ${age && (age.age_minutes > 30) ? banner("warn",
      `<strong>Snapshot is ${esc(String(age.age_minutes))} minutes old.</strong> The scheduled ingest refreshes it; a stale
       board is labelled rather than presented as live. ${src(age.url, "source")}`, "◷") : ""}
    <div class="grid g4" style="margin-bottom:16px">
      ${metric("Events on the board", num(Object.keys(events).length), "grouped by event ticker")}
      ${metric("Contracts", num(rows.length), "moneyline legs")}
      ${metric("Price points stored", num(totalPoints), "1-minute candlesticks")}
      ${metric("Jumps ≥ $0.10", num(jumpList.length), "either direction")}
    </div>
    <div class="stack" id="events">${Object.entries(events).map(([ev, pack]) => eventCard(ev, pack, allSeries, jumpList)).join("")}</div>
    <div class="card" style="margin-top:18px">
      <h2>Whole board</h2>
      <p class="sub">Sort-free snapshot of every tracked contract, with the exact quote fields Kalshi returned.</p>
      ${table(
        [{ label: "Ticker", mono: true }, { label: "Contract" }, { label: "YES bid", num: true }, { label: "YES ask", num: true },
         { label: "Spread", num: true }, { label: "Size at ask", num: true }, { label: "Volume", num: true },
         { label: "Open interest", num: true }, { label: "Status" }, { label: "Rules" }],
        rows.map((m) => ({ cells: [
          `<span class="mono">${esc(m.ticker)}</span>`, esc(m.title || m.yes_sub_title),
          cents(m.yes_bid), cents(m.yes_ask), m.spread_cents != null ? `${m.spread_cents.toFixed(0)}¢` : "—",
          num(m.yes_ask_size), num(m.volume), num(m.open_interest), tag(m.status === "active" ? "ok" : "muted", m.status || "—"),
          m.rules_primary ? `<a href="#" onclick="return false" title="${esc(m.rules_primary)}">rules</a>` : "—",
        ] })),
        { note: `Source: <a href="${esc(markets.source || "#")}" target="_blank" rel="noopener">${esc(markets.source || "market snapshot")}</a>
          · generated ${esc(ts(markets.generated_at))} · environment: ${esc(markets.environment || "demo")}` })}
    </div>
    <div class="card" style="margin-top:18px">
      <h2>Sharp moves (≥ $0.10)</h2>
      <p class="sub">Detected by comparing consecutive stored price points. Context links are candidates for review,
      not attribution.</p>
      ${table(
        [{ label: "When" }, { label: "Ticker", mono: true }, { label: "From" }, { label: "To" }, { label: "Move" }, { label: "Candidate context" }],
        jumpList.slice(0, 60).map((j) => ({ cells: [
          esc(ts(j.time)), `<span class="mono">${esc(j.ticker)}</span>`, cents(j.from), cents(j.to),
          `${j.direction === "up" ? "▲" : "▼"} $${Math.abs(j.delta).toFixed(2)}`,
          (j.candidate_context || []).map((c) => src(c.url, c.label)).join(" · ") || "—",
        ] })),
        { empty: "No jump ≥ $0.10 in the stored window. This is a fact about the data, not a guarantee about the market." })}
    </div>`;

  root.querySelectorAll(".leg").forEach((leg) => {
    leg.addEventListener("click", () => {
      const card = leg.closest(".event-card");
      card.querySelectorAll(".leg").forEach((l) => l.classList.toggle("sel", l === leg));
      const ticker = leg.dataset.ticker;
      const s = allSeries[ticker] || { points: [] };
      const peer = [...card.querySelectorAll(".leg")].map((l) => l.dataset.ticker).filter((t) => t !== ticker);
      const seriesFor = [{ name: ticker, points: s.points || [] }];
      peer.forEach((t) => { if (allSeries[t]) seriesFor.push({ name: t, points: allSeries[t].points || [] }); });
      const holder = card.querySelector(".chart-holder");
      holder.innerHTML = "";
      mountChart(holder, seriesFor, {
        title: `${leg.querySelector(".l-title").textContent.trim()} — YES price`,
        jumps: jumpList.filter((j) => j.ticker === ticker),
        subtitle: `x: time · y: contract price · last point ${s.points && s.points.length ? esc(ts(new Date(s.points[s.points.length - 1][0] * 1000).toISOString())) : "n/a"}`,
      });
      const ladder = card.querySelector(".ladder-holder");
      ladder.innerHTML = ladderFor(leg.dataset.ticker);
    });
  });
  const first = root.querySelector(".event-card .leg");
  if (first) first.click();
};

function eventCard(ev, pack, allSeries, jumps) {
  const rows = pack.rows;
  const title = rows[0].event_ticker || ev;
  return `<div class="event-card">
    <header>
      <div><div class="ev-title">${esc(title)}</div>
        <div class="ev-meta">closes ${esc(ts(rows[0].close_time))} · ${esc(rows[0].series_ticker || "")}</div></div>
      <div>${tag("info", `${rows.length} legs`)} ${rows[0].book ? tag("ok", "book captured") : tag("warn", "no book")}</div>
    </header>
    <div class="legs">${rows.map((m) => `
      <div class="leg" data-ticker="${esc(m.ticker)}">
        <div class="l-title">${esc(m.title || m.yes_sub_title)}</div>
        <div class="l-px">${cents(m.mid ?? m.implied_probability ?? m.last_price)}</div>
        <div class="l-sub">bid ${cents(m.yes_bid)} · ask ${cents(m.yes_ask)} · size ${num(m.yes_ask_size)}</div>
      </div>`).join("")}</div>
    <div class="chart-holder"></div>
    <div class="ladder-holder" style="margin-top:12px"></div>
  </div>`;
}

function ladderFor(ticker) {
  const markets = cache.get("markets")?.markets || [];
  const m = markets.find((x) => x.ticker === ticker);
  if (!m) return `<div class="empty">No market row.</div>`;
  if (!m.book) return `<div class="small">No order-book snapshot for this contract. The ingest job captures depth for the
    first ten tracked markets each run.</div>`;
  const yes = (m.book.yes_bids || []).slice(-8).reverse();
  const no = (m.book.no_bids || []).slice(-8).reverse();
  const max = Math.max(1, ...[...yes, ...no].map((l) => l[1]));
  const row = (side, price, qty) => `<div class="ladder-row ${side}">
      <span class="px">$${Number(price).toFixed(2)}</span>
      <span class="bar"><span style="width:${(qty / max) * 100}%"></span></span>
      <span class="qty">${Number(qty).toFixed(0)}</span></div>`;
  return `<div class="flex"><h4 style="margin:0;font-size:13px">Order book</h4>
      <span class="small right">best YES bid ${cents(m.book.best_yes_bid)} · implied YES ask ${cents(m.book.best_yes_ask)} · spread
      ${m.book.yes_spread != null ? (m.book.yes_spread * 100).toFixed(0) + "¢" : "—"}</span></div>
    <div class="ladder" style="margin-top:8px">
      ${yes.map(([p, q]) => row("yes", p, q)).join("")}
      <div class="ladder-row spread"><span class="px">spread</span><span class="bar"></span>
        <span class="qty">${m.book.yes_spread != null ? (m.book.yes_spread * 100).toFixed(0) + "¢" : "—"}</span></div>
      ${no.map(([p, q]) => row("no", p, q)).join("")}
    </div>
    <div class="small" style="margin-top:6px">Green = YES bids (you can sell into them). Red = NO bids; a NO bid at
    \$${Number(m.book.best_no_bid ?? 0).toFixed(2)} is a YES ask at \$${Number(m.book.best_yes_ask ?? 0).toFixed(2)}. Kalshi returns bids only.
    ${src("https://docs.kalshi.com/getting_started/orderbook_responses", "book semantics")}</div>`;
}

/* ---------------------------------------------------------------- projections */
RENDER.projection = async (root, status) => {
  const proj = await load("projections");
  const rows = proj.projections || [];
  const blocked = proj.status === "blocked" || !rows.length;
  root.innerHTML = `
    ${demoBanner()}
    <div class="page-head"><div class="kicker">Projection surface · estimates only</div>
      <h1>Projections</h1>
      <p>Two estimators are fitted independently. The headline confidence number is their disagreement; the
      market-anchored blend sits underneath. Home-court advantage is pinned to the measured home-win rate, not fitted.</p></div>
    ${blocked ? banner("warn", `<strong>Projections are gated.</strong> ${esc(proj.reason || "No slate has enough verified history yet.")} The gate needs ${esc(String((status.thresholds || {}).min_games_for_rating || 8))}+ completed games per fit
      and 30+ decided games to pin home-court advantage.`, "!") : ""}
    <div class="grid g4" style="margin-bottom:16px">
      ${metric("Training games", num(proj.training_games), "official completed finals")}
      ${metric("Home-court points", proj.hca && proj.hca.hca_points != null ? Number(proj.hca.hca_points).toFixed(2) : "—", proj.hca ? `measured rate ${pct(proj.hca.home_win_rate)}` : "not pinnable yet")}
      ${metric("Estimator A", esc((proj.estimators && proj.estimators.a && proj.estimators.a.kind) || "—"), proj.estimators ? `residual sd ${proj.estimators.a.residual_sd}` : "—")}
      ${metric("Estimator B", esc((proj.estimators && proj.estimators.b && proj.estimators.b.kind) || "—"), proj.estimators ? `residual sd ${proj.estimators.b.residual_sd}` : "—")}
    </div>
    ${rows.length ? table(
      [{ label: "Game" }, { label: "Tip (UTC)" }, { label: "A win%", num: true }, { label: "B win%", num: true },
       { label: "Disagreement", num: true }, { label: "Blend", num: true }, { label: "Market", num: true },
       { label: "Edge", num: true }, { label: "Rest home" }, { label: "Rest away" }, { label: "Arena" }],
      rows.map((r) => ({ cells: [
        `<strong>${esc(r.away)}</strong> @ <strong>${esc(r.home)}</strong><div class="small mono">${esc(r.game_id)}</div>`,
        esc(ts(r.tip_utc)),
        pct(r.estimate_a && r.estimate_a.home_win_prob, 1), pct(r.estimate_b && r.estimate_b.home_win_prob, 1),
        `<strong>${pct(r.disagreement, 1)}</strong>`,
        pct(r.blend, 1), r.market ? cents(r.market.implied_probability) : "—",
        r.edge_vs_market != null ? pct(r.edge_vs_market, 1) : "—",
        restCell(r.rest_home), restCell(r.rest_away), esc(r.arena || "—"),
      ] })),
      { note: "Disagreement is |pA − pB| in probability points. A large disagreement means the two models see the game differently — it is a warning, not an opportunity." }) : ""}
    ${section("How these numbers are produced", `<ul class="tight">
      <li><strong>Estimator A (component):</strong> ridge regression of team points on own offense and opponent defense,
        with the pinned HCA removed from the targets.</li>
      <li><strong>Estimator B (margin):</strong> ridge regression of home margin (HCA removed) on a single team power
        rating, recency-weighted with a 12-game half-life.</li>
      <li><strong>HCA pin:</strong> ${esc((proj.hca && proj.hca.method) || "not computed")} using
        ${esc(String((proj.hca && proj.hca.games) || 0))} decided games.</li>
      <li><strong>Totals:</strong> possessions × (home PPP + away PPP) when possession inputs exist — never an average of scoring averages.</li>
      <li><strong>Blend weight:</strong> ${esc((rows[0] && rows[0].blend_note) || "measured by out-of-sample log-loss before use")}.</li>
    </ul>`, "Methods are policy-fixed; thresholds live in engine/config.py and are printed on the Methods page.")}
  `;
};

function restCell(r) {
  if (!r || r.available === false) return `<span class="small">${esc((r && r.reason) || "n/a")}</span>`;
  const bits = [`${r.rest_days}d rest`];
  if (r.back_to_back) bits.push("B2B");
  if (r.three_in_four) bits.push("3-in-4");
  return esc(bits.join(" · "));
}

/* ---------------------------------------------------------------- strategies */
RENDER.strategies = async (root) => {
  const board = await load("strategies");
  const rows = board.strategies || [];
  root.innerHTML = `
    ${demoBanner()}
    <div class="page-head"><div class="kicker">Pre-registration · gates · leaderboard</div>
      <h1>Strategies</h1>
      <p>Each strategy is frozen before its first simulated bet: signal, thresholds, universe, decision time and the
      exact settlement rule. The freeze hash is published. A changed definition blocks the strategy; it does not
      silently update it.</p></div>
    ${banner("info", `Code version <code>${esc(board.code_version || "—")}</code>. ${esc(board.note || "")}`, "i")}
    <div class="stack">
      ${rows.map((s) => `<article class="card">
        <div class="flex"><h2 style="margin:0">${esc(s.name)}</h2>
          <span class="right">${statusPill(s.status)}</span></div>
        <p class="sub mono" style="margin-top:4px">${esc(s.id)}</p>
        <p>${esc(s.hypothesis)}</p>
        <div class="grid g2">
          <dl class="kv">
            <dt>Signal</dt><dd>${esc(s.signal)}</dd>
            <dt>Universe</dt><dd>${esc(s.universe)}</dd>
            <dt>Decision time</dt><dd>${esc(s.decision_time)}</dd>
            <dt>Settlement rule</dt><dd>${esc(s.settlement_rule)}</dd>
          </dl>
          <dl class="kv">
            <dt>Thresholds</dt><dd class="mono">${esc(JSON.stringify(s.thresholds || {}))}</dd>
            <dt>Freeze hash</dt><dd class="mono" title="${esc((s.preregistration || {}).hash || "")}">${esc(shortHash((s.preregistration || {}).hash))}</dd>
            <dt>Frozen at</dt><dd>${esc(ts((s.preregistration || {}).frozen_at))}</dd>
            <dt>Resolved bets</dt><dd>${num((s.evidence || {}).n || 0)}</dd>
          </dl>
        </div>
        <h4 style="margin-top:12px">Gates</h4>
        ${table([{ label: "Gate" }, { label: "State" }, { label: "Detail" }],
          (s.gates || []).map((g) => ({ cells: [`<span class="mono">${esc(g.id)}</span>`,
            g.passed ? tag("ok", "pass") : tag("bad", "blocked"), esc(g.detail)] })),
          { empty: "No gates evaluated yet." })}
        ${s.status && s.status.startsWith("eligible") ? banner("ok", "This strategy cleared every gate. Results still need a bootstrap interval that excludes zero before any promotion.", "✓") : ""}
      </article>`).join("")}
    </div>
    ${section("Leaderboard", table(
      [{ label: "Strategy" }, { label: "Resolved" }, { label: "P&L", num: true }, { label: "Wins" }, { label: "Status" }],
      rows.filter((s) => (s.evidence || {}).n).map((s) => ({ cells: [
        esc(s.name), num(s.evidence.n), money(s.evidence.pnl_cents), num(s.evidence.wins), statusPill(s.status)] })),
      { empty: "No resolved bets yet, so the leaderboard is empty by design. It ranks only settled, net-of-fee results." }),
      "A strategy needs 100 resolved bets, a positive bootstrap lower bound and a Benjamini-Hochberg pass before it counts.")}
  `;
};

function statusPill(status) {
  const s = String(status || "");
  if (s.startsWith("eligible")) return pill("ok", s);
  if (s.startsWith("blocked") || s.startsWith("not ")) return pill("bad", s);
  if (s.startsWith("awaiting")) return pill("warn", s);
  return pill("muted", s || "unknown");
}

/* ---------------------------------------------------------------- portfolio */
RENDER.portfolio = async (root) => {
  const p = await load("portfolio");
  const perf = p.performance || {};
  const trades = (p.trades || []).slice().reverse().slice(0, 80);
  const curve = (p.equity_curve || []).map((c) => [Math.floor(new Date(c.ts).getTime() / 1000), c.equity_cents / 100]);
  root.innerHTML = `
    ${demoBanner()}
    <div class="page-head"><div class="kicker">Paper book · Kalshi demo</div>
      <h1>Portfolio</h1>
      <p>Demo-account fills and simulated fills are counted separately and never pooled. Every trade stores its
      execution type, the quote it filled against, the model probability and the fee.</p></div>
    ${p.status && p.status !== "ok" ? banner("warn", `<strong>Book status: ${esc(p.status)}.</strong>
      ${esc(p.reason || "The demo account has not been reconciled on this runner.")}`, "!") : ""}
    <div class="grid g4" style="margin-bottom:16px">
      ${metric("Cash", money(perf.cash_cents), `started ${money(perf.starting_cash_cents)}`)}
      ${metric("Realized P&L", money(perf.realized_pnl_cents), perf.return_pct != null ? `${pct(perf.return_pct, 2)} of start` : "—", (perf.realized_pnl_cents || 0) > 0 ? "accent" : "")}
      ${metric("Resolved trades", num(perf.resolved_trades), `${num(perf.open_positions)} open`)}
      ${metric("Hit rate", pct(perf.hit_rate), `fees ${money(perf.fees_paid_cents)}`)}
    </div>
    <div class="chart-card" style="margin-bottom:16px">
      <div class="chart-head"><div><h3>Equity curve</h3><div class="small">cash + open positions marked at the stored bid</div></div></div>
      <div class="chart-box" id="equity"></div>
    </div>
    ${section("Trades", table(
      [{ label: "When" }, { label: "Action" }, { label: "Market", mono: true }, { label: "Side" }, { label: "Contracts", num: true },
       { label: "Price", num: true }, { label: "Result" }, { label: "P&L", num: true }, { label: "Execution" }],
      trades.map((t) => ({ cells: [esc(ts(t.ts)), esc(t.action), esc(t.market_ticker), esc(t.side || "—"),
        num(t.contracts, 2), cents(t.price), esc(t.result || "—"),
        t.pnl_cents != null ? money(t.pnl_cents) : "—", tag(t.execution === "kalshi_demo" ? "ok" : "info", t.execution || "—")] })),
      { empty: "No trades. With no demo credentials, the pipeline will simulate a fill only at a recorded quote — and it will say so." }))}
    <div class="grid g2" style="margin-top:16px">
      ${section("By strategy", table([{ label: "Strategy" }, { label: "n", num: true }, { label: "P&L", num: true }],
        Object.entries(perf.by_strategy || {}).map(([k, v]) => ({ cells: [esc(k), num(v.n), money(v.pnl_cents)] })),
        { empty: "No resolved trades." }))}
      ${section("By execution type", table([{ label: "Execution" }, { label: "n", num: true }, { label: "P&L", num: true }],
        Object.entries(perf.by_execution || {}).map(([k, v]) => ({ cells: [esc(k), num(v.n), money(v.pnl_cents)] })),
        { empty: "No resolved trades." }))}
    </div>
    ${section("Reconciliation", `<dl class="kv">
      <dt>Demo balance read</dt><dd>${p.account ? money(p.account.balance_cents) : "never read on this runner"}</dd>
      <dt>Local paper cash</dt><dd>${money(p.cash_cents)}</dd>
      <dt>Drift</dt><dd>${p.cash_drift_cents != null ? money(p.cash_drift_cents) : "—"}</dd>
      <dt>Rule</dt><dd>drift must be ≤ 1 cent before the bet surface can open</dd>
    </dl>`, "Local cash is only trusted when it equals the exchange's own balance.")}`;
  const eq = document.getElementById("equity");
  if (curve.length > 1) mountChart(eq, [{ name: "equity ($)", points: curve }], { title: "Equity", subtitle: "x: time · y: dollars" });
  else eq.innerHTML = `<div class="empty">The equity curve appears after the first mark-to-market run.</div>`;
};

/* ---------------------------------------------------------------- validation */
RENDER.validation = async (root, status) => {
  const [bt, luck] = await Promise.all([load("backtests"), load("luck")]);
  const gates = status.gates || [];
  const m = bt.metrics || {};
  const tradingClosed = status.surfaces && status.surfaces.bet && !status.surfaces.bet.enabled;
  root.innerHTML = `
    ${demoBanner()}
    <div class="page-head"><div class="kicker">Validation · gates · luck · dependence</div>
      <h1>Validation</h1>
      <p>A result counts only if it beats the market's own log-loss, survives fees, clears a sample-size gate,
      and keeps a positive bootstrap bound after a multiple-testing correction.</p></div>
    ${banner(tradingClosed ? "warn" : "ok", tradingClosed
      ? `<strong>Bet surface closed.</strong> ${esc(String((status.surfaces.bet.blocked_by || []).length))} gates are failing.
         Nothing here is a trade recommendation.`
      : "<strong>Bet surface open.</strong> All gates passed on this snapshot.", tradingClosed ? "!" : "✓")}
    ${section("Publication gates", table(
      [{ label: "Gate" }, { label: "State" }, { label: "Detail" }, { label: "Sources" }],
      gates.map((g) => ({ cells: [`<span class="mono">${esc(g.id)}</span>`, g.passed ? tag("ok", "pass") : tag("bad", "blocked"),
        esc(g.detail), (g.sources || []).filter(Boolean).map((u) => src(u, "link")).join(" ") || "—"] })),
      { note: "Gates decide permission to publish, not quality. A passing gate never implies an edge." }))}
    <div class="grid g2" style="margin-top:16px">
      ${section("Model metrics (out-of-sample)", `<dl class="kv">
        <dt>Rows</dt><dd>${num(m.n)}</dd>
        <dt>Log-loss</dt><dd>${m.model ? esc(String(m.model.log_loss ?? "—")) : "—"}</dd>
        <dt>Brier</dt><dd>${m.model ? esc(String(m.model.brier ?? "—")) : "—"}</dd>
        <dt>AUC</dt><dd>${m.model ? esc(String(m.model.auc ?? "—")) : "—"}</dd>
        <dt>Market baseline</dt><dd>${m.market_baseline ? esc(String(m.market_baseline.log_loss ?? "not stored")) : "not measured"}</dd>
      </dl><p class="small">${esc(m.market_baseline_note || "")}</p>`, "Walk-forward: each prediction uses only earlier games.")}
      ${section("Promotion checklist", `<ul class="tight">
        <li>Beat the market log-loss on untouched data</li>
        <li>Clear 100 resolved bets at the fee-inclusive price</li>
        <li>Positive net P&amp;L and a bootstrap lower bound above zero</li>
        <li>Exact binomial test versus a coin flip</li>
        <li>Benjamini-Hochberg pass across all strategies</li>
        <li>No dependence on a team outside the luck band</li>
      </ul>`, "All six are required; five is a fail.")}
    </div>
    ${section("Calibration", table([{ label: "Predicted bin" }, { label: "n", num: true }, { label: "Mean predicted", num: true }, { label: "Observed", num: true }],
      (m.model && m.model.calibration || []).map((c) => ({ cells: [esc(c.bin), num(c.n), esc(String(c.mean_predicted)), esc(String(c.observed))] })),
      { empty: "No calibration rows yet." }))}
    ${section("Luck by team", table([{ label: "Team" }, { label: "Games", num: true }, { label: "Wins", num: true },
      { label: "Expected wins", num: true }, { label: "Luck z", num: true }, { label: "Band" }],
      (luck.teams || []).map((t) => ({ cells: [esc(t.team), num(t.games), num(t.wins), esc(String(t.expected_wins)),
        esc(String(t.luck_z ?? "—")), t.inside_noise_band ? tag("ok", "inside") : tag("bad", "outside")] })),
      { empty: esc(luck.reason || "No out-of-sample probabilities yet.") }),
      `z = (W − E) / √Σp(1−p) with band ±${esc(String(luck.band ?? 2))}. A strategy may not lean on a team outside the band.`)}
    ${section("Parlay pricing", `<p>Every combo is quoted twice: the naive product and the dependence-adjusted price using a
      tetrachoric rho measured from joint outcomes. With fewer than 30 joint observations the rho is withheld and only the
      naive product is printed.</p><p class="small">rho = cos(π / (1 + √OR)) from the 2×2 outcome table (Pearson's cosine
      approximation). The two numbers are shown side by side on purpose: hiding the naive price would hide the size of the
      dependence correction.</p>`)}
  `;
};

/* ---------------------------------------------------------------- injuries */
RENDER.injuries = async (root) => {
  const inj = await load("injuries");
  const reports = (inj.reports || []).slice().reverse();
  const latest = inj.latest_parse || [];
  root.innerHTML = `
    ${demoBanner()}
    <div class="page-head"><div class="kicker">Official injury report · revisions</div>
      <h1>Injuries</h1>
      <p>Every retrieved report is stored with its URL, retrieval time and SHA-256. Consecutive reports are diffed to
        surface status changes. The banner prints both the report revision time and when we retrieved it.</p></div>
    ${reports.length ? banner("info", `<strong>Latest stored revision:</strong> ${esc(reports[0].label)} on
      ${esc(reports[0].date)} · retrieved ${esc(ts(reports[0].retrieved_at))} ·
      hash <span class="mono">${esc(shortHash(reports[0].sha256))}</span> ·
      ${src(reports[0].url, "official PDF")}`, "i") :
      banner("warn", `No injury report is stored on this branch yet. ${src("https://www.nba.com/players/injury-report", "Official injury report")}`, "!")}
    ${section("Revision timeline", table(
      [{ label: "Date" }, { label: "Revision" }, { label: "Retrieved" }, { label: "SHA-256", mono: true }, { label: "PDF" }],
      reports.map((r) => ({ cells: [esc(r.date), esc(r.label), esc(ts(r.retrieved_at)), `<span class="mono">${esc(shortHash(r.sha256))}</span>`, src(r.url, "open")] })),
      { empty: "No revisions stored." }), "Each row is a distinct PDF content hash, so a re-published file with identical content is not double counted.")}
    ${section("Detected status changes", table(
      [{ label: "Type" }, { label: "Team" }, { label: "From" }, { label: "To" }, { label: "Raw line" }],
      (inj.changes || []).map((c) => ({ cells: [tag(c.type === "status_change" ? "bad" : "muted", c.type), esc(c.team || "—"),
        esc(c.from || "—"), esc(c.to || "—"), `<span class="small">${esc((c.row && c.row.raw_line) || "—")}</span>`] })),
      { empty: "No diff yet: the pipeline needs at least two stored reports." }),
      esc(inj.verification || "Parsed rows are machine-extracted unless a gate says otherwise."))}
    ${section("Machine-extracted rows", table(
      [{ label: "Team" }, { label: "Player" }, { label: "Status" }, { label: "Reason" }, { label: "Game" }, { label: "Source" }],
      latest.slice(0, 80).map((r) => ({ cells: [
        `${esc(r.team || "—")}${r.team_inferred ? ' <span class="small">(carried)</span>' : ""}`,
        esc(r.player || "—"),
        tag(r.status === "Out" ? "bad" : r.status === "Available" ? "ok" : "warn", r.status || "—"),
        `<span class="small">${esc((r.reason || "—").slice(0, 90))}</span>`,
        `<span class="small">${esc([r.game_date, r.game_time, r.matchup].filter(Boolean).join(" · "))}</span>`,
        src(reports[0] && reports[0].url, "PDF")] })),
      { empty: "No parsed rows yet: pypdf must be installed and the report table must be readable." }),
      "Parsed from the official PDF table; a carried team means the cell was blank in a wrapped row. Excluded from the bet gate until a human confirms.")}
    ${section("Minutes redistribution model", `<p>For each team the top eight players by minute share are explicit. When a
      player is unavailable, their minutes move to the survivors proportionally, and replacement production is valued at a
      stated ratio of the missing player's per-minute impact.</p>
      <p class="mono small">Δteam_points = −Σ(impact_per_min × minutes_out × (1 − replacement_ratio))</p>
      <p class="small">Inputs needed per team: top-8 minute shares and per-minute impact. Those come from player game logs,
      which require the team/player stats endpoints; their status is published as a gate on the Validation page.</p>`)}
  `;
};

/* ---------------------------------------------------------------- results */
RENDER.results = async (root) => {
  const [res, led, setl] = await Promise.all([load("results"), load("ledger"), load("settlements")]);
  const games = (res.games || []).slice().reverse();
  const v = led.verification || {};
  const rows = (setl.markets ? Object.entries(setl.markets) : []);
  root.innerHTML = `
    ${demoBanner()}
    <div class="page-head"><div class="kicker">Official finals · settlement · sealed ledger</div>
      <h1>Results & settlement</h1>
      <p>One row per game: date, teams, final score and quarter scores. A market settles only when the game is Final
        and each team's quarters sum to its final score.</p></div>
    ${section("Verified finals", table(
      [{ label: "Date" }, { label: "Matchup" }, { label: "Final" }, { label: "Away quarters" }, { label: "Home quarters" },
       { label: "Winner" }, { label: "Verified" }, { label: "Source" }],
      games.map((g) => ({ cells: [
        esc(g.date), `${esc(g.away_team)} @ ${esc(g.home_team)}`,
        `<strong>${esc(String(g.away_score))}–${esc(String(g.home_score))}</strong>`,
        `<span class="mono small">${esc((g.away_quarters || []).join(" · "))}</span>`,
        `<span class="mono small">${esc((g.home_quarters || []).join(" · "))}</span>`,
        esc(g.home_win ? g.home_team : g.away_team), g.verified ? tag("ok", "verified") : tag("bad", "unverified"),
        src(g.source, "official")] })),
      { empty: "No verified finals stored yet.",
        note: "Rejected games are listed in the run log with the exact reason (status not Final, or quarter mismatch)." }))}
    ${section("Market settlements", table(
      [{ label: "Market", mono: true }, { label: "Result" }, { label: "Winning team" }, { label: "Score" }, { label: "Cross-check" }, { label: "Rule" }],
      rows.map(([ticker, i]) => ({ cells: [esc(ticker), tag(i.result === "yes" ? "ok" : "bad", i.result || "—"),
        esc(i.winning_team || "—"), i.home_score != null ? `${esc(String(i.away_score))}–${esc(String(i.home_score))}` : "—",
        esc(i.cross_check || i.reason || "—"), `<span class="small">${esc(i.rule || "")}</span>`] })),
      { empty: "No settled markets yet.", note: "A Kalshi result is cross-checked against the official final; a mismatch is flagged, never averaged." }))}
    ${section("Ledger integrity", `<div class="flex" style="margin-bottom:10px">
        ${v.ok ? pill("ok", `chain verified · ${v.entries} entries`) : pill("bad", `chain problem · ${v.entries || 0} entries`)}
        <span class="small right">verified ${esc(ts(v.verified_at))}</span></div>
      <p class="small mono">${esc(v.method || "sha256(prev_hash || sha256(record))")}</p>
      ${(v.problems || []).length ? `<div class="err">${v.problems.map((p) => esc(`seq ${p.seq}: ${p.problem}`)).join("<br>")}</div>` : ""}
      ${(led.picks || []).length ? `<div class="table-wrap" style="margin-top:10px"><table>
        <thead><tr><th>Pick</th><th>Market</th><th>Side</th><th>Model</th><th>Edge</th><th>Sealed hash</th><th>Settlement</th></tr></thead>
        <tbody>${led.picks.map((p) => `<tr><td class="mono">${esc(p.pick_id)}</td><td class="mono">${esc(p.market_ticker)}</td>
          <td>${esc(p.side)}</td><td>${pct(p.model_probability)}</td><td>${pct(p.edge)}</td>
          <td class="mono" title="${esc(p.hash)}">${esc(shortHash(p.hash))}</td>
          <td>${p.settlement ? tag(p.settlement.result === "yes" ? "ok" : "bad", `settled ${p.settlement.result}`) : tag("warn", "open")}</td></tr>`).join("")}
        </tbody></table></div>` : `<div class="empty">No picks sealed yet.</div>`}`
      , "A pick's hash is published before tip; the settlement entry commits to that hash, so a later edit breaks the chain.")}
  `;
};

/* ---------------------------------------------------------------- questions */
RENDER.questions = async (root) => {
  const q = await load("questions");
  const rows = q.questions || [];
  root.innerHTML = `
    ${demoBanner()}
    <div class="page-head"><div class="kicker">Decision readiness</div>
      <h1>Questions to resolve</h1>
      <p>What we have, what is missing, and how to find the missing piece. A question is only answered when a gate
        passes or a source is stored — not when the answer sounds plausible.</p></div>
    ${banner("info", esc(q.note || ""), "?")}
    ${table(
      [{ label: "#" }, { label: "Question" }, { label: "What we have" }, { label: "What is missing" }, { label: "How to resolve" },
       { label: "Status" }, { label: "Live state" }, { label: "Source" }],
      rows.map((r) => ({ cells: [`<span class="mono">${esc(r.id)}</span>`, `<strong>${esc(r.question)}</strong>`,
        esc(r.have), esc(r.missing), esc(r.how_to_resolve), statusPill(r.status), `<span class="small">${esc(r.live_state || "—")}</span>`,
        src(r.source, "source")] })),
      { note: "Nothing on the bet surface is permitted while a blocking question stays open." })}
  `;
};

/* ---------------------------------------------------------------- suggestions */
RENDER.suggestions = async (root) => {
  const s = await load("suggestions");
  const rows = s.suggestions || [];
  root.innerHTML = `
    ${demoBanner()}
    <div class="page-head"><div class="kicker">Review queue · continuous improvement</div>
      <h1>Suggestions</h1>
      <p>Ideas for making the desk easier to decide from, each with its status and the reason it matters. This is the
        page to review when you want to change how the site works.</p></div>
    ${banner("info", esc(s.how_to_review || ""), "i")}
    ${section("Open suggestions", table(
      [{ label: "#" }, { label: "Area" }, { label: "Suggestion" }, { label: "Why it matters" }, { label: "Effort" }, { label: "Status" }],
      rows.map((r) => ({ cells: [`<span class="mono">${esc(r.id)}</span>`, esc(r.area), esc(r.suggestion), esc(r.why),
        tag("muted", r.effort), statusPill(r.status)] })), {}))}
    ${section("Change log", table([{ label: "Date" }, { label: "Change" }],
      (s.changelog || []).map((c) => ({ cells: [esc(c.date), esc(c.change)] })), {}))}
  `;
};

/* ---------------------------------------------------------------- review */
RENDER.review = async (root, status) => {
  const [q, lim, board, srcs] = await Promise.all([load("questions"), load("limitations"), load("strategies"), load("sources")]);
  const failed = (status.gates || []).filter((g) => !g.passed);
  const openQ = (q.questions || []).filter((x) => x.status !== "measurable" && x.status !== "gated");
  const blockedStrategies = (board.strategies || []).filter((s) => String(s.status).startsWith("blocked") || String(s.status).startsWith("not "));
  const unverifiedFeeds = (srcs.runtime_provenance || []).filter((f) => !f.sha256 || f.error);
  root.innerHTML = `
    ${demoBanner()}
    <div class="page-head"><div class="kicker">Flagged for manual review</div>
      <h1>Review</h1>
      <p>Everything that is unverified, blocked or unproven, with its source link. Nothing on this page blocks the
        repository from publishing; it blocks the bet surface and it asks you for a decision.</p></div>
    ${banner("bad", `<strong>Do not trade from this page.</strong> The items below are exactly what would make a trade
      unsound today. ${esc(status.surfaces && status.surfaces.bet && !status.surfaces.bet.enabled ? "The bet surface is closed." : "")}`, "⚠")}
    <div class="grid g4" style="margin-bottom:16px">
      ${metric("Failing gates", num(failed.length), `${status.gates_total || 0} evaluated`, "danger")}
      ${metric("Open questions", num(openQ.length), "with missing evidence")}
      ${metric("Blocked strategies", num(blockedStrategies.length), `${(board.strategies || []).length} registered`)}
      ${metric("Unverified feeds", num(unverifiedFeeds.length), "no hash or error")}
    </div>
    ${section("Failing gates", table([{ label: "Gate" }, { label: "Detail" }, { label: "Source" }],
      failed.map((g) => ({ cells: [`<span class="mono">${esc(g.id)}</span>`, esc(g.detail), (g.sources || [])[0] ? src(g.sources[0], "link") : "—"] })),
      { empty: "No failing gates." }))}
    ${section("Unverified values and irregular sources", table([{ label: "Feed" }, { label: "HTTP" }, { label: "Problem" }, { label: "Link" }],
      unverifiedFeeds.map((f) => ({ cells: [esc(f.feed), esc(String(f.http_status ?? "—")), esc(f.error || "no content hash"),
        src(f.url, "open")] })), { empty: "Every stored feed has a URL, a time and a hash." }))}
    ${section("Questions with missing evidence", table([{ label: "#" }, { label: "Question" }, { label: "Missing" }, { label: "How to resolve" }],
      openQ.map((x) => ({ cells: [`<span class="mono">${esc(x.id)}</span>`, esc(x.question), esc(x.missing), esc(x.how_to_resolve)] })),
      { empty: "No open questions." }))}
    ${section("Strategies not eligible", table([{ label: "Strategy" }, { label: "Status" }, { label: "First blocking gate" }],
      blockedStrategies.map((s) => ({ cells: [esc(s.name), statusPill(s.status),
        esc(((s.gates || []).find((g) => !g.passed) || {}).detail || "—")] })), { empty: "No blocked strategies." }))}
    ${section("Known tool limitations", table([{ label: "Tool" }, { label: "Limit" }, { label: "Impact" }, { label: "Source" }],
      (lim.limitations || []).map((l) => ({ cells: [`<strong>${esc(l.tool)}</strong>`, esc(l.limitation), esc(l.impact), src(l.source, "docs")] })),
      { empty: "None." }))}
    ${section("Security flags", `<ul class="tight">
      <li><strong>Exposed demo key.</strong> A Kalshi demo Ed25519 private key was pasted into the request that produced
        this repository. It is not written into any file here; it was also not accepted by the Actions secrets API from
        this integration. Rotate it in Kalshi before use.</li>
      <li><strong>Never commit keys.</strong> The only supported path is repository secrets read at runtime by the
        workflow. The browser never receives a key, and no page can place an order.</li>
      <li><strong>Demo only.</strong> No production Kalshi host or production credential is referenced anywhere in the code.</li>
    </ul>`)}
  `;
};

/* ---------------------------------------------------------------- data / sources / limitations */
RENDER.data = async (root, status) => {
  const [srcs, manifest, probe] = await Promise.all([load("sources"), load("manifest"), load("probe")]);
  const feeds = status.feeds || [];
  const counts = status.counts || {};
  root.innerHTML = `
    ${demoBanner()}
    <div class="page-head"><div class="kicker">Provenance first</div>
      <h1>Data & methods</h1>
      <p>Each feed row is a URL the pipeline requested on this snapshot, with its HTTP status, retrieval time and
        content hash. A source link is not evidence until the row exists.</p></div>
    <div class="grid g4" style="margin-bottom:16px">
      ${metric("Feeds with hashes", num(feeds.filter((f) => f.sha256).length), `${feeds.length} recorded`)}
      ${metric("Training games", num(counts.training_games), "official completed finals")}
      ${metric("Injury PDFs stored", num(counts.injury_reports_stored), `${num(counts.injury_rows_parsed)} machine-parsed rows`)}
      ${metric("Ledger entries", num(counts.ledger_entries), "chained pick + settle records")}
    </div>
    ${section("Feed register", table(
      [{ label: "Feed" }, { label: "HTTP" }, { label: "Retrieved" }, { label: "SHA-256", mono: true }, { label: "Link" }],
      feeds.map((f) => ({ cells: [esc(f.feed), f.http_status ? tag(f.http_status === 200 ? "ok" : "bad", String(f.http_status)) : tag("muted", "—"),
        `<span class="small">${esc(ts(f.retrieved_at))}<br>${esc(ago(f.retrieved_at))}</span>`,
        `<span class="mono small">${esc(f.sha256 || "—")}</span>`, src(f.url, "open")] })),
      { empty: "No feeds recorded." }))}
    ${probe && !probe.__error ? section("Feed reachability from the runner",
        table([{ label: "Candidate" }, { label: "HTTP" }, { label: "Bytes", num: true },
               { label: "Attempts", num: true }, { label: "Server" }, { label: "Retrieved" }, { label: "Link" }],
          (probe.candidates || []).map((c) => ({ cells: [
            `<strong>${esc(c.label)}</strong><div class="small mono">${esc(String(c.url).slice(0, 70))}</div>`,
            c.status ? tag(c.status === 200 ? "ok" : "bad", String(c.status)) : tag("bad", c.error ? "error" : "—"),
            num(c.bytes), num(c.attempts), esc(c.server || "—"),
            `<span class="small">${esc(ts(c.retrieved_at))}</span>`, src(c.url, "open")] })),
          { note: `Measured ${esc(ts(probe.generated_at))} on the runner that has network access; a 403 here means the endpoint refuses datacenter clients, not that the pipeline is broken.` })) : ""}
    ${section("Pipeline commands", `<pre class="mono small" style="white-space:pre-wrap;margin:0">python -m engine.cli ingest    # Kalshi public market data, books, candles; NBA scoreboard, schedule, injuries
python -m engine.cli settle    # verified finals -> results, paper positions, sealed ledger
python -m engine.cli project   # two estimators, pinned HCA, slate projections
python -m engine.cli paper     # pre-register, seal picks, execute on demo or simulate at a recorded quote
python -m engine.cli build     # render the bundles this site reads
python -m engine.cli all       # what the schedule runs, in the same order
python -m engine.cli seed      # replay captured payloads offline (proves the parsers)
python -m engine.cli verify    # re-verify the ledger hash chain</pre>`, "Runs in GitHub Actions because the authoring sandbox has no route to kalshi.co or nba.com.")}
    ${section("Policy constants", `<dl class="kv">
      <dt>Freshness</dt><dd>markets 30 min · scoreboard 15 min · schedule 36 h · injuries 12 h</dd>
      <dt>Samples</dt><dd>${esc(JSON.stringify(status.thresholds || {}))}</dd>
      <dt>Risk envelope</dt><dd>2% bankroll per pick · $5 cap · 12 open positions · 25% Kelly cap</dd>
      <dt>Luck band</dt><dd>|z| ≤ 2.0; out-of-band dependence blocks a strategy</dd>
      <dt>Surfaces</dt><dd>${esc((srcs.policy || {}).surfaces || "")}</dd>
      <dt>Settlement</dt><dd>${esc((srcs.policy || {}).settlement || "")}</dd>
    </dl>`)}
    ${section("Bundle manifest", table([{ label: "File", mono: true }, { label: "Bytes", num: true }],
      (manifest.files || []).map((f) => ({ cells: [esc(f.file), num(f.bytes)] })), { empty: "No bundles yet." }))}
  `;
};

RENDER.sources = async (root) => {
  const s = await load("sources");
  root.innerHTML = `
    ${demoBanner()}
    <div class="page-head"><div class="kicker">Official sources</div>
      <h1>Sources</h1>
      <p>Every row below was opened during the build of this repository or is requested by the running pipeline.
        Rows marked "runtime" carry the hash of what the pipeline actually received.</p></div>
    ${section("Source register", table(
      [{ label: "Source" }, { label: "Used for" }, { label: "Checked" }, { label: "Official" }, { label: "Link" }],
      (s.register || []).map((r) => ({ cells: [`<strong>${esc(r.title)}</strong><div class="small mono">${esc(r.id)}</div>`,
        esc(r.used_for), esc(r.checked), r.official ? tag("ok", "official") : tag("warn", "not official"),
        src(r.url, "open")] })), {}))}
    ${section("Runtime provenance", table(
      [{ label: "Feed" }, { label: "HTTP" }, { label: "Retrieved" }, { label: "SHA-256", mono: true }, { label: "Link" }],
      (s.runtime_provenance || []).map((f) => ({ cells: [esc(f.feed), esc(String(f.http_status ?? "—")), esc(ts(f.retrieved_at)),
        `<span class="mono small">${esc(f.sha256 || "—")}</span>`, src(f.url, "open")] })), { empty: "No runtime rows yet." }))}
    ${section("What is deliberately not sourced", `<ul class="tight">
      <li><strong>Kalshi Pro Canvas trend metadata:</strong> behind a login, no public endpoint was documented in the pages read.
        Linked only.</li>
      <li><strong>Arena coordinates for travel distance:</strong> no official NBA coordinate table was found; the travel feature
        stays off rather than using an invented table.</li>
      <li><strong>"Causes" of price jumps:</strong> not claimed. Only candidate context links are attached.</li>
    </ul>`)}
  `;
};

RENDER.limitations = async (root) => {
  const l = await load("limitations");
  root.innerHTML = `
    ${demoBanner()}
    <div class="page-head"><div class="kicker">Connected tools · manual review</div>
      <h1>Limitations</h1>
      <p>What each connected tool can and cannot do for this project, its impact, and the workaround in place.
        This is the page to review when something seems missing.</p></div>
    ${table(
      [{ label: "Tool" }, { label: "Connected" }, { label: "Used for" }, { label: "Limitation" }, { label: "Impact" }, { label: "Workaround" }, { label: "Docs" }],
      (l.limitations || []).map((x) => ({ cells: [`<strong>${esc(x.tool)}</strong>`, esc(x.connected), esc(x.used_for),
        esc(x.limitation), esc(x.impact), esc(x.workaround), src(x.source, "docs")] })),
      { note: "Requested tools that are not connected are listed rather than implied." })}
  `;
};

document.addEventListener("DOMContentLoaded", boot);
