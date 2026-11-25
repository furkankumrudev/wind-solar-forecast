"""Seasonal calibration windows for solar on the validation year 2025 (D-41, D-42). No network.

Usage:
    python -m src.models.run_solar_seasonal

Hypothesis: under the M-2 rule (D-33, D-42) the solar calibration window lies about one to
several months before the target day, so it may come from another season. Check: monthly
median of the normalized residuals y - q(0.5) (the out-of-sample residuals the calibration
uses) in 2024 and 2025, with the share of hours below the median forecast.

Variants (each with the own delivery hour or hours h - 1 to h + 1 pooled):
    rolling:  the existing windows (30, 60, 90, 180 days ending at the M-2 cutoff);
    seasonal: (a) same season one year earlier: the day one year before D plus or minus 45
              days (src/models/calibration.py, seasonal_interval);
    union:    (b) union of (a) and the rolling window of 30, 60, 90 or 180 days.
Residuals: blocked cross-prediction as in src/models/run_calibration.py (monthly blocks).
Choice: by the pinball rule of D-41 (mean over hours and the 19 levels). The best new variant
is the one with the lowest pinball loss among (a) and (b); the recommendation is the variant
with the lowest pinball loss among all calibrated variants, or "uncalibrated" if none is lower
than the uncalibrated model. Models: linear quantile regression and LightGBM, tracks A long
and B, solar daytime hours. The decision simulation (D-46) is rerun for solar with the best
new variant as the calibrated distribution. The test year 2026 is not read (D-38).
Outputs: reports/models/calibration_solar_seasonal/ and reports/decision/solar_seasonal/
(CSV and PNG). The main decision results in reports/decision/ are not changed.
"""

from __future__ import annotations

import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from src.data import eda
from src.decision import costs as dc
from src.decision import simulate as sim
from src.features import build_features as bf
from src.models import calibration as cm
from src.models import run_baselines as rb
from src.models import run_calibration as rc

OUT_DIR = Path("reports/models/calibration_solar_seasonal")
DECISION_DIR = Path("reports/decision/solar_seasonal")
CASE = "solar"
FAMILIES = ("linear", "lightgbm")
TRACKS = rc.CALIBRATED
HALF_WIDTH = 45
WINDOWS = rc.WINDOWS
POOLS = rc.POOLS
METRIC_DIRS = rc.OUT_DIRS


def variants() -> list[tuple[str, int, int]]:
    """(kind, rolling window days or 0, pool hours)."""
    out = [("none", 0, 0)]
    out += [("rolling", w, p) for w in WINDOWS for p in POOLS]
    out += [("seasonal", 0, p) for p in POOLS]
    out += [("union", w, p) for w in WINDOWS for p in POOLS]
    return out


def variant_shifts(res: pd.DataFrame, days: pd.DatetimeIndex, kind: str, window: int,
                   pool: int) -> tuple[pd.DataFrame, pd.Series]:
    ends = cm.window_end(days, CASE)
    if kind == "rolling":
        return cm.shifts(res, days, ends, window, pool)
    seasonal = cm.seasonal_interval(days, ends, HALF_WIDTH)
    intervals = [seasonal]
    if kind == "union":
        end_num = cm.day_numbers(ends)
        intervals.append((end_num - (window - 1), end_num))
    return cm.shifts_intervals(res, days, intervals, pool)


def residual_months(res: pd.DataFrame, family: str, track: str) -> pd.DataFrame:
    """Monthly median of y - q(0.5) (normalized) and share below the median forecast, 2024 and
    2025."""
    r = res[0.5]
    r = r[(r.index.year >= 2024) & (r.index.year <= 2025)]
    g = r.groupby([r.index.year, r.index.month])
    return pd.DataFrame({"hours": g.size(), "median_residual_norm": g.median(),
                         "mean_residual_norm": g.mean(),
                         "share_below_median_forecast": g.apply(lambda s: float((s < 0).mean()))}
                        ).rename_axis(["year", "month"]).reset_index().assign(
        family=family, track=track)


def run_family(table: pd.DataFrame, base: dict[str, object], family: str
               ) -> tuple[pd.DataFrame, pd.DataFrame, dict, tuple]:
    oos = {t: rc.out_of_sample(table, CASE, t, base["train_end"], family)[0] for t in TRACKS}
    common = base["ev"]
    for q in oos.values():
        common = common.intersection(q.index)
    y, cy = base["y"].reindex(common), base["cy"].reindex(common)
    days = common.normalize().unique()
    usable = table["evaluate"] & table["target_norm"].notna()
    rows, months, kept = [], [], {}
    for track, q in oos.items():
        keep = usable.reindex(q.index, fill_value=False).to_numpy()
        res = q[keep].rsub(table["target_norm"].reindex(q.index)[keep], axis=0)
        months.append(residual_months(res, family, track))
        q_target = q.reindex(common)
        for kind, window, pool in variants():
            if kind == "none":
                qc, n = q_target, pd.Series(0, index=common)
            else:
                sh, n = variant_shifts(res, days, kind, window, pool)
                qc, n = cm.calibrate(q_target, sh), n.reindex(common)
            kept[(track, kind, window, pool)] = qc
            m, _ = rc.scores(y, cy, qc)
            rows.append({"family": family, "track": track, "variant": kind,
                         "window_days": window, "pool_hours": pool, **m,
                         "share_hours_calibrated": float((n > 0).mean()),
                         "residuals_min": int(n.min()), "residuals_median": float(n.median())})
    return pd.DataFrame(rows), pd.concat(months, ignore_index=True), kept, (y, cy)


def check_rolling(m: pd.DataFrame) -> pd.DataFrame:
    """Largest absolute difference of the rolling variants to the metrics of run_calibration."""
    rows = []
    for family, g in m[m["variant"].isin(["none", "rolling"])].groupby("family"):
        ref = pd.read_csv(METRIC_DIRS[family] / "metrics.csv")
        ref = ref[(ref["case"] == CASE) & ref["source"].isin(["none", "crossfit"])]
        key = ["track", "window_days", "pool_hours"]
        both = g.merge(ref, on=key, suffixes=("", "_ref"))
        rows.append({"family": family, "variants_compared": len(both),
                     "max_abs_diff_pinball_mwh": float(
                         (both["pinball_mwh"] - both["pinball_mwh_ref"]).abs().max())})
    return pd.DataFrame(rows)


def choose(m: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (family, track), g in m.groupby(["family", "track"], sort=False):
        none = g[g["variant"] == "none"].iloc[0]
        new = g[g["variant"].isin(["seasonal", "union"])].sort_values("pinball_mwh").iloc[0]
        roll = g[g["variant"] == "rolling"].sort_values("pinball_mwh").iloc[0]
        best = g[g["variant"] != "none"].sort_values("pinball_mwh").iloc[0]
        seas = {k: g[g["variant"] == k].sort_values("pinball_mwh").iloc[0]
                for k in ("seasonal", "union")}
        rec = (f"{best['variant']} {int(best['window_days'])} d, pool {int(best['pool_hours'])}"
               if best["pinball_mwh"] < none["pinball_mwh"] else "uncalibrated")
        rows.append({"family": family, "track": track,
                     "pinball_uncalibrated": none["pinball_mwh"],
                     "best_rolling": f"{int(roll['window_days'])} d, pool {int(roll['pool_hours'])}",
                     "pinball_best_rolling": roll["pinball_mwh"],
                     "best_seasonal_pool": int(seas["seasonal"]["pool_hours"]),
                     "pinball_best_seasonal": seas["seasonal"]["pinball_mwh"],
                     "best_union": f"{int(seas['union']['window_days'])} d, pool "
                                   f"{int(seas['union']['pool_hours'])}",
                     "pinball_best_union": seas["union"]["pinball_mwh"],
                     "best_new_variant": new["variant"],
                     "best_new_window_days": int(new["window_days"]),
                     "best_new_pool_hours": int(new["pool_hours"]),
                     "pinball_best_new": new["pinball_mwh"],
                     "best_new_minus_uncalibrated": new["pinball_mwh"] - none["pinball_mwh"],
                     "best_new_reliability_mad": new["reliability_mad"],
                     "best_new_coverage_80": new["coverage_80"],
                     "best_new_coverage_90": new["coverage_90"],
                     "best_new_share_hours_calibrated": new["share_hours_calibrated"],
                     "recommendation": rec})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- decision


def decision(kept: dict[tuple, dict], ctx: dict[str, tuple], rec: pd.DataFrame
             ) -> dict[str, pd.DataFrame]:
    p = sim.load_prices()
    p["rate"], _ = sim.eur_rate(p)
    out: dict[str, list[pd.DataFrame]] = {}
    for _, r in rec.iterrows():
        family, track = r["family"], r["track"]
        y, cy = ctx[family]
        k = kept[family]
        uncal = k[(track, "none", 0, 0)].mul(cy, axis=0)
        cal = k[(track, r["best_new_variant"], r["best_new_window_days"],
                 r["best_new_pool_hours"])].mul(cy, axis=0)
        tau_hat, _, _ = dc.estimate_tau(p["c_short"], p["c_surplus"], y.index)
        h, checks = sim.simulate(y, {"uncal": uncal, "cal": cal}, p, tau_hat)
        key = {"family": family, "case": CASE, "track": track,
               "cal_variant": r["best_new_variant"], "cal_window_days": r["best_new_window_days"],
               "cal_pool_hours": r["best_new_pool_hours"]}
        out.setdefault("totals", []).append(sim.totals(h).assign(**key))
        out.setdefault("bootstrap", []).append(sim.bootstrap(h).assign(**key))
        out.setdefault("checks", []).append(pd.DataFrame([{**key, **checks}]))
    return {k: pd.concat(v, ignore_index=True) for k, v in out.items()}


# ---------------------------------------------------------------- figure


def residual_plot(months: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.2), sharey=True)
    for ax, family in zip(axes, FAMILIES, strict=True):
        g = months[months["family"] == family]
        ax.axhline(0, color=eda.INK_2, linewidth=1)
        k = 0
        for track in TRACKS:
            for year in (2024, 2025):
                s = g[(g["track"] == track) & (g["year"] == year)]
                ax.plot(s["month"], s["median_residual_norm"], color=eda.SERIES[k], linewidth=2,
                        marker="o", markersize=3, label=f"{rc.LABELS[track]}, {year}")
                k += 1
        ax.set_xticks(range(1, 13))
        eda.style(ax, f"{rc.FAMILY_LABELS[family]}: solar", "Month",
                  "Median of y - q(0.5), normalized" if family == FAMILIES[0] else "")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=9, ncol=4, loc="lower center")
    fig.suptitle("Monthly median of out-of-sample solar residuals (2024: cross-prediction to "
                 "October, 2025: fixed model)", color=eda.INK, x=0.01, ha="left", fontsize=11)
    eda.save(fig, "residual_median_by_month.png", OUT_DIR, rect=(0, 0.07, 1, 1))


# ---------------------------------------------------------------- main


def main() -> int:
    t0 = time.perf_counter()
    master, runs, gap_days = bf.load_inputs()
    table = bf.build(master, CASE, runs, gap_days)
    base = rb.baseline_forecasts(master, CASE, gap_days)
    metrics, months, kept, ctx = [], [], {}, {}
    for family in FAMILIES:
        m, mo, kept[family], ctx[family] = run_family(table, base, family)
        metrics.append(m)
        months.append(mo)
    tables = {"metrics": pd.concat(metrics, ignore_index=True),
              "residual_months": pd.concat(months, ignore_index=True)}
    tables["check_rolling"] = check_rolling(tables["metrics"])
    tables["recommendation"] = choose(tables["metrics"])
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for key, t in tables.items():
        t.to_csv(OUT_DIR / f"{key}.csv", index=False, float_format="%.6g")
    residual_plot(tables["residual_months"])
    dec = decision(kept, ctx, tables["recommendation"])
    DECISION_DIR.mkdir(parents=True, exist_ok=True)
    for key, t in dec.items():
        t.to_csv(DECISION_DIR / f"{key}.csv", index=False, float_format="%.6g")
    with pd.option_context("display.width", 250, "display.max_columns", 30,
                           "display.max_rows", 300):
        print(tables["residual_months"].to_string(index=False))
        cols = ["family", "track", "variant", "window_days", "pool_hours", "pinball_mwh",
                "reliability_mad", "coverage_80", "coverage_90", "share_hours_calibrated",
                "residuals_min"]
        print(tables["metrics"][cols].to_string(index=False))
        print(tables["check_rolling"].to_string(index=False))
        print(tables["recommendation"].T.to_string())
        b = dec["bootstrap"]
        print(b[b["block_days"] == 1].to_string(index=False))
    print(f"total seconds: {time.perf_counter() - t0:.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
