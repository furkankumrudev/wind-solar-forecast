"""Post-hoc diagnostics after the test (NOT pre-registered; docs/TEST_PLAN.md). No network.

Usage:
    python -m src.evaluation.posthoc

Every table and figure carries the label "post-hoc, not pre-registered". Nothing here changes
a pre-registered choice or result. Forecasts are recomputed with the pre-registered settings
(src/evaluation/run_test.py, solver limit 100) and checked against the saved test results.

(a) Wind, track B (LightGBM and linear QR), 2025 and 2026: relation between the estimated tau
    (30 days to D-2) and the realized ("oracle") tau of the hour: correlation, mean absolute
    difference, share of hours on the same side of 0.5. With cost = (c_short + c_surplus) *
    pinball_{realized tau}(y - b) (D-46): per arm the mean pinball loss at the estimated tau,
    the mean pinball loss at the realized tau and the cost (= weighted pinball at the
    realized tau); differences tau_cal - tau_uncal, tau_uncal - median_uncal and
    tau_cal - median_uncal.
(b) Solar, LightGBM B and A long: monthly median of the normalized residual y - q(0.5) in 2026
    before and after calibration and the shift at level 0.5 (= median of the residuals in the
    calibration window); monthly median of the 2025 residuals that feed the seasonal windows
    (cross-prediction up to 2025-10, fixed model after); in-sample residuals of the retrained
    fixed model in 2025 (trained on rows up to 2025-10-31).
Outputs: reports/test/posthoc/ (CSV and PNG).
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.data import eda
from src.decision import costs as dc
from src.decision import simulate as sim
from src.evaluation import run_test as rt
from src.features import build_features as bf
from src.models import calibration as cm
from src.models import run_baselines as rb
from src.models import run_calibration as rc
from src.models import run_linear_quantile as rl

OUT_DIR = rt.OUT_DIR / "posthoc"
LABEL = "post-hoc, not pre-registered"
ARMS = ("median_uncal", "tau_uncal", "tau_cal", "median_cal")
DIFFS = (("tau_cal", "tau_uncal"), ("tau_uncal", "median_uncal"), ("tau_cal", "median_uncal"))
YEAR = {"validation": 2025, "test": 2026}


# ---------------------------------------------------------------- (a) wind, tau


def tau_relation(tau_hat: pd.Series, tau_real: pd.Series) -> dict[str, float]:
    side = np.sign(tau_hat - 0.5) == np.sign(tau_real - 0.5)
    return {"hours": len(tau_hat), "mean_tau_hat": tau_hat.mean(),
            "mean_tau_realized": tau_real.mean(),
            "pearson": tau_hat.corr(tau_real), "spearman": tau_hat.corr(tau_real, "spearman"),
            "mean_abs_diff": (tau_hat - tau_real).abs().mean(),
            "mean_abs_diff_realized_clipped": (tau_hat - tau_real.clip(dc.TAU_MIN, dc.TAU_MAX))
            .abs().mean(),
            "share_same_side_of_0.5": float(side.mean()),
            "share_tau_hat_above_0.5": float((tau_hat > 0.5).mean()),
            "share_realized_above_0.5": float((tau_real > 0.5).mean()),
            "share_realized_equal_0.5": float((tau_real == 0.5).mean())}


def tau_bins(tau_hat: pd.Series, tau_real: pd.Series, year: int) -> pd.DataFrame:
    b = pd.qcut(tau_hat, 10, labels=False, duplicates="drop")
    g = pd.DataFrame({"tau_hat": tau_hat, "tau_real": tau_real, "bin": b}).groupby("bin")
    return pd.DataFrame({"year": year, "hours": g.size(), "mean_tau_hat": g["tau_hat"].mean(),
                         "mean_tau_realized": g["tau_real"].mean(),
                         "share_realized_above_0.5": g["tau_real"].apply(
                             lambda s: float((s > 0.5).mean()))}).reset_index()


def wind_period(name: str) -> dict[str, list[pd.DataFrame]]:
    period = rt.PERIODS[name]
    year = YEAR[name]
    master, runs, gaps = bf.load_inputs(test=period.test)
    fc = rt.forecasts(master, runs, gaps, "wind", period, tracks=("B",))
    p = sim.load_prices(*period.prices)
    p["rate"], _ = sim.eur_rate(p)
    y = fc["y"]
    tau_hat, _, _ = dc.estimate_tau(p["c_short"], p["c_surplus"], y.index)
    pre = pd.read_csv(period.out / "totals.csv")
    pp = p.reindex(y.index)
    w = pp["c_short"] + pp["c_surplus"]
    out: dict[str, list[pd.DataFrame]] = {"tau_relation": [], "pinball": [], "differences": [],
                                          "tau_bins": [], "check": []}
    for family in rt.FAMILIES:
        m = fc["models"][(family, "B")]
        h, _ = sim.simulate(y, {"uncal": m["uncal"], "cal": m["cal"]}, p, tau_hat)
        if family == rt.FAMILIES[0]:
            out["tau_relation"].append(pd.DataFrame([{
                "year": year, **tau_relation(h["tau_hat"], h["tau_oracle"])}]))
            out["tau_bins"].append(tau_bins(h["tau_hat"], h["tau_oracle"], year))
        rows = {}
        for arm in ARMS:
            u = y - h[f"bid_{arm}"]
            weighted = w * dc.pinball(u, h["tau_oracle"])
            rows[arm] = {"year": year, "family": family, "arm": arm, "hours": len(h),
                         "mean_pinball_at_tau_hat_mwh": float(dc.pinball(u, h["tau_hat"]).mean()),
                         "mean_pinball_at_realized_tau_mwh": float(
                             dc.pinball(u, h["tau_oracle"]).mean()),
                         "weighted_pinball_realized_tau_tl": float(weighted.sum()),
                         "cost_tl": float(h[f"cost_{arm}"].sum()),
                         "mean_bid_mwh": float(h[f"bid_{arm}"].mean())}
            ref = pre[(pre["family"] == family) & (pre["case"] == "wind") & (pre["track"] == "B")
                      & (pre["arm"] == arm)]["total_cost_tl"].iloc[0]
            out["check"].append(pd.DataFrame([{
                "year": year, "family": family, "arm": arm,
                "abs_diff_cost_vs_preregistered_tl": abs(rows[arm]["cost_tl"] - ref),
                "abs_diff_weighted_pinball_vs_cost_tl": abs(
                    rows[arm]["weighted_pinball_realized_tau_tl"] - rows[arm]["cost_tl"])}]))
        out["pinball"].append(pd.DataFrame(rows.values()))
        for a, b in DIFFS:
            ra, rb_ = rows[a], rows[b]
            moved = h[f"bid_{a}"] - h[f"bid_{b}"]
            out["differences"].append(pd.DataFrame([{
                "year": year, "family": family, "difference": f"{a} - {b}",
                "pinball_at_tau_hat_mwh": ra["mean_pinball_at_tau_hat_mwh"]
                - rb_["mean_pinball_at_tau_hat_mwh"],
                "pinball_at_realized_tau_mwh": ra["mean_pinball_at_realized_tau_mwh"]
                - rb_["mean_pinball_at_realized_tau_mwh"],
                "weighted_pinball_realized_tau_tl": ra["weighted_pinball_realized_tau_tl"]
                - rb_["weighted_pinball_realized_tau_tl"],
                "relative_change_cost": ra["cost_tl"] / rb_["cost_tl"] - 1,
                "mean_bid_change_mwh": float(moved.mean()),
                "share_hours_bid_higher": float((moved > 0).mean()),
                "share_hours_bid_lower": float((moved < 0).mean())}]))
    return out


# ---------------------------------------------------------------- (b) solar, residuals


def month_stats(r: pd.Series, prefix: str) -> pd.DataFrame:
    g = r.groupby(r.index.month)
    return pd.DataFrame({f"{prefix}_hours": g.size(), f"{prefix}_median": g.median(),
                         f"{prefix}_mean": g.mean(),
                         f"{prefix}_share_below_0": g.apply(lambda s: float((s < 0).mean()))})


def solar_residuals() -> tuple[pd.DataFrame, pd.DataFrame]:
    period = rt.PERIODS["test"]
    master, runs, gaps = bf.load_inputs(test=True)
    table = bf.build(master, "solar", runs, gaps, last=period.last_day)
    base = rb.baseline_forecasts(master, "solar", gaps, 0.10, period.days)
    usable = table["evaluate"] & table["target_norm"].notna()
    fits = {t: rc.out_of_sample_raw(table, "solar", t, base["train_end"], "lightgbm")[0]
            for t in rt.TRACKS}
    common = base["ev"]
    for raw in fits.values():
        common = common.intersection(raw.index)
    days = common.normalize().unique()
    cy = base["cy"].reindex(common)
    y_norm = table["target_norm"].reindex(common)
    pre = pd.read_csv(period.out / "forecast_quality.csv")
    rows, checks = [], []
    for track, raw in fits.items():
        q = pd.DataFrame(np.sort(raw.to_numpy(), axis=1), index=raw.index, columns=raw.columns)
        keep = usable.reindex(q.index, fill_value=False).to_numpy()
        res = q[keep].rsub(table["target_norm"].reindex(q.index)[keep], axis=0)
        sh, _ = rt.frozen_shifts(res, days, "solar", *rt.FROZEN[("lightgbm", "solar", track)])
        qt = q.reindex(common)
        qc = cm.calibrate(qt, sh)
        for kind, qq in (("uncal", qt), ("cal", qc)):
            pin = rb.pinball(y_norm * cy, qq.mul(cy, axis=0))
            ref = pre[(pre["case"] == "solar")
                      & (pre["method"] == f"lightgbm_{track}_{kind}")]["pinball_mwh"].iloc[0]
            checks.append({"track": track, "forecast": kind, "hours": len(common),
                           "abs_diff_pinball_vs_preregistered_mwh": abs(pin - ref)})
        # 2025: residuals that feed the windows (cross-prediction to 2025-10, fixed model later)
        r25 = res[0.5][res.index.year == 2025]
        # 2025: in-sample residuals of the retrained fixed model
        ok = rl.track_rows(table, "solar", track)
        train = table[ok & table["target_norm"].notna() & (table.index < base["train_end"])]
        model, _ = rc.fit_model("lightgbm", train, "solar", track)
        rows25 = table[ok & usable & (table.index.year == 2025)]
        fixed = rc.predict_model("lightgbm", model, rows25, "solar", track)
        fixed = pd.DataFrame(np.sort(fixed.to_numpy(), axis=1), index=fixed.index,
                             columns=fixed.columns)
        r25_fixed = rows25["target_norm"] - fixed[0.5]
        t = pd.concat([
            month_stats(r25, "res2025_window"),
            month_stats(r25_fixed, "res2025_fixed_model"),
            month_stats(y_norm - qt[0.5], "res2026_uncal"),
            month_stats(y_norm - qc[0.5], "res2026_cal"),
            sh[0.5].reindex(common).fillna(0.0).groupby(common.month).mean()
            .rename("shift_0.5_2026_mean")], axis=1).rename_axis("month").reset_index()
        t["res2025_window_source"] = np.where(t["month"] <= 10, "cross-prediction",
                                              "fixed model (out of sample)")
        t["res2025_fixed_model_in_training"] = t["month"] <= 10
        rows.append(t.assign(family="lightgbm", track=track))
    return pd.concat(rows, ignore_index=True), pd.DataFrame(checks)


# ---------------------------------------------------------------- figures


def tau_plot(bins: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(7, 4.6))
    ax.plot([0, 1], [0, 1], color=eda.INK_2, linewidth=1, linestyle="--")
    for k, (year, g) in enumerate(bins.groupby("year")):
        ax.plot(g["mean_tau_hat"], g["mean_tau_realized"], color=eda.SERIES[k], linewidth=2,
                marker="o", markersize=4, label=f"{year}")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    eda.style(ax, f"Wind: realized tau by decile of estimated tau ({LABEL})",
              "Mean estimated tau (30 days to D-2)", "Mean realized tau")
    ax.legend(frameon=False, fontsize=9)
    eda.save(fig, "tau_estimated_vs_realized.png", OUT_DIR)


def solar_plot(t: pd.DataFrame) -> None:
    cols = [("res2025_window_median", "2025 residuals feeding the windows"),
            ("res2025_fixed_model_median", "2025 in-sample, retrained fixed model"),
            ("res2026_uncal_median", "2026, uncalibrated"),
            ("res2026_cal_median", "2026, calibrated")]
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.4), sharey=True)
    for ax, track in zip(axes, rt.TRACKS, strict=True):
        g = t[t["track"] == track]
        ax.axhline(0, color=eda.INK_2, linewidth=1)
        for k, (c, label) in enumerate(cols):
            ax.plot(g["month"], g[c], color=eda.SERIES[k], linewidth=2, marker="o",
                    markersize=3, label=label)
        ax.set_xticks(range(1, 13))
        eda.style(ax, f"Solar, LightGBM {rt.TRACK_LABELS[track]}", "Month",
                  "Median of y - q(0.5), normalized" if track == rt.TRACKS[0] else "")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=9, ncol=4, loc="lower center")
    fig.suptitle(f"Solar residuals by month ({LABEL})", color=eda.INK, x=0.01, ha="left",
                 fontsize=11)
    eda.save(fig, "solar_residual_medians.png", OUT_DIR, rect=(0, 0.07, 1, 1))


# ---------------------------------------------------------------- main


def main() -> int:
    acc: dict[str, list[pd.DataFrame]] = {}
    for name in ("validation", "test"):
        for k, v in wind_period(name).items():
            acc.setdefault(k, []).extend(v)
        print(f"wind {name} done", flush=True)
    tables = {f"wind_{k}": pd.concat(v, ignore_index=True) for k, v in acc.items()}
    tables["solar_residuals_by_month"], tables["solar_check"] = solar_residuals()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for key, t in tables.items():
        t.insert(0, "label", LABEL)
        t.to_csv(OUT_DIR / f"{key}.csv", index=False, float_format="%.6g")
    tau_plot(tables["wind_tau_bins"])
    solar_plot(tables["solar_residuals_by_month"])
    with pd.option_context("display.width", 250, "display.max_columns", 40,
                           "display.max_rows", 200):
        for key, t in tables.items():
            print(key)
            print(t.drop(columns="label").to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
