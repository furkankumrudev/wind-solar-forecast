"""Tests for src.data.weather_nan_audit (synthetic frames, no files, no network)."""

from __future__ import annotations

import pandas as pd

from src.data import fetch_weather as fw
from src.data import weather_nan_audit as wa
from tests.test_fetch_weather import fake_body


def month_frame(month: str, kind: str, drop: str | None = None,
                nan_day: str | None = None) -> pd.DataFrame:
    """A month of runs with radiation NaN at lead 0, one absent day and one day with NaN."""
    frames = []
    for day in fw.available_days(month, kind):
        if str(day.date()) == drop:
            continue
        run = fw.run_time(day, kind)
        df, _ = fw.parse(fake_body(run), run)
        lead0 = df["time_utc"] == df["run_utc"]
        df.loc[lead0, ["shortwave_radiation", "direct_radiation"]] = None
        if str(day.date()) == nan_day:
            df["temperature_2m"] = None
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def test_run_days_classifies_absent_nan_and_lead0() -> None:
    df = month_frame("2025-02", "d2_12z", drop="2025-02-10", nan_day="2025-02-11")
    days = wa.run_days(df, "d2_12z", "2025-02").set_index("delivery_day")
    assert days.loc["2025-02-10", "gap_type"] == "absent"
    assert days.loc["2025-02-11", "gap_type"] == "nan"
    assert days.loc["2025-02-11", "missing_variables"] == "temperature_2m"
    ok = days[days["gap_type"] == "ok"]
    assert len(ok) == 26
    assert (ok["nan_delivery"] == 0).all()
    assert (ok["nan_lead0"] == 2 * len(fw.LOCATIONS)).all()
    assert (ok["lead0_nan_variables"] == "shortwave_radiation,direct_radiation").all()


def test_known_gaps_cause_and_permanence() -> None:
    df = month_frame("2025-02", "d2_12z", drop="2025-02-10", nan_day="2025-02-11")
    days = wa.run_days(df, "d2_12z", "2025-02")
    gaps = {g["delivery_day"]: g for g in wa.known_gaps(days, {})}
    assert set(gaps) == {"2025-02-10", "2025-02-11"}
    assert gaps["2025-02-10"]["permanent"] is False  # no HTTP 400 in the log
    assert gaps["2025-02-11"]["permanent"] is True
    causes = {"2025-02-08T12:00": "HTTP 400: " + fw.PERMANENT_400}
    with_cause = {g["delivery_day"]: g["permanent"] for g in wa.known_gaps(days, causes)}
    assert with_cause["2025-02-10"] is True
