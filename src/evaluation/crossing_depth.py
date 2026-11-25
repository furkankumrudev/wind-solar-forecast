"""Size of quantile crossing before sorting, and pinball loss before and after sorting, on the
validation year 2025 (D-40, D-44, D-47). No network.

Usage:
    python -m src.evaluation.crossing_depth

Models: linear quantile regression (tracks A long, A short, B) and LightGBM (A long, B) of
wind and solar, the fixed models of run_linear_quantile and run_lightgbm (LightGBM with the
setting and trees of reports/models/lightgbm/chosen_params.csv, no new tuning). The test year
2026 is not read (D-38). Evaluated hours: the common hours of the forecast comparison
(reports/models/lightgbm/comparison.csv).

Depth of a crossing of the adjacent pair (lower, upper): q(lower) - q(upper) where it is
positive. "all levels": per hour the largest q(i) - q(j) over all pairs i < j. Depths on the
normalized scale (D-36) and in MWh (times the target capacity of the day). Pinball loss: mean
over the hours and the 19 levels, of the raw (unsorted) and of the sorted quantiles.
Outputs: reports/models/crossing/ (CSV).
"""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path

import numpy as np
import pandas as pd

from src.features import build_features as bf
from src.models import lightgbm_quantile as lq
from src.models import run_baselines as rb
from src.models import run_lightgbm as rg
from src.models import run_linear_quantile as rl

OUT_DIR = Path("reports/models/crossing")
LINEAR_TRACKS = ("A", "A_short", "B")
LIGHTGBM_TRACKS = ("A", "B")


def max_inversion(raw: np.ndarray) -> np.ndarray:
    """Per row the largest q(i) - q(j) over i < j (0 if the row is sorted)."""
    return np.max(np.maximum.accumulate(raw, axis=1) - raw, axis=1)


def depth_table(raw: pd.DataFrame, scale: pd.Series) -> pd.DataFrame:
    """Per adjacent pair and for all levels: crossing share, mean depth over the crossing
    hours, mean depth over all hours and largest depth, normalized and in MWh."""
    v = raw.to_numpy(dtype=float)
    c = scale.reindex(raw.index).to_numpy(dtype=float)
    levels = list(raw.columns)
    depths = {(lo, hi): np.maximum(v[:, i] - v[:, i + 1], 0.0)
              for i, (lo, hi) in enumerate(pairwise(levels))}
    depths[("all", "all")] = max_inversion(v)
    rows = []
    for (lo, hi), d in depths.items():
        cross = d > 0
        mwh = d * c
        rows.append({"lower_level": lo, "upper_level": hi, "hours": len(d),
                     "crossing_hours": int(cross.sum()), "crossing_share": float(cross.mean()),
                     "mean_depth_norm_if_crossing": float(d[cross].mean()) if cross.any()
                     else 0.0,
                     "mean_depth_mwh_if_crossing": float(mwh[cross].mean()) if cross.any()
                     else 0.0,
                     "mean_depth_norm_all_hours": float(d.mean()),
                     "mean_depth_mwh_all_hours": float(mwh.mean()),
                     "max_depth_norm": float(d.max()), "max_depth_mwh": float(mwh.max())})
    return pd.DataFrame(rows)


def pinball_by_level(y: pd.Series, q: pd.DataFrame) -> np.ndarray:
    levels = np.asarray(q.columns, dtype=float)
    diff = y.reindex(q.index).to_numpy()[:, None] - q.to_numpy()
    return np.maximum(levels * diff, (levels - 1) * diff).mean(axis=0)


def sort_effect(y: pd.Series, raw: pd.DataFrame, scale: pd.Series) -> pd.DataFrame:
    """Pinball loss per level and mean over levels, raw and sorted, in MWh and normalized."""
    s = pd.DataFrame(np.sort(raw.to_numpy(), axis=1), index=raw.index, columns=raw.columns)
    c = scale.reindex(raw.index)
    out = {"level": [*map(float, raw.columns), "mean"]}
    for name, q in (("raw", raw), ("sorted", s)):
        mwh = pinball_by_level(y, q.mul(c, axis=0))
        norm = pinball_by_level(y / c, q)
        out[f"pinball_mwh_{name}"] = [*mwh, mwh.mean()]
        out[f"pinball_norm_{name}"] = [*norm, norm.mean()]
    t = pd.DataFrame(out)
    t["pinball_mwh_sorted_minus_raw"] = t["pinball_mwh_sorted"] - t["pinball_mwh_raw"]
    t["pinball_norm_sorted_minus_raw"] = t["pinball_norm_sorted"] - t["pinball_norm_raw"]
    return t


def raw_forecasts(table: pd.DataFrame, base: dict[str, object], case: str
                  ) -> dict[str, pd.DataFrame]:
    """Normalized quantiles before sorting of every model on the hours of base['ev']."""
    out = {}
    for t in LINEAR_TRACKS:
        out[f"linear_qr_{t}"] = rl.fit_predict(table, case, t, base["train_end"],
                                               base["ev"])["q_raw"]
    val = table.reindex(base["ev"])
    for t in LIGHTGBM_TRACKS:
        params, trees = rg.load_params(case, t)
        cols = rl.columns(case, t)
        models = lq.fit_quantiles(rg.training_rows(table, case, t, base["train_end"]), cols,
                                  params, trees)
        rows = val[rl.track_rows(val, case, t)]
        out[f"lightgbm_{t}"] = lq.predict_raw(rows, models, cols)
    return out


def run_case(table: pd.DataFrame, base: dict[str, object], case: str
             ) -> tuple[pd.DataFrame, pd.DataFrame]:
    raw = raw_forecasts(table, base, case)
    common = base["ev"]
    for q in raw.values():
        common = common.intersection(q.index)
    y, cy = base["y"].reindex(common), base["cy"].reindex(common)
    depth, pin = [], []
    for model, q in raw.items():
        q = q.reindex(common)
        depth.append(depth_table(q, cy).assign(case=case, model=model))
        pin.append(sort_effect(y, q, cy).assign(case=case, model=model, hours=len(common)))
    return pd.concat(depth, ignore_index=True), pd.concat(pin, ignore_index=True)


def main() -> int:
    master, runs, gap_days = bf.load_inputs()
    depth, pin = [], []
    for case in bf.CASES:
        table = bf.build(master, case, runs, gap_days)
        base = rb.baseline_forecasts(master, case, gap_days)
        d, p = run_case(table, base, case)
        depth.append(d)
        pin.append(p)
    depth_t = pd.concat(depth, ignore_index=True)
    pin_t = pd.concat(pin, ignore_index=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    first = ["case", "model"]
    depth_t = depth_t[first + [c for c in depth_t.columns if c not in first]]
    pin_t = pin_t[first + [c for c in pin_t.columns if c not in first]]
    depth_t.to_csv(OUT_DIR / "depth_by_pair.csv", index=False, float_format="%.6g")
    pin_t.to_csv(OUT_DIR / "pinball_sort_effect.csv", index=False, float_format="%.6g")
    with pd.option_context("display.width", 250, "display.max_columns", 30,
                           "display.max_rows", 300):
        print(depth_t[depth_t["lower_level"] == "all"].to_string(index=False))
        print(pin_t[pin_t["level"] == "mean"].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
