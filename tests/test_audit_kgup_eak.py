"""Tests for src.data.audit_kgup_eak on small synthetic frames (no files, no network)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data import audit_kgup_eak as au


def hourly_index(start: str, days: int) -> pd.DatetimeIndex:
    return pd.date_range(start, periods=24 * days, freq="h", tz=au.TZ)


def test_daytime_mask_uses_monthly_profile() -> None:
    idx = hourly_index("2025-06-01", 2)
    sun = pd.Series(np.where((idx.hour >= 6) & (idx.hour <= 18), 1000.0, 0.0), index=idx)
    sun[idx.hour == 6] = 50.0  # 5 percent of the peak: below the 10 percent threshold
    mask = au.daytime_mask(sun)
    assert set(idx.hour[mask]) == set(range(7, 19))
    assert mask.sum() == 2 * 12


def test_compare_metrics() -> None:
    idx = hourly_index("2024-12-31", 2)  # spans two calendar years
    ref = 100.0 + np.arange(48) % 2  # not constant, so the correlation is defined
    df = pd.DataFrame({"ref": ref, "est": ref + 10}, index=idx)
    df.iloc[0, 1] = np.nan  # dropped, not treated as zero
    out = au.compare(df, "est", "ref").set_index("year")
    assert out.loc[2024, "hours"] == 23 and out.loc[2025, "hours"] == 24
    assert out.loc[2025, "mae"] == 10 and out.loc[2025, "mean_diff"] == 10
    assert np.isclose(out.loc[2025, "mae_over_mean_ref"], 10 / 100.5)


def test_compare_sign_is_estimate_minus_reference() -> None:
    idx = hourly_index("2025-01-01", 1)
    df = pd.DataFrame({"ref": np.arange(24.0) + 10, "est": np.arange(24.0)}, index=idx)
    out = au.compare(df, "est", "ref")
    assert out.loc[0, "mean_diff"] == -10
    assert np.isclose(out.loc[0, "corr"], 1.0)


def test_solar_months_skips_all_zero_months() -> None:
    idx = hourly_index("2023-09-29", 4)  # two days in September, two in October
    kgup = pd.DataFrame({"kgup_sun": np.where(idx.month == 9, 5.0, 0.0)}, index=idx)
    assert au.solar_months(kgup) == ["2023-09"]
