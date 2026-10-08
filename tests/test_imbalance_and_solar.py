"""Tests for src.data.check_imbalance_rule and src.data.solar_evidence (synthetic data)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data import check_imbalance_rule as ir
from src.data import solar_evidence as se
from src.data.fetch_epias import TZ


def prices(n: int = 6) -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=n, freq="h", tz=TZ)
    df = pd.DataFrame({"ptf_imb": 100.0, "smf": 200.0}, index=idx)
    df["imb_price_pos"] = 0.97 * 100.0
    df["imb_price_neg"] = 1.03 * 200.0
    df["system_status"] = "energy_deficit"
    df["ex_post_c_short"] = df["imb_price_neg"] - df["ptf_imb"]
    df["ex_post_c_surplus"] = df["ptf_imb"] - df["imb_price_pos"]
    return df


def test_rule_holds_within_tolerance() -> None:
    df = prices()
    df.iloc[0, df.columns.get_loc("imb_price_pos")] += 0.01  # rounding, inside tolerance
    rule = ir.rule_table(df)
    assert rule["both_hold"].all()


def test_rule_failure_runs_are_contiguous() -> None:
    df = prices()
    df.iloc[[1, 2, 4], df.columns.get_loc("imb_price_neg")] = 1.06 * 200.0
    rule = ir.rule_table(df)
    runs = ir.failure_runs(rule)
    assert runs["hours"].tolist() == [2, 1]
    assert np.allclose(runs["median_neg_ratio"], 1.06)


def test_rule_skips_hours_with_missing_prices() -> None:
    df = prices()
    df.iloc[0, df.columns.get_loc("smf")] = np.nan
    assert len(ir.rule_table(df)) == len(df) - 1


def test_coefficient_table_finds_new_coefficient() -> None:
    df = prices()
    df["imb_price_neg"] = 1.06 * 200.0
    out = ir.coefficient_table(df, since="2026-01-01")
    assert out.loc[0, "neg_1.06"] == 1.0 and out.loc[0, "neg_none"] == 0.0


def test_extremes_counts_hours_at_cap() -> None:
    df = prices()
    df["ptf"] = [10.0, 3400.0, 3400.0, 50.0, 10.0, 10.0]
    out = ir.extremes(df, cols=("ptf",)).iloc[0]
    assert (out["max"], out["hours_at_max"], out["min"], out["hours_at_min"]) == (3400, 2, 10, 3)
    assert out["mode"] == 10.0


def test_nearest_needs_all_three_series() -> None:
    assert se.nearest(100.0, 90.0, 500.0) == "rt-gen"
    assert se.nearest(480.0, 90.0, 500.0) == "uevm"
    assert se.nearest(480.0, 90.0, np.nan) is None


def test_period_comparison_sign_and_split() -> None:
    idx = pd.date_range("2025-02-01", "2025-03-31 23:00", freq="h", tz=TZ)
    wobble = np.arange(len(idx)) % 2  # not constant, so correlations are defined
    day = pd.DataFrame({"sun_rt": 100.0 + wobble, "sun_uevm": 500.0 + wobble}, index=idx)
    day["kgup_sun"] = np.where(idx < pd.Timestamp("2025-03-01", tz=TZ), 110.0, 480.0) + wobble
    out = se.period_comparison(day).set_index(["period", "reference"])
    assert out.loc[("before 2025-03", "rt-gen"), "mean_diff"] == 10
    assert out.loc[("from 2025-03", "uevm"), "mean_diff"] == -20
