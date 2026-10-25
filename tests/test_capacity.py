"""Tests for src.features.capacity: the normalizer uses only data known at the origin."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data.fetch_epias import TZ
from src.features import capacity as cap

IDX = pd.date_range("2020-01-01", "2022-06-30 23:00", freq="h", tz=TZ)
S = pd.Series(np.random.default_rng(1).uniform(0, 100, len(IDX)), index=IDX)
DAYS = pd.date_range("2021-03-01", "2021-03-10", freq="D", tz=TZ)


def test_cutoffs() -> None:
    day = pd.DatetimeIndex([pd.Timestamp("2025-01-15", tz=TZ)])
    assert cap.rt_cutoff(day)[0] == pd.Timestamp("2025-01-14 10:00", tz=TZ)
    assert cap.uevm_cutoff(day)[0] == pd.Timestamp("2024-12-01", tz=TZ)
    first = pd.DatetimeIndex([pd.Timestamp("2025-01-01", tz=TZ)])  # origin 2024-12-31
    assert cap.uevm_cutoff(first)[0] == pd.Timestamp("2024-11-01", tz=TZ)


def test_capacity_ignores_data_after_cutoff() -> None:
    for cutoff in (cap.rt_cutoff, cap.uevm_cutoff):
        before = cap.capacity(S, DAYS, cutoff(DAYS))
        poisoned = S.copy()
        poisoned[poisoned.index >= cutoff(DAYS[:1])[0]] = 1e9
        after = cap.capacity(poisoned, DAYS[:1], cutoff(DAYS[:1]))
        assert np.isclose(before.iloc[0], after.iloc[0])
        assert before.notna().all()


def test_capacity_value_and_partial_window() -> None:
    c = cap.capacity(S, DAYS[:1], cap.rt_cutoff(DAYS[:1])).iloc[0]
    o = cap.rt_cutoff(DAYS[:1])[0]
    window = S[(S.index >= o - pd.Timedelta("365D")) & (S.index < o)]
    assert np.isclose(c, window.quantile(0.99))
    early = pd.DatetimeIndex([pd.Timestamp("2020-06-01", tz=TZ)])
    assert cap.capacity(S, early, cap.rt_cutoff(early)).isna().all()
