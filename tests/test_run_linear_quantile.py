"""Tests for src.models.run_linear_quantile (synthetic feature table)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.data.fetch_epias import TZ
from src.models import baselines as bl
from src.models import run_linear_quantile as rl


def synthetic_table() -> pd.DataFrame:
    idx = pd.date_range("2024-01-01", "2025-01-31 23:00", freq="h", tz=TZ)
    rng = np.random.default_rng(4)
    cols = rl.columns("wind", "B")
    t = pd.DataFrame({c: rng.uniform(0, 1, len(idx)) for c in cols}, index=idx)
    t["hour"] = idx.hour
    t["target_norm"] = 0.5 * t["lag_obs_h0"] + rng.uniform(-0.1, 0.1, len(idx))
    t["evaluate"] = True
    t["weather_missing"] = True
    return t


def test_design_standardizes_with_training_stats_and_adds_hour_dummies() -> None:
    t = synthetic_table()
    stats = rl.fit_stats(t, rl.columns("wind", "A"))
    X, names = rl.design(t, stats)
    assert names[0] == "intercept" and "hour_0" not in names and "hour_23" in names
    assert np.allclose(X[:, 1:len(stats["num"]) + 1].mean(axis=0), 0, atol=1e-9)


def test_fit_predict_sorted_quantiles_and_no_training_after_end() -> None:
    t = synthetic_table()
    end = pd.Timestamp("2025-01-01", tz=TZ)
    val = t.index[t.index >= end]
    res = rl.fit_predict(t, "wind", "A", end, val)
    q = res["q_norm"]
    assert list(q.columns) == list(bl.QUANTILES)
    assert (np.diff(q.to_numpy(), axis=1) >= 0).all()
    poisoned = t.copy()
    poisoned.loc[poisoned.index >= end, "target_norm"] = 1e9
    pd.testing.assert_frame_equal(q, rl.fit_predict(poisoned, "wind", "A", end, val)["q_norm"])
    with pytest.raises(ValueError):  # every row is marked weather_missing
        rl.fit_predict(t, "wind", "B", end, val)
