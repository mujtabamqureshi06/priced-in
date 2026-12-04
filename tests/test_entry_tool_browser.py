"""Browser pass criteria for the study-entry tool (Phase 7 design, fixed 2026-11-28).

These tests read the outputs of the CI browser job (``.github/workflows/ci.yml``,
``browser``): ``site/tool/check_node.mjs`` runs the export's check requests under Pyodide
in node, and ``site/tool/check_browser.mjs`` loads the built page in Chromium. They are
skipped where those outputs are absent, as in the ordinary test job.

1. Numerical match: Pyodide equals CPython to a relative 1e-6; share built exactly.
2. Run time: one ``evaluate`` at 20,000 paths within 3 s under Pyodide in node.
3. Load: at most 40 MB transferred and 30 s from Calculate to a result, cold.
4. Failure is visible: covered by the page itself (no numbers on a failed load).

The owner's mark (2026-12-04): a custom result within 8 s on a mid-range phone once the
engine is cached, measured on the emulated phone profile.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
NODE_OUT = os.environ.get("PRICEDIN_PYODIDE_OUT")
BROWSER_OUT = os.environ.get("PRICEDIN_BROWSER_OUT")
EXPORT = ROOT / "site" / "data" / "entry_tool.json"


def _read(path: str | None) -> dict[str, Any]:
    if not path or not Path(path).exists():
        pytest.skip("browser check output not present")
    data: dict[str, Any] = json.loads(Path(path).read_text(encoding="utf-8"))
    return data


def test_pyodide_matches_cpython() -> None:
    node = _read(NODE_OUT)
    export = json.loads(EXPORT.read_text(encoding="utf-8"))
    assert len(node["results"]) == len(export["checks"]) >= 3
    for got, check in zip(node["results"], export["checks"], strict=True):
        assert got["reply"]["ok"] is True
        res, want = got["reply"]["result"], check["result"]
        for key in ("value_if_built", "standard_error"):
            assert res[key] == pytest.approx(want[key], rel=1e-6, abs=0.0)
        assert res["share_built"] == want["share_built"]
        assert {k: v for k, v in res.items() if k not in ("value_if_built", "standard_error")} == {
            k: v for k, v in want.items() if k not in ("value_if_built", "standard_error")
        }


def test_pyodide_run_time() -> None:
    node = _read(NODE_OUT)
    assert max(r["ms"] for r in node["results"]) <= 3_000


def test_cold_load() -> None:
    out = _read(BROWSER_OUT)
    assert out["cold"]["state"] == "result", out["cold"]["status"]
    assert out["transferred_mb"] <= 40.0
    assert out["cold"]["ms"] <= 30_000


def test_phone_mark() -> None:
    out = _read(BROWSER_OUT)
    assert out["phone_warm_first"]["state"] == "result", out["phone_warm_first"]["status"]
    assert out["phone_warm_first"]["ms"] <= 8_000
