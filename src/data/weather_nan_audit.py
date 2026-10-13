"""Audit NaN values in the downloaded weather files. No network, raw files are only read.

Usage:
    python -m src.data.weather_nan_audit

Outputs:
- reports/data_audit/weather/nan_breakdown.csv: NaN cells by category (whole files, lead 0,
  delivery rows, outside delivery) and, for delivery rows, by variable, kind, month, location
  and local hour.
- reports/data_audit/weather/variable_availability.csv: per kind and variable, share of
  expected delivery hours with a value.
- reports/data_audit/weather_known_gaps.csv: every delivery day of a run kind that is absent
  or has NaN in its delivery rows (D-26, D-27). Rows written by fetch_weather are kept.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from src.data import fetch_weather as fw

OUT_DIR = Path("reports/data_audit/weather")
ERA5_PILOT = "era5_2025-03.csv"  # wind speed only, excluded from weather features (D-27)


def run_days(df: pd.DataFrame, kind: str, month: str) -> pd.DataFrame:
    """One row per delivery day of `month`: rows, NaN counts by part of the run, NaN vars."""
    rows = []
    for day in fw.available_days(month, kind):
        run = fw.run_time(day, kind).strftime("%Y-%m-%dT%H:%M")
        part = df[df["run_utc"] == run] if len(df) else df
        d = fw.delivery_rows(part, day) if len(part) else part
        nan_all = int(part[fw.VARIABLES].isna().sum().sum()) if len(part) else 0
        nan_del = int(d[fw.VARIABLES].isna().sum().sum()) if len(d) else 0
        nan_l0 = int(part.loc[part["time_utc"] == run, fw.VARIABLES].isna().sum().sum()) \
            if len(part) else 0
        complete = len(d) == 24 * len(fw.LOCATIONS)
        rows.append({
            "kind": kind, "month": month, "delivery_day": str(day.date()), "run_utc": run,
            "run_rows": len(part), "delivery_rows": len(d),
            "nan_delivery": nan_del, "nan_lead0": nan_l0,
            "nan_outside_other": nan_all - nan_del - nan_l0,
            "gap_type": "absent" if len(part) == 0 else (
                "nan" if nan_del or not complete else "ok"),
            "missing_variables": "all" if len(part) == 0 else ",".join(
                v for v in fw.VARIABLES if len(d) and d[v].isna().any()),
            "lead0_nan_variables": ",".join(
                v for v in fw.VARIABLES if len(part)
                and part.loc[part["time_utc"] == run, v].isna().any()),
        })
    return pd.DataFrame(rows)


def load_runs(raw_dir: Path = fw.OUT_DIR) -> tuple[pd.DataFrame, pd.DataFrame]:
    """All run-days and all delivery rows of the single-runs files."""
    days, delivered = [], []
    for kind in fw.KINDS:
        for path in sorted(raw_dir.glob(f"single_runs_{kind}_*.csv")):
            month = path.stem.rsplit("_", 1)[-1]
            df = pd.read_csv(path)
            days.append(run_days(df, kind, month))
            for day in fw.available_days(month, kind):
                run = fw.run_time(day, kind).strftime("%Y-%m-%dT%H:%M")
                part = fw.delivery_rows(df[df["run_utc"] == run], day)
                part.insert(0, "kind", kind)
                part.insert(1, "delivery_day", str(day.date()))
                delivered.append(part)
    return pd.concat(days, ignore_index=True), pd.concat(delivered, ignore_index=True)


def gap_causes(log_path: Path = fw.LOG_PATH) -> dict[str, str]:
    """run_utc -> last permanent HTTP 400 message found in the fetch log."""
    if not log_path.exists():
        return {}
    causes = {}
    for err in pd.read_csv(log_path)["error"].dropna():
        for part in str(err).split("; "):
            run, _, msg = part.partition(": ")
            if fw.PERMANENT_400 in msg:
                causes[run] = msg
    return causes


def known_gaps(days: pd.DataFrame, causes: dict[str, str]) -> list[dict[str, object]]:
    now = datetime.now(ZoneInfo(fw.TZ)).isoformat(timespec="seconds")
    rows = []
    for r in days[days["gap_type"] != "ok"].itertuples():
        if r.gap_type == "nan":
            cause, permanent = "run delivered (HTTP 200) with NaN in delivery rows", True
        elif r.run_utc in causes:
            cause, permanent = causes[r.run_utc], True
        else:
            cause, permanent = "absent; no permanent HTTP 400 found in the fetch log", False
        rows.append({"kind": r.kind, "delivery_day": r.delivery_day, "run_utc": r.run_utc,
                     "gap_type": r.gap_type, "missing_variables": r.missing_variables,
                     "permanent": permanent, "cause": cause, "source": "weather_nan_audit",
                     "recorded_at": now})
    return rows


def breakdown(raw_dir: Path, days: pd.DataFrame, delivered: pd.DataFrame) -> pd.DataFrame:
    """Long table: dimension, key, nan_cells."""
    rows: list[tuple[str, str, int]] = []
    files = sorted(raw_dir.glob("*.csv"))
    own = {f.name: int(pd.read_csv(f).isna().sum().sum()) for f in files}
    stacked = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    era5 = pd.read_csv(raw_dir / ERA5_PILOT) if (raw_dir / ERA5_PILOT).exists() else None
    rows += [
        ("total", "all files stacked (all columns)", int(stacked.isna().sum().sum())),
        ("total", "all files, NaN in own columns", sum(own.values())),
        ("total", "era5 pilot, NaN in own columns", own.get(ERA5_PILOT, 0)),
        ("total", "era5 pilot, columns absent when stacked",
         0 if era5 is None else len(era5) * (stacked.shape[1] - era5.shape[1])),
        ("total", "single runs, all NaN", sum(v for k, v in own.items() if k != ERA5_PILOT)),
    ]
    ok = days["gap_type"] == "ok"
    rows += [
        ("single_runs", "lead 0, complete days", int(days.loc[ok, "nan_lead0"].sum())),
        ("single_runs", "lead 0, gap days", int(days.loc[~ok, "nan_lead0"].sum())),
        ("single_runs", "delivery rows, complete days", int(days.loc[ok, "nan_delivery"].sum())),
        ("single_runs", "delivery rows, gap days", int(days.loc[~ok, "nan_delivery"].sum())),
        ("single_runs", "other hours outside delivery, complete days",
         int(days.loc[ok, "nan_outside_other"].sum())),
        ("single_runs", "other hours outside delivery, gap days",
         int(days.loc[~ok, "nan_outside_other"].sum())),
        ("single_runs", "delivery rows (count)", len(delivered)),
        ("single_runs", "run-days complete", int(ok.sum())),
        ("single_runs", "run-days with NaN in delivery rows", int((days["gap_type"] == "nan").sum())),
        ("single_runs", "run-days absent", int((days["gap_type"] == "absent").sum())),
    ]
    nan = delivered[fw.VARIABLES].isna()
    by = {
        "delivery_by_variable": nan.sum(),
        "delivery_by_kind": nan.groupby(delivered["kind"]).sum().sum(axis=1),
        "delivery_by_month": nan.groupby(delivered["date"].dt.strftime("%Y-%m")).sum().sum(axis=1),
        "delivery_by_day_kind": nan.groupby(delivered["kind"] + " " + delivered["delivery_day"])
        .sum().sum(axis=1),
        "delivery_by_location": nan.groupby(delivered["location"]).sum().sum(axis=1),
        "delivery_by_local_hour": nan.groupby(delivered["date"].dt.hour).sum().sum(axis=1),
    }
    for dim, s in by.items():
        rows += [(dim, str(k), int(v)) for k, v in s.items() if v]
    return pd.DataFrame(rows, columns=["dimension", "key", "nan_cells"])


def availability(days: pd.DataFrame, delivered: pd.DataFrame) -> pd.DataFrame:
    """Per kind and variable: delivery hours with a value / expected delivery hours."""
    rows = []
    for kind, d in delivered.groupby("kind"):
        expected = int((days["kind"] == kind).sum()) * 24 * len(fw.LOCATIONS)
        for v in fw.VARIABLES:
            n = int(d[v].notna().sum())
            rows.append({"kind": kind, "variable": v, "expected_hours": expected,
                         "available_hours": n, "available_pct": round(100 * n / expected, 3)})
    return pd.DataFrame(rows)


def main() -> int:
    days, delivered = load_runs()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    br = breakdown(fw.OUT_DIR, days, delivered)
    av = availability(days, delivered)
    br.to_csv(OUT_DIR / "nan_breakdown.csv", index=False)
    av.to_csv(OUT_DIR / "variable_availability.csv", index=False)
    gaps = known_gaps(days, gap_causes())
    fw.save_known_gaps(gaps, fw.KNOWN_GAPS_PATH)
    with pd.option_context("display.width", 200, "display.max_rows", 200):
        print(br.to_string(index=False))
        print(av.to_string(index=False))
        print(pd.DataFrame(gaps)[["kind", "delivery_day", "gap_type", "permanent",
                                  "missing_variables", "cause"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
