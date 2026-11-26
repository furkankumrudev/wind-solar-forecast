"""Post-hoc check after the test (NOT pre-registered; docs/TEST_PLAN.md): solar residuals in
hours with a market clearing price (PTF) of at most 1 TL/MWh. No network.

Usage:
    python -m src.evaluation.posthoc_price

Hypothesis (not verified): solar generation may be curtailed in hours with a zero price.
Solar, LightGBM B and A long, the evaluated (daytime) hours of the pre-registered runs of 2025
(validation) and 2026 (test): monthly median and mean of the uncalibrated normalized residual
y - q(0.5) (D-36), separately for hours with PTF <= 1 TL/MWh and for the other hours, and the
number of evaluated daytime hours per month with PTF <= 1. Forecasts are recomputed with the
pre-registered settings (src/evaluation/run_test.py) and checked against the saved pinball
losses. Every table carries the label "post-hoc, not pre-registered". Outputs:
reports/test/posthoc/solar_zero_price_*.csv.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.decision import simulate as sim
from src.evaluation import run_test as rt
from src.evaluation.posthoc import LABEL, OUT_DIR, YEAR
from src.features import build_features as bf
from src.models import run_baselines as rb
from src.models import run_calibration as rc

PTF_MAX = 1.0  # TL/MWh
GROUPS = {True: "ptf <= 1", False: "ptf > 1"}


def residuals(name: str) -> tuple[dict[str, pd.Series], pd.Series, list[dict]]:
    """Uncalibrated normalized residuals y - q(0.5) of LightGBM B and A long on the evaluated
    solar hours of the period, the PTF of those hours and the pinball check."""
    period = rt.PERIODS[name]
    master, runs, gaps = bf.load_inputs(test=period.test)
    table = bf.build(master, "solar", runs, gaps, last=period.last_day)
    base = rb.baseline_forecasts(master, "solar", gaps, 0.10, period.days)
    fits = {t: rc.out_of_sample_raw(table, "solar", t, base["train_end"], "lightgbm")[0]
            for t in rt.TRACKS}
    common = base["ev"]
    for raw in fits.values():
        common = common.intersection(raw.index)
    cy = base["cy"].reindex(common)
    y_norm = table["target_norm"].reindex(common)
    pre = pd.read_csv(period.out / "forecast_quality.csv")
    out, checks = {}, []
    for track, raw in fits.items():
        q = pd.DataFrame(np.sort(raw.to_numpy(), axis=1), index=raw.index,
                         columns=raw.columns).reindex(common)
        pin = rb.pinball(y_norm * cy, q.mul(cy, axis=0))
        ref = pre[(pre["case"] == "solar") & (pre["method"] == f"lightgbm_{track}_uncal")]
        checks.append({"year": YEAR[name], "track": track, "hours": len(common),
                       "hours_preregistered": int(ref["hours"].iloc[0]),
                       "abs_diff_pinball_vs_preregistered_mwh":
                           abs(pin - float(ref["pinball_mwh"].iloc[0]))})
        out[track] = y_norm - q[0.5]
    ptf = sim.load_prices(*period.prices)["ptf"].reindex(common)
    if ptf.isna().any():
        raise ValueError(f"{name}: PTF missing in {int(ptf.isna().sum())} evaluated hours")
    return out, ptf, checks


def by_month(res: pd.Series, low: pd.Series) -> pd.DataFrame:
    rows = []
    for (month, flag), g in res.groupby([res.index.month, low]):
        rows.append({"month": int(month), "price_group": GROUPS[bool(flag)], "hours": len(g),
                     "median_residual": float(g.median()), "mean_residual": float(g.mean())})
    for flag, g in res.groupby(low):
        rows.append({"month": "all", "price_group": GROUPS[bool(flag)], "hours": len(g),
                     "median_residual": float(g.median()), "mean_residual": float(g.mean())})
    return pd.DataFrame(rows)


def hour_counts(low: pd.Series) -> pd.DataFrame:
    g = low.groupby(low.index.month)
    t = pd.DataFrame({"evaluated_daytime_hours": g.size(), "hours_ptf_le_1": g.sum()})
    t.loc["all"] = [len(low), int(low.sum())]
    t["share_ptf_le_1"] = t["hours_ptf_le_1"] / t["evaluated_daytime_hours"]
    return t.rename_axis("month").reset_index()


def main() -> int:
    res_rows, count_rows, check_rows = [], [], []
    for name in ("validation", "test"):
        res, ptf, checks = residuals(name)
        low = ptf <= PTF_MAX
        for track, r in res.items():
            res_rows.append(by_month(r, low).assign(year=YEAR[name], family="lightgbm",
                                                    track=track))
        count_rows.append(hour_counts(low).assign(year=YEAR[name]))
        check_rows += checks
        print(f"{name} done", flush=True)
    tables = {"solar_zero_price_residuals": pd.concat(res_rows, ignore_index=True),
              "solar_zero_price_hours": pd.concat(count_rows, ignore_index=True),
              "solar_zero_price_check": pd.DataFrame(check_rows)}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for key, t in tables.items():
        t.insert(0, "label", LABEL)
        t.to_csv(OUT_DIR / f"{key}.csv", index=False, float_format="%.6g")
    with pd.option_context("display.width", 250, "display.max_columns", 40,
                           "display.max_rows", 300):
        for key, t in tables.items():
            print(key)
            print(t.drop(columns="label").to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
