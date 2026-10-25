"""Check of the normalizer candidates (a), (b), (c) of the EDA (D-18 (d)). No model, no network.

Usage:
    python -m src.data.normalization_check

Two questions, numbers only (the window is not chosen here):
1. Seasonal cycle: monthly mean profile (12 calendar months) per year of the raw and the
   normalized series. Relative amplitude = (max - min) / mean of the monthly means of one year;
   `ratio_to_raw` = relative amplitude of a candidate / relative amplitude of the raw series in
   the same year (1 = the candidate keeps the raw seasonal amplitude, 0 = it removes it).
2. Wind ramps: hours whose change from the previous hour of the normalized value is at least
   0.05, 0.10, 0.15, next to the raw counts (500, 1000, 1500 MWh). Each hour is divided by its
   own normalizer, so the change mixes the change of generation and of the normalizer.

Series as in src/data/eda.py: wind = wind_rt (all hours), solar = sun_uevm on D-20 daytime
hours. Outputs: reports/eda/normalization_check/ (CSV and PNG).
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from src.data import eda
from src.data.audit_kgup_eak import daytime_mask
from src.data.build_master import OUT_PATH as MASTER_PATH

OUT_DIR = eda.OUT_DIR / "normalization_check"
CANDIDATES = ["a_max_365d", "b_p99_365d", "c_p99_90d"]
RAW = "raw"
RAMP_THRESHOLDS_NORM = (0.05, 0.10, 0.15)
SUMMARY_YEARS = (2021, 2025)  # full calendar years with full 365-day windows


def normalized(raw: pd.Series, mask: pd.Series | None = None) -> dict[str, pd.Series]:
    """Raw series and each candidate's normalized series (NaN outside `mask`)."""
    use = pd.Series(True, index=raw.index) if mask is None else mask.fillna(False)
    out = {RAW: raw.where(use)}
    for name in CANDIDATES:
        window, q = eda.NORMALIZERS[name]
        norm = eda.normalizer(raw, window, q)
        out[name] = (raw / norm.where(norm > 0)).where(use)
    return out


def monthly_profile(s: pd.Series) -> pd.DataFrame:
    """Mean by year (rows) and calendar month (columns)."""
    d = s.dropna()
    out = d.groupby([d.index.year, d.index.month]).mean().unstack()
    out.index.name, out.columns.name = "year", "month"
    return out


def amplitude(series_by_name: dict[str, pd.Series]) -> pd.DataFrame:
    """Per candidate and year: seasonal amplitude of the monthly means and its ratio to raw."""
    rows = []
    profiles = {name: monthly_profile(s) for name, s in series_by_name.items()}
    raw = profiles[RAW]
    for name, p in profiles.items():
        for year, row in p.iterrows():
            row = row.dropna()
            raw_row = raw.loc[year, row.index]
            amp = (row.max() - row.min()) / row.mean()
            raw_amp = (raw_row.max() - raw_row.min()) / raw_row.mean()
            rows.append({"candidate": name, "year": year, "months": len(row),
                         "mean_of_months": row.mean(), "min_month_value": row.min(),
                         "max_month_value": row.max(), "trough_month": int(row.idxmin()),
                         "peak_month": int(row.idxmax()), "relative_amplitude": amp,
                         "ratio_to_raw": amp / raw_amp,
                         "corr_with_raw_profile": row.corr(raw_row)})
    return pd.DataFrame(rows)


def amplitude_summary(amp: pd.DataFrame, years: tuple[int, int] = SUMMARY_YEARS) -> pd.DataFrame:
    t = amp[amp["year"].between(*years)]
    g = t.groupby("candidate", sort=False)
    return pd.DataFrame({
        "years": g.size(), "mean_relative_amplitude": g["relative_amplitude"].mean(),
        "mean_ratio_to_raw": g["ratio_to_raw"].mean(), "min_ratio_to_raw": g["ratio_to_raw"].min(),
        "max_ratio_to_raw": g["ratio_to_raw"].max(),
        "mean_corr_with_raw_profile": g["corr_with_raw_profile"].mean()}).reset_index()


def hourly_change(s: pd.Series) -> pd.Series:
    """Change from the previous hour, only between consecutive hours."""
    d = s.diff()
    return d[s.index.to_series().diff() == pd.Timedelta(hours=1)].dropna()


def ramp_counts(series_by_name: dict[str, pd.Series]) -> pd.DataFrame:
    """Per year: std of the hourly change and counts of large changes, raw and normalized."""
    rows: dict[int, dict[str, float]] = {}
    for name, s in series_by_name.items():
        d = hourly_change(s)
        thresholds = eda.RAMP_THRESHOLDS_MWH if name == RAW else RAMP_THRESHOLDS_NORM
        for year, g in d.groupby(d.index.year):
            row = rows.setdefault(year, {"year": year})
            row[f"{name}_hours"] = len(g)
            row[f"{name}_std"] = g.std()
            for th in thresholds:
                row[f"{name}_abs_ge_{th:g}"] = int((g.abs() >= th).sum())
    return pd.DataFrame(list(rows.values()))


def window_full_share(index: pd.DatetimeIndex) -> pd.DataFrame:
    rows = []
    for name in CANDIDATES:
        full = eda.window_full(index, eda.NORMALIZERS[name][0])
        for year, g in full.groupby(full.index.year):
            rows.append({"candidate": name, "year": year, "window_full_share": g.mean()})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- figures


def profile_panels(profiles: dict[str, pd.DataFrame], title: str, unit: str, name: str) -> None:
    fig, axes = plt.subplots(1, 4, figsize=(13, 4.2))
    for ax, (cand, p) in zip(axes, profiles.items(), strict=True):
        for i, (year, row) in enumerate(p.iterrows()):
            ax.plot(row.index, row.to_numpy(dtype=float), color=eda.ORDINAL_YEARS[i % 7],
                    linewidth=2, label=str(year))
        ylabel = unit if cand == RAW else "Normalized"
        eda.style(ax, cand, "Month", ylabel)
        ax.set_xticks(range(1, 13))
        if cand != RAW:
            ax.set_ylim(0, None)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=8, ncol=7, loc="lower center")
    fig.suptitle(title, color=eda.INK, x=0.01, ha="left", fontsize=11)
    eda.save(fig, name, OUT_DIR, rect=(0, 0.08, 1, 1))


def ramp_panels(table: pd.DataFrame, name: str) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8))
    for i, th in enumerate(eda.RAMP_THRESHOLDS_MWH[:2]):
        axes[0].plot(table["year"], table[f"raw_abs_ge_{th:g}"], color=eda.SERIES[i],
                     linewidth=2, marker="o", markersize=5, label=f"|change| >= {th} MWh")
    eda.style(axes[0], "Raw wind (rt-gen)", "Year", "Hours")
    axes[0].legend(frameon=False, fontsize=8)
    for i, cand in enumerate(CANDIDATES):
        axes[1].plot(table["year"], table[f"{cand}_abs_ge_0.1"], color=eda.SERIES[i],
                     linewidth=2, marker="o", markersize=5, label=f"{cand}, |change| >= 0.10")
    eda.style(axes[1], "Normalized wind", "Year", "Hours")
    axes[1].legend(frameon=False, fontsize=8)
    fig.suptitle("Hours with a large change from the previous hour, by year (2026: Jan to Sep)",
                 color=eda.INK, x=0.01, ha="left", fontsize=11)
    eda.save(fig, name, OUT_DIR)


# ---------------------------------------------------------------- main


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    master = pd.read_parquet(MASTER_PATH)
    day = daytime_mask(master["sun_rt"])
    unit = "MWh per hour (not verified)"
    tables: dict[str, pd.DataFrame] = {"window_full_share": window_full_share(master.index)}
    for key, raw, mask, label in (("wind", master["wind_rt"], None, "Wind (rt-gen), all hours"),
                                  ("solar", master["sun_uevm"], day,
                                   "Solar (uevm), daytime hours")):
        series_by_name = normalized(raw, mask)
        profiles = {name: monthly_profile(s) for name, s in series_by_name.items()}
        for name, p in profiles.items():
            tables[f"{key}_monthly_profile_{name}"] = p.reset_index()
        amp = amplitude(series_by_name)
        tables[f"{key}_seasonal_amplitude"] = amp
        tables[f"{key}_seasonal_amplitude_summary"] = amplitude_summary(amp)
        profile_panels(profiles, f"{label}: monthly mean by year, raw and normalized", unit,
                       f"{key}_monthly_profile.png")
        if key == "wind":
            tables["wind_ramps_raw_vs_normalized"] = ramp_counts(series_by_name)
            ramp_panels(tables["wind_ramps_raw_vs_normalized"], "wind_ramps.png")

    with pd.option_context("display.width", 250, "display.max_columns", 40,
                           "display.max_rows", 200):
        for name, t in tables.items():
            t.to_csv(OUT_DIR / f"{name}.csv", index=False, float_format="%.5f")
            if "monthly_profile" not in name and name != "window_full_share":
                print(f"\n== {name}\n{t.to_string(index=False, float_format='%.4f')}")
    print(f"\nwritten: {len(tables)} CSV and {len(list(OUT_DIR.glob('*.png')))} PNG in {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
