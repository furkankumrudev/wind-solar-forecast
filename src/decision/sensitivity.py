"""Sensitivity analyses of the decision result on the validation year 2025 (D-46). No network.

Usage:
    python -m src.decision.sensitivity

Result per model: cost of the calibrated tau bid (tau_cal) minus cost of the uncalibrated
median bid (median_uncal), reduction 1 - tau_cal / median_uncal and 95 percent paired
bootstrap intervals over delivery days (blocks of 1 day, main; 7 days, sensitivity), as in
src/decision/simulate.py. Models: LightGBM and linear quantile regression, wind and solar,
track B (main) and A long. The main choices are not changed; only one setting is varied at a
time:
    tau_window:    window of the tau estimate 7, 14, 30 (main) or 60 days (D-46);
    weather_run:   track B with the weather of the run D-1 00 UTC instead of D-2 12 UTC (D-24);
                   the gap days of that run are removed (D-26); track A does not use weather;
    daytime_share: solar daytime threshold 5, 10 (main) or 20 percent of the monthly peak
                   (D-20), for training, calibration residuals and evaluation.
Models are refit where the inputs change (weather run, daytime threshold): linear models are
refit; LightGBM keeps the setting and trees per level of reports/models/lightgbm/
chosen_params.csv (no new tuning). Calibration: blocked cross-prediction as in
run_calibration, with the window and pooling chosen for the model in the main run
(recommendation.csv of run_calibration). Checks: the main settings computed here are compared
with reports/decision/bootstrap.csv. The test year 2026 is not read (D-38).
Outputs: reports/decision/sensitivity/ (CSV).
"""

from __future__ import annotations

import time
from pathlib import Path

import pandas as pd

from src.data.audit_kgup_eak import DAYTIME_SHARE
from src.decision import costs as dc
from src.decision import simulate as sim
from src.features import build_features as bf
from src.features.info_set import MAIN_RUN
from src.models import calibration as cm
from src.models import run_baselines as rb
from src.models import run_calibration as rc

OUT_DIR = Path("reports/decision/sensitivity")
FAMILIES = ("lightgbm", "linear")
TRACKS = ("B", "A")
TAU_WINDOWS = (7, 14, 30, 60)
SENSITIVITY_RUN = "d1_00z"
DAYTIME_SHARES = (0.05, 0.10, 0.20)
ARM, AGAINST = "tau_cal", "median_uncal"


def main_choice(family: str, case: str, track: str) -> tuple[int, int]:
    """Calibration window and pooling chosen for the model in the main run (D-41)."""
    r = pd.read_csv(rc.OUT_DIRS[family] / "recommendation.csv")
    r = r[(r["case"] == case) & (r["track"] == track) & (r["source"] == "crossfit")].iloc[0]
    return int(r["window_days"]), int(r["pool_hours"])


def calibrated(table: pd.DataFrame, base: dict[str, object], case: str, family: str,
               tracks: tuple[str, ...]) -> dict[str, tuple]:
    """Per track: target, uncalibrated and calibrated quantiles in MWh on the hours common to
    `tracks` (as run_calibration), with the main window choice of the model."""
    oos = {t: rc.out_of_sample(table, case, t, base["train_end"], family)[0] for t in tracks}
    common = base["ev"]
    for q in oos.values():
        common = common.intersection(q.index)
    y, cy = base["y"].reindex(common), base["cy"].reindex(common)
    days = common.normalize().unique()
    ends = cm.window_end(days, case)
    usable = table["evaluate"] & table["target_norm"].notna()
    out = {}
    for t, q in oos.items():
        keep = usable.reindex(q.index, fill_value=False).to_numpy()
        res = q[keep].rsub(table["target_norm"].reindex(q.index)[keep], axis=0)
        window, pool = main_choice(family, case, t)
        sh, _ = cm.shifts(res, days, ends, window, pool)
        q_target = q.reindex(common)
        out[t] = (y, q_target.mul(cy, axis=0), cm.calibrate(q_target, sh).mul(cy, axis=0),
                  window, pool)
    return out


def result(y: pd.Series, uncal: pd.DataFrame, cal: pd.DataFrame, p: pd.DataFrame,
           tau_window: int = dc.TAU_WINDOW_DAYS) -> dict[str, float]:
    """tau_cal against median_uncal: totals and paired bootstrap (1-day and 7-day blocks)."""
    tau_hat, _, _ = dc.estimate_tau(p["c_short"], p["c_surplus"], y.index, tau_window)
    h, _ = sim.simulate(y, {"uncal": uncal, "cal": cal}, p, tau_hat)
    daily = sim.daily_costs(h)
    b1, b7 = (sim.paired_bootstrap(daily[ARM], daily[AGAINST], k) for k in sim.BLOCK_DAYS)
    return {"hours": len(h), "days": b1["days"], "tau_hat_missing_hours": int(tau_hat.isna().sum()),
            "cost_median_uncal_tl": float(daily[AGAINST].sum()),
            "cost_tau_cal_tl": float(daily[ARM].sum()), "diff_tl": b1["diff_tl"],
            "diff_tl_ci_low": b1["diff_tl_ci_low"], "diff_tl_ci_high": b1["diff_tl_ci_high"],
            "reduction": b1["reduction"], "reduction_ci_low": b1["reduction_ci_low"],
            "reduction_ci_high": b1["reduction_ci_high"],
            "reduction_ci_low_7d": b7["reduction_ci_low"],
            "reduction_ci_high_7d": b7["reduction_ci_high"]}


def tau_window_rows(p: pd.DataFrame) -> list[dict]:
    rows = []
    for family in FAMILIES:
        for case in bf.CASES:
            for track in TRACKS:
                y, uncal, cal, meta = sim.load_forecasts(family, case, track)
                for w in TAU_WINDOWS:
                    rows.append({"analysis": "tau_window", "setting": f"{w} days",
                                 "main": w == dc.TAU_WINDOW_DAYS, "family": family, "case": case,
                                 "track": track, "cal_window_days": meta["window_days"],
                                 "cal_pool_hours": meta["pool_hours"],
                                 **result(y, uncal, cal, p, w)})
    return rows


def weather_run_rows(p: pd.DataFrame) -> list[dict]:
    master, runs, gap_days = bf.load_inputs(run=SENSITIVITY_RUN)
    rows = []
    for case in bf.CASES:
        table = bf.build(master, case, runs, gap_days)
        base = rb.baseline_forecasts(master, case, gap_days)
        for family in FAMILIES:
            y, uncal, cal, w, pool = calibrated(table, base, case, family, ("B",))["B"]
            rows.append({"analysis": "weather_run", "setting": "D-1 00 UTC", "main": False,
                         "family": family, "case": case, "track": "B", "cal_window_days": w,
                         "cal_pool_hours": pool, "gap_days_removed": len(gap_days),
                         **result(y, uncal, cal, p)})
    return rows


def daytime_rows(p: pd.DataFrame) -> list[dict]:
    master, runs, gap_days = bf.load_inputs()
    rows = []
    for share in DAYTIME_SHARES:
        table = bf.build(master, "solar", runs, gap_days, daytime_share=share)
        base = rb.baseline_forecasts(master, "solar", gap_days, daytime_share=share)
        for family in FAMILIES:
            out = calibrated(table, base, "solar", family, rc.CALIBRATED)
            for track in TRACKS:
                y, uncal, cal, w, pool = out[track]
                rows.append({"analysis": "daytime_share", "setting": f"{share:.0%}",
                             "main": share == DAYTIME_SHARE, "family": family, "case": "solar",
                             "track": track, "cal_window_days": w, "cal_pool_hours": pool,
                             **result(y, uncal, cal, p)})
    return rows


def check_main(t: pd.DataFrame) -> pd.DataFrame:
    """Main settings computed here against reports/decision/bootstrap.csv (1-day blocks)."""
    ref = pd.read_csv(sim.OUT_DIR / "bootstrap.csv")
    ref = ref[(ref["arm"] == ARM) & (ref["against"] == AGAINST) & (ref["block_days"] == 1)]
    both = t[t["main"]].merge(ref, on=["family", "case", "track"], suffixes=("", "_ref"))
    both["abs_diff_tl"] = (both["diff_tl"] - both["diff_tl_ref"]).abs()
    both["abs_diff_ci_low"] = (both["reduction_ci_low"] - both["reduction_ci_low_ref"]).abs()
    return both[["analysis", "family", "case", "track", "abs_diff_tl", "abs_diff_ci_low"]]


def main() -> int:
    t0 = time.perf_counter()
    p = sim.load_prices()
    p["rate"], _ = sim.eur_rate(p)
    rows = tau_window_rows(p)
    print(f"tau windows done: {time.perf_counter() - t0:.1f} s", flush=True)
    rows += weather_run_rows(p)
    print(f"weather run done: {time.perf_counter() - t0:.1f} s", flush=True)
    rows += daytime_rows(p)
    print(f"daytime done: {time.perf_counter() - t0:.1f} s", flush=True)
    t = pd.DataFrame(rows)
    t["main_weather_run"] = MAIN_RUN
    checks = check_main(t)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t.to_csv(OUT_DIR / "sensitivity.csv", index=False, float_format="%.6g")
    checks.to_csv(OUT_DIR / "checks.csv", index=False, float_format="%.6g")
    with pd.option_context("display.width", 250, "display.max_columns", 30,
                           "display.max_rows", 300):
        cols = ["analysis", "setting", "family", "case", "track", "hours", "diff_tl",
                "diff_tl_ci_low", "diff_tl_ci_high", "reduction", "reduction_ci_low",
                "reduction_ci_high", "reduction_ci_low_7d", "reduction_ci_high_7d"]
        print(t[cols].to_string(index=False))
        print(checks.to_string(index=False))
    print(f"total seconds: {time.perf_counter() - t0:.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
