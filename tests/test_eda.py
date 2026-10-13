"""Tests for src.data.eda (synthetic series, no files)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data import eda
from src.data.fetch_epias import TZ


def hourly(values, start: str = "2021-01-01") -> pd.Series:
    return pd.Series(np.asarray(values, dtype=float),
                     index=pd.date_range(start, periods=len(values), freq="h", tz=TZ))


def test_normalizers_use_only_past_hours() -> None:
    s = hourly([1, 5, 2, 9, 3])
    assert np.isnan(eda.normalizer(s, None, None).iloc[0])
    assert eda.normalizer(s, None, None).tolist()[1:] == [1, 5, 5, 9]
    roll = eda.normalizer(s, "365D", None)
    assert roll.iloc[3] == 5  # the spike at hour 3 is not yet visible
    assert eda.normalizer(s, "2h", None).iloc[4] == 9  # window of the 2 previous hours


def test_window_full_flags_warm_up() -> None:
    idx = pd.date_range("2021-01-01", periods=5, freq="D", tz=TZ)
    assert eda.window_full(idx, "2D").tolist() == [False, False, True, True, True]
    assert eda.window_full(idx, None).all()


def test_acf_known_values() -> None:
    s = hourly(np.tile([0.0, 1.0], 50))
    r = eda.acf(s, (1, 2))
    assert np.isclose(r[1], -1.0) and np.isclose(r[2], 1.0)


def test_acf_daytime_pairs_ignore_nan_hours() -> None:
    s = hourly(np.tile([np.nan, 1.0, 2.0, np.nan], 30))
    assert np.isclose(eda.acf(s, (4,))[4], 1.0)


def test_ramps_counts_by_threshold() -> None:
    s = hourly([0, 600, 600, -500, 1100] + [1100] * 10)
    table, d = eda.ramps(s)
    row = table.iloc[0]
    assert row["hours_abs_ge_500"] == 3 and row["hours_abs_ge_1000"] == 2
    assert row["hours_abs_ge_1500"] == 1
    assert d.dropna().tolist()[:4] == [600, 0, -1100, 1600]


def test_normalization_and_drift_tables() -> None:
    idx = pd.date_range("2020-01-01", "2023-12-31 23:00", freq="h", tz=TZ)
    s = pd.Series(np.where(idx.hour == 12, 10.0, 5.0) * (1 + (idx.year - 2020)), index=idx)
    t = eda.normalization(s)
    assert set(t["candidate"]) == set(eda.NORMALIZERS)
    a = t[(t["candidate"] == "a_max_365d") & (t["year"] >= 2021)]
    assert (a["mean_normalized"] > 0).all()
    d = eda.drift(t).set_index("candidate")
    assert d.loc["raw (not normalized)", "range"] > d.loc["c_p99_90d", "range"]


def test_profile_and_status_tables() -> None:
    idx = pd.date_range("2021-01-01", periods=48, freq="h", tz=TZ)
    s = pd.Series(idx.hour.astype(float), index=idx)
    p = eda.profile(s, "month")
    assert p.loc[1, 5] == 5
    m = pd.DataFrame({"wind_rt": s, "system_status": ["energy_deficit", "balanced"] * 24},
                     index=idx)
    w = eda.wind_by_status(m)
    assert set(w["system_status"]) == {"energy_deficit", "balanced"}
    assert w.loc[w["year"] == "all", "hours"].sum() == 48
