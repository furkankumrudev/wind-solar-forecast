"""More results of the Data view (D-58 update): the saved tables of reports/test that the
dashboard shows in its detail sections, each with a table, its sources and its CSV, and a chart
where the dashboard has one. Not here: the hourly selection and the fixed-τ what-if of the
dashboard (exploratory, 2025 only).

Every value comes from the CSVs through the readers of src/app/dashboard_data; nothing is
recomputed. Text here (titles, one-line descriptions, notes) holds labels only, no result
number (tests/test_site_more.py).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import altair as alt
import pandas as pd

from src.app import dashboard_charts as ch
from src.app import dashboard_data as dd
from src.app import dashboard_story as story

P25, P26 = dd.PERIODS[2025], dd.PERIODS[2026]
POSTHOC = dd.POSTHOC_LABEL  # 'post-hoc, not pre-registered'
CASES = ("wind", "solar")
MAIN_MODEL = "lightgbm_B"


def _num(fmt: str) -> Callable[[object], str]:
    def fn(x: object) -> str:
        if x is None or pd.isna(x):
            return ""
        return format(x, fmt).replace("-", "−")
    return fn


def _pct(digits: int) -> Callable[[object], str]:
    def fn(x: object) -> str:
        if x is None or pd.isna(x):
            return ""
        return story.pct(float(x), digits)
    return fn


def _text(x: object) -> str:
    """A cell of a table kept as the text of the CSV (post-hoc tables)."""
    return "" if x is None or pd.isna(x) else str(x)


INT, MWH, TL0, TAU = _num(",.0f"), _num(",.1f"), _num(",.0f"), _num(".3f")
LEVEL, SHARE1, PCT2 = _num(".2f"), _pct(1), _pct(2)

FAMILY = {"lightgbm": "LightGBM", "linear": "Linear QR"}
CASE_NAME = {"wind": "Wind", "solar": "Solar"}
MODEL_NAME = {f"{fam}_{t}": f"{name} {t}" for fam, name in FAMILY.items() for t in "AB"}
# comparison column of comparisons.csv -> words (as in the five main comparisons)
COMPARISON_WORDS = {"tau_cal_vs_median_uncal": "our rule vs point-forecast bid",
                    "tau_cal_vs_tau_uncal": "calibration of the τ̂ bid",
                    "B_vs_A": "weather forecasts (track B vs A)"}
ROLE_ORDER = ("primary", "secondary_1_calibration", "secondary_2_weather", "secondary_3_solar",
              "secondary_4_linear", "additional")
ANALYSES = {"tau_window": "τ window", "weather_run": "Weather run",
            "daytime_share": "Solar daytime threshold"}  # in this order
SOURCE_INTRO = "Chart: src/app/dashboard_charts."


@dataclass(frozen=True)
class Panel:
    """One chart of an item. `small`: drawn once, narrow, for small multiples side by side;
    otherwise drawn for the wide column and for phones."""

    title: str
    chart: alt.TopLevelMixin
    small: bool = False
    y_domain: tuple[float, float] | None = None  # shared by the small multiples of an item


@dataclass(frozen=True)
class Item:
    key: str  # name of the CSV and base of the ids in the page
    case: str  # 'wind', 'solar' or 'both'
    note: str  # how to read the chart or table (labels only)
    table: pd.DataFrame
    formats: dict[str, Callable[[object], str]]
    sources: list[str]
    files: tuple[Path, ...]
    panels: tuple[Panel, ...] = ()
    solar_rows: bool = False  # rows named 'Solar...' drawn in ochre (chart_theme)
    label: str = ""  # status label shown with the table


@dataclass(frozen=True)
class Entry:
    key: str
    title: str
    text: str  # one line: what it shows
    items: tuple[Item, ...]  # one item, or a wind and a solar item behind a switch
    group: str = ""  # '', 'posthoc' (diagnostics) or 'checks' (checks of recomputed numbers)


def _check(frame: pd.DataFrame, col: str, known: object) -> None:
    unknown = set(frame[col]) - set(known)
    if unknown:
        raise ValueError(f"{col}: no name for {sorted(unknown)}")


def _sorted(frame: pd.DataFrame, keys: dict[str, dict]) -> pd.DataFrame:
    """Rows in the order given per column (stable for the rest)."""
    order = pd.DataFrame({c: frame[c].map(m) for c, m in keys.items()})
    return frame.loc[order.sort_values(list(keys), kind="stable").index].reset_index(drop=True)


PERIOD_ORDER = {P25: 0, P26: 1}


# ---------------------------------------------------------------- pre-registered comparisons


def comparison_name(row: pd.Series) -> str:
    """'Wind, LightGBM B: our rule vs point-forecast bid'; the track is left out of the weather
    comparison (it compares the tracks)."""
    track = "" if row["comparison"] == "B_vs_A" else f" {row['track']}"
    return (f"{CASE_NAME[row['case']]}, {FAMILY[row['family']]}{track}: "
            f"{COMPARISON_WORDS[row['comparison']]}")


def comparisons(root: Path) -> Item:
    comp = dd.read_report(dd.COMPARISONS, root)
    for col, known in (("role", ROLE_ORDER), ("comparison", COMPARISON_WORDS),
                       ("family", FAMILY), ("case", CASE_NAME)):
        _check(comp, col, known)
    long = dd.comparisons_long(comp).rename(columns={"row": "technical"})
    long.insert(0, "name", long.apply(comparison_name, axis=1))
    if long.groupby("period")["name"].nunique().min() != len(comp):
        raise ValueError("two comparisons with the same name")
    names = {n: i for i, n in enumerate(dict.fromkeys(
        _sorted(long, {"role": {r: i for i, r in enumerate(ROLE_ORDER)}})["name"]))}
    long = _sorted(long, {"name": names, "period": PERIOD_ORDER})
    chart = ch.interval_chart(long.rename(columns={"name": "row"}),
                              "Cost reduction (positive: lower cost)")
    pct_cols = [c for c in long.columns if c.startswith("reduction")]
    tl_cols = [c for c in long.columns if c.startswith("diff_tl")]
    table = long.drop(columns="technical")
    return Item(
        key="comparisons_all", case="both", table=table, solar_rows=True,
        formats={"days": INT, **dict.fromkeys(pct_cols, PCT2), **dict.fromkeys(tl_cols, TL0)},
        panels=(Panel("", chart),),
        sources=[(f"{dd.COMPARISONS.as_posix()}: every comparison of the test plan, with its "
                  "95% intervals and reading, 2025 and 2026"),
                 (f"{SOURCE_INTRO}interval_chart on src/app/dashboard_data.comparisons_long "
                  "(rows by role: primary, secondary 1 to 4, additional)")],
        note=("Dot: estimate of the cost reduction (1 − cost of the first-named bid or track "
              "/ cost of the second). Thick bar: 95% interval with 1-day blocks; thin line: "
              f"7-day blocks. Solid: {P26}; pale: {P25}. Right of the vertical line at zero: "
              "the first-named bid or track cost less. Solar rows in ochre. Our rule: τ̂ bid on "
              "calibrated quantiles; point-forecast bid: median of the uncalibrated forecast. "
              "Reading: the rule of the test plan; days: days in the bootstrap."),
        files=(dd.COMPARISONS,))


# ---------------------------------------------------------------- sensitivity


def sensitivity_name(row: pd.Series) -> str:
    main = " (main)" if bool(row["main_setting"]) else ""
    return f"{CASE_NAME[row['case']]} {row['track']}: {row['setting']}{main}"


def sensitivity(root: Path) -> Item:
    sens = dd.sensitivity_long(dd.read_report(dd.SENSITIVITY, root))
    _check(sens, "analysis", ANALYSES)
    _check(sens, "family", FAMILY)
    main = sens.groupby(["analysis", "setting", "family", "case", "track"])["main_setting"]
    if (main.nunique() != 1).any():
        raise ValueError("the main setting differs between the periods")
    sens = _sorted(sens, {"analysis": {a: i for i, a in enumerate(ANALYSES)}})
    sens = sens.rename(columns={"row": "technical"})
    sens.insert(0, "name", sens.apply(sensitivity_name, axis=1))
    panels = []
    for analysis, title in ANALYSES.items():
        sel = sens[(sens["analysis"] == analysis) & (sens["family"] == "lightgbm")]
        panels.append(Panel(title, ch.interval_chart(
            sel.rename(columns={"name": "row"}), "Reduction (1 − our rule / point-forecast bid)")))
    pct_cols = [c for c in sens.columns if c.startswith("reduction")]
    tl_cols = [c for c in sens.columns if c.startswith("diff_tl")]
    return Item(
        key="sensitivity", case="both", table=sens.drop(columns="technical"), solar_rows=True,
        formats={"hours": INT, **dict.fromkeys(pct_cols, PCT2), **dict.fromkeys(tl_cols, TL0)},
        panels=tuple(panels),
        sources=[(f"{dd.SENSITIVITY.as_posix()}: the sensitivity analyses of the test plan, "
                  "2025 and 2026"),
                 f"{SOURCE_INTRO}interval_chart on src/app/dashboard_data.sensitivity_long"],
        note=("Reduction of our rule against the point-forecast bid when one setting is varied "
              "at a time; (main): the setting of the main run. Charts: LightGBM; the table "
              "also has linear QR. Thick bar: 95% interval with 1-day blocks; thin line: 7-day "
              f"blocks. Solid: {P26}; pale: {P25}. Solar rows in ochre."),
        files=(dd.SENSITIVITY,))


# ---------------------------------------------------------------- τ by hour


def tau_by_hour(root: Path) -> Item:
    tau = dd.tau_by_hour(root)
    _check(tau, "case", CASE_NAME)
    tau = _sorted(tau, {"case": {c: i for i, c in enumerate(CASES)}, "period": PERIOD_ORDER})
    table = tau[["period", "case", "hour", "tau", "value"]].reset_index(drop=True)
    panels = tuple(Panel(CASE_NAME[c], ch.tau_hour_chart(tau[tau["case"] == c]), small=True)
                   for c in CASES)
    return Item(
        key="tau_by_hour", case="both", table=table,
        formats={"hour": INT, "value": TAU}, panels=panels,
        sources=[(f"{path.as_posix()}: mean τ̂ and mean τ* by delivery hour ({period})")
                 for period, path in zip((P25, P26), dd.TAU_BY_HOUR.values(), strict=True)]
        + [f"{SOURCE_INTRO}tau_hour_chart on src/app/dashboard_data.tau_by_hour"],
        note=("Green: mean estimated τ̂ (from the mean costs of the same hour over the 30 days "
              "up to D−2); black: mean realized τ* (from the realized costs of the hour). "
              f"Dashed: {P25}; solid: {P26}. Dotted grey line: 0.5, the median. Solar: "
              "daytime hours only."),
        files=tuple(dd.TAU_BY_HOUR.values()))


# ---------------------------------------------------------------- monthly coverage


def tenth_below(x: float) -> float:
    return math.floor(x * 10 + 1e-9) / 10


def tenth_above(x: float) -> float:
    return math.ceil(x * 10 - 1e-9) / 10


def coverage_domain(values: pd.Series, level: int) -> tuple[float, float]:
    """Vertical scale of a coverage chart: from the tenth below the lowest month to the tenth
    above the highest, the nominal level always inside (the dashboard's chart starts at 0)."""
    nominal = level / 100
    return (min(tenth_below(float(values.min())), nominal),
            max(tenth_above(float(values.max())), nominal))


def coverage(root: Path, case: str) -> Item:
    cov = dd.coverage_long(dd.read_report(dd.MONTHLY_COVERAGE, root), case, MAIN_MODEL)
    cov = _sorted(cov, {"variant": {"uncalibrated": 0, "calibrated": 1}})
    table = cov.assign(month=cov["month_start"].dt.strftime("%Y-%m"))[
        ["case", "model", "variant", "period", "month", "hours", "coverage_80", "coverage_90",
         "pinball_mwh"]]
    return Item(
        key=f"coverage_{case}", case=case, table=table,
        formats={"hours": INT, "coverage_80": SHARE1, "coverage_90": SHARE1,
                 "pinball_mwh": MWH},
        panels=tuple(Panel(f"{level}% central range", ch.coverage_chart(cov, level), small=True,
                           y_domain=coverage_domain(cov[f"coverage_{level}"], level))
                     for level in (80, 90)),
        sources=[(f"{dd.MONTHLY_COVERAGE.as_posix()}: monthly coverage of the 80% and 90% "
                  f"ranges, {case}, LightGBM B"),
                 f"{SOURCE_INTRO}coverage_chart on src/app/dashboard_data.coverage_long"],
        note=(f"{CASE_NAME[case]}, LightGBM B. Share of hours of each month inside the central "
              "range. Orange: uncalibrated; blue: calibrated. Dashed: "
              f"{P25}; solid: {P26}; dotted grey line: the nominal coverage. The vertical axis "
              "does not start at zero."),
        files=(dd.MONTHLY_COVERAGE,))


# ---------------------------------------------------------------- reliability, every model


METHOD_ORDER = ("climatology", "last_value", "same_hour_d2", "same_hour_d7",
                *(f"{m}_{v}" for m in ("lightgbm_B", "lightgbm_A", "linear_B", "linear_A")
                  for v in ("uncal", "cal")))


def reliability(root: Path, case: str) -> Item:
    rel = dd.read_report(dd.RELIABILITY, root)
    quality = dd.read_report(dd.FORECAST_QUALITY, root)
    sel = rel[rel["case"] == case]
    _check(sel, "method", METHOD_ORDER)
    models = [m for m in ("lightgbm_B", "lightgbm_A", "linear_B", "linear_A")
              if m in dd.calibrated_models(quality, case)]
    if len(models) != 4:
        raise ValueError(f"{case}: models with both forecasts: {models}")
    shown = [f"{m}_{v}" for m in models for v in ("uncal", "cal")]
    dev = sel.loc[sel["method"].isin(shown), ["deviation_2025", "deviation_2026"]]
    step = 0.02  # the shared scale ends on the next 2% beyond the data, zero inside
    lo = min(0.0, math.floor(float(dev.min().min()) / step) * step)
    hi = max(0.0, math.ceil(float(dev.max().max()) / step) * step)
    panels = tuple(Panel(MODEL_NAME[m], ch.reliability_chart(dd.reliability_long(rel, case, m)),
                         small=True, y_domain=(lo, hi)) for m in models)
    table = _sorted(sel[sel["method"].isin(shown)],
                    {"method": {m: i for i, m in enumerate(shown)}})
    return Item(
        key=f"reliability_all_{case}", case=case, table=table,
        formats={c: (LEVEL if c == "level" else SHARE1) for c in table.columns
                 if c == "level" or c.startswith(("observed_share_below", "deviation"))},
        panels=panels,
        sources=[(f"{dd.RELIABILITY.as_posix()}: observed share below each quantile level, "
                  f"{case}, the four models with both forecasts, 2025 and 2026"),
                 f"{SOURCE_INTRO}reliability_chart on src/app/dashboard_data.reliability_long"],
        note=(f"{CASE_NAME[case]}. For each quantile level: the share of hours that fell below "
              "it minus the level itself; zero means the probabilities were right. Orange: "
              f"uncalibrated; blue: calibrated. Dashed: {P25}; solid: {P26}. A: no weather "
              "inputs; B: with weather forecasts; QR: quantile regression. The four models "
              "with an uncalibrated and a calibrated forecast, on one vertical scale; the "
              "baselines are in the file."),
        files=(dd.RELIABILITY,))


# ---------------------------------------------------------------- tables only


def forecast_quality(root: Path) -> Item:
    q = dd.read_report(dd.FORECAST_QUALITY, root)
    _check(q, "method", METHOD_ORDER)
    _check(q, "case", CASE_NAME)
    long = dd.with_model(dd.by_period(q, ["case", "method"]))
    long = _sorted(long, {"case": {c: i for i, c in enumerate(CASES)},
                          "method": {m: i for i, m in enumerate(METHOD_ORDER)},
                          "period": PERIOD_ORDER})
    mwh = [c for c in long.columns if c.endswith("_mwh")]
    shares = ["coverage_80", "coverage_90", "reliability_mad", "crossing_share_before_sort",
              "share_hours_calibrated"]
    return Item(
        key="forecast_quality", case="both", table=long,
        formats={"hours": INT, **dict.fromkeys(mwh, MWH), **dict.fromkeys(shares, SHARE1)},
        sources=[(f"{dd.FORECAST_QUALITY.as_posix()}: forecast quality of every method and "
                  "case, 2025 and 2026"),
                 "Table: src/app/dashboard_data.by_period and with_model"],
        note=("Errors in MWh: MAE and RMSE of the median, pinball loss as the mean over the 19 "
              "levels and the evaluated hours. Coverage and width of the central 80% and 90% "
              "ranges. reliability_mad: mean absolute deviation of the observed share below "
              "each quantile from its level. Baselines have no calibrated variant."),
        files=(dd.FORECAST_QUALITY,))


def frozen_windows(root: Path) -> Item:
    f = dd.frozen_windows(root)
    return Item(
        key="frozen_windows", case="both", table=f,
        formats={"window_days": INT, "pool_hours": INT},
        sources=[f"{path.as_posix()}: calibration windows ({period})"
                 for period, path in zip((P25, P26), dd.FROZEN_WINDOWS.values(), strict=True)]
        + ["Table: src/app/dashboard_data.frozen_windows (column window)"],
        note=("The calibration window of each model as frozen for the test and applied in both "
              "periods. window: the columns kind, window_days and pool_hours in words; rolling "
              "windows of wind end on D−2; seasonal: the day one year earlier "
              f"± {dd.SEASONAL_HALF_WIDTH_DAYS} days; union: the seasonal and the rolling window; "
              "h±1: hours h − 1 to h + 1 pooled."),
        files=tuple(dd.FROZEN_WINDOWS.values()))


# file name -> what the table holds (no result numbers); every CSV of reports/test/posthoc/,
# the diagnostics first, then the checks of the recomputed numbers (CHECKS)
POSTHOC_NOTES: dict[str, str] = {
    "wind_tau_relation.csv": "Wind: estimated τ̂ against the realized τ*, by year (means, "
                             "correlations, shares).",
    "wind_tau_bins.csv": "Wind: mean realized τ* by decile of the estimated τ̂, by year.",
    "wind_pinball.csv": "Wind: mean pinball loss at the estimated and at the realized τ and the "
                        "cost of each bid, by year and model family.",
    "wind_differences.csv": "Wind: differences between the bids (calibration, the τ̂ rule) in "
                            "pinball loss, cost and bid, by year and model family.",
    "solar_residuals_by_month.csv": "Solar: median and mean residual by month, of the "
                                    "residuals feeding the calibration windows and of 2026.",
    "solar_zero_price_hours.csv": "Solar: daytime hours with a day-ahead price of at most "
                                  "1 TL/MWh, by month and year.",
    "solar_zero_price_residuals.csv": "Solar: residuals by month and price group (price at most "
                                      "1 TL/MWh or above).",
    "wind_check.csv": "Wind: the recomputed costs against the pre-registered totals.",
    "solar_check.csv": "Solar: the recomputed pinball losses against the pre-registered "
                       "results.",
    "solar_zero_price_check.csv": "Solar: the recomputed pinball losses of the price check "
                                  "against the pre-registered results.",
    "recompute_deviation.csv": "The post-hoc recomputations against the pre-registered "
                               "results, against the rounding of the saved values.",
    "recompute_display_margins.csv": "The post-hoc numbers quoted in Progress Report 2 against "
                                     "the saved values and their rounding.",
}


CHECKS = ("wind_check.csv", "solar_check.csv", "solar_zero_price_check.csv",
          "recompute_deviation.csv", "recompute_display_margins.csv")


def posthoc(root: Path) -> list[Entry]:
    csvs, _ = dd.posthoc_files(root)
    names = [p.name for p in csvs]
    if set(names) != set(POSTHOC_NOTES):
        raise ValueError("post-hoc files and notes differ: "
                         f"{sorted(set(names) ^ set(POSTHOC_NOTES))}")
    if list(POSTHOC_NOTES)[-len(CHECKS):] != list(CHECKS):
        raise ValueError("the checks must come after the diagnostics")
    out = []
    for name, text in POSTHOC_NOTES.items():
        path = dd.POSTHOC_DIR / name
        table = pd.read_csv(root / path, dtype=str, keep_default_na=False)
        if set(table["label"]) != {POSTHOC}:
            raise ValueError(f"{name}: label column is not '{POSTHOC}'")
        numeric = [c for c in table.columns
                   if pd.to_numeric(table[c], errors="coerce").notna().all()]
        key = "posthoc_" + name.removesuffix(".csv")
        item = Item(key=key, case="both", table=table, formats=dict.fromkeys(numeric, _text),
                    sources=[f"{path.as_posix()}: the whole file, as saved"],
                    note="Shown as saved: every column and value of the file.",
                    files=(path,), label=POSTHOC)
        out.append(Entry(key, name, text, (item,),
                         group="checks" if name in CHECKS else "posthoc"))
    return out


# ---------------------------------------------------------------- the list


def entries(root: Path) -> list[Entry]:
    """The entries in the order of the Data view; the post-hoc tables come last."""
    out = [
        Entry("comparisons_all", "All pre-registered comparisons",
              "Every comparison of the test plan with its 95% intervals and reading, 2025 and "
              "2026.", (comparisons(root),)),
        Entry("sensitivity", "Sensitivity analyses",
              "Our rule against the point-forecast bid when the τ window, the weather run or "
              "the solar daytime threshold changes.", (sensitivity(root),)),
        Entry("tau_by_hour", "τ̂ and τ* by delivery hour",
              "Mean estimated and mean realized τ for each hour of the day, wind and solar.",
              (tau_by_hour(root),)),
        Entry("coverage", "Monthly coverage",
              "Share of hours inside the 80% and 90% ranges of LightGBM B, month by month.",
              tuple(coverage(root, c) for c in CASES)),
        Entry("reliability_all", "Reliability of all models",
              "Reliability of the four models with both an uncalibrated and a calibrated "
              "forecast, 2025 and 2026.",
              tuple(reliability(root, c) for c in CASES)),
        Entry("forecast_quality", "Forecast quality, all methods",
              "Errors, pinball loss, coverage and width of every method and case.",
              (forecast_quality(root),)),
        Entry("frozen_windows", "Frozen calibration windows",
              "The calibration window of each model, fixed before the test.",
              (frozen_windows(root),)),
    ]
    return out + posthoc(root)


def files(found: list[Entry]) -> list[Path]:
    return sorted({p for e in found for i in e.items for p in i.files},
                  key=lambda p: p.as_posix())
