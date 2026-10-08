"""Benchmark audit of kgup (day-ahead schedule) and eak (available capacity) against rt-gen/uevm.

Usage:
    python -m src.data.audit_kgup_eak

Reads raw monthly files from data/raw. Only files whose latest status in
reports/data_audit/fetch_log.csv is valid are used (D-17). Writes CSV tables to
reports/data_audit/kgup_eak/. Every number in DATA_NOTES about this audit comes from them.

Daytime rule for solar (an audit assumption, not a model decision): an hour of day h is
daytime in month m if the mean rt-gen solar at h in m is at least DAYTIME_SHARE of the
largest hourly mean in m. rt-gen is used because it is complete for every month.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.data.fetch_epias import DEFAULT_LOG_PATH, DEFAULT_OUT_DIR, TZ, raw_path

OUT_DIR = Path("reports/data_audit/kgup_eak")
DAYTIME_SHARE = 0.10
VALID = {"ok", "skipped_valid"}

# Column for wind and solar in each service.
COLUMNS: dict[str, dict[str, str]] = {
    "gen": {"wind": "wind", "sun": "sun"},
    "uevm": {"wind": "wind", "sun": "sun"},
    "kgup": {"wind": "ruzgar", "sun": "gunes"},
    "eak": {"wind": "ruzgar", "sun": "gunes"},
}


def valid_months(service: str, log_path: Path = DEFAULT_LOG_PATH) -> list[str]:
    """Months whose latest logged status is valid."""
    log = pd.read_csv(log_path, dtype={"month": str})
    last = log[log["service"] == service].groupby("month").tail(1)
    return sorted(last.loc[last["status"].isin(VALID), "month"])


def load(service: str, raw_dir: Path = DEFAULT_OUT_DIR,
         log_path: Path = DEFAULT_LOG_PATH) -> pd.DataFrame:
    """Hourly wind and solar of one service, indexed by tz-aware date."""
    cols = COLUMNS[service]
    frames = []
    for month in valid_months(service, log_path):
        df = pd.read_csv(raw_path(raw_dir, service, month))
        frames.append(pd.DataFrame({
            "date": pd.to_datetime(df["date"]).dt.tz_convert(TZ),
            f"{service}_wind": pd.to_numeric(df[cols["wind"]], errors="coerce"),
            f"{service}_sun": pd.to_numeric(df[cols["sun"]], errors="coerce"),
        }))
    return pd.concat(frames).set_index("date").sort_index()


def daytime_mask(sun: pd.Series, share: float = DAYTIME_SHARE) -> pd.Series:
    """True for hours of day whose monthly mean solar is at least `share` of the monthly peak."""
    month = sun.index.strftime("%Y-%m")
    hour = sun.index.hour
    profile = sun.groupby([month, hour]).transform("mean")
    peak = profile.groupby(month).transform("max")
    return profile >= share * peak


def compare(df: pd.DataFrame, est: str, ref: str) -> pd.DataFrame:
    """Per calendar year, on hours where both are present: hours, correlation, MAE, mean difference (est - ref), MAE / mean ref."""
    rows = []
    both = df[[est, ref]].dropna()
    for key, g in both.groupby(both.index.year):
        diff = g[est] - g[ref]
        mean_ref = g[ref].mean()
        rows.append({
            "year": key, "hours": len(g),
            "corr": g[est].corr(g[ref]),
            "mae": diff.abs().mean(),
            "mean_diff": diff.mean(),
            "mean_ref": mean_ref,
            "mae_over_mean_ref": diff.abs().mean() / mean_ref if mean_ref else np.nan,
        })
    return pd.DataFrame(rows)


def wind_benchmark(gen: pd.DataFrame, kgup: pd.DataFrame) -> pd.DataFrame:
    df = kgup.join(gen, how="inner")
    out = compare(df, "kgup_wind", "gen_wind")
    out.insert(1, "reference", "rt-gen")
    return out


def solar_months(kgup: pd.DataFrame) -> list[str]:
    """Months where kgup solar is not zero in every hour."""
    month = kgup.index.strftime("%Y-%m")
    nonzero = kgup["kgup_sun"].fillna(0).ne(0).groupby(month).any()
    return sorted(nonzero[nonzero].index)


def solar_benchmark(gen: pd.DataFrame, uevm: pd.DataFrame, kgup: pd.DataFrame) -> pd.DataFrame:
    df = kgup.join(gen, how="inner").join(uevm, how="left")
    df = df[df.index.strftime("%Y-%m").isin(solar_months(kgup))]
    df = df[daytime_mask(df["gen_sun"])]
    months = pd.Series(df.index.strftime("%Y-%m"), index=df.index).groupby(df.index.year)
    frames = []
    for ref, name in (("gen_sun", "rt-gen"), ("uevm_sun", "uevm")):
        out = compare(df, "kgup_sun", ref)
        out.insert(1, "reference", name)
        frames.append(out)
    out = pd.concat(frames, ignore_index=True)
    out.insert(2, "months", out["year"].map(months.nunique()))
    out.insert(3, "first_month", out["year"].map(months.min()))
    return out


def solar_monthly(gen: pd.DataFrame, uevm: pd.DataFrame, kgup: pd.DataFrame) -> pd.DataFrame:
    """Daytime monthly means of kgup, rt-gen and uevm solar and the ratios kgup / reference."""
    df = kgup.join(gen, how="inner").join(uevm, how="left")
    df = df[df.index.strftime("%Y-%m").isin(solar_months(kgup))]
    df = df[daytime_mask(df["gen_sun"])]
    out = df.groupby(df.index.strftime("%Y-%m"))[["kgup_sun", "gen_sun", "uevm_sun"]].mean()
    out["kgup_over_rtgen"] = out["kgup_sun"] / out["gen_sun"]
    out["kgup_over_uevm"] = out["kgup_sun"] / out["uevm_sun"]
    out.index.name = "month"
    return out.reset_index()


def eak_summary(gen: pd.DataFrame, eak: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Yearly coverage and solar NaN share; monthly and yearly eak wind / rt-gen wind ratios."""
    full = pd.date_range(gen.index.min(), gen.index.max(), freq="h")
    expected = pd.Series(1, index=full).groupby(full.year).size()
    years = eak.groupby(eak.index.year)
    coverage = pd.DataFrame({
        "expected_hours": expected,
        "hours_present": years.size(),
        "wind_nan_share": years["eak_wind"].apply(lambda s: s.isna().mean()),
        "sun_nan_share": years["eak_sun"].apply(lambda s: s.isna().mean()),
    }).fillna({"hours_present": 0})
    coverage["hours_present"] = coverage["hours_present"].astype(int)
    coverage.index.name = "year"

    df = eak.join(gen, how="inner")
    month = df.index.strftime("%Y-%m")
    monthly = df.groupby(month).agg(
        eak_wind_mean=("eak_wind", "mean"), gen_wind_mean=("gen_wind", "mean"),
        gen_wind_max=("gen_wind", "max"),
        share_hours_eak_above_gen=("eak_wind", lambda s: (s > df.loc[s.index, "gen_wind"]).mean()),
        eak_sun_nan_share=("eak_sun", lambda s: s.isna().mean()),
    )
    monthly["ratio_mean"] = monthly["eak_wind_mean"] / monthly["gen_wind_mean"]
    monthly["ratio_to_gen_max"] = monthly["eak_wind_mean"] / monthly["gen_wind_max"]
    monthly.index.name = "month"

    year = monthly.index.str[:4].astype(int)
    yearly = monthly.groupby(year).agg(
        months=("ratio_mean", "size"),
        share_hours_eak_above_gen_min=("share_hours_eak_above_gen", "min"),
        ratio_mean_min=("ratio_mean", "min"), ratio_mean_max=("ratio_mean", "max"),
        ratio_mean_std=("ratio_mean", "std"),
        ratio_to_gen_max_min=("ratio_to_gen_max", "min"),
        ratio_to_gen_max_max=("ratio_to_gen_max", "max"),
        eak_wind_mean_min=("eak_wind_mean", "min"), eak_wind_mean_max=("eak_wind_mean", "max"),
    )
    yearly.index.name = "year"
    return coverage.join(yearly).reset_index(), monthly.reset_index()


def first_dates(kgup: pd.DataFrame, eak: pd.DataFrame) -> pd.DataFrame:
    """First hour with non-zero kgup solar and with non-empty eak solar."""
    k = kgup.index[kgup["kgup_sun"].fillna(0).ne(0)]
    e = eak.index[eak["eak_sun"].notna()]
    return pd.DataFrame([
        {"item": "first hour with kgup solar != 0", "date": k.min() if len(k) else None},
        {"item": "first hour with eak solar not NaN", "date": e.min() if len(e) else None},
    ])


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    gen, uevm, kgup, eak = (load(s) for s in ("gen", "uevm", "kgup", "eak"))
    tables = {
        "kgup_wind_vs_rtgen_by_year": wind_benchmark(gen, kgup),
        "kgup_solar_daytime_by_year": solar_benchmark(gen, uevm, kgup),
        "kgup_solar_daytime_monthly": solar_monthly(gen, uevm, kgup),
        "first_solar_dates": first_dates(kgup, eak),
    }
    tables["eak_by_year"], tables["eak_wind_monthly"] = eak_summary(gen, eak)
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        for name, table in tables.items():
            table.to_csv(OUT_DIR / f"{name}.csv", index=False, float_format="%.4f")
            print(f"\n== {name}\n{table.to_string(index=False, float_format='%.3f')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
