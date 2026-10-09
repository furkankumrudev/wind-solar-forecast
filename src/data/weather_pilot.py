"""Checks of the pilot weather download (one delivery month). Numbers only, no model.

Usage:
    python -m src.data.weather_pilot --month 2025-03

Reads data/raw/weather/single_runs_{kind}_{month}.csv (from fetch_weather), fetches ERA5 for
the same local month once (saved as data/raw/weather/era5_{month}.csv) and the rt-gen wind
from data/processed/hourly_master.parquet. Writes reports/data_audit/weather_pilot/*.csv.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from src.data.audit_kgup_eak import daytime_mask
from src.data.build_master import OUT_PATH as MASTER_PATH
from src.data.fetch_weather import (
    KINDS,
    LOCATIONS,
    OUT_DIR,
    TZ,
    VARIABLES,
    delivery_days,
    delivery_rows,
    raw_path,
    run_time,
)
from src.data.probe_weather import ARCHIVE, build_url, coords, http_get

REPORT_DIR = Path("reports/data_audit/weather_pilot")
WEATHER_REPORT_DIR = Path("reports/data_audit/weather")
WIND = ["wind_speed_10m", "wind_speed_100m"]
RADIATION = ["shortwave_radiation", "direct_radiation"]
SOLAR_LOCATIONS = ["konya", "sanliurfa"]
# Radiation is the mean of the preceding hour (Open-Meteo); the EPIAS hour label convention is
# not verified, so both alignments are reported: "same" pairs radiation at t with generation at
# t, "next" pairs the radiation labelled t+1 (the mean over t..t+1) with generation at t.
ALIGNMENTS = {"same": 0, "next": -1}


def delivery_table(df: pd.DataFrame, kind: str, month: str) -> pd.DataFrame:
    """Rows of each delivery day taken from the run that belongs to that day."""
    parts = []
    for day in delivery_days(month):
        run = run_time(day, kind).strftime("%Y-%m-%dT%H:%M")
        part = delivery_rows(df[df["run_utc"] == run], day)
        part.insert(1, "delivery_day", str(day.date()))
        parts.append(part)
    out = pd.concat(parts, ignore_index=True)
    out["lead_hours"] = ((out["date"].dt.tz_convert("UTC")
                          - pd.to_datetime(out["run_utc"]).dt.tz_localize("UTC"))
                         / pd.Timedelta(hours=1)).astype(int)
    return out


def checks(table: pd.DataFrame, kind: str, units: dict[str, str]) -> list[dict]:
    rows = [
        {"kind": kind, "check": "rows", "value": len(table)},
        {"kind": kind, "check": "delivery days", "value": table["delivery_day"].nunique()},
        {"kind": kind, "check": "day-locations with 24 rows",
         "value": int((table.groupby(["delivery_day", "location"]).size() == 24).sum())},
        {"kind": kind, "check": "local hours per day-location equal 0..23",
         "value": bool(table.groupby(["delivery_day", "location"])["date"]
                       .apply(lambda s: sorted(s.dt.hour) == list(range(24))).all())},
        {"kind": kind, "check": "date offset", "value": ",".join(
            sorted(set(table["date"].map(lambda t: t.strftime("%z")))))},
        {"kind": kind, "check": "lead hours min..max",
         "value": f"{table['lead_hours'].min()}..{table['lead_hours'].max()}"},
    ]
    for var in VARIABLES:
        rows.append({"kind": kind, "check": f"NaN share {var}",
                     "value": round(float(table[var].isna().mean()), 4)})
        rows.append({"kind": kind, "check": f"unit {var}", "value": units.get(var)})
    return rows


def fetch_era5(month: str, out_dir: Path = OUT_DIR, network: bool = True) -> pd.DataFrame:
    """ERA5 for the local month (UTC window), all locations, wind in m/s. Cached on disk."""
    path = out_dir / f"era5_{month}.csv"
    if not path.exists() and not network:
        raise FileNotFoundError(f"{path} missing and network use is off")
    if not path.exists():
        days = delivery_days(month)
        first = (days[0] - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        url = build_url(ARCHIVE, coords(list(LOCATIONS)) | {
            "start_date": first, "end_date": days[-1].strftime("%Y-%m-%d"),
            "hourly": WIND, "models": "era5", "timezone": "GMT", "wind_speed_unit": "ms"})
        resp = http_get(url)
        if resp.error:
            raise RuntimeError(resp.error)
        frames = []
        for name, item in zip(LOCATIONS, resp.body, strict=True):
            df = pd.DataFrame(item["hourly"]).rename(columns={"time": "time_utc"})
            df.insert(0, "location", name)
            frames.append(df)
        pd.concat(frames).to_csv(path, index=False)
        units = {k: v for k, v in resp.body[0]["hourly_units"].items() if k != "time"}
        path.with_suffix(".units.json").write_text(json.dumps(units), encoding="utf-8")
    era5 = pd.read_csv(path)
    era5["date"] = pd.to_datetime(era5["time_utc"]).dt.tz_localize("UTC").dt.tz_convert(TZ)
    return era5


def correlations(tables: dict[str, pd.DataFrame], era5: pd.DataFrame,
                 gen: pd.Series) -> pd.DataFrame:
    rows = []
    for kind, table in tables.items():
        for loc in LOCATIONS:
            fc = table[table["location"] == loc].set_index("date")
            ref = era5[era5["location"] == loc].set_index("date")
            for var in WIND:
                both = pd.concat([fc[var].rename("fc"), ref[var].rename("era5")],
                                 axis=1, join="inner").dropna()
                rows.append({"kind": kind, "location": loc, "pair": f"forecast vs ERA5 {var}",
                             "hours": len(both), "corr": both["fc"].corr(both["era5"]),
                             "mean_a": both["fc"].mean(), "mean_b": both["era5"].mean()})
            both = pd.concat([fc["wind_speed_100m"].rename("fc"), gen.rename("gen")],
                             axis=1, join="inner").dropna()
            rows.append({"kind": kind, "location": loc,
                         "pair": "forecast wind_speed_100m vs rt-gen wind",
                         "hours": len(both), "corr": both["fc"].corr(both["gen"]),
                         "mean_a": both["fc"].mean(), "mean_b": both["gen"].mean()})
    for loc in LOCATIONS:
        ref = era5[era5["location"] == loc].set_index("date")
        both = pd.concat([ref["wind_speed_100m"].rename("era5"), gen.rename("gen")],
                         axis=1, join="inner").dropna()
        rows.append({"kind": "era5", "location": loc,
                     "pair": "ERA5 wind_speed_100m vs rt-gen wind (reference)",
                     "hours": len(both), "corr": both["era5"].corr(both["gen"]),
                     "mean_a": both["era5"].mean(), "mean_b": both["gen"].mean()})
    return pd.DataFrame(rows)


def solar_correlations(tables: dict[str, pd.DataFrame], targets: pd.DataFrame,
                       daytime: pd.Series) -> pd.DataFrame:
    """Hourly correlation of forecast radiation with uevm and rt-gen solar, daytime hours only.

    `targets` has columns sun_uevm and sun_rt; `daytime` is a boolean Series on the same index.
    Rows for each solar location and for the mean of the solar locations.
    """
    rows = []
    for kind, table in tables.items():
        per_loc = {loc: table[table["location"] == loc].set_index("date")[RADIATION]
                   for loc in SOLAR_LOCATIONS}
        per_loc["mean_konya_sanliurfa"] = sum(per_loc.values()) / len(SOLAR_LOCATIONS)
        for loc, rad in per_loc.items():
            for align, shift in ALIGNMENTS.items():
                shifted = rad.shift(shift, freq="h") if shift else rad
                for var in RADIATION:
                    for target in ("sun_uevm", "sun_rt"):
                        both = pd.concat([shifted[var].rename("fc"),
                                          targets[target].rename("gen")],
                                         axis=1, join="inner")
                        both = both[daytime.reindex(both.index, fill_value=False)].dropna()
                        rows.append({
                            "kind": kind, "location": loc, "alignment": align,
                            "variable": var, "target": target, "hours": len(both),
                            "corr": both["fc"].corr(both["gen"]),
                            "mean_forecast": both["fc"].mean(), "mean_target": both["gen"].mean(),
                        })
    return pd.DataFrame(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--month", default="2025-03")
    parser.add_argument("--offline", action="store_true",
                        help="use only files on disk (no network call)")
    args = parser.parse_args(argv)
    month = args.month
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    WEATHER_REPORT_DIR.mkdir(parents=True, exist_ok=True)

    tables, check_rows = {}, []
    for kind in KINDS:
        path = raw_path(OUT_DIR, kind, month)
        units = json.loads(path.with_suffix(".units.json").read_text(encoding="utf-8"))
        tables[kind] = delivery_table(pd.read_csv(path), kind, month)
        check_rows += checks(tables[kind], kind, units)
    era5 = fetch_era5(month, network=not args.offline)
    master = pd.read_parquet(MASTER_PATH, columns=["wind_rt", "sun_rt", "sun_uevm"])
    master = master[master.index.strftime("%Y-%m") == month]
    gen = master["wind_rt"]

    wind = correlations(tables, era5, gen)
    solar = solar_correlations(tables, master[["sun_uevm", "sun_rt"]],
                               daytime_mask(master["sun_rt"]))
    wind.to_csv(WEATHER_REPORT_DIR / f"wind_correlations_{month}.csv", index=False,
                float_format="%.4f")
    solar.to_csv(WEATHER_REPORT_DIR / f"solar_correlations_{month}.csv", index=False,
                 float_format="%.4f")
    out = {"pilot_checks": pd.DataFrame(check_rows), "pilot_correlations": wind,
           "solar_correlations": solar}
    with pd.option_context("display.width", 200, "display.max_rows", 200):
        for name, table in out.items():
            table.to_csv(REPORT_DIR / f"{name}_{month}.csv", index=False, float_format="%.4f")
            print(f"\n== {name}\n{table.to_string(index=False, float_format=lambda v: f'{v:.3f}')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
