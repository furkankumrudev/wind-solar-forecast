"""Tests for src.models.lightgbm_quantile and the quarterly blocks of src.models.calibration."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data.fetch_epias import TZ
from src.models import baselines as bl
from src.models import calibration as cm
from src.models import lightgbm_quantile as lq


def table(first: str = "2024-01-01", last: str = "2024-12-31 09:00") -> pd.DataFrame:
    idx = pd.date_range(first, last, freq="h", tz=TZ)
    rng = np.random.default_rng(5)
    t = pd.DataFrame({"x": rng.uniform(0, 1, len(idx)), "hour": idx.hour}, index=idx)
    t["target_norm"] = 0.6 * t["x"] + rng.normal(0, 0.05, len(idx))
    return t


def test_inner_split_takes_the_last_months_of_training() -> None:
    t = table()
    inner, val = lq.inner_split(t, 3)
    assert val.index.min() == pd.Timestamp("2024-10-01", tz=TZ)
    assert val.index.max() == t.index.max() and inner.index.max() < val.index.min()
    assert len(inner) + len(val) == len(t)
    solar = table(last="2024-10-31 17:00")
    _, val = lq.inner_split(solar, 2)
    assert val.index.min() == pd.Timestamp("2024-09-01", tz=TZ)


def test_tuning_reads_only_training_rows_and_fit_is_deterministic(monkeypatch) -> None:
    monkeypatch.setattr(lq, "GRID", {"learning_rate": (0.1,), "num_leaves": (7,),
                                     "min_data_in_leaf": (20,)})
    monkeypatch.setattr(lq, "MAX_TREES", 30)
    t = table()
    grid, params, trees = lq.tune(t, ["x", "hour"], 2)
    assert len(grid) == 1 and set(trees) == set(bl.QUANTILES)
    assert all(1 <= n <= 30 for n in trees.values())
    later = table("2025-01-01", "2025-01-31 23:00")
    a = lq.predict_raw(later, lq.fit_quantiles(t, ["x", "hour"], params, trees), ["x", "hour"])
    b = lq.predict_raw(later, lq.fit_quantiles(t, ["x", "hour"], params, trees), ["x", "hour"])
    pd.testing.assert_frame_equal(a, b)
    assert (np.diff(lq.sorted_quantiles(a).to_numpy(), axis=1) >= 0).all()


def test_quarterly_blocks_and_buffer() -> None:
    idx = pd.date_range("2021-02-02", "2024-10-31 23:00", freq="h", tz=TZ)
    blocks = cm.monthly_blocks(idx, 3)
    assert len(blocks) == 16
    assert all(s.month in (1, 4, 7, 10) and s.day == 1 for s, _ in blocks)
    start, end, mask = next(f for f in cm.block_folds(idx, months=3)
                            if f[0] == pd.Timestamp("2022-04-01", tz=TZ))
    out = idx[~mask]
    assert out.min() == start - pd.Timedelta(days=7)
    assert out.max() == end + pd.Timedelta(days=7) - pd.Timedelta(hours=1)
