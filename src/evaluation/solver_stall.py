"""Stall rule of the linear QR solver (D-51) on the levels where it matters. No network.

Usage:
    python -m src.evaluation.solver_stall

Levels (linear QR wind B):
    - every level of reports/test/deviation_1/exact_reference.csv: not converged at the limit
      100 in the 2026 retraining (Deviation 1 of docs/TEST_PLAN.md; main run and weather run
      D-1 00 UTC);
    - 2025 (validation run of src/evaluation/run_test.py), block 2024-11, level 0.75: the only
      fit whose status changed when the stall window was 20 iterations (found by
      src/evaluation/reproduce_preregistered.py; the window was then set to 30).
Each level is fitted with the limit 100 three times: with the stall rule (window STALL_ITER,
the current default), with the window FIRST_WINDOW that was tried first, and without the rule
(window larger than the limit: the solver of the pre-registered runs). Reported: status,
iterations and relative gaps, the last iteration at which the smallest relative gap so far fell
by more than the stall tolerance, and the largest absolute differences between the fit with
the stall rule and the fit without it (coefficients, check loss, predictions on the rows the
model forecasts in MWh). Output: reports/test/code_safety/solver_stall.csv.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.decision import sensitivity as ds
from src.evaluation import run_test as rt
from src.evaluation.deviation_1 import OUT_DIR as DEV_DIR
from src.evaluation.reproduce_preregistered import OUT_DIR
from src.features import build_features as bf
from src.features.info_set import MAIN_RUN
from src.models import calibration as cm
from src.models import quantile_regression as qr
from src.models import run_baselines as rb
from src.models import run_linear_quantile as rl

RUN_LABELS = {MAIN_RUN: "main", ds.SENSITIVITY_RUN: "weather run D-1 00 UTC"}
NO_STALL = 10**6
FIRST_WINDOW = 20
EXTRA = [("validation", MAIN_RUN, "2024-11", 0.75)]


def last_improvement(trace: list[float]) -> int:
    """Last iteration at which the smallest relative gap so far fell by more than STALL_TOL
    (relative); trace[0] is the start value."""
    best, last = trace[0], 0
    for k, g in enumerate(trace[1:], start=1):
        if g < best - qr.STALL_TOL * abs(best):
            last = k
        best = min(best, g)
    return last


def folds(period_name: str, run: str
          ) -> tuple[pd.DataFrame, dict[str, tuple[np.ndarray, pd.DataFrame]]]:
    """Training rows of linear QR wind B and, per block (and the fixed model), the training
    mask and the rows it forecasts, as in run_calibration.out_of_sample_raw."""
    period = rt.PERIODS[period_name]
    master, runs, gaps = bf.load_inputs(run=run, test=period.test)
    table = bf.build(master, "wind", runs, gaps, last=period.last_day)
    base = rb.baseline_forecasts(master, "wind", gaps, 0.10, period.days)
    ok = rl.track_rows(table, "wind", "B")
    end = base["train_end"]
    train = table[ok & table["target_norm"].notna() & (table.index < end)]
    before = table[ok & (table.index < end)]
    out = {"fixed": (np.ones(len(train), dtype=bool), table[ok & (table.index >= end)])}
    for start, stop, mask in cm.block_folds(train.index):
        out[start.strftime("%Y-%m")] = (mask, before[(before.index >= start)
                                                     & (before.index < stop)])
    return train, out


def level_row(X: np.ndarray, y: np.ndarray, Xp: np.ndarray, cap: np.ndarray, tau: float
              ) -> dict[str, object]:
    new = qr.fit(X, y, tau)
    first = qr.fit(X, y, tau, stall_iter=FIRST_WINDOW)
    trace: list[float] = []
    pre = qr.fit(X, y, tau, stall_iter=NO_STALL, trace=trace)
    d = np.abs(Xp @ new.coef - Xp @ pre.coef) * cap
    return {"status_stall_rule": new.status, "iterations_stall_rule": new.iterations,
            f"status_window_{FIRST_WINDOW}": first.status,
            f"iterations_window_{FIRST_WINDOW}": first.iterations,
            "status_without_stall_rule": pre.status,
            "iterations_without_stall_rule": pre.iterations,
            "last_gap_improvement_iteration": last_improvement(trace),
            "relative_gap_stall_rule": new.relative_gap,
            "relative_gap_without_stall_rule": pre.relative_gap,
            "max_abs_coef_diff": float(np.abs(new.coef - pre.coef).max()),
            "abs_diff_check_loss": abs(qr.check_loss(y, X @ new.coef, tau)
                                       - qr.check_loss(y, X @ pre.coef, tau)),
            "max_abs_pred_diff_mwh": float(np.nanmax(d)), "predicted_rows": len(Xp)}


def main() -> int:
    e = pd.read_csv(DEV_DIR / "exact_reference.csv")
    n_main = int(pd.read_csv(DEV_DIR / "convergence.csv").query(
        "limit == 100 and config == 'main' and case == 'wind' and track == 'B'")
        ["levels_not_converged"].iloc[0])
    runs = [MAIN_RUN] * n_main + [ds.SENSITIVITY_RUN] * (len(e) - n_main)
    jobs = [("test", run, str(b), float(lv)) for run, b, lv in zip(
        runs, e["block"], e["level"], strict=True)] + EXTRA
    rows, cache = [], {}
    for period_name, run, block, tau in jobs:
        if (period_name, run) not in cache:
            cache[(period_name, run)] = folds(period_name, run)
        train, fold = cache[(period_name, run)]
        mask, pred_rows = fold[block]
        fit_rows = train[mask]
        stats = rl.fit_stats(fit_rows, rl.columns("wind", rl.TRACKS["B"][0]))
        X, _ = rl.design(fit_rows, stats)
        Xp, _ = rl.design(pred_rows, stats)
        rows.append({"period": rt.PERIODS[period_name].label, "config": RUN_LABELS[run],
                     "block": block, "level": tau,
                     **level_row(X, fit_rows["target_norm"].to_numpy(), Xp,
                                 pred_rows["capacity_target"].to_numpy(), tau)})
        print(rows[-1], flush=True)
    t = pd.DataFrame(rows).assign(stall_window=qr.STALL_ITER, stall_tol=qr.STALL_TOL)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t.to_csv(OUT_DIR / "solver_stall.csv", index=False, float_format="%.6g")
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        print(t.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
