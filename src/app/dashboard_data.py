"""Read-only data layer of the dashboard (D-52, D-53). Pure functions, no Streamlit.

Everything shown by the dashboard is read here from saved files under reports/:
    reports/dashboard/    hourly 2025 files and manifest (src/app/export_dashboard_data.py);
    reports/test/         pre-registered results of 2025 (validation) and 2026 (test);
    reports/test/posthoc/ post-hoc diagnostics (not pre-registered);
    reports/presentation/worked_example.csv (illustrative single hour, not evidence).
The only other file read is the git HEAD in .git/, for the commit id in the footer.

No model is fitted or called, no forecast is produced and nothing of 2026 is computed: the
2026 hourly outputs were not stored (D-53). The exploratory what-if of a fixed tau recomputes
bids and costs of 2025 from the exported hourly quantiles and unit costs with the functions of
src/decision/costs.py, in the order of src/decision/simulate.simulate (quantile at tau,
interpolated, tau clipped to [0.05, 0.95], bids below zero set to zero).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from src.app import export_dashboard_data as ex
from src.decision import costs as dc

ROOT = Path(__file__).resolve().parents[2]
TZ = ex.TZ

DASHBOARD_DIR = Path("reports/dashboard")
MANIFEST = DASHBOARD_DIR / "manifest.csv"
TEST_DIR = Path("reports/test")
VALIDATION_DIR = TEST_DIR / "validation_2025"
TEST_2026_DIR = TEST_DIR / "test_2026"
POSTHOC_DIR = TEST_DIR / "posthoc"
WORKED_EXAMPLE = Path("reports/presentation/worked_example.csv")

FORECAST_QUALITY = TEST_DIR / "forecast_quality.csv"
RELIABILITY = TEST_DIR / "reliability.csv"
MONTHLY_COVERAGE = TEST_DIR / "monthly_coverage.csv"
FROZEN_WINDOWS = {2025: VALIDATION_DIR / "frozen_windows.csv",
                  2026: TEST_2026_DIR / "frozen_windows.csv"}
DECISION_TOTALS = TEST_DIR / "decision_totals.csv"
COMPARISONS = TEST_DIR / "comparisons.csv"
SENSITIVITY = TEST_DIR / "sensitivity.csv"
TAU_BY_HOUR = {2025: VALIDATION_DIR / "tau_by_hour.csv", 2026: TEST_2026_DIR / "tau_by_hour.csv"}
SAVED_TOTALS_2025 = VALIDATION_DIR / "totals.csv"

# ---------------------------------------------------------------- labels (no result numbers)

DISCLAIMER = "Retrospective course-project analysis. Not a trading system or investment advice."
NO_HOURLY_2026 = ("2026 hourly outputs were not stored; 2026 is shown only as summaries "
                  "(D-53).")
SOLAR_CAL_NOTE = ("Solar: uncalibrated quantiles only; calibrated hourly solar quantiles "
                  "(seasonal window) were not stored (D-53).")
POSTHOC_LABEL = "post-hoc, not pre-registered"
WORKED_LABEL = "illustrative single hour, not evidence"
WHATIF_LABEL = "Exploratory, 2025 validation only, not pre-registered"
OPEN_METEO = ("Weather data by [Open-Meteo.com](https://open-meteo.com/), licensed under "
              "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).")
PERIODS = {2025: "2025 validation", 2026: "2026 pre-registered test"}
# the period column of reports/test/monthly_coverage.csv
PERIOD_TEXT = {"2025 (validation)": PERIODS[2025], "2026 (test)": PERIODS[2026]}
VARIANTS = {"uncal": "uncalibrated", "cal": "calibrated"}
# plain names of the bidding arms (D-55); the technical name stays in tooltips and tables
ARM_NAMES = {
    "median_uncal": "Point-forecast bid (median)",
    "tau_cal": "Our rule: τ̂ bid (calibrated)",
    "tau_uncal": "τ̂ bid (uncalibrated)",
    "median_cal": "Median bid (calibrated)",
    "oracle_cal": "Perfect-foresight bound (not achievable)",
}
REALIZED = "Realized generation"


@dataclass(frozen=True)
class Case:
    name: str
    title: str
    kinds: tuple[str, ...]  # quantile kinds of the hourly 2025 files
    arms: tuple[str, ...]  # arms of the hourly 2025 decision file
    tau_arm: str  # bid at the estimated tau, shown next to median_uncal


CASES = {
    "wind": Case("wind", "Wind LightGBM B", ("cal", "uncal"), ex.CASES["wind"]["arms"],
                 "tau_cal"),
    "solar": Case("solar", "Solar LightGBM B", ("uncal",), ex.CASES["solar"]["arms"],
                  "tau_uncal"),
}
BID_ARMS = ("median_uncal",)  # always drawn; the tau arm of the case is added

# ---------------------------------------------------------------- hourly view

MAX_DAYS = 31
DEFAULT_RANGE = (date(2025, 8, 1), date(2025, 8, 5))  # 2025-08-06 to 08-11: gap days (D-26)
WORKED_HOUR = pd.Timestamp("2025-08-01 02:00", tz=TZ)
FAN_BANDS = ((0.05, 0.95), (0.1, 0.9), (0.25, 0.75))  # widest first


def hourly_path(kind: str, case: str) -> Path:
    """kind: 'fan' or 'decision'."""
    return DASHBOARD_DIR / f"hourly_{kind}_lightgbm_{case}_B_2025.csv"


def read_hourly(path: Path, root: Path = ROOT) -> pd.DataFrame:
    """An exported hourly file with its time column as a tz-aware index (Europe/Istanbul)."""
    return ex.parse_back((root / path).read_bytes())


def read_case(case: str, root: Path = ROOT) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Fan and decision file of a case; both have the same hours (checked by the export)."""
    fan = read_hourly(hourly_path("fan", case), root)
    dec = read_hourly(hourly_path("decision", case), root)
    if not fan.index.equals(dec.index):
        raise ValueError(f"fan and decision hours differ ({case})")
    return fan, dec


def wall_time(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Local time without offset, for the charts: Vega-Lite would shift an offset to the
    browser's time zone. Türkiye keeps UTC+3 all year, so the wall time is unambiguous."""
    return index.tz_convert(TZ).tz_localize(None)


def limit_range(start: date, end: date, max_days: int = MAX_DAYS) -> tuple[date, date, bool]:
    """Ordered day range cut to at most `max_days` days from `start`; True if it was cut."""
    if end < start:
        start, end = end, start
    last = start + timedelta(days=max_days - 1)
    return start, min(end, last), end > last


def select_days(frame: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    """Rows from 00:00 of `start` to 23:00 of `end` (local time)."""
    lo = pd.Timestamp(start).tz_localize(TZ)
    hi = pd.Timestamp(end).tz_localize(TZ) + pd.Timedelta(days=1)
    return frame[(frame.index >= lo) & (frame.index < hi)]


def days_without_hours(frame: pd.DataFrame, start: date, end: date) -> list[date]:
    """Days of the range with no row (gap days of the weather forecasts, D-26)."""
    present = set(select_days(frame, start, end).index.date)
    days = [start + timedelta(days=k) for k in range((end - start).days + 1)]
    return [d for d in days if d not in present]


def band_label(lo: float, hi: float) -> str:
    return f"{round(lo * 100)}–{round(hi * 100)}%"


def band_frame(fan: pd.DataFrame, kind: str) -> pd.DataFrame:
    """Long table of the central intervals of FAN_BANDS: time, band, lower, upper (MWh)."""
    q = ex.quantile_frame(fan, kind)
    t = wall_time(fan.index)
    parts = [pd.DataFrame({"time": t, "band": band_label(lo, hi), "lower": q[lo].to_numpy(),
                           "upper": q[hi].to_numpy()}) for lo, hi in FAN_BANDS]
    return pd.concat(parts, ignore_index=True)


def median_name(kind: str) -> str:
    return f"Median of the forecast ({VARIANTS[kind]})"


def line_series(case: str, kind: str, with_median: bool = True) -> dict[str, str]:
    """Series name -> column, in drawing order: realized generation, optionally the median of
    the shown quantiles, the point-forecast bid and the tau-hat bid of the case."""
    tau_arm = CASES[case].tau_arm
    out = {REALIZED: "y_mwh"}
    if with_median:
        out[median_name(kind)] = f"{kind}_0.5"
    out[ARM_NAMES["median_uncal"]] = "bid_median_uncal"
    out[ARM_NAMES[tau_arm]] = f"bid_{tau_arm}"
    return out


def line_frame(fan: pd.DataFrame, dec: pd.DataFrame, case: str, kind: str,
               with_median: bool = True) -> pd.DataFrame:
    """Long table: time, series, mwh (realized, median forecast and the two bids)."""
    both = pd.concat([fan, dec.drop(columns=["label", "time", "y_mwh"])], axis=1)
    t = wall_time(both.index)
    parts = [pd.DataFrame({"time": t, "series": name, "mwh": both[col].to_numpy()})
             for name, col in line_series(case, kind, with_median).items()]
    return pd.concat(parts, ignore_index=True)


def hour_text(ts: pd.Timestamp) -> str:
    return ts.tz_convert(TZ).strftime("%Y-%m-%d %H:%M")


def hour_quantities(dec: pd.DataFrame, ts: pd.Timestamp) -> pd.DataFrame:
    """Prices, unit costs and tau of one hour (one row)."""
    cols = ["y_mwh", "ptf", "c_surplus", "c_short", "tau_hat", "tau_star"]
    row = dec.loc[[ts], cols].copy()
    row.insert(0, "hour", hour_text(ts))
    return row.reset_index(drop=True)


def hour_arms(dec: pd.DataFrame, ts: pd.Timestamp, case: str) -> pd.DataFrame:
    """Bid and imbalance cost of each arm of the case in one hour."""
    r = dec.loc[ts]
    return pd.DataFrame({"bid": [ARM_NAMES[a] for a in CASES[case].arms],
                         "arm": list(CASES[case].arms),
                         "bid_mwh": [float(r[f"bid_{a}"]) for a in CASES[case].arms],
                         "cost_tl": [float(r[f"cost_{a}"]) for a in CASES[case].arms]})


# ---------------------------------------------------------------- worked example


def half_unit(unit: str) -> float:
    """Half a unit of the last decimal written by the export (rounding of the hourly files)."""
    return 0.5 * 10.0 ** -ex.DECIMALS[unit]


# worked_example.csv item -> (hourly file, column, rounding unit of the export)
WORKED_ITEMS: dict[str, tuple[str, str, str]] = {
    "ptf": ("decision", "ptf", "price"),
    "c_surplus": ("decision", "c_surplus", "price"),
    "c_short": ("decision", "c_short", "price"),
    "tau_star": ("decision", "tau_star", "tau"),
    "tau_hat": ("decision", "tau_hat", "tau"),
    "y_realized": ("decision", "y_mwh", "mwh"),
    **{f"cal_q{lv:.2f}": ("fan", f"cal_{lv:g}", "mwh")
       for lv in np.round(np.arange(0.05, 0.951, 0.05), 2)},
    "bid_median": ("decision", "bid_median_cal", "mwh"),
    "bid_tau_hat": ("decision", "bid_tau_cal", "mwh"),
    "cost_median": ("decision", "cost_median_cal", "tl"),
    "cost_tau_hat": ("decision", "cost_tau_cal", "tl"),
}


def read_worked_example(root: Path = ROOT) -> pd.DataFrame:
    return pd.read_csv(root / WORKED_EXAMPLE, dtype={"value": str})


def worked_example_comparison(worked: pd.DataFrame, fan: pd.DataFrame,
                              dec: pd.DataFrame) -> pd.DataFrame:
    """The values of worked_example.csv next to the same hour of the wind hourly files. A value
    matches when the difference is at most half a unit of the decimal the export wrote (plus a
    float margin of 1e-9 relative)."""
    hours = set(worked["hour"])
    if hours != {WORKED_HOUR.isoformat()} or set(worked["case"]) != {"wind"}:
        raise ValueError(f"worked example is not wind at {WORKED_HOUR.isoformat()}: {hours}")
    values = worked.set_index("item")["value"]
    rows = []
    for item, (file, col, unit) in WORKED_ITEMS.items():
        frame = fan if file == "fan" else dec
        w = float(values[item])
        d = float(frame.loc[WORKED_HOUR, col])
        tol = half_unit(unit)
        diff = abs(w - d)
        rows.append({"item": item, "worked_example_csv": w, "dashboard_value": d,
                     "dashboard_file": hourly_path(file, "wind").name, "column": col,
                     "abs_diff": diff, "tolerance": tol,
                     "match": bool(diff <= tol + 1e-9 * max(1.0, abs(w)))})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- what-if (2025 only)

WHATIF_KIND = {"wind": "cal", "solar": "uncal"}  # quantiles of the arm CASES[case].tau_arm
TAU_GRID = np.round(np.arange(0.05, 0.951, 0.05), 2)
TAU_SLIDER = (0.05, 0.95, 0.01)


def slider_grid() -> np.ndarray:
    """The levels the what-if slider offers: 0.05 to 0.95 in steps of 0.01."""
    lo, hi, step = TAU_SLIDER
    return np.round(np.arange(lo, hi + step / 2, step), 2)


def rule_costs(fan: pd.DataFrame, dec: pd.DataFrame, kind: str, tau: pd.Series) -> pd.Series:
    """Hourly imbalance cost (TL) of bidding the `kind` quantile at `tau`, with the functions of
    src/decision/costs.py in the order of simulate.simulate. The settlement prices are
    recovered from the exported unit costs: p_pos = ptf - c_surplus, p_neg = ptf + c_short."""
    q = ex.quantile_frame(fan, kind)
    raw, _ = dc.quantile_at(q, tau.reindex(q.index))
    bid = raw.clip(lower=0)
    ptf = dec["ptf"]
    cost = dc.imbalance_cost(dec["y_mwh"], bid, ptf, ptf - dec["c_surplus"], ptf + dec["c_short"])
    ex.require_finite(cost, "cost")
    return cost


def tau_hat_total(fan: pd.DataFrame, dec: pd.DataFrame, kind: str) -> float:
    """Yearly cost of the estimated-tau rule (tau_hat of each hour)."""
    return float(rule_costs(fan, dec, kind, dec["tau_hat"]).sum())


def fixed_tau_total(fan: pd.DataFrame, dec: pd.DataFrame, kind: str, tau: float) -> float:
    """Yearly cost of bidding the same quantile level `tau` in every hour."""
    return float(rule_costs(fan, dec, kind, pd.Series(float(tau), index=dec.index)).sum())


def fixed_tau_curve(fan: pd.DataFrame, dec: pd.DataFrame, kind: str,
                    grid: np.ndarray = TAU_GRID) -> pd.DataFrame:
    return pd.DataFrame({"tau": grid,
                         "total_cost_tl": [fixed_tau_total(fan, dec, kind, t) for t in grid]})


def saved_total(arm: str, case: str, root: Path = ROOT) -> tuple[float, int]:
    """Yearly cost and hours of an arm of LightGBM B, 2025, as saved by the pre-registered
    validation run (reports/test/validation_2025/totals.csv)."""
    t = pd.read_csv(root / SAVED_TOTALS_2025)
    r = t[(t["family"] == "lightgbm") & (t["case"] == case) & (t["track"] == "B")
          & (t["arm"] == arm)]
    if len(r) != 1:
        raise ValueError(f"no single saved total for {case} {arm}")
    return float(r["total_cost_tl"].iloc[0]), int(r["hours"].iloc[0])


def same_at_saved_precision(value: float, saved: float) -> bool:
    return ex.same_at_saved_precision(value, saved)


# ---------------------------------------------------------------- summaries (2025 and 2026)


def read_report(path: Path, root: Path = ROOT) -> pd.DataFrame:
    return pd.read_csv(root / path)


def by_period(frame: pd.DataFrame, id_cols: list[str]) -> pd.DataFrame:
    """Columns `<name>_2025` and `<name>_2026` as rows with a period label."""
    parts = []
    for year, label in PERIODS.items():
        suffix = f"_{year}"
        cols = [c for c in frame.columns if c.endswith(suffix)]
        part = frame[id_cols + cols].rename(columns={c: c[: -len(suffix)] for c in cols})
        part.insert(len(id_cols), "period", label)
        parts.append(part)
    return pd.concat(parts, ignore_index=True)


def split_method(method: str) -> tuple[str, str]:
    """'lightgbm_B_cal' -> ('lightgbm_B', 'calibrated'); a baseline keeps its name."""
    for suffix, label in VARIANTS.items():
        if method.endswith(f"_{suffix}"):
            return method[: -len(suffix) - 1], label
    return method, "baseline"


def with_model(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    split = out["method"].map(split_method)
    out.insert(out.columns.get_loc("method") + 1, "model", split.str[0])
    out.insert(out.columns.get_loc("model") + 1, "variant", split.str[1])
    return out


def calibrated_models(quality: pd.DataFrame, case: str) -> list[str]:
    """Models of a case that have both an uncalibrated and a calibrated forecast."""
    m = with_model(quality[quality["case"] == case])
    has = m.groupby("model")["variant"].agg(set)
    return sorted(k for k, v in has.items() if {"uncalibrated", "calibrated"} <= v)


def reliability_long(rel: pd.DataFrame, case: str, model: str) -> pd.DataFrame:
    sel = rel[(rel["case"] == case)
              & rel["method"].isin([f"{model}_uncal", f"{model}_cal"])]
    out = with_model(by_period(sel, ["case", "method", "level"]))
    return out[["case", "model", "variant", "period", "level", "observed_share_below",
                "deviation"]]


def coverage_long(cov: pd.DataFrame, case: str, model: str) -> pd.DataFrame:
    sel = cov[(cov["case"] == case)
              & cov["method"].isin([f"{model}_uncal", f"{model}_cal"])].copy()
    unknown = set(sel["period"]) - set(PERIOD_TEXT)
    if unknown:
        raise ValueError(f"unknown period labels: {unknown}")
    year = sel["period"].str[:4].astype(int)
    sel["month_start"] = pd.to_datetime({"year": year, "month": sel["month"], "day": 1})
    sel["period"] = sel["period"].map(PERIOD_TEXT)
    out = with_model(sel)
    return out[["case", "model", "variant", "period", "month_start", "hours", "coverage_80",
                "coverage_90", "pinball_mwh"]]


SEASONAL_HALF_WIDTH_DAYS = 45  # seasonal window: the day one year earlier +- 45 days (D-48)


def window_text(kind: str, window_days: int, pool_hours: int) -> str:
    """Readable calibration window, e.g. 'rolling 180 d, h±1'."""
    hours = "h±1" if int(pool_hours) == 1 else "own hour"
    if kind == "rolling":
        return f"rolling {int(window_days)} d, {hours}"
    if kind == "seasonal":
        return f"seasonal ±{SEASONAL_HALF_WIDTH_DAYS} d, previous year, {hours}"
    if kind == "union":
        return f"union: seasonal + {int(window_days)} d, {hours}"
    return f"{kind} {int(window_days)} d, {hours}"


def frozen_windows(root: Path = ROOT) -> pd.DataFrame:
    parts = []
    for year, path in FROZEN_WINDOWS.items():
        f = read_report(path, root)
        f.insert(0, "period", PERIODS[year])
        f.insert(f.columns.get_loc("track") + 1, "window",
                 [window_text(k, d, h) for k, d, h in
                  zip(f["kind"], f["window_days"], f["pool_hours"], strict=True)])
        parts.append(f)
    return pd.concat(parts, ignore_index=True)


def tau_by_hour(root: Path = ROOT) -> pd.DataFrame:
    """Mean estimated tau (tau_hat) and mean realized tau (tau_oracle) per delivery hour."""
    parts = []
    for year, path in TAU_BY_HOUR.items():
        f = read_report(path, root)
        f.insert(0, "period", PERIODS[year])
        parts.append(f)
    wide = pd.concat(parts, ignore_index=True)
    long = wide.melt(id_vars=["period", "case", "hour"], value_vars=["tau_hat", "tau_oracle"],
                     var_name="tau", value_name="value")
    long["tau"] = long["tau"].map({"tau_hat": "estimated τ̂ (mean)",
                                   "tau_oracle": "realized τ* (mean)"})
    return long


ARM_ORDER = ("median_uncal", "median_cal", "tau_uncal", "tau_cal", "oracle_cal")


def decision_totals_long(totals: pd.DataFrame) -> pd.DataFrame:
    out = by_period(totals, ["family", "case", "track", "arm"])
    out["total_cost_million_tl"] = out["total_cost_tl"] / 1e6
    return out


def comparison_label(frame: pd.DataFrame) -> pd.Series:
    return (frame["role"] + " | " + frame["family"] + " " + frame["case"] + " "
            + frame["track"] + " | " + frame["comparison"])


def comparisons_long(comp: pd.DataFrame) -> pd.DataFrame:
    out = by_period(comp, ["role", "family", "case", "track", "comparison"])
    out.insert(0, "row", comparison_label(out))
    return out


CASE_ORDER = {"wind": 0, "solar": 1}
TRACK_ORDER = {"B": 0, "A": 1}


def setting_key(setting: str) -> tuple[int, float, str]:
    """Sort key of a sensitivity setting: '7 days' < '14 days', '5%' < '10%', and the weather
    run by its time relative to the delivery day (D-2 12 UTC before D-1 00 UTC); other text
    after these, alphabetically."""
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(days|%)", setting.strip())
    if m:
        return 0, float(m.group(1)), ""
    m = re.fullmatch(r"D-(\d+) (\d+) UTC", setting.strip())
    if m:
        return 0, -24.0 * int(m.group(1)) + int(m.group(2)), ""
    return 1, 0.0, setting


def sensitivity_long(sens: pd.DataFrame) -> pd.DataFrame:
    """Reduction 1 - tau_cal / median_uncal per setting; 1-day and 7-day block intervals.
    Rows ordered by analysis, family, case (wind first), track (B first), then setting."""
    out = by_period(sens, ["analysis", "setting", "family", "case", "track"])
    out = out.rename(columns={"reduction_ci_low": "reduction_ci_low_1d",
                              "reduction_ci_high": "reduction_ci_high_1d",
                              "main": "main_setting"})
    key = pd.DataFrame({
        "analysis": out["analysis"], "family": out["family"],
        "case": out["case"].map(CASE_ORDER), "track": out["track"].map(TRACK_ORDER),
        "setting": out["setting"].map(setting_key), "period": out["period"]})
    out = out.loc[key.sort_values(list(key.columns), kind="stable").index]
    out.insert(0, "row", out["family"] + " " + out["case"] + " " + out["track"] + " | "
               + out["analysis"] + " = " + out["setting"])
    return out.reset_index(drop=True)


def posthoc_files(root: Path = ROOT) -> tuple[list[Path], list[Path]]:
    """CSV and PNG files of reports/test/posthoc/, relative to the root."""
    d = root / POSTHOC_DIR
    csvs = sorted(p.relative_to(root) for p in d.glob("*.csv"))
    pngs = sorted(p.relative_to(root) for p in d.glob("*.png"))
    return csvs, pngs


# ---------------------------------------------------------------- footer


def manifest_sources(root: Path = ROOT) -> pd.DataFrame:
    m = read_report(MANIFEST, root)
    return pd.DataFrame({"file": m["file"], "period": m["period"],
                         "source_paths": m["source_paths"].str.replace(";", "; "),
                         "source_sha256 (first 12)": m["source_sha256"].map(
                             lambda s: "; ".join(h[:12] for h in str(s).split(";"))),
                         "command": m["command"]})


def git_commit(root: Path = ROOT) -> str | None:
    """Short id of the checked-out commit, read from .git without running git; None if it
    cannot be read."""
    git = root / ".git"
    try:
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref: "):
            return head[:7] or None
        ref = head[len("ref: "):]
        ref_file = git / ref
        if ref_file.is_file():
            return ref_file.read_text(encoding="utf-8").strip()[:7] or None
        for line in (git / "packed-refs").read_text(encoding="utf-8").splitlines():
            if line.endswith(" " + ref):
                return line.split()[0][:7]
    except OSError:
        return None
    return None
