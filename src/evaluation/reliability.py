"""Reliability of quantile forecasts and crossing of quantile levels (D-44). No network.

Reliability: for each quantile level tau, the share of hours whose actual value lies below the
forecast quantile, compared with tau. Mean absolute deviation = mean over the levels of
|observed share - tau|. Crossing: a row crosses when a higher level has a lower value than the
level below it, before the quantiles are sorted. With sorted levels every crossing shows up in
at least one adjacent pair, so adjacent pairs are enough to locate it.
"""

from __future__ import annotations

from itertools import pairwise

import numpy as np
import pandas as pd


def reliability(y: pd.Series, q: pd.DataFrame) -> pd.DataFrame:
    """One row per level: observed share of y < q, its deviation from the level, and the share
    of ties y == q (counted as not below)."""
    y_arr = y.reindex(q.index).to_numpy()[:, None]
    q_arr = q.to_numpy()
    levels = np.asarray(q.columns, dtype=float)
    below = (y_arr < q_arr).mean(axis=0)
    ties = (y_arr == q_arr).mean(axis=0)
    return pd.DataFrame({"level": levels, "observed_share_below": below,
                         "deviation": below - levels, "ties_share": ties})


def mean_abs_deviation(rel: pd.DataFrame) -> float:
    return float(rel["deviation"].abs().mean())


def crossing_pairs(raw: pd.DataFrame) -> pd.DataFrame:
    """Boolean table: column (lower, upper) is True where q(upper) < q(lower)."""
    levels = list(raw.columns)
    cross = np.diff(raw.to_numpy(), axis=1) < 0
    cols = pd.MultiIndex.from_tuples(list(pairwise(levels)),
                                     names=["lower_level", "upper_level"])
    return pd.DataFrame(cross, index=raw.index, columns=cols)


def crossing_share(raw: pd.DataFrame) -> float:
    """Share of rows with at least one crossing."""
    return float(crossing_pairs(raw).any(axis=1).mean())


def crossing_by_hour(raw: pd.DataFrame) -> pd.DataFrame:
    """Per delivery hour: number of rows and share of rows with at least one crossing."""
    any_cross = crossing_pairs(raw).any(axis=1)
    g = any_cross.groupby(raw.index.hour)
    return pd.DataFrame({"rows": g.size(), "crossing_share": g.mean()}).rename_axis("hour")


def crossing_by_level(raw: pd.DataFrame) -> pd.DataFrame:
    """Per adjacent pair of levels: share of rows where that pair crosses."""
    return (crossing_pairs(raw).mean().rename("crossing_share").reset_index())


def crossing_hour_level(raw: pd.DataFrame) -> pd.DataFrame:
    """Share of rows where an adjacent pair crosses, by delivery hour (long format)."""
    pairs = crossing_pairs(raw)
    t = pairs.groupby(raw.index.hour).mean()
    t.index.name = "hour"
    return t.stack(["lower_level", "upper_level"]).rename(
        "crossing_share").reset_index()
