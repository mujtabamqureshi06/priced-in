"""Export the study-entry tool's starting state and its browser check cases.

The tool page opens on the website's illustrative mine with its result already shown,
and runs the engine in the reader's browser only when the reader changes a figure. That
first result is computed here, by the same function the browser runs
(``pricedin.entry_tool.evaluate``), so the page shows no number computed anywhere else.

What is exported to ``site/data/entry_tool.json``:

- ``start``: the illustrative mine's headline figures (``scripts/export_site_example.py``),
  its stage and the market inputs, with the result of ``evaluate`` on them.
- ``market_source``: the market snapshot the inputs come from: the latest one in
  ``data/snapshots/`` with gold spot, the 10-year real yield and 10-year realised gold
  volatility.
- ``checks``: fixed requests and their CPython results. The browser check
  (``site/tool/check_node.mjs``) runs the same requests under Pyodide and the tests
  compare the two (pass criterion 1: relative 1e-6, share of paths built exact).
- ``engine``: the commit, package version and Pyodide version the page loads.

Usage: uv run python scripts/export_entry_tool.py [--out site/data/entry_tool.json]
"""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import subprocess
from dataclasses import asdict
from pathlib import Path
from typing import Any

from pricedin import entry_tool
from pricedin.parametric import Headline, _irr_numpy, _npv, _schedule
from pricedin.priors import load_priors
from pricedin.snapshots import load_snapshot

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "site" / "data" / "entry_tool.json"
PRIORS = ROOT / "data" / "priors.yaml"
PYODIDE_VERSION = "314.0.8"
SCHEMA_VERSION = 1
MARKET_KEYS = {
    "gold_spot": "gold_spot",
    "real_rate": "real_yield_10y",
    "volatility": "realised_vol_10y",
}


def _example_headline() -> dict[str, Any]:
    spec = importlib.util.spec_from_file_location(
        "export_site_example", ROOT / "scripts" / "export_site_example.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    figures = {k: v for k, v in asdict(module.HEADLINE).items() if v is not None}
    return figures


def latest_market() -> tuple[dict[str, float], str]:
    """Market inputs from the latest snapshot that has all three, and its date."""
    for path in sorted((ROOT / "data" / "snapshots").glob("*.yaml"), reverse=True):
        snap = load_snapshot(path)
        if all(key in snap.observations for key in MARKET_KEYS.values()):
            market = {name: snap.value(key) for name, key in MARKET_KEYS.items()}
            return market, snap.as_of.isoformat()
    raise RuntimeError("no snapshot has gold spot, the real yield and gold volatility")


def _commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return out.stdout.strip()


def _consistent(figures: dict[str, Any], k: float, g: float, basis: str) -> dict[str, Any]:
    """Figures whose NPV and IRR come from a known schedule, so the builder can match them."""
    base = {key: v for key, v in figures.items() if not key.startswith(("npv_", "irr_"))}
    h = Headline(**base, npv_after_tax=1.0, irr_after_tax=1.0)
    s = _schedule(h, k, g)
    flows = s.after_tax if basis == "after_tax" else s.pre_tax
    npv = round(_npv(flows, h.discount_rate), 1)
    irr = round(_irr_numpy(flows), 3)
    return {**base, f"npv_{basis}": npv, f"irr_{basis}": irr}


def check_requests(figures: dict[str, Any], market: dict[str, float]) -> list[dict[str, Any]]:
    """Return the fixed requests for the browser match: start state, pre-tax PFS, PEA."""
    pfs = _consistent({**figures, "tax_rate": 0.30}, 1.05, 0.2, "pre_tax")
    pea = _consistent(
        {**figures, "life_years": 14, "preproduction_years": 3}, 0.95, -0.3, "after_tax"
    )
    return [
        {"figures": figures, "stage": "FS", "market": market},
        {
            "figures": pfs,
            "stage": "PFS",
            "market": {**market, "gold_spot": 0.95 * market["gold_spot"]},
        },
        {"figures": pea, "stage": "PEA", "market": {**market, "volatility": 0.2}},
    ]


def export() -> dict[str, Any]:
    """Compute the tool's starting result and the browser check cases."""
    priors = load_priors(PRIORS)
    figures = _example_headline()
    market, as_of = latest_market()
    checks = [
        {
            "request": req,
            "result": entry_tool.evaluate(req["figures"], req["stage"], req["market"], priors),
        }
        for req in check_requests(figures, market)
    ]
    return {
        "schema_version": SCHEMA_VERSION,
        "engine": {
            "commit": _commit(),
            "package_version": importlib.metadata.version("pricedin"),
            "pyodide_version": PYODIDE_VERSION,
        },
        "market_source": {"snapshot": as_of, "keys": MARKET_KEYS},
        "start": checks[0],
        "checks": checks,
    }


def main() -> None:
    """Write the export."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(export(), indent=1) + "\n", encoding="utf-8")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
