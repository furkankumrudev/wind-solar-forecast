"""Tests for the solver status (Deviation 1) and the post-hoc diagnostics (synthetic data)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data.fetch_epias import TZ
from src.evaluation import deviation_1 as d1
from src.evaluation import posthoc as ph
from src.models import quantile_regression as qr
from src.models import run_calibration as rc
from tests.test_calibration import synthetic_table


def test_relative_gap_decides_convergence_and_limit_is_a_parameter() -> None:
    rng = np.random.default_rng(3)
    X = np.column_stack([np.ones(400), rng.uniform(0, 1, 400)])
    y = 1 + 2 * X[:, 1] + rng.normal(0, 0.3, 400)
    full = qr.fit(X, y, 0.3)
    assert full.converged and full.relative_gap <= qr.TOL
    short = qr.fit(X, y, 0.3, max_iter=1)
    assert not short.converged and short.iterations == 1 and short.relative_gap > qr.TOL
    assert short.gap >= short.relative_gap  # absolute gap divided by 1 + |objective|


def test_out_of_sample_reports_solver_status_and_default_limit_is_unchanged() -> None:
    t = synthetic_table()
    end = pd.Timestamp("2024-06-01", tz=TZ)
    q100, info = rc.out_of_sample(t, "wind", "A", end)
    q_again, _ = rc.out_of_sample(t, "wind", "A", end, max_iter=qr.MAX_ITER)
    pd.testing.assert_frame_equal(q100, q_again)
    assert {"levels_not_converged", "max_relative_gap", "max_iterations"} <= set(info.columns)
    assert info["all_converged"].all() and (info["levels_not_converged"] == 0).all()
    _, info1 = rc.out_of_sample(t, "wind", "A", end, max_iter=1)
    assert (info1["levels_not_converged"] == 19).all() and (info1["max_iterations"] == 1).all()
    s = d1.convergence(info1)
    assert s.loc[0, "models"] == len(info1) and s.loc[0, "levels_not_converged"] == 19 * len(info1)
    assert not s.loc[0, "fixed_model_converged"]


def test_tau_relation_counts_sides_of_one_half() -> None:
    idx = pd.date_range("2025-01-01", periods=4, freq="h", tz=TZ)
    hat = pd.Series([0.6, 0.6, 0.4, 0.4], index=idx)
    real = pd.Series([0.9, 0.2, 0.1, 0.5], index=idx)
    r = ph.tau_relation(hat, real)
    assert r["share_same_side_of_0.5"] == 0.5  # hours 1 and 3; the tie at 0.5 is not the same side
    assert r["share_realized_equal_0.5"] == 0.25
    assert np.isclose(r["mean_abs_diff"], np.mean([0.3, 0.4, 0.3, 0.1]))


def test_solver_summary_flags_non_finite_levels() -> None:
    rows = [{"tau": 0.1, "iterations": 30, "converged": True, "relative_gap": 5e-9,
             "coef_finite": True},
            {"tau": 0.3, "iterations": 112, "converged": False, "relative_gap": float("nan"),
             "coef_finite": False},
            {"tau": 0.5, "iterations": 100, "converged": False, "relative_gap": 3e-6,
             "coef_finite": True}]
    s = rc.solver_summary(rows, 500)
    assert s["levels_not_converged"] == 2 and s["levels_nonfinite"] == 1
    assert np.isnan(s["max_relative_gap"]) and s["max_relative_gap_finite_levels"] == 3e-6
    assert s["levels_not_converged_list"] == "0.30 0.50" and s["max_iterations"] == 112


def test_exact_reference_matches_converged_interior_point() -> None:
    rng = np.random.default_rng(4)
    X = np.column_stack([np.ones(300), rng.uniform(0, 1, 300)])
    y = 1 + 2 * X[:, 1] + rng.normal(0, 0.3, 300)
    ip, ex = qr.fit(X, y, 0.7), qr.fit_exact(X, y, 0.7)
    assert np.isclose(qr.check_loss(y, X @ ip.coef, 0.7), qr.check_loss(y, X @ ex, 0.7),
                      rtol=1e-7)
