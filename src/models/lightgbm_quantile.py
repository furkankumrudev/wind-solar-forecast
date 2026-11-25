"""LightGBM quantile models: one model per level (objective 'quantile'), tuned without the
validation year (D-47). No network.

Features are those of the linear model of the same track (src/models/run_linear_quantile.py),
on the normalized scale (D-36); the delivery hour enters as a numeric feature (trees need no
dummies or standardization). Tuning: the last months of the training period are an inner
validation period (track A: 3 months, track B: 2 months, counted back from the last training
row, so for solar from the uevm cutoff, D-33). For every setting of a small grid and every
level, the number of trees is set by early stopping on the inner validation period; the
setting with the lowest mean pinball loss over the 19 levels (sorted quantiles) is chosen. The
final models are refit on the whole training period with the chosen setting and the number of
trees found for each level. Training is deterministic (fixed seed and threads).
"""

from __future__ import annotations

import itertools
import time

import lightgbm as lgb
import numpy as np
import pandas as pd

from src.models import baselines as bl
from src.models import run_baselines as rb

BASE_PARAMS = {"objective": "quantile", "metric": "quantile", "verbose": -1, "seed": 1,
               "num_threads": 8, "deterministic": True, "force_row_wise": True}
GRID = {"learning_rate": (0.05, 0.1), "num_leaves": (15, 63), "min_data_in_leaf": (20, 200)}
MAX_TREES = 2000
EARLY_STOPPING = 50
INNER_MONTHS = {"A": 3, "B": 2}


def grid() -> list[dict[str, float]]:
    keys = list(GRID)
    return [dict(zip(keys, v, strict=True)) for v in itertools.product(*GRID.values())]


def inner_split(train: pd.DataFrame, months: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Inner training rows and the last `months` calendar months of `train`."""
    last = train.index.max().normalize()
    start = last - pd.to_timedelta(last.day - 1, unit="D") - pd.DateOffset(months=months - 1)
    return train[train.index < start], train[train.index >= start]


def fit_quantiles(train: pd.DataFrame, cols: list[str], params: dict[str, float],
                  trees: dict[float, int]) -> dict[float, lgb.Booster]:
    """One booster per level with a fixed number of trees."""
    data = lgb.Dataset(train[cols], train["target_norm"], free_raw_data=False)
    return {tau: lgb.train({**BASE_PARAMS, **params, "alpha": tau}, data,
                           num_boost_round=int(trees[tau]))
            for tau in bl.QUANTILES}


def predict_raw(df: pd.DataFrame, models: dict[float, lgb.Booster], cols: list[str]
                ) -> pd.DataFrame:
    """Normalized quantiles before sorting, one column per level."""
    return pd.DataFrame({tau: m.predict(df[cols]) for tau, m in models.items()}, index=df.index)


def sorted_quantiles(raw: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(np.sort(raw.to_numpy(), axis=1), index=raw.index, columns=raw.columns)


def tune(train: pd.DataFrame, cols: list[str], months: int
         ) -> tuple[pd.DataFrame, dict[str, float], dict[float, int]]:
    """Grid search on the inner validation period. Returns one row per setting, the chosen
    setting and its number of trees per level."""
    inner, val = inner_split(train, months)
    dtrain = lgb.Dataset(inner[cols], inner["target_norm"], free_raw_data=False)
    dval = lgb.Dataset(val[cols], val["target_norm"], reference=dtrain, free_raw_data=False)
    rows, trees_by = [], {}
    for k, params in enumerate(grid()):
        t0 = time.perf_counter()
        raw, trees = {}, {}
        for tau in bl.QUANTILES:
            m = lgb.train({**BASE_PARAMS, **params, "alpha": tau}, dtrain,
                          num_boost_round=MAX_TREES, valid_sets=[dval],
                          callbacks=[lgb.early_stopping(EARLY_STOPPING, verbose=False)])
            trees[tau] = int(m.best_iteration)
            raw[tau] = m.predict(val[cols], num_iteration=m.best_iteration)
        q = sorted_quantiles(pd.DataFrame(raw, index=val.index))
        trees_by[k] = trees
        rows.append({"setting": k, **params, "inner_pinball_norm": rb.pinball(val["target_norm"], q),
                     "trees_min": min(trees.values()), "trees_max": max(trees.values()),
                     "trees_mean": float(np.mean(list(trees.values()))),
                     "seconds": time.perf_counter() - t0,
                     "inner_train_rows": len(inner), "inner_val_rows": len(val),
                     "inner_val_start": str(val.index.min())})
    table = pd.DataFrame(rows)
    best = int(table.sort_values("inner_pinball_norm").iloc[0]["setting"])
    return table, grid()[best], trees_by[best]
