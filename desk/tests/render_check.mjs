/* Headless render check: loads each page, runs app.js against the committed JSON bundles,
 * and fails if a page throws or renders nothing. Requires jsdom:
 *   npm install --prefix /tmp/sitetest jsdom@24
 *   node tests/render_check.mjs
 */
import { readFileSync, readdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { JSDOM } = require("/tmp/sitetest/node_modules/jsdom");
const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");

const PAGES = readdirSync(ROOT).filter((f) => f.endsWith(".html")).sort();
const DATA_FILES = new Set(readdirSync(join(ROOT, "data")).filter((f) => f.endsWith(".json")));

function fakeCtx() {
  const noop = () => {};
  return new Proxy({
    canvas: null, font: "", fillStyle: "", strokeStyle: "", lineWidth: 1, textAlign: "left",
    setTransform: noop, clearRect: noop, beginPath: noop, moveTo: noop, lineTo: noop, stroke: noop,
    fill: noop, arc: noop, fillText: noop, closePath: noop, setLineDash: noop, save: noop,
    restore: noop, measureText: () => ({ width: 40 }),
  }, { get: (t, k) => (k in t ? t[k] : noop), set: (t, k, v) => { t[k] = v; return true; } });
}

async function renderPage(file, query = "") {
  const html = readFileSync(join(ROOT, file), "utf8").replace(/<script src="app.js"><\/script>/, "");
  const dom = new JSDOM(html, { url: `https://example.test/${file}${query}`, runScripts: "outside-only", pretendToBeVisual: true });
  const { window } = dom;
  window.HTMLCanvasElement.prototype.getContext = () => fakeCtx();
  window.requestAnimationFrame = (fn) => setTimeout(fn, 0);
  window.fetch = async (url) => {
    const clean = String(url).replace(/^\.?\//, "").replace(/^data\/demo\//, "data/demo/");
    const path = join(ROOT, clean);
    try {
      const body = readFileSync(path, "utf8");
      return { ok: true, status: 200, json: async () => JSON.parse(body) };
    } catch {
      return { ok: false, status: 404, json: async () => ({}) };
    }
  };
  const errors = [];
  window.addEventListener("error", (e) => errors.push(e.message));
  const code = readFileSync(join(ROOT, "app.js"), "utf8");
  window.eval(code);
  window.document.dispatchEvent(new window.Event("DOMContentLoaded"));
  for (let i = 0; i < 25; i++) await new Promise((r) => setTimeout(r, 20));
  const app = window.document.getElementById("app");
  return { file, len: app ? app.innerHTML.length : 0, errors, html: app ? app.innerHTML : "" };
}

const checks = [
  ["index.html", "", ["NBA Decision Lab", "Gates passed"]],
  ["live.html", "", ["Live events"]],
  ["projection.html", "", ["Projections"]],
  ["strategies.html", "", ["Strategies", "pre-registered"]],
  ["portfolio.html", "", ["Portfolio"]],
  ["validation.html", "", ["Validation", "Publication gates"]],
  ["injuries.html", "", ["Injuries"]],
  ["results.html", "", ["Results"]],
  ["questions.html", "", ["Questions to resolve"]],
  ["suggestions.html", "", ["Suggestions"]],
  ["review.html", "", ["Review", "Security flags"]],
  ["sources.html", "", ["Sources"]],
  ["data.html", "", ["Data &amp; methods"]],
  ["limitations.html", "", ["Limitations"]],
  ["strategies.html", "?demo=1", []],
  ["live.html", "?demo=1", ["SYNTHETIC"]],
];

let failures = 0;
for (const [file, query, needles] of checks) {
  const out = await renderPage(file, query);
  const problems = [];
  if (out.errors.length) problems.push(`js errors: ${out.errors.join(" | ")}`);
  if (out.len < 400) problems.push(`rendered only ${out.len} chars`);
  if (out.html.includes("Render error")) {
    const m = out.html.match(/Render error:<\/strong>([^<]+)/);
    problems.push(`render error: ${m ? m[1] : "unknown"}`);
  }
  for (const n of needles) if (!out.html.includes(n)) problems.push(`missing text "${n}"`);
  if (problems.length) { failures++; console.log(`FAIL ${file}${query}: ${problems.join("; ")}`); }
  else console.log(`ok   ${file}${query} (${out.len} chars)`);
}
if (!DATA_FILES.size) { console.log("FAIL no data bundles"); failures++; }
console.log(failures ? `\n${failures} page check(s) failed` : "\nall page checks passed");
process.exit(failures ? 1 : 0);
