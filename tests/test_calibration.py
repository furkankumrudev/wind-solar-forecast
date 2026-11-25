"""Tests for src.models.calibration and src.models.run_calibration (synthetic data)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data.fetch_epias import TZ
from src.models import baselines as bl
from src.models import calibration as cm
from src.models import run_calibration as rc
from src.models import run_linear_quantile as rl

LEVELS = list(bl.QUANTILES)


def residuals(first: str = "2024-06-01", last: str = "2025-06-30 23:00") -> pd.DataFrame:
    idx = pd.date_range(first, last, freq="h", tz=TZ)
    rng = np.random.default_rng(1)
    return pd.DataFrame(rng.normal(0, 0.1, (len(idx), len(LEVELS))), index=idx, columns=LEVELS)


def test_window_end_wind_is_d_minus_2_and_solar_follows_m_minus_2() -> None:
    days = pd.DatetimeIndex(pd.to_datetime(["2025-03-01", "2025-03-02", "2025-03-15"]).tz_localize(TZ))
    wind = cm.window_end(days, "wind")
    assert list(wind.strftime("%Y-%m-%d")) == ["2025-02-27", "2025-02-28", "2025-03-13"]
    solar = cm.window_end(days, "solar")
    # origin of 2025-03-01 is 2025-02-28 (month M = 2): uevm known up to 2024-12-31
    assert list(solar.strftime("%Y-%m-%d")) == ["2024-12-31", "2025-01-31", "2025-01-31"]


def test_window_never_reads_residuals_after_its_end() -> None:
    res = residuals()
    days = pd.date_range("2025-03-01", "2025-04-30", freq="D", tz=TZ)
    for case in ("wind", "solar"):
        ends = cm.window_end(days, case)
        before, n = cm.shifts(res, days, ends, 30, pool=1)
        for i, end in enumerate(ends):  # poison everything after the end of this day's window
            poisoned = res.copy()
            poisoned[poisoned.index >= end + pd.Timedelta(days=1)] = 1e9
            after, _ = cm.shifts(poisoned, days[i:i + 1], ends[i:i + 1], 30, pool=1)
            pd.testing.assert_frame_equal(before.iloc[i * 24:(i + 1) * 24], after)
        assert n.max() <= 30 * 3 and n.min() >= 30 * 2  # pooled hours; no wrap at midnight


def test_window_counts_and_warm_up() -> None:
    res = residuals()
    days = pd.date_range("2025-01-01", "2025-03-31", freq="D", tz=TZ)
    ends = cm.window_end(days, "wind")
    _, n = cm.shifts(res, days, ends, 60)
    assert (n == 60).all()
    first = pd.Timestamp("2025-01-01", tz=TZ)
    sh, n = cm.shifts(res, days, ends, 60, first_day=first)
    full = days >= first + pd.Timedelta(days=61)  # window [D-61, D-2] inside 2025
    per_day = n.groupby(n.index.normalize()).min().to_numpy()
    assert (per_day[full] == 60).all() and (per_day[~full] == 0).all()
    assert sh.loc[n.index[n == 0]].isna().all().all()


def test_column_quantiles_match_numpy() -> None:
    arr = np.random.default_rng(2).normal(size=(37, len(LEVELS)))
    expect = [np.quantile(arr[:, j], lv) for j, lv in enumerate(LEVELS)]
    assert np.allclose(cm.column_quantiles(arr, np.asarray(LEVELS)), expect)


def test_calibrated_quantiles_are_sorted_and_shift_moves_each_level() -> None:
    idx = pd.date_range("2025-03-01", periods=48, freq="h", tz=TZ)
    q = pd.DataFrame(np.tile(np.linspace(0.1, 0.9, len(LEVELS)), (48, 1)), index=idx,
                     columns=LEVELS)
    shift = pd.DataFrame(np.random.default_rng(3).normal(0, 0.3, q.shape), index=idx,
                         columns=LEVELS)
    out = cm.calibrate(q, shift)
    assert (np.diff(out.to_numpy(), axis=1) >= 0).all()
    pd.testing.assert_frame_equal(cm.calibrate(q, shift * np.nan), q)


def test_block_mask_excludes_block_and_buffer() -> None:
    idx = pd.date_range("2024-01-01", "2024-06-30 23:00", freq="h", tz=TZ)
    blocks = list(cm.block_folds(idx))
    assert [s.strftime("%Y-%m") for s, _, _ in blocks] == [f"2024-0{m}" for m in range(1, 7)]
    _, _, mask = blocks[2]  # March
    out = idx[~mask]
    assert out.min() == pd.Timestamp("2024-02-23", tz=TZ)
    assert out.max() == pd.Timestamp("2024-04-07 23:00", tz=TZ)
    assert mask.sum() + len(out) == len(idx)


def synthetic_table() -> pd.DataFrame:
    idx = pd.date_range("2024-01-01", "2024-06-30 23:00", freq="h", tz=TZ)
    rng = np.random.default_rng(4)
    cols = rl.columns("wind", "B")
    t = pd.DataFrame({c: rng.uniform(0, 1, len(idx)) for c in cols}, index=idx)
    t["hour"] = idx.hour
    t["target_norm"] = 0.5 * t["lag_obs_h0"] + rng.uniform(-0.1, 0.1, len(idx))
    t["evaluate"] = True
    t["weather_missing"] = True
    return t


def test_cross_prediction_ignores_block_and_buffer_targets() -> None:
    t = synthetic_table()
    end = pd.Timestamp("2024-06-01", tz=TZ)
    q, info = rc.out_of_sample(t, "wind", "A", end)
    march = (q.index >= pd.Timestamp("2024-03-01", tz=TZ)) & (q.index < pd.Timestamp(
        "2024-04-01", tz=TZ))
    poisoned = t.copy()
    hide = (t.index >= pd.Timestamp("2024-02-23", tz=TZ)) & (t.index < pd.Timestamp(
        "2024-04-08", tz=TZ))
    poisoned.loc[hide, "target_norm"] = 1e9
    q2, _ = rc.out_of_sample(poisoned, "wind", "A", end)
    pd.testing.assert_frame_equal(q[march], q2[march])
    assert not q[~march].equals(q2[~march])  # other blocks did train on March
    assert (np.diff(q.to_numpy(), axis=1) >= 0).all()
    assert list(info["block"]) == ["fixed"] + [f"2024-0{m}" for m in range(1, 6)]
    assert q.index.equals(t.index)  # every row forecast once: blocks before `end`, fixed after


def test_single_interval_equals_rolling_window_and_union_counts_days_once() -> None:
    res = residuals("2023-06-01")
    days = pd.date_range("2025-03-01", "2025-03-20", freq="D", tz=TZ)
    ends = cm.window_end(days, "solar")
    end = cm.day_numbers(ends)
    a, na = cm.shifts(res, days, ends, 60, pool=1)
    b, nb = cm.shifts_intervals(res, days, [(end - 59, end)], pool=1)
    pd.testing.assert_frame_equal(a, b)
    pd.testing.assert_series_equal(na, nb)
    c, nc = cm.shifts_intervals(res, days, [(end - 59, end), (end - 29, end)], pool=1)
    pd.testing.assert_frame_equal(a, c)  # overlapping intervals: every residual once
    pd.testing.assert_series_equal(na, nc)


def test_seasonal_interval_is_previous_year_and_never_after_window_end() -> None:
    days = pd.DatetimeIndex(pd.to_datetime(["2025-03-01", "2025-07-15"]).tz_localize(TZ))
    ends = cm.window_end(days, "solar")
    start, end = cm.seasonal_interval(days, ends, 45)
    as_day = (lambda n: str(np.datetime64(int(n), "D")))
    assert [as_day(s) for s in start] == ["2024-01-16", "2024-05-31"]
    assert [as_day(e) for e in end] == ["2024-04-15", "2024-08-29"]
    late = cm.window_end(days, "wind") - pd.Timedelta(days=330)  # an end inside the season
    _, cut = cm.seasonal_interval(days, late, 45)
    assert (cut == cm.day_numbers(late)).all()
    res = residuals("2023-06-01")
    sh, n = cm.shifts_intervals(res, days, [(start, end)], pool=0)
    poisoned = res.copy()
    poisoned[poisoned.index >= pd.Timestamp("2024-08-30", tz=TZ)] = 1e9
    sh2, _ = cm.shifts_intervals(poisoned, days, [(start, end)], pool=0)
    pd.testing.assert_frame_equal(sh, sh2)
    assert (n == 91).all()
