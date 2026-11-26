"""Linear quantile regression on the validation year 2025 (tracks A and B). No network.

Usage:
    python -m src.models.run_linear_quantile

Feature tables from src/features/build_features.py (normalized scale, D-31, D-36). The test
year 2026 is not read (D-38). Per case (wind, solar) and track:
    A:       lags and calendar features, training from the first day with full capacity
             windows ("A long");
    A_short: the features of A on the training rows of B (D-25 check: separates the effect of
             the shorter training period from the effect of the weather forecast);
    B:       A plus main-run weather features, training from 2024-03-16 without weather gap days.
Training ends at the same time as for the baselines (origin of 2025-01-01; for solar the uevm
cutoff, D-33). Features are standardized with training means and standard deviations; the
delivery hour enters as dummies (the horizon is hour + 14 and is left out). 19 quantiles
(D-34); crossing quantiles are sorted per hour (D-40). Point forecast = 0.5 quantile. All
methods are evaluated on the same hours: the baseline hours of src/models/run_baselines.py
where every track has a forecast. D-26 days are removed. Reliability per level and crossing
before sorting are reported for every method (D-44, src/evaluation/reliability.py).
Outputs: reports/models/linear_quantile/ (CSV and PNG).
"""

from __future__ import annotations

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
from src.models import quantile_regression as qr
from src.models import run_baselines as rb

OUT_DIR = Path("reports/models/linear_quantile")
TRACK_B_START = pd.Timestamp("2024-03-16", tz=bf.fw.TZ)
# track -> (feature set, row set): the row set decides the training and forecast rows
TRACKS = {"A": ("A", "A"), "A_short": ("A", "B"), "B": ("B", "B")}


# ---------------------------------------------------------------- design


def columns(case: str, track: str) -> list[str]:
    cols = bf.track_a_columns(case)
    return cols + bf.weather_columns(case) if track == "B" else cols


def fit_stats(train: pd.DataFrame, cols: list[str]) -> dict[str, object]:
    num = [c for c in cols if c != "hour"]
    std = train[num].std(ddof=0)
    keep = [c for c in num if std[c] > 0]
    return {"num": keep, "mean": train[keep].mean(), "std": std[keep],
            "hours": sorted(train["hour"].unique())}


def design(df: pd.DataFrame, stats: dict[str, object]) -> tuple[np.ndarray, list[str]]:
    """Intercept, standardized numeric features and hour dummies (first hour is the base)."""
    z = (df[stats["num"]] - stats["mean"]) / stats["std"]
    dummies = {f"hour_{h}": (df["hour"] == h).astype(float) for h in stats["hours"][1:]}
    x = pd.concat([pd.Series(1.0, index=df.index, name="intercept"), z,
                   pd.DataFrame(dummies, index=df.index)], axis=1)
    return x.to_numpy(dtype=float), list(x.columns)


def rows_for(table: pd.DataFrame, cols: list[str], track: str) -> pd.Series:
    ok = table["evaluate"] & table[cols].notna().all(axis=1)
    if track == "B":
        ok &= ~table["weather_missing"] & (table.index >= TRACK_B_START)
    return ok


# ---------------------------------------------------------------- one track


def track_rows(table: pd.DataFrame, case: str, track: str) -> pd.Series:
    """Rows of `table` on which track `track` can be trained or can forecast."""
    row_set = TRACKS[track][1]
    return rows_for(table, columns(case, row_set), row_set).fillna(False).astype(bool)


def fit_quantiles(train: pd.DataFrame, cols: list[str], max_iter: int = qr.MAX_ITER
                  ) -> tuple[dict[str, object], dict[float, np.ndarray], list[dict[str, object]]]:
    """Standardization stats, coefficients per level and solver info (19 levels, D-34).
    `max_iter`: iteration limit of the solver (default 100; 500 only for Deviation 1 of
    docs/TEST_PLAN.md)."""
    stats = fit_stats(train, cols)
    X, names = design(train, stats)
    stats["names"] = names
    coefs, info = {}, []
    for tau in bl.QUANTILES:
        r = qr.fit(X, train["target_norm"].to_numpy(), tau, max_iter=max_iter)
        coefs[tau] = r.coef
        info.append({"tau": tau, "iterations": r.iterations, "converged": r.converged,
                     "status": r.status, "duality_gap": r.gap, "relative_gap": r.relative_gap,
                     "coef_finite": bool(np.isfinite(r.coef).all())})
    return stats, coefs, info


def predict_raw(df: pd.DataFrame, stats: dict[str, object], coefs: dict[float, np.ndarray]
                ) -> pd.DataFrame:
    """Normalized quantiles before sorting, one column per level."""
    X, _ = design(df, stats)
    return pd.DataFrame({tau: X @ b for tau, b in coefs.items()}, index=df.index)


def fit_predict(table: pd.DataFrame, case: str, track: str, train_end: pd.Timestamp,
                val_hours: pd.DatetimeIndex) -> dict[str, object]:
    cols = columns(case, TRACKS[track][0])
    ok = track_rows(table, case, track)
    train = table[ok & table["target_norm"].notna() & (table.index < train_end)]
    val = table.reindex(val_hours)
    val = val[track_rows(val, case, track)]
    if train.empty:
        raise ValueError(f"{case} track {track}: no training rows before {train_end}")
    t0 = time.perf_counter()
    stats, coefs, solver = fit_quantiles(train, cols)
    fit_seconds = time.perf_counter() - t0
    names = stats["names"]
    info = [{"case": case, "track": track, **i} for i in solver]
    raw = predict_raw(val, stats, coefs)
    crossing = (np.diff(raw.to_numpy(), axis=1) < 0).any(axis=1)
    q_norm = pd.DataFrame(np.sort(raw.to_numpy(), axis=1), index=val.index, columns=raw.columns)
    return {"q_norm": q_norm, "q_raw": raw, "crossing_share": float(crossing.mean()),
            "coef": pd.DataFrame(coefs, index=names).rename_axis("feature").reset_index()
            .assign(case=case, track=track),
            "info": pd.DataFrame(info),
            "summary": {"case": case, "track": track, "features": len(cols),
                        "design_columns": len(names), "training_rows": len(train),
                        "training_start": str(train.index.min()),
                        "training_end_exclusive": str(train_end),
                        "validation_rows_with_forecast": len(val),
                        "fit_seconds_19_quantiles": round(fit_seconds, 2),
                        "crossing_share_before_sort": float(crossing.mean()),
                        "all_converged": all(i["converged"] for i in info)}}


# ---------------------------------------------------------------- one case


def run_case(table: pd.DataFrame, base: dict[str, object], case: str
             ) -> dict[str, pd.DataFrame]:
    ev = base["ev"]
    tracks = {t: fit_predict(table, case, t, base["train_end"], ev) for t in TRACKS}
    common = ev
    for t in tracks.values():
        common = common.intersection(t["q_norm"].index)
    y, cy = base["y"].reindex(common), base["cy"].reindex(common)
    forecasts: dict[str, tuple[pd.Series, pd.DataFrame]] = {
        b: rb.baseline_mwh(base, b, common) for b in rb.BASELINES}
    unsorted = {b: baseline_unsorted(base, b, common) for b in rb.BASELINES}
    for t, res in tracks.items():
        q = res["q_norm"].reindex(common).mul(cy, axis=0)
        forecasts[f"linear_qr_{t}"] = (q[0.5], q)
        unsorted[f"linear_qr_{t}"] = res["q_raw"].reindex(common)
    rows, by_hour, rel_rows, cross_hour, cross_level, cross_hl = [], [], [], [], [], []
    for method, (point, q) in forecasts.items():
        r = rel.reliability(y, q)
        raw = unsorted[method]
        rows.append({"case": case, "method": method, **rb.metrics(y, point, q, cy),
                     "reliability_mad": rel.mean_abs_deviation(r),
                     "crossing_share_before_sort": rel.crossing_share(raw)})
        rel_rows.append(r.assign(case=case, method=method))
        cross_hour.append(rel.crossing_by_hour(raw).reset_index().assign(case=case, method=method))
        cross_level.append(rel.crossing_by_level(raw).assign(case=case, method=method))
        cross_hl.append(rel.crossing_hour_level(raw).assign(case=case, method=method))
        err = (y - point).abs()
        for h, v in err.groupby(err.index.hour).mean().items():
            by_hour.append({"case": case, "method": method, "hour": h, "mae_mwh": v})
    m = pd.DataFrame(rows)
    m["mae_share_of_mean"] = m["mae_mwh"] / y.mean()
    best = m[m["method"].isin(rb.BASELINES)].sort_values("pinball_mwh").iloc[0]
    m["best_baseline"] = best["method"]
    m["pinball_skill_vs_best_baseline"] = 1 - m["pinball_mwh"] / best["pinball_mwh"]
    m["mean_target_mwh"] = y.mean()
    m["baseline_hours_before_intersection"] = len(ev)
    return {"comparison": m, "track_decomposition": decomposition(m, case),
            "mae_by_hour": pd.DataFrame(by_hour),
            "reliability": pd.concat(rel_rows, ignore_index=True),
            "crossing_by_hour": pd.concat(cross_hour, ignore_index=True),
            "crossing_by_level": pd.concat(cross_level, ignore_index=True),
            "crossing_hour_level": pd.concat(cross_hl, ignore_index=True),
            "coefficients": pd.concat([r["coef"] for r in tracks.values()], ignore_index=True),
            "fit_info": pd.concat([r["info"] for r in tracks.values()], ignore_index=True),
            "summary": pd.DataFrame([r["summary"] for r in tracks.values()])}


DECOMPOSED = ["mae_mwh", "pinball_mwh", "pinball_skill_vs_best_baseline", "coverage_80",
              "coverage_90", "width_80_mwh", "width_90_mwh", "reliability_mad"]


def decomposition(m: pd.DataFrame, case: str) -> pd.DataFrame:
    """D-25 check: differences A short − A long (shorter training period, same features) and
    B − A short (weather forecast, same training rows)."""
    g = m.set_index("method").loc[MODELS, DECOMPOSED]
    a, short, b = (g.loc[f"linear_qr_{t}"] for t in TRACKS)
    rows = {"A_long": a, "A_short": short, "B": b, "A_short_minus_A_long": short - a,
            "B_minus_A_short": b - short, "B_minus_A_long": b - a}
    return pd.DataFrame(rows).T.rename_axis("row").reset_index().assign(case=case)


def baseline_unsorted(base: dict[str, object], b: str, hours: pd.DatetimeIndex) -> pd.DataFrame:
    """Normalized quantiles of baseline `b` before sorting (point + error quantiles by hour)."""
    f = base["fc"][b].reindex(hours)
    eq = base["eq"][b]
    return pd.DataFrame(eq.reindex(hours.hour).to_numpy() + f.to_numpy()[:, None], index=hours,
                        columns=eq.columns)


# ---------------------------------------------------------------- figures

MODELS = [f"linear_qr_{t}" for t in TRACKS]
METHOD_ORDER = [*rb.BASELINES, *MODELS]
LABELS = {"linear_qr_A": "linear QR, A long", "linear_qr_A_short": "linear QR, A short",
          "linear_qr_B": "linear QR, B"}


def pinball_plot(m: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8))
    for ax, (case, g) in zip(axes, m.groupby("case", sort=False), strict=True):
        g = g.set_index("method").loc[METHOD_ORDER[::-1]]
        colors = [eda.SERIES[1] if i.startswith("linear") else eda.SERIES[0] for i in g.index]
        ax.barh(g.index, g["pinball_mwh"], color=colors, height=0.5)
        for i, v in enumerate(g["pinball_mwh"]):
            ax.annotate(f"{v:,.0f}", (v, i), xytext=(4, 0), textcoords="offset points",
                        va="center", fontsize=8, color=eda.INK_2)
        eda.style(ax, f"{case}: pinball loss, validation 2025", "Pinball loss (MWh)", "")
        ax.set_xlim(0, g["pinball_mwh"].max() * 1.15)
    handles = [plt.Rectangle((0, 0), 1, 1, color=eda.SERIES[0]),
               plt.Rectangle((0, 0), 1, 1, color=eda.SERIES[1])]
    fig.legend(handles, ["baseline", "linear quantile regression"], frameon=False, fontsize=8,
               ncol=2, loc="lower center")
    eda.save(fig, "pinball_by_method.png", OUT_DIR, rect=(0, 0.07, 1, 1))


def hour_plot(h: pd.DataFrame, m: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for ax, (case, g) in zip(axes, h.groupby("case", sort=False), strict=True):
        best = m.loc[m["case"] == case, "best_baseline"].iloc[0]
        for i, method in enumerate([best, *MODELS]):
            s = g[g["method"] == method]
            label = f"best baseline ({best})" if i == 0 else LABELS[method]
            ax.plot(s["hour"], s["mae_mwh"], color=eda.SERIES[i], linewidth=2, marker="o",
                    markersize=4, label=label)
        eda.style(ax, f"{case}: MAE by delivery hour, validation 2025",
                  "Delivery hour (Europe/Istanbul)", "MAE (MWh per hour)")
        ax.set_ylim(0, None)
        ax.legend(frameon=False, fontsize=8)
    eda.save(fig, "mae_by_hour.png", OUT_DIR)


def coverage_plot(m: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(12, 3.8))
    for ax, (case, g) in zip(axes, m.groupby("case", sort=False), strict=True):
        g = g.set_index("method").loc[METHOD_ORDER]
        x = np.arange(len(g))
        for i, width in enumerate(bl.INTERVALS):
            ax.plot(x, g[f"coverage_{width}"], linestyle="none", marker="o", markersize=8,
                    color=eda.SERIES[i], label=f"{width}% interval")
            ax.axhline(width / 100, color=eda.SERIES[i], linewidth=1, linestyle="--")
        ax.set_xticks(x, [s.replace("_", "\n", 1) for s in g.index], fontsize=7)
        eda.style(ax, f"{case}: interval coverage (dashed: nominal)", "", "Coverage")
        ax.set_ylim(0.5, 1)
        ax.legend(frameon=False, fontsize=8, loc="lower left")
    eda.save(fig, "interval_coverage.png", OUT_DIR)


def reliability_plot(r: pd.DataFrame, m: pd.DataFrame) -> None:
    """Top: observed share below the quantile against the level. Bottom: the deviation."""
    fig, axes = plt.subplots(2, 2, figsize=(11, 8), sharex=True)
    for j, (case, g) in enumerate(r.groupby("case", sort=False)):
        best = m.loc[m["case"] == case, "best_baseline"].iloc[0]
        top, bottom = axes[0, j], axes[1, j]
        top.plot([0, 1], [0, 1], color=eda.INK_2, linewidth=1, linestyle="--")
        bottom.axhline(0, color=eda.INK_2, linewidth=1, linestyle="--")
        for i, method in enumerate([best, *MODELS]):
            s = g[g["method"] == method]
            label = f"best baseline ({best})" if i == 0 else LABELS[method]
            top.plot(s["level"], s["observed_share_below"], color=eda.SERIES[i], linewidth=2,
                     marker="o", markersize=4, label=label)
            bottom.plot(s["level"], s["deviation"], color=eda.SERIES[i], linewidth=2,
                        marker="o", markersize=4)
        eda.style(top, f"{case}: reliability, validation 2025 (dashed: ideal)", "",
                  "Observed share below the quantile")
        top.set_xlim(0, 1)
        top.set_ylim(0, 1)
        eda.style(bottom, f"{case}: observed share minus nominal level", "Nominal level",
                  "Deviation")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=8, ncol=4, loc="lower center")
    eda.save(fig, "reliability.png", OUT_DIR, rect=(0, 0.04, 1, 1))


def crossing_plot(hl: pd.DataFrame, case: str = "solar", method: str = "linear_qr_B") -> None:
    """Share of hours where an adjacent pair of levels crosses before sorting, by hour."""
    s = hl[(hl["case"] == case) & (hl["method"] == method)]
    t = s.pivot(index="hour", columns="lower_level", values="crossing_share")
    fig, ax = plt.subplots(figsize=(10, 4.6))
    im = ax.imshow(t.to_numpy(dtype=float), aspect="auto", cmap=eda.SEQUENTIAL,
                   interpolation="nearest", vmin=0)
    ax.set_xticks(range(len(t.columns)), [f"{lo:.2f}/{lo + 0.05:.2f}" for lo in t.columns],
                  rotation=60, fontsize=7)
    ax.set_yticks(range(len(t.index)), t.index)
    eda.style(ax, f"{case}, {LABELS[method]}: crossing before sorting, validation 2025",
              "Adjacent pair of levels (lower/upper)", "Delivery hour (Europe/Istanbul)")
    ax.grid(False)
    cb = fig.colorbar(im, ax=ax)
    cb.set_label("Share of hours where the pair crosses", color=eda.INK_2)
    cb.ax.tick_params(colors=eda.INK_2, labelsize=8)
    eda.save(fig, f"crossing_{case}_{method}.png", OUT_DIR)


# ---------------------------------------------------------------- main


def main() -> int:
    t0 = time.perf_counter()
    master, runs, gap_days = bf.load_inputs()
    out: dict[str, list[pd.DataFrame]] = {}
    for case in bf.CASES:
        table = bf.build(master, case, runs, gap_days)
        base = rb.baseline_forecasts(master, case, gap_days)
        for key, t in run_case(table, base, case).items():
            out.setdefault(key, []).append(t)
    tables = {k: pd.concat(v, ignore_index=True) for k, v in out.items()}
    total = time.perf_counter() - t0
    tables["summary"]["total_script_seconds"] = round(total, 1)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for key, t in tables.items():
        t.to_csv(OUT_DIR / f"{key}.csv", index=False, float_format="%.6g")
    pinball_plot(tables["comparison"])
    hour_plot(tables["mae_by_hour"], tables["comparison"])
    coverage_plot(tables["comparison"])
    reliability_plot(tables["reliability"], tables["comparison"])
    crossing_plot(tables["crossing_hour_level"])
    with pd.option_context("display.width", 260, "display.max_columns", 30):
        print(tables["summary"].T.to_string())
        cols = ["case", "method", "hours", "mae_mwh", "rmse_mwh", "mae_norm", "pinball_mwh",
                "coverage_80", "width_80_mwh", "coverage_90", "width_90_mwh",
                "mae_share_of_mean", "pinball_skill_vs_best_baseline", "reliability_mad",
                "crossing_share_before_sort"]
        print(tables["comparison"][cols].to_string(index=False, float_format=lambda v: f"{v:.4f}"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
