// Loads the pricedin engine under Pyodide and runs pricedin.entry_tool.evaluate_json.
// Shared by the page's worker (worker.mjs) and the CI check (check_node.mjs), so the
// browser and the check load the engine the same way.

export const PYODIDE_VERSION = "314.0.8";
export const PYODIDE_URL = `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`;
export const PACKAGES = ["numpy", "pydantic", "pyyaml"];
const PRIORS_PATH = "/home/pyodide/priors.yaml";

// loadPyodide is passed in: the browser imports it from the CDN, node from the npm package.
export async function loadEngine(loadPyodide, options, wheelBytes, priorsText) {
  const py = await loadPyodide(options);
  await py.loadPackage(PACKAGES);
  py.unpackArchive(wheelBytes, "wheel");
  py.FS.writeFile(PRIORS_PATH, priorsText);
  const evaluateJson = py.pyimport("pricedin.entry_tool").evaluate_json;
  return (request) => JSON.parse(evaluateJson(JSON.stringify(request), PRIORS_PATH));
}
