"""Hour alignment between weather forecasts and generation. No network, raw files only read.

Usage:
    python -m src.data.weather_alignment

Shift convention: shift +k pairs generation at local hour t with the forecast value labelled
t - k (the forecast is taken k hours earlier). k = 0 is the pilot alignment "same"; k = -1
pairs generation at t with the value labelled t + 1 and is the pilot alignment "next"
(src/data/weather_pilot.py). The shifted value always comes from the SAME run as the
delivery hour (each run covers 72 hours), never from the run of a neighbouring day.

Data: both run kinds separately, 2024-03 to 2026-09, delivery rows only; known gap days
(reports/data_audit/weather_known_gaps.csv, D-26, D-27) and the ERA5 pilot are excluded.
Targets: wind_rt (rt-gen wind) and sun_uevm (uevm solar, daytime hours of D-20 only).
Solar features: shortwave and direct radiation, and cloud cover (expected negative correlation).
Outputs (reports/data_audit/weather/): hour_alignment.csv, hour_alignment_best.csv,
hour_alignment_notes.txt. The best shift is reported, not chosen (D-28 is a proposal).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.data import fetch_weather as fw
from src.data.audit_kgup_eak import daytime_mask
from src.data.build_master import OUT_PATH as MASTER_PATH

OUT_DIR = Path("reports/data_audit/weather")
SHIFTS = (-2, -1, 0, 1, 2)
PILOT_NAME = {0: "same", -1: "next"}
WIND_3 = ["canakkale", "izmir", "balikesir"]
WIND_4 = WIND_3 + ["hatay"]
SOLAR_2 = ["konya", "sanliurfa"]
# (target, feature column, transform, location groups)
SETUPS = [
    ("wind_rt", "wind_speed_100m", "speed", WIND_4),
    ("wind_rt", "wind_speed_100m", "speed_cubed", WIND_4),
    ("sun_uevm", "shortwave_radiation", "value", SOLAR_2),
    ("sun_uevm", "direct_radiation", "value", SOLAR_2),
    ("sun_uevm", "cloud_cover", "value", SOLAR_2),
]
# Expected sign of the correlation; the best shift maximises sign * corr (more cloud, less sun).
SIGN = {"cloud_cover": -1}
GROUPS = {"mean_wind_3": WIND_3, "mean_wind_4": WIND_4, "mean_solar_2": SOLAR_2}
NOTE = ("Shift +k pairs generation at local hour t with the forecast labelled t-k, taken from "
        "the same run. k=0 is the pilot alignment 'same'; k=-1 (forecast labelled t+1 paired "
        "with generation at t) is the pilot alignment 'next'. EPIAS hour labels are not "
        "verified (start or end of the hour); Open-Meteo radiation is the mean over the "
        "preceding hour (documentation, not verified here). For cloud_cover the best shift is "
        "the one with the most negative correlation (expected_sign = -1).")


def load_runs(raw_dir: Path, kind: str, gaps: pd.DataFrame,
              until: str | None = None) -> pd.DataFrame:
    """All rows of the single-runs files of `kind` without the known gap days.
    Adds tz-aware `t` (UTC), `run` (UTC) and `delivery_day` ('YYYY-MM-DD').
    With `until` ('YYYY-MM'), files of later delivery months are not read."""
    paths = sorted(raw_dir.glob(f"single_runs_{kind}_*.csv"))
    if until is not None:
        paths = [p for p in paths if p.stem.rsplit("_", 1)[-1] <= until]
    frames = [pd.read_csv(p) for p in paths]
    runs = pd.concat(frames, ignore_index=True)
    runs["t"] = pd.to_datetime(runs["time_utc"]).dt.tz_localize("UTC")
    runs["run"] = pd.to_datetime(runs["run_utc"]).dt.tz_localize("UTC")
    days_before, _ = fw.KINDS[kind]
    runs["delivery_day"] = (runs["run"].dt.tz_localize(None).dt.normalize()
                            + pd.Timedelta(days=days_before)).dt.strftime("%Y-%m-%d")
    skip = fw.known_gap_days(gaps, kind, permanent_only=False)
    return runs[~runs["delivery_day"].isin(skip)].reset_index(drop=True)


def shifted_delivery(runs: pd.DataFrame, var: str, k: int) -> pd.DataFrame:
    """Wide table (local delivery hour x location) of `var` taken at t - k from the same run."""
    local = runs["t"].dt.tz_convert(fw.TZ)
    keys = runs.loc[local.dt.strftime("%Y-%m-%d") == runs["delivery_day"],
                    ["run_utc", "location", "t"]]
    values = runs[["run_utc", "location", "t", var]].assign(t=runs["t"] + pd.Timedelta(hours=k))
    out = keys.merge(values, on=["run_utc", "location", "t"], how="left")
    out["date"] = out["t"].dt.tz_convert(fw.TZ)
    return out.pivot(index="date", columns="location", values=var).sort_index()


def correlations(wide: pd.DataFrame, target: pd.Series, mask: pd.Series | None,
                 transform: str, locations: list[str]) -> list[dict[str, object]]:
    """Correlation per location and per group mean, overall and per year."""
    x = wide ** 3 if transform == "speed_cubed" else wide
    cols = {loc: x[loc] for loc in locations if loc in x}
    for name, members in GROUPS.items():
        if set(members) <= set(locations):
            cols[name] = x[members].mean(axis=1, skipna=False)
    rows = []
    for name, s in cols.items():
        both = pd.concat([s.rename("fc"), target.rename("y")], axis=1, join="inner").dropna()
        if mask is not None:
            both = both[mask.reindex(both.index, fill_value=False)]
        for year, g in [("all", both), *both.groupby(both.index.year)]:
            rows.append({"location": name, "year": str(year), "hours": len(g),
                         "corr": g["fc"].corr(g["y"]) if len(g) > 2 else float("nan")})
    return rows


def alignment(master: pd.DataFrame, raw_dir: Path = fw.OUT_DIR,
              gaps_path: Path = fw.KNOWN_GAPS_PATH) -> pd.DataFrame:
    gaps = fw.load_known_gaps(gaps_path)
    day = daytime_mask(master["sun_rt"])
    rows = []
    for kind in fw.KINDS:
        runs = load_runs(raw_dir, kind, gaps)
        for target, var, transform, locs in SETUPS:
            mask = day if target == "sun_uevm" else None
            for k in SHIFTS:
                wide = shifted_delivery(runs, var, k)
                for r in correlations(wide, master[target], mask, transform, locs):
                    rows.append({"kind": kind, "target": target, "feature": var,
                                 "transform": transform, "shift_k": k,
                                 "pilot_name": PILOT_NAME.get(k, ""), **r})
    return pd.DataFrame(rows)


def best_shift(table: pd.DataFrame) -> pd.DataFrame:
    """Per kind, target, feature, transform, location and year: the shift with the highest
    sign * correlation and its gain over k = 0 (reported, not chosen)."""
    keys = ["kind", "target", "feature", "transform", "location", "year"]
    rows = []
    for key, g in table.groupby(keys, sort=False):
        g = g.set_index("shift_k")
        sign = SIGN.get(key[2], 1)
        k = int((sign * g["corr"]).idxmax())
        rows.append(dict(zip(keys, key, strict=True)) | {
            "hours": int(g.loc[0, "hours"]), "expected_sign": sign, "best_shift_k": k,
            "best_pilot_name": PILOT_NAME.get(k, ""), "corr_best": g.loc[k, "corr"],
            "corr_k0": g.loc[0, "corr"], "corr_k_minus1": g.loc[-1, "corr"],
            "gain_best_over_k0": sign * (g.loc[k, "corr"] - g.loc[0, "corr"])})
    return pd.DataFrame(rows)


def main() -> int:
    master = pd.read_parquet(MASTER_PATH)
    table = alignment(master)
    best = best_shift(table)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUT_DIR / "hour_alignment.csv", index=False, float_format="%.5f")
    best.to_csv(OUT_DIR / "hour_alignment_best.csv", index=False, float_format="%.5f")
    (OUT_DIR / "hour_alignment_notes.txt").write_text(NOTE + "\n", encoding="utf-8")
    with pd.option_context("display.width", 250, "display.max_rows", 500):
        print(best.to_string(index=False, float_format=lambda v: f"{v:.4f}"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
