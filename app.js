/* NBA Decision Lab — Shared client-side utilities (zero external runtime dependencies). */
(function () {
  "use strict";

  const BUNDLE_URL = "data/site_bundle.json";
  let bundlePromise = null;

  function loadBundle() {
    if (!bundlePromise) {
      bundlePromise = fetch(BUNDLE_URL, { cache: "no-store" }).then((r) => {
        if (!r.ok) throw new Error(`Failed to load ${BUNDLE_URL}: HTTP ${r.status}`);
        return r.json();
      });
    }
    return bundlePromise;
  }

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function srcLink(url, label = "Official source") {
    if (!url || !String(url).startsWith("https://")) {
      return '<span class="badge badge-warn">Unverified</span>';
    }
    return `<a class="src-link" href="${esc(url)}" target="_blank" rel="noopener">${esc(label)} ↗</a>`;
  }

  function numFmt(v, digits = 1, sign = false) {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
    const n = Number(v);
    const s = n.toFixed(digits);
    return sign && n > 0 ? `+${s}` : s;
  }

  // Exact canonical JSON + WebCrypto SHA-256 chain verifier for sealed_picks.jsonl
  function canonicalJson(obj) {
    if (obj === null || typeof obj !== "object") return JSON.stringify(obj);
    if (Array.isArray(obj)) return `[${obj.map(canonicalJson).join(",")}]`;
    const keys = Object.keys(obj).sort();
    return `{${keys.map((k) => `${JSON.stringify(k)}:${canonicalJson(obj[k])}`).join(",")}}`;
  }

  async function sha256Hex(str) {
    const buf = new TextEncoder().encode(str);
    const digest = await crypto.subtle.digest("SHA-256", buf);
    return Array.from(new Uint8Array(digest))
      .map((b) => b.toString(16).padStart(2, "0"))
      .join("");
  }

  async function verifyLedgerChain(records) {
    const GENESIS = "0".repeat(64);
    let prev = GENESIS;
    for (let i = 0; i < records.length; i++) {
      const r = records[i];
      if (r.seq !== i + 1) return { valid: false, error: `Sequence mismatch at row ${i + 1}` };
      if (r.prev_hash !== prev) return { valid: false, error: `Broken prev_hash link at seq ${r.seq}` };
      const body = { seq: r.seq, prev_hash: r.prev_hash, payload: r.payload };
      const recomputed = await sha256Hex(canonicalJson(body));
      if (r.record_hash !== recomputed) return { valid: false, error: `Hash mismatch at seq ${r.seq}` };
      prev = recomputed;
    }
    return { valid: true, count: records.length, head_hash: prev };
  }

  // Normal CDF/PPF & bivariate normal copula (matches Python src/nba_lab/models.py)
  function erf(x) {
    const sign = x < 0 ? -1 : 1;
    x = Math.abs(x);
    const a1 = 0.254829592, a2 = -0.284496736, a3 = 1.421413741, a4 = -1.453152027, a5 = 1.061405429, p = 0.3275911;
    const t = 1.0 / (1.0 + p * x);
    const y = 1.0 - (((((a5 * t + a4) * t) + a3) * t + a2) * t + a1) * t * Math.exp(-x * x);
    return sign * y;
  }
  function normCdf(x) { return 0.5 * (1 + erf(x / Math.SQRT2)); }
  function normPpf(p) {
    const a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.357751867269, -30.66479806614716, 2.506628277459239];
    const b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572];
    const c = [-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783];
    const d = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416];
    const plow = 0.02425, phigh = 1 - plow;
    let q, r;
    if (p < plow) {
      q = Math.sqrt(-2 * Math.log(p));
      return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1);
    }
    if (p <= phigh) {
      q = p - 0.5; r = q * q;
      return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1);
    }
    q = Math.sqrt(-2 * Math.log(1 - p));
    return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1);
  }
  function bivariateNormalCdf(a, b, rho, steps = 120) {
    if (rho === 0) return normCdf(a) * normCdf(b);
    const thetaMax = Math.asin(Math.max(-0.99999, Math.min(0.99999, rho)));
    const n = steps % 2 === 0 ? steps : steps + 1;
    const h = thetaMax / n;
    let sum = 0;
    for (let i = 0; i <= n; i++) {
      const th = i * h;
      const cosT = Math.cos(th);
      const val = Math.exp(-(a*a - 2*Math.sin(th)*a*b + b*b) / Math.max(2*cosT*cosT, 1e-12));
      sum += (i === 0 || i === n ? 1 : (i % 2 === 1 ? 4 : 2)) * val;
    }
    return Math.max(0, Math.min(1, normCdf(a)*normCdf(b) + (h/3)*sum/(2*Math.PI)));
  }

  function kalshiFee(contracts, price, mult, rate) {
    return Math.ceil(Number((mult * rate * contracts * price * (1 - price) * 10000).toFixed(6))) / 10000;
  }

  function haversineMiles(lat1, lon1, lat2, lon2) {
    const R = 3958.7613;
    const toRad = (d) => (d * Math.PI) / 180;
    const p1 = toRad(lat1), p2 = toRad(lat2);
    const dp = toRad(lat2 - lat1), dl = toRad(lon2 - lon1);
    const a = Math.sin(dp/2)**2 + Math.cos(p1)*Math.cos(p2)*Math.sin(dl/2)**2;
    return 2 * R * Math.asin(Math.min(1, Math.sqrt(a)));
  }

  // Client-side table sorter
  function enableSort(tableEl) {
    if (!tableEl) return;
    const ths = tableEl.querySelectorAll("thead th.sortable");
    ths.forEach((th, idx) => {
      let dir = 1;
      th.addEventListener("click", () => {
        const tbody = tableEl.querySelector("tbody");
        const rows = Array.from(tbody.querySelectorAll("tr"));
        const isNum = th.dataset.type === "num";
        dir *= -1;
        rows.sort((ra, rb) => {
          const va = (ra.children[idx]?.dataset.sort ?? ra.children[idx]?.textContent ?? "").trim();
          const vb = (rb.children[idx]?.dataset.sort ?? rb.children[idx]?.textContent ?? "").trim();
          if (isNum) {
            const na = parseFloat(va), nb = parseFloat(vb);
            if (Number.isNaN(na) && Number.isNaN(nb)) return 0;
            if (Number.isNaN(na)) return 1;
            if (Number.isNaN(nb)) return -1;
            return (na - nb) * dir;
          }
          return va.localeCompare(vb) * dir;
        });
        rows.forEach((r) => tbody.appendChild(r));
      });
    });
  }

  // Shared topbar highlight
  function initNav() {
    const cur = location.pathname.split("/").pop() || "index.html";
    document.querySelectorAll(".nav a").forEach((a) => {
      if (a.getAttribute("href") === cur) a.classList.add("active");
    });
  }

  document.addEventListener("DOMContentLoaded", initNav);

  window.NBALab = {
    loadBundle,
    esc,
    srcLink,
    numFmt,
    verifyLedgerChain,
    bivariateNormalCdf,
    normPpf,
    kalshiFee,
    haversineMiles,
    enableSort,
  };
})();
