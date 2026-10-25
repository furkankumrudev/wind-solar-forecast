"""Simple baselines for day D issued at D-1 10:00 (docs/FORECAST_SETUP.md). No model training.

Point baselines (hourly series with a tz-aware Europe/Istanbul index):
    last_value   value at D-1 09:00, the same for all 24 hours of D
    same_hour    value at the same hour `days_back` days earlier (2 or 7; 1 is not allowed)
    climatology  mean by calendar month and hour of a training period
Probabilistic baseline: point forecast plus empirical quantiles of its training errors.

Every point baseline reads only hour labels <= D-1 09:00 (src/features/info_set.py).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.features.info_set import LeakageError, last_observed, origin

QUANTILES = tuple(round(0.05 * i, 2) for i in range(1, 20))  # 0.05 to 0.95 (D-34)
INTERVALS = {80: (0.1, 0.9), 90: (0.05, 0.95)}  # reported central intervals (D-34)


def delivery_hours(days: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """All 24 hours of each delivery day."""
    return pd.DatetimeIndex([d + pd.Timedelta(hours=h) for d in days.normalize().unique()
                             for h in range(24)], tz=days.tz)


def last_value(s: pd.Series, days: pd.DatetimeIndex) -> pd.Series:
    """Value at D-1 09:00 for every hour of D (NaN if that hour is missing)."""
    hours = delivery_hours(days)
    src = pd.DatetimeIndex([last_observed(h) for h in hours.normalize()])
    return pd.Series(s.reindex(src).to_numpy(), index=hours, name="last_value")


def same_hour(s: pd.Series, days: pd.DatetimeIndex, days_back: int) -> pd.Series:
    """Value at the same hour `days_back` days earlier. days_back = 1 would read hours 10 to 23
    of D-1, which are not known at the origin, so it is refused."""
    if days_back < 2:
        raise LeakageError("same hour of D-1 is not known at D-1 10:00 for hours 10 to 23")
    hours = delivery_hours(days)
    src = hours - pd.Timedelta(days=days_back)
    return pd.Series(s.reindex(src).to_numpy(), index=hours, name=f"same_hour_d{days_back}")


def fit_climatology(s: pd.Series, train_end: pd.Timestamp) -> pd.DataFrame:
    """Mean by calendar month (rows) and hour (columns) of the hours before `train_end`."""
    t = s[s.index < train_end].dropna()
    return t.groupby([t.index.month, t.index.hour]).mean().unstack()


def climatology(table: pd.DataFrame, days: pd.DatetimeIndex, train_end: pd.Timestamp,
                in_sample: bool = False) -> pd.Series:
    """Climatology forecast; refuses delivery days whose origin lies before `train_end`.
    `in_sample=True` skips the check and is only for the errors on the training days."""
    hours = delivery_hours(days)
    if not in_sample and len(hours) and train_end > origin(hours.min()):
        raise LeakageError("training period ends after the forecast origin")
    values = [table.at[h.month, h.hour]
              if h.month in table.index and h.hour in table.columns else np.nan for h in hours]
    return pd.Series(values, index=hours, name="climatology")


def error_quantiles(forecast: pd.Series, actual: pd.Series, train_end: pd.Timestamp,
                    levels: tuple[float, ...] = QUANTILES, by_hour: bool = True
                    ) -> pd.DataFrame:
    """Empirical quantiles of actual - forecast on delivery hours before `train_end`
    (by hour of day if `by_hour`, else one row 'all')."""
    e = (actual.reindex(forecast.index) - forecast)
    e = e[e.index < train_end].dropna()
    if by_hour:
        return e.groupby(e.index.hour).quantile(list(levels)).unstack()
    return e.quantile(list(levels)).to_frame("all").T


def quantile_forecast(point: pd.Series, eq: pd.DataFrame) -> pd.DataFrame:
    """Point forecast plus error quantiles; one column per level. Rows are sorted per hour so
    the quantiles do not cross."""
    rows = eq.reindex(point.index.hour) if "all" not in eq.index else eq.loc[["all"] * len(point)]
    out = pd.DataFrame(np.sort(rows.to_numpy(), axis=1) + point.to_numpy()[:, None],
                       index=point.index, columns=eq.columns)
    return out
