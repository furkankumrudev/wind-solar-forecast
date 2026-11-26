"""Feature tables per delivery hour, built only from information known at the origin.

Usage:
    python -m src.features.build_features

One row per delivery hour of 2021-01-01 to 2025-12-31 (the test year 2026 is not read, D-38).
Values are on the normalized scale (D-31): lag values divided by the capacity of their own
series at the origin, the target divided by the target capacity of the day.

    wind:  target wind_rt; lags from wind_rt.
    solar: target sun_uevm (daytime hours of D-20 marked by `evaluate`); lags from sun_rt (D-33).

Lags: hour labels D-1 09:00, 08:00 and 07:00, and the delivery hour of D-2 and D-7.
Calendar: delivery hour, day of year (sin, cos), horizon (hours from the origin); solar also
the sine of the solar elevation angle (mean of Konya and Şanlıurfa, at the middle of the hour).
Weather for track B: main run D-2 12 UTC with the shifts of D-28; cloud cover not used (D-32).
`weather_missing` marks hours without main-run weather (D-26 gap days or NaN).

Every column is registered in COLUMN_SOURCES with the Feature specs (src/features/info_set.py)
it is computed from, so the leakage rules of info_set apply to the whole table.
Output: data/interim/features/{wind,solar}.parquet (not committed; rebuilt by this script).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.data import fetch_weather as fw
from src.data.audit_kgup_eak import DAYTIME_SHARE, daytime_mask
from src.data.build_master import OUT_PATH as MASTER_PATH
from src.data.probe_weather import LOCATIONS
from src.data.weather_alignment import load_runs, shifted_delivery
from src.features import capacity as cap
from src.features.info_set import (
    MAIN_RUN,
    SOLAR_LOCATIONS,
    WEATHER_SHIFT,
    WIND_LOCATIONS,
    Feature,
    last_observed,
    origin,
)

OUT_DIR = Path("data/interim/features")
FIRST_DAY, LAST_DAY = "2021-01-01", "2025-12-31"
LAST_WEATHER_MONTH = "2025-12"
TEST_LAST_DAY, TEST_WEATHER_MONTH = "2026-09-30", "2026-09"  # single test run only (D-38)
OBS_HOURS_BACK = (0, 1, 2)  # D-1 09:00, 08:00, 07:00
CASES: dict[str, dict[str, object]] = {
    "wind": {"target": "wind_rt", "lag": "wind_rt", "target_cutoff": cap.rt_cutoff,
             "daytime": False},
    "solar": {"target": "sun_uevm", "lag": "sun_rt", "target_cutoff": cap.uevm_cutoff,
              "daytime": True},
}
WEATHER_VARS = {
    "wind": [("wind_speed_100m", WIND_LOCATIONS), ("wind_speed_10m", WIND_LOCATIONS),
             ("wind_direction_100m", WIND_LOCATIONS)],
    "solar": [("shortwave_radiation", SOLAR_LOCATIONS), ("direct_radiation", SOLAR_LOCATIONS),
              ("temperature_2m", SOLAR_LOCATIONS)],
}
TARGET_COLUMNS = ["target_mwh", "capacity_target", "target_norm", "evaluate", "weather_missing"]


# ---------------------------------------------------------------- registry


def _lag_specs(source: str) -> dict[str, list[Feature]]:
    out = {f"lag_obs_h{k}": [Feature(f"lag_obs_h{k}", "lag", source, "last_observed",
                                     hours_back=k)] for k in OBS_HOURS_BACK}
    for d in (2, 7):
        out[f"lag_d{d}"] = [Feature(f"lag_d{d}", "lag", source, "same_hour", d)]
    return out


def _weather_specs(var: str, locs: tuple[str, ...]) -> list[Feature]:
    return [Feature(f"{var}_{loc}", "weather", var, run=MAIN_RUN, location=loc) for loc in locs]


def column_sources(case: str) -> dict[str, list[Feature]]:
    """Feature column -> the Feature specs it is computed from (checked by info_set)."""
    lag = str(CASES[case]["lag"])
    cols = _lag_specs(lag)
    for name in ("hour", "doy_sin", "doy_cos", "horizon"):
        cols[name] = [Feature(name, "calendar")]
    if case == "solar":
        cols["sun_elevation_sin"] = [Feature("sun_elevation_sin", "calendar")]
    for var, locs in WEATHER_VARS[case]:
        specs = _weather_specs(var, locs)
        if var.startswith("wind_direction"):
            for f in specs:
                cols[f"{f.name}_sin"] = [f]
                cols[f"{f.name}_cos"] = [f]
        else:
            for f in specs:
                cols[f.name] = [f]
        if var in ("wind_speed_100m", "shortwave_radiation", "direct_radiation"):
            cols[f"{var}_mean"] = specs
        if var == "wind_speed_100m":
            cols[f"{var}_mean_cubed"] = specs
    return cols


def weather_columns(case: str) -> list[str]:
    return [c for c, specs in column_sources(case).items() if specs[0].kind == "weather"]


def track_a_columns(case: str) -> list[str]:
    return [c for c, specs in column_sources(case).items()
            if specs[0].kind != "weather" and c != "horizon"]


# ---------------------------------------------------------------- pieces


def delivery_index(first: str = FIRST_DAY, last: str = LAST_DAY
                   ) -> tuple[pd.DatetimeIndex, pd.DatetimeIndex]:
    days = pd.date_range(first, last, freq="D", tz=fw.TZ)
    hours = pd.DatetimeIndex([d + pd.Timedelta(hours=h) for d in days for h in range(24)])
    return days, hours


def solar_elevation_sin(times: pd.DatetimeIndex, lat: float, lon: float) -> np.ndarray:
    """Sine of the solar elevation angle (NOAA approximation), clipped at 0."""
    utc = times.tz_convert("UTC")
    hour = utc.hour + utc.minute / 60
    gamma = 2 * np.pi / 365 * (utc.dayofyear - 1 + (hour - 12) / 24)
    eqtime = 229.18 * (0.000075 + 0.001868 * np.cos(gamma) - 0.032077 * np.sin(gamma)
                       - 0.014615 * np.cos(2 * gamma) - 0.040849 * np.sin(2 * gamma))
    decl = (0.006918 - 0.399912 * np.cos(gamma) + 0.070257 * np.sin(gamma)
            - 0.006758 * np.cos(2 * gamma) + 0.000907 * np.sin(2 * gamma)
            - 0.002697 * np.cos(3 * gamma) + 0.00148 * np.sin(3 * gamma))
    solar_minutes = hour * 60 + eqtime + 4 * lon
    ha = np.radians(solar_minutes / 4 - 180)
    phi = np.radians(lat)
    sin_elev = np.sin(phi) * np.sin(decl) + np.cos(phi) * np.cos(decl) * np.cos(ha)
    return np.clip(np.asarray(sin_elev, dtype=float), 0, None)


def lag_features(x: pd.Series, cap_x: pd.Series, days: pd.DatetimeIndex,
                 hours: pd.DatetimeIndex) -> pd.DataFrame:
    """Lag values divided by the lag capacity at the origin of the delivery day."""
    c = cap.per_hour(cap_x, hours).to_numpy()
    last = pd.DatetimeIndex(np.repeat([last_observed(d) for d in days], 24))
    out = {f"lag_obs_h{k}": x.reindex(last - pd.Timedelta(hours=k)).to_numpy() / c
           for k in OBS_HOURS_BACK}
    for d in (2, 7):
        out[f"lag_d{d}"] = x.reindex(hours - pd.Timedelta(days=d)).to_numpy() / c
    return pd.DataFrame(out, index=hours)


def calendar_features(days: pd.DatetimeIndex, hours: pd.DatetimeIndex, solar: bool
                      ) -> pd.DataFrame:
    angle = 2 * np.pi * (hours.dayofyear - 1) / 365.25
    origins = pd.DatetimeIndex(np.repeat([origin(d) for d in days], 24))
    out = pd.DataFrame({"hour": hours.hour, "doy_sin": np.sin(angle), "doy_cos": np.cos(angle),
                        "horizon": (hours - origins) / pd.Timedelta(hours=1)}, index=hours)
    if solar:
        mid = hours + pd.Timedelta(minutes=30)  # assumption: label = start of the hour (D-28)
        out["sun_elevation_sin"] = np.mean(
            [solar_elevation_sin(mid, LOCATIONS[loc][0], LOCATIONS[loc][1])
             for loc in SOLAR_LOCATIONS], axis=0)
    return out


def weather_features(runs: pd.DataFrame, case: str, hours: pd.DatetimeIndex) -> pd.DataFrame:
    out = {}
    for var, locs in WEATHER_VARS[case]:
        wide = shifted_delivery(runs, var, WEATHER_SHIFT[var]).reindex(hours)[list(locs)]
        if var.startswith("wind_direction"):
            for loc in locs:
                out[f"{var}_{loc}_sin"] = np.sin(np.radians(wide[loc]))
                out[f"{var}_{loc}_cos"] = np.cos(np.radians(wide[loc]))
        else:
            for loc in locs:
                out[f"{var}_{loc}"] = wide[loc]
        if var in ("wind_speed_100m", "shortwave_radiation", "direct_radiation"):
            out[f"{var}_mean"] = wide.mean(axis=1, skipna=False)
        if var == "wind_speed_100m":
            out[f"{var}_mean_cubed"] = wide.mean(axis=1, skipna=False) ** 3
    return pd.DataFrame(out, index=hours)


# ---------------------------------------------------------------- table


def build(master: pd.DataFrame, case: str, runs: pd.DataFrame, gap_days: set[str],
          first: str = FIRST_DAY, last: str = LAST_DAY,
          daytime_share: float = DAYTIME_SHARE) -> pd.DataFrame:
    """Feature table of `case`. `daytime_share`: threshold of the solar daytime rule (D-20;
    other values only for the sensitivity analysis)."""
    spec = CASES[case]
    days, hours = delivery_index(first, last)
    y_raw, x_raw = master[str(spec["target"])], master[str(spec["lag"])]
    cap_y = cap.capacity(y_raw, days, spec["target_cutoff"](days))
    cap_x = cap.capacity(x_raw, days, cap.rt_cutoff(days))
    cy = cap.per_hour(cap_y, hours)
    if spec["daytime"]:
        evaluate = daytime_mask(master["sun_rt"], daytime_share).reindex(hours,
                                                                         fill_value=False)
    else:
        evaluate = pd.Series(True, index=hours)
    weather = weather_features(runs, case, hours)
    table = pd.concat([lag_features(x_raw, cap_x, days, hours),
                       calendar_features(days, hours, spec["daytime"]), weather], axis=1)
    y = y_raw.reindex(hours)
    table["target_mwh"] = y
    table["capacity_target"] = cy
    table["target_norm"] = y / cy
    table["evaluate"] = evaluate.to_numpy(dtype=bool)
    gap = hours.strftime("%Y-%m-%d").isin(gap_days)
    table["weather_missing"] = gap | weather.isna().any(axis=1).to_numpy()
    table.index.name = "date"
    return table


def load_inputs(raw_dir: Path = fw.OUT_DIR, run: str = MAIN_RUN, test: bool = False
                ) -> tuple[pd.DataFrame, pd.DataFrame, set[str]]:
    """Master table before 2026 and the weather of `run` up to 2025-12 (D-38), with the gap
    days of that run. `run` is the main run D-2 12 UTC; d1_00z only for the sensitivity
    analysis (D-24). `test`: master table and weather up to 2026-09 instead, only for the
    single test run (D-38, docs/TEST_PLAN.md)."""
    end, month = (("2026-10-01", TEST_WEATHER_MONTH) if test
                  else ("2026-01-01", LAST_WEATHER_MONTH))
    master = pd.read_parquet(MASTER_PATH)
    master = master[master.index < pd.Timestamp(end, tz=fw.TZ)]
    gaps = fw.load_known_gaps(fw.KNOWN_GAPS_PATH)
    runs = load_runs(raw_dir, run, gaps, until=month)
    return master, runs, fw.known_gap_days(gaps, run, permanent_only=False)


def main() -> int:
    master, runs, gap_days = load_inputs()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for case in CASES:
        t = build(master, case, runs, gap_days)
        t.to_parquet(OUT_DIR / f"{case}.parquet")
        weather = weather_columns(case)
        print(f"{case}: {len(t)} rows, {t.shape[1]} columns, evaluate {int(t['evaluate'].sum())}, "
              f"weather_missing {int(t['weather_missing'].sum())} "
              f"(from {t.index[~t['weather_missing']].min()}), "
              f"NaN in weather columns after 2024-03-16: "
              f"{int(t.loc['2024-03-16':, weather].isna().any(axis=1).sum())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
