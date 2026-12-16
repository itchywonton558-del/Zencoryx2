/* Demo Execution & Performance renderer.
 *
 * Data: ../data/demo/dashboard.json + ledger.jsonl committed by the
 * demo-trading workflow. Live strip: the public Kalshi demo API, fetched
 * browser-side (CORS verified for this origin class on 2026-12-16 by the
 * kalshi-live surface; simple GETs are answered with
 * Access-Control-Allow-Origin).
 *
 * The ledger verifier re-implements src/shadow_trader._canonical exactly
 * (same scheme the leaderboard browser verifier uses) so hashes computed in
 * your browser match the Python-computed entry_hash byte for byte.
 */
(function () {
  "use strict";

  const BASE = "https://external-api.demo.kalshi.co/trade-api/v2";
  const BUNDLE_URL = "../data/demo/dashboard.json";
  const LEDGER_URL = "../data/demo/ledger.jsonl";
  const LIVE_MS = 15000;
  const BUNDLE_MS = 60000;

  const $ = (id) => document.getElementById(id);

  /* ------------------------------------------------------------ formatting */
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[c]));
  }
  function money(v, dp) {
    if (v === null || v === undefined || v === "") return "—";
    const n = Number(v);
    if (!Number.isFinite(n)) return "—";
    const sign = n < 0 ? "-" : "";
    return sign + "$" + Math.abs(n).toFixed(dp === undefined ? 2 : dp);
  }
  function cents(v) {
    if (v === null || v === undefined) return "—";
    const n = Number(v);
    if (!Number.isFinite(n)) return "—";
    return (n < 0 ? "-" : "") + "$" + (Math.abs(n) / 100).toFixed(2);
  }
  function px(v) {
    if (v === null || v === undefined || v === "") return "—";
    const n = Number(v);
    if (!Number.isFinite(n)) return "—";
    return (n * 100).toFixed(1) + "¢";
  }
  function cls(n, suffix) {
    if (n === null || n === undefined || !Number.isFinite(Number(n))) return "";
    return Number(n) > 0 ? "pos" + (suffix || "") : Number(n) < 0 ? "neg" + (suffix || "") : "";
  }
  function shortHash(h) {
    return h ? String(h).slice(0, 12) : "—";
  }
  function statusBadge(status) {
    const s = String(status || "?");
    let b = "badge-neutral";
    if (s === "settled") b = "badge-proj";
    else if (s === "settled_with_crosscheck_flag") b = "badge-warn";
    else if (s === "order_placed" || s === "pending_settlement") b = "badge-info";
    else if (s === "order_failed" || s === "order_cancelled") b = "badge-danger";
    return `<span class="badge ${b}">${esc(s)}</span>`;
  }
  function marketLinks(ticker) {
    if (!ticker) return "—";
    const m = String(ticker).match(/^(KXNBAGAME-\d{2}[A-Z]{3}\d{2}[A-Z]{3}[A-Z]{3})-([A-Z]{3})$/);
    const api = `${BASE}/markets/${encodeURIComponent(ticker)}`;
    let page = "";
    if (m) {
      page = ` · <a href="https://kalshi.com/markets/${encodeURIComponent(m[1].slice(0, 8))}/x/${encodeURIComponent(m[1])}" target="_blank" rel="noopener">market page ↗</a>`;
    }
    return `<span class="mono">${esc(ticker)}</span> · <a href="${api}" target="_blank" rel="noopener">API ↗</a>${page}`;
  }

  /* ------------------------------------------------------------- canonical */
  // Byte-identical port of src/shadow_trader._canonical.
  function canonical(x) {
    if (x === null || x === undefined) return "null";
    if (typeof x === "boolean") return x ? "true" : "false";
    if (typeof x === "number") return String(x);
    if (typeof x === "string") return JSON.stringify(x);
    if (Array.isArray(x)) return "[" + x.map(canonical).join(",") + "]";
    if (typeof x === "object") {
      return "{" + Object.keys(x).sort()
        .map((k) => JSON.stringify(k) + ":" + canonical(x[k])).join(",") + "}";
    }
    return JSON.stringify(x);
  }
  async function sha256Hex(text) {
    const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
    return Array.from(new Uint8Array(buf)).map((b) => b.toString(16).padStart(2, "0")).join("");
  }

  /* ---------------------------------------------------------------- cards */
  function renderCards(d) {
    const p = d.performance || {};
    const o = p.overall || {};
    const auth = d.auth || {};
    const eqSeries = ((d.equity || {}).series) || [];
    const lastEq = eqSeries.length ? eqSeries[eqSeries.length - 1] : null;
    const winRate = o.n ? Math.round((o.wins / o.n) * 100) + "%" : "—";
    const chainOk = p.ledger && p.ledger.chain_ok;
    const cards = [
      { k: "Demo balance", v: money(auth.balance), s: auth.auth_ok ? "GET /portfolio/balance" : "auth unavailable (D-01)", tone: "" },
      { k: "Portfolio value", v: money(auth.portfolio_value), s: "open positions, exchange-marked", tone: "" },
      { k: "Equity total", v: lastEq ? money(lastEq.equity_total) : money((auth.balance || 0) + (auth.portfolio_value || 0)), s: lastEq ? `point ${esc((lastEq.ts || "").slice(11, 19))} UTC` : "no points yet", tone: "" },
      { k: "Realized PnL (net of fees)", v: cents(o.net_cents), s: `${o.n || 0} settled pick${o.n === 1 ? "" : ""}`, tone: cls(o.net_cents) },
      { k: "Open exposure", v: cents(lastEq ? lastEq.open_exposure_cents : 0), s: `${p.open_picks || 0} open pick${p.open_picks === 1 ? "" : "s"}`, tone: "" },
      { k: "Win rate", v: winRate, s: `${o.wins || 0}W / ${o.losses || 0}L`, tone: "" },
      { k: "ROI on stake", v: o.roi === null || o.roi === undefined ? "—" : (o.roi * 100).toFixed(2) + "%", s: "net ÷ settled stake", tone: cls(o.roi) },
      { k: "z vs break-even", v: o.z === null || o.z === undefined ? "—" : o.z, s: "needs n≥10, |z|≥2", tone: cls(o.z) },
      { k: "Ledger chain", v: chainOk ? "VERIFIED" : (p.ledger && p.ledger.entries ? "FAILED" : "empty"), s: `${(p.ledger && p.ledger.entries) || 0} entries`, tone: chainOk ? "pos" : ((p.ledger && p.ledger.entries) ? "neg" : "") },
      { k: "Order route", v: (p.route && p.route.route) || "unproven", s: (p.route && p.route.route) ? "self-test proven" : "self-test pending (D-04)", tone: "" },
      { k: "Auth", v: auth.auth_ok ? "signed OK" : "not signed", s: auth.retrieved_at ? String(auth.retrieved_at).slice(0, 19) + "Z" : "—", tone: auth.auth_ok ? "pos" : "neg" },
      { k: "Last cycle", v: p.last_run && p.last_run.at ? String(p.last_run.at).slice(11, 19) + "Z" : "—", s: p.last_run && p.last_run.markets_ok !== undefined ? `${p.last_run.markets_ok} markets ok` : "—", tone: "" },
    ];
    $("cards").innerHTML = cards.map((c) =>
      `<div class="card ${c.tone || ""}"><div class="k">${c.k}</div><div class="v">${c.v}</div><div class="s">${c.s}</div></div>`
    ).join("");
    const ab = $("auth-badge");
    ab.textContent = auth.auth_ok ? "demo auth: OK" : "demo auth: unavailable";
    ab.className = "badge " + (auth.auth_ok ? "badge-proj" : "badge-danger");
    const gen = (d.generated_at || "").replace("T", " ").replace("Z", "Z");
    $("gen-badge").textContent = "bundle " + gen;
    $("foot-gen").textContent = gen;
  }

  /* --------------------------------------------------------------- equity */
  let equityWindow = 0;
  function renderEquity(d) {
    const series = ((d.equity || {}).series) || [];
    const tbody = $("equity-table").querySelector("tbody");
    if (!series.length) {
      tbody.innerHTML = `<tr><td colspan="7" class="muted">No equity points yet.</td></tr>`;
      $("equity-chart").textContent = "No equity points yet — the chain appends one per settlement run.";
      return;
    }
    tbody.innerHTML = series.slice().reverse().map((pt) => `<tr>
      <td class="mono">${esc(pt.ts)}</td>
      <td class="num">${money(pt.balance)}</td>
      <td class="num">${money(pt.portfolio_value)}</td>
      <td class="num">${money(pt.equity_total)}</td>
      <td class="num ${cls(pt.realized_pnl_cents)}">${cents(pt.realized_pnl_cents)}</td>
      <td class="num">${cents(pt.open_exposure_cents)}</td>
      <td class="num">${pt.open_picks || 0} / ${pt.settled_picks || 0}</td>
    </tr>`).join("");

    const pts = equityWindow > 0 ? series.slice(-equityWindow) : series;
    const box = $("equity-chart");
    if (pts.length < 2) {
      box.textContent = `Only ${pts.length} equity point(s) — chart needs at least 2 (points are appended per settlement run).`;
      return;
    }
    const W = 900, H = 200, PAD = 38;
    const vals = pts.map((p) => Number(p.equity_total)).filter(Number.isFinite);
    let lo = Math.min(...vals), hi = Math.max(...vals);
    if (hi === lo) { hi += 1; lo -= 1; }
    const x = (i) => PAD + (i * (W - 2 * PAD)) / (pts.length - 1);
    const y = (v) => H - PAD - ((v - lo) * (H - 2 * PAD)) / (hi - lo);
    const path = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(Number(p.equity_total)).toFixed(1)}`).join(" ");
    const grid = [lo, (lo + hi) / 2, hi].map((v) =>
      `<line x1="${PAD}" y1="${y(v).toFixed(1)}" x2="${W - PAD}" y2="${y(v).toFixed(1)}" stroke="#d8dee6" stroke-dasharray="3 3"/>
       <text x="4" y="${(y(v) + 4).toFixed(1)}" font-size="11" fill="#6b7280">$${v.toFixed(0)}</text>`).join("");
    const xlabels = [0, pts.length - 1].map((i) =>
      `<text x="${x(i).toFixed(1)}" y="${H - 10}" font-size="11" fill="#6b7280" text-anchor="${i === 0 ? "start" : "end"}">${esc(String(pts[i].ts).slice(5, 16))}</text>`).join("");
    box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="200" role="img" aria-label="Equity over time">
      ${grid}<path d="${path}" fill="none" stroke="#0f4c81" stroke-width="2.5"/>
      ${pts.map((p, i) => `<circle cx="${x(i).toFixed(1)}" cy="${y(Number(p.equity_total)).toFixed(1)}" r="3.5" fill="#0f4c81"><title>${esc(p.ts)} → $${Number(p.equity_total).toFixed(2)}</title></circle>`).join("")}
      ${xlabels}</svg>`;
  }

  /* ------------------------------------------------------------ strategies */
  function renderStrategies(d) {
    const p = d.performance || {};
    $("family-note").textContent = p.multiple_testing_note || "";
    $("z-def").textContent = p.z_definition || "";
    const rows = Object.entries(p.by_strategy || {});
    const tbody = $("strategy-table").querySelector("tbody");
    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="10" class="muted">No settled picks yet — gates report n=0 until the first settlement lands.</td></tr>`;
      return;
    }
    const PREREG = {
      SK1_JUMP_FADE: "../src/shadow_trader.py",
      SK2_DEPTH_IMBALANCE: "../src/shadow_trader.py",
      SK3_MODEL_VALUE: "../src/shadow_trader.py",
      SK4_LONGSHOT_EXTREME: "../src/shadow_trader.py",
      H1B_FAV_LONGSHOT_015: "../strategies/prereg/H1b_fav_longshot_015_forward.json",
    };
    tbody.innerHTML = rows.map(([sid, b]) => `<tr>
      <td><strong>${esc(sid)}</strong></td>
      <td><a href="${PREREG[sid] || "../strategies/hypotheses.md"}" class="mono">frozen ↗</a></td>
      <td class="num">${b.n}</td>
      <td class="num">${b.wins}</td>
      <td class="num">${cents(b.stake_cents)}</td>
      <td class="num">${money(b.fees, 4)}</td>
      <td class="num ${cls(b.net_cents)}">${cents(b.net_cents)}</td>
      <td class="num ${cls(b.roi)}">${b.roi === null || b.roi === undefined ? "—" : (b.roi * 100).toFixed(2) + "%"}</td>
      <td class="num ${cls(b.z)}">${b.z === null || b.z === undefined ? "—" : b.z}</td>
      <td>${b.publish_gate === "PUBLISHABLE" ? `<span class="badge badge-proj">PUBLISHABLE</span>` : `<span class="badge badge-warn">${esc(b.publish_gate)}</span>`}</td>
    </tr>`).join("");
  }

  /* --------------------------------------------------------------- trades */
  function renderTrades(d) {
    const filter = $("trade-filter").value;
    let trades = (d.trades || []).slice().reverse();
    if (filter === "open") trades = trades.filter((t) => ["order_placed", "pending_settlement", "open", "pending_order"].includes(t.status));
    if (filter === "settled") trades = trades.filter((t) => t.pnl_cents !== null && t.pnl_cents !== undefined);
    if (filter === "failed") trades = trades.filter((t) => ["order_failed", "order_cancelled"].includes(t.status));
    const tbody = $("trade-table").querySelector("tbody");
    if (!trades.length) {
      tbody.innerHTML = `<tr><td colspan="13" class="muted">No picks match. The executor only trades when a frozen strategy's gates pass; zero signals is a valid, reported outcome.</td></tr>`;
      return;
    }
    tbody.innerHTML = trades.map((t) => {
      const fee = t.actual_fees !== null && t.actual_fees !== undefined
        ? `${money(t.fee_estimate, 4)} / <strong>${money(t.actual_fees, 4)}</strong>`
        : `${money(t.fee_estimate, 4)} / —`;
      let settle = "—";
      if (t.pnl_cents !== null && t.pnl_cents !== undefined) {
        const cross = t.nba_crosscheck;
        settle = `${t.won ? "WON" : "LOST"} · ${esc(t.truth_source || "?")}`;
        if (cross && cross.box_url) {
          settle += ` · <a href="${esc(cross.box_url)}" target="_blank" rel="noopener">NBA final ${esc(cross.score || "")} ↗</a>`;
          if (cross.agrees === false) settle += ` <span class="badge badge-danger">CROSSCHECK DISAGREES</span>`;
        } else if (cross) {
          settle += ` · NBA crosscheck: no verified final`;
        }
      }
      return `<tr>
        <td class="mono">${esc((t.entry_at || "").slice(5, 19))}</td>
        <td>${marketLinks(t.ticker)}</td>
        <td class="mono">${esc(t.strategy_id)}</td>
        <td><span class="badge ${t.side === "yes" ? "badge-proj" : "badge-bet"}">${esc((t.side || "").toUpperCase())}</span></td>
        <td class="num">${t.contracts}</td>
        <td class="num">${px(t.entry_price)}</td>
        <td class="num">${fee}</td>
        <td class="num">${px(t.model_prob)}</td>
        <td class="num">${t.ev_at_entry != null ? money(t.ev_at_entry, 4) : "—"}</td>
        <td>${statusBadge(t.status)}${t.order_route ? `<div class="muted mono" style="font-size:0.72rem">route ${esc(t.order_route)}</div>` : ""}${t.order_error ? `<div class="muted" style="font-size:0.72rem">${esc(String(t.order_error).slice(0, 90))}</div>` : ""}</td>
        <td>${settle}</td>
        <td class="num ${cls(t.pnl_cents)}">${t.pnl_cents != null ? cents(t.pnl_cents) : "—"}</td>
        <td class="mono" title="${esc(t.ledger_hash || "")}">${esc(shortHash(t.ledger_hash))}</td>
      </tr>`;
    }).join("");
  }

  /* ------------------------------------------------------ flags + sources */
  function renderFlags(d) {
    const flags = (d.performance || {}).flags || [];
    $("flags-table").querySelector("tbody").innerHTML = flags.map((f) => `<tr>
      <td class="mono">${esc(f.id)}</td>
      <td><span class="badge ${f.severity === "high" ? "badge-danger" : f.severity === "medium" ? "badge-warn" : "badge-neutral"}">${esc(f.severity)}</span></td>
      <td>${esc(f.text)}</td>
    </tr>`).join("") || `<tr><td colspan="3" class="muted">No flags recorded.</td></tr>`;
  }
  function renderSources(d) {
    const src = d.sources || {};
    $("sources-table").querySelector("tbody").innerHTML = Object.entries(src).map(([name, s]) => `<tr>
      <td><a href="${esc(s.url || "#")}" target="_blank" rel="noopener">${esc(name)} ↗</a></td>
      <td>${esc(s.used_for || "—")}</td>
      <td class="mono">${esc(s.retrieved_at || "—")}</td>
    </tr>`).join("");
  }
  function renderLastRun(d) {
    const lr = d.last_run || {};
    const lines = Object.entries(lr).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`);
    $("lastrun").textContent = lines.length ? lines.join("\n") : "No run recorded yet.";
  }

  /* -------------------------------------------------------- ledger verify */
  async function verifyLedger() {
    const out = $("verify-result");
    out.textContent = "Fetching ledger…";
    try {
      const r = await fetch(LEDGER_URL, { cache: "no-store" });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const text = await r.text();
      const rows = text.split("\n").filter((l) => l.trim()).map((l) => JSON.parse(l));
      if (!rows.length) {
        out.innerHTML = `<span class="badge badge-neutral">ledger empty</span> — 0 picks so far (valid before the first bet).`;
        return;
      }
      let prev = "", problems = [];
      for (let i = 0; i < rows.length; i++) {
        const e = rows[i];
        const body = {};
        Object.keys(e).forEach((k) => { if (k !== "entry_hash") body[k] = e[k]; });
        const expect = await sha256Hex(prev + canonical(body));
        if (e.prev_hash !== prev) problems.push(`link@${i + 1}`);
        if (e.entry_hash !== expect) problems.push(`hash@${i + 1}`);
        prev = e.entry_hash;
      }
      out.innerHTML = problems.length
        ? `<span class="badge badge-danger">CHAIN FAILED</span> ${esc(problems.join(", "))} — do not trust published PnL until fixed.`
        : `<span class="badge badge-proj">CHAIN VERIFIED</span> ${rows.length} entries recomputed in your browser; hash of head <span class="mono">${esc(shortHash(prev))}…</span>`;
    } catch (err) {
      out.innerHTML = `<span class="badge badge-danger">verify error</span> ${esc(String(err))}`;
    }
  }

  /* ------------------------------------------------------------ live strip */
  async function renderLive() {
    const badge = $("live-badge");
    badge.textContent = "loading…";
    badge.className = "badge badge-neutral";
    try {
      const r = await fetch(`${BASE}/markets?series_ticker=KXNBAGAME&status=open&limit=200`, { cache: "no-store" });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const d = await r.json();
      const rows = (d.markets || [])
        .filter((m) => m.ticker)
        .sort((a, b) => Number(b.volume_24h_fp || 0) - Number(a.volume_24h_fp || 0))
        .slice(0, 10);
      const bid = (m) => Number(m.yes_bid_dollars ?? m.yes_bid);
      const ask = (m) => Number(m.yes_ask_dollars ?? m.yes_ask);
      $("live-table").querySelector("tbody").innerHTML = rows.map((m) => {
        const b = bid(m), a = ask(m);
        const spread = Number.isFinite(b) && Number.isFinite(a) && a > 0 ? (a - b) : null;
        return `<tr>
          <td>${marketLinks(m.ticker)}</td>
          <td class="num">${Number.isFinite(b) ? px(b) : "—"}</td>
          <td class="num">${Number.isFinite(a) ? px(a) : "—"}</td>
          <td class="num">${spread !== null ? px(spread) : "—"}</td>
          <td class="num">${Number(m.volume_24h_fp || 0).toLocaleString()}</td>
          <td class="num">${Number(m.open_interest_fp || 0).toLocaleString()}</td>
          <td>${esc(m.status || "—")}</td>
          <td><a href="../kalshi-live.html">chart ↗</a></td>
        </tr>`;
      }).join("") || `<tr><td colspan="8" class="muted">No open KXNBAGAME markets right now.</td></tr>`;
      badge.textContent = `live · ${rows.length} markets · ${new Date().toISOString().slice(11, 19)}Z`;
      badge.className = "badge badge-proj";
    } catch (err) {
      badge.textContent = "live fetch failed";
      badge.className = "badge badge-danger";
    }
  }

  /* ----------------------------------------------------------------- boot */
  async function loadBundle() {
    try {
      const r = await fetch(BUNDLE_URL, { cache: "no-store" });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const d = await r.json();
      renderCards(d);
      renderEquity(d);
      renderStrategies(d);
      renderTrades(d);
      renderFlags(d);
      renderSources(d);
      renderLastRun(d);
    } catch (err) {
      $("gen-badge").textContent = "bundle unavailable: " + err;
      $("gen-badge").className = "badge badge-danger";
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    loadBundle();
    renderLive();
    setInterval(loadBundle, BUNDLE_MS);
    setInterval(renderLive, LIVE_MS);
    $("refresh-btn").addEventListener("click", () => { loadBundle(); renderLive(); });
    $("verify-btn").addEventListener("click", verifyLedger);
    $("trade-filter").addEventListener("change", loadBundle);
    $("equity-windows").addEventListener("click", (ev) => {
      const btn = ev.target.closest("button[data-n]");
      if (!btn) return;
      equityWindow = Number(btn.dataset.n) || 0;
      $("equity-windows").querySelectorAll("button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      loadBundle();
    });
  });
})();
