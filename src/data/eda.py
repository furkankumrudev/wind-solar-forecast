"""Exploratory analysis of the hourly master table (no weather data, no model).

Usage:
    python -m src.data.eda

Series: wind = wind_rt (rt-gen), solar = sun_uevm (uevm) on daytime hours of D-20 (rule on the
rt-gen solar profile). Every figure in reports/eda/ has a CSV with the numbers next to it.
Numbers only; no interpretation is made here.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

from src.data.audit_kgup_eak import daytime_mask
from src.data.build_master import OUT_PATH as MASTER_PATH

OUT_DIR = Path("reports/eda")
LAGS = (1, 2, 3, 6, 12, 24, 48, 168)
RAMP_THRESHOLDS_MWH = (500, 1000, 1500)
RAMP_THRESHOLD_SHARE = 0.10  # of the normalizer (a), as a second, scale-free count
CORR_COLUMNS = ["wind_rt", "sun_uevm", "ptf", "smf", "load_plan", "consumption"]
# Normalizer candidates: window ending before hour t (closed="left"), so only the past is used.
NORMALIZERS = {
    "a_max_365d": ("365D", None),
    "b_p99_365d": ("365D", 0.99),
    "c_p99_90d": ("90D", 0.99),
    "d_max_all_time": (None, None),
}

# Reference palette of the dataviz skill (light mode), validated with validate_palette.js.
SURFACE, INK, INK_2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
BLUE_RAMP = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
ORDINAL_YEARS = ["#86b6ef", "#6da7ec", "#5598e7", "#3987e5", "#256abf", "#184f95", "#0d366b"]
DIVERGING = LinearSegmentedColormap.from_list(
    "blue_red", ["#2a78d6", "#f0efec", "#e34948"])
SEQUENTIAL = LinearSegmentedColormap.from_list("blue", BLUE_RAMP)


# ---------------------------------------------------------------- computations


def series(master: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Wind on all hours and solar on daytime hours (NaN elsewhere)."""
    day = daytime_mask(master["sun_rt"])
    return master["wind_rt"], master["sun_uevm"].where(day)


def profile(s: pd.Series, by: str) -> pd.DataFrame:
    """Mean by hour of day (columns) and by calendar month or year (rows)."""
    key = s.index.month if by == "month" else s.index.year
    out = s.groupby([key, s.index.hour]).mean().unstack()
    out.index.name, out.columns.name = by, "hour"
    return out


def yearly_mean(s: pd.Series) -> pd.DataFrame:
    g = s.dropna().groupby(s.dropna().index.year)
    return pd.DataFrame({"hours": g.size(), "mean": g.mean(), "max": g.max()})


def acf(s: pd.Series, lags: tuple[int, ...] = LAGS) -> dict[int, float]:
    """Correlation of s(t) with s(t - lag) on hours where both exist (hourly index)."""
    return {lag: s.corr(s.shift(lag, freq="h").reindex(s.index)) for lag in lags}


def acf_table(wind: pd.Series, sun: pd.Series) -> pd.DataFrame:
    rows = []
    for name, s in (("wind_rt", wind), ("sun_uevm_daytime", sun)):
        for year, g in [("all", s), *s.groupby(s.index.year)]:
            for lag, r in acf(g).items():
                rows.append({"series": name, "year": str(year), "lag_hours": lag, "acf": r})
    return pd.DataFrame(rows)


def normalizer(s: pd.Series, window: str | None, q: float | None) -> pd.Series:
    """Visible capacity at hour t from hours strictly before t (no look-ahead)."""
    if window is None:
        return s.expanding().max().shift(1)
    roll = s.rolling(window, closed="left")
    return roll.max() if q is None else roll.quantile(q)


def window_full(index: pd.DatetimeIndex, window: str | None) -> pd.Series:
    """True where the window lies completely after the start of the series."""
    if window is None:
        return pd.Series(True, index=index)
    return pd.Series(index - pd.Timedelta(window) >= index[0], index=index)


def normalization(raw: pd.Series, mask: pd.Series | None = None) -> pd.DataFrame:
    """Per candidate and year: mean normalized value on the hours of `mask` (all if None)."""
    rows = []
    use = pd.Series(True, index=raw.index) if mask is None else mask.fillna(False)
    for name, (window, q) in NORMALIZERS.items():
        norm = normalizer(raw, window, q)
        z = (raw / norm.where(norm > 0))[use]
        full = window_full(raw.index, window)[use]
        for year, g in z.groupby(z.index.year):
            rows.append({"candidate": name, "year": year, "hours": int(g.notna().sum()),
                         "mean_normalized": g.mean(), "p95_normalized": g.quantile(0.95),
                         "share_above_1": (g > 1).mean(),
                         "window_full_share": full[full.index.year == year].mean(),
                         "mean_normalizer": norm[use][norm[use].index.year == year].mean()})
    out = pd.DataFrame(rows)
    raw_y = raw[use].groupby(raw[use].index.year).mean()
    out["mean_raw"] = out["year"].map(raw_y)
    return out


def drift(norm_table: pd.DataFrame, from_year: int = 2021) -> pd.DataFrame:
    """Spread of yearly means per candidate (years with a full window, from `from_year`)."""
    t = norm_table[norm_table["year"] >= from_year]
    g = t.groupby("candidate")["mean_normalized"]
    out = pd.DataFrame({"years": g.size(), "min": g.min(), "max": g.max(),
                        "range": g.max() - g.min(), "cv": g.std() / g.mean()})
    raw = t.groupby("year")["mean_raw"].first()
    out.loc["raw (not normalized)"] = [len(raw), raw.min(), raw.max(), raw.max() - raw.min(),
                                       raw.std() / raw.mean()]
    return out.reset_index(names="candidate")


def ramps(wind: pd.Series) -> tuple[pd.DataFrame, pd.Series]:
    """Hourly change of wind; per year: quantiles and counts of large changes."""
    d = wind.diff()
    d = d[wind.index.to_series().diff() == pd.Timedelta(hours=1)]
    norm = normalizer(wind, "365D", None)
    share = (d.abs() / norm.reindex(d.index)).where(norm.reindex(d.index) > 0)
    rows = []
    for year, g in d.dropna().groupby(d.dropna().index.year):
        row = {"year": year, "hours": len(g), "std": g.std(),
               **{f"p{int(q * 100)}": g.quantile(q) for q in (0.01, 0.05, 0.5, 0.95, 0.99)},
               "max_up": g.max(), "max_down": g.min()}
        for th in RAMP_THRESHOLDS_MWH:
            row[f"hours_abs_ge_{th}"] = int((g.abs() >= th).sum())
        s = share[share.index.year == year]
        row[f"hours_abs_ge_{int(RAMP_THRESHOLD_SHARE * 100)}pct_of_a_max_365d"] = int(
            (s >= RAMP_THRESHOLD_SHARE).sum())
        rows.append(row)
    return pd.DataFrame(rows), d


def correlation(master: pd.DataFrame, method: str) -> pd.DataFrame:
    return master[CORR_COLUMNS].corr(method=method)


def wind_by_status(master: pd.DataFrame) -> pd.DataFrame:
    d = master[["wind_rt", "system_status"]].dropna()
    rows = []
    for year, g in [("all", d), *d.groupby(d.index.year)]:
        for status, h in g.groupby("system_status"):
            rows.append({"year": str(year), "system_status": status, "hours": len(h),
                         "mean_wind_rt": h["wind_rt"].mean(),
                         "median_wind_rt": h["wind_rt"].median()})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- figures


def style(ax: plt.Axes, title: str, xlabel: str, ylabel: str) -> None:
    ax.set_facecolor(SURFACE)
    ax.set_title(title, color=INK, loc="left", fontsize=11)
    ax.set_xlabel(xlabel, color=INK_2)
    ax.set_ylabel(ylabel, color=INK_2)
    ax.tick_params(colors=INK_2, labelsize=8)
    ax.grid(color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)


def save(fig: plt.Figure, name: str, out_dir: Path = OUT_DIR,
         rect: tuple[float, float, float, float] = (0, 0, 1, 1)) -> None:
    fig.patch.set_facecolor(SURFACE)
    fig.tight_layout(rect=rect)
    fig.savefig(out_dir / name, dpi=150, facecolor=SURFACE)
    plt.close(fig)


def heatmap(table: pd.DataFrame, title: str, unit: str, name: str) -> None:
    fig, ax = plt.subplots(figsize=(9, 4))
    im = ax.imshow(table.to_numpy(dtype=float), aspect="auto", cmap=SEQUENTIAL,
                   interpolation="nearest")
    ax.set_xticks(range(len(table.columns)), table.columns)
    ax.set_yticks(range(len(table.index)), table.index)
    style(ax, title, "Hour of day (Europe/Istanbul)", "Month")
    ax.grid(False)
    cb = fig.colorbar(im, ax=ax)
    cb.set_label(unit, color=INK_2)
    cb.ax.tick_params(colors=INK_2, labelsize=8)
    save(fig, name)


def year_lines(table: pd.DataFrame, title: str, unit: str, name: str) -> None:
    fig, ax = plt.subplots(figsize=(9, 4))
    for i, (year, row) in enumerate(table.iterrows()):
        color = ORDINAL_YEARS[i % len(ORDINAL_YEARS)]
        ax.plot(row.index, row.to_numpy(dtype=float), color=color, linewidth=2, label=str(year))
    style(ax, title, "Hour of day (Europe/Istanbul)", unit)
    ax.legend(frameon=False, fontsize=8, ncol=7, loc="upper center", bbox_to_anchor=(0.5, -0.18))
    save(fig, name)


def ramp_hist(d: pd.Series, name: str) -> None:
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.hist(d.dropna(), bins=np.arange(-3000, 3001, 100), color=SERIES[0],
            edgecolor=SURFACE, linewidth=1)
    style(ax, "Hourly change of wind generation (rt-gen), 2020 to 2026",
          "Change from previous hour (MWh per hour, unit not verified)", "Hours")
    save(fig, name)


def acf_plot(table: pd.DataFrame, name: str) -> None:
    t = table[table["year"] == "all"]
    fig, ax = plt.subplots(figsize=(9, 4))
    labels = {"wind_rt": "Wind (rt-gen)", "sun_uevm_daytime": "Solar (uevm, daytime)"}
    for i, (s, g) in enumerate(t.groupby("series", sort=False)):
        x = range(len(g))
        ax.plot(x, g["acf"], color=SERIES[i], linewidth=2, marker="o", markersize=5,
                label=labels[s])
        ax.annotate(labels[s], (len(g) - 1, g["acf"].iloc[-1]), xytext=(6, 0),
                    textcoords="offset points", fontsize=8, color=INK_2, va="center")
    ax.set_xticks(range(len(LAGS)), [str(lag) for lag in LAGS])
    ax.set_ylim(0, 1)
    style(ax, "Autocorrelation by lag, 2020 to 2026", "Lag (hours)", "Correlation")
    ax.legend(frameon=False, fontsize=8)
    save(fig, name)


def normalization_plot(table: pd.DataFrame, title: str, name: str) -> None:
    fig, ax = plt.subplots(figsize=(9, 4))
    for i, (cand, g) in enumerate(table.groupby("candidate", sort=False)):
        # (a) and (d) nearly coincide; (d) is dashed so both stay visible.
        ax.plot(g["year"], g["mean_normalized"], color=SERIES[i], linewidth=2, marker="o",
                markersize=5, label=cand, linestyle="--" if cand.startswith("d_") else "-")
    style(ax, title, "Year", "Mean normalized generation")
    ax.legend(frameon=False, fontsize=8, ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.18))
    save(fig, name)


def corr_plot(c: pd.DataFrame, title: str, name: str) -> None:
    fig, ax = plt.subplots(figsize=(6.5, 5))
    im = ax.imshow(c.to_numpy(), cmap=DIVERGING, vmin=-1, vmax=1)
    ax.set_xticks(range(len(c)), c.columns, rotation=45, ha="right")
    ax.set_yticks(range(len(c)), c.index)
    for i in range(len(c)):
        for j in range(len(c)):
            ax.text(j, i, f"{c.iat[i, j]:.2f}", ha="center", va="center", fontsize=8, color=INK)
    style(ax, title, "", "")
    ax.grid(False)
    fig.colorbar(im, ax=ax)
    save(fig, name)


# ---------------------------------------------------------------- main


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    master = pd.read_parquet(MASTER_PATH)
    wind, sun = series(master)
    unit = "MWh per hour (not verified)"

    tables: dict[str, pd.DataFrame] = {}
    for key, s, label in (("wind", wind, "Wind (rt-gen)"), ("solar", sun, "Solar (uevm)")):
        pm, py = profile(s, "month"), profile(s, "year")
        tables[f"{key}_profile_month_hour"] = pm.reset_index()
        tables[f"{key}_profile_year_hour"] = py.reset_index()
        tables[f"{key}_yearly_mean"] = yearly_mean(s).reset_index(names="year")
        sub = ", daytime hours" if key == "solar" else ""
        heatmap(pm, f"{label}: mean by month and hour, 2020 to 2026{sub}", unit,
                f"{key}_profile_month_hour.png")
        year_lines(py, f"{label}: mean daily profile by year{sub}", unit,
                   f"{key}_profile_year_hour.png")

    ramp_table, d = ramps(wind)
    tables["wind_ramps_by_year"] = ramp_table
    ramp_hist(d, "wind_ramp_hist.png")

    acf_t = acf_table(wind, sun)
    tables["acf"] = acf_t
    acf_plot(acf_t, "acf.png")

    day = daytime_mask(master["sun_rt"])
    for key, raw, mask, label in (("wind", master["wind_rt"], None, "Wind (rt-gen), all hours"),
                                  ("solar", master["sun_uevm"], day,
                                   "Solar (uevm), daytime hours")):
        nt = normalization(raw, mask)
        tables[f"{key}_normalization_by_year"] = nt
        tables[f"{key}_normalization_drift"] = drift(nt)
        normalization_plot(nt, f"{label}: mean normalized generation by year",
                           f"{key}_normalization.png")

    for method in ("pearson", "spearman"):
        c = correlation(master, method)
        tables[f"correlation_{method}"] = c.reset_index(names="column")
        corr_plot(c, f"Correlation ({method.capitalize()}), all hours, 2020 to 2026",
                  f"correlation_{method}.png")
    tables["wind_by_system_status"] = wind_by_status(master)

    with pd.option_context("display.width", 250, "display.max_columns", 40,
                           "display.max_rows", 200):
        for name, t in tables.items():
            t.to_csv(OUT_DIR / f"{name}.csv", index=False, float_format="%.5f")
            if "profile" not in name and name != "acf":
                print(f"\n== {name}\n{t.to_string(index=False, float_format='%.4f')}")
    print(f"\nwritten: {len(tables)} CSV and {len(list(OUT_DIR.glob('*.png')))} PNG in {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
