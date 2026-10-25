"""Tests for src.features.info_set: no feature may use information unknown at D-1 10:00."""

from __future__ import annotations

import pandas as pd
import pytest

from src.data.build_master import EX_POST
from src.data.fetch_epias import TZ
from src.features import info_set as fs
from src.features.info_set import Feature, LeakageError


def test_origin_and_horizon() -> None:
    o = fs.origin("2026-01-01")
    assert o == pd.Timestamp("2025-12-31 10:00", tz=TZ)
    assert fs.last_observed("2026-01-01") == pd.Timestamp("2025-12-31 09:00", tz=TZ)
    day = pd.Timestamp("2026-01-01", tz=TZ)
    lead = [(day + pd.Timedelta(hours=h) - o) / pd.Timedelta(hours=1) for h in (0, 23)]
    assert lead == [14, 37]


@pytest.mark.parametrize("name", list(fs.CANDIDATES))
def test_candidate_lists_pass_the_check(name: str) -> None:
    fs.check_features(fs.CANDIDATES[name])


@pytest.mark.parametrize("name", list(fs.CANDIDATES))
def test_no_unknown_column_in_candidate_lists(name: str) -> None:
    for f in fs.CANDIDATES[name]:
        assert not fs.is_forbidden(f.source)
        assert f.source not in EX_POST
        assert not f.source.startswith(("kgup", "eak", "ex_post"))
        assert f.location != "hatay"  # D-29
        if f.kind == "weather":
            assert f.run == fs.MAIN_RUN


@pytest.mark.parametrize("column", [*EX_POST, "kgup_wind", "kgup_sun", "eak_wind", "ptf",
                                    "smf", "imb_price_pos", "imb_price_neg", "system_status",
                                    "load_plan", "era5_wind_speed_100m", "missing_wind_rt"])
def test_columns_unknown_at_origin_are_refused(column: str) -> None:
    assert fs.is_forbidden(column)
    with pytest.raises(LeakageError):
        fs.check_feature(Feature("x", "lag", column, "same_hour", 2))


def test_same_hour_of_previous_day_is_refused() -> None:
    with pytest.raises(LeakageError):
        fs.check_feature(Feature("x", "lag", "wind_rt", "same_hour", 1))
    fs.check_feature(Feature("x", "lag", "wind_rt", "same_hour", 2))
    fs.check_feature(Feature("x", "lag", "wind_rt", "last_observed", 0))


def test_latest_used_hour_never_after_d1_0900() -> None:
    day = pd.Timestamp("2026-03-10", tz=TZ)
    for features in fs.CANDIDATES.values():
        for f in features:
            for h in range(24):
                t = fs.latest_used(f, day + pd.Timedelta(hours=h))
                assert t is None or t <= fs.last_observed(day)


def test_weather_rules() -> None:
    ok = Feature("x", "weather", "wind_speed_100m", run="d2_12z", location="izmir")
    fs.check_feature(ok)
    with pytest.raises(LeakageError):  # sensitivity run only with an explicit flag
        fs.check_feature(Feature("x", "weather", "wind_speed_100m", run="d1_00z",
                                 location="izmir"))
    fs.check_feature(Feature("x", "weather", "wind_speed_100m", run="d1_00z", location="izmir"),
                     allow_sensitivity_run=True)
    with pytest.raises(LeakageError):  # D-29
        fs.check_feature(Feature("x", "weather", "wind_speed_100m", run="d2_12z",
                                 location="hatay"))
    with pytest.raises(LeakageError):  # cloud_cover not in the first version (D-32)
        fs.check_feature(Feature("x", "weather", "cloud_cover", run="d2_12z", location="konya"))


def test_uevm_is_not_a_lag_source() -> None:
    with pytest.raises(LeakageError):  # D-33: published weeks late
        fs.check_feature(Feature("x", "lag", "sun_uevm", "same_hour", 2))
    for f in fs.CANDIDATES["solar_track_a"]:
        assert f.source != "sun_uevm"
