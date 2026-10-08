"""Tests for src.data.imbalance_regime (synthetic data, no files)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data import imbalance_regime as reg
from src.data.fetch_epias import TZ


def frame(start: str = "2025-12-31 22:00", n: int = 6) -> pd.DataFrame:
    idx = pd.date_range(start, periods=n, freq="h", tz=TZ)
    df = pd.DataFrame({"ptf_imb": 100.0, "smf": 200.0, "system_status": "energy_deficit"},
                      index=idx)
    df["ptf"], df["ptf_eur"] = df["ptf_imb"], df["ptf_imb"] / 50.0  # 50 TL per EUR
    df["imb_price_pos"] = 0.97 * 100.0
    df["imb_price_neg"] = 1.03 * 200.0
    df["ex_post_c_short"] = df["imb_price_neg"] - df["ptf_imb"]
    df["ex_post_c_surplus"] = df["ptf_imb"] - df["imb_price_pos"]
    df["ex_post_c_short_rel"] = df["ex_post_c_short"] / df["ptf_imb"]
    df["ex_post_c_surplus_rel"] = df["ex_post_c_surplus"] / df["ptf_imb"]
    return df


def test_trimmed_mean_cuts_both_tails() -> None:
    s = pd.Series(list(range(1, 21)) + [1000.0])  # 21 values, 5 percent -> 1 per tail
    assert reg.trimmed_mean(s) == np.mean(range(2, 21))


def test_ratio_is_undefined_where_base_price_is_zero() -> None:
    df = frame()
    df.iloc[0, df.columns.get_loc("smf")] = 0.0
    r = reg.ratios(df)
    assert np.isnan(r["pos"].iloc[0])
    assert np.isclose(r["pos"].iloc[1], 0.97)
    assert np.isclose(r["neg"].iloc[0], 1.03 * 200 / 100)


def test_first_break_finds_first_failing_hour() -> None:
    df = frame()
    df.iloc[2:, df.columns.get_loc("imb_price_neg")] = 1.06 * 200.0
    out = reg.first_break(df, before=1, after=1)
    first = out.loc[out["is_first_failure"], "date"].iloc[0]
    assert first == pd.Timestamp("2026-01-01 00:00", tz=TZ)
    assert out["both_hold"].tolist() == [True, False, False]


def test_ratio_modes_shares_per_month_and_status() -> None:
    df = frame("2026-01-01 00:00", n=4)
    df.iloc[:3, df.columns.get_loc("imb_price_neg")] = 1.06 * 200.0
    out = reg.ratio_modes(df, "2026-01", "2026-01")
    neg = out[out["price"] == "neg"].set_index("rank")
    assert np.isclose(neg.loc[1, "ratio"], 1.06) and np.isclose(neg.loc[1, "share"], 0.75)
    assert np.isclose(neg.loc[2, "ratio"], 1.03) and np.isclose(neg.loc[2, "share"], 0.25)


def test_fixed_values_counts_hours_and_prices() -> None:
    df = frame("2026-02-01 00:00", n=5)
    df.iloc[:2, df.columns.get_loc("imb_price_pos")] = -106.0
    df.iloc[:2, df.columns.get_loc("smf")] = 0.0
    out = reg.fixed_values(df).set_index("value")
    assert out.loc[-106.0, "hours"] == 2
    assert out.loc[-106.0, "share_smf_zero"] == 1.0
    assert np.isclose(out.loc[-106.0, "value_div_1.06"], -100.0)


def test_cost_stats_units_and_ratio_of_sums() -> None:
    out = reg.cost_stats(frame()).set_index(["year", "cost", "unit"])
    row = out.loc[(2026, "ex_post_c_short", "EUR/MWh")]
    assert np.isclose(row["mean"], 106.0 / 50.0)
    rel = out.loc[(2026, "ex_post_c_short", "cost/ptf")]
    assert np.isclose(rel["sum_cost_over_sum_ptf"], 1.06)
    assert np.isnan(out.loc[(2026, "ex_post_c_short", "TL/MWh"), "sum_cost_over_sum_ptf"])
