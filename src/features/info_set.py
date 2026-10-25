"""Information set at the forecast origin (docs/FORECAST_SETUP.md, D-21, D-30).

The forecast for delivery day D (hours 00 to 23, Europe/Istanbul) is issued at D-1 10:00.
Observed series are known up to the hour labelled D-1 09:00 (assumption, see the setup);
weather comes from the main run D-2 12 UTC (D-24). Nothing here reads data or trains a model:
it defines the rules and the candidate feature list, and checks a feature list against them.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from src.data.build_master import EX_POST
from src.data.fetch_epias import TZ

ORIGIN_HOUR = 10  # D-1 10:00 local (D-21, provisional)
LAST_OBSERVED_HOUR = 9  # last hour label assumed known at the origin
MAIN_RUN = "d2_12z"  # D-24; d1_00z is a sensitivity run only
WIND_LOCATIONS = ("canakkale", "izmir", "balikesir")  # D-29: Hatay excluded
SOLAR_LOCATIONS = ("konya", "sanliurfa")
# D-28: shift k pairs generation at t with the forecast labelled t - k (same run).
WEATHER_SHIFT = {"wind_speed_100m": 0, "wind_speed_10m": 0, "wind_direction_100m": 0,
                 "wind_direction_10m": 0, "temperature_2m": 0, "shortwave_radiation": -1,
                 "direct_radiation": -1}  # cloud_cover: not in the first version (D-32)

# Observed series that may enter as lagged values (known up to D-1 09:00 by assumption).
# sun_uevm is the solar target but never a lag source: it is published weeks late (D-33).
OBSERVED_LAG_SOURCES = {"wind_rt", "sun_rt", "consumption"}
# Columns never known at the origin: ex-post costs (D-09), kgup (D-19), eak (D-18 b),
# delivered prices and status of D (cleared or settled after the origin), realized weather.
FORBIDDEN_PREFIXES = ("ex_post_", "kgup_", "eak_", "era5", "missing_")
FORBIDDEN_COLUMNS = set(EX_POST) | {"ptf", "ptf_usd", "ptf_eur", "ptf_imb", "smf",
                                    "imb_price_pos", "imb_price_neg", "system_status",
                                    "load_plan"}


class LeakageError(ValueError):
    """A feature would use information that is not known at the forecast origin."""


@dataclass(frozen=True)
class Feature:
    """One candidate feature.

    kind "lag": value of `source` at `anchor` ("last_observed" = D-1 09:00 minus `hours_back`
        hours, or "same_hour" = the delivery hour `days_back` days earlier).
    kind "weather": `source` variable of `run` at `location`, shifted by WEATHER_SHIFT.
    kind "calendar": derived from the delivery timestamp only.
    """

    name: str
    kind: str
    source: str = ""
    anchor: str = ""
    days_back: int = 0
    run: str = ""
    hours_back: int = 0
    location: str = ""


def origin(day: pd.Timestamp | str) -> pd.Timestamp:
    """Forecast origin of delivery day `day`: D-1 10:00 Europe/Istanbul."""
    d = pd.Timestamp(day)
    d = d.tz_localize(TZ) if d.tzinfo is None else d.tz_convert(TZ)
    return d.normalize() - pd.Timedelta(days=1) + pd.Timedelta(hours=ORIGIN_HOUR)


def last_observed(day: pd.Timestamp | str) -> pd.Timestamp:
    """Latest hour label of an observed series that may be used for delivery day `day`."""
    return origin(day) - pd.Timedelta(hours=ORIGIN_HOUR - LAST_OBSERVED_HOUR)


def is_forbidden(column: str) -> bool:
    return column in FORBIDDEN_COLUMNS or column.startswith(FORBIDDEN_PREFIXES)


def latest_used(feature: Feature, target: pd.Timestamp) -> pd.Timestamp | None:
    """Latest observed hour label that `feature` reads for target hour `target` (lags only)."""
    if feature.kind != "lag":
        return None
    if feature.anchor == "last_observed":
        return last_observed(target) - pd.Timedelta(days=feature.days_back,
                                                    hours=feature.hours_back)
    if feature.anchor == "same_hour":
        return target - pd.Timedelta(days=feature.days_back)
    raise LeakageError(f"{feature.name}: unknown anchor {feature.anchor!r}")


def check_feature(feature: Feature, allow_sensitivity_run: bool = False) -> None:
    """Raise LeakageError if `feature` is not known at the origin for every hour 00 to 23."""
    if feature.source and is_forbidden(feature.source):
        raise LeakageError(f"{feature.name}: {feature.source} is not known at the origin")
    if feature.kind == "lag":
        if feature.source not in OBSERVED_LAG_SOURCES:
            raise LeakageError(f"{feature.name}: {feature.source} is not an allowed lag source")
        day = pd.Timestamp("2025-01-15", tz=TZ)
        latest_hour = day + pd.Timedelta(hours=23)  # the hardest case is the last hour of D
        for target in (day, latest_hour):
            if latest_used(feature, target) > last_observed(day):
                raise LeakageError(f"{feature.name}: reads data after D-1 "
                                   f"{LAST_OBSERVED_HOUR:02d}:00")
    elif feature.kind == "weather":
        runs = {MAIN_RUN, "d1_00z"} if allow_sensitivity_run else {MAIN_RUN}
        if feature.run not in runs:
            raise LeakageError(f"{feature.name}: run {feature.run!r} is not allowed")
        if feature.source not in WEATHER_SHIFT:
            raise LeakageError(f"{feature.name}: no alignment decided for {feature.source}")
        if feature.source.startswith("wind") and feature.location not in WIND_LOCATIONS:
            raise LeakageError(f"{feature.name}: location {feature.location!r} is not a wind "
                               "location (D-29)")
    elif feature.kind != "calendar":
        raise LeakageError(f"{feature.name}: unknown kind {feature.kind!r}")


def check_features(features: list[Feature], allow_sensitivity_run: bool = False) -> None:
    for f in features:
        check_feature(f, allow_sensitivity_run)


def _weather(var: str, locations: tuple[str, ...]) -> list[Feature]:
    return [Feature(f"{var}_{loc}", "weather", var, run=MAIN_RUN, location=loc)
            for loc in locations]


CALENDAR = [Feature(n, "calendar") for n in ("hour", "month", "day_of_week")]
# Candidate feature lists (not final; the model stage chooses among them).
CANDIDATES = {
    "wind_track_a": [
        Feature("wind_last_observed", "lag", "wind_rt", "last_observed"),
        Feature("wind_same_hour_d2", "lag", "wind_rt", "same_hour", 2),
        Feature("wind_same_hour_d7", "lag", "wind_rt", "same_hour", 7),
        *CALENDAR,
    ],
    "solar_track_a": [
        Feature("sun_last_observed", "lag", "sun_rt", "last_observed"),
        Feature("sun_same_hour_d2", "lag", "sun_rt", "same_hour", 2),
        Feature("sun_same_hour_d7", "lag", "sun_rt", "same_hour", 7),
        *CALENDAR,
    ],
}
CANDIDATES["wind_track_b"] = [
    *CANDIDATES["wind_track_a"],
    *_weather("wind_speed_100m", WIND_LOCATIONS),
    *_weather("wind_direction_100m", WIND_LOCATIONS),
    *_weather("temperature_2m", WIND_LOCATIONS),
]
CANDIDATES["solar_track_b"] = [
    *CANDIDATES["solar_track_a"],
    *_weather("shortwave_radiation", SOLAR_LOCATIONS),
    *_weather("direct_radiation", SOLAR_LOCATIONS),
    *_weather("temperature_2m", SOLAR_LOCATIONS),
]
