"""Tests for src.data.build_master. Synthetic sources; the real table is checked if it exists."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.data import build_master as bm
from src.data.fetch_epias import TZ, expected_hours


def frame(service: str, start: str, hours: int, drop: slice | None = None) -> pd.DataFrame:
    idx = pd.date_range(start, periods=hours, freq="h", tz=TZ)
    df = pd.DataFrame({col: 1.0 for col in bm.RENAME[service].values()}, index=idx)
    if service == "imb":
        df["system_status"] = "energy_deficit"
        df["ptf_imb"], df["smf"] = 100.0, 120.0
        df["imb_price_pos"], df["imb_price_neg"] = 97.0, 123.6
    if drop is not None:
        df = df.drop(df.index[drop])
    return df


@pytest.fixture
def master() -> pd.DataFrame:
    hours = expected_hours("2020-01") + expected_hours("2020-02")
    sources = {
        "gen": frame("gen", "2020-01-01", hours),
        "imb": frame("imb", "2020-01-01", hours).assign(
            system_status=lambda d: d["system_status"].map(
                {v: k for k, v in bm.SYSTEM_STATUS.items()})),
        "lep": frame("lep", "2020-01-01", hours, drop=slice(10, 34)),
    }
    return bm.build(sources)


def test_index_continuous_unique_tz_aware(master: pd.DataFrame) -> None:
    idx = master.index
    assert str(idx.tz) == TZ
    assert not idx.duplicated().any()
    assert (pd.Series(idx).diff().dropna() == pd.Timedelta(hours=1)).all()
    assert idx.min() == bm.START


def test_hours_per_month(master: pd.DataFrame) -> None:
    counts = pd.Series(1, index=master.index).groupby(master.index.strftime("%Y-%m")).size()
    assert counts.to_dict() == {"2020-01": 744, "2020-02": 696}


def test_gaps_stay_nan_with_flag(master: pd.DataFrame) -> None:
    assert master["load_plan"].isna().sum() == 24
    assert master["missing_load_plan"].sum() == 24
    assert (master["missing_load_plan"] == master["load_plan"].isna()).all()


def test_ex_post_costs_and_status_mapping(master: pd.DataFrame) -> None:
    assert np.allclose(master["ex_post_c_short"], 23.6)
    assert np.allclose(master["ex_post_c_surplus"], 3.0)
    assert set(master["system_status"]) == {"energy_deficit"}


def test_unknown_system_status_raises() -> None:
    imb = frame("imb", "2020-01-01", 24)
    imb["system_status"] = "Bilinmeyen"
    with pytest.raises(ValueError, match="system_status"):
        bm.build({"imb": imb})


def test_kgup_solar_zero_in_gap_month_becomes_nan() -> None:
    kgup = frame("kgup", "2020-01-01", 48)
    kgup["kgup_sun"] = 0.0
    out = bm.build({"kgup": kgup})
    assert out["kgup_sun"].isna().all() and out["missing_kgup_sun"].all()


def test_ex_post_reference_and_exploratory_columns_are_not_features(master: pd.DataFrame) -> None:
    columns = list(master.columns) + ["kgup_wind", "eak_wind"]
    features = bm.feature_candidates(columns)
    assert not set(bm.EX_POST) & set(features)
    assert not [c for c in features if c.startswith(("kgup_", "eak_", "missing_", "ex_post"))]
    assert "wind_rt" in features


def test_check_flags_undocumented_gap() -> None:
    gen = frame("gen", "2020-01-01", 744, drop=slice(0, 1))
    checks = bm.check(bm.build({"gen": gen})).set_index("check")
    assert not checks.loc["gen: undocumented missing hours", "passed"]


@pytest.mark.skipif(not bm.OUT_PATH.exists(), reason="master table not built")
def test_real_master_table() -> None:
    df = pd.read_parquet(bm.OUT_PATH)
    checks = bm.check(df)
    assert checks["passed"].all(), checks[~checks["passed"]]
    assert not set(bm.EX_POST) & set(bm.feature_candidates(list(df.columns)))


def test_relative_costs_divide_by_ptf_and_are_nan_without_positive_ptf(
        master: pd.DataFrame) -> None:
    assert np.allclose(master["ex_post_c_short_rel"],
                       master["ex_post_c_short"] / master["ptf_imb"])
    imb = master[["ptf_imb", "smf", "imb_price_pos", "imb_price_neg", "system_status"]].copy()
    imb["ptf_imb"] = [0.0] + [100.0] * (len(imb) - 1)
    imb["system_status"] = "Enerji Açığı"
    out = bm.build({"imb": imb})
    assert np.isnan(out["ex_post_c_short_rel"].iloc[0])
    assert out["missing_ex_post_c_short_rel"].iloc[0]
    assert np.isfinite(out["ex_post_c_surplus_rel"].iloc[1:]).all()
    assert "ex_post_c_short_rel" not in bm.feature_candidates(list(out.columns))
