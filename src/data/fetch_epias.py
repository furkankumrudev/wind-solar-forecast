"""Download raw EPIAS data in monthly chunks and validate every file.

Usage:
    python -m src.data.fetch_epias --services gen mcp imb lep cons uevm --start 2020-01 --end 2026-09
    python -m src.data.fetch_epias --login-test

Credentials are read by eptr2 from `.env` (EPTR_USERNAME, EPTR_PASSWORD). This module never
reads, prints or logs them. Error messages are scrubbed before they are printed or logged.
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import pandas as pd

TZ = "Europe/Istanbul"

# Short name -> eptr2 call key (see docs/DATA_NOTES.md).
SERVICES: dict[str, str] = {
    "gen": "rt-gen",
    "mcp": "mcp",
    "imb": "mcp-smp-imb",
    "lep": "load-plan",
    "cons": "rt-cons",
    "uevm": "uevm",
}

DEFAULT_OUT_DIR = Path("data/raw")
DEFAULT_LOG_PATH = Path("reports/data_audit/fetch_log.csv")
LOG_FIELDS = [
    "run_at", "service", "month", "rows", "expected", "status", "attempts", "seconds", "error",
]


class Client(Protocol):
    def call(self, key: str, **kwargs: Any) -> pd.DataFrame: ...


@dataclass
class FetchResult:
    run_at: str
    service: str
    month: str
    rows: int
    expected: int
    status: str  # ok | skipped_valid | invalid | empty | error
    attempts: int
    seconds: float
    error: str


# ---------------------------------------------------------------- months and expectations


def month_range(start: str, end: str) -> list[str]:
    """Inclusive list of months 'YYYY-MM' from start to end."""
    periods = pd.period_range(pd.Period(start, "M"), pd.Period(end, "M"), freq="M")
    if len(periods) == 0:
        raise ValueError(f"empty month range: {start} .. {end}")
    return [str(p) for p in periods]


def month_bounds(month: str) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Start (inclusive) and end (exclusive) of a month in Europe/Istanbul."""
    start = pd.Timestamp(f"{month}-01").tz_localize(TZ)
    end = (pd.Timestamp(f"{month}-01") + pd.offsets.MonthBegin(1)).tz_localize(TZ)
    return start, end


def expected_hours(month: str) -> int:
    """Number of hours in the month (DST-aware, Türkiye has fixed +03:00 since 2016)."""
    start, end = month_bounds(month)
    return int((end - start) / pd.Timedelta(hours=1))


def month_dates(month: str) -> tuple[str, str]:
    """First and last calendar day of the month as 'YYYY-MM-DD' (request parameters)."""
    start, end = month_bounds(month)
    last = end - pd.Timedelta(days=1)
    return start.strftime("%Y-%m-%d"), last.strftime("%Y-%m-%d")


def raw_path(out_dir: Path, service: str, month: str) -> Path:
    return out_dir / f"{service}_{month}.csv"


# ---------------------------------------------------------------- validation


def validate_hourly(df: pd.DataFrame | None, month: str) -> list[str]:
    """Return a list of problems. Empty list means the monthly hourly table is valid."""
    if df is None or len(df) == 0:
        return ["empty table"]
    if "date" not in df.columns:
        return ["no 'date' column"]

    problems: list[str] = []
    expected = expected_hours(month)
    if len(df) != expected:
        problems.append(f"rows {len(df)} != expected {expected}")

    try:
        parsed = pd.to_datetime(df["date"])
    except (ValueError, TypeError) as exc:
        return problems + [f"date not parseable ({type(exc).__name__})"]
    if not isinstance(parsed.dtype, pd.DatetimeTZDtype):
        return problems + ["date is not timezone-aware"]

    if parsed.duplicated().any():
        problems.append(f"{int(parsed.duplicated().sum())} duplicated dates")
    start, end = month_bounds(month)
    outside = ~((parsed >= start) & (parsed < end))
    if outside.any():
        problems.append(f"{int(outside.sum())} dates outside {month}")
    return problems


def is_valid_file(path: Path, month: str) -> tuple[bool, int]:
    """Check an existing raw file. Returns (valid, rows)."""
    if not path.exists():
        return False, 0
    try:
        df = pd.read_csv(path)
    except (pd.errors.EmptyDataError, pd.errors.ParserError, OSError):
        return False, 0
    return not validate_hourly(df, month), len(df)


# ---------------------------------------------------------------- error scrubbing


def scrub(message: str, max_len: int = 300) -> str:
    """Remove credentials and tickets from an error message and shorten it."""
    secrets = [os.environ.get("EPTR_USERNAME"), os.environ.get("EPTR_PASSWORD")]
    for secret in secrets:
        if secret:
            message = message.replace(secret, "***")
    message = re.sub(r"TGT-[A-Za-z0-9\-_.]+", "TGT-***", message)
    message = re.sub(r"(?i)(password|passwd|pwd|username|tgt)\s*[=:]\s*\S+", r"\1=***", message)
    message = " ".join(message.split())
    return message[:max_len]


# ---------------------------------------------------------------- fetching


def fetch_month(
    client: Client,
    service: str,
    month: str,
    out_dir: Path = DEFAULT_OUT_DIR,
    max_attempts: int = 3,
    sleep: Callable[[float], None] = time.sleep,
) -> FetchResult:
    """Fetch one service for one month, validate it, save it. Never raises on API errors.

    A file that already exists and is valid is not downloaded again. A non-empty table that
    fails validation is still saved (raw data is kept as delivered, see D-07) and logged as
    'invalid'; an empty table is not saved.
    """
    run_at = datetime.now(ZoneInfo(TZ)).isoformat(timespec="seconds")
    expected = expected_hours(month)
    path = raw_path(out_dir, service, month)

    valid, rows = is_valid_file(path, month)
    if valid:
        return FetchResult(run_at, service, month, rows, expected, "skipped_valid", 0, 0.0, "")

    start_date, end_date = month_dates(month)
    t0 = time.perf_counter()
    status, error, rows, attempts = "error", "", 0, 0
    for attempt in range(1, max_attempts + 1):
        attempts = attempt
        try:
            df = client.call(SERVICES[service], start_date=start_date, end_date=end_date)
        except Exception as exc:  # noqa: BLE001 - any API failure must not stop the run
            status, error, rows = "error", scrub(f"{type(exc).__name__}: {exc}"), 0
        else:
            rows = 0 if df is None else len(df)
            problems = validate_hourly(df, month)
            if not problems:
                out_dir.mkdir(parents=True, exist_ok=True)
                df.to_csv(path, index=False)
                status, error = "ok", ""
                break
            status = "empty" if rows == 0 else "invalid"
            error = "; ".join(problems)
            if rows > 0:
                out_dir.mkdir(parents=True, exist_ok=True)
                df.to_csv(path, index=False)
        if attempt < max_attempts:
            sleep(2.0 * attempt)

    seconds = round(time.perf_counter() - t0, 2)
    return FetchResult(run_at, service, month, rows, expected, status, attempts, seconds, error)


def append_log(results: list[FetchResult], log_path: Path = DEFAULT_LOG_PATH) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    new_file = not log_path.exists()
    with log_path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=LOG_FIELDS)
        if new_file:
            writer.writeheader()
        for r in results:
            writer.writerow(asdict(r))


def run(
    client: Client,
    services: list[str],
    start: str,
    end: str,
    out_dir: Path = DEFAULT_OUT_DIR,
    log_path: Path = DEFAULT_LOG_PATH,
    max_attempts: int = 3,
    sleep: Callable[[float], None] = time.sleep,
    verbose: bool = True,
) -> list[FetchResult]:
    """Fetch all services month by month. Each result is logged as soon as it is known."""
    results: list[FetchResult] = []
    for month in month_range(start, end):
        for service in services:
            r = fetch_month(client, service, month, out_dir, max_attempts, sleep)
            append_log([r], log_path)
            results.append(r)
            if verbose:
                msg = f"{month} {service:<5} {r.status:<13} {r.rows:>4}/{r.expected} {r.seconds:>6.1f}s"
                print(msg + (f"  {r.error}" if r.error else ""), flush=True)
    return results


def make_client() -> Client:
    """Log in with eptr2. Credentials come from .env via eptr2 itself."""
    from eptr2 import EPTR2

    return EPTR2(use_dotenv=True, recycle_tgt=True)


def login_test(day: str = "2025-08-01") -> int:
    """Log in and fetch one day of 'mcp'. Prints only shape and columns."""
    try:
        client = make_client()
        df = client.call("mcp", start_date=day, end_date=day)
    except Exception as exc:  # noqa: BLE001
        print(f"LOGIN TEST FAILED: {scrub(f'{type(exc).__name__}: {exc}')}")
        return 1
    rows = 0 if df is None else len(df)
    print(f"LOGIN TEST OK: mcp {day} rows={rows} columns={list(df.columns) if rows else []}")
    return 0 if rows == 24 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch raw EPIAS data in monthly chunks.")
    parser.add_argument("--services", nargs="+", choices=sorted(SERVICES), default=list(SERVICES))
    parser.add_argument("--start", help="first month, YYYY-MM")
    parser.add_argument("--end", help="last month, YYYY-MM")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--log", type=Path, default=DEFAULT_LOG_PATH)
    parser.add_argument("--max-attempts", type=int, default=3)
    parser.add_argument("--login-test", action="store_true", help="fetch one day of mcp and stop")
    args = parser.parse_args(argv)

    if args.login_test:
        return login_test()
    if not args.start or not args.end:
        parser.error("--start and --end are required")

    try:
        client = make_client()
    except Exception as exc:  # noqa: BLE001
        print(f"LOGIN FAILED: {scrub(f'{type(exc).__name__}: {exc}')}")
        return 1

    results = run(client, args.services, args.start, args.end, args.out_dir, args.log,
                  args.max_attempts)
    counts = pd.Series([r.status for r in results]).value_counts()
    print("Summary:", counts.to_dict())
    return 0 if set(counts.index) <= {"ok", "skipped_valid"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
