"""Download day-ahead weather forecasts (Open-Meteo Single Runs, ECMWF IFS) in monthly chunks.

Usage:
    python -m src.data.fetch_weather --start 2025-03 --end 2025-03            # download
    python -m src.data.fetch_weather --start 2024-03 --end 2026-09 --plan     # count only

For every delivery day D (Europe/Istanbul) and every run kind, one request returns the run for
all locations at once (D-24):
    d2_12z: run D-2 12:00 UTC (main run)      d1_00z: run D-1 00:00 UTC (sensitivity)
Raw responses (72 hours from the run time) are saved as
data/raw/weather/single_runs_{kind}_{YYYY-MM}.csv, where YYYY-MM is the delivery month.

Rate limits of the free API (open-meteo.com/en/terms): 600 calls per minute, 5,000 per hour,
10,000 per day. How multi-location requests are counted is not verified, so each location is
conservatively counted as one call (WEIGHT). Defaults stay far below the limits.
No API key or credential is needed or used.
"""

from __future__ import annotations

import argparse
import csv
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from src.data.probe_weather import LOCATIONS, SINGLE_RUNS, Response, build_url, coords, http_get

TZ = "Europe/Istanbul"
VARIABLES = [
    "wind_speed_10m", "wind_speed_100m", "wind_direction_10m", "wind_direction_100m",
    "temperature_2m", "cloud_cover", "shortwave_radiation", "direct_radiation",
]
MODEL = "ecmwf_ifs"
# kind -> (days before delivery day, UTC hour of the run)
KINDS: dict[str, tuple[int, int]] = {"d2_12z": (2, 12), "d1_00z": (1, 0)}
DEFAULT_KINDS = ["d2_12z", "d1_00z"]

OUT_DIR = Path("data/raw/weather")
LOG_PATH = Path("reports/data_audit/weather_fetch_log.csv")
LOG_FIELDS = ["run_at", "kind", "month", "requests", "weighted_calls", "rows",
              "expected_day_locations", "missing_day_locations", "missing", "status",
              "seconds", "error"]
WEIGHT = len(LOCATIONS)  # conservative: one call per location
DEFAULT_PAUSE = 6.0  # seconds between requests: 600 requests/h = 3,600 weighted calls/h
DEFAULT_DAILY_BUDGET = 6000  # weighted calls per UTC day (free limit 10,000)

ATTRIBUTION = """Weather data by Open-Meteo.com (https://open-meteo.com/)

Licence: Creative Commons Attribution 4.0 International (CC BY 4.0),
https://creativecommons.org/licenses/by/4.0/ . Underlying model: ECMWF IFS (ECMWF, CC-BY).
Data were changed: hourly values were selected, filtered to delivery days and aggregated.
The free Open-Meteo API is used for non-commercial purposes only (course project).
The attribution "Weather data by Open-Meteo.com" with a link to https://open-meteo.com/
must appear in the report, the README and the dashboard (D-24).
Citation (optional): Zippenfenig, P. (2023). Open-Meteo.com Weather API. Zenodo.
https://doi.org/10.5281/ZENODO.7970649
"""


@dataclass
class MonthResult:
    run_at: str
    kind: str
    month: str
    requests: int
    weighted_calls: int
    rows: int
    expected_day_locations: int
    missing_day_locations: int
    missing: str
    status: str  # ok | incomplete | error | skipped_valid | budget_stop
    seconds: float
    error: str


# ---------------------------------------------------------------- time helpers


def delivery_days(month: str) -> list[pd.Timestamp]:
    start = pd.Timestamp(f"{month}-01")
    return list(pd.date_range(start, start + pd.offsets.MonthEnd(0), freq="D"))


def run_time(day: pd.Timestamp, kind: str) -> pd.Timestamp:
    """UTC initialisation time of the run used for delivery day `day`."""
    days_before, hour = KINDS[kind]
    return (pd.Timestamp(day.date()) - pd.Timedelta(days=days_before)
            + pd.Timedelta(hours=hour)).tz_localize("UTC")


def delivery_window_utc(day: pd.Timestamp) -> tuple[pd.Timestamp, pd.Timestamp]:
    """First and last hour (UTC) of local delivery day `day` (00:00 to 23:00 Europe/Istanbul)."""
    start = pd.Timestamp(day.date()).tz_localize(TZ)
    return start.tz_convert("UTC"), (start + pd.Timedelta(hours=23)).tz_convert("UTC")


def month_range(start: str, end: str) -> list[str]:
    return [str(p) for p in pd.period_range(start, end, freq="M")]


# ---------------------------------------------------------------- requests and parsing


def request_url(run: pd.Timestamp) -> str:
    params = coords(list(LOCATIONS)) | {
        "models": MODEL, "run": run.strftime("%Y-%m-%dT%H:%M"), "hourly": VARIABLES,
        "forecast_days": 3, "timezone": "GMT", "wind_speed_unit": "ms",
    }
    return build_url(SINGLE_RUNS, params)


def parse(body: Any, run: pd.Timestamp) -> tuple[pd.DataFrame, dict[str, str]]:
    """Long table: one row per location and hour. Returns the table and the units."""
    items = body if isinstance(body, list) else [body]
    frames = []
    for name, item in zip(LOCATIONS, items, strict=True):
        df = pd.DataFrame(item["hourly"])
        df.insert(0, "location", name)
        df.insert(1, "run_utc", run.strftime("%Y-%m-%dT%H:%M"))
        frames.append(df.rename(columns={"time": "time_utc"}))
    units = {k: v for k, v in items[0].get("hourly_units", {}).items() if k != "time"}
    return pd.concat(frames, ignore_index=True), units


def delivery_rows(df: pd.DataFrame, day: pd.Timestamp) -> pd.DataFrame:
    """Rows of local delivery day `day`, with a tz-aware Europe/Istanbul `date` column."""
    t = pd.to_datetime(df["time_utc"]).dt.tz_localize("UTC")
    first, last = delivery_window_utc(day)
    out = df[(t >= first) & (t <= last)].copy()
    out.insert(0, "date", t[out.index].dt.tz_convert(TZ))
    return out


def missing_day_locations(df: pd.DataFrame, kind: str, month: str) -> list[str]:
    """'YYYY-MM-DD/location' for every delivery day and location without 24 complete hours."""
    missing = []
    for day in delivery_days(month):
        run = run_time(day, kind).strftime("%Y-%m-%dT%H:%M")
        part = delivery_rows(df[df["run_utc"] == run], day) if len(df) else df
        for loc in LOCATIONS:
            rows = part[part["location"] == loc] if len(part) else part
            complete = len(rows) == 24 and not rows[VARIABLES].isna().any().any()
            if not complete:
                missing.append(f"{day.date()}/{loc}")
    return missing


# ---------------------------------------------------------------- fetching


def raw_path(out_dir: Path, kind: str, month: str) -> Path:
    return out_dir / f"single_runs_{kind}_{month}.csv"


def calls_today(log_path: Path) -> int:
    """Weighted calls logged so far on the current UTC day."""
    if not log_path.exists():
        return 0
    log = pd.read_csv(log_path)
    if log.empty:
        return 0
    day = pd.to_datetime(log["run_at"], utc=True).dt.date
    today = pd.Timestamp.now(tz="UTC").date()
    return int(log.loc[day == today, "weighted_calls"].sum())


def fetch_month(get: Callable[[str], Response], kind: str, month: str, out_dir: Path,
                pause: float, sleep: Callable[[float], None], budget_left: int) -> MonthResult:
    run_at = datetime.now(ZoneInfo(TZ)).isoformat(timespec="seconds")
    days = delivery_days(month)
    expected = len(days) * len(LOCATIONS)
    path = raw_path(out_dir, kind, month)
    if path.exists():
        existing = pd.read_csv(path)
        if not missing_day_locations(existing, kind, month):
            return MonthResult(run_at, kind, month, 0, 0, len(existing), expected, 0, "",
                               "skipped_valid", 0.0, "")
    if budget_left < len(days) * WEIGHT:
        return MonthResult(run_at, kind, month, 0, 0, 0, expected, expected, "",
                           "budget_stop", 0.0, "daily call budget reached")

    t0 = time.perf_counter()
    frames, errors, units = [], [], {}
    for i, day in enumerate(days):
        run = run_time(day, kind)
        resp = get(request_url(run))
        if resp.error or resp.body is None:
            errors.append(f"{run:%Y-%m-%dT%H:%M}: {resp.error}")
        else:
            df, units = parse(resp.body, run)
            frames.append(df)
        if i < len(days) - 1:
            sleep(pause)

    data = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    missing = missing_day_locations(data, kind, month)
    if len(data):
        out_dir.mkdir(parents=True, exist_ok=True)
        data.to_csv(path, index=False)
        pd.Series(units).to_json(path.with_suffix(".units.json"), indent=1)
    status = "ok" if not missing else ("error" if not frames else "incomplete")
    return MonthResult(run_at, kind, month, len(days), len(days) * WEIGHT, len(data), expected,
                       len(missing), ";".join(missing)[:2000], status,
                       round(time.perf_counter() - t0, 1), "; ".join(errors)[:500])


def append_log(result: MonthResult, log_path: Path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    new = not log_path.exists()
    with log_path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=LOG_FIELDS)
        if new:
            writer.writeheader()
        writer.writerow(asdict(result))


def write_attribution(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "ATTRIBUTION.txt").write_text(ATTRIBUTION, encoding="utf-8")


def plan(start: str, end: str, kinds: list[str], pause: float, budget: int,
         seconds_per_request: float = 0.5) -> dict[str, float]:
    """Number of requests and weighted calls, estimated duration and number of days."""
    requests = sum(len(delivery_days(m)) for m in month_range(start, end)) * len(kinds)
    weighted = requests * WEIGHT
    seconds = requests * (pause + seconds_per_request)
    return {"months": len(month_range(start, end)), "kinds": len(kinds), "requests": requests,
            "weighted_calls": weighted, "hours": round(seconds / 3600, 2),
            "days_needed_at_budget": -(-weighted // budget)}


def run(get: Callable[[str], Response], start: str, end: str, kinds: list[str],
        out_dir: Path = OUT_DIR, log_path: Path = LOG_PATH, pause: float = DEFAULT_PAUSE,
        budget: int = DEFAULT_DAILY_BUDGET,
        sleep: Callable[[float], None] = time.sleep) -> list[MonthResult]:
    write_attribution(out_dir)
    results = []
    for month in month_range(start, end):
        for kind in kinds:
            left = budget - calls_today(log_path)
            r = fetch_month(get, kind, month, out_dir, pause, sleep, left)
            append_log(r, log_path)
            results.append(r)
            print(f"{month} {kind} {r.status:<13} requests={r.requests} rows={r.rows} "
                  f"missing={r.missing_day_locations}/{r.expected_day_locations} "
                  f"{r.seconds:.0f}s {r.error[:120]}", flush=True)
            if r.status == "budget_stop":
                return results
            if r.requests:
                sleep(pause)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch Open-Meteo single-run forecasts.")
    parser.add_argument("--start", required=True, help="first delivery month, YYYY-MM")
    parser.add_argument("--end", required=True, help="last delivery month, YYYY-MM")
    parser.add_argument("--kinds", nargs="+", choices=sorted(KINDS), default=DEFAULT_KINDS)
    parser.add_argument("--pause", type=float, default=DEFAULT_PAUSE)
    parser.add_argument("--daily-budget", type=int, default=DEFAULT_DAILY_BUDGET,
                        help="weighted calls per UTC day")
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    parser.add_argument("--log", type=Path, default=LOG_PATH)
    parser.add_argument("--plan", action="store_true", help="print counts and duration only")
    args = parser.parse_args(argv)

    if args.plan:
        for key, value in plan(args.start, args.end, args.kinds, args.pause,
                               args.daily_budget).items():
            print(f"{key}: {value}")
        return 0
    results = run(http_get, args.start, args.end, args.kinds, args.out_dir, args.log,
                  args.pause, args.daily_budget)
    return 0 if all(r.status in {"ok", "skipped_valid"} for r in results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
