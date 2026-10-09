"""Probe free, key-less Open-Meteo weather APIs with a few small requests. No bulk download.

Usage:
    python -m src.data.probe_weather

Each probe is one HTTP GET. Responses are summarized (rows, NaN share per variable, first and
last timestamp, HTTP status, rate-limit headers) in reports/data_audit/weather_probe/. Raw
hourly values of the small windows are saved as CSV next to the summary.

Locations are city centre coordinates, not wind or solar plant locations (a limitation).
No API key or credential is used or needed for the free non-commercial API.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

OUT_DIR = Path("reports/data_audit/weather_probe")
TZ = "Europe/Istanbul"

LOCATIONS: dict[str, tuple[float, float, str]] = {
    "canakkale": (40.15, 26.41, "wind"),
    "izmir": (38.42, 27.14, "wind"),
    "balikesir": (39.65, 27.89, "wind"),
    "hatay": (36.20, 36.16, "wind"),
    "konya": (37.87, 32.48, "solar"),
    "sanliurfa": (37.16, 38.80, "solar"),
}
VARIABLES = [
    "wind_speed_10m", "wind_speed_100m", "wind_direction_10m", "wind_direction_100m",
    "temperature_2m", "cloud_cover", "shortwave_radiation", "direct_radiation",
]

ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
HIST_FORECAST = "https://historical-forecast-api.open-meteo.com/v1/forecast"
PREVIOUS_RUNS = "https://previous-runs-api.open-meteo.com/v1/forecast"
SINGLE_RUNS = "https://single-runs-api.open-meteo.com/v1/forecast"


@dataclass
class Probe:
    name: str
    base: str
    params: dict[str, Any]
    note: str = ""
    expect_error: bool = False


@dataclass
class Response:
    status: int
    headers: dict[str, str]
    body: Any
    seconds: float
    error: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def coords(names: list[str]) -> dict[str, str]:
    lat = ",".join(str(LOCATIONS[n][0]) for n in names)
    lon = ",".join(str(LOCATIONS[n][1]) for n in names)
    return {"latitude": lat, "longitude": lon}


def build_url(base: str, params: dict[str, Any]) -> str:
    flat = {k: ",".join(v) if isinstance(v, list) else v for k, v in params.items()}
    return f"{base}?{urllib.parse.urlencode(flat, safe=',:')}"


def http_get(url: str, timeout: float = 60.0) -> Response:
    """GET a JSON URL. HTTP errors are returned as a Response, never raised."""
    t0 = time.perf_counter()
    req = urllib.request.Request(url, headers={"User-Agent": "wind-solar-forecast-probe"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return Response(resp.status, dict(resp.headers), body,
                            round(time.perf_counter() - t0, 2))
    except urllib.error.HTTPError as exc:
        text = exc.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(text)
        except json.JSONDecodeError:
            body = {"raw": text[:300]}
        reason = body.get("reason", "") if isinstance(body, dict) else ""
        return Response(exc.code, dict(exc.headers), body, round(time.perf_counter() - t0, 2),
                        error=f"HTTP {exc.code}: {reason}"[:300])
    except (urllib.error.URLError, TimeoutError) as exc:
        return Response(0, {}, None, round(time.perf_counter() - t0, 2),
                        error=f"{type(exc).__name__}: {exc}"[:300])


def hourly_frames(body: Any, names: list[str]) -> dict[str, pd.DataFrame]:
    """Hourly table per location. One location gives an object, several give a list."""
    items = body if isinstance(body, list) else [body]
    frames = {}
    for name, item in zip(names, items, strict=True):
        hourly = dict(item.get("hourly", {}))
        if "time" not in hourly:
            frames[name] = pd.DataFrame()
            continue
        frames[name] = pd.DataFrame(hourly)
    return frames


def summarize(probe: Probe, resp: Response, names: list[str]) -> list[dict[str, Any]]:
    """One row per location and variable."""
    rate_headers = {k: v for k, v in resp.headers.items() if "rate" in k.lower()
                    or "limit" in k.lower() or "retry" in k.lower()}
    base = {"probe": probe.name, "endpoint": probe.base, "status": resp.status,
            "seconds": resp.seconds, "error": resp.error, "expect_error": probe.expect_error,
            "rate_headers": rate_headers, "note": probe.note}
    if resp.error or resp.body is None:
        return [base | {"location": ",".join(names)}]
    items = resp.body if isinstance(resp.body, list) else [resp.body]
    rows = []
    for name, item, (loc, df) in zip(names, items, hourly_frames(resp.body, names).items(),
                                     strict=True):
        meta = {"location": loc, "utc_offset_seconds": item.get("utc_offset_seconds"),
                "timezone": item.get("timezone"), "grid_lat": item.get("latitude"),
                "grid_lon": item.get("longitude"), "rows": len(df),
                "first_time": df["time"].iloc[0] if len(df) else None,
                "last_time": df["time"].iloc[-1] if len(df) else None}
        value_cols = [c for c in df.columns if c != "time"]
        if not value_cols:
            rows.append(base | meta)
        for col in value_cols:
            values = pd.to_numeric(df[col], errors="coerce")
            rows.append(base | meta | {
                "variable": col, "unit": item.get("hourly_units", {}).get(col),
                "nan_share": float(values.isna().mean()),
                "first_valid_time": df.loc[values.notna(), "time"].iloc[0]
                if values.notna().any() else None,
            })
        assert name == loc
    return rows


def probes() -> list[tuple[Probe, list[str]]]:
    all_locs = list(LOCATIONS)
    one = ["canakkale"]
    hourly_prev = [f"{v}_previous_day{d}"
                   for v in ("wind_speed_10m", "wind_speed_100m", "shortwave_radiation")
                   for d in (1, 2)]
    return [
        # (a) reanalysis back to 2020-01: one month, all locations, all variables.
        (Probe("archive_era5_2020-01", ARCHIVE,
               coords(all_locs) | {"start_date": "2020-01-01", "end_date": "2020-01-31",
                                   "hourly": VARIABLES, "models": "era5",
                                   "timezone": "GMT", "timeformat": "iso8601"}), all_locs),
        (Probe("archive_era5_recent", ARCHIVE,
               coords(one) | {"start_date": "2026-09-25", "end_date": "2026-10-08",
                              "hourly": ["wind_speed_100m"], "models": "era5",
                              "timezone": "GMT"},
               "how close to today does ERA5 reach"), one),
        # (c) timezone handling: same day in Europe/Istanbul and as unixtime.
        (Probe("archive_tz_istanbul", ARCHIVE,
               coords(one) | {"start_date": "2020-01-01", "end_date": "2020-01-01",
                              "hourly": ["temperature_2m"], "models": "era5",
                              "timezone": TZ}), one),
        (Probe("archive_tz_unixtime", ARCHIVE,
               coords(one) | {"start_date": "2020-01-01", "end_date": "2020-01-01",
                              "hourly": ["temperature_2m"], "models": "era5",
                              "timezone": "GMT", "timeformat": "unixtime"}), one),
        # (b) historical forecast archive (stitched first hours of each run).
        *[(Probe(f"hist_forecast_{d[:7]}", HIST_FORECAST,
                 coords(one) | {"start_date": d, "end_date": d, "hourly": VARIABLES,
                                "timezone": "GMT"},
                 "default best_match; stitched first hours of runs"), one)
          for d in ("2020-01-01", "2021-06-01", "2022-06-01", "2023-06-01")],
        (Probe("hist_forecast_ecmwf_ifs_2020-01", HIST_FORECAST,
               coords(one) | {"start_date": "2020-01-01", "end_date": "2020-01-01",
                              "hourly": VARIABLES, "models": "ecmwf_ifs",
                              "timezone": "GMT"},
               "docs: ECMWF IFS HRES from 2017"), one),
        # (b) previous runs: fixed lead offsets of 1 and 2 days.
        *[(Probe(f"previous_runs_{d[:7]}", PREVIOUS_RUNS,
                 coords(one) | {"start_date": d, "end_date": d, "hourly": hourly_prev,
                                "timezone": "GMT"},
                 "previous_dayN = value predicted about N x 24 h before valid time"), one)
          for d in ("2023-12-01", "2024-02-01", "2024-04-01", "2024-07-01", "2024-10-01",
                    "2025-01-01", "2025-06-01")],
        # (b) single runs: a run chosen by UTC initialisation time.
        *[(Probe(f"single_run_{r[:13]}", SINGLE_RUNS,
                 coords(one) | {"run": r, "hourly": ["wind_speed_100m", "shortwave_radiation"],
                                "models": "ecmwf_ifs", "forecast_days": 3, "timezone": "GMT"},
                 "run = UTC initialisation time", expect_error=r < "2024-03"), one)
          for r in ("2024-01-01T00:00", "2024-06-01T00:00", "2026-09-01T00:00")],
        # (d) error behaviour: unknown variable.
        (Probe("error_unknown_variable", ARCHIVE,
               coords(one) | {"start_date": "2020-01-01", "end_date": "2020-01-01",
                              "hourly": ["not_a_variable"]}, expect_error=True), one),
    ]


def run(get: Callable[[str], Response] = http_get, out_dir: Path = OUT_DIR,
        pause: float = 1.0, sleep: Callable[[float], None] = time.sleep) -> pd.DataFrame:
    out_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for probe, names in probes():
        resp = get(build_url(probe.base, probe.params))
        rows.extend(summarize(probe, resp, names))
        if not resp.error and resp.body is not None:
            for loc, df in hourly_frames(resp.body, names).items():
                if len(df):
                    df.to_csv(out_dir / f"{probe.name}_{loc}.csv", index=False)
        print(f"{probe.name:<34} status={resp.status} {resp.seconds:>5.1f}s {resp.error}",
              flush=True)
        sleep(pause)
    summary = pd.DataFrame(rows)
    summary.to_csv(out_dir / "probe_summary.csv", index=False)
    return summary


def main() -> int:
    summary = run()
    has_error = summary["error"].fillna("") != ""
    unexpected = summary[has_error != summary["expect_error"]]
    print(f"unexpected outcomes: {len(unexpected)}")
    return 0 if unexpected.empty else 1


if __name__ == "__main__":
    raise SystemExit(main())
