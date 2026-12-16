/* Read-only presentation safeguards for the portfolio and review surfaces. */
(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root && root.document) {
    root.AuditReview = api;
    if (root.document.readyState === "loading") root.document.addEventListener("DOMContentLoaded", () => api.init(root.document, root.fetch.bind(root)));
    else api.init(root.document, root.fetch.bind(root));
  }
})(typeof window === "undefined" ? null : window, function () {
  "use strict";

  const TEAMS = new Set("ATL BOS BKN CHA CHI CLE DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK OKC ORL PHI PHX POR SAC SAS TOR UTA WAS".split(" "));
  const DEMO_HOSTS = new Set(["external-api.demo.kalshi.co", "demo-api.kalshi.co"]);
  const OFFICIAL_HOSTS = new Set(["nba.com", "www.nba.com", "cdn.nba.com", "statsdmz.nba.com", "ak-static.cms.nba.com", "kalshi.com", "docs.kalshi.com", "external-api.kalshi.com", "api.elections.kalshi.com", "external-api.demo.kalshi.co", "demo-api.kalshi.co"]);

  function finite(value) { return typeof value === "number" && Number.isFinite(value); }
  function object(value) { return value !== null && typeof value === "object" && !Array.isArray(value); }
  function url(value) { try { return new URL(value); } catch (_) { return null; } }
  function source(value) { const parsed = url(value); return parsed && parsed.protocol === "https:" ? parsed : null; }
  function officialSource(value) { const parsed = source(value); return parsed && OFFICIAL_HOSTS.has(parsed.hostname) ? parsed : null; }
  function timestamp(value) { return typeof value === "string" && !Number.isNaN(Date.parse(value)) && /(?:Z|[+-]\d\d:\d\d)$/.test(value); }
  function text(value) { return typeof value === "string" ? value : ""; }
  function currency(value) { return finite(value) ? new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(value) : null; }
  function decimal(value, places) { return finite(value) ? value.toFixed(places) : ""; }
  function pair(left, right) { return [left, right].filter((value) => value !== "" && value !== null && value !== undefined).join(" · "); }

  function demoBalance(paper) {
    const account = object(paper) && object(paper.demo_account) ? paper.demo_account : null;
    if (!account || account.verified !== true || !finite(account.balance) || !timestamp(account.retrieved_at)) return null;
    const parsed = source(account.source_url);
    if (!parsed || !DEMO_HOSTS.has(parsed.hostname) || !parsed.pathname.endsWith("/portfolio/balance")) return null;
    return { value: account.balance, source: parsed.href };
  }

  function portfolio(paper) {
    const p = object(paper) ? paper : {};
    const trades = Array.isArray(p.trades) ? p.trades : [];
    return {
      available: object(paper),
      seed: finite(p.starting_balance) ? p.starting_balance : null,
      ledger: finite(p.balance) ? p.balance : null,
      trades,
      account: demoBalance(p),
      note: text(p.note),
    };
  }

  function luckScores(value) {
    const out = {};
    if (Array.isArray(value)) {
      value.forEach((row) => {
        if (!object(row)) return;
        const team = row.abbr || row.team || row.team_abbr;
        const z = [row.z, row.luck_z, row.z_score].find(finite);
        if (TEAMS.has(team) && finite(z)) out[team] = z;
      });
    } else if (object(value)) {
      Object.entries(value).forEach(([team, row]) => {
        const z = object(row) ? [row.z, row.luck_z, row.z_score].find(finite) : row;
        if (TEAMS.has(team) && finite(z)) out[team] = z;
      });
    }
    return out;
  }

  function luck(status) {
    const s = object(status) ? status : {};
    const gates = object(s.gates) ? s.gates : {};
    const rows = Array.isArray(gates.gates) ? gates.gates : [];
    const gate = rows.find((row) => object(row) && row.gate === "luck_band");
    const candidates = [s.luck_z, s.luck_z_scores, s.luck, gates.luck_z, gates.luck_z_scores];
    const scores = candidates.reduce((best, candidate) => {
      const next = luckScores(candidate);
      return Object.keys(next).length > Object.keys(best).length ? next : best;
    }, {});
    const count = Object.keys(scores).length;
    const reported = gate && typeof gate.pass === "boolean" ? gate.pass : null;
    const complete = count === TEAMS.size;
    const flagged = !complete || (reported === true && count === 0);
    return {
      available: Boolean(gate),
      reported,
      detail: gate ? text(gate.detail) : "",
      count,
      complete,
      flagged,
      builtAt: text(s.built_at),
    };
  }

  function set(doc, id, value) {
    const el = doc.getElementById(id);
    if (el) el.textContent = value === null || value === undefined ? "" : String(value);
  }

  function renderPortfolio(doc, paper) {
    const data = portfolio(paper);
    set(doc, "paper-seed", currency(data.seed));
    set(doc, "paper-ledger", currency(data.ledger));
    set(doc, "paper-account", data.account ? currency(data.account.value) : "");
    set(doc, "paper-account-label", data.account ? "Observed demo API balance" : "Not observed — blank by design");
    set(doc, "paper-trade-count", data.available && Array.isArray(paper.trades) ? data.trades.length : "");
    set(doc, "paper-note", data.available ? (data.note || "No additional note was published.") : "The local paper artifact could not be read. No account value is implied.");
    set(doc, "portfolio-summary", data.available ? "Local paper ledger only — not a Kalshi account balance." : "Flagged for Review — local paper artifact unavailable; no account balance is shown.");
    const rows = doc.getElementById("trade-rows");
    if (!rows) return;
    rows.replaceChildren();
    if (!data.trades.length) {
      const tr = doc.createElement("tr");
      const td = doc.createElement("td");
      td.colSpan = 6;
      td.textContent = data.available ? "No paper trades are recorded in the current local artifact." : "No paper trade data is available; nothing is inferred.";
      tr.appendChild(td);
      rows.appendChild(tr);
      return;
    }
    data.trades.forEach((trade) => {
      const tr = doc.createElement("tr");
      const row = object(trade) ? trade : {};
      const values = [row.strategy ?? row.strategy_id, row.category ?? row.type, row.ticker ?? row.selection, pair(decimal(row.entry_price ?? row.price, 2), decimal(row.fee, 4)), pair(row.status, decimal(row.pnl, 2)), null];
      values.forEach((value) => { const td = doc.createElement("td"); td.textContent = value === null || value === undefined ? "" : String(value); tr.appendChild(td); });
      const official = officialSource(row.settlement_source ?? row.source_url);
      if (official) { const a = doc.createElement("a"); a.href = official.href; a.textContent = "Settlement source"; a.rel = "noopener"; a.target = "_blank"; tr.lastChild.appendChild(a); }
      else { tr.lastChild.textContent = "Flagged for Review — no official settlement source"; }
      rows.appendChild(tr);
    });
  }

  function renderLuck(doc, status) {
    const data = luck(status);
    const el = doc.getElementById("luck-audit");
    if (!el) return;
    let message;
    if (!data.available) message = "Flagged for Review — gate status unavailable; no pass is inferred.";
    else if (data.flagged) message = `Flagged for Review — raw status reports ${data.reported === true ? "pass" : data.reported === false ? "blocked" : "unknown"}, but publishes ${data.count}/30 finite per-team z-scores. This is not proof that the noise-band gate passed.`;
    else message = `The status artifact publishes ${data.count}/30 finite per-team z-scores; reported gate: ${data.reported === true ? "pass" : data.reported === false ? "blocked" : "unknown"}.`;
    el.textContent = message;
    set(doc, "luck-audit-built", data.builtAt || "");
  }

  async function read(fetcher, path) {
    if (typeof fetcher !== "function") throw new Error("fetch unavailable");
    const response = await fetcher(path, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  }

  function init(doc, fetcher) {
    if (doc.getElementById("portfolio-summary")) read(fetcher, "data/paper.json").then((paper) => renderPortfolio(doc, paper)).catch(() => renderPortfolio(doc, null));
    if (doc.getElementById("luck-audit")) read(fetcher, "data/status.json").then((status) => renderLuck(doc, status)).catch(() => renderLuck(doc, null));
  }

  return { currency, demoBalance, portfolio, luckScores, luck, officialSource, renderPortfolio, renderLuck, init };
});
