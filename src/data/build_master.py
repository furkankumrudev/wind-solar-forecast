"""Build the hourly master table from the raw monthly EPIAS files.

Usage:
    python -m src.data.build_master

Input: data/raw/{service}_{YYYY-MM}.csv and reports/data_audit/fetch_log.csv (D-17).
Output: data/processed/hourly_master.parquet and reports/data_audit/master_checks.csv.

Rules:
- Continuous tz-aware hourly index (Europe/Istanbul) from 2020-01-01 00:00 to the last hour
  present in any source. Sources are joined on the `date` column only (D-06).
- Nothing is filled (D-07). Every value column `c` gets a boolean flag `missing_c`.
- `kgup_sun` is delivered as 0 in the months where kgup has no solar (SOLAR_GAP_MONTHS). In
  the master table those zeros are set to NaN (not reported is not zero output). Raw files
  are unchanged. `eak_sun` is already empty in the same months.
- A file is used if its latest status in the fetch log is valid. A file logged as `invalid`
  is used only if its sole problem is missing rows (no duplicates, no dates outside the
  month); the missing hours stay NaN. Example: lep 2026-05 (2026-05-12 missing).
- Ex-post cost columns are computed but have role `ex_post` and are never features (D-09).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.data.fetch_epias import (
    DEFAULT_LOG_PATH,
    DEFAULT_OUT_DIR,
    TZ,
    month_range,
    raw_path,
    validate_hourly,
)

OUT_PATH = Path("data/processed/hourly_master.parquet")
DICTIONARY_PATH = Path("docs/DATA_DICTIONARY.md")
CHECKS_PATH = Path("reports/data_audit/master_checks.csv")
START = pd.Timestamp("2020-01-01 00:00", tz=TZ)
VALID = {"ok", "skipped_valid"}

# Raw column -> master column, per short service name. Raw columns not listed are dropped
# (time/hour text columns; the `date` column is the join key).
_KGUP_EAK = {
    "toplam": "total", "dogalgaz": "natural_gas", "ruzgar": "wind", "linyit": "lignite",
    "tasKomur": "stone_coal", "ithalKomur": "import_coal", "fuelOil": "fuel_oil",
    "jeotermal": "geothermal", "barajli": "dammed_hydro", "nafta": "naphtha",
    "biokutle": "biomass", "akarsu": "river", "gunes": "sun", "diger": "other",
}
RENAME: dict[str, dict[str, str]] = {
    "gen": {k: f"{v}_rt" for k, v in {
        "total": "total", "naturalGas": "natural_gas", "dammedHydro": "dammed_hydro",
        "lignite": "lignite", "river": "river", "importCoal": "import_coal", "wind": "wind",
        "sun": "sun", "fueloil": "fuel_oil", "geothermal": "geothermal",
        "asphaltiteCoal": "asphaltite_coal", "blackCoal": "black_coal", "biomass": "biomass",
        "naphta": "naphtha", "lng": "lng", "importExport": "import_export",
        "wasteheat": "waste_heat",
    }.items()},
    "uevm": {k: f"{v}_uevm" for k, v in {
        "total": "total", "naturalGas": "natural_gas", "dam": "dam", "lignite": "lignite",
        "river": "river", "importedCoal": "imported_coal", "sun": "sun", "wind": "wind",
        "fueloil": "fuel_oil", "geothermal": "geothermal", "asphaltite": "asphaltite",
        "stoneCoal": "stone_coal", "biomass": "biomass", "naphtha": "naphtha", "lng": "lng",
        "internationalImport": "international_import",
        "internationalExport": "international_export", "other": "other",
    }.items()},
    "mcp": {"price": "ptf", "priceUsd": "ptf_usd", "priceEur": "ptf_eur"},
    "imb": {"ptf": "ptf_imb", "smf": "smf", "positiveImbalance": "imb_price_pos",
            "negativeImbalance": "imb_price_neg", "systemStatus": "system_status"},
    "lep": {"lep": "load_plan"},
    "cons": {"consumption": "consumption"},
    "kgup": {k: f"kgup_{v}" for k, v in _KGUP_EAK.items()},
    "eak": {k: f"eak_{v}" for k, v in _KGUP_EAK.items()},
}
SERVICE_ORDER = ["gen", "uevm", "mcp", "imb", "lep", "cons", "kgup", "eak"]

SYSTEM_STATUS = {"Enerji Açığı": "energy_deficit", "Enerji Fazlası": "energy_surplus",
                 "Dengede": "balanced"}

EX_POST = ["ex_post_c_short", "ex_post_c_surplus", "ex_post_c_short_rel", "ex_post_c_surplus_rel"]

# Role of every service's columns. Only role "observed" may become a feature, and only with a
# lag that respects the forecast origin (D-21). "reference" and "exploratory" never do (D-18,
# D-19), "ex_post" never does (D-09).
SERVICE_ROLE = {"gen": "observed", "uevm": "observed", "mcp": "observed", "imb": "observed",
                "lep": "observed", "cons": "observed", "kgup": "reference",
                "eak": "exploratory"}

# Known row gaps (hours with no row in the source), documented in DATA_NOTES.
DOCUMENTED_ROW_GAPS: dict[str, list[tuple[str, str]]] = {
    "lep": [("2026-05-12 00:00", "2026-05-12 23:00")],
    "uevm": [("2026-09-01 00:00", "2026-09-30 23:00")],
}
# Known value gaps: solar of kgup (all zero, kept as delivered) and eak (empty) by month.
SOLAR_GAP_MONTHS = month_range("2020-01", "2022-12") + month_range("2023-10", "2023-12")


SERVICE_KEY = {"gen": "rt-gen", "uevm": "uevm", "mcp": "mcp", "imb": "mcp-smp-imb",
               "lep": "load-plan", "cons": "rt-cons", "kgup": "kgup", "eak": "eak"}
SERVICE_TEXT = {
    "gen": "Real-time generation by source",
    "uevm": "Settlement-based injection quantity by source",
    "kgup": "Final daily production program (day-ahead schedule) by source. Reference only, "
            "never a feature (D-19)",
    "eak": "Available installed capacity by source. Exploratory only (D-18)",
}
DESCRIPTIONS = {
    "ptf": "Day-ahead market clearing price (PTF)",
    "ptf_usd": "Day-ahead market clearing price in USD",
    "ptf_eur": "Day-ahead market clearing price in EUR",
    "ptf_imb": "PTF as delivered in the imbalance price table (equal to `ptf` in all hours)",
    "smf": "System marginal price (SMF)",
    "imb_price_pos": "Positive imbalance price (paid for surplus)",
    "imb_price_neg": "Negative imbalance price (charged for shortfall)",
    "system_status": "System direction: energy_deficit, energy_surplus, balanced",
    "load_plan": "Day-ahead load plan (demand forecast); publication time not verified",
    "consumption": "Real-time consumption",
    "ex_post_c_short": "imb_price_neg - ptf_imb: cost per MWh produced below the bid. EX POST, "
                       "NEVER A FEATURE (D-09)",
    "ex_post_c_surplus": "ptf_imb - imb_price_pos: cost per MWh produced above the bid. EX POST, "
                         "NEVER A FEATURE (D-09)",
    "ex_post_c_short_rel": "ex_post_c_short / ptf_imb, NaN where ptf_imb <= 0. Relative cost, "
                           "comparable across years (nominal TL is not). EX POST, NEVER A FEATURE",
    "ex_post_c_surplus_rel": "ex_post_c_surplus / ptf_imb, NaN where ptf_imb <= 0. Relative cost, "
                             "comparable across years (nominal TL is not). EX POST, NEVER A "
                             "FEATURE",
}
UNITS = {"ptf": "TL/MWh", "ptf_usd": "USD/MWh", "ptf_eur": "EUR/MWh", "ptf_imb": "TL/MWh",
         "smf": "TL/MWh", "imb_price_pos": "TL/MWh", "imb_price_neg": "TL/MWh",
         "system_status": "-", "ex_post_c_short": "TL/MWh", "ex_post_c_surplus": "TL/MWh",
         "ex_post_c_short_rel": "- (ratio)", "ex_post_c_surplus_rel": "- (ratio)"}


def column_role(col: str) -> str:
    if col in EX_POST:
        return "ex_post"
    if col.startswith("missing_"):
        return "flag"
    for service, mapping in RENAME.items():
        if col in mapping.values():
            return SERVICE_ROLE[service]
    raise KeyError(col)


def feature_candidates(columns: list[str]) -> list[str]:
    """Columns that may be used as (lagged) model features."""
    return [c for c in columns if column_role(c) == "observed"]


# ---------------------------------------------------------------- loading


def usable_months(service: str, log_path: Path, raw_dir: Path) -> list[str]:
    """Months whose file may be used: latest status valid, or invalid with only missing rows."""
    log = pd.read_csv(log_path, dtype={"month": str})
    last = log[log["service"] == service].groupby("month").tail(1)
    months = []
    for month, status in zip(last["month"], last["status"], strict=True):
        if status in VALID:
            months.append(month)
        elif status == "invalid":
            df = pd.read_csv(raw_path(raw_dir, service, month))
            problems = validate_hourly(df, month)
            if all(p.startswith("rows ") for p in problems) and len(df) > 0:
                months.append(month)
    return sorted(months)


def load_service(service: str, raw_dir: Path = DEFAULT_OUT_DIR,
                 log_path: Path = DEFAULT_LOG_PATH) -> pd.DataFrame:
    mapping = RENAME[service]
    frames = []
    for month in usable_months(service, log_path, raw_dir):
        df = pd.read_csv(raw_path(raw_dir, service, month))
        out = df[list(mapping)].rename(columns=mapping)
        out.index = pd.DatetimeIndex(pd.to_datetime(df["date"])).tz_convert(TZ)
        frames.append(out)
    data = pd.concat(frames).sort_index()
    if data.index.duplicated().any():
        raise ValueError(f"{service}: duplicated timestamps")
    return data


# ---------------------------------------------------------------- building


def build(sources: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Join sources on a continuous hourly index, add ex-post costs and missing flags."""
    end = max(df.index.max() for df in sources.values())
    index = pd.date_range(START, end, freq="h", name="date")
    master = pd.concat([sources[s].reindex(index) for s in SERVICE_ORDER if s in sources],
                       axis=1)

    if "kgup_sun" in master:
        gap = master.index.strftime("%Y-%m").isin(SOLAR_GAP_MONTHS)
        if master.loc[gap, "kgup_sun"].fillna(0).ne(0).any():
            raise ValueError("kgup_sun is non-zero inside a documented solar gap month")
        master.loc[gap, "kgup_sun"] = np.nan

    if "system_status" in master:
        raw = master["system_status"]
        mapped = raw.map(SYSTEM_STATUS)
        unknown = raw.notna() & mapped.isna()
        if unknown.any():
            raise ValueError(f"unknown system_status values: {sorted(raw[unknown].unique())}")
        master["system_status"] = mapped

    if {"imb_price_neg", "imb_price_pos", "ptf_imb"} <= set(master):
        # Prices of the same table (mcp-smp-imb) are used; ptf_imb equals ptf (master_checks).
        master["ex_post_c_short"] = master["imb_price_neg"] - master["ptf_imb"]
        master["ex_post_c_surplus"] = master["ptf_imb"] - master["imb_price_pos"]
        # Nominal TL costs are not comparable across years; relative to PTF they are.
        ptf_pos = master["ptf_imb"].where(master["ptf_imb"] > 0)
        master["ex_post_c_short_rel"] = master["ex_post_c_short"] / ptf_pos
        master["ex_post_c_surplus_rel"] = master["ex_post_c_surplus"] / ptf_pos

    values = list(master.columns)
    flags = pd.DataFrame({f"missing_{c}": master[c].isna() for c in values}, index=index)
    return pd.concat([master, flags], axis=1)


def expected_missing(index: pd.DatetimeIndex, service: str) -> pd.Series:
    """True for hours with a documented row gap in `service`."""
    out = pd.Series(False, index=index)
    for start, end in DOCUMENTED_ROW_GAPS.get(service, []):
        out[(index >= pd.Timestamp(start, tz=TZ)) & (index <= pd.Timestamp(end, tz=TZ))] = True
    return out


def check(master: pd.DataFrame) -> pd.DataFrame:
    """Integrity checks. Each row: check, value, passed."""
    idx = master.index
    rows = [
        ("index tz is Europe/Istanbul", str(idx.tz), str(idx.tz) == TZ),
        ("index has no duplicates", int(idx.duplicated().sum()), not idx.duplicated().any()),
        ("index is continuous hourly",
         int((pd.Series(idx).diff().dropna() != pd.Timedelta(hours=1)).sum()),
         bool((pd.Series(idx).diff().dropna() == pd.Timedelta(hours=1)).all())),
        ("index starts at 2020-01-01 00:00", str(idx.min()), idx.min() == START),
    ]
    months = idx.strftime("%Y-%m")
    per_month = pd.Series(1, index=idx).groupby(months).size()
    expected = {m: int((pd.Timestamp(f"{m}-01") + pd.offsets.MonthBegin(1)
                        - pd.Timestamp(f"{m}-01")) / pd.Timedelta(hours=1)) for m in per_month.index}
    bad = [m for m, n in per_month.items() if n != expected[m] and m != months[-1]]
    rows.append(("hours per month equal expected (all complete months)", len(bad), not bad))

    # Row gaps per service: one column per service with all-NaN source columns.
    for service in SERVICE_ORDER:
        cols = [c for c in RENAME[service].values() if c in master]
        if not cols:
            continue
        absent = master[cols].isna().all(axis=1)
        undocumented = absent & ~expected_missing(idx, service)
        rows.append((f"{service}: hours without a row", int(absent.sum()), True))
        rows.append((f"{service}: undocumented missing hours", int(undocumented.sum()),
                     not undocumented.any()))

    if {"ptf", "ptf_imb"} <= set(master):
        both = master[["ptf", "ptf_imb"]].dropna()
        diff = int((both["ptf"] - both["ptf_imb"]).abs().gt(0.005).sum())
        rows.append(("mcp price == imb ptf (hours compared)", len(both), True))
        rows.append(("mcp price != imb ptf (hours, tol 0.005)", diff, diff == 0))

    in_gap = months.isin(SOLAR_GAP_MONTHS)
    for col in ("kgup_sun", "eak_sun"):
        if col in master:
            nan = master[col].isna()
            rows.append((f"{col}: hours with a value inside documented solar gap months",
                         int((~nan & in_gap).sum()), not (~nan & in_gap).any()))
            outside = nan & ~in_gap & ~expected_missing(idx, col.split("_")[0])
            rows.append((f"{col}: NaN hours outside documented gaps", int(outside.sum()),
                         not outside.any()))
    return pd.DataFrame(rows, columns=["check", "value", "passed"])


def dictionary_markdown(columns: list[str]) -> str:
    """Data dictionary of the master table (generated, do not edit by hand)."""
    lines = [
        "# DATA_DICTIONARY",
        "",
        "Generated by `python -m src.data.build_master` from `src/data/build_master.py`. Do not",
        "edit by hand. Table: `data/processed/hourly_master.parquet`, index `date` (hourly,",
        "tz-aware Europe/Istanbul, continuous from 2020-01-01 00:00).",
        "",
        "- **Units are not verified.** Generation, consumption and plan columns are assumed to be",
        "  MWh per hour (equal to average MW); prices are as delivered.",
        "- Missing values are never filled. Each value column `c` has a boolean flag `missing_c`",
        "  (not listed below), true where `c` is NaN.",
        "- Role: `observed` may be used as a feature only with a lag that respects the forecast",
        "  origin (D-21); `reference` (kgup) and `exploratory` (eak) are never features;",
        "  `ex_post` is never a feature.",
        "- `kgup_sun` is NaN in 2020-01 to 2022-12 and 2023-10 to 2023-12 (delivered as 0,",
        "  meaning not reported); `eak_sun` is empty in the same months.",
        "- Nominal TL costs are not comparable across years (price level changes). Compare",
        "  years with the relative columns `ex_post_c_*_rel` (cost / PTF) or in EUR.",
        "",
        "| Column | Source service | Role | Unit (not verified) | Description |",
        "|---|---|---|---|---|",
    ]
    for col in columns:
        if col.startswith("missing_"):
            continue
        if col in EX_POST:
            service, desc, unit = "derived from mcp-smp-imb", DESCRIPTIONS[col], UNITS[col]
        else:
            short = next(s for s, m in RENAME.items() if col in m.values())
            raw = next(k for k, v in RENAME[short].items() if v == col)
            service = f"`{SERVICE_KEY[short]}` (`{raw}`)"
            if short in SERVICE_TEXT:
                desc = f"{SERVICE_TEXT[short]}: {raw}"
                unit = "MW" if short == "eak" else "MWh per hour"
            else:
                desc = DESCRIPTIONS[col]
                unit = UNITS.get(col, "MWh per hour")
        lines.append(f"| `{col}` | {service} | {column_role(col)} | {unit} | {desc} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    sources = {s: load_service(s) for s in SERVICE_ORDER}
    master = build(sources)
    checks = check(master)
    CHECKS_PATH.parent.mkdir(parents=True, exist_ok=True)
    checks.to_csv(CHECKS_PATH, index=False)
    print(checks.to_string(index=False))
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    master.to_parquet(OUT_PATH)
    DICTIONARY_PATH.write_text(dictionary_markdown(list(master.columns)), encoding="utf-8")
    n_values = int((~master.columns.str.startswith("missing_")).sum())
    print(f"\n{OUT_PATH}: {len(master)} rows, {n_values} value columns, "
          f"{master.index.min()} .. {master.index.max()}")
    return 0 if bool(checks["passed"].all()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
