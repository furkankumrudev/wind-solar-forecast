"""Quantile-level conformal calibration (D-41, D-42). No network.

For each of the 19 levels alpha (D-34) and each delivery hour, the forecast is shifted by the
alpha quantile of the residuals y - q_alpha in a rolling window of past days, on the normalized
scale (D-36), and the shifted quantiles are sorted. The window holds only residuals known at
the forecast origin of the target day (D-42):
    wind:  whole days up to D-2;
    solar: days up to the last day of month M-2 when the origin lies in month M (uevm, D-33).
Residuals are out of sample (D-41): delivery hours before the end of training come from
blocked cross-prediction (monthly blocks, or quarters where a model family is slow; each block
is forecast by a model trained without the block and a buffer of 7 days on each side), later
hours from the fixed model. Warm-up variant:
only residuals of days from `first_day` on, and no shift until the whole window lies after it.
The quantile of the residuals is the empirical quantile with linear interpolation (numpy
default), without a finite-sample correction.
"""

from __future__ import annotations

from collections.abc import Iterator

import numpy as np
import pandas as pd

from src.features import capacity as cap
from src.models import baselines as bl

BUFFER_DAYS = 7


# ---------------------------------------------------------------- blocked cross-prediction


def monthly_blocks(index: pd.DatetimeIndex, months: int = 1
                   ) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """[start, end) of every calendar block of `months` months (1: months, 3: quarters) that
    holds a timestamp of `index`."""
    days = index.normalize()
    first = days - pd.to_timedelta(days.day - 1, unit="D")
    shift = pd.to_numeric((first.month - 1) % months)
    starts = pd.DatetimeIndex([f - pd.DateOffset(months=int(k)) for f, k in zip(
        first, shift, strict=True)]).unique().sort_values()
    return [(s, s + pd.DateOffset(months=months)) for s in starts]


def block_training_mask(index: pd.DatetimeIndex, start: pd.Timestamp, end: pd.Timestamp,
                        buffer_days: int = BUFFER_DAYS) -> np.ndarray:
    """True for the rows that may train the model of block [start, end): outside the block
    and outside the buffer of `buffer_days` days on each side."""
    lo = start - pd.Timedelta(days=buffer_days)
    hi = end + pd.Timedelta(days=buffer_days)
    return ~((index >= lo) & (index < hi))


def block_folds(train_index: pd.DatetimeIndex, buffer_days: int = BUFFER_DAYS, months: int = 1
                ) -> Iterator[tuple[pd.Timestamp, pd.Timestamp, np.ndarray]]:
    for start, end in monthly_blocks(train_index, months):
        yield start, end, block_training_mask(train_index, start, end, buffer_days)


# ---------------------------------------------------------------- windows


def window_end(days: pd.DatetimeIndex, case: str) -> pd.DatetimeIndex:
    """Last delivery day whose actual values may enter the window of delivery day D."""
    days = days.normalize()
    if case == "wind":
        return days - pd.Timedelta(days=2)
    if case == "solar":
        return cap.uevm_cutoff(days).normalize() - pd.Timedelta(days=1)
    raise ValueError(f"unknown case {case}")


def day_numbers(index: pd.DatetimeIndex) -> np.ndarray:
    """Calendar day of each timestamp as an integer (local date)."""
    return index.tz_localize(None).normalize().to_numpy().astype("datetime64[D]").astype(np.int64)


def require_finite(frame: pd.DataFrame | pd.Series, name: str) -> None:
    """Raise ValueError if `frame` holds a NaN or infinite value (never dropped silently)."""
    arr = np.asarray(frame, dtype=float)
    bad = ~np.isfinite(arr)
    if bad.any():
        rows = int(bad.any(axis=1).sum()) if bad.ndim == 2 else int(bad.sum())
        raise ValueError(f"{name}: {int(bad.sum())} non-finite values in {rows} rows")


def column_quantiles(arr: np.ndarray, levels: np.ndarray) -> np.ndarray:
    """Quantile `levels[j]` of column j (linear interpolation, as numpy's default)."""
    n = arr.shape[0]
    s = np.sort(arr, axis=0)
    pos = levels * (n - 1)
    lo = np.floor(pos).astype(int)
    hi = np.minimum(lo + 1, n - 1)
    j = np.arange(arr.shape[1])
    return s[lo, j] + (pos - lo) * (s[hi, j] - s[lo, j])


def shifts(res: pd.DataFrame, days: pd.DatetimeIndex, ends: pd.DatetimeIndex, window: int,
           pool: int = 0, first_day: pd.Timestamp | None = None
           ) -> tuple[pd.DataFrame, pd.Series]:
    """Shift per level for every delivery hour of `days` and the number of residuals used.

    res: residuals y - q on the normalized scale (rows: delivery hours, columns: levels).
    ends: last usable day of the window for each day of `days` (window_end).
    pool: residuals of hours h - pool to h + pool are pooled for hour h (no wrap at midnight).
    first_day: warm-up variant; residuals before it are dropped and no shift is made while
        the window starts before it.
    Hours without any residual in the window get NaN (no shift)."""
    if first_day is not None:
        res = res[res.index >= first_day]
    end_num = day_numbers(ends.normalize()) if len(ends) else np.array([], dtype=np.int64)
    start_num = end_num - (window - 1)
    skip = None
    if first_day is not None:
        skip = start_num < day_numbers(pd.DatetimeIndex([first_day]))[0]
    return shifts_intervals(res, days, [(start_num, end_num)], pool, skip)


def seasonal_interval(days: pd.DatetimeIndex, ends: pd.DatetimeIndex, half_width: int = 45
                      ) -> tuple[np.ndarray, np.ndarray]:
    """Day numbers [start, end] of the same season one year earlier: the day one calendar year
    before D, plus or minus `half_width` days, cut at the last usable day `ends`."""
    days = days.normalize()
    centre = day_numbers(pd.DatetimeIndex([d - pd.DateOffset(years=1) for d in days]))
    end = np.minimum(centre + half_width, day_numbers(ends.normalize()))
    return centre - half_width, end


def shifts_intervals(res: pd.DataFrame, days: pd.DatetimeIndex,
                     intervals: list[tuple[np.ndarray, np.ndarray]], pool: int = 0,
                     skip: np.ndarray | None = None) -> tuple[pd.DataFrame, pd.Series]:
    """Shift per level for every delivery hour of `days` from the residuals of the days in the
    union of `intervals` (per interval: arrays of first and last day number, inclusive, one
    value per day of `days`; a day in two intervals counts once). Days with `skip` True get no
    shift. Same outputs as `shifts`. A non-finite residual raises ValueError."""
    days = days.normalize()
    if days.has_duplicates or any(len(a) != len(days) or len(b) != len(days)
                                  for a, b in intervals):
        raise ValueError("days must be unique and aligned with the intervals")
    levels = np.asarray(res.columns, dtype=float)
    require_finite(res, "calibration residuals")
    res_day, res_hour, res_arr = day_numbers(res.index), res.index.hour.to_numpy(), res.to_numpy()
    hours = bl.delivery_hours(days)
    out = np.full((len(hours), len(levels)), np.nan)
    counts = np.zeros(len(hours), dtype=int)
    for h in range(24):
        keep = np.abs(res_hour - h) <= pool
        order = np.argsort(res_day[keep], kind="stable")
        d, arr = res_day[keep][order], res_arr[keep][order]
        for i in range(len(days)):
            if skip is not None and skip[i]:
                continue
            parts = []
            for start, end in intervals:
                lo = np.searchsorted(d, start[i], side="left")
                hi = np.searchsorted(d, end[i], side="right")
                if hi > lo:
                    parts.append(np.arange(lo, hi))
            row = i * 24 + h
            if not parts:
                continue
            idx = parts[0] if len(parts) == 1 else np.unique(np.concatenate(parts))
            counts[row] = len(idx)
            out[row] = column_quantiles(arr[idx], levels)
    return (pd.DataFrame(out, index=hours, columns=res.columns),
            pd.Series(counts, index=hours, name="residuals"))


def calibrate(q_norm: pd.DataFrame, shift: pd.DataFrame) -> pd.DataFrame:
    """Shifted and sorted quantiles; hours without a shift (no residual in the window, NaN in
    `shift`) keep the uncalibrated values. A non-finite forecast raises ValueError."""
    require_finite(q_norm, "forecasts to calibrate")
    s = shift.reindex(q_norm.index).fillna(0.0)
    return pd.DataFrame(np.sort(q_norm.to_numpy() + s.to_numpy(), axis=1), index=q_norm.index,
                        columns=q_norm.columns)
