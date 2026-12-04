from dataclasses import replace
from datetime import date
from typing import Any

import numpy as np
import pytest

from pricedin.engine import Market, Risks, Timing, simulate
from pricedin.parametric import Headline, _irr, _npv, _schedule, build_case, calibrate

BASE = Headline(
    initial_capex=300.0,
    preproduction_years=2,
    life_years=10,
    payable_koz_per_year=150.0,
    aisc_per_oz=1100.0,
    gold_deck=1800.0,
    tax_rate=0.30,
    discount_rate=0.05,
    npv_after_tax=0.0,
    irr_after_tax=0.0,
)


def _headline_from(k: float, g: float) -> Headline:
    """A headline whose NPV and IRR come from a known schedule."""
    s = _schedule(BASE, k, g)
    return replace(BASE, npv_after_tax=_npv(s.after_tax, 0.05), irr_after_tax=_irr(s.after_tax))


@pytest.mark.parametrize(("k", "g"), [(1.0, 0.0), (0.9, -0.4), (1.15, 0.3)])
def test_calibration_recovers_known_parameters(k: float, g: float) -> None:
    h = _headline_from(k, g)
    s = calibrate(h)
    assert s.cost_factor == pytest.approx(k, abs=1e-4)
    assert s.tilt == pytest.approx(g, abs=1e-3)
    npv, irr = h.target()
    assert _npv(s.after_tax, 0.05) == pytest.approx(npv, abs=0.3)
    assert _irr(s.after_tax) == pytest.approx(irr, abs=5e-4)
    assert s.payable_koz.sum() == pytest.approx(150.0 * 10)


def test_built_case_reproduces_the_study_npv_in_the_engine() -> None:
    h = _headline_from(0.95, -0.2)
    case = build_case(
        h,
        case_id="synthetic_gold",
        name="Synthetic gold project",
        operator="Synthetic Ltd",
        jurisdiction="Nowhere",
        as_of=date(2020, 1, 1),
        stage="PFS",
        document_title="Synthetic study",
        document_url="https://example.org/study",
        document_date=date(2020, 1, 1),
        location="Table 1",
    )
    res = simulate(case, Market.study_deck(case), Timing(), Risks(), n_paths=3)
    np.testing.assert_allclose(res.project_value, h.target()[0], atol=0.01)


@pytest.mark.parametrize(("k", "g"), [(1.0, 0.0), (0.9, -0.4)])
def test_pre_tax_headline_recovers_parameters_and_models_tax(k: float, g: float) -> None:
    s0 = _schedule(BASE, k, g)
    h = replace(
        BASE,
        npv_after_tax=None,
        irr_after_tax=None,
        npv_pre_tax=_npv(s0.pre_tax, 0.05),
        irr_pre_tax=_irr(s0.pre_tax),
    )
    assert h.basis == "pre-tax"
    s = calibrate(h)
    assert s.cost_factor == pytest.approx(k, abs=1e-4)
    assert s.tilt == pytest.approx(g, abs=1e-3)
    # the modelled after-tax value is the one the same regime gives on the true schedule
    assert _npv(s.after_tax, 0.05) == pytest.approx(_npv(s0.after_tax, 0.05), abs=0.3)


def test_after_tax_pair_takes_precedence_when_both_are_given() -> None:
    h = replace(_headline_from(1.0, 0.0), npv_pre_tax=1.0, irr_pre_tax=0.5)
    assert h.basis == "after-tax"


def test_headline_needs_a_complete_pair() -> None:
    with pytest.raises(ValueError, match="same basis"):
        replace(BASE, npv_after_tax=None, irr_after_tax=None, npv_pre_tax=100.0)


def test_unmatched_headline_is_rejected() -> None:
    with pytest.raises(ValueError, match="no schedule matches"):
        calibrate(replace(BASE, npv_after_tax=900.0, irr_after_tax=0.06))


@pytest.mark.parametrize(
    "change",
    [
        {"preproduction_years": 0},
        {"life_years": 1},
        {"initial_capex": -1.0},
        {"tax_rate": 1.0},
        {"npv_after_tax": 10.0, "irr_after_tax": 0.04},
    ],
)
def test_invalid_headlines_are_rejected(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        replace(BASE, **change)


def test_osino_headline_schedule_tracks_the_transcribed_case() -> None:
    """Informative check, not the Phase 4 validation (ADR 0051): within 2% at three spreads."""
    from pathlib import Path

    from pricedin.inputs import load_case
    from pricedin.snapshots import load_snapshot

    root = Path(__file__).resolve().parents[1]
    case = load_case(root / "cases" / "osino_twin_hills.yaml")
    cols = case.schedule.columns
    scale = 1e-3 if case.schedule.money_units == "US$ thousands" else 1.0
    koz = np.array(cols["payable_gold_koz"].values)
    revenue = np.array(cols["gold_revenue"].values) * scale
    capex = np.array(cols["initial_capex"].values) * scale
    pre_tax = np.array(cols["cash_flow_pre_tax"].values) * scale
    producing = koz > 0
    other_costs = (revenue - pre_tax - capex)[producing].sum()
    headline = Headline(
        initial_capex=float(capex.sum()),
        preproduction_years=int(np.flatnonzero(producing)[0]),
        life_years=int(producing.sum()),
        payable_koz_per_year=float(koz[producing].mean()),
        aisc_per_oz=float(other_costs / koz[producing].sum() * 1000.0),
        gold_deck=case.study.price_deck["gold"].value,
        tax_rate=case.study.marginal_tax_rate.value,
        discount_rate=case.study.discount_rate.value,
        npv_after_tax=480.0,
        irr_after_tax=case.study.irr_after_tax.value,
    )
    built = build_case(
        headline,
        case_id="osino_parametric",
        name="Twin Hills, parametric",
        operator="Osino Resources",
        jurisdiction="Namibia",
        as_of=case.as_of,
        stage="FS",
        document_title="Twin Hills DFS",
        document_url="https://www.sedarplus.ca",
        document_date=case.as_of,
        location="headline figures",
    )
    snap = load_snapshot(root / "data" / "snapshots" / "2023-07-13.yaml")
    base = Market.market_consistent(
        snap.value("gold_spot"), snap.value("real_yield_10y"), 0.0, snap.value("realised_vol_10y")
    )
    for spread in (0.0, 0.05, 0.10):
        market = replace(base, discount_rate=base.discount_rate + spread)
        transcribed = simulate(case, market, Timing(), Risks(), n_paths=5000, seed=1)
        parametric = simulate(built, market, Timing(), Risks(), n_paths=5000, seed=1)
        ratio = parametric.project_value.mean() / (transcribed.project_value.mean() * scale)
        assert abs(ratio - 1.0) < 0.02


def test_irr_tolerance_follows_reported_precision() -> None:
    from pricedin.parametric import irr_tolerance

    assert irr_tolerance(0) == pytest.approx(0.005)
    assert irr_tolerance(1) == pytest.approx(0.0005)
    with pytest.raises(ValueError):
        irr_tolerance(-1)


def test_shape_miss_keeps_the_npv_and_flags_the_irr() -> None:
    # A study whose IRR is far above what the bounded tilt allows at its NPV, as for
    # front-loaded studies (starter pits, ramp-ups).
    base = _headline_from(1.0, 0.0)
    h = replace(base, irr_after_tax=(base.irr_after_tax or 0.0) + 0.25)
    with pytest.raises(ValueError):
        calibrate(h)
    s = calibrate(h, allow_shape_miss=True)
    assert not s.shape_matched
    assert s.irr_miss < 0
    assert h.npv_after_tax is not None
    assert abs(_npv(s.after_tax, h.discount_rate) - h.npv_after_tax) / h.initial_capex <= 1e-3


def test_matched_schedule_is_not_flagged() -> None:
    s = calibrate(_headline_from(1.0, 0.2), allow_shape_miss=True)
    assert s.shape_matched
    assert s.irr_miss == 0.0


def test_built_case_keeps_a_flagged_schedule_and_its_npv() -> None:
    base = _headline_from(1.0, 0.0)
    h = replace(base, irr_after_tax=(base.irr_after_tax or 0.0) + 0.25)
    kwargs: dict[str, Any] = {
        "case_id": "synthetic_flagged",
        "name": "Synthetic flagged project",
        "operator": "Synthetic Ltd",
        "jurisdiction": "Nowhere",
        "as_of": date(2020, 1, 1),
        "stage": "PEA",
        "document_title": "Synthetic study",
        "document_url": "https://example.org/study",
        "document_date": date(2020, 1, 1),
        "location": "Table 1",
    }
    with pytest.raises(ValueError):
        build_case(h, **kwargs)
    case = build_case(h, allow_shape_miss=True, **kwargs)
    res = simulate(case, Market.study_deck(case), Timing(), Risks(), n_paths=3)
    assert h.npv_after_tax is not None
    np.testing.assert_allclose(res.project_value, h.npv_after_tax, atol=0.001 * h.initial_capex)


# The NumPy-only solver used by the study-entry tool in the browser.


@pytest.mark.parametrize(
    ("k", "g", "pre_tax"),
    [
        (1.0, 0.0, False),
        (0.9, -0.4, False),
        (1.15, 0.3, False),
        (0.7, 0.6, True),
        (1.3, -0.8, True),
    ],
)
def test_newton_matches_least_squares(k: float, g: float, pre_tax: bool) -> None:
    h = _headline_from(k, g)
    if pre_tax:
        s0 = _schedule(BASE, k, g)
        h = replace(
            BASE,
            npv_after_tax=None,
            irr_after_tax=None,
            npv_pre_tax=_npv(s0.pre_tax, 0.05),
            irr_pre_tax=_irr(s0.pre_tax),
        )
    a = calibrate(h)
    b = calibrate(h, method="newton")
    assert b.cost_factor == pytest.approx(a.cost_factor, abs=1e-6)
    assert b.tilt == pytest.approx(a.tilt, abs=1e-5)
    assert np.max(np.abs(a.after_tax - b.after_tax)) / h.initial_capex < 1e-5


def test_newton_on_the_tilt_bound_matches_least_squares() -> None:
    # IRR slightly above what the tilt allows, but within a whole-percent tolerance.
    from pricedin.parametric import irr_tolerance

    base = _headline_from(1.0, 0.95)
    h = replace(base, irr_after_tax=(base.irr_after_tax or 0.0) - 0.003)
    tol = irr_tolerance(0)
    a = calibrate(h, irr_tol=tol)
    b = calibrate(h, irr_tol=tol, method="newton")
    assert b.tilt == pytest.approx(a.tilt, abs=1e-9)
    assert b.cost_factor == pytest.approx(a.cost_factor, abs=1e-5)


def test_newton_raises_where_no_schedule_matches() -> None:
    base = _headline_from(1.0, 0.0)
    h = replace(base, irr_after_tax=(base.irr_after_tax or 0.0) + 0.25)
    with pytest.raises(ValueError, match="no schedule matches"):
        calibrate(h, method="newton")
    with pytest.raises(ValueError, match="least_squares"):
        calibrate(h, method="newton", allow_shape_miss=True)
    with pytest.raises(ValueError, match="unknown method"):
        calibrate(h, method="other")


def test_numpy_irr_matches_brentq() -> None:
    from pricedin.parametric import _irr_numpy

    for k, g in [(1.0, 0.0), (0.8, 0.5), (1.2, -0.6)]:
        flows = _schedule(BASE, k, g).after_tax
        assert _irr_numpy(flows) == pytest.approx(_irr(flows), abs=1e-12)


def test_entry_tool_does_not_import_scipy() -> None:
    import subprocess
    import sys

    code = (
        "import sys, pathlib\n"
        "from pricedin import entry_tool\n"
        "from pricedin.priors import load_priors\n"
        "p = load_priors(pathlib.Path('data/priors.yaml'))\n"
        "f = dict(initial_capex=300.0, preproduction_years=2, life_years=10,"
        " payable_koz_per_year=150.0, aisc_per_oz=1100.0, gold_deck=1800.0, tax_rate=0.3,"
        " discount_rate=0.05, npv_after_tax=400.0, irr_after_tax=0.25)\n"
        "entry_tool.evaluate(f, 'FS', dict(gold_spot=2000.0, real_rate=0.015,"
        " volatility=0.15), p, n_paths=500)\n"
        "assert 'scipy' not in sys.modules, 'scipy was imported'\n"
    )
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, "-c", code], check=True, cwd=root)
