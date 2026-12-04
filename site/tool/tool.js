// Study-entry tool page. Shows the example's result from the site build at once, and
// runs the engine (worker.mjs) in the browser when the reader changes a figure. No
// figure is computed here: every number shown comes from pricedin.entry_tool.evaluate.

const form = document.getElementById("t-form");
const runButton = document.getElementById("t-run");
const statusEl = document.getElementById("t-status");
const outEl = document.getElementById("t-out");
const resultBox = document.querySelector(".t-result");
const INTEGER = new Set(["preproduction_years", "life_years"]);
const STUDY = ["initial_capex", "preproduction_years", "life_years", "payable_koz_per_year",
  "aisc_per_oz", "gold_deck", "tax_rate", "discount_rate"];
const MARKET = ["gold_spot", "real_rate", "volatility"];

// Timings for the CI browser check: engine ready and calculate-to-result, in ms.
window.__tool = { engineMs: null, runMs: [], state: "start", done: 0 };

let data = null;
let worker = null;
let workerReady = null;
let nextId = 0;
const pending = new Map();

function fmt(x, digits) {
  return x.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function setStatus(text, bad = false) {
  statusEl.textContent = text;
  statusEl.classList.toggle("t-bad", bad);
}

function field(name) { return form.elements.namedItem(name); }

function toInput(name, value) {
  const el = field(name);
  el.value = el.hasAttribute("data-pct") ? String(+(value * 100).toFixed(6)) : String(value);
  el.removeAttribute("aria-invalid");
}

function fill(request) {
  const f = request.figures;
  field("stage").value = request.stage;
  for (const name of STUDY) toInput(name, f[name]);
  const basis = f.npv_after_tax !== undefined ? "after_tax" : "pre_tax";
  field("basis").value = basis;
  toInput("npv", f[`npv_${basis}`]);
  toInput("irr", f[`irr_${basis}`]);
  for (const name of MARKET) toInput(name, request.market[name]);
}

function read() {
  let ok = true;
  const num = (name) => {
    const el = field(name);
    const raw = el.value.trim().replace(/,/g, "");
    let v = raw === "" ? NaN : Number(raw);
    if (INTEGER.has(name) && !Number.isInteger(v)) v = NaN;
    el.setAttribute("aria-invalid", String(!Number.isFinite(v)));
    if (!Number.isFinite(v)) { ok = false; return null; }
    return el.hasAttribute("data-pct") ? v / 100 : v;
  };
  const figures = {};
  for (const name of STUDY) figures[name] = num(name);
  const basis = field("basis").value;
  figures[`npv_${basis}`] = num("npv");
  figures[`irr_${basis}`] = num("irr");
  const market = {};
  for (const name of MARKET) market[name] = num(name);
  return ok ? { figures, stage: field("stage").value, market } : null;
}

function show(result, source) {
  document.getElementById("t-value").textContent = `US$${fmt(result.value_if_built, 0)} million`;
  document.getElementById("t-se").textContent =
    `Simulation error: plus or minus US$${fmt(result.standard_error, 1)} million (${fmt(result.n_paths, 0)} gold price paths).`;
  document.getElementById("t-built").textContent =
    `Built on ${fmt(100 * result.share_built, 1)}% of the paths: the mine is not built where gold is too low when construction is due.`;
  const e = result.builder_error;
  document.getElementById("t-error").textContent =
    `Builder error on ${e.tables} unseen study tables: median ${fmt(100 * e.median, 1)}%, 90th percentile ${fmt(100 * e.p90, 1)}%.`;
  const notes = document.getElementById("t-notes");
  notes.replaceChildren(...result.notes.map((n) => Object.assign(document.createElement("li"), { textContent: n })));
  document.getElementById("t-source").textContent = source;
  outEl.hidden = false;
  resultBox.classList.remove("t-stale");
}

function hideNumbers() {
  outEl.hidden = true;
}

function startEngine() {
  if (workerReady) return workerReady;
  worker = new Worker(new URL("worker.mjs", import.meta.url), { type: "module" });
  workerReady = new Promise((resolve, reject) => {
    worker.onmessage = (event) => {
      const msg = event.data;
      if (msg.type === "ready") {
        window.__tool.engineMs = msg.ms;
        resolve();
      } else if (msg.type === "reply") {
        pending.get(msg.id)?.resolve(msg);
        pending.delete(msg.id);
      } else if (msg.type === "failed") {
        const err = new Error(msg.message);
        if (msg.id !== undefined && pending.has(msg.id)) {
          pending.get(msg.id).reject(err);
          pending.delete(msg.id);
        } else {
          reject(err);
        }
      }
    };
    worker.onerror = (event) => reject(new Error(event.message || "the engine could not start"));
  });
  const v = data ? data.engine.commit.slice(0, 12) : "";
  worker.postMessage({ type: "start", wheel: `engine/pricedin-py3-none-any.whl?v=${v}`, priors: `engine/priors.yaml?v=${v}` });
  // A failed start can be retried with the next Calculate.
  workerReady.catch(() => {
    worker.terminate();
    worker = null;
    workerReady = null;
  });
  return workerReady;
}

function run(request) {
  const id = nextId++;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    worker.postMessage({ type: "run", id, request });
  });
}

async function calculate(event) {
  event.preventDefault();
  const request = read();
  if (!request) {
    hideNumbers();
    setStatus("Some figures are missing or not numbers. They are marked in red.", true);
    return;
  }
  runButton.disabled = true;
  const t0 = performance.now();
  window.__tool.state = "running";
  try {
    if (!window.__tool.engineMs) setStatus("Loading the engine. The first time takes a while; after that it is cached.");
    await startEngine();
    setStatus("Calculating.");
    const msg = await run(request);
    const ms = performance.now() - t0;
    window.__tool.runMs.push(ms);
    if (msg.reply.ok) {
      setStatus("Your figures.");
      show(msg.reply.result, `Computed in your browser in ${fmt(ms / 1000, 1)} seconds by the engine at commit ${data.engine.commit.slice(0, 7)}, seed ${msg.reply.result.seed}.`);
    } else {
      hideNumbers();
      setStatus(`The engine could not value these figures: ${msg.reply.error}`, true);
    }
    window.__tool.state = msg.reply.ok ? "result" : "rejected";
  } catch (err) {
    hideNumbers();
    window.__tool.state = "failed";
    setStatus(`The engine did not load, so no figures are shown. (${err.message})`, true);
  } finally {
    runButton.disabled = false;
    window.__tool.done += 1;
  }
}

function showStart() {
  fill(data.start.request);
  setStatus("The example mine.");
  show(data.start.result, `Computed when this site was built, by the same function your browser runs (engine commit ${data.engine.commit.slice(0, 7)}).`);
}

async function init() {
  try {
    const r = await fetch("entry_tool.json");
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    data = await r.json();
  } catch (err) {
    setStatus(`The tool's data did not load, so no figures are shown. (${err.message})`, true);
    runButton.disabled = true;
    return;
  }
  const m = data.market_source;
  document.getElementById("t-market-source").textContent =
    `Starting values from the market snapshot of ${m.snapshot}: gold spot, the 10-year real Treasury yield and trailing 10-year gold volatility. Change them to your own.`;
  const e = data.start.result.builder_error;
  document.getElementById("t-ab-n").textContent = String(e.tables);
  document.getElementById("t-ab-med").textContent = `${fmt(100 * e.median, 1)}%`;
  document.getElementById("t-ab-p90").textContent = `${fmt(100 * e.p90, 1)}%`;
  showStart();
  form.addEventListener("submit", calculate);
  form.addEventListener("input", () => {
    resultBox.classList.add("t-stale");
    setStatus("Figures changed. Press Calculate.");
    startEngine().catch(() => {});
  });
  document.getElementById("t-reset").addEventListener("click", showStart);
  window.__tool.state = "ready";
}

init();
