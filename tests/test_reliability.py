"""Tests for src.evaluation.reliability (small hand-made tables)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data.fetch_epias import TZ
from src.evaluation import reliability as rel

IDX = pd.date_range("2025-01-01", periods=4, freq="h", tz=TZ)


def test_reliability_counts_share_below_each_level() -> None:
    y = pd.Series([1.0, 2.0, 3.0, 4.0], index=IDX)
    q = pd.DataFrame({0.25: [1.5] * 4, 0.5: [2.5] * 4, 0.75: [4.0] * 4}, index=IDX)
    r = rel.reliability(y, q)
    assert np.allclose(r["observed_share_below"], [0.25, 0.5, 0.75])
    assert np.allclose(r["deviation"], 0)
    assert np.allclose(r["ties_share"], [0, 0, 0.25])  # y == q is not counted as below
    assert rel.mean_abs_deviation(r) == 0


def test_reliability_on_a_large_calibrated_sample_is_close_to_nominal() -> None:
    rng = np.random.default_rng(0)
    n = 20000
    idx = pd.date_range("2025-01-01", periods=n, freq="h", tz=TZ)
    y = pd.Series(rng.uniform(0, 1, n), index=idx)
    levels = [0.1, 0.5, 0.9]
    q = pd.DataFrame({lv: np.full(n, lv) for lv in levels}, index=idx)
    assert rel.mean_abs_deviation(rel.reliability(y, q)) < 0.01


def test_crossing_located_by_adjacent_pair_and_hour() -> None:
    raw = pd.DataFrame({0.1: [0.0, 0.0, 0.5, 0.0], 0.5: [1.0, 1.0, 0.4, 1.0],
                        0.9: [2.0, 0.5, 0.6, 2.0]}, index=IDX)
    assert rel.crossing_share(raw) == 0.5
    by_level = rel.crossing_by_level(raw).set_index(["lower_level", "upper_level"])
    assert by_level.loc[(0.1, 0.5), "crossing_share"] == 0.25
    assert by_level.loc[(0.5, 0.9), "crossing_share"] == 0.25
    by_hour = rel.crossing_by_hour(raw)
    assert list(by_hour["crossing_share"]) == [0, 1, 1, 0]
    hl = rel.crossing_hour_level(raw)
    assert len(hl) == 4 * 2
    assert hl["crossing_share"].sum() == 2
