from __future__ import annotations

import pytest

from src.evaluation import recompute_deviation as rd


def test_half_unit() -> None:
    assert rd.half_unit(2.70333e9) == pytest.approx(5000.0)
    assert rd.half_unit(326.029) == pytest.approx(0.0005)
    assert rd.half_unit(0.0913254) == pytest.approx(5e-8)
    assert rd.half_unit(-34.4517) == pytest.approx(5e-5)
    assert rd.half_unit(0.0) == 0.0


def test_boundary_distance() -> None:
    assert rd.boundary_distance(504.547, 1) == pytest.approx(0.003)
    assert rd.boundary_distance(470.095, 1) == pytest.approx(0.045)
    assert rd.boundary_distance(-34.4517, 1) == pytest.approx(0.0017)
    assert rd.boundary_distance(0.110461, 3) == pytest.approx(0.000039)


def test_label_is_the_posthoc_label() -> None:
    from src.evaluation import posthoc

    assert rd.LABEL == posthoc.LABEL
    assert rd.POSTHOC == posthoc.OUT_DIR


def test_saved_checks_are_within_saved_precision() -> None:
    """Reads the committed post-hoc and pre-registered CSV files only."""
    dev = rd.deviations()
    checks = dev[dev["quantity"] != "hours"]
    assert len(checks) == 24
    assert checks["within_saved_precision"].all()
    assert (dev["hours"] == dev["hours_preregistered"]).all()
    mar = rd.margins(dev)
    assert mar["matches_report"].all()
