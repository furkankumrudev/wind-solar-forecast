"""Tests for src.models.baselines (synthetic series): no baseline reads data after D-1 09:00."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.data.fetch_epias import TZ
from src.features.info_set import LeakageError, last_observed, origin
from src.models import baselines as bl

IDX = pd.date_range("2025-01-01", "2025-03-31 23:00", freq="h", tz=TZ)
S = pd.Series(np.random.default_rng(0).uniform(0, 100, len(IDX)), index=IDX)
DAY = pd.DatetimeIndex([pd.Timestamp("2025-02-20", tz=TZ)])


def point_forecasts(s: pd.Series, days: pd.DatetimeIndex) -> dict[str, pd.Series]:
    train_end = origin(days[0])  # latest allowed end of the training period
    return {"last_value": bl.last_value(s, days), "d2": bl.same_hour(s, days, 2),
            "d7": bl.same_hour(s, days, 7),
            "climatology": bl.climatology(bl.fit_climatology(s, train_end), days, train_end)}


def test_baselines_ignore_data_after_origin() -> None:
    before = point_forecasts(S, DAY)
    poisoned = S.copy()
    poisoned[poisoned.index > last_observed(DAY[0])] = 1e9
    after = point_forecasts(poisoned, DAY)
    for name in before:
        pd.testing.assert_series_equal(before[name], after[name])
        assert (after[name] < 1e9).all()


def test_baseline_values() -> None:
    f = point_forecasts(S, DAY)
    assert len(f["last_value"]) == 24
    assert (f["last_value"] == S[pd.Timestamp("2025-02-19 09:00", tz=TZ)]).all()
    h = pd.Timestamp("2025-02-20 15:00", tz=TZ)
    assert f["d2"][h] == S[pd.Timestamp("2025-02-18 15:00", tz=TZ)]
    assert f["d7"][h] == S[pd.Timestamp("2025-02-13 15:00", tz=TZ)]
    feb = S[(S.index.month == 2) & (S.index < pd.Timestamp("2025-02-19 10:00", tz=TZ))]
    assert np.isclose(f["climatology"][h], feb[feb.index.hour == 15].mean())
    assert f["climatology"].notna().all()


def test_same_hour_of_previous_day_is_refused() -> None:
    with pytest.raises(LeakageError):
        bl.same_hour(S, DAY, 1)


def test_climatology_refuses_training_after_origin() -> None:
    train_end = pd.Timestamp("2025-02-20", tz=TZ)  # after the origin 2025-02-19 10:00
    with pytest.raises(LeakageError):
        bl.climatology(bl.fit_climatology(S, train_end), DAY, train_end)
    ok_end = pd.Timestamp("2025-02-19 10:00", tz=TZ)
    bl.climatology(bl.fit_climatology(S, ok_end), DAY, ok_end)


def test_quantile_baseline_uses_training_errors_only_and_does_not_cross() -> None:
    train_end = pd.Timestamp("2025-02-01", tz=TZ)
    days = pd.date_range("2025-01-10", "2025-03-31", freq="D", tz=TZ)
    point = bl.same_hour(S, days, 7)
    eq = bl.error_quantiles(point, S, train_end)
    poisoned = S.copy()
    poisoned[poisoned.index >= train_end] = 1e9
    pd.testing.assert_frame_equal(eq, bl.error_quantiles(point, poisoned, train_end))
    q = bl.quantile_forecast(bl.same_hour(S, DAY, 7), eq)
    assert q.shape == (24, len(bl.QUANTILES))
    assert (np.diff(q.to_numpy(), axis=1) >= 0).all()
    pooled = bl.error_quantiles(point, S, train_end, by_hour=False)
    assert bl.quantile_forecast(bl.same_hour(S, DAY, 7), pooled).shape == (24, len(bl.QUANTILES))
