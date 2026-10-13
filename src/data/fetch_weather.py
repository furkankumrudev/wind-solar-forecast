"""Download day-ahead weather forecasts (Open-Meteo Single Runs, ECMWF IFS) in monthly chunks.

Usage:
    python -m src.data.fetch_weather --start 2025-03 --end 2025-03            # download
    python -m src.data.fetch_weather --start 2024-03 --end 2026-09 --plan     # count only
    python -m src.data.fetch_weather --start 2024-03 --end 2026-09 --status   # log summary
    python -m src.data.fetch_weather --start 2024-03 --end 2026-09 --verify   # check files
    python -m src.data.fetch_weather --start 2025-08 --end 2025-08 --recheck-gaps  # retry gaps

For every delivery day D (Europe/Istanbul) and every run kind, one request returns the run for
all locations at once (D-24):
    d2_12z: run D-2 12:00 UTC (main run)      d1_00z: run D-1 00:00 UTC (sensitivity)
Raw responses (72 hours from the run time) are saved as
data/raw/weather/single_runs_{kind}_{YYYY-MM}.csv, where YYYY-MM is the delivery month.

Rate limits of the free API (open-meteo.com/en/terms): 600 calls per minute, 5,000 per hour,
10,000 per day. How multi-location requests are counted is not verified, so each location is
conservatively counted as one call (WEIGHT). Defaults stay far below the limits.
No API key or credential is needed or used.

Errors: network errors, timeouts, broken connections, empty or half JSON, HTTP 429 and 5xx are
retried a few times with exponential backoff. HTTP 400 "model run is not available" is
permanent: it is not retried, the day is written to reports/data_audit/weather_known_gaps.csv
and later runs do not request it again (unless --recheck-gaps). Known gaps are not counted as
missing (D-26, D-27).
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
# First archived ECMWF IFS run of the single-runs API (documentation: 2024-03-14; not verified
# run by run). Delivery days whose run is earlier are not requested: "expected missing".
ARCHIVE_START = pd.Timestamp("2024-03-14 00:00", tz="UTC")

OUT_DIR = Path("data/raw/weather")
LOG_PATH = Path("reports/data_audit/weather_fetch_log.csv")
LOG_FIELDS = ["run_at", "kind", "month", "requests", "weighted_calls", "rows",
              "expected_day_locations", "missing_day_locations", "expected_missing_days",
              "known_gap_days", "missing", "status", "seconds", "error"]
VERIFY_PATH = Path("reports/data_audit/weather/weather_verify.csv")
WEIGHT = len(LOCATIONS)  # conservative: one call per location
DEFAULT_PAUSE = 6.0  # seconds between requests: 600 requests/h = 3,600 weighted calls/h
DEFAULT_DAILY_BUDGET = 6000  # weighted calls per UTC day (free limit 10,000)

KNOWN_GAPS_PATH = Path("reports/data_audit/weather_known_gaps.csv")
GAP_FIELDS = ["kind", "delivery_day", "run_utc", "gap_type", "missing_variables", "permanent",
              "cause", "source", "recorded_at"]
PERMANENT_400 = "model run is not available"
TRANSIENT_STATUS = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 4
BASE_DELAY = 5.0  # seconds; waits 5, 10, 20 between the 4 attempts
MAX_DELAY = 120.0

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
    expected_missing_days: int
    known_gap_days: int
    missing: str
    status: str  # ok | incomplete | error | skipped_valid | budget_stop
    seconds: float
    error: str


# ---------------------------------------------------------------- time helpers


def delivery_days(month: str) -> list[pd.Timestamp]:
    start = pd.Timestamp(f"{month}-01")
    return list(pd.date_range(start, start + pd.offsets.MonthEnd(0), freq="D"))


def available_days(month: str, kind: str) -> list[pd.Timestamp]:
    """Delivery days whose run is not before ARCHIVE_START."""
    return [d for d in delivery_days(month) if run_time(d, kind) >= ARCHIVE_START]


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


def missing_day_locations(df: pd.DataFrame, kind: str, month: str,
                          skip_days: frozenset[str] | set[str] = frozenset()) -> list[str]:
    """'YYYY-MM-DD/location' for every delivery day and location without 24 complete hours.
    Days in `skip_days` ('YYYY-MM-DD', known gaps) are not counted."""
    missing = []
    for day in available_days(month, kind):
        if str(day.date()) in skip_days:
            continue
        run = run_time(day, kind).strftime("%Y-%m-%dT%H:%M")
        part = delivery_rows(df[df["run_utc"] == run], day) if len(df) else df
        for loc in LOCATIONS:
            rows = part[part["location"] == loc] if len(part) else part
            complete = len(rows) == 24 and not rows[VARIABLES].isna().any().any()
            if not complete:
                missing.append(f"{day.date()}/{loc}")
    return missing


# ---------------------------------------------------------------- known gaps


def load_known_gaps(path: Path = KNOWN_GAPS_PATH) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=GAP_FIELDS)
    return pd.read_csv(path, dtype={"delivery_day": str}).reindex(columns=GAP_FIELDS)


def known_gap_days(gaps: pd.DataFrame, kind: str, permanent_only: bool = True) -> set[str]:
    """Delivery days ('YYYY-MM-DD') listed as known gaps for `kind`."""
    sel = gaps["kind"] == kind
    if permanent_only:
        sel &= gaps["permanent"].astype(str).str.lower() == "true"
    return set(gaps.loc[sel, "delivery_day"].astype(str))


def save_known_gaps(rows: list[dict[str, Any]], path: Path = KNOWN_GAPS_PATH,
                    remove: list[tuple[str, str]] | None = None) -> None:
    """Insert or replace gaps by (kind, delivery_day); drop the pairs in `remove`."""
    drop = {(r["kind"], r["delivery_day"]) for r in rows} | set(remove or [])
    if not drop:
        return
    gaps = load_known_gaps(path)
    keep = [(k, d) not in drop for k, d in zip(gaps["kind"], gaps["delivery_day"], strict=True)]
    parts = [df for df in (gaps[keep], pd.DataFrame(rows, columns=GAP_FIELDS)) if len(df)]
    out = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=GAP_FIELDS)
    out = out.sort_values(["kind", "delivery_day"], ignore_index=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, index=False)


# ---------------------------------------------------------------- requests with retries


@dataclass
class Outcome:
    body: Any
    status: str  # ok | permanent | failed
    error: str
    attempts: int


def well_formed(body: Any) -> bool:
    """One item per location, each with an hourly table that has a time axis."""
    items = body if isinstance(body, list) else [body]
    return len(items) == len(LOCATIONS) and all(
        isinstance(i, dict) and isinstance(i.get("hourly"), dict) and "time" in i["hourly"]
        for i in items)


def get_with_retry(get: Callable[[str], Response], url: str, max_attempts: int = MAX_ATTEMPTS,
                   base_delay: float = BASE_DELAY,
                   sleep: Callable[[float], None] = time.sleep) -> Outcome:
    """GET with retries for transient failures and no retry for permanent HTTP 400."""
    error = ""
    for attempt in range(1, max_attempts + 1):
        retry_after = None
        try:
            resp = get(url)
        except Exception as exc:  # noqa: BLE001 - half JSON, broken connection, timeout, ...
            error = f"{type(exc).__name__}: {exc}"[:300]
        else:
            if resp.status == 400 and PERMANENT_400 in resp.error:
                return Outcome(None, "permanent", resp.error, attempt)
            if not resp.error and resp.body is not None and well_formed(resp.body):
                return Outcome(resp.body, "ok", "", attempt)
            error = resp.error or "empty or malformed response"
            transient = (not resp.error or resp.status == 0
                         or resp.status in TRANSIENT_STATUS)
            if not transient:  # other 4xx: retrying will not help
                return Outcome(None, "failed", error, attempt)
            if resp.status == 429:
                retry_after = (resp.headers or {}).get("Retry-After")
        if attempt < max_attempts:
            delay = base_delay * 2 ** (attempt - 1)
            if retry_after is not None and str(retry_after).isdigit():
                delay = max(delay, float(retry_after))
            sleep(min(delay, MAX_DELAY))
    return Outcome(None, "failed", error, max_attempts)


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
                pause: float, sleep: Callable[[float], None], budget_left: int,
                skip_days: frozenset[str] | set[str] = frozenset(),
                gaps_path: Path = KNOWN_GAPS_PATH, max_attempts: int = MAX_ATTEMPTS,
                base_delay: float = BASE_DELAY) -> MonthResult:
    """Request only the delivery days that are missing and not known gaps (`skip_days`).
    Rows of days that are not requested again are kept as they are on disk."""
    run_at = datetime.now(ZoneInfo(TZ)).isoformat(timespec="seconds")
    days = available_days(month, kind)
    n_expected_missing = len(delivery_days(month)) - len(days)
    expected = len(days) * len(LOCATIONS)
    n_known = sum(str(d.date()) in skip_days for d in days)
    path = raw_path(out_dir, kind, month)
    existing = pd.read_csv(path) if path.exists() else pd.DataFrame()
    missing_now = missing_day_locations(existing, kind, month, skip_days)
    if path.exists() and not missing_now:
        return MonthResult(run_at, kind, month, 0, 0, len(existing), expected, 0,
                           n_expected_missing, n_known, "", "skipped_valid", 0.0, "")
    if not days:
        return MonthResult(run_at, kind, month, 0, 0, 0, 0, 0, n_expected_missing, 0, "",
                           "skipped_valid", 0.0, "no archived run for this month")
    missing_dates = {m.split("/")[0] for m in missing_now}
    todo = [d for d in days if str(d.date()) in missing_dates]
    if budget_left < len(todo) * WEIGHT:
        return MonthResult(run_at, kind, month, 0, 0, 0, expected, len(missing_now),
                           n_expected_missing, n_known, "", "budget_stop", 0.0,
                           "daily call budget reached")

    t0 = time.perf_counter()
    frames, errors, units, new_gaps, resolved = [], [], {}, [], []
    for i, day in enumerate(todo):
        run = run_time(day, kind)
        out = get_with_retry(get, request_url(run), max_attempts, base_delay, sleep)
        if out.status == "ok":
            df, units = parse(out.body, run)
            frames.append(df)
            resolved.append((kind, str(day.date())))
        else:
            errors.append(f"{run:%Y-%m-%dT%H:%M}: {out.error}")
            if out.status == "permanent":
                new_gaps.append({"kind": kind, "delivery_day": str(day.date()),
                                 "run_utc": f"{run:%Y-%m-%dT%H:%M}", "gap_type": "absent",
                                 "missing_variables": "all", "permanent": True,
                                 "cause": out.error, "source": "fetch_weather",
                                 "recorded_at": run_at})
        if i < len(todo) - 1:
            sleep(pause)

    requested = {f"{run_time(d, kind):%Y-%m-%dT%H:%M}" for d in todo}
    kept = existing[~existing["run_utc"].isin(requested)] if len(existing) else existing
    data = pd.concat([kept, *frames], ignore_index=True) if frames else existing
    if len(data):
        data = data.sort_values("run_utc", kind="stable", ignore_index=True)
    skip_after = set(skip_days) | {g["delivery_day"] for g in new_gaps}
    missing = missing_day_locations(data, kind, month, skip_after)
    if frames:
        out_dir.mkdir(parents=True, exist_ok=True)
        data.to_csv(path, index=False)
        if units:
            pd.Series(units).to_json(path.with_suffix(".units.json"), indent=1)
    # A day fetched without NaN (e.g. with --recheck-gaps) is no longer a known gap.
    complete = {(kind, r[1]) for r in resolved
                if not any(m.startswith(f"{r[1]}/") for m in missing)}
    if new_gaps or complete:
        save_known_gaps(new_gaps, gaps_path, remove=sorted(complete))
    status = "ok" if not missing else ("error" if not frames and not len(existing)
                                       else "incomplete")
    return MonthResult(run_at, kind, month, len(todo), len(todo) * WEIGHT, len(data), expected,
                       len(missing), n_expected_missing, n_known + len(new_gaps),
                       ";".join(missing)[:2000], status, round(time.perf_counter() - t0, 1),
                       "; ".join(errors)[:500])


def append_log(result: MonthResult, log_path: Path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if log_path.exists():
        old = pd.read_csv(log_path)
        if list(old.columns) != LOG_FIELDS:  # older log without new columns: add them
            old.reindex(columns=LOG_FIELDS).to_csv(log_path, index=False)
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
    requests = sum(len(available_days(m, k)) for m in month_range(start, end) for k in kinds)
    weighted = requests * WEIGHT
    seconds = requests * (pause + seconds_per_request)
    return {"months": len(month_range(start, end)), "kinds": len(kinds), "requests": requests,
            "weighted_calls": weighted, "hours": round(seconds / 3600, 2),
            "days_needed_at_budget": -(-weighted // budget)}


def status(start: str, end: str, kinds: list[str], log_path: Path = LOG_PATH,
           out_dir: Path = OUT_DIR, gaps_path: Path = KNOWN_GAPS_PATH) -> dict[str, Any]:
    """Progress from the log and the files on disk. No network. Known gaps are not missing."""
    log = pd.read_csv(log_path) if log_path.exists() else pd.DataFrame(columns=LOG_FIELDS)
    gaps = load_known_gaps(gaps_path)
    planned = plan(start, end, kinds, 0.0, DEFAULT_DAILY_BUDGET)["requests"]
    done_months, remaining = 0, 0
    for month in month_range(start, end):
        for kind in kinds:
            path = raw_path(out_dir, kind, month)
            days = available_days(month, kind)
            skip = known_gap_days(gaps, kind)
            valid = not days or (path.exists() and not missing_day_locations(
                pd.read_csv(path), kind, month, skip))
            done_months += valid
            remaining += 0 if valid else len(days)
    last = log.groupby(["kind", "month"]).tail(1) if len(log) else log
    return {
        "month_kinds_total": len(month_range(start, end)) * len(kinds),
        "month_kinds_valid_on_disk": done_months,
        "requests_planned": planned,
        "requests_remaining": remaining,
        "requests_sent_total (log)": int(log["requests"].sum()) if len(log) else 0,
        "weighted_calls_today_utc": calls_today(log_path),
        "last_status_counts": last["status"].value_counts().to_dict() if len(last) else {},
        "months_with_errors (last attempt)": sorted(
            f"{r.kind} {r.month}" for r in last.itertuples()
            if r.status in {"error", "incomplete"}) if len(last) else [],
    }


def verify(start: str, end: str, kinds: list[str], out_dir: Path = OUT_DIR,
           verify_path: Path = VERIFY_PATH, gaps_path: Path = KNOWN_GAPS_PATH) -> pd.DataFrame:
    """Per kind and month: day-locations expected and missing, NaN counts in delivery rows.
    Missing day-locations and NaN values are split into known gaps (weather_known_gaps.csv)
    and unexpected ones."""
    gaps = load_known_gaps(gaps_path)
    rows = []
    for month in month_range(start, end):
        for kind in kinds:
            path = raw_path(out_dir, kind, month)
            days = available_days(month, kind)
            known = known_gap_days(gaps, kind, permanent_only=False)
            known_in_month = sorted(str(d.date()) for d in days if str(d.date()) in known)
            row = {"kind": kind, "month": month, "file": path.exists(),
                   "expected_day_locations": len(days) * len(LOCATIONS),
                   "expected_missing_days": len(delivery_days(month)) - len(days),
                   "known_gap_days": ";".join(known_in_month)}
            if path.exists():
                df = pd.read_csv(path)
                missing = missing_day_locations(df, kind, month)
                unexpected = missing_day_locations(df, kind, month, set(known_in_month))
                parts = [delivery_rows(df[df["run_utc"] == run_time(d, kind).strftime(
                    "%Y-%m-%dT%H:%M")], d) for d in days]
                delivered = pd.concat(parts) if parts else df.iloc[0:0]
                in_gap = delivered["date"].dt.strftime("%Y-%m-%d").isin(known_in_month) \
                    if len(delivered) else pd.Series(dtype=bool)
                nan = delivered[VARIABLES].isna()
                row |= {"delivery_rows": len(delivered),
                        "missing_day_locations": len(missing),
                        "missing_known_gaps": len(missing) - len(unexpected),
                        "missing_unexpected": len(unexpected),
                        "missing": ";".join(unexpected)[:1000],
                        "nan_values": int(nan.sum().sum()),
                        "nan_known_gaps": int(nan[in_gap].sum().sum()) if len(nan) else 0,
                        "nan_unexpected": int(nan[~in_gap].sum().sum()) if len(nan) else 0}
                row |= {f"nan_{v}": int(delivered[v].isna().sum()) for v in VARIABLES}
            else:
                n = (len(days) - len(known_in_month)) * len(LOCATIONS)
                row |= {"delivery_rows": 0, "missing_day_locations": len(days) * len(LOCATIONS),
                        "missing_known_gaps": len(known_in_month) * len(LOCATIONS),
                        "missing_unexpected": n, "missing": "no file", "nan_values": None,
                        "nan_known_gaps": None, "nan_unexpected": None}
            rows.append(row)
    out = pd.DataFrame(rows)
    verify_path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(verify_path, index=False)
    return out


def run(get: Callable[[str], Response], start: str, end: str, kinds: list[str],
        out_dir: Path = OUT_DIR, log_path: Path = LOG_PATH, pause: float = DEFAULT_PAUSE,
        budget: int = DEFAULT_DAILY_BUDGET,
        sleep: Callable[[float], None] = time.sleep, gaps_path: Path | None = None,
        recheck_gaps: bool = False) -> list[MonthResult]:
    """Fetch month by month. Known permanent gaps are skipped unless `recheck_gaps`.
    The gaps file defaults to weather_known_gaps.csv next to the log."""
    gaps_path = gaps_path or log_path.parent / KNOWN_GAPS_PATH.name
    write_attribution(out_dir)
    results = []
    for month in month_range(start, end):
        for kind in kinds:
            left = budget - calls_today(log_path)
            skip = set() if recheck_gaps else known_gap_days(load_known_gaps(gaps_path), kind)
            r = fetch_month(get, kind, month, out_dir, pause, sleep, left, skip, gaps_path)
            append_log(r, log_path)
            results.append(r)
            print(f"{month} {kind} {r.status:<13} requests={r.requests} rows={r.rows} "
                  f"missing={r.missing_day_locations}/{r.expected_day_locations} "
                  f"known_gap_days={r.known_gap_days} "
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
    parser.add_argument("--status", action="store_true", help="progress summary, no network")
    parser.add_argument("--verify", action="store_true", help="check all files, no network")
    parser.add_argument("--known-gaps", type=Path, default=KNOWN_GAPS_PATH)
    parser.add_argument("--recheck-gaps", action="store_true",
                        help="request known gap days again (default: skip them)")
    args = parser.parse_args(argv)

    if args.status:
        for key, value in status(args.start, args.end, args.kinds, args.log,
                                 args.out_dir, args.known_gaps).items():
            print(f"{key}: {value}")
        return 0
    if args.verify:
        out = verify(args.start, args.end, args.kinds, args.out_dir, VERIFY_PATH,
                     args.known_gaps)
        print(f"written: {VERIFY_PATH}")
        print(f"month-kinds: {len(out)}, files present: {int(out['file'].sum())}")
        print(f"expected missing days (run before {ARCHIVE_START:%Y-%m-%d}): "
              f"{int(out['expected_missing_days'].sum())}")
        print(f"delivery rows: {int(out['delivery_rows'].sum())}")
        print(f"known gaps ({args.known_gaps}): "
              f"{int(out['missing_known_gaps'].sum())} day-locations, "
              f"{int(out['nan_known_gaps'].fillna(0).sum())} NaN values in delivery rows")
        known = out[out["known_gap_days"].astype(bool)]
        for r in known.itertuples():
            print(f"  {r.kind} {r.month}: {r.known_gap_days}")
        n_missing = int(out["missing_unexpected"].sum())
        n_nan = int(out["nan_unexpected"].fillna(0).sum())
        print(f"unexpected missing day-locations: {n_missing}")
        print(f"unexpected NaN values in delivery rows: {n_nan}")
        bad = out[out["missing_unexpected"] > 0]
        if len(bad):
            print(bad[["kind", "month", "missing_unexpected", "missing"]].to_string(
                index=False, max_colwidth=80))
        return 0 if n_missing == 0 and n_nan == 0 else 2

    if args.plan:
        for key, value in plan(args.start, args.end, args.kinds, args.pause,
                               args.daily_budget).items():
            print(f"{key}: {value}")
        return 0
    results = run(http_get, args.start, args.end, args.kinds, args.out_dir, args.log,
                  args.pause, args.daily_budget, gaps_path=args.known_gaps,
                  recheck_gaps=args.recheck_gaps)
    return 0 if all(r.status in {"ok", "skipped_valid"} for r in results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
