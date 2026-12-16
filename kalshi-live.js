/* NBA Decision Lab — browser-direct live Kalshi DEMO board (zero external deps).
 *
 * Reads the PUBLIC Kalshi demo API straight from the page every 5 s with
 * CORS-simple GETs (verified 2026-12-16: an Origin: https://<pages-host> GET on
 * /trade-api/v2/markets is answered with Access-Control-Allow-Origin for that
 * origin; OPTIONS is not answered, so no custom headers are ever sent).
 *
 * Verified demo V2 payload shapes (CI runner probes 2026-12-16):
 *   /markets?series_ticker=X&status=open -> {markets: [{ticker, event_ticker,
 *     title, yes_sub_title, status, result, yes_bid_dollars, yes_ask_dollars,
 *     yes_bid_size_fp, yes_ask_size_fp, last_price_dollars, volume_fp,
 *     open_interest_fp, open_time, close_time, occurrence_datetime,
 *     updated_time, rules_primary, ...}], cursor}
 *   /events?series_ticker=X&status=open -> {events: [{event_ticker, title,
 *     sub_title, series_ticker, last_updated_ts}]}
 *   /markets/{ticker}/orderbook -> {orderbook_fp: {yes_dollars: [[price, count]...],
 *     no_dollars: [...]}}  (ascending price; best bid is the LAST element)
 *   /series/{series}/markets/{ticker}/candlesticks?start_ts&end_ts&period_interval=1
 *     -> {candlesticks: [{end_period_ts, volume_fp, open_interest_fp,
 *        price: {close_dollars,...}, yes_bid: {close_dollars,...},
 *        yes_ask: {close_dollars,...}}], ticker}
 *   /markets?series_ticker=X&status=settled -> {markets: [...], cursor}
 *     (finalized rows carry result yes|no and settlement_value_dollars)
 *
 * Fail-closed: a failed direct read falls back to the committed scheduled
 * poller snapshot data/ticks.json and labels the page as a snapshot; values
 * that were not observed are rendered as "—", never interpolated.
 */
(function () {
  "use strict";

  const BASE = "https://external-api.demo.kalshi.co/trade-api/v2";
  const POLL_MS_DEFAULT = 5000;
  const POLL_MS_SLOW = 10000;
  const SETTLED_EVERY_MS = 60000;
  const CANDLES_EVERY_MS = 60000;
  const MAX_OBS_PER_TICKER = 720; // 1 h of 5 s change-only observations
  const JUMP = 0.10;

  const SERIES = [
    { ticker: "KXNBAGAME", label: "Game winner — KXNBAGAME" },
    { ticker: "KXNBATOTAL", label: "Game total — KXNBATOTAL" },
    { ticker: "KXNBASPREAD", label: "Game spread — KXNBASPREAD" },
    { ticker: "KXNBAPTS", label: "Player points — KXNBAPTS" },
    { ticker: "KXNBA2H", label: "2nd half winner — KXNBA2H" },
  ];
  const MONTHS = { JAN: 1, FEB: 2, MAR: 3, APR: 4, MAY: 5, JUN: 6, JUL: 7, AUG: 8, SEP: 9, OCT: 10, NOV: 11, DEC: 12 };

  /* ---------------------------------------------------------------- pure helpers */
  function num(v) {
    if (v === null || v === undefined || v === "") return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }

  // Mid price from one demo market row. A 0.00 bid / 1.00 ask pair is an
  // empty book on this exchange, not a price, so it yields null.
  function midFromMarket(m) {
    if (!m) return null;
    const bid = num(m.yes_bid_dollars), ask = num(m.yes_ask_dollars);
    if (bid !== null && ask !== null && bid < ask && ask < 1) return Math.round(((bid + ask) / 2) * 10000) / 10000;
    if (bid !== null && ask !== null && bid === ask && bid > 0 && bid < 1) return bid;
    return null;
  }

  // Mid from a candlestick bucket. Buckets before the first quote carry the
  // dummy yes_bid 0.00 / yes_ask 1.00 and therefore produce no point.
  function midFromCandle(c) {
    if (!c || !c.yes_bid || !c.yes_ask) return null;
    const bid = num(c.yes_bid.close_dollars), ask = num(c.yes_ask.close_dollars);
    if (bid !== null && ask !== null && bid < ask && ask < 1) return Math.round(((bid + ask) / 2) * 10000) / 10000;
    return null;
  }

  // Event ticker "<SERIES>-<YY><MON><DD><AWAY><HOME>" -> game join keys.
  function parseEventTicker(eventTicker) {
    const m = /^([A-Z0-9]+)-(\d{2})([A-Z]{3})(\d{2})([A-Z]{3})([A-Z]{3})$/.exec(String(eventTicker || "").toUpperCase());
    if (!m || !MONTHS[m[3]]) return null;
    const mm = String(MONTHS[m[3]]).padStart(2, "0");
    return {
      series: m[1],
      date: `20${m[2]}-${mm}-${m[4]}`,
      away: m[5],
      home: m[6],
    };
  }

  // orderbook_fp -> best-first ladder rows [{price, contracts}].
  function parseOrderbook(payload) {
    const fp = (payload && (payload.orderbook_fp || payload.orderbook)) || {};
    const ladder = (raw) => {
      const out = [];
      (raw || []).forEach((pair) => {
        if (Array.isArray(pair) && pair.length >= 2) {
          const p = num(pair[0]), c = num(pair[1]);
          if (p !== null && c !== null) out.push({ price: p, contracts: c });
        }
      });
      out.reverse(); // API lists ascending; best bid is the last element
      return out;
    };
    const yes = ladder(fp.yes_dollars), no = ladder(fp.no_dollars);
    const bestNo = no.length ? no[0].price : null;
    return {
      yes_bids: yes.slice(0, 10),
      no_bids: no.slice(0, 10),
      implied_yes_ask: bestNo === null ? null : Math.round((1 - bestNo) * 10000) / 10000,
    };
  }

  // |Δ mid| >= $0.10 between consecutive observations of one ticker.
  function jumpsFromObs(obs) {
    const out = [];
    for (let i = 1; i < (obs || []).length; i++) {
      const a = obs[i - 1], b = obs[i];
      if (a.mid == null || b.mid == null) continue;
      const d = b.mid - a.mid;
      if (Math.abs(d) >= JUMP - 1e-9) {
        out.push({ ticker: b.ticker || a.ticker, ts: b.ts, from: a.mid, to: b.mid, delta: Math.round(d * 10000) / 10000 });
      }
    }
    return out;
  }

  // Merge 1-minute candles and 5-second in-page observations into one path.
  function mergePath(candles, obs) {
    const pts = [];
    (candles || []).forEach((c) => {
      const mid = midFromCandle(c);
      if (mid !== null && c.end_period_ts) pts.push({ ts: Number(c.end_period_ts), mid, src: "candle" });
    });
    (obs || []).forEach((o) => {
      if (o.mid !== null && o.mid !== undefined) pts.push({ ts: Number(o.ts), mid: o.mid, src: "live", bid: o.bid, ask: o.ask, ticker: o.ticker });
    });
    pts.sort((a, b) => a.ts - b.ts);
    const out = [];
    for (const p of pts) {
      const prev = out[out.length - 1];
      if (prev && Math.abs(prev.ts - p.ts) <= 1) {
        if (p.src === "live") out[out.length - 1] = p; // prefer the finer live observation
        continue;
      }
      out.push(p);
    }
    return out;
  }

  function windowOf(points, winSec) {
    if (!points || !points.length) return [];
    const last = points[points.length - 1].ts;
    return points.filter((p) => p.ts >= last - winSec);
  }

  const pure = {
    num, midFromMarket, midFromCandle, parseEventTicker, parseOrderbook,
    jumpsFromObs, mergePath, windowOf, JUMP,
  };
  if (typeof window !== "undefined") window.KalshiLive = pure;
  if (typeof module !== "undefined" && module.exports) module.exports = pure;
  if (typeof document === "undefined") return; // pure-helper import (node tests)

  /* ---------------------------------------------------------------- DOM layer */
  const state = {
    topic: "KXNBAGAME",
    ticker: "",
    windowSec: 3600,
    mode: "direct",
    events: {},
    markets: {},        // ticker -> row (direct or snapshot)
    books: {},          // ticker -> {yes_bids, no_bids, implied_yes_ask}
    settled: [],
    liveObs: {},        // ticker -> [{ts, mid, bid, ask}] change-only
    candles: {},        // ticker -> [candle]
    candlesAt: 0,
    bookFor: "",
    bookAt: 0,
    settledAt: 0,
    eventsAt: 0,
    lastPoll: 0,
    inFlight: false,
    failCount: 0,
    slate: null,
    gameResults: null,
    chartPoints: [],
    hoverTs: null,
  };
  let pollTimer = null;

  const $ = (id) => document.getElementById(id);
  const esc = (v) => (window.NBALab && window.NBALab.esc ? window.NBALab.esc(v) : String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  const fmtPx = (v) => (v === null || v === undefined || !Number.isFinite(Number(v)) ? "—" : `$${Number(v).toFixed(2)}`);
  const fmtNum = (v, d = 0) => (v === null || v === undefined || !Number.isFinite(Number(v)) ? "—" : Number(v).toLocaleString(undefined, { maximumFractionDigits: d }));
  const fmtIso = (ms) => new Date(ms).toISOString().replace("T", " ").slice(0, 19) + "Z";
  const fmtHms = (sec) => new Date(sec * 1000).toISOString().slice(11, 19);
  const fmtMdHm = (sec) => new Date(sec * 1000).toISOString().slice(5, 16).replace("T", " ");

  function kalshiMarketUrl(eventTicker) {
    const et = String(eventTicker || "").toLowerCase();
    if (!et) return null;
    const series = et.split("-")[0];
    // Verified live: https://kalshi.com/markets/kxnbagame/x/kxnbagame-26dec16wasbos resolves to the canonical market page.
    return `https://kalshi.com/markets/${encodeURIComponent(series)}/x/${encodeURIComponent(et)}`;
  }
  function demoMarketUrl(ticker) { return `${BASE}/markets/${encodeURIComponent(ticker)}`; }
  function canvasUrl() { return "https://pro.kalshi.com/canvas"; }

  async function getJSON(url) {
    const r = await fetch(url, { cache: "no-store", mode: "cors", credentials: "omit" });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  }

  function gameFor(eventTicker) {
    const parsed = parseEventTicker(eventTicker);
    if (!parsed || !state.slate) return null;
    const key = `${parsed.date}|${parsed.away}|${parsed.home}`;
    return state.slate[key] || null;
  }
  function verifiedResult(gameId) {
    if (!state.gameResults || !gameId) return null;
    return state.gameResults[gameId] || null;
  }
  function nbaLink(eventTicker) {
    const g = gameFor(eventTicker);
    if (!g || !g.source_url) return "";
    const res = verifiedResult(g.game_id);
    const label = res && res.verified_final ? `NBA game (FINAL ${res.final_away}–${res.final_home})` : `NBA game (${g.status || "scheduled"})`;
    return ` · <a class="src-link" href="${esc(g.source_url)}" target="_blank" rel="noopener">${esc(label)} ↗</a>`;
  }
  function sourceCell(row) {
    const parts = [];
    const k = kalshiMarketUrl(row.event_ticker);
    if (k) parts.push(`<a class="src-link" href="${esc(k)}" target="_blank" rel="noopener">Kalshi ↗</a>`);
    parts.push(`<a class="src-link" href="${esc(demoMarketUrl(row.ticker))}" target="_blank" rel="noopener">Demo API ↗</a>`);
    return parts.join(" ") + nbaLink(row.event_ticker);
  }

  /* ---------------------------------------------------------------- rendering */
  function renderTopics() {
    const sel = $("kl-topic");
    if (!sel) return;
    sel.innerHTML = SERIES.map((s) => `<option value="${esc(s.ticker)}"${s.ticker === state.topic ? " selected" : ""}>${esc(s.label)}</option>`).join("");
  }

  function renderTickerSelect() {
    const sel = $("kl-ticker");
    if (!sel) return;
    const rows = Object.values(state.markets)
      .filter((r) => String(r.ticker || "").startsWith(state.topic + "-"))
      .sort((a, b) => (num(b.volume_fp ?? b.volume) || 0) - (num(a.volume_fp ?? a.volume) || 0));
    const current = state.ticker;
    const html = [`<option value="">Select a market… (${rows.length} open)</option>`]
      .concat(rows.map((r) => `<option value="${esc(r.ticker)}"${r.ticker === current ? " selected" : ""}>${esc(r.title || r.yes_sub_title || r.ticker)} — ${esc(r.ticker)}</option>`))
      .join("");
    if (sel.dataset.sig !== html) {
      sel.innerHTML = html;
      sel.dataset.sig = html;
    }
    if (!state.ticker && rows.length) {
      state.ticker = rows[0].ticker;
      sel.value = state.ticker;
      loadCandles(state.ticker);
      loadBook(state.ticker);
    }
  }

  function renderMarkets() {
    const tbody = $("kl-market-rows");
    if (!tbody) return;
    const rows = Object.values(state.markets).filter((r) => String(r.ticker || "").startsWith(state.topic + "-"));
    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="9"><em>${state.mode === "direct" ? "No open markets returned by the demo API for this topic yet." : "Snapshot has no open markets for this topic."}</em></td></tr>`;
      return;
    }
    const byEvent = {};
    rows.forEach((r) => { (byEvent[r.event_ticker || "?"] = byEvent[r.event_ticker || "?"] || []).push(r); });
    const eventKeys = Object.keys(byEvent).sort((a, b) => a.localeCompare(b));
    const html = [];
    eventKeys.forEach((et) => {
      const ev = state.events[et];
      const list = byEvent[et].sort((a, b) => (num(b.volume_fp ?? b.volume) || 0) - (num(a.volume_fp ?? a.volume) || 0));
      const title = ev && ev.title ? `${ev.title}` : et;
      const sub = ev && ev.sub_title ? ` · ${ev.sub_title}` : "";
      const evUrl = `${BASE}/events/${encodeURIComponent(et)}`;
      html.push(`<tr class="kl-event-row"><td colspan="9"><strong>${esc(title)}</strong>${esc(sub)} <span class="small">· <code>${esc(et)}</code> · <a class="src-link" href="${esc(evUrl)}" target="_blank" rel="noopener">event payload ↗</a>${nbaLink(et)}</span></td></tr>`);
      list.forEach((r) => {
        const bid = num(r.yes_bid_dollars ?? r.yes_bid);
        const ask = num(r.yes_ask_dollars ?? r.yes_ask);
        const mid = midFromMarket({ yes_bid_dollars: bid, yes_ask_dollars: ask });
        const bsz = num(r.yes_bid_size_fp ?? r.yes_bid_size);
        const asz = num(r.yes_ask_size_fp ?? r.yes_ask_size);
        const vol = num(r.volume_fp ?? r.volume);
        const oi = num(r.open_interest_fp ?? r.open_interest);
        const status = r.status || "—";
        html.push(
          `<tr><td><strong>${esc(r.title || r.yes_sub_title || r.ticker)}</strong><span class="subtext">${esc(r.ticker)}</span></td>` +
          `<td><span class="badge ${status === "active" ? "badge-info" : "badge-neutral"}">${esc(status)}</span></td>` +
          `<td class="num">${fmtPx(bid)}</td><td class="num">${fmtPx(ask)}</td><td class="num">${fmtPx(mid)}</td>` +
          `<td class="num">${fmtNum(bsz)} / ${fmtNum(asz)}</td><td class="num">${fmtNum(vol)}</td><td class="num">${fmtNum(oi)}</td>` +
          `<td>${sourceCell(r)}</td></tr>`
        );
      });
    });
    tbody.innerHTML = html.join("");
  }

  function renderBook() {
    const tbody = $("kl-book-rows");
    const badge = $("kl-book-badge");
    const note = $("kl-book-note");
    if (!tbody) return;
    const row = state.markets[state.ticker];
    const book = state.books[state.ticker];
    if (!state.ticker) { tbody.innerHTML = `<tr><td colspan="4">Select a market…</td></tr>`; if (badge) badge.textContent = "—"; return; }
    if (!book) {
      tbody.innerHTML = `<tr><td colspan="4"><em>Order-book ladder loads for the selected market (depth 10) from the demo API.</em></td></tr>`;
      if (badge) badge.textContent = "pending";
    } else {
      const y = book.yes_bids || [], n = book.no_bids || [];
      const rows = Math.max(y.length, n.length, 1);
      const html = [];
      for (let i = 0; i < rows; i++) {
        const a = y[i], b = n[i];
        html.push(`<tr><td class="num">${a ? fmtPx(a.price) : "—"}</td><td class="num">${a ? fmtNum(a.contracts, 2) : "—"}</td><td class="num">${b ? fmtPx(b.price) : "—"}</td><td class="num">${b ? fmtNum(b.contracts, 2) : "—"}</td></tr>`);
      }
      tbody.innerHTML = html.join("");
      if (badge) badge.textContent = `best yes bid ${fmtPx(y.length ? y[0].price : null)} · implied ask ${fmtPx(book.implied_yes_ask)}`;
      if (note) {
        note.textContent = `Contracts available at price = resting size at each level as returned by the demo API (orderbook_fp). Implied best yes ask = 1 − best no bid. ${row ? "Market row quotes: bid " + fmtPx(num(row.yes_bid_dollars ?? row.yes_bid)) + " / ask " + fmtPx(num(row.yes_ask_dollars ?? row.yes_ask)) + "." : ""}`;
      }
    }
  }

  function renderSettled() {
    const tbody = $("kl-settled-rows");
    const badge = $("kl-settled-badge");
    if (!tbody) return;
    const rows = state.settled
      .filter((r) => String(r.ticker || "").startsWith(state.topic + "-"))
      .sort((a, b) => String(b.close_time || "").localeCompare(String(a.close_time || "")))
      .slice(0, 40);
    if (badge) badge.textContent = `${rows.length} finalized in snapshot`;
    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="5"><em>No finalized ${esc(state.topic)} markets returned yet.</em></td></tr>`;
      return;
    }
    tbody.innerHTML = rows.map((r) => {
      const res = String(r.result || "").toLowerCase();
      const pill = res === "yes" ? `<span class="badge badge-proj">YES</span>` : res === "no" ? `<span class="badge badge-danger">NO</span>` : `<span class="badge badge-neutral">${esc(res || "—")}</span>`;
      const k = kalshiMarketUrl(r.event_ticker);
      const src = [
        k ? `<a class="src-link" href="${esc(k)}" target="_blank" rel="noopener">Kalshi ↗</a>` : "",
        `<a class="src-link" href="${esc(demoMarketUrl(r.ticker))}" target="_blank" rel="noopener">Demo API ↗</a>`,
      ].filter(Boolean).join(" ") + nbaLink(r.event_ticker);
      return `<tr><td><strong>${esc(r.yes_sub_title || r.sub_title || "")}</strong> <span class="subtext">${esc(r.ticker)}</span></td><td>${pill}</td>` +
        `<td class="num">${fmtPx(num(r.settlement_value_dollars))}</td><td>${esc(r.close_time || "—")}</td><td>${src}</td></tr>`;
    }).join("");
  }

  function currentJumps() {
    const map = new Map();
    const add = (j) => {
      const key = `${j.ticker}|${Math.floor(j.ts)}`;
      if (!map.has(key)) map.set(key, j);
    };
    // Selected market: jumps along the merged 1m-candle + 5s-poll path.
    if (state.ticker) {
      const path = mergePath(state.candles[state.ticker], state.liveObs[state.ticker] || []);
      jumpsFromObs(path.map((p) => ({ ticker: state.ticker, ts: p.ts, mid: p.mid }))).forEach((j) => add({ ...j, basis: "1m candles + 5 s polls" }));
    }
    // Every other observed ticker in the session: 5 s polls only.
    Object.keys(state.liveObs).forEach((t) => {
      if (t === state.ticker) return;
      jumpsFromObs((state.liveObs[t] || []).map((o) => ({ ticker: t, ts: o.ts, mid: o.mid }))).forEach((j) => add({ ...j, basis: "5 s polls" }));
    });
    return Array.from(map.values()).sort((a, b) => b.ts - a.ts);
  }

  function renderJumps() {
    const ul = $("kl-jumps");
    if (!ul) return;
    const jumps = currentJumps().slice(0, 40);
    if (!jumps.length) {
      ul.innerHTML = `<li class="small">No move ≥ $0.10 observed yet in this browser session for <code>${esc(state.topic)}</code>. Moves are flagged only between consecutive real observations; nothing is inferred.</li>`;
      return;
    }
    ul.innerHTML = jumps.map((j) => {
      const dir = j.delta > 0 ? "pos" : "neg";
      const arrow = j.delta > 0 ? "▲ up" : "▼ down";
      const ev = (state.markets[j.ticker] || {}).event_ticker || (j.ticker || "").split("-").slice(0, 2).join("-");
      const k = kalshiMarketUrl(ev);
      const links = [
        k ? `<a class="src-link" href="${esc(k)}" target="_blank" rel="noopener">Kalshi ↗</a>` : "",
        `<a class="src-link" href="${esc(demoMarketUrl(j.ticker))}" target="_blank" rel="noopener">Demo API ↗</a>`,
        `<a class="src-link" href="${esc(canvasUrl())}" target="_blank" rel="noopener">Pro Canvas ↗</a>`,
      ].filter(Boolean).join(" ") + nbaLink(ev);
      return `<li><span class="${dir}">${esc(arrow)} ${(j.delta >= 0 ? "+" : "")}$${Math.abs(j.delta).toFixed(2)}</span> ` +
        `<code>${esc(j.ticker)}</code> mid ${fmtPx(j.from)} → ${fmtPx(j.to)} · ${esc(fmtIso(j.ts * 1000))} ` +
        `<span class="subtext">basis: ${esc(j.basis || "path")} · context only, causation NOT claimed</span> ${links}</li>`;
    }).join("");
  }

  /* ---------------------------------------------------------------- chart */
  function drawChart() {
    const c = $("kl-chart");
    if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    const w = Math.max(320, c.clientWidth || 900), h = 300;
    c.width = Math.round(w * dpr); c.height = Math.round(h * dpr);
    const ctx = c.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const pad = { l: 52, r: 16, t: 18, b: 30 };

    const all = state.ticker ? mergePath(state.candles[state.ticker], state.liveObs[state.ticker] || []) : [];
    const pts = windowOf(all, state.windowSec);
    state.chartPoints = pts;
    const note = $("kl-chart-note");
    const badge = $("kl-chart-badge");
    const title = $("kl-chart-title");
    const row = state.markets[state.ticker];

    if (title) {
      title.innerHTML = `Price chart <span class="badge badge-neutral" id="kl-chart-badge">${esc(state.ticker || "no market selected")}</span>`;
    }
    if (!pts.length) {
      ctx.fillStyle = "#6b7280"; ctx.font = "13px -apple-system,Segoe UI,Roboto,sans-serif";
      const msg = !state.ticker ? "Select a market to plot its contract price."
        : "No observed price points in this window — widen the window, or the market's book is empty (0.00 bid / 1.00 ask has no mid).";
      ctx.fillText(msg, pad.l, 48);
      if (badge) badge.textContent = state.ticker || "—";
      if (note) note.textContent = state.ticker ? `No points in the last ${state.windowSec}s. Observed points are never interpolated.` : "";
      return;
    }
    const xs = pts.map((p) => p.ts), ys = pts.map((p) => p.mid);
    let minX = Math.min(...xs), maxX = Math.max(...xs);
    if (maxX === minX) { maxX = minX + 60; }
    let minY = Math.min(...ys), maxY = Math.max(...ys);
    const padY = Math.max(0.02, (maxY - minY) * 0.18);
    minY = Math.max(0, minY - padY); maxY = Math.min(1, maxY + padY);
    if (maxY - minY < 0.04) { const m = (maxY + minY) / 2; minY = Math.max(0, m - 0.02); maxY = Math.min(1, m + 0.02); }
    const X = (t) => pad.l + ((t - minX) / (maxX - minX)) * (w - pad.l - pad.r);
    const Y = (v) => h - pad.b - ((v - minY) / (maxY - minY)) * (h - pad.t - pad.b);
    state._X = X; state._Y = Y; state._minX = minX; state._maxX = maxX;

    ctx.font = "10px ui-monospace,Menlo,monospace";
    for (let i = 0; i <= 4; i++) {
      const v = minY + ((maxY - minY) * i) / 4;
      const y = Y(v);
      ctx.strokeStyle = "#e5e7eb"; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
      ctx.fillStyle = "#6b7280"; ctx.textAlign = "right";
      ctx.fillText(`$${v.toFixed(2)}`, pad.l - 6, y + 3);
    }
    const span = maxX - minX;
    ctx.textAlign = "center";
    for (let i = 0; i <= 5; i++) {
      const t = minX + (span * i) / 5;
      ctx.fillStyle = "#6b7280";
      ctx.fillText(span <= 1800 ? fmtHms(t) : span <= 172800 ? fmtMdHm(t) : fmtMdHm(t), X(t), h - 10);
      ctx.strokeStyle = "#f1f5f9";
      ctx.beginPath(); ctx.moveTo(X(t), pad.t); ctx.lineTo(X(t), h - pad.b); ctx.stroke();
    }

    // price path
    ctx.strokeStyle = "#0f4c81"; ctx.lineWidth = 1.8; ctx.beginPath();
    pts.forEach((p, i) => { const x = X(p.ts), y = Y(p.mid); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
    ctx.stroke();
    // points (live observations only drawn as dots when few enough)
    pts.forEach((p) => {
      if (p.src !== "live" || pts.length > 320) return;
      ctx.fillStyle = "#0f4c81"; ctx.beginPath(); ctx.arc(X(p.ts), Y(p.mid), 1.8, 0, Math.PI * 2); ctx.fill();
    });
    // jump markers on the merged path
    const pathJumps = jumpsFromObs(pts.map((p) => ({ ts: p.ts, mid: p.mid })));
    pathJumps.forEach((j) => {
      const px = X(j.ts), py = Y(j.to);
      ctx.fillStyle = j.delta > 0 ? "#dc2626" : "#1d4ed8";
      if (j.delta > 0) { ctx.beginPath(); ctx.moveTo(px, py - 12); ctx.lineTo(px - 5, py - 4); ctx.lineTo(px + 5, py - 4); ctx.closePath(); ctx.fill(); }
      else { ctx.beginPath(); ctx.moveTo(px, py + 12); ctx.lineTo(px - 5, py + 4); ctx.lineTo(px + 5, py + 4); ctx.closePath(); ctx.fill(); }
    });
    // last point + label
    const last = pts[pts.length - 1];
    ctx.fillStyle = "#0f4c81"; ctx.beginPath(); ctx.arc(X(last.ts), Y(last.mid), 3.2, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = "#111827"; ctx.textAlign = "right"; ctx.font = "11px ui-monospace,Menlo,monospace";
    ctx.fillText(`mid ${fmtPx(last.mid)}`, w - pad.r, (Y(last.mid) - 8 < 12) ? Y(last.mid) + 16 : Y(last.mid) - 8);

    // hover crosshair
    if (state.hoverTs !== null) {
      ctx.strokeStyle = "#94a3b8"; ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.moveTo(X(state.hoverTs), pad.t); ctx.lineTo(X(state.hoverTs), h - pad.b); ctx.stroke();
      ctx.setLineDash([]);
    }

    if (badge) badge.textContent = state.ticker;
    if (note) {
      const nC = (state.candles[state.ticker] || []).length;
      const nL = (state.liveObs[state.ticker] || []).length;
      note.textContent = `${pts.length} observed point(s) in the last ${state.windowSec}s (candles loaded: ${nC} × 1-min buckets; in-page 5 s polls: ${nL}). ` +
        (row ? `Latest quote: yes bid ${fmtPx(num(row.yes_bid_dollars ?? row.yes_bid))} / ask ${fmtPx(num(row.yes_ask_dollars ?? row.yes_ask))}, ` +
          `volume ${fmtNum(num(row.volume_fp ?? row.volume))}, OI ${fmtNum(num(row.open_interest_fp ?? row.open_interest))}, updated ${esc(row.updated_time || "—")}.` : "");
    }
  }

  function wireChartHover() {
    const c = $("kl-chart"), tip = $("kl-tooltip");
    if (!c || !tip) return;
    c.addEventListener("mousemove", (e) => {
      const pts = state.chartPoints || [];
      if (!pts.length || !state._X) return;
      const rect = c.getBoundingClientRect();
      const x = e.clientX - rect.left;
      const t = state._minX + ((x - 52) / Math.max(1, rect.width - 68)) * (state._maxX - state._minX);
      let best = null;
      for (const p of pts) { const d = Math.abs(p.ts - t); if (!best || d < best.d) best = { d, p }; }
      if (!best) return;
      state.hoverTs = best.p.ts;
      tip.classList.remove("hide");
      tip.style.left = `${Math.min(rect.width - 190, Math.max(8, x + 12))}px`;
      tip.innerHTML = `<strong>${esc(fmtIso(best.p.ts * 1000))}</strong><br>mid ${fmtPx(best.p.mid)}` +
        (best.p.bid != null ? ` · bid ${fmtPx(best.p.bid)} / ask ${fmtPx(best.p.ask)}` : "") +
        `<br><span class="small">${esc(best.p.src === "live" ? "5 s poll" : "1-min candle close")}</span>`;
      drawChart();
    });
    c.addEventListener("mouseleave", () => { state.hoverTs = null; tip.classList.add("hide"); drawChart(); });
  }

  /* ---------------------------------------------------------------- data flow */
  function recordObservations(rows, atSec) {
    rows.forEach((r) => {
      const mid = midFromMarket(r);
      if (mid === null || !r.ticker) return;
      const arr = state.liveObs[r.ticker] = state.liveObs[r.ticker] || [];
      const prev = arr[arr.length - 1];
      if (prev && Math.abs(prev.mid - mid) < 1e-9) return; // change-only
      arr.push({ ts: atSec, mid, bid: num(r.yes_bid_dollars ?? r.yes_bid), ask: num(r.yes_ask_dollars ?? r.yes_ask), ticker: r.ticker });
      if (arr.length > MAX_OBS_PER_TICKER) arr.splice(0, arr.length - MAX_OBS_PER_TICKER);
    });
  }

  function setStatus(text, kind) {
    const el = $("kl-status");
    if (!el) return;
    el.textContent = text;
    el.className = "badge " + (kind || "badge-neutral");
  }

  async function loadSlate() {
    try {
      const [slate, results] = await Promise.all([
        fetch("data/schedule_rolling_slate.json", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).catch(() => null),
        fetch("data/game_results.json", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).catch(() => null),
      ]);
      const map = {};
      ((slate && slate.games) || []).forEach((g) => { map[`${g.date}|${g.away}|${g.home}`] = g; });
      state.slate = map;
      const res = {};
      ((results && results.games) || []).forEach((g) => { res[g.game_id] = g; });
      state.gameResults = res;
    } catch (e) { /* join is optional; links simply omit the NBA page */ }
  }

  async function pollDirect() {
    const topic = state.topic;
    const nowSec = Math.floor(Date.now() / 1000);
    const [mktRes, evRes] = await Promise.all([
      getJSON(`${BASE}/markets?series_ticker=${encodeURIComponent(topic)}&status=open&limit=200`),
      (nowSec - state.eventsAt > SETTLED_EVERY_MS)
        ? getJSON(`${BASE}/events?series_ticker=${encodeURIComponent(topic)}&status=open&limit=200`)
        : Promise.resolve(null),
    ]);
    if (evRes && Array.isArray(evRes.events)) {
      evRes.events.forEach((e) => { state.events[e.event_ticker] = e; });
      state.eventsAt = nowSec;
    }
    const list = (mktRes && mktRes.markets) || [];
    // drop stale rows of this topic that are no longer open, then set fresh
    Object.keys(state.markets).forEach((t) => { if (t.startsWith(topic + "-") && !list.some((m) => m.ticker === t)) delete state.markets[t]; });
    list.forEach((m) => { state.markets[m.ticker] = m; });
    recordObservations(list, nowSec);
    state.lastPoll = Date.now();
    state.mode = "direct";
    state.failCount = 0;
    $("kl-fallback-banner")?.classList.add("hide");

    if (nowSec - state.settledAt > SETTLED_EVERY_MS) loadSettled();
    if (state.ticker) loadBook(state.ticker);
  }

  async function loadSettled() {
    const topic = state.topic;
    try {
      const d = await getJSON(`${BASE}/markets?series_ticker=${encodeURIComponent(topic)}&status=settled&limit=200`);
      const rows = (d && d.markets) || [];
      // merge with rows of other topics already held
      const keep = state.settled.filter((r) => !String(r.ticker || "").startsWith(topic + "-"));
      state.settled = keep.concat(rows);
      state.settledAt = Math.floor(Date.now() / 1000);
      renderSettled();
    } catch (e) { /* keep previous settled rows */ }
  }

  async function loadBook(ticker) {
    if (!ticker) return;
    if (state.bookFor === ticker && Date.now() - state.bookAt < 4000) return;
    try {
      const d = await getJSON(`${BASE}/markets/${encodeURIComponent(ticker)}/orderbook?depth=10`);
      state.books[ticker] = parseOrderbook(d);
      state.bookFor = ticker;
      state.bookAt = Date.now();
      renderBook();
    } catch (e) { /* keep previous ladder */ }
  }

  async function loadCandles(ticker) {
    if (!ticker) return;
    const series = SERIES.some((s) => ticker.startsWith(s.ticker + "-")) ? ticker.split("-")[0] : state.topic;
    const nowSec = Math.floor(Date.now() / 1000);
    try {
      const d = await getJSON(`${BASE}/series/${encodeURIComponent(series)}/markets/${encodeURIComponent(ticker)}/candlesticks?start_ts=${nowSec - 86400}&end_ts=${nowSec}&period_interval=1`);
      state.candles[ticker] = (d && d.candlesticks) || [];
      if (state.ticker === ticker) state.candlesAt = Date.now();
      drawChart();
    } catch (e) { /* chart still shows live observations */ }
  }

  async function loadFallbackSnapshot() {
    try {
      const r = await fetch("data/ticks.json", { cache: "no-store" });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const snap = await r.json();
      const latest = snap.latest || {};
      Object.keys(latest).forEach((t) => { state.markets[t] = latest[t]; });
      state.books = Object.assign({}, snap.books || {}, state.books);
      const res = snap.resolutions || {};
      state.settled = Object.values(res);
      const ticks = snap.ticks || [];
      state.liveObs = {};
      ticks.forEach((t) => {
        if (t.mid === null || t.mid === undefined || !t.ticker) return;
        const arr = state.liveObs[t.ticker] = state.liveObs[t.ticker] || [];
        arr.push({ ts: t.ts, mid: t.mid, bid: t.bid, ask: t.ask, ticker: t.ticker });
      });
      // snapshot jumps (poller-detected) become part of the list via obs; nothing extra invented
      state.mode = "fallback";
      const banner = $("kl-fallback-banner");
      if (banner) {
        banner.classList.remove("hide");
        banner.innerHTML = `<strong>Snapshot mode.</strong> The demo API could not be reached directly from this browser, so the board is showing the committed scheduled-poller snapshot <code>data/ticks.json</code> (updated ${esc(snap.updated_at || "unknown")}; series ${esc((snap.series || []).join(", ") || "—")}; ticks stored ${ticks.length}). It retries the direct API automatically.`;
      }
      setStatus(`snapshot ${snap.updated_at ? snap.updated_at.slice(11, 19) + "Z" : ""}`, "badge-warn");
      renderTickerSelect(); renderMarkets(); renderBook(); renderSettled(); renderJumps(); drawChart();
    } catch (e) {
      setStatus("offline — no data", "badge-danger");
    }
  }

  async function cycle() {
    if (state.inFlight) return;
    if (document.hidden) { schedule(); return; }
    state.inFlight = true;
    try {
      await pollDirect();
      const at = new Date(state.lastPoll).toISOString().slice(11, 19);
      setStatus(`live · demo API · polled ${at}Z`, "badge-proj");
      renderTickerSelect(); renderMarkets(); renderBook(); renderSettled(); renderJumps(); drawChart();
      if (state.ticker) loadBook(state.ticker);
      if (state.ticker && Date.now() - state.candlesAt > CANDLES_EVERY_MS) loadCandles(state.ticker);
    } catch (err) {
      state.failCount += 1;
      if (state.failCount >= 2) {
        await loadFallbackSnapshot();
      } else {
        setStatus("retrying direct API…", "badge-warn");
      }
    } finally {
      state.inFlight = false;
      schedule();
    }
  }

  function schedule() {
    clearTimeout(pollTimer);
    const ms = state.topic === "KXNBAGAME" ? POLL_MS_DEFAULT : POLL_MS_SLOW;
    pollTimer = setTimeout(cycle, state.mode === "fallback" ? Math.max(ms, 15000) : ms);
  }

  function init() {
    renderTopics();
    const topicSel = $("kl-topic");
    if (topicSel) topicSel.addEventListener("change", () => {
      state.topic = topicSel.value;
      state.ticker = "";
      state.settledAt = 0; state.eventsAt = 0;
      state.liveObs = {};
      renderTickerSelect(); renderMarkets(); renderBook(); drawChart(); renderJumps();
      loadFallbackOrDirectSettled();
    });
    const tickerSel = $("kl-ticker");
    if (tickerSel) tickerSel.addEventListener("change", () => {
      state.ticker = tickerSel.value;
      state.hoverTs = null;
      loadBook(state.ticker);
      loadCandles(state.ticker);
      renderBook(); renderJumps(); drawChart();
    });
    document.querySelectorAll("#kl-windows button").forEach((b) => {
      b.addEventListener("click", () => {
        document.querySelectorAll("#kl-windows button").forEach((x) => x.classList.toggle("active", x === b));
        state.windowSec = Number(b.dataset.w) || 3600;
        drawChart();
      });
    });
    window.addEventListener("resize", drawChart);
    wireChartHover();
    loadSlate();
    cycle();
  }
  function loadFallbackOrDirectSettled() {
    if (state.mode === "direct") loadSettled();
    else loadFallbackSnapshot();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
