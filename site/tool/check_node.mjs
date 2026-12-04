// CI check, pass criteria 1 and 2: run the export's check requests under Pyodide in node.
// Usage: node site/tool/check_node.mjs <wheel> <priors.yaml> <entry_tool.json> <out.json>
// Needs the npm package pyodide at PYODIDE_VERSION; packages download from the CDN.
import { readFileSync, writeFileSync } from "node:fs";
import { loadPyodide, version } from "pyodide";
import { loadEngine, PYODIDE_VERSION } from "./engine.mjs";

const [wheelPath, priorsPath, dataPath, outPath] = process.argv.slice(2);
if (version !== PYODIDE_VERSION) throw new Error(`pyodide ${version}, page uses ${PYODIDE_VERSION}`);
const data = JSON.parse(readFileSync(dataPath, "utf8"));
const t0 = performance.now();
const run = await loadEngine(loadPyodide, {}, readFileSync(wheelPath), readFileSync(priorsPath, "utf8"));
const loadMs = performance.now() - t0;
const results = [];
for (const check of data.checks) {
  const t = performance.now();
  const reply = run(check.request);
  results.push({ reply, ms: performance.now() - t });
}
writeFileSync(outPath, JSON.stringify({ pyodide_version: version, load_ms: loadMs, results }, null, 1));
console.log(`load ${(loadMs / 1000).toFixed(1)} s; runs ${results.map((r) => (r.ms / 1000).toFixed(2)).join(", ")} s`);
