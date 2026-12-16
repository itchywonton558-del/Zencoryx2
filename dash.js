/* NBA Decision Lab — Live capture dashboard renderer (zero external runtime dependencies).
 *
 * Powers the Live Markets, Picks (gated), Portfolio and Slate pages.
 * Data is read ONLY from committed JSON that carries source_url + retrieved_at_utc:
 *   data/live-capture/site_refresh.json     official NBA / Kalshi DEMO capture (Actions, every 10 min)
 *   data/live-capture/kalshi_orderbooks.json order-book ladders for open NBA game contracts
 *   data/status.json                         validation gates (bet surface lock)
 *   data/paper.json                          paper trading ledger (seed balance, trades)
 *   data/game_results.json                   verified finals with quarter scores + source links
 *
 * Nothing on these pages is inferred: when a value is missing the cell stays "—" and the
 * empty state says why. Values are never simulated in the live view (the desk ?demo=1
 * fixture is a separate, clearly labelled surface).
 */
(function () {
  "use strict";

  const CAPTURE = "data/live-capture/";
  const REFRESH_MS = 60000; // the Actions workflow rewrites the JSON every 10 minutes; the page re-reads it every minute

  function esc(v) { return window.NBALab ? window.NBALab.esc(v) : String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
  function src(url, label = "Source") {
    if (!url || !String(url).startsWith("https://")) return '<span class="badge badge-warn">Unverified</span>';
    return `<a class="src-link" href="${esc(url)}" target="_blank" rel="noopener">${esc(label)} ↗</a>`;
  }
  function fmt(v, d = 2) {
    if (v === null || v === undefined || v === "") return "—";
    const n = Number(v);
    return Number.isFinite(n) ? n.toFixed(d) : "—";
  }
  function fmtVol(v) {
    if (v === null || v === undefined) return "—";
    const n = Number(v);
    if (!Number.isFinite(n)) return "—";
    return n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(Math.round(n));
  }
  function money(v) {
    if (v === null || v === undefined) return "—";
    const n = Number(v);
    return Number.isFinite(n) ? `$${n.toFixed(2)}` : "—";
  }
  function cents(v) {
    if (v === null || v === undefined) return "—";
    const n = Number(v);
    return Number.isFinite(n) ? `${(n * 100).toFixed(n * 100 % 1 === 0 ? 0 : 1)}¢` : "—";
  }
  function ageText(iso) {
    if (!iso) return "unknown capture time";
    const t = Date.parse(iso);
    if (!Number.isFinite(t)) return String(iso);
    const mins = Math.max(0, Math.round((Date.now() - t) / 60000));
    return mins < 1 ? "just now" : `${mins} min ago`;
  }
  async function getJSON(url) {
    const r = await fetch(url, { cache: "no-store" });
    if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
    return r.json();
  }
  function emptyRow(tbody, cols, message) {
    tbody.innerHTML = `<tr><td colspan="${cols}"><em>${esc(message)}</em></td></tr>`;
  }

  // ------------------------------------------------------------------ Live Markets
  const WINDOWS = [
    { id: "60s", label: "60s (seconds)", sec: 60 },
    { id: "15m", label: "15m (minutes)", sec: 900 },
    { id: "1h", label: "1h (minutes)", sec: 3600 },
    { id: "6h", label: "6h (hours)", sec: 21600 },
    { id: "24h", label: "24h (hours)", sec: 86400 },
    { id: "all", label: "All (captured history)", sec: 0 },
  ];

  const liveState = { refresh: null, books: [], eventTicker: "", windowId: "all" };

  function chartFrame(canvas) {
    const dpr = Math.max(1, Math.min(2, window.devicePixelRatio || 1));
    const cssW = canvas.clientWidth || canvas.parentElement?.clientWidth || 960;
    const cssH = 320;
    canvas.width = Math.round(cssW * dpr);
    canvas.height = Math.round(cssH * dpr);
    canvas.style.width = cssW + "px";
    canvas.style.height = cssH + "px";
    const ctx = canvas.getContext("2d");
    if (ctx && ctx.setTransform) ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, w: cssW, h: cssH };
  }

  function drawPriceChart(canvas, event, windowSec, jumps) {
    if (!canvas) return { drawn: 0, message: "" };
    const { ctx, w, h } = chartFrame(canvas);
    if (!ctx) return { drawn: 0, message: "canvas unavailable" };
    const padL = 46, padR = 14, padT = 14, padB = 34;
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = "#fbfcfe";
    ctx.fillRect(0, 0, w, h);

    const all = (event?.points || []).map((pt) => ({ t: Date.parse(pt.t), p: pt.p || {} })).filter((pt) => Number.isFinite(pt.t));
    const cutoff = windowSec > 0 ? Date.now() - windowSec * 1000 : -Infinity;
    const pts = all.filter((pt) => pt.t >= cutoff);
    const teams = Object.keys(pts[0]?.p || all[0]?.p || {});
    if (!pts.length) {
      ctx.fillStyle = "#6b7280";
      ctx.font = "13px system-ui, sans-serif";
      ctx.fillText(windowSec > 0
        ? "No captured observations inside this window yet — captures land every 10 min; unobserved prices are never interpolated."
        : "No captured price observations for this event.", padL, h / 2);
      return { drawn: 0, message: "no points in window" };
    }
    const xMin = pts[0].t, xMax = Math.max(pts[pts.length - 1].t, xMin + 1000);
    const x = (t) => padL + ((t - xMin) / (xMax - xMin)) * (w - padL - padR);
    const y = (p) => padT + (1 - Math.max(0, Math.min(1, p))) * (h - padT - padB);

    // grid + y axis (contract price $0..$1)
    ctx.strokeStyle = "#e5e7eb"; ctx.lineWidth = 1; ctx.fillStyle = "#6b7280"; ctx.font = "11px system-ui, sans-serif";
    [0, 0.25, 0.5, 0.75, 1].forEach((v) => {
      const yy = Math.round(y(v)) + 0.5;
      ctx.beginPath(); ctx.moveTo(padL, yy); ctx.lineTo(w - padR, yy); ctx.stroke();
      ctx.fillText(`$${v.toFixed(2)}`, 6, yy + 4);
    });

    // x axis ticks (time)
    const span = xMax - xMin;
    const tickFmt = (t) => {
      const d = new Date(t);
      const hh = String(d.getUTCHours()).padStart(2, "0"), mm = String(d.getUTCMinutes()).padStart(2, "0");
      return span < 6 * 3600 * 1000 ? `${hh}:${mm}Z` : `${d.getUTCMonth() + 1}/${d.getUTCDate()} ${hh}:${mm}`;
    };
    const ticks = 5;
    let lastLabel = -Infinity;
    for (let i = 0; i <= ticks; i++) {
      const t = xMin + (span * i) / ticks;
      const xx = x(t);
      ctx.strokeStyle = "#eef2f6";
      ctx.beginPath(); ctx.moveTo(xx, padT); ctx.lineTo(xx, h - padB); ctx.stroke();
      const lbl = tickFmt(t);
      if (xx - lastLabel > 56) { ctx.fillStyle = "#6b7280"; ctx.fillText(lbl, Math.min(xx, w - padR - 40), h - 12); lastLabel = xx; }
    }
    ctx.strokeStyle = "#9ca3af";
    ctx.beginPath(); ctx.moveTo(padL, h - padB); ctx.lineTo(w - padR, h - padB); ctx.stroke();

    const palette = ["#0f4c81", "#b45309", "#0d6e4f", "#7c3aed"];
    teams.forEach((team, i) => {
      ctx.strokeStyle = palette[i % palette.length];
      ctx.lineWidth = 2;
      ctx.beginPath();
      let started = false;
      pts.forEach((pt) => {
        const v = pt.p[team];
        if (v === null || v === undefined || !Number.isFinite(Number(v))) return;
        const px = x(pt.t), py = y(Number(v));
        if (!started) { ctx.moveTo(px, py); started = true; } else ctx.lineTo(px, py);
      });
      ctx.stroke();
      ctx.fillStyle = palette[i % palette.length];
      pts.forEach((pt) => {
        const v = pt.p[team];
        if (v === null || v === undefined || !Number.isFinite(Number(v))) return;
        ctx.beginPath(); ctx.arc(x(pt.t), y(Number(v)), 2.2, 0, Math.PI * 2); ctx.fill();
      });
      ctx.fillText(team, padL + 6 + i * 110, padT + 12);
    });

    // jump markers: |Δprice| >= $0.10 between consecutive observations
    (jumps || []).forEach((j) => {
      const t = Date.parse(j.to_ts);
      const idx = teams.indexOf(j.team);
      if (!Number.isFinite(t) || t < xMin || t > xMax || idx < 0) return;
      const px = x(t), py = y(Number(j.to));
      ctx.strokeStyle = "#dc2626"; ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.arc(px, py, 6, 0, Math.PI * 2); ctx.stroke();
    });
    return { drawn: pts.length, message: "" };
  }

  function renderEventSelect(refresh) {
    const sel = document.getElementById("ticker-select");
    if (!sel) return;
    const events = refresh.price_history || [];
    const current = liveState.eventTicker;
    sel.innerHTML = '<option value="">— choose a game —</option>' + events.map((e) => {
      const label = `${e.matchup || e.event_title || e.event_ticker} · ${e.points.length} obs${e.official_result ? " · settled " + (e.official_result.result || "") : ""}`;
      return `<option value="${esc(e.event_ticker)}">${esc(label)}</option>`;
    }).join("");
    if (current && events.some((e) => e.event_ticker === current)) sel.value = current;
    else if (events.length) { sel.value = events[0].event_ticker; liveState.eventTicker = events[0].event_ticker; }
  }

  function renderLiveChart() {
    const refresh = liveState.refresh;
    if (!refresh) return;
    const canvas = document.getElementById("price-chart");
    const event = (refresh.price_history || []).find((e) => e.event_ticker === liveState.eventTicker);
    const win = WINDOWS.find((x) => x.id === liveState.windowId) || WINDOWS[WINDOWS.length - 1];
    const jumps = (refresh.flow_events || []).filter((j) => !event || j.event_ticker === event.event_ticker);
    const res = drawPriceChart(canvas, event, win.sec, jumps);
    const note = document.getElementById("chart-note");
    if (note) {
      note.textContent = event
        ? `${event.matchup || event.event_title || event.event_ticker} — ${res.drawn ? res.drawn + " captured observation(s) plotted" : "no observations in this window"}; window: ${win.label}. X = retrieval time (UTC), Y = contract mid price (yes bid/ask mid) in $.`
        : "Select a game market to plot its captured price history.";
    }
  }

  function renderLiveTables() {
    const refresh = liveState.refresh;
    if (!refresh) return;
    const markets = refresh.markets || [];
    const mbody = document.getElementById("market-rows");
    if (mbody) {
      if (!markets.length) emptyRow(mbody, 7, "No open KXNBAGAME markets in the latest capture — see capture_status.json errors.");
      else mbody.innerHTML = markets.slice(0, 40).map((m) => `
        <tr>
          <td><strong class="mono">${esc(m.contract || "—")}</strong><span class="subtext">${esc(m.event_title || m.event_ticker)} · ${esc(m.market_ticker)}</span></td>
          <td><span class="badge badge-info">open</span><span class="subtext">closes ${esc((m.close_time || "").slice(0, 16).replace("T", " "))}Z</span></td>
          <td class="num mono">${cents(m.yes_bid)} / ${cents(m.yes_ask)}</td>
          <td class="num mono">${money(m.implied_yes_ask)}</td>
          <td class="num mono">${fmtVol(m.volume)}</td>
          <td class="num mono">${fmtVol(m.open_interest)}</td>
          <td>${src(m.source_url, "Kalshi DEMO API")}</td>
        </tr>`).join("");
    }
    const settled = refresh.settled || [];
    const sbody = document.getElementById("settled-rows");
    if (sbody) {
      if (!settled.length) emptyRow(sbody, 5, "No settled markets captured yet.");
      else sbody.innerHTML = settled.slice(0, 30).map((s) => `
        <tr>
          <td class="mono">${esc(s.market_ticker)}<span class="subtext">${esc(s.event_title || s.event_ticker)}</span></td>
          <td><span class="badge ${s.resolved === "yes" ? "badge-proj" : "badge-neutral"}">${esc(s.resolved || s.status || "—")}</span></td>
          <td class="num mono">${money(s.settlement_value_dollars)}</td>
          <td class="mono small">${esc((s.settlement_ts || "").slice(0, 19).replace("T", " "))}Z</td>
          <td>${src(s.source_url, "Kalshi DEMO API")}</td>
        </tr>`).join("");
    }
    // order-book liquidity for the selected event's contracts
    const bbody = document.getElementById("book-rows");
    if (bbody) {
      const event = (refresh.price_history || []).find((e) => e.event_ticker === liveState.eventTicker);
      const tickers = (event?.contracts || []).map((c) => c.market_ticker);
      const books = (liveState.books || []).filter((b) => tickers.includes(b.market_ticker) || markets.some((m) => m.market_ticker === b.market_ticker && (m.event_ticker === liveState.eventTicker)));
      if (!books.length) {
        emptyRow(bbody, 5, "No order-book snapshot stored for this event's contracts in the latest capture (ladders are captured for up to 40 open game contracts per run).");
      } else {
        const ladder = (levels) => (levels && levels.length ? levels.map(([px, q]) => `${cents(px)} · ${fmt(q, 0)}`).join("<br>") : "—");
        bbody.innerHTML = books.map((b) => `
          <tr>
            <td class="mono small">${esc(b.market_ticker)}</td>
            <td class="small">${ladder(b.yes_bids)}</td>
            <td class="small">${ladder(b.no_bids)}</td>
            <td class="num mono">${money(b.implied_yes_ask)}</td>
            <td class="num mono">${fmt(b.contracts_at_yes_touch, 0)}</td>
            <td>${src(b.source_url, "Order book")}</td>
          </tr>`).join("");
      }
    }
    // jumps >= $0.10
    const jlist = document.getElementById("jump-list");
    if (jlist) {
      const flow = refresh.flow_events || [];
      if (!flow.length) {
        jlist.innerHTML = `<li><em>No ≥ $0.10 move between consecutive captured snapshots yet (${(refresh.kpis?.price_observations ?? 0)} observations across ${(refresh.kpis?.kalshi_games_tracked ?? 0)} game events). Moves are only computed from real observations — nothing is interpolated.</em></li>`;
      } else {
        jlist.innerHTML = flow.slice(0, 50).map((j) => `
          <li>
            <strong>${esc(j.matchup || j.event_ticker)}</strong> · ${esc(j.team)}: ${cents(j.from)} → ${cents(j.to)}
            <span class="badge ${j.delta > 0 ? "badge-proj" : "badge-bet"}">${j.delta > 0 ? "+" : ""}${(Number(j.delta) * 100).toFixed(0)}¢</span>
            <span class="subtext">${esc((j.from_ts || "").slice(11, 19))}Z → ${esc((j.to_ts || "").slice(11, 19))}Z ·
              ${j.kalshi_url ? `<a href="${esc(j.kalshi_url)}" target="_blank" rel="noopener">Kalshi market page ↗</a> · ` : ""}
              <a href="https://pro.kalshi.com/canvas" target="_blank" rel="noopener">Pro Canvas ↗</a> · ${src(j.source_url, "API")}</span>
          </li>`).join("");
      }
    }
    // topics (series kept separate)
    const tbody = document.getElementById("topic-rows");
    if (tbody) {
      const topics = refresh.topics || {};
      const keys = Object.keys(topics);
      if (!keys.length) emptyRow(tbody, 5, "No open markets captured for the NBA series.");
      else tbody.innerHTML = keys.map((k) => {
        const t = topics[k];
        const sample = (t.markets || []).slice(0, 3).map((m) => `${esc(m.title || m.market_ticker)} — ${cents(m.last_price)}`).join("<br>");
        return `<tr>
          <td><strong>${esc(t.label || k)}</strong><span class="subtext mono">${esc(k)}</span></td>
          <td class="num mono">${t.count}</td>
          <td class="small">${sample || "—"}</td>
          <td class="small">${(t.markets || []).slice(0, 1).map((m) => m.kalshi_url ? `<a href="${esc(m.kalshi_url)}" target="_blank" rel="noopener">Kalshi ↗</a>` : "").join("") || "—"}</td>
          <td>${src((t.markets || [])[0]?.source_url, "Kalshi DEMO API")}</td>
        </tr>`;
      }).join("");
    }
  }

  function renderLiveHeader() {
    const refresh = liveState.refresh;
    if (!refresh) return;
    const el = document.getElementById("live-freshness");
    if (el) {
      const k = refresh.kpis || {};
      const gates = refresh.gates || {};
      const passed = Object.values(gates).filter((g) => g.pass).length;
      el.innerHTML = `Capture <strong>${esc(refresh.generated_at_utc)}</strong> (${esc(ageText(refresh.generated_at_utc))}) ·
        ${k.kalshi_markets_open ?? "—"} open markets · ${k.price_observations ?? "—"} observations · ${passed}/${Object.keys(gates).length} capture gates passed ·
        auto-refresh every 60 s (Actions rewrites the JSON every 10 min) · <a href="${esc(CAPTURE)}capture_status.json" target="_blank" rel="noopener">capture_status.json ↗</a>`;
    }
  }

  async function loadLive() {
    try {
      const [refresh, books] = await Promise.all([
        getJSON(CAPTURE + "site_refresh.json"),
        getJSON(CAPTURE + "kalshi_orderbooks.json").catch(() => ({ books: [] })),
      ]);
      liveState.refresh = refresh;
      liveState.books = books.books || [];
      renderLiveHeader();
      renderEventSelect(refresh);
      renderLiveChart();
      renderLiveTables();
    } catch (e) {
      const el = document.getElementById("live-freshness");
      if (el) el.innerHTML = `<span class="badge badge-warn">capture data unavailable</span> ${esc(String(e.message || e))}`;
      const mbody = document.getElementById("market-rows");
      if (mbody) emptyRow(mbody, 7, "Could not load data/live-capture/site_refresh.json — " + String(e.message || e));
    }
  }

  function initLive() {
    const wrap = document.getElementById("live-wrap");
    if (!wrap) return;
    const wc = document.getElementById("window-controls");
    if (wc) {
      wc.innerHTML = WINDOWS.map((w) => `<button data-window="${w.id}"${w.id === liveState.windowId ? ' class="active"' : ""}>${esc(w.label)}</button>`).join("");
      wc.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
        liveState.windowId = b.dataset.window;
        wc.querySelectorAll("button").forEach((x) => x.classList.toggle("active", x === b));
        renderLiveChart();
      }));
    }
    const sel = document.getElementById("ticker-select");
    if (sel) sel.addEventListener("change", () => { liveState.eventTicker = sel.value; renderLiveChart(); renderLiveTables(); });
    loadLive();
    setInterval(loadLive, REFRESH_MS);
  }

  // ------------------------------------------------------------------ Picks (gated)
  async function initPicks() {
    const gateList = document.getElementById("gate-list");
    const pickBody = document.getElementById("pick-rows");
    if (!gateList && !pickBody) return;
    try {
      const status = await getJSON("data/status.json");
      const gates = (status.gates && status.gates.gates) || [];
      if (gateList) {
        gateList.innerHTML = gates.map((g) => `<li>${g.pass ? '<span class="badge badge-proj">PASS</span>' : '<span class="badge badge-danger">BLOCKED</span>'} <strong>${esc(g.gate)}</strong> — ${esc(g.detail || "")}</li>`).join("")
          + `<li><span class="subtext">Snapshot built_at ${esc(status.built_at || "—")} · surface: ${esc(status.gates?.surface || "—")} · source data/status.json</span></li>`;
      }
    } catch (e) {
      if (gateList) gateList.innerHTML = `<li><em>Gate status unavailable: ${esc(String(e.message || e))}</em></li>`;
    }
    if (pickBody) emptyRow(pickBody, 6, "No picks are published: the bet surface stays locked until every validation gate passes on official data. Locked ≠ missing — this is the designed state.");
  }

  // ------------------------------------------------------------------ Portfolio
  async function initPortfolio() {
    const summary = document.getElementById("portfolio-summary");
    const body = document.getElementById("trade-rows");
    if (!summary && !body) return;
    try {
      const paper = await getJSON("data/paper.json");
      const trades = paper.trades || [];
      summary.innerHTML = `Seed balance <strong>${money(paper.starting_balance)}</strong> · ledger balance <strong>${money(paper.balance)}</strong> · open paper trades <strong>${trades.length}</strong>.
        <span class="subtext">${esc(paper.note || "")} (data/paper.json). Demo-account reads (balance/positions/fills) are served by the server-side relay <code>/api/demo?action=…</code> only when its key env var is set — keys never reach the browser.</span>`;
      if (body) {
        if (!trades.length) emptyRow(body, 6, "No paper trades yet — bet surface locked until gates pass (see Picks).");
        else body.innerHTML = trades.map((t) => `
          <tr>
            <td>${esc(t.strategy_id || "—")}</td>
            <td>${esc(t.category || t.type || "—")}</td>
            <td class="mono small">${esc(t.ticker || t.selection || "—")}</td>
            <td class="num mono">${fmt(t.price, 2)} · ${fmt(t.fee, 4)}</td>
            <td class="num mono">${esc(t.status || "—")} · ${fmt(t.pnl, 2)}</td>
            <td>${src(t.settlement_source || t.source_url, "Source")}</td>
          </tr>`).join("");
      }
    } catch (e) {
      if (summary) summary.innerHTML = `<em>Portfolio data unavailable: ${esc(String(e.message || e))}</em>`;
    }
  }

  // ------------------------------------------------------------------ Slate & results
  async function initSlate() {
    const body = document.getElementById("slate-rows");
    if (!body) return;
    const rows = [];
    try {
      const results = await getJSON("data/game_results.json");
      (results.games || []).filter((g) => g.verified_final).forEach((g) => rows.push({
        date: g.date, matchup: `${g.away} @ ${g.home}`, final: `${g.final_away}–${g.final_home}`,
        quarters: (g.quarters_away && g.quarters_home) ? `A ${g.quarters_away.join("/")} · H ${g.quarters_home.join("/")}` : "",
        source: g.source_url, kind: "Verified final (NBA official)",
      }));
    } catch (e) { /* fall through to ESPN rows */ }
    try {
      const refresh = await getJSON(CAPTURE + "site_refresh.json");
      (refresh.scoreboard || []).forEach((g) => {
        const q = (t) => (t.quarters || []).map((p) => p.score).filter((s) => s !== null && s !== undefined).join("/");
        const qs = (q(g.away) || q(g.home)) ? `A ${q(g.away) || "—"} · H ${q(g.home) || "—"}` : "";
        const finished = g.completed || g.status_state === "post";
        rows.push({
          date: g.date, matchup: `${g.away.abbr} @ ${g.home.abbr}`, 
          final: (g.away.score !== null && g.home.score !== null) ? `${g.away.score}–${g.home.score}` : "",
          quarters: finished ? qs : `${g.detail || g.status || ""} (not final)`,
          source: g.source_url, kind: finished ? "ESPN scoreboard (final)" : "ESPN scoreboard (scheduled/live)",
        });
      });
    } catch (e) { /* ignore */ }
    if (!rows.length) { emptyRow(body, 5, "No verified finals or scoreboard rows captured yet."); return; }
    rows.sort((a, b) => (b.date || "").localeCompare(a.date || ""));
    body.innerHTML = rows.slice(0, 120).map((r) => {
      const esc_ = esc;
      return `<tr>
        <td class="mono">${esc_(r.date)}</td>
        <td><strong>${esc_(r.matchup)}</strong><span class="subtext">${esc_(r.kind)}</span></td>
        <td class="num mono">${esc_(r.final || "—")}</td>
        <td class="small mono">${esc_(r.quarters || "—")}</td>
        <td>${src(r.source, "Source")}</td>
      </tr>`;
    }).join("");
  }

  document.addEventListener("DOMContentLoaded", () => {
    initLive();
    initPicks();
    initPortfolio();
    initSlate();
  });

  window.NBALabDash = { drawPriceChart, WINDOWS };
})();
