"""Quantile-level conformal calibration on the validation year 2025 (D-41, D-42). No network.

Usage:
    python -m src.models.run_calibration [--family linear|lightgbm] [--block-months N]

Models: tracks A (long) and B, wind and solar, of the linear quantile regression
(src/models/run_linear_quantile.py, monthly blocks) or of LightGBM (src/models/run_lightgbm.py,
settings and trees from reports/models/lightgbm/chosen_params.csv, D-47). The test
year 2026 is not read (D-38). Out-of-sample forecasts (src/models/calibration.py): blocked
cross-prediction for delivery hours before the end of training, the fixed model of
run_linear_quantile for later hours (2025, and for solar also 2024-11 and 2024-12). Variants:
    none:     uncalibrated (the forecasts of run_linear_quantile);
    crossfit: windows of 30, 60, 90 and 180 days, own hour or hours h - 1 to h + 1 pooled;
    warmup:   the same, with residuals of 2025 only and no shift until the window is full.
All variants are evaluated on the hours of run_linear_quantile (same days and hours as the
baselines). Window choice rule (D-41, 2026-11-25): per model and source, the variant with the
lowest pinball loss (mean over hours and the 19 levels); the reliability deviation is reported
as a diagnostic. Outputs: reports/models/calibration/ (linear) or
reports/models/calibration_lightgbm/ (CSV and PNG) and, for the decision simulation, the
uncalibrated forecasts and those of the chosen cross-fit variant in
data/interim/calibration/<family>_<case>_<track>.parquet (not committed).
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.data import eda
from src.evaluation import reliability as rel
from src.features import build_features as bf
from src.models import baselines as bl
from src.models import calibration as cm
from src.models import lightgbm_quantile as lq
from src.models import quantile_regression as qr
from src.models import run_baselines as rb
from src.models import run_lightgbm as rg
from src.models import run_linear_quantile as rl

OUT_DIRS = {"linear": Path("reports/models/calibration"),
            "lightgbm": Path("reports/models/calibration_lightgbm")}
OUT_DIR = OUT_DIRS["linear"]
FAMILY_LABELS = {"linear": "linear quantile regression", "lightgbm": "LightGBM"}
FORECAST_DIR = Path("data/interim/calibration")
CALIBRATED = ("A", "B")
WINDOWS = (30, 60, 90, 180)
POOLS = (0, 1)
SOURCES = ("crossfit", "warmup")
SMALL_WINDOW = 20  # reported only: share of hours with fewer residuals than this
LABELS = {"A": "A long", "B": "B"}


# ---------------------------------------------------------------- out-of-sample forecasts


def fit_model(family: str, train: pd.DataFrame, case: str, track: str,
              max_iter: int = qr.MAX_ITER) -> tuple[object, dict[str, object]]:
    """A fitted model of the family and its solver summary: whether every level converged,
    and for the linear model the levels that did not converge, the largest relative duality
    gap and the largest number of iterations. `max_iter`: solver limit of the linear model
    (default 100; 500 only for Deviation 1 of docs/TEST_PLAN.md)."""
    if family == "linear":
        stats, coefs, solver = rl.fit_quantiles(train, rl.columns(case, rl.TRACKS[track][0]),
                                                max_iter)
        return (stats, coefs), solver_summary(solver, max_iter)
    if family == "lightgbm":
        params, trees = rg.load_params(case, track)
        return lq.fit_quantiles(train, rl.columns(case, track), params, trees), {
            "all_converged": True}
    raise ValueError(f"unknown family {family}")


def solver_summary(solver: list[dict[str, object]], max_iter: int) -> dict[str, object]:
    """Solver status of one linear model from the per-level info of fit_quantiles. A level is
    non-finite when its duality gap or a coefficient is not finite (numerical breakdown);
    `max_relative_gap` is NaN if any level is non-finite (the largest finite gap is given
    separately). `levels_stopped_<status>`: levels not converged by why the solver stopped
    (quantile_regression.STATUSES: limit, stall, non-finite iterate with the last finite one
    kept, singular system)."""
    bad = [s for s in solver if not s["converged"]]
    gaps = np.array([s["relative_gap"] for s in solver], dtype=float)
    nonfinite = [s for s in solver
                 if not (np.isfinite(s["relative_gap"]) and s.get("coef_finite", True))]
    finite = gaps[np.isfinite(gaps)]
    stops = {f"levels_stopped_{k}": sum(s.get("status") == k for s in solver)
             for k in qr.STATUSES if k != "converged"}
    return {"all_converged": not bad, "levels_not_converged": len(bad),
            "levels_not_converged_list": " ".join(f"{s['tau']:.2f}" for s in bad),
            **stops, "levels_nonfinite": len(nonfinite),
            "max_relative_gap": float(gaps.max()) if not nonfinite else float("nan"),
            "max_relative_gap_finite_levels": float(finite.max()) if finite.size
            else float("nan"),
            "max_iterations": max(int(s["iterations"]) for s in solver), "max_iter": max_iter}


def predict_model(family: str, model: object, df: pd.DataFrame, case: str, track: str
                  ) -> pd.DataFrame:
    if family == "linear":
        return rl.predict_raw(df, *model)
    return lq.predict_raw(df, model, rl.columns(case, track))


def out_of_sample(table: pd.DataFrame, case: str, track: str, train_end: pd.Timestamp,
                  family: str = "linear", block_months: int = 1, max_iter: int = qr.MAX_ITER
                  ) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Sorted normalized quantiles for every row of the track in `table` and one info row per
    fitted model."""
    raw, info = out_of_sample_raw(table, case, track, train_end, family, block_months,
                                  max_iter)
    q = pd.DataFrame(np.sort(raw.to_numpy(), axis=1), index=raw.index, columns=raw.columns)
    return q, info


def out_of_sample_raw(table: pd.DataFrame, case: str, track: str, train_end: pd.Timestamp,
                      family: str = "linear", block_months: int = 1,
                      max_iter: int = qr.MAX_ITER) -> tuple[pd.DataFrame, pd.DataFrame]:
    """As out_of_sample, before sorting: blocked cross-prediction before `train_end`, the
    fixed model trained on all rows before `train_end` from then on."""
    ok = rl.track_rows(table, case, track)
    train = table[ok & table["target_norm"].notna() & (table.index < train_end)]
    before = table[ok & (table.index < train_end)]
    later = table[ok & (table.index >= train_end)]

    def info(block: str, fit_rows: pd.DataFrame, pred: pd.DataFrame, solver: dict,
             seconds: float) -> dict:
        return {"case": case, "track": track, "family": family, "block": block,
                "block_months": block_months, "training_rows": len(fit_rows),
                "training_first": str(fit_rows.index.min()),
                "training_last": str(fit_rows.index.max()), "predicted_rows": len(pred),
                **solver, "fit_seconds": round(seconds, 2)}

    t0 = time.perf_counter()
    model, conv = fit_model(family, train, case, track, max_iter)
    parts = [predict_model(family, model, later, case, track)]
    rows = [info("fixed", train, later, conv, time.perf_counter() - t0)]
    for start, end, mask in cm.block_folds(train.index, months=block_months):
        t0 = time.perf_counter()
        fit_rows = train[mask]
        pred = before[(before.index >= start) & (before.index < end)]
        model, conv = fit_model(family, fit_rows, case, track, max_iter)
        parts.append(predict_model(family, model, pred, case, track))
        rows.append(info(start.strftime("%Y-%m"), fit_rows, pred, conv, time.perf_counter() - t0))
    return pd.concat(parts).sort_index(), pd.DataFrame(rows)


# ---------------------------------------------------------------- evaluation


def scores(y: pd.Series, cy: pd.Series, q_norm: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    q = q_norm.mul(cy, axis=0)
    r = rel.reliability(y, q)
    return {**rb.metrics(y, q[0.5], q, cy), "reliability_mad": rel.mean_abs_deviation(r)}, r


def monthly(y: pd.Series, cy: pd.Series, q_norm: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for month, idx in y.groupby(y.index.month).groups.items():
        m, _ = scores(y.loc[idx], cy.loc[idx], q_norm.loc[idx])
        rows.append({"month": month, "hours": m["hours"], "coverage_80": m["coverage_80"],
                     "coverage_90": m["coverage_90"], "reliability_mad": m["reliability_mad"],
                     "pinball_mwh": m["pinball_mwh"]})
    return pd.DataFrame(rows)


def recommend(m: pd.DataFrame) -> pd.DataFrame:
    """Window choice rule per case, track and source: lowest pinball loss (D-41)."""
    rows = []
    for (case, track, source), g in m[m["source"] != "none"].groupby(
            ["case", "track", "source"], sort=False):
        pick = g.sort_values("pinball_mwh").iloc[0]
        none = m[(m["case"] == case) & (m["track"] == track) & (m["source"] == "none")].iloc[0]
        rows.append({"case": case, "track": track, "source": source,
                     "window_days": int(pick["window_days"]), "pool_hours": int(pick["pool_hours"]),
                     "pinball_mwh": pick["pinball_mwh"],
                     "pinball_uncalibrated_mwh": none["pinball_mwh"],
                     "pinball_change_mwh": pick["pinball_mwh"] - none["pinball_mwh"],
                     "improves_pinball": bool(pick["pinball_mwh"] < none["pinball_mwh"]),
                     "reliability_mad": pick["reliability_mad"],
                     "reliability_mad_uncalibrated": none["reliability_mad"],
                     "coverage_80": pick["coverage_80"], "coverage_90": pick["coverage_90"]})
    return pd.DataFrame(rows)


def save_forecasts(fc: dict[tuple, pd.DataFrame], ctx: dict[str, pd.Series], rec: pd.DataFrame,
                   family: str = "linear") -> None:
    """Uncalibrated and chosen cross-fit quantiles in MWh with the target, per case and track."""
    FORECAST_DIR.mkdir(parents=True, exist_ok=True)
    for _, r in rec[rec["source"] == "crossfit"].iterrows():
        y, cy = ctx[r["case"]]
        key = (r["case"], r["track"])
        uncal = fc[(*key, "none", 0, 0)].mul(cy, axis=0)
        cal = fc[(*key, "crossfit", r["window_days"], r["pool_hours"])].mul(cy, axis=0)
        out = pd.concat([y.rename("y_mwh"), cy.rename("capacity_target"),
                         uncal.add_prefix("uncal_"), cal.add_prefix("cal_")], axis=1)
        out.columns = [str(c) for c in out.columns]
        out["cal_window_days"] = int(r["window_days"])
        out["cal_pool_hours"] = int(r["pool_hours"])
        out.to_parquet(FORECAST_DIR / f"{family}_{r['case']}_{r['track']}.parquet")


# ---------------------------------------------------------------- one case


def run_case(table: pd.DataFrame, base: dict[str, object], case: str, family: str = "linear",
             block_months: int = 1
             ) -> tuple[dict[str, pd.DataFrame], dict[tuple, pd.DataFrame], tuple]:
    oos = {t: out_of_sample(table, case, t, base["train_end"], family, block_months)
           for t in CALIBRATED}
    common = base["ev"]
    for q, _ in oos.values():
        common = common.intersection(q.index)
    y, cy = base["y"].reindex(common), base["cy"].reindex(common)
    days = common.normalize().unique()
    ends = cm.window_end(days, case)
    usable = table["evaluate"] & table["target_norm"].notna()
    metric_rows, rel_rows, month_rows, kept = [], [], [], {}
    for track, (q, _) in oos.items():
        keep = usable.reindex(q.index, fill_value=False).to_numpy()
        res = q[keep].rsub(table["target_norm"].reindex(q.index)[keep], axis=0)
        q_target = q.reindex(common)
        variants = [("none", 0, 0)] + [(s, w, p) for s in SOURCES for w in WINDOWS for p in POOLS]
        for source, window, pool in variants:
            if source == "none":
                qc, n = q_target, pd.Series(0, index=common)
            else:
                first = rb.VALIDATION[0] if source == "warmup" else None
                sh, n = cm.shifts(res, days, ends, window, pool, first_day=first)
                qc, n = cm.calibrate(q_target, sh), n.reindex(common)
            key = {"case": case, "track": track, "source": source, "window_days": window,
                   "pool_hours": pool}
            if source != "warmup":
                kept[(case, track, source, window, pool)] = qc
            m, r = scores(y, cy, qc)
            metric_rows.append({**key, **m, "share_hours_calibrated": float((n > 0).mean()),
                                "residuals_min": int(n.min()),
                                "residuals_median": float(n.median()),
                                f"share_hours_below_{SMALL_WINDOW}_residuals":
                                    float((n < SMALL_WINDOW).mean())})
            rel_rows.append(r.assign(**key))
            month_rows.append(monthly(y, cy, qc).assign(**key))
    info = pd.concat([i for _, i in oos.values()], ignore_index=True)
    return ({"metrics": pd.DataFrame(metric_rows), "reliability": pd.concat(rel_rows),
             "monthly": pd.concat(month_rows), "crossfit_info": info}, kept, (y, cy))


# ---------------------------------------------------------------- figures


CURVES = ["uncalibrated", "calibrated, cross-fit (chosen window)",
          "calibrated, warm-up (same window and pooling)"]


def picked(frame: pd.DataFrame, rec: pd.DataFrame, case: str, track: str
           ) -> tuple[str, list[pd.DataFrame]]:
    """Uncalibrated, recommended cross-fit variant, warm-up with the same window and pooling,
    and a tag naming the window."""
    r = rec[(rec["case"] == case) & (rec["track"] == track) & (rec["source"] == "crossfit")].iloc[0]
    g = frame[(frame["case"] == case) & (frame["track"] == track)]
    same = (g["window_days"] == r["window_days"]) & (g["pool_hours"] == r["pool_hours"])
    pool = "own hour" if r["pool_hours"] == 0 else f"hours ±{int(r['pool_hours'])}"
    tag = f"{int(r['window_days'])} d, {pool}"
    return tag, [g[g["source"] == "none"], g[(g["source"] == "crossfit") & same],
                 g[(g["source"] == "warmup") & same]]


PANELS = [(c, t) for c in bf.CASES for t in CALIBRATED]


def reliability_plot(r: pd.DataFrame, rec: pd.DataFrame, out_dir: Path = OUT_DIR,
                     family: str = "linear") -> None:
    fig, axes = plt.subplots(2, len(PANELS), figsize=(16, 7.6), sharex=True)
    for j, (case, track) in enumerate(PANELS):
        top, bottom = axes[0, j], axes[1, j]
        top.plot([0, 1], [0, 1], color=eda.INK_2, linewidth=1, linestyle="--")
        bottom.axhline(0, color=eda.INK_2, linewidth=1, linestyle="--")
        tag, curves = picked(r, rec, case, track)
        for i, (label, s) in enumerate(zip(CURVES, curves, strict=True)):
            top.plot(s["level"], s["observed_share_below"], color=eda.SERIES[i], linewidth=2,
                     marker="o", markersize=3, label=label)
            bottom.plot(s["level"], s["deviation"], color=eda.SERIES[i], linewidth=2,
                        marker="o", markersize=3)
        eda.style(top, f"{case}, {LABELS[track]} ({tag})", "",
                  "Observed share below" if j == 0 else "")
        top.set_xlim(0, 1)
        top.set_ylim(0, 1)
        eda.style(bottom, f"{case}, {LABELS[track]}: deviation", "Nominal level",
                  "Observed share minus level" if j == 0 else "")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=9, ncol=3, loc="lower center")
    fig.suptitle(f"Reliability before and after calibration, {FAMILY_LABELS[family]}, "
                 "validation 2025 (dashed: ideal)",
                 color=eda.INK, x=0.01, ha="left", fontsize=12)
    eda.save(fig, "reliability_before_after.png", out_dir, rect=(0, 0.04, 1, 1))


def monthly_plot(mo: pd.DataFrame, rec: pd.DataFrame, out_dir: Path = OUT_DIR,
                 family: str = "linear") -> None:
    fig, axes = plt.subplots(2, len(PANELS), figsize=(16, 7.2), sharex=True)
    for j, (case, track) in enumerate(PANELS):
        for k, width in enumerate(bl.INTERVALS):
            ax = axes[k, j]
            ax.axhline(width / 100, color=eda.INK_2, linewidth=1, linestyle="--")
            tag, curves = picked(mo, rec, case, track)
            for i, (label, s) in enumerate(zip(CURVES, curves, strict=True)):
                ax.plot(s["month"], s[f"coverage_{width}"], color=eda.SERIES[i], linewidth=2,
                        marker="o", markersize=3, label=label)
            eda.style(ax, f"{case}, {LABELS[track]}: {width}% interval",
                      "Month of 2025" if k == 1 else "", "Coverage" if j == 0 else "")
            ax.set_xticks(range(1, 13))
            ax.set_ylim(0, 1)
        axes[0, j].set_title(f"{case}, {LABELS[track]} ({tag}): 80% interval", color=eda.INK,
                             loc="left", fontsize=10)
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=9, ncol=3, loc="lower center")
    fig.suptitle(f"Monthly interval coverage, {FAMILY_LABELS[family]}, validation 2025 "
                 "(dashed: nominal)", color=eda.INK,
                 x=0.01, ha="left", fontsize=12)
    eda.save(fig, "monthly_coverage.png", out_dir, rect=(0, 0.04, 1, 1))


# ---------------------------------------------------------------- main


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--family", choices=sorted(OUT_DIRS), default="linear")
    parser.add_argument("--block-months", type=int, default=1, choices=(1, 3))
    args = parser.parse_args()
    out_dir = OUT_DIRS[args.family]
    t0 = time.perf_counter()
    master, runs, gap_days = bf.load_inputs()
    out: dict[str, list[pd.DataFrame]] = {}
    forecasts: dict[tuple, pd.DataFrame] = {}
    ctx: dict[str, tuple] = {}
    for case in bf.CASES:
        table = bf.build(master, case, runs, gap_days)
        base = rb.baseline_forecasts(master, case, gap_days)
        result, kept, ctx[case] = run_case(table, base, case, args.family, args.block_months)
        forecasts.update(kept)
        for key, t in result.items():
            out.setdefault(key, []).append(t)
    tables = {k: pd.concat(v, ignore_index=True) for k, v in out.items()}
    tables["recommendation"] = recommend(tables["metrics"])
    save_forecasts(forecasts, ctx, tables["recommendation"], args.family)
    out_dir.mkdir(parents=True, exist_ok=True)
    for key, t in tables.items():
        t.to_csv(out_dir / f"{key}.csv", index=False, float_format="%.6g")
    reliability_plot(tables["reliability"], tables["recommendation"], out_dir, args.family)
    monthly_plot(tables["monthly"], tables["recommendation"], out_dir, args.family)
    with pd.option_context("display.width", 260, "display.max_columns", 30,
                           "display.max_rows", 200):
        cols = ["case", "track", "source", "window_days", "pool_hours", "hours", "mae_mwh",
                "pinball_mwh", "coverage_80", "width_80_mwh", "coverage_90", "width_90_mwh",
                "reliability_mad", "share_hours_calibrated", "residuals_min"]
        print(tables["metrics"][cols].to_string(index=False, float_format=lambda v: f"{v:.4f}"))
        print(tables["recommendation"].to_string(index=False))
        info = tables["crossfit_info"]
        print(info.groupby(["case", "track"]).agg(models=("block", "size"),
                                                  converged=("all_converged", "all")))
    print(f"total seconds: {time.perf_counter() - t0:.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
