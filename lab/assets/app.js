/* Shared client-side helpers for Zencoryx2 NBA Decision Lab (100% offline/no-CDN). */
(function () {
  "use strict";

  const NAV_ITEMS = [
    { href: "index.html", label: "Overview" },
    { href: "projection.html", label: "Projection" },
    { href: "bet.html", label: "Bet (Locked)", cls: "nav-bet" },
    { href: "live.html", label: "Live Replay", cls: "nav-live" },
    { href: "injuries.html", label: "Injuries & Min" },
    { href: "strategy.html", label: "Strategy & Ledger" },
    { href: "data.html", label: "Data & Arenas" },
    { href: "suggestions.html", label: "Suggestions" },
    { href: "review.html", label: "Review Queue" }
  ];

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtNum(v, d = 1) {
    if (v == null || Number.isNaN(Number(v))) return "—";
    return Number(v).toFixed(d);
  }

  function fmtSigned(v, d = 1) {
    if (v == null || Number.isNaN(Number(v))) return "—";
    const n = Number(v);
    return (n > 0 ? "+" : "") + n.toFixed(d);
  }

  function fmtPct(v, d = 1) {
    if (v == null || Number.isNaN(Number(v))) return "—";
    return (Number(v) * 100).toFixed(d) + "%";
  }

  function srcLink(url, label = "source") {
    if (!url || !/^https:\/\//.test(url)) return '<span class="dim">unverified</span>';
    return `<a class="pill-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(label)} ↗</a>`;
  }

  function renderHeader(activeFile) {
    const navHtml = NAV_ITEMS.map((item) => {
      const cls = [item.cls || "", item.href === activeFile ? "active" : ""].filter(Boolean).join(" ");
      return `<a href="${item.href}" class="${cls}">${esc(item.label)}</a>`;
    }).join("");
    return `
      <header class="topbar">
        <div class="topbar-inner">
          <a href="index.html" class="brand" style="text-decoration:none">
            <span class="brand-mark">Z2</span>
            <span>Zencoryx2 <span class="brand-sub">NBA Decision Lab · 2026-12-16</span></span>
          </a>
          <nav class="nav" aria-label="Primary">${navHtml}</nav>
        </div>
      </header>`;
  }

  function renderFooter() {
    const d = window.ZENCORYX_DATA || {};
    const h = (d.ledger_verification && d.ledger_verification.head_hash) || "n/a";
    return `
      <footer class="footer">
        <div>
          <strong>Zencoryx2 Evidence-First Research Suite</strong> · Zero external CDNs · Zero committed secrets · Research/paper mode only (no live wagering).
        </div>
        <div class="mono xsmall">
          Ledger: ${d.ledger_verification && d.ledger_verification.valid ? "VALID" : "CHECK"} · Head <code>${esc(h.slice(0, 12))}…</code> · Built for Dec 16, 2026
        </div>
      </footer>
      <div id="chart-tooltip" class="chart-tooltip"></div>`;
  }

  function initShell(activeFile) {
    const top = document.getElementById("site-header");
    if (top) top.innerHTML = renderHeader(activeFile);
    const bot = document.getElementById("site-footer");
    if (bot) bot.innerHTML = renderFooter();
  }

  function showTip(evt, html) {
    const el = document.getElementById("chart-tooltip");
    if (!el) return;
    el.innerHTML = html;
    el.style.display = "block";
    el.style.left = Math.min(window.innerWidth - 260, evt.clientX + 14) + "px";
    el.style.top = Math.max(10, evt.clientY - 12) + "px";
  }

  function hideTip() {
    const el = document.getElementById("chart-tooltip");
    if (el) el.style.display = "none";
  }

  function bandBadge(band) {
    if (band === "LOW") return `<span class="badge b-emerald">LOW</span>`;
    if (band === "MEDIUM") return `<span class="badge b-amber">MED</span>`;
    return `<span class="badge b-rose">HIGH</span>`;
  }

  function sevBadge(sev) {
    const map = { CRITICAL: "b-rose", HIGH: "b-amber", MEDIUM: "b-cyan", LOW: "b-slate", INFO: "b-violet" };
    return `<span class="badge ${map[sev] || "b-slate"}">${esc(sev)}</span>`;
  }

  function statusBadge(st) {
    const s = String(st || "");
    if (/Out/i.test(s)) return `<span class="badge b-rose">${esc(s)}</span>`;
    if (/Doubtful/i.test(s)) return `<span class="badge b-amber">${esc(s)}</span>`;
    if (/Questionable/i.test(s)) return `<span class="badge b-violet">${esc(s)}</span>`;
    if (/Probable|Available|Final|verified|VALID|OPEN/i.test(s)) return `<span class="badge b-emerald">${esc(s)}</span>`;
    if (/NOT YET|in_progress|BLOCKED|pending|disconnected/i.test(s)) return `<span class="badge b-amber">${esc(s)}</span>`;
    return `<span class="badge b-slate">${esc(s)}</span>`;
  }

  // Approximate US outline polygon (lon, lat) for crisp offline SVG arena map
  const US_OUTLINE = [
    [-124.7, 48.2], [-122.5, 49.0], [-115.0, 49.0], [-104.0, 49.0], [-95.0, 49.0],
    [-89.0, 48.0], [-83.5, 46.0], [-82.5, 43.0], [-79.0, 43.6], [-74.0, 45.0],
    [-67.0, 47.0], [-67.0, 44.5], [-70.0, 42.0], [-73.8, 40.6], [-75.5, 38.5],
    [-75.9, 35.5], [-80.8, 32.0], [-80.1, 25.8], [-82.5, 25.8], [-84.0, 30.0],
    [-89.5, 29.2], [-94.0, 29.5], [-97.2, 26.0], [-100.0, 28.0], [-104.5, 29.5],
    [-108.5, 31.3], [-114.5, 32.5], [-117.1, 32.5], [-120.5, 34.5], [-122.5, 37.8],
    [-124.4, 40.5], [-124.5, 44.5], [-124.7, 48.2]
  ];

  function renderArenaMapSvg(arenas, games, highlightMatchup) {
    const W = 820, H = 370, pad = 26;
    const proj = (lat, lon) => {
      const x = pad + ((lon + 127) / 62) * (W - pad * 2);
      const y = H - pad - ((lat - 24) / 26) * (H - pad * 2);
      return [x, y];
    };
    const byTeam = Object.fromEntries(arenas.map((a) => [a.team, a]));
    const polyPts = US_OUTLINE.map(([lon, lat]) => proj(lat, lon).join(",")).join(" ");

    const arcs = (games || [])
      .filter((g) => g.away_rest && g.away_rest.prior_venue_team && g.away_rest.travel_miles > 50)
      .map((g) => {
        const p1 = byTeam[g.away_rest.prior_venue_team];
        const p2 = byTeam[g.home];
        if (!p1 || !p2) return "";
        const [x1, y1] = proj(p1.lat, p1.lon);
        const [x2, y2] = proj(p2.lat, p2.lon);
        const mx = (x1 + x2) / 2;
        const my = (y1 + y2) / 2 - Math.min(55, Math.hypot(x2 - x1, y2 - y1) * 0.18);
        const isHi = highlightMatchup && highlightMatchup === `${g.away}@${g.home}`;
        const stroke = isHi ? "#22d3ee" : (g.away_rest.is_b2b ? "#f59e0b" : "rgba(34,211,238,0.32)");
        const sw = isHi ? 2.6 : (g.away_rest.is_b2b ? 1.8 : 1.1);
        return `<path d="M ${x1.toFixed(1)} ${y1.toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)} ${x2.toFixed(1)} ${y2.toFixed(1)}" fill="none" stroke="${stroke}" stroke-width="${sw}" stroke-dasharray="${g.away_rest.is_b2b ? "4 3" : "none"}" />`;
      }).join("");

    const dots = arenas.map((a) => {
      const [x, y] = proj(a.lat, a.lon);
      const isRenamed = Boolean(a.rename_note);
      const col = isRenamed ? "#f59e0b" : "#22d3ee";
      const tip = `${a.team} · ${a.arena} (${a.city}) · ${a.lat.toFixed(3)}, ${a.lon.toFixed(3)}${isRenamed ? " · " + a.rename_note : ""}`;
      return `<g class="map-dot" data-tip="${esc(tip)}" style="cursor:pointer">
        <circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${isRenamed ? 5.2 : 4}" fill="${col}" stroke="#080c12" stroke-width="1.3"/>
        <text x="${(x + 6).toFixed(1)}" y="${(y + 3).toFixed(1)}" fill="#cbd5e1" font-size="8.5" font-family="ui-monospace, monospace">${esc(a.team)}</text>
      </g>`;
    }).join("");

    return `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block" role="img" aria-label="All 30 NBA Arenas and Dec 16 Travel Arcs">
      <rect x="0" y="0" width="${W}" height="${H}" fill="#0a0f17" rx="6"/>
      <polygon points="${polyPts}" fill="#101826" stroke="#24344d" stroke-width="1.2"/>
      ${arcs}
      ${dots}
      <g font-family="ui-monospace, monospace" font-size="10" fill="#93a4bc">
        <circle cx="24" cy="348" r="4" fill="#22d3ee"/><text x="34" y="352">Verified arena</text>
        <circle cx="144" cy="348" r="4.5" fill="#f59e0b"/><text x="154" y="352">Recent rename (PHI/PHX/LAC)</text>
        <line x1="350" y1="348" x2="380" y2="348" stroke="#f59e0b" stroke-width="1.8" stroke-dasharray="4 3"/><text x="386" y="352">B2B flight arc</text>
        <line x1="490" y1="348" x2="520" y2="348" stroke="rgba(34,211,238,0.5)" stroke-width="1.4"/><text x="526" y="352">Non-B2B Dec 14-15 → 16 arc</text>
      </g>
    </svg>`;
  }

  function wireTooltips(rootEl) {
    (rootEl || document).querySelectorAll("[data-tip]").forEach((el) => {
      el.addEventListener("mousemove", (e) => showTip(e, esc(el.getAttribute("data-tip"))));
      el.addEventListener("mouseleave", hideTip);
    });
  }

  window.ZUI = {
    esc, fmtNum, fmtSigned, fmtPct, srcLink, initShell,
    showTip, hideTip, bandBadge, sevBadge, statusBadge,
    renderArenaMapSvg, wireTooltips
  };
})();
