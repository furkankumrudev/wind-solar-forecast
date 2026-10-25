"""Tests for src.features.build_features: every column is known at D-1 10:00."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.data import fetch_weather as fw
from src.data.weather_alignment import load_runs
from src.features import build_features as bf
from src.features import info_set as fs
from src.features.info_set import last_observed

DAY = "2025-02-11"


def synthetic_master() -> pd.DataFrame:
    idx = pd.date_range("2023-06-01", "2025-02-28 23:00", freq="h", tz=fw.TZ)
    rng = np.random.default_rng(3)
    day = np.clip(np.sin((idx.hour - 6) / 12 * np.pi), 0, None)
    return pd.DataFrame({"wind_rt": rng.uniform(0, 100, len(idx)),
                         "sun_rt": day * 10 * rng.uniform(0.5, 1, len(idx)),
                         "sun_uevm": day * 50 * rng.uniform(0.5, 1, len(idx))}, index=idx)


def synthetic_runs(tmp_path) -> pd.DataFrame:
    frames = []
    for day in fw.available_days("2025-02", "d2_12z"):
        run = fw.run_time(day, "d2_12z")
        times = pd.date_range(run, periods=72, freq="h")
        df = pd.DataFrame({"location": np.repeat(list(fw.LOCATIONS), 72),
                           "run_utc": run.strftime("%Y-%m-%dT%H:%M"),
                           "time_utc": np.tile(times.strftime("%Y-%m-%dT%H:%M"), 6)})
        for v in fw.VARIABLES:
            df[v] = np.tile(np.arange(72, dtype=float) + 1, 6)
        frames.append(df)
    pd.concat(frames).to_csv(fw.raw_path(tmp_path, "d2_12z", "2025-02"), index=False)
    return load_runs(tmp_path, "d2_12z", fw.load_known_gaps(tmp_path / "none.csv"))


def features_of(master, runs, case, gaps=frozenset()) -> pd.DataFrame:
    t = bf.build(master, case, runs, set(gaps), first="2025-02-10", last="2025-02-12")
    return t.drop(columns=bf.TARGET_COLUMNS)


@pytest.mark.parametrize("case", list(bf.CASES))
def test_every_column_is_registered_and_passes_the_info_set(case: str, tmp_path) -> None:
    sources = bf.column_sources(case)
    for specs in sources.values():
        fs.check_features(specs)
    t = features_of(synthetic_master(), synthetic_runs(tmp_path), case)
    assert set(t.columns) == set(sources)


@pytest.mark.parametrize("case", list(bf.CASES))
def test_features_ignore_data_after_origin(case: str, tmp_path) -> None:
    master, runs = synthetic_master(), synthetic_runs(tmp_path)
    before = features_of(master, runs, case).loc[DAY]
    poisoned = master.copy()
    poisoned[poisoned.index > last_observed(DAY)] = 1e9
    after = features_of(poisoned, runs, case).loc[DAY]
    pd.testing.assert_frame_equal(before, after)
    assert before.notna().all().all()


def test_weather_values_come_from_the_run_of_the_day(tmp_path) -> None:
    t = features_of(synthetic_master(), synthetic_runs(tmp_path), "solar")
    # 2025-02-11 00:00 local = 02-10 21:00 UTC = run hour 33 of run 02-09 12 UTC; value = hour + 1.
    h = pd.Timestamp(f"{DAY} 00:00", tz=fw.TZ)
    assert t.at[h, "temperature_2m_konya"] == 34  # k = 0
    assert t.at[h, "shortwave_radiation_konya"] == 35  # k = -1: value labelled t + 1


def test_gap_days_are_flagged(tmp_path) -> None:
    t = bf.build(synthetic_master(), "wind", synthetic_runs(tmp_path), {DAY},
                 first="2025-02-10", last="2025-02-12")
    assert t.loc[DAY, "weather_missing"].all() and not t.loc["2025-02-10", "weather_missing"].any()


def test_solar_elevation_at_equinox_noon() -> None:
    lat, lon = 37.0, 35.0
    # solar noon at lon 35 E is about 12:00 + (45 - 35) * 4 min local (UTC+3), equinox 2025-03-20
    t = pd.DatetimeIndex([pd.Timestamp("2025-03-20 12:47", tz=fw.TZ)])
    s = bf.solar_elevation_sin(t, lat, lon)[0]
    assert abs(np.degrees(np.arcsin(s)) - (90 - lat)) < 1.0
    night = pd.DatetimeIndex([pd.Timestamp("2025-03-20 00:30", tz=fw.TZ)])
    assert bf.solar_elevation_sin(night, lat, lon)[0] == 0
