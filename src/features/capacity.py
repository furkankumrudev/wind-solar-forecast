"""Visible capacity at the forecast origin (D-31, D-33). No model, no network.

Normalizer (D-31): 99th percentile of the last 365 days of a series, computed once per delivery
day D from data known at the origin of D:
    rt-gen series (wind_rt, sun_rt): hours before D-1 10:00 (hour labels up to D-1 09:00);
    uevm (sun_uevm): hours before the first day of the month before the origin's month, so
        only months up to M-2 are used when the origin lies in month M. Reason: uevm appears
        in monthly blocks with a delay of several weeks (DATA_NOTES 18.1).
Days whose 365-day window starts before the first value of the series get NaN (no partial
windows).
"""

from __future__ import annotations

import pandas as pd

from src.features.info_set import origin

WINDOW = "365D"
QUANTILE = 0.99


def rt_cutoff(days: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Data strictly before this time are known at the origin (rt-gen series)."""
    return pd.DatetimeIndex([origin(d) for d in days])


def uevm_cutoff(days: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """First hour of the month before the origin's month (uevm known up to month M-2)."""
    o = rt_cutoff(days)
    first = o.normalize() - pd.to_timedelta(o.day - 1, unit="D")
    return pd.DatetimeIndex([f - pd.DateOffset(months=1) for f in first])


def capacity(s: pd.Series, days: pd.DatetimeIndex, cutoffs: pd.DatetimeIndex,
             window: str = WINDOW, q: float = QUANTILE) -> pd.Series:
    """Quantile `q` of `s` over [cutoff - window, cutoff) for each delivery day."""
    roll = s.rolling(window, closed="left").quantile(q)
    values = roll.reindex(cutoffs).to_numpy()
    full = (cutoffs - pd.Timedelta(window)) >= s.first_valid_index()
    return pd.Series(values, index=days.normalize(), name="capacity").where(full)


def per_hour(by_day: pd.Series, hours: pd.DatetimeIndex) -> pd.Series:
    """Daily values repeated on the hours of each day."""
    return pd.Series(by_day.reindex(hours.normalize()).to_numpy(), index=hours)
