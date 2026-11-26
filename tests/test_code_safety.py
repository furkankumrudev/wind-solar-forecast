"""Tests for the code safety changes of D-51 (synthetic data): solver stops and errors on
non-finite forecasts and residuals."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.data.fetch_epias import TZ
from src.decision import simulate as sim
from src.models import baselines as bl
from src.models import calibration as cm
from src.models import quantile_regression as qr
from src.models import run_calibration as rc


def problem(n: int = 400, seed: int = 3) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    X = np.column_stack([np.ones(n), rng.uniform(0, 1, n)])
    return X, 1 + 2 * X[:, 1] + rng.normal(0, 0.3, n)


# ---------------------------------------------------------------- solver


def test_stalled_rule_on_histories() -> None:
    assert not qr.stalled([1.0] * 5, stall_iter=5)  # not enough iterations
    assert qr.stalled([1.0, 0.5] + [0.5] * 3, stall_iter=3)  # no improvement in 3
    assert not qr.stalled([1.0, 0.5, 0.5, 0.4], stall_iter=3)
    assert qr.stalled([1.0, 0.5, 0.6, 0.5, 0.7], stall_iter=3)  # only increases


def test_solver_stops_when_progress_stops() -> None:
    X, y = problem()
    ok = qr.fit(X, y, 0.3)
    assert ok.status == "converged" and ok.converged
    # a tolerance that can never be met: the gap stops improving and the solver stops
    trace: list[float] = []
    r = qr.fit(X, y, 0.3, tol=-1.0, max_iter=500, trace=trace)
    assert r.status == "stalled" and not r.converged and r.iterations < 500
    assert len(trace) == r.iterations + 1 and trace[-1] == r.relative_gap
    assert qr.stalled(trace) and not qr.stalled(trace[:-1])  # stops at the first stall
    assert np.isfinite(r.coef).all() and np.isfinite(r.relative_gap)
    assert np.isclose(qr.check_loss(y, X @ r.coef, 0.3), qr.check_loss(y, X @ ok.coef, 0.3),
                      rtol=1e-9)
    limit = qr.fit(X, y, 0.3, max_iter=1)
    assert limit.status == "max_iter" and limit.iterations == 1 and not limit.converged


def test_solver_returns_last_finite_iterate_when_values_overflow() -> None:
    X, y = problem()
    # without the stall rule the iterates of this problem overflow after some iterations
    r = qr.fit(X, y, 0.3, tol=-1.0, max_iter=500, stall_iter=10**6)
    assert r.status == "nonfinite" and not r.converged and r.iterations < 500
    assert np.isfinite(r.coef).all() and np.isfinite(r.gap)
    last = qr.fit(X, y, 0.3, tol=-1.0, max_iter=r.iterations, stall_iter=10**6)
    assert last.status == "max_iter"
    np.testing.assert_array_equal(r.coef, last.coef)


def test_solver_returns_last_finite_iterate_when_a_step_is_not_finite(monkeypatch) -> None:
    X, y = problem()
    real, calls = np.linalg.solve, {"n": 0}

    def solve(a, b):  # the Newton system turns non-finite from the fifth solve on
        calls["n"] += 1
        out = real(a, b)
        return out if calls["n"] < 5 else np.full_like(out, np.nan)

    monkeypatch.setattr(np.linalg, "solve", solve)
    r = qr.fit(X, y, 0.3)
    monkeypatch.setattr(np.linalg, "solve", real)
    assert r.status == "nonfinite" and not r.converged and np.isfinite(r.coef).all()
    np.testing.assert_array_equal(r.coef, qr.fit(X, y, 0.3, max_iter=r.iterations).coef)


def test_solver_rejects_non_finite_input() -> None:
    X, y = problem()
    y[3] = np.nan
    with pytest.raises(ValueError, match="finite"):
        qr.fit(X, y, 0.5)


def test_solver_summary_counts_stop_reasons() -> None:
    rows = [{"tau": 0.1, "iterations": 20, "converged": True, "status": "converged",
             "relative_gap": 5e-9, "coef_finite": True},
            {"tau": 0.3, "iterations": 44, "converged": False, "status": "stalled",
             "relative_gap": 3e-6, "coef_finite": True},
            {"tau": 0.5, "iterations": 100, "converged": False, "status": "max_iter",
             "relative_gap": 2e-6, "coef_finite": True}]
    s = rc.solver_summary(rows, 100)
    assert s["levels_not_converged"] == 2 and s["levels_stopped_stalled"] == 1
    assert s["levels_stopped_max_iter"] == 1 and s["levels_stopped_nonfinite"] == 0
    assert s["levels_nonfinite"] == 0 and s["max_relative_gap"] == 3e-6


# ---------------------------------------------------------------- calibration and decision


def residual_frame(days: int = 40) -> pd.DataFrame:
    idx = pd.date_range("2025-01-01", periods=24 * days, freq="h", tz=TZ)
    rng = np.random.default_rng(5)
    return pd.DataFrame(rng.normal(0, 0.1, (len(idx), len(bl.QUANTILES))), index=idx,
                        columns=list(bl.QUANTILES))


@pytest.mark.parametrize("bad", [np.nan, np.inf])
def test_calibration_raises_on_non_finite_residuals(bad: float) -> None:
    res = residual_frame()
    days = pd.date_range("2025-02-05", periods=3, freq="D", tz=TZ)
    ends = cm.window_end(days, "wind")
    cm.shifts(res, days, ends, 30)  # finite residuals work
    res.iloc[10, 4] = bad
    with pytest.raises(ValueError, match="calibration residuals"):
        cm.shifts(res, days, ends, 30)


def test_calibration_raises_on_non_finite_forecasts() -> None:
    r = residual_frame(2)
    q = pd.DataFrame(np.sort(r.to_numpy(), axis=1) + 0.5, index=r.index, columns=r.columns)
    shift = pd.DataFrame(np.nan, index=q.index, columns=q.columns)  # no shift: allowed
    pd.testing.assert_frame_equal(cm.calibrate(q, shift), q)
    q.iloc[0, 0] = np.nan
    with pytest.raises(ValueError, match="forecasts to calibrate"):
        cm.calibrate(q, shift)


def decision_inputs() -> tuple[pd.Series, dict[str, pd.DataFrame], pd.DataFrame, pd.Series]:
    idx = pd.date_range("2025-03-01", periods=48, freq="h", tz=TZ)
    levels = np.asarray(bl.QUANTILES)
    q = pd.DataFrame(np.tile(100 + 50 * levels, (len(idx), 1)), index=idx,
                     columns=list(bl.QUANTILES))
    y = pd.Series(120.0, index=idx)
    p = pd.DataFrame({"ptf": 2000.0, "imb_price_pos": 1900.0, "imb_price_neg": 2200.0,
                      "rate": 40.0, "system_status": "surplus"}, index=idx)
    p["c_short"], p["c_surplus"] = p["imb_price_neg"] - p["ptf"], p["ptf"] - p["imb_price_pos"]
    return y, {"uncal": q, "cal": q.copy()}, p, pd.Series(1 / 3, index=idx)


def test_decision_raises_on_non_finite_forecasts_target_or_tau() -> None:
    y, q, p, tau = decision_inputs()
    h, _ = sim.simulate(y, q, p, tau)
    assert np.isfinite(h["cost_tau_cal"]).all()
    bad_q = {"uncal": q["uncal"], "cal": q["cal"].copy()}
    bad_q["cal"].iloc[5, 3] = np.inf
    with pytest.raises(ValueError, match=r"forecasts \(cal\)"):
        sim.simulate(y, bad_q, p, tau)
    with pytest.raises(ValueError, match=r"forecasts \(uncal\)"):
        sim.simulate(y, {"uncal": q["uncal"].iloc[1:], "cal": q["cal"]}, p, tau)  # missing hour
    y_bad = y.copy()
    y_bad.iloc[2] = np.nan
    with pytest.raises(ValueError, match="target"):
        sim.simulate(y_bad, q, p, tau)
    tau_bad = tau.copy()
    tau_bad.iloc[7] = np.nan
    with pytest.raises(ValueError, match="estimated tau"):
        sim.simulate(y, q, p, tau_bad)


def test_decision_raises_on_non_finite_cost() -> None:
    y, q, p, tau = decision_inputs()
    p.loc[p.index[4], "imb_price_neg"] = np.nan
    with pytest.raises(ValueError, match="cost"):
        sim.simulate(y, q, p, tau)
