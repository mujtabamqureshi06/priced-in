// Web worker: keeps the engine off the page's main thread.
import { loadEngine, PYODIDE_URL } from "./engine.mjs";

let engine = null;

async function start(wheelUrl, priorsUrl) {
  const t0 = performance.now();
  const { loadPyodide } = await import(`${PYODIDE_URL}pyodide.mjs`);
  const [wheel, priors] = await Promise.all([
    fetch(wheelUrl).then((r) => {
      if (!r.ok) throw new Error(`engine package: HTTP ${r.status}`);
      return r.arrayBuffer();
    }),
    fetch(priorsUrl).then((r) => {
      if (!r.ok) throw new Error(`priors: HTTP ${r.status}`);
      return r.text();
    }),
  ]);
  const run = await loadEngine(loadPyodide, { indexURL: PYODIDE_URL }, wheel, priors);
  return { run, ms: performance.now() - t0 };
}

self.onmessage = async (event) => {
  const msg = event.data;
  try {
    if (msg.type === "start") {
      engine = start(msg.wheel, msg.priors);
      const { ms } = await engine;
      self.postMessage({ type: "ready", ms });
    } else if (msg.type === "run") {
      const { run } = await engine;
      const t0 = performance.now();
      const reply = run(msg.request);
      self.postMessage({ type: "reply", id: msg.id, reply, ms: performance.now() - t0 });
    }
  } catch (err) {
    self.postMessage({ type: "failed", id: msg.id, message: String(err && err.message ? err.message : err) });
  }
};
