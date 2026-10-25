"""Tests for src.data.weather_alignment (synthetic runs, no files, no network)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.data import fetch_weather as fw
from src.data import weather_alignment as wa


def runs_for(month: str, kind: str = "d2_12z", skip: str | None = None) -> pd.DataFrame:
    """Runs where every variable equals the hour index counted from the run start, so the
    value tells which run and which time it came from."""
    frames = []
    for day in fw.available_days(month, kind):
        if str(day.date()) == skip:
            continue
        run = fw.run_time(day, kind)
        times = pd.date_range(run, periods=72, freq="h")
        df = pd.DataFrame({"location": np.repeat(list(fw.LOCATIONS), 72),
                           "run_utc": run.strftime("%Y-%m-%dT%H:%M"),
                           "time_utc": np.tile(times.strftime("%Y-%m-%dT%H:%M"), 6)})
        for v in fw.VARIABLES:
            df[v] = np.tile(np.arange(72, dtype=float), 6)
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def write_month(tmp_path: Path, month: str, kind: str = "d2_12z",
                skip: str | None = None) -> None:
    runs_for(month, kind, skip).to_csv(fw.raw_path(tmp_path, kind, month), index=False)


def test_shift_takes_value_from_the_same_run(tmp_path: Path) -> None:
    write_month(tmp_path, "2025-02")
    runs = wa.load_runs(tmp_path, "d2_12z", fw.load_known_gaps(tmp_path / "none.csv"))
    base = wa.shifted_delivery(runs, "wind_speed_100m", 0)
    # Delivery day 2025-02-10 00:00 local = 2025-02-09 21:00 UTC = run hour 33 (run 02-08 12z).
    t0 = pd.Timestamp("2025-02-10 00:00", tz=fw.TZ)
    assert base.loc[t0, "konya"] == 33
    for k in wa.SHIFTS:
        wide = wa.shifted_delivery(runs, "wind_speed_100m", k)
        assert wide.loc[t0, "konya"] == 33 - k  # value labelled t - k, same run
        assert len(wide) == len(base) and not wide.isna().any().any()


def test_k_minus_one_equals_pilot_next() -> None:
    assert wa.PILOT_NAME[-1] == "next" and wa.PILOT_NAME[0] == "same"
    s = pd.Series([1.0, 2.0, 3.0], index=pd.date_range("2025-03-01", periods=3, freq="h",
                                                         tz=fw.TZ))
    pilot_next = s.shift(-1, freq="h")  # weather_pilot.ALIGNMENTS["next"]
    assert pilot_next[s.index[0]] == s[s.index[1]]  # value labelled t+1 at t


def test_known_gap_days_are_excluded(tmp_path: Path) -> None:
    write_month(tmp_path, "2025-02")
    gaps = tmp_path / "gaps.csv"
    fw.save_known_gaps([{"kind": "d2_12z", "delivery_day": "2025-02-10",
                         "run_utc": "2025-02-08T12:00", "gap_type": "nan",
                         "missing_variables": "x", "permanent": True, "cause": "",
                         "source": "test", "recorded_at": ""}], gaps)
    runs = wa.load_runs(tmp_path, "d2_12z", fw.load_known_gaps(gaps))
    wide = wa.shifted_delivery(runs, "wind_speed_100m", 0)
    days = set(wide.index.strftime("%Y-%m-%d"))
    assert "2025-02-10" not in days and len(days) == 27


def test_group_mean_and_cube_correlations() -> None:
    idx = pd.date_range("2025-03-01", periods=48, freq="h", tz=fw.TZ)
    rng = np.random.default_rng(0)
    wide = pd.DataFrame({loc: rng.uniform(1, 10, len(idx)) for loc in wa.WIND_4}, index=idx)
    target = (wide[wa.WIND_3] ** 3).mean(axis=1)
    rows = wa.correlations(wide, target, None, "speed_cubed", wa.WIND_4)
    by = {(r["location"], r["year"]): r for r in rows}
    assert np.isclose(by[("mean_wind_3", "all")]["corr"], 1.0)
    assert by[("mean_wind_4", "all")]["corr"] < 1.0
    assert by[("hatay", "all")]["hours"] == 48


def test_best_shift_reports_maximum() -> None:
    t = pd.DataFrame({"kind": "d2_12z", "target": "sun_uevm", "feature": "f",
                      "transform": "value", "location": "konya", "year": "all", "hours": 10,
                      "shift_k": list(wa.SHIFTS), "corr": [0.1, 0.9, 0.8, 0.5, 0.2]})
    b = wa.best_shift(t).iloc[0]
    assert b["best_shift_k"] == -1 and b["best_pilot_name"] == "next"
    assert np.isclose(b["gain_best_over_k0"], 0.1)


def test_best_shift_for_cloud_cover_is_most_negative() -> None:
    t = pd.DataFrame({"kind": "d2_12z", "target": "sun_uevm", "feature": "cloud_cover",
                      "transform": "value", "location": "konya", "year": "all", "hours": 10,
                      "shift_k": list(wa.SHIFTS), "corr": [-0.1, -0.5, -0.3, -0.2, -0.1]})
    b = wa.best_shift(t).iloc[0]
    assert b["best_shift_k"] == -1 and b["expected_sign"] == -1
    assert np.isclose(b["gain_best_over_k0"], 0.2)
