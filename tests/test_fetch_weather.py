"""Tests for src.data.fetch_weather and src.data.weather_pilot. No network: fake responses."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.data import fetch_weather as fw
from src.data import weather_pilot as wp
from src.data.probe_weather import Response


def fake_body(run: pd.Timestamp, hours: int = 72, nan_var: str | None = None) -> list[dict]:
    times = pd.date_range(run.tz_localize(None), periods=hours, freq="h")
    hourly = {"time": [t.strftime("%Y-%m-%dT%H:%M") for t in times]}
    for var in fw.VARIABLES:
        hourly[var] = [None if var == nan_var else 1.0] * hours
    units = {"time": "iso8601"} | {v: "m/s" for v in fw.VARIABLES}
    return [{"hourly": hourly, "hourly_units": units} for _ in fw.LOCATIONS]


def fake_get_factory(fail_runs: set[str] | None = None, calls: list[str] | None = None):
    fail_runs = fail_runs or set()

    def get(url: str) -> Response:
        if calls is not None:
            calls.append(url)
        run = url.split("run=")[1].split("&")[0]
        if run in fail_runs:
            return Response(400, {}, {"error": True}, 0.0, "HTTP 400: not available")
        return Response(200, {}, fake_body(pd.Timestamp(run, tz="UTC")), 0.0)

    return get


def no_sleep(_: float) -> None:
    pass


def test_run_times_and_delivery_window() -> None:
    day = pd.Timestamp("2025-03-10")
    assert fw.run_time(day, "d2_12z") == pd.Timestamp("2025-03-08 12:00", tz="UTC")
    assert fw.run_time(day, "d1_00z") == pd.Timestamp("2025-03-09 00:00", tz="UTC")
    first, last = fw.delivery_window_utc(day)
    assert first == pd.Timestamp("2025-03-09 21:00", tz="UTC")
    assert last == pd.Timestamp("2025-03-10 20:00", tz="UTC")


def test_request_url_parameters() -> None:
    url = fw.request_url(pd.Timestamp("2025-03-08 12:00", tz="UTC"))
    for part in ("run=2025-03-08T12:00", "models=ecmwf_ifs", "wind_speed_unit=ms",
                 "timezone=GMT", "forecast_days=3", "single-runs-api"):
        assert part in url
    assert "key" not in url.lower()


def test_fetch_month_complete(tmp_path: Path) -> None:
    calls: list[str] = []
    r = fw.fetch_month(fake_get_factory(calls=calls), "d2_12z", "2025-02", tmp_path, 0.0,
                       no_sleep, budget_left=10_000)
    assert r.status == "ok" and r.requests == 28 and len(calls) == 28
    assert r.weighted_calls == 28 * len(fw.LOCATIONS)
    assert r.missing_day_locations == 0
    assert fw.raw_path(tmp_path, "d2_12z", "2025-02").exists()


def test_fetch_month_records_missing_days(tmp_path: Path) -> None:
    get = fake_get_factory(fail_runs={"2025-02-08T12:00"})  # run for delivery day 2025-02-10
    r = fw.fetch_month(get, "d2_12z", "2025-02", tmp_path, 0.0, no_sleep, budget_left=10_000)
    assert r.status == "incomplete"
    assert r.missing_day_locations == len(fw.LOCATIONS)
    assert "2025-02-10/canakkale" in r.missing and "HTTP 400" in r.error


def test_nan_values_count_as_missing() -> None:
    run = fw.run_time(pd.Timestamp("2025-02-01"), "d1_00z")
    df, units = fw.parse(fake_body(run, nan_var="cloud_cover"), run)
    assert units["wind_speed_100m"] == "m/s"
    missing = fw.missing_day_locations(df, "d1_00z", "2025-02")
    assert "2025-02-01/izmir" in missing


def test_resume_skips_valid_month(tmp_path: Path) -> None:
    fw.fetch_month(fake_get_factory(), "d1_00z", "2025-02", tmp_path, 0.0, no_sleep, 10_000)
    calls: list[str] = []
    r = fw.fetch_month(fake_get_factory(calls=calls), "d1_00z", "2025-02", tmp_path, 0.0,
                       no_sleep, 10_000)
    assert r.status == "skipped_valid" and calls == []


def test_budget_stop_and_log(tmp_path: Path) -> None:
    log = tmp_path / "log.csv"
    results = fw.run(fake_get_factory(), "2025-02", "2025-03", ["d2_12z"], tmp_path, log,
                     pause=0.0, budget=28 * len(fw.LOCATIONS), sleep=no_sleep)
    assert [r.status for r in results] == ["ok", "budget_stop"]
    logged = pd.read_csv(log)
    assert list(logged.columns) == fw.LOG_FIELDS
    assert fw.calls_today(log) == 28 * len(fw.LOCATIONS)
    assert "Weather data by Open-Meteo.com" in (tmp_path / "ATTRIBUTION.txt").read_text(
        encoding="utf-8")


def test_plan_counts() -> None:
    p = fw.plan("2025-01", "2025-02", ["d2_12z", "d1_00z"], pause=6.0, budget=6000)
    assert p["requests"] == (31 + 28) * 2
    assert p["weighted_calls"] == p["requests"] * len(fw.LOCATIONS)
    assert p["days_needed_at_budget"] == 1


def test_pilot_delivery_table_lead_hours_and_local_hours(tmp_path: Path) -> None:
    fw.fetch_month(fake_get_factory(), "d2_12z", "2025-02", tmp_path, 0.0, no_sleep, 10_000)
    df = pd.read_csv(fw.raw_path(tmp_path, "d2_12z", "2025-02"))
    table = wp.delivery_table(df, "d2_12z", "2025-02")
    assert (table["lead_hours"].min(), table["lead_hours"].max()) == (33, 56)
    assert len(table) == 28 * 24 * len(fw.LOCATIONS)
    rows = wp.checks(table, "d2_12z", {v: "m/s" for v in fw.VARIABLES})
    check = {r["check"]: r["value"] for r in rows}
    assert check["local hours per day-location equal 0..23"] is True
    assert check["date offset"] == "+0300"
