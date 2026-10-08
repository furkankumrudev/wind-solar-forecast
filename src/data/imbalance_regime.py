"""Describe the 2026 imbalance price regime from the data only, and ex-post costs per year.

Usage:
    python -m src.data.imbalance_regime

No cause is inferred here. Outputs (reports/data_audit/imbalance_regime/):
- ratio_modes_by_month_status.csv: most frequent ratios imb_price_pos / min(ptf, smf) and
  imb_price_neg / max(ptf, smf) per month (2025-10 to 2026-09) and system status.
- fixed_values_2026.csv: hours of 2026 at the repeated fixed prices (e.g. -106, 3,784.2), with
  ptf and smf in those hours.
- first_break.csv: hours around the first hour where the 0.97 / 1.03 rule fails.
- cost_stats_by_year.csv: mean, median, 5 percent trimmed mean, 95th percentile of ex-post
  costs per year, in TL, relative to PTF and in EUR.
- cost_extremes_2026.csv: how much the 2026 means depend on the largest hours.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.data.build_master import OUT_PATH as MASTER_PATH
from src.data.check_imbalance_rule import TOL, rule_table

OUT_DIR = Path("reports/data_audit/imbalance_regime")
PRICES = ["ptf_imb", "smf", "imb_price_pos", "imb_price_neg"]
TRIM = 0.05  # cut 5 percent of hours in each tail for the trimmed mean
# Fixed values seen in rule_unexplained_values_2026.csv (DATA_NOTES 10.2).
FIXED_VALUES = {"imb_price_pos": [-106.0, -103.0],
                "imb_price_neg": [154.5, 159.0, 3677.1, 3784.2, 4866.75, 5008.5]}


def prices(df: pd.DataFrame) -> pd.DataFrame:
    return df.dropna(subset=PRICES + ["system_status"])


def ratios(d: pd.DataFrame) -> pd.DataFrame:
    """Observed ratios; NaN where the base price is 0 (ratio undefined)."""
    lo = d[["ptf_imb", "smf"]].min(axis=1)
    hi = d[["ptf_imb", "smf"]].max(axis=1)
    return pd.DataFrame({
        "pos": d["imb_price_pos"] / lo.where(lo != 0),
        "neg": d["imb_price_neg"] / hi.where(hi != 0),
    }, index=d.index)


def ratio_modes(df: pd.DataFrame, start: str = "2025-10", end: str = "2026-09",
                top: int = 3) -> pd.DataFrame:
    """Per month, system status and price: the `top` most frequent ratios and their shares."""
    d = prices(df).loc[start:end]
    r = ratios(d).round(4)
    rows = []
    for (month, status), idx in d.groupby([d.index.strftime("%Y-%m"), "system_status"]).groups.items():
        for side in ("pos", "neg"):
            s = r.loc[idx, side]
            counts = s.value_counts()
            for rank, (value, n) in enumerate(counts.head(top).items(), start=1):
                rows.append({"month": month, "system_status": status, "price": side,
                             "rank": rank, "ratio": value, "hours": int(n),
                             "share": n / len(s), "hours_in_group": len(s),
                             "hours_ratio_undefined": int(s.isna().sum())})
    return pd.DataFrame(rows)


def fixed_values(df: pd.DataFrame, year: str = "2026") -> pd.DataFrame:
    """Hours at each fixed value: when, how many, and ptf / smf in those hours."""
    d = prices(df).loc[year]
    year_max = {c: d[c].max() for c in ("ptf_imb", "smf")}
    rows = []
    for col, values in FIXED_VALUES.items():
        for value in values:
            h = d[(d[col] - value).abs() <= TOL]
            if h.empty:
                continue
            hours_of_day = h.index.hour.value_counts()
            rows.append({
                "price": col, "value": value, "hours": len(h),
                "first": h.index.min(), "last": h.index.max(),
                "months": ",".join(sorted(set(h.index.strftime("%Y-%m")))),
                "status_mode": h["system_status"].mode().iat[0],
                "status_mode_share": (h["system_status"] == h["system_status"].mode().iat[0]).mean(),
                "ptf_min": h["ptf_imb"].min(), "ptf_median": h["ptf_imb"].median(),
                "ptf_max": h["ptf_imb"].max(),
                "smf_min": h["smf"].min(), "smf_median": h["smf"].median(),
                "smf_max": h["smf"].max(),
                "share_ptf_zero": (h["ptf_imb"] == 0).mean(),
                "share_smf_zero": (h["smf"] == 0).mean(),
                "share_ptf_at_year_max": (h["ptf_imb"] == year_max["ptf_imb"]).mean(),
                "share_smf_at_year_max": (h["smf"] == year_max["smf"]).mean(),
                "year_max_ptf": year_max["ptf_imb"], "year_max_smf": year_max["smf"],
                "value_div_1.03": value / 1.03, "value_div_1.06": value / 1.06,
                "value_div_0.97": value / 0.97, "value_div_0.94": value / 0.94,
                "top_hours_of_day": ",".join(f"{k}:{v}" for k, v in
                                             hours_of_day.head(5).items()),
            })
    return pd.DataFrame(rows)


def first_break(df: pd.DataFrame, before: int = 3, after: int = 3) -> pd.DataFrame:
    """Hours around the first hour where the 0.97 / 1.03 rule fails, and the last hold."""
    rule = rule_table(df)
    failed = rule.index[~rule["both_hold"]]
    if len(failed) == 0:
        return pd.DataFrame()
    first = failed[0]
    pos = rule.index.get_loc(first)
    window = rule.index[max(pos - before, 0): pos + after + 1]
    out = df.loc[window, PRICES + ["system_status"]].join(
        rule.loc[window, ["pos_expected", "neg_expected", "pos_holds", "neg_holds",
                          "both_hold"]])
    out["is_first_failure"] = out.index == first
    out["hours_failing_before_first"] = int((~rule.loc[:first, "both_hold"]).sum()) - 1
    return out.rename_axis("date").reset_index()


def trimmed_mean(s: pd.Series, trim: float = TRIM) -> float:
    s = s.dropna().sort_values()
    k = int(len(s) * trim)
    return float(s.iloc[k: len(s) - k].mean()) if len(s) > 2 * k else float("nan")


def eur_rate(df: pd.DataFrame) -> pd.Series:
    """TL per EUR per hour: daily median of ptf / ptf_eur over hours with ptf > 0."""
    ok = (df["ptf"] > 0) & (df["ptf_eur"] > 0)
    hourly = (df["ptf"] / df["ptf_eur"]).where(ok)
    daily = hourly.groupby(df.index.date).transform("median")
    return daily


def cost_stats(df: pd.DataFrame) -> pd.DataFrame:
    """Per year and cost: stats in TL, relative to PTF, and in EUR."""
    d = df.copy()
    rate = eur_rate(d)
    rows = []
    for cost in ("ex_post_c_short", "ex_post_c_surplus"):
        # Hourly ratios explode where ptf is close to 0, so also give sum(cost) / sum(ptf).
        pos = d[cost].notna() & (d["ptf_imb"] > 0)
        sums = d.loc[pos, [cost, "ptf_imb"]].groupby(d.index[pos].year).sum()
        ratio_of_sums = sums[cost] / sums["ptf_imb"]
        variants = {"TL/MWh": d[cost], "cost/ptf": d[f"{cost}_rel"], "EUR/MWh": d[cost] / rate}
        for unit, series in variants.items():
            for year, s in series.groupby(series.index.year):
                s = s.dropna()
                rows.append({
                    "sum_cost_over_sum_ptf": ratio_of_sums.get(year, np.nan)
                    if unit == "cost/ptf" else np.nan,
                    "year": year, "cost": cost, "unit": unit, "hours": len(s),
                    "mean": s.mean(), "median": s.median(),
                    "trimmed_mean_5pct": trimmed_mean(s), "p95": s.quantile(0.95),
                    "p99": s.quantile(0.99), "max": s.max(), "share_negative": (s < 0).mean(),
                    "mean_over_trimmed": s.mean() / trimmed_mean(s),
                })
    out = pd.DataFrame(rows)
    return out[[c for c in out.columns if c != "sum_cost_over_sum_ptf"]
               + ["sum_cost_over_sum_ptf"]]


def cost_extremes(df: pd.DataFrame, year: str = "2026") -> pd.DataFrame:
    """Share of the yearly cost sum carried by the top 1 / 5 percent of hours, and the mean
    without hours at the fixed values."""
    d = prices(df).loc[year]
    fixed = pd.Series(False, index=d.index)
    for col, values in FIXED_VALUES.items():
        for v in values:
            fixed |= (d[col] - v).abs() <= TOL
    rows = []
    for cost in ("ex_post_c_short", "ex_post_c_surplus"):
        s = d[cost].dropna().sort_values(ascending=False)
        total = s.sum()
        rows.append({
            "year": year, "cost": cost, "hours": len(s), "mean": s.mean(),
            "median": s.median(), "trimmed_mean_5pct": trimmed_mean(s),
            "share_of_sum_top1pct": s.iloc[: max(1, len(s) // 100)].sum() / total,
            "share_of_sum_top5pct": s.iloc[: max(1, len(s) // 20)].sum() / total,
            "hours_at_fixed_values": int(fixed.sum()),
            "mean_without_fixed_value_hours": d.loc[~fixed, cost].mean(),
            "mean_fixed_value_hours": d.loc[fixed, cost].mean(),
        })
    return pd.DataFrame(rows)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.read_parquet(MASTER_PATH)
    tables = {
        "ratio_modes_by_month_status": ratio_modes(df),
        "fixed_values_2026": fixed_values(df),
        "first_break": first_break(df),
        "cost_stats_by_year": cost_stats(df),
        "cost_extremes_2026": cost_extremes(df),
    }
    with pd.option_context("display.width", 250, "display.max_columns", 40,
                           "display.max_rows", 300):
        for name, table in tables.items():
            table.to_csv(OUT_DIR / f"{name}.csv", index=False, float_format="%.4f")
            print(f"\n== {name} ({len(table)} rows)\n"
                  f"{table.to_string(index=False, float_format='%.3f')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
