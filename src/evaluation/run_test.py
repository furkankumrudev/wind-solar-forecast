"""Single test run on 2026 by docs/TEST_PLAN.md, and the same pipeline on the validation year
2025 for the side-by-side tables (D-37, D-38, D-45). No network.

Usage:
    python -m src.evaluation.run_test --period validation   # 2025; reads no 2026 data
    python -m src.evaluation.run_test --period test         # 2026; run once (D-38)
    python -m src.evaluation.run_test --combine             # side-by-side tables and figures

Procedure (TEST_PLAN section 4): every model (linear QR and LightGBM, tracks A long and B, wind
and solar) is fitted on all rows before the origin of the first evaluated day (for the solar
target before its uevm cutoff): for the test, training plus validation data (D-37). LightGBM
keeps the setting and trees per level of reports/models/lightgbm/chosen_params.csv.
Calibration residuals: blocked cross-prediction with monthly blocks before the end of training,
the fixed model afterwards (run_calibration.out_of_sample). Calibration windows are frozen
(FROZEN, TEST_PLAN section 3) and are never replaced by the uncalibrated model. Decision: D-46
with the tau window of 30 days, all arms. Evaluated hours: the baseline hours of the period
(D-26 gap days removed) where every model has a forecast. Sensitivity analyses: tau window 7,
14, 60 days; weather run D-1 00 UTC (track B); solar daytime threshold 5 and 20 percent.
Outputs: reports/test/validation_2025/ and reports/test/test_2026/ (long tables, one per
period), reports/test/ (side-by-side tables and figures from --combine).
"""

from __future__ import annotations

import argparse
import time
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.data import eda
from src.data.fetch_epias import TZ
from src.decision import costs as dc
from src.decision import sensitivity as ds
from src.decision import simulate as sim
from src.evaluation import reliability as rel
from src.features import build_features as bf
from src.models import calibration as cm
from src.models import quantile_regression as qr
from src.models import run_baselines as rb
from src.models import run_calibration as rc
from src.models import run_linear_quantile as rl

OUT_DIR = Path("reports/test")
FAMILIES = ("lightgbm", "linear")
TRACKS = ("B", "A")
CASES = ("wind", "solar")
FAMILY_LABELS = {"lightgbm": "LightGBM", "linear": "linear QR"}
TRACK_LABELS = {"A": "A long", "B": "B"}
# frozen calibration windows (TEST_PLAN section 3, D-41, D-48): (kind, rolling days, pool)
FROZEN = {("linear", "wind", "A"): ("rolling", 60, 1), ("linear", "wind", "B"): ("rolling", 180, 1),
          ("lightgbm", "wind", "A"): ("rolling", 60, 1),
          ("lightgbm", "wind", "B"): ("rolling", 180, 1),
          ("linear", "solar", "A"): ("seasonal", 0, 0),
          ("linear", "solar", "B"): ("seasonal", 0, 0),
          ("lightgbm", "solar", "A"): ("union", 30, 0),
          ("lightgbm", "solar", "B"): ("seasonal", 0, 0)}
SEASONAL_DIR = Path("reports/models/calibration_solar_seasonal")
TAU_WINDOWS = (7, 14, 60)
DAYTIME_SHARES = (0.05, 0.20)


@dataclass(frozen=True)
class Period:
    name: str
    label: str
    days: tuple[pd.Timestamp, pd.Timestamp]
    last_day: str
    test: bool
    prices: tuple[pd.Timestamp, pd.Timestamp]
    out: Path


PERIODS = {
    "validation": Period("validation", "2025 (validation)", rb.VALIDATION, bf.LAST_DAY, False,
                         (pd.Timestamp("2024-11-01", tz=TZ), pd.Timestamp("2026-01-01", tz=TZ)),
                         OUT_DIR / "validation_2025"),
    "test": Period("test", "2026 (test)", rb.TEST, bf.TEST_LAST_DAY, True,
                   (pd.Timestamp("2025-11-01", tz=TZ), pd.Timestamp("2026-10-01", tz=TZ)),
                   OUT_DIR / "test_2026"),
}


# ---------------------------------------------------------------- frozen windows


def check_frozen() -> pd.DataFrame:
    """FROZEN against the choice files written on 2025."""
    rows = []
    for (family, case, track), (kind, w, p) in FROZEN.items():
        if case == "wind":
            r = pd.read_csv(rc.OUT_DIRS[family] / "recommendation.csv")
            r = r[(r["case"] == case) & (r["track"] == track)
                  & (r["source"] == "crossfit")].iloc[0]
            got = ("rolling", int(r["window_days"]), int(r["pool_hours"]))
        else:
            r = pd.read_csv(SEASONAL_DIR / "recommendation.csv")
            r = r[(r["family"] == family) & (r["track"] == track)].iloc[0]
            got = (r["best_new_variant"], int(r["best_new_window_days"]),
                   int(r["best_new_pool_hours"]))
        rows.append({"family": family, "case": case, "track": track, "kind": kind,
                     "window_days": w, "pool_hours": p, "matches_2025_choice": got == (kind, w, p)})
    t = pd.DataFrame(rows)
    if not t["matches_2025_choice"].all():
        raise ValueError("frozen windows differ from the 2025 choice files")
    return t


def frozen_shifts(res: pd.DataFrame, days: pd.DatetimeIndex, case: str, kind: str, window: int,
                  pool: int) -> tuple[pd.DataFrame, pd.Series]:
    ends = cm.window_end(days, case)
    if kind == "rolling":
        return cm.shifts(res, days, ends, window, pool)
    intervals = [cm.seasonal_interval(days, ends, 45)]
    if kind == "union":
        end_num = cm.day_numbers(ends)
        intervals.append((end_num - (window - 1), end_num))
    return cm.shifts_intervals(res, days, intervals, pool)


# ---------------------------------------------------------------- forecasts


def forecasts(master: pd.DataFrame, runs: pd.DataFrame, gaps: set[str], case: str,
              period: Period, share: float = 0.10, tracks: tuple[str, ...] = TRACKS,
              families: tuple[str, ...] = FAMILIES, max_iter: int = qr.MAX_ITER
              ) -> dict[str, object]:
    """Uncalibrated and calibrated quantiles in MWh of every model on the common hours.
    `families` and `max_iter` (linear solver limit) other than the defaults only for
    Deviation 1 and the post-hoc diagnostics (docs/TEST_PLAN.md)."""
    table = bf.build(master, case, runs, gaps, last=period.last_day, daytime_share=share)
    base = rb.baseline_forecasts(master, case, gaps, share, period.days)
    fits = {(f, t): rc.out_of_sample_raw(table, case, t, base["train_end"], f,
                                         max_iter=max_iter)
            for f in families for t in tracks}
    common = base["ev"]
    for raw, _ in fits.values():
        common = common.intersection(raw.index)
    y, cy = base["y"].reindex(common), base["cy"].reindex(common)
    days = common.normalize().unique()
    usable = table["evaluate"] & table["target_norm"].notna()
    models, info = {}, []
    for (f, t), (raw, inf) in fits.items():
        q = pd.DataFrame(np.sort(raw.to_numpy(), axis=1), index=raw.index, columns=raw.columns)
        keep = usable.reindex(q.index, fill_value=False).to_numpy()
        res = q[keep].rsub(table["target_norm"].reindex(q.index)[keep], axis=0)
        kind, w, p = FROZEN[(f, case, t)]
        sh, n = frozen_shifts(res, days, case, kind, w, p)
        qt = q.reindex(common)
        models[(f, t)] = {"raw": raw.reindex(common), "uncal": qt.mul(cy, axis=0),
                          "cal": cm.calibrate(qt, sh).mul(cy, axis=0), "n": n.reindex(common),
                          "window": f"{kind} {w} d, pool {p}"}
        info.append(inf.assign(family=f, track=t))
    return {"y": y, "cy": cy, "base": base, "models": models, "common": common,
            "fit_info": pd.concat(info, ignore_index=True)}


def quality(fc: dict[str, object], case: str) -> tuple[list[dict], list[pd.DataFrame],
                                                       list[pd.DataFrame]]:
    """Forecast metrics, reliability per level and monthly coverage of every method."""
    y, cy, base, common = fc["y"], fc["cy"], fc["base"], fc["common"]
    methods: dict[str, tuple[pd.DataFrame, pd.DataFrame | None, pd.Series | None]] = {}
    for b in rb.BASELINES:
        _, q = rb.baseline_mwh(base, b, common)
        methods[b] = (q, rl.baseline_unsorted(base, b, common), None)
    for (f, t), m in fc["models"].items():
        methods[f"{f}_{t}_uncal"] = (m["uncal"], m["raw"], None)
        methods[f"{f}_{t}_cal"] = (m["cal"], None, m["n"])
    rows, rels, months = [], [], []
    for name, (q, raw, n) in methods.items():
        r = rel.reliability(y, q)
        rows.append({"case": case, "method": name, **rb.metrics(y, q[0.5], q, cy),
                     "reliability_mad": rel.mean_abs_deviation(r),
                     "crossing_share_before_sort": rel.crossing_share(raw)
                     if raw is not None else np.nan,
                     "share_hours_calibrated": float((n > 0).mean()) if n is not None
                     else np.nan,
                     "residuals_min": int(n.min()) if n is not None else np.nan,
                     "mean_target_mwh": y.mean()})
        rels.append(r.assign(case=case, method=name))
        for month, idx in y.groupby(y.index.month).groups.items():
            mq = q.loc[idx]
            mm = rb.metrics(y.loc[idx], mq[0.5], mq, cy.loc[idx])
            months.append(pd.DataFrame([{"case": case, "method": name, "month": month,
                                         "hours": mm["hours"], "coverage_80": mm["coverage_80"],
                                         "coverage_90": mm["coverage_90"],
                                         "pinball_mwh": mm["pinball_mwh"]}]))
    return rows, rels, months


# ---------------------------------------------------------------- decision


def category(lo: float, hi: float) -> str:
    """Reading rule of TEST_PLAN 2.1 (positive reduction = the hypothesis direction)."""
    if lo > 0:
        return "supported"
    if hi < 0:
        return "contradicted"
    return "no clear difference"


def role(family: str, case: str, track: str, kind: str) -> str:
    if family == "linear":
        return "secondary_4_linear"
    if case == "solar":
        return "secondary_3_solar"
    if kind == "B_vs_A":
        return "secondary_2_weather"
    if track == "B" and kind == "tau_cal_vs_median_uncal":
        return "primary"
    if track == "B" and kind == "tau_cal_vs_tau_uncal":
        return "secondary_1_calibration"
    return "additional"


def comparisons(boot: pd.DataFrame, mc: pd.DataFrame) -> pd.DataFrame:
    """Primary and secondary comparisons with the reading rule for 1-day and 7-day blocks."""
    rows = []
    sel = [("tau_cal", "median_uncal", "tau_cal_vs_median_uncal"),
           ("tau_cal", "tau_uncal", "tau_cal_vs_tau_uncal")]
    for (family, case, track), g in boot.groupby(["family", "case", "track"], sort=False):
        for arm, against, kind in sel:
            s = g[(g["arm"] == arm) & (g["against"] == against)].set_index("block_days")
            rows.append(_comparison_row(family, case, track, kind, s))
    for (family, case), g in mc[mc["arm"] == "tau_cal"].groupby(["family", "case"], sort=False):
        rows.append(_comparison_row(family, case, "B vs A long", "B_vs_A",
                                    g.set_index("block_days")))
    return pd.DataFrame(rows)


def _comparison_row(family: str, case: str, track: str, kind: str, s: pd.DataFrame) -> dict:
    one, seven = s.loc[1], s.loc[7]
    c1 = category(one["reduction_ci_low"], one["reduction_ci_high"])
    c7 = category(seven["reduction_ci_low"], seven["reduction_ci_high"])
    return {"role": role(family, case, track.split()[0], kind), "family": family, "case": case,
            "track": track, "comparison": kind, "days": int(one["days"]),
            "diff_tl": one["diff_tl"], "diff_tl_ci_low": one["diff_tl_ci_low"],
            "diff_tl_ci_high": one["diff_tl_ci_high"], "reduction": one["reduction"],
            "reduction_ci_low_1d": one["reduction_ci_low"],
            "reduction_ci_high_1d": one["reduction_ci_high"],
            "reduction_ci_low_7d": seven["reduction_ci_low"],
            "reduction_ci_high_7d": seven["reduction_ci_high"], "category_1d": c1,
            "category_7d": c7, "fragile": c1 != c7}


def decision(fcs: dict[str, dict], p: pd.DataFrame) -> tuple[dict[str, pd.DataFrame], dict]:
    out: dict[str, list[pd.DataFrame]] = {}
    hours, check_rows = {}, []
    for case, fc in fcs.items():
        y = fc["y"]
        tau_hat, tau_flag, _ = dc.estimate_tau(p["c_short"], p["c_surplus"], y.index)
        for (family, track), m in fc["models"].items():
            h, checks = sim.simulate(y, {"uncal": m["uncal"], "cal": m["cal"]}, p, tau_hat)
            hours[(family, case, track)] = h
            key = {"family": family, "case": case, "track": track, "cal_window": m["window"]}
            out.setdefault("totals", []).append(sim.totals(h).assign(**key))
            out.setdefault("bootstrap", []).append(sim.bootstrap(h).assign(**key))
            out.setdefault("monthly", []).append(
                sim.breakdown(h, pd.Series(h.index.month, index=h.index), "month").assign(**key))
            out.setdefault("system_status", []).append(
                sim.breakdown(h, h["system_status"], "system_status").assign(**key))
            check_rows.append({**key, **checks, **sim.price_counts(h, p), "hours": len(h),
                               "days": int(h.index.normalize().nunique()),
                               "hours_tau_hat_missing": int(tau_hat.isna().sum()),
                               **{f"tau_hat_{k}": int(v)
                                  for k, v in tau_flag.value_counts().items()},
                               **{f"tau_oracle_{k}": int(v)
                                  for k, v in h["oracle_flag"].value_counts().items()},
                               "days_without_eur_rate": int(h["rate"].isna().sum() // 24)})
        h = hours[("lightgbm", case, "B")]
        out.setdefault("tau_summary", []).append(
            h[["tau_hat", "tau_oracle"]].describe(percentiles=[0.05, 0.25, 0.5, 0.75, 0.95])
            .T.rename_axis("tau").reset_index().assign(case=case))
        out.setdefault("tau_by_hour", []).append(
            h.groupby(h.index.hour)[["tau_hat", "tau_oracle"]].mean().rename_axis("hour")
            .reset_index().assign(case=case))
    tables = {k: pd.concat(v, ignore_index=True) for k, v in out.items()}
    tables["checks"] = pd.DataFrame(check_rows)
    tables["model_comparison"] = sim.model_comparison(hours)
    tables["comparisons"] = comparisons(tables["bootstrap"], tables["model_comparison"])
    return tables, hours


# ---------------------------------------------------------------- sensitivity


def sensitivity(fcs: dict[str, dict], p: pd.DataFrame, period: Period) -> pd.DataFrame:
    rows = []

    def add(analysis: str, setting: str, main: bool, case: str, fc: dict, window: int = 30
            ) -> None:
        for (family, track), m in fc["models"].items():
            rows.append({"analysis": analysis, "setting": setting, "main": main,
                         "family": family, "case": case, "track": track,
                         **ds.result(fc["y"], m["uncal"], m["cal"], p, window)})

    for case, fc in fcs.items():
        for w in (*TAU_WINDOWS, dc.TAU_WINDOW_DAYS):
            add("tau_window", f"{w} days", w == dc.TAU_WINDOW_DAYS, case, fc, w)
        add("weather_run", "D-2 12 UTC", True, case, {"y": fc["y"], "models": {
            k: v for k, v in fc["models"].items() if k[1] == "B"}})
    master, runs, gaps = bf.load_inputs(run=ds.SENSITIVITY_RUN, test=period.test)
    for case in CASES:
        add("weather_run", "D-1 00 UTC", False, case,
            forecasts(master, runs, gaps, case, period, tracks=("B",)))
    master, runs, gaps = bf.load_inputs(test=period.test)
    add("daytime_share", "10%", True, "solar", fcs["solar"])
    for share in DAYTIME_SHARES:
        add("daytime_share", f"{share:.0%}", False, "solar",
            forecasts(master, runs, gaps, "solar", period, share=share))
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- one period


def run_period(period: Period) -> None:
    t0 = time.perf_counter()
    frozen = check_frozen()
    master, runs, gaps = bf.load_inputs(test=period.test)
    fcs, q_rows, rels, months, infos = {}, [], [], [], []
    for case in CASES:
        fcs[case] = forecasts(master, runs, gaps, case, period)
        r, rl_, mo = quality(fcs[case], case)
        q_rows += r
        rels += rl_
        months += mo
        infos.append(fcs[case]["fit_info"].assign(case=case))
        print(f"{case} forecasts: {time.perf_counter() - t0:.0f} s", flush=True)
    p = sim.load_prices(*period.prices)
    p["rate"], _ = sim.eur_rate(p)
    tables, _ = decision(fcs, p)
    tables.update({"forecast_quality": pd.DataFrame(q_rows),
                   "reliability": pd.concat(rels, ignore_index=True),
                   "monthly_coverage": pd.concat(months, ignore_index=True),
                   "fit_info": pd.concat(infos, ignore_index=True), "frozen_windows": frozen})
    print(f"decision: {time.perf_counter() - t0:.0f} s", flush=True)
    tables["sensitivity"] = sensitivity(fcs, p, period)
    tables["run_info"] = pd.DataFrame([{
        "period": period.name, "first_day": str(period.days[0].date()),
        "last_day": str(period.days[1].date()), "wind_hours": len(fcs["wind"]["common"]),
        "solar_hours": len(fcs["solar"]["common"]),
        "wind_days": fcs["wind"]["common"].normalize().nunique(),
        "solar_days": fcs["solar"]["common"].normalize().nunique(),
        "gap_days_in_period": int(pd.Series(sorted(gaps)).between(
            str(period.days[0].date()), str(period.days[1].date())).sum()),
        "seconds": round(time.perf_counter() - t0, 1)}])
    period.out.mkdir(parents=True, exist_ok=True)
    for key, t in tables.items():
        t.to_csv(period.out / f"{key}.csv", index=False, float_format="%.6g")
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        print(tables["run_info"].T.to_string())
        print(tables["comparisons"].to_string(index=False))


# ---------------------------------------------------------------- combine


def load(period: str, name: str) -> pd.DataFrame:
    return pd.read_csv(PERIODS[period].out / f"{name}.csv").assign(period=PERIODS[period].label)


def side_by_side(name: str, keys: list[str], values: list[str]) -> pd.DataFrame:
    v, t = load("validation", name), load("test", name)
    out = v[keys + values].merge(t[keys + values], on=keys, how="outer",
                                 suffixes=("_2025", "_2026"))
    return out


def combine() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    qcols = ["hours", "mae_mwh", "rmse_mwh", "pinball_mwh", "coverage_80", "width_80_mwh",
             "coverage_90", "width_90_mwh", "reliability_mad", "crossing_share_before_sort",
             "share_hours_calibrated"]
    tables = {
        "forecast_quality": side_by_side("forecast_quality", ["case", "method"], qcols),
        "reliability": side_by_side("reliability", ["case", "method", "level"],
                                    ["observed_share_below", "deviation"]),
        "comparisons": side_by_side(
            "comparisons", ["role", "family", "case", "track", "comparison"],
            ["days", "diff_tl", "diff_tl_ci_low", "diff_tl_ci_high", "reduction",
             "reduction_ci_low_1d", "reduction_ci_high_1d", "reduction_ci_low_7d",
             "reduction_ci_high_7d", "category_1d", "category_7d", "fragile"]),
        "decision_totals": side_by_side(
            "totals", ["family", "case", "track", "arm"],
            ["hours", "total_cost_tl", "total_cost_eur", "cost_per_mwh_tl",
             "cost_share_of_ptf_revenue", "reduction_vs_median_uncal", "share_hours_tau_clipped",
             "hours_bid_set_to_zero"]),
        "bootstrap": side_by_side(
            "bootstrap", ["family", "case", "track", "arm", "against", "block_days"],
            ["days", "diff_tl", "diff_tl_ci_low", "diff_tl_ci_high", "reduction",
             "reduction_ci_low", "reduction_ci_high"]),
        "model_comparison": side_by_side(
            "model_comparison", ["family", "case", "arm", "block_days"],
            ["hours", "cost_A_tl", "cost_B_tl", "diff_tl", "reduction", "reduction_ci_low",
             "reduction_ci_high"]),
        "system_status": side_by_side(
            "system_status", ["family", "case", "track", "system_status", "arm"],
            ["hours", "total_cost_tl", "diff_vs_median_uncal_tl", "reduction_vs_median_uncal"]),
        "tau_summary": side_by_side("tau_summary", ["case", "tau"],
                                    ["mean", "5%", "25%", "50%", "75%", "95%"]),
        "sensitivity": side_by_side(
            "sensitivity", ["analysis", "setting", "family", "case", "track"],
            ["main", "hours", "diff_tl", "diff_tl_ci_low", "diff_tl_ci_high", "reduction",
             "reduction_ci_low", "reduction_ci_high", "reduction_ci_low_7d",
             "reduction_ci_high_7d"]),
        "checks": pd.concat([load("validation", "checks"), load("test", "checks")],
                            ignore_index=True),
        "monthly": pd.concat([load("validation", "monthly"), load("test", "monthly")],
                             ignore_index=True),
        "monthly_coverage": pd.concat([load("validation", "monthly_coverage"),
                                       load("test", "monthly_coverage")], ignore_index=True),
        "run_info": pd.concat([load("validation", "run_info"), load("test", "run_info")],
                              ignore_index=True),
    }
    for key, t in tables.items():
        t.to_csv(OUT_DIR / f"{key}.csv", index=False, float_format="%.6g")
    pinball_plot(tables["forecast_quality"])
    reliability_plot(load("test", "reliability"))
    coverage_plot(load("test", "monthly_coverage"))
    reduction_plot(tables["bootstrap"])
    monthly_plot(load("test", "monthly"))
    track_plot(tables["model_comparison"])
    tau_plot(load("test", "tau_by_hour"), load("validation", "tau_by_hour"))
    reproduction().to_csv(OUT_DIR / "validation_reproduction.csv", index=False,
                          float_format="%.6g")


def reproduction() -> pd.DataFrame:
    """Validation rerun of this script against the 2025 result files: decision totals (wind:
    reports/decision; solar: reports/decision/solar_seasonal) and uncalibrated pinball losses
    (reports/models/lightgbm/comparison.csv)."""
    v = pd.read_csv(PERIODS["validation"].out / "totals.csv")
    ref = pd.concat([pd.read_csv(sim.OUT_DIR / "totals.csv").query("case == 'wind'"),
                     pd.read_csv(sim.OUT_DIR / "solar_seasonal" / "totals.csv")])
    m = v.merge(ref, on=["family", "case", "track", "arm"], suffixes=("", "_ref"))
    rows = [{"item": "decision total cost (TL), all arms and models", "compared": len(m),
             "max_abs_diff": float((m["total_cost_tl"] - m["total_cost_tl_ref"]).abs().max()),
             "max_rel_diff": float(((m["total_cost_tl"] - m["total_cost_tl_ref"])
                                    / m["total_cost_tl_ref"]).abs().max())}]
    q = pd.read_csv(PERIODS["validation"].out / "forecast_quality.csv")
    c = pd.read_csv(Path("reports/models/lightgbm/comparison.csv"))
    names = {f"{f}_{t}_uncal": ("lightgbm_" if f == "lightgbm" else "linear_qr_") + t
             for f, t in MODEL_KEYS}
    names.update({b: b for b in rb.BASELINES})
    q = q[q["method"].isin(names)].assign(ref_method=lambda d: d["method"].map(names))
    mq = q.merge(c, left_on=["case", "ref_method"], right_on=["case", "method"],
                 suffixes=("", "_ref"))
    rows.append({"item": "pinball loss (MWh), baselines and uncalibrated models",
                 "compared": len(mq),
                 "max_abs_diff": float((mq["pinball_mwh"] - mq["pinball_mwh_ref"]).abs().max()),
                 "max_rel_diff": float(((mq["pinball_mwh"] - mq["pinball_mwh_ref"])
                                        / mq["pinball_mwh_ref"]).abs().max())})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- figures

MODEL_KEYS = [(f, t) for f in FAMILIES for t in TRACKS]


def pinball_plot(q: pd.DataFrame) -> None:
    methods = [*rb.BASELINES, *[f"{f}_{t}_{c}" for f, t in MODEL_KEYS for c in ("uncal", "cal")]]
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.4))
    for ax, case in zip(axes, CASES, strict=True):
        g = q[q["case"] == case].set_index("method").loc[methods[::-1]]
        yy = np.arange(len(g))
        ax.barh(yy + 0.2, g["pinball_mwh_2025"], height=0.38, color=eda.SERIES[0],
                label="2025 (validation)")
        ax.barh(yy - 0.2, g["pinball_mwh_2026"], height=0.38, color=eda.SERIES[1],
                label="2026 (test)")
        ax.set_yticks(yy, g.index)
        eda.style(ax, f"{case}: pinball loss", "Pinball loss (MWh)", "")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=9, ncol=2, loc="lower center")
    eda.save(fig, "pinball_by_method.png", OUT_DIR, rect=(0, 0.05, 1, 1))


def reliability_plot(r: pd.DataFrame) -> None:
    fig, axes = plt.subplots(2, 4, figsize=(16, 7), sharex=True, sharey=True)
    for i, case in enumerate(CASES):
        for j, (f, t) in enumerate(MODEL_KEYS):
            ax = axes[i, j]
            ax.axhline(0, color=eda.INK_2, linewidth=1, linestyle="--")
            for k, c in enumerate(("uncal", "cal")):
                s = r[(r["case"] == case) & (r["method"] == f"{f}_{t}_{c}")]
                ax.plot(s["level"], s["deviation"], color=eda.SERIES[k], linewidth=2,
                        marker="o", markersize=3, label="uncalibrated" if c == "uncal"
                        else "calibrated")
            eda.style(ax, f"{case}, {FAMILY_LABELS[f]} {TRACK_LABELS[t]}",
                      "Nominal level" if i == 1 else "",
                      "Observed share minus level" if j == 0 else "")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=9, ncol=2, loc="lower center")
    fig.suptitle("Reliability before and after calibration, test 2026 (dashed: ideal)",
                 color=eda.INK, x=0.01, ha="left", fontsize=12)
    eda.save(fig, "reliability_before_after.png", OUT_DIR, rect=(0, 0.05, 1, 1))


def coverage_plot(mo: pd.DataFrame) -> None:
    fig, axes = plt.subplots(2, 4, figsize=(16, 7), sharex=True, sharey=True)
    for i, case in enumerate(CASES):
        for j, (f, t) in enumerate(MODEL_KEYS):
            ax = axes[i, j]
            for k, width in enumerate((80, 90)):
                ax.axhline(width / 100, color=eda.SERIES[k], linewidth=1, linestyle="--")
                for c, style in (("uncal", ":"), ("cal", "-")):
                    s = mo[(mo["case"] == case) & (mo["method"] == f"{f}_{t}_{c}")]
                    ax.plot(s["month"], s[f"coverage_{width}"], color=eda.SERIES[k],
                            linewidth=2, linestyle=style, marker="o", markersize=3,
                            label=f"{width}% interval, {'calibrated' if c == 'cal' else 'uncalibrated'}")
            ax.set_xticks(range(1, 10))
            low = mo[[c for c in mo.columns if c.startswith("coverage_")]].min().min()
            ax.set_ylim(min(0.4, np.floor(low * 10) / 10), 1)
            eda.style(ax, f"{case}, {FAMILY_LABELS[f]} {TRACK_LABELS[t]}",
                      "Month of 2026" if i == 1 else "", "Coverage" if j == 0 else "")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=9, ncol=4, loc="lower center")
    fig.suptitle("Monthly interval coverage, test 2026 (dashed: nominal)", color=eda.INK,
                 x=0.01, ha="left", fontsize=12)
    eda.save(fig, "monthly_coverage.png", OUT_DIR, rect=(0, 0.05, 1, 1))


def reduction_plot(b: pd.DataFrame) -> None:
    arms = ["tau_uncal", "tau_cal", "median_cal", "oracle_cal"]
    fig, axes = plt.subplots(2, 4, figsize=(17, 7.4), sharex=True)
    for i, case in enumerate(CASES):
        for j, (f, t) in enumerate(MODEL_KEYS):
            ax = axes[i, j]
            g = b[(b["family"] == f) & (b["case"] == case) & (b["track"] == t)
                  & (b["against"] == "median_uncal") & (b["block_days"] == 1)]
            g = g.set_index("arm").loc[arms[::-1]]
            yy = np.arange(len(g))
            for k, (yr, off) in enumerate((("2025", 0.2), ("2026", -0.2))):
                red = g[f"reduction_{yr}"] * 100
                err = np.vstack([red - g[f"reduction_ci_low_{yr}"] * 100,
                                 g[f"reduction_ci_high_{yr}"] * 100 - red])
                ax.barh(yy + off, red, height=0.38, color=eda.SERIES[k],
                        label="2025 (validation)" if k == 0 else "2026 (test)")
                ax.errorbar(red, yy + off, xerr=err, fmt="none", ecolor=eda.INK, capsize=2,
                            linewidth=1)
            ax.axvline(0, color=eda.INK_2, linewidth=1)
            ax.set_yticks(yy, g.index)
            eda.style(ax, f"{case}, {FAMILY_LABELS[f]} {TRACK_LABELS[t]}",
                      "Reduction vs median_uncal (%)" if i == 1 else "", "")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=9, ncol=2, loc="lower center")
    fig.suptitle("Imbalance cost reduction against the uncalibrated median bid (bars: 95% "
                 "paired bootstrap interval, blocks of 1 day)", color=eda.INK, x=0.01,
                 ha="left", fontsize=11)
    eda.save(fig, "cost_reduction.png", OUT_DIR, rect=(0, 0.05, 1, 1))


def monthly_plot(mo: pd.DataFrame) -> None:
    arms = ["tau_uncal", "tau_cal", "median_cal"]
    fig, axes = plt.subplots(2, 4, figsize=(16, 7), sharex=True, sharey=True)
    for i, case in enumerate(CASES):
        for j, (f, t) in enumerate(MODEL_KEYS):
            ax = axes[i, j]
            g = mo[(mo["family"] == f) & (mo["case"] == case) & (mo["track"] == t)]
            for k, arm in enumerate(arms):
                s = g[g["arm"] == arm]
                ax.plot(s["month"], s["reduction_vs_median_uncal"] * 100, color=eda.SERIES[k],
                        linewidth=2, marker="o", markersize=3, label=arm)
            ax.axhline(0, color=eda.INK_2, linewidth=1)
            ax.set_xticks(range(1, 10))
            eda.style(ax, f"{case}, {FAMILY_LABELS[f]} {TRACK_LABELS[t]}",
                      "Month of 2026" if i == 1 else "",
                      "Reduction vs median_uncal (%)" if j == 0 else "")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=9, ncol=3, loc="lower center")
    fig.suptitle("Monthly imbalance cost reduction against the uncalibrated median bid, test "
                 "2026", color=eda.INK, x=0.01, ha="left", fontsize=11)
    eda.save(fig, "monthly_reduction.png", OUT_DIR, rect=(0, 0.05, 1, 1))


def track_plot(mc: pd.DataFrame) -> None:
    arms = list(sim.ARMS)
    fig, axes = plt.subplots(2, 2, figsize=(13, 7), sharex=True)
    for i, f in enumerate(FAMILIES):
        for j, case in enumerate(CASES):
            ax = axes[i, j]
            g = mc[(mc["family"] == f) & (mc["case"] == case) & (mc["block_days"] == 1)]
            g = g.set_index("arm").loc[arms[::-1]]
            yy = np.arange(len(g))
            for k, (yr, off) in enumerate((("2025", 0.2), ("2026", -0.2))):
                red = g[f"reduction_{yr}"] * 100
                err = np.vstack([red - g[f"reduction_ci_low_{yr}"] * 100,
                                 g[f"reduction_ci_high_{yr}"] * 100 - red])
                ax.barh(yy + off, red, height=0.38, color=eda.SERIES[k],
                        label="2025 (validation)" if k == 0 else "2026 (test)")
                ax.errorbar(red, yy + off, xerr=err, fmt="none", ecolor=eda.INK, capsize=2,
                            linewidth=1)
            ax.axvline(0, color=eda.INK_2, linewidth=1)
            ax.set_yticks(yy, g.index)
            eda.style(ax, f"{FAMILY_LABELS[f]}: {case}",
                      "Cost reduction of B against A long (%)" if i == 1 else "", "")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=9, ncol=2, loc="lower center")
    fig.suptitle("Track B (weather forecast) against track A long in the same arm (bars: 95% "
                 "paired bootstrap interval, blocks of 1 day)", color=eda.INK, x=0.01,
                 ha="left", fontsize=11)
    eda.save(fig, "model_comparison.png", OUT_DIR, rect=(0, 0.05, 1, 1))


def tau_plot(by_hour: pd.DataFrame, by_hour_2025: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(13, 4))
    for ax, case in zip(axes, CASES, strict=True):
        for k, (col, label) in enumerate((("tau_hat", "estimated tau"),
                                          ("tau_oracle", "oracle tau"))):
            s = by_hour[by_hour["case"] == case]
            v = by_hour_2025[by_hour_2025["case"] == case]
            ax.plot(s["hour"], s[col], color=eda.SERIES[k], linewidth=2, marker="o",
                    markersize=3, label=f"{label}, 2026")
            ax.plot(v["hour"], v[col], color=eda.SERIES[k], linewidth=1.5, linestyle="--",
                    label=f"{label}, 2025")
        ax.set_ylim(0, 1)
        eda.style(ax, f"{case}: mean tau by delivery hour", "Delivery hour", "Mean tau")
        ax.legend(frameon=False, fontsize=8)
    fig.suptitle("Cost ratio tau, test 2026 (solid) and validation 2025 (dashed)",
                 color=eda.INK, x=0.01, ha="left", fontsize=11)
    eda.save(fig, "tau_by_hour.png", OUT_DIR)


# ---------------------------------------------------------------- main


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--period", choices=sorted(PERIODS))
    group.add_argument("--combine", action="store_true")
    args = parser.parse_args()
    if args.combine:
        combine()
    else:
        run_period(PERIODS[args.period])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
