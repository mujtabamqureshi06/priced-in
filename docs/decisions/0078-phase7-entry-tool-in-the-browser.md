# 0078. Study-entry tool in the browser

Date: 2026-12-04
Status: accepted

## Context

The website runs on GitHub Pages with no server. The study-entry tool (`pricedin.entry_tool.evaluate`) must give the same figures on the page as in the tests, so it cannot be ported to JavaScript. Pyodide runs the Python package in the browser. Its cost is the download and the start-up time, and on phones the CPU.

## Decision

- **Engine in the browser for edits.** The tool page runs `pricedin.entry_tool.evaluate` under Pyodide 314.0.8 in a web worker. It opens on the website's illustrative mine with that mine's result already shown, computed in the site build by the same function (`scripts/export_entry_tool.py`). The engine loads only when the reader changes a figure.
- **No SciPy on the tool's path.** The parametric builder gains a NumPy-only solver (`method="newton"`), which the tool uses. Every research result keeps the SciPy solver (`least_squares`), so no published figure changes. On the 53 transcribed Phase 7 headline sets that both solvers can match, the value if built differs by at most 4 in 100 million and no build decision changes. Unit tests check that the two solvers agree and that the tool does not import SciPy.
- **Pass criteria, fixed before the first browser run.** The CI job `browser` checks these:
  1. Pyodide matches CPython to a relative 1e-6, and the share built matches exactly.
  2. One run at 20,000 paths takes at most 3 s in node.
  3. A cold load transfers at most 40 MB and returns a result within 30 s.
  4. A failed load shows an error and no numbers.
- **Phone mark.** A custom result must arrive within 8 s on a mid-range phone once the engine is cached. In CI this is measured on an emulated phone: a 4x CPU slowdown, as Lighthouse uses for a mid-tier mobile device, with a warm cache. The time runs from Calculate to the result and includes the engine start.
- **If the phone mark is missed,** the tool shows precomputed results only, labelled as examples.

## Consequences

- The page loads Pyodide and its packages from the jsDelivr CDN, and the engine wheel and priors from the site itself. Nothing the reader enters is sent anywhere.
- The emulated phone is a proxy. A check on a real mid-range phone after deployment confirms it.
- The tool page is minimal and is restyled with the rest of the site.
