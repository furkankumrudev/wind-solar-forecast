"""Tests for src.evaluation.crossing_depth (synthetic quantiles)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data.fetch_epias import TZ
from src.evaluation import crossing_depth as cd
from src.models import baselines as bl

LEVELS = list(bl.QUANTILES)


def test_depth_of_adjacent_pairs_and_largest_inversion() -> None:
    idx = pd.date_range("2025-01-01", periods=3, freq="h", tz=TZ)
    q = np.tile(np.linspace(0.1, 0.9, len(LEVELS)), (3, 1))
    q[1, 3] = q[1, 2] - 0.05  # pair (0.15, 0.2) crosses by 0.05 + step
    q[2, 10] = 0.0  # below all lower levels: inversion against level 9
    raw = pd.DataFrame(q, index=idx, columns=LEVELS)
    scale = pd.Series(1000.0, index=idx)
    t = cd.depth_table(raw, scale).set_index(["lower_level", "upper_level"])
    step = q[0, 1] - q[0, 0]
    pair = t.loc[(LEVELS[2], LEVELS[3])]
    assert pair["crossing_hours"] == 1
    assert np.isclose(pair["max_depth_norm"], q[1, 2] - q[1, 3])
    assert np.isclose(pair["max_depth_mwh"], 1000 * (q[1, 2] - q[1, 3]))
    every = t.loc[("all", "all")]
    assert every["crossing_hours"] == 2
    assert np.isclose(every["max_depth_norm"], q[2, 9])  # largest q(i) - q(j), i < j
    assert np.isclose(cd.max_inversion(q)[0], 0.0) and step > 0


def test_sorting_never_raises_the_mean_pinball_loss() -> None:
    idx = pd.date_range("2025-01-01", periods=500, freq="h", tz=TZ)
    rng = np.random.default_rng(7)
    raw = pd.DataFrame(np.linspace(0, 1, len(LEVELS)) + rng.normal(0, 0.3, (500, len(LEVELS))),
                       index=idx, columns=LEVELS)
    y = pd.Series(rng.uniform(0, 1000, 500), index=idx)
    t = cd.sort_effect(y, raw, pd.Series(1000.0, index=idx)).set_index("level")
    assert t.loc["mean", "pinball_mwh_sorted"] <= t.loc["mean", "pinball_mwh_raw"]
    same = cd.sort_effect(y, raw.cummax(axis=1), pd.Series(1000.0, index=idx))
    assert np.allclose(same["pinball_mwh_sorted_minus_raw"], 0)
