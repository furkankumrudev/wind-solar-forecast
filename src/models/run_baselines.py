"""Simple baselines on the validation year 2025 (docs/FORECAST_SETUP.md). No network.

Usage:
    python -m src.models.run_baselines

The master table is cut before 2026-01-01 when it is read: the test year is not touched (D-38).
Cases:
    wind:  target wind_rt, lags from wind_rt, all hours.
    solar: target sun_uevm, lags from sun_rt (D-33), daytime hours of D-20.
Forecasts are made on the normalized scale (D-36): lag values are divided by the capacity of
their own series at the origin, the forecast is multiplied by the capacity of the target series
at the origin (D-31, D-33). Training: 2020 to 2024, ending at the latest at the origin of
2025-01-01 and, for uevm, at its publication cutoff. Probabilistic baselines: point forecast
plus empirical quantiles (19 levels) of the normalized training errors by delivery hour (D-34,
D-35). Validation days without main-run weather (D-26) are removed. All baselines are evaluated
on the same hours. Outputs: reports/baselines/ (CSV and PNG).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.data import eda
from src.data import fetch_weather as fw
from src.data.audit_kgup_eak import DAYTIME_SHARE, daytime_mask
from src.data.build_master import OUT_PATH as MASTER_PATH
from src.data.fetch_epias import TZ
from src.features import capacity as cap
from src.features.info_set import MAIN_RUN, origin
from src.models import baselines as bl

OUT_DIR = Path("reports/baselines")
TEST_START = pd.Timestamp("2026-01-01", tz=TZ)
TRAIN_START = pd.Timestamp("2020-01-01", tz=TZ)
VALIDATION = (pd.Timestamp("2025-01-01", tz=TZ), pd.Timestamp("2025-12-31", tz=TZ))
TEST = (pd.Timestamp("2026-01-01", tz=TZ), pd.Timestamp("2026-09-30", tz=TZ))  # D-30, D-38
BASELINES = ["last_value", "same_hour_d2", "same_hour_d7", "climatology"]
CASES: dict[str, dict[str, object]] = {
    "wind": {"target": "wind_rt", "lag": "wind_rt", "target_cutoff": cap.rt_cutoff,
             "daytime": False},
    "solar": {"target": "sun_uevm", "lag": "sun_rt", "target_cutoff": cap.uevm_cutoff,
              "daytime": True},
}


# ---------------------------------------------------------------- forecasts


def point_forecasts(x_norm_src: pd.Series, cap_x: pd.Series, days: pd.DatetimeIndex
                    ) -> dict[str, pd.Series]:
    """Normalized lag baselines: raw lag values divided by the lag capacity of day D."""
    hours = bl.delivery_hours(days)
    c = cap.per_hour(cap_x, hours)
    return {"last_value": bl.last_value(x_norm_src, days) / c,
            "same_hour_d2": bl.same_hour(x_norm_src, days, 2) / c,
            "same_hour_d7": bl.same_hour(x_norm_src, days, 7) / c}


def pinball(y: pd.Series, q: pd.DataFrame) -> float:
    """Mean quantile loss over hours and levels (columns are the levels)."""
    levels = np.asarray(q.columns, dtype=float)
    diff = y.to_numpy()[:, None] - q.to_numpy()
    return float(np.mean(np.maximum(levels * diff, (levels - 1) * diff)))


def interval(q: pd.DataFrame, lo: float, hi: float) -> tuple[pd.Series, pd.Series]:
    cols = {round(float(c), 2): c for c in q.columns}
    return q[cols[lo]], q[cols[hi]]


def metrics(y: pd.Series, point: pd.Series, q: pd.DataFrame, scale: pd.Series
            ) -> dict[str, float]:
    """Point and probabilistic metrics in MWh; MAE, RMSE and pinball also normalized."""
    e = y - point
    out = {"hours": len(y), "mae_mwh": e.abs().mean(), "rmse_mwh": np.sqrt((e ** 2).mean()),
           "mae_norm": (e / scale).abs().mean(), "rmse_norm": np.sqrt(((e / scale) ** 2).mean()),
           "pinball_mwh": pinball(y, q), "pinball_norm": pinball(y / scale, q.div(scale, axis=0))}
    for width, (lo, hi) in bl.INTERVALS.items():
        low, high = interval(q, lo, hi)
        out[f"coverage_{width}"] = ((y >= low) & (y <= high)).mean()
        out[f"width_{width}_mwh"] = (high - low).mean()
    return out


# ---------------------------------------------------------------- one case


def baseline_forecasts(master: pd.DataFrame, name: str, gap_days: set[str],
                       daytime_share: float = DAYTIME_SHARE,
                       period: tuple[pd.Timestamp, pd.Timestamp] = VALIDATION
                       ) -> dict[str, object]:
    """Normalized point forecasts of the four baselines for 2020 to 2025, their training error
    quantiles, the target and capacity, and the common evaluation hours `ev` of 2025.
    `daytime_share`: threshold of the solar daytime rule (D-20; sensitivity only).
    `period`: evaluated days (VALIDATION; TEST only for the single test run of D-38). Training
    ends at the origin of the first evaluated day (for uevm at its cutoff), so for TEST it
    holds training plus validation data (D-37)."""
    spec = CASES[name]
    target_cutoff: Callable[[pd.DatetimeIndex], pd.DatetimeIndex] = spec["target_cutoff"]
    y_raw, x_raw = master[spec["target"]], master[spec["lag"]]
    mask = (daytime_mask(master["sun_rt"], daytime_share) if spec["daytime"]
            else pd.Series(True, master.index))

    days = pd.date_range(TRAIN_START, period[1], freq="D")
    hours = bl.delivery_hours(days)
    cap_y = cap.capacity(y_raw, days, target_cutoff(days))
    cap_x = cap.capacity(x_raw, days, cap.rt_cutoff(days))
    cy = cap.per_hour(cap_y, hours)
    y = y_raw.reindex(hours).where(mask.reindex(hours, fill_value=False))
    y_norm = y / cy

    first_val = pd.DatetimeIndex([period[0]])
    train_end = min(origin(period[0]), target_cutoff(first_val)[0])
    train_days = days[days < period[0]]
    val_days = days[(days >= period[0]) & ~days.strftime("%Y-%m-%d").isin(gap_days)]

    fc = point_forecasts(x_raw, cap_x, days)
    table = bl.fit_climatology(y_norm, train_end)
    fc["climatology"] = pd.concat([bl.climatology(table, train_days, train_end, in_sample=True),
                                   bl.climatology(table, val_days, train_end)])

    val_hours = bl.delivery_hours(val_days)
    common = y.reindex(val_hours).notna() & cy.reindex(val_hours).notna()
    for f in fc.values():
        common &= f.reindex(val_hours).notna()
    ev = val_hours[common.to_numpy()]
    eqs = {b: bl.error_quantiles(fc[b], y_norm, train_end) for b in BASELINES}
    return {"spec": spec, "y": y, "y_norm": y_norm, "cy": cy, "fc": fc, "eq": eqs, "ev": ev,
            "train_end": train_end, "days": days, "val_days": val_days, "cap_y": cap_y,
            "cap_x": cap_x}


def baseline_mwh(out: dict[str, object], b: str, hours: pd.DatetimeIndex
                 ) -> tuple[pd.Series, pd.DataFrame]:
    """Point and quantile forecasts of baseline `b` in MWh on `hours`."""
    cy = out["cy"].reindex(hours)
    f = out["fc"][b].reindex(hours)
    return f * cy, bl.quantile_forecast(f, out["eq"][b]).mul(cy, axis=0)


def run_case(master: pd.DataFrame, name: str, gap_days: set[str]) -> dict[str, pd.DataFrame]:
    out = baseline_forecasts(master, name, gap_days)
    spec, y, y_norm, cy, fc, ev = (out[k] for k in ("spec", "y", "y_norm", "cy", "fc", "ev"))
    train_end, days, val_days = out["train_end"], out["days"], out["val_days"]
    cap_y, cap_x = out["cap_y"], out["cap_x"]
    rows, by_hour, eq_rows = [], [], []
    for b in BASELINES:
        f, eq = fc[b], out["eq"][b]
        point, q_mwh = baseline_mwh(out, b, ev)
        rows.append({"case": name, "baseline": b,
                     **metrics(y.reindex(ev), point, q_mwh, cy.reindex(ev))})
        err = (y.reindex(ev) - point).abs()
        for h, v in err.groupby(err.index.hour).mean().items():
            by_hour.append({"case": name, "baseline": b, "hour": h, "mae_mwh": v})
        train_err = (y_norm - f)[(y_norm - f).index < train_end].dropna()
        eq_rows.append(eq.assign(case=name, baseline=b,
                                 training_hours=train_err.groupby(train_err.index.hour).size())
                       .reset_index(names="hour"))
    info = pd.DataFrame([{
        "case": name, "target": spec["target"], "lag_source": spec["lag"],
        "train_end_exclusive": train_end.isoformat(),
        "training_hours_with_capacity": int(y_norm[y_norm.index < train_end].notna().sum()),
        "first_day_with_target_capacity": str(cap_y.first_valid_index().date()),
        "first_day_with_lag_capacity": str(cap_x.first_valid_index().date()),
        "validation_days": len(val_days), "gap_days_removed": int(
            days[days >= VALIDATION[0]].strftime("%Y-%m-%d").isin(gap_days).sum()),
        "evaluated_hours": len(ev),
        "mean_target_capacity_2025": cap_y[cap_y.index >= VALIDATION[0]].mean(),
        "mean_lag_capacity_2025": cap_x[cap_x.index >= VALIDATION[0]].mean()}])
    return {"metrics": pd.DataFrame(rows), "mae_by_hour": pd.DataFrame(by_hour),
            "error_quantiles": pd.concat(eq_rows, ignore_index=True), "info": info}


# ---------------------------------------------------------------- figures


def mae_plot(m: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.6))
    for ax, (case, g) in zip(axes, m.groupby("case", sort=False), strict=True):
        g = g.set_index("baseline").loc[BASELINES[::-1]]
        ax.barh(g.index, g["mae_mwh"], color=eda.SERIES[0], height=0.5)
        for i, v in enumerate(g["mae_mwh"]):
            ax.annotate(f"{v:,.0f}", (v, i), xytext=(4, 0), textcoords="offset points",
                        va="center", fontsize=8, color=eda.INK_2)
        eda.style(ax, f"{case}: MAE, validation 2025", "MAE (MWh per hour)", "")
        ax.set_xlim(0, g["mae_mwh"].max() * 1.15)
    eda.save(fig, "mae_by_baseline.png", OUT_DIR)


def hour_plot(h: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for ax, (case, g) in zip(axes, h.groupby("case", sort=False), strict=True):
        for i, b in enumerate(BASELINES):
            s = g[g["baseline"] == b]
            ax.plot(s["hour"], s["mae_mwh"], color=eda.SERIES[i], linewidth=2, marker="o",
                    markersize=4, label=b)
        eda.style(ax, f"{case}: MAE by delivery hour, validation 2025",
                  "Delivery hour (Europe/Istanbul)", "MAE (MWh per hour)")
        ax.set_ylim(0, None)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=8, ncol=4, loc="lower center")
    eda.save(fig, "mae_by_hour.png", OUT_DIR, rect=(0, 0.07, 1, 1))


def coverage_plot(m: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.6))
    for ax, (case, g) in zip(axes, m.groupby("case", sort=False), strict=True):
        g = g.set_index("baseline").loc[BASELINES]
        x = np.arange(len(g))
        for i, width in enumerate(bl.INTERVALS):
            ax.plot(x, g[f"coverage_{width}"], linestyle="none", marker="o", markersize=8,
                    color=eda.SERIES[i], label=f"{width}% interval")
            ax.axhline(width / 100, color=eda.SERIES[i], linewidth=1, linestyle="--")
        ax.set_xticks(x, g.index)
        eda.style(ax, f"{case}: interval coverage, validation 2025 (dashed: nominal)", "",
                  "Coverage")
        ax.set_ylim(0.5, 1)
        ax.legend(frameon=False, fontsize=8, loc="lower left")
    eda.save(fig, "interval_coverage.png", OUT_DIR)


# ---------------------------------------------------------------- main


def main() -> int:
    master = pd.read_parquet(MASTER_PATH)
    master = master[master.index < TEST_START]  # the test year is not read (D-38)
    gaps = fw.load_known_gaps(fw.KNOWN_GAPS_PATH)
    gap_days = fw.known_gap_days(gaps, MAIN_RUN, permanent_only=False)
    out: dict[str, list[pd.DataFrame]] = {}
    for name in CASES:
        for key, t in run_case(master, name, gap_days).items():
            out.setdefault(key, []).append(t)
    tables = {k: pd.concat(v, ignore_index=True) for k, v in out.items()}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for key, t in tables.items():
        t.to_csv(OUT_DIR / f"{key}.csv", index=False, float_format="%.5f")
    mae_plot(tables["metrics"])
    hour_plot(tables["mae_by_hour"])
    coverage_plot(tables["metrics"])
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        print(tables["info"].T.to_string())
        print(tables["metrics"].to_string(index=False, float_format=lambda v: f"{v:.4f}"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
