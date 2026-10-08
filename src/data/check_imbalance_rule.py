"""Test the imbalance price rule over the whole period and describe prices and system states.

Usage:
    python -m src.data.check_imbalance_rule

Rule tested in every hour (DATA_NOTES section 4.3):
    imb_price_pos == 0.97 * min(ptf, smf)    imb_price_neg == 1.03 * max(ptf, smf)
with an absolute tolerance of TOL TL/MWh (prices are delivered with two decimals).
Input: data/processed/hourly_master.parquet. Output: reports/data_audit/imbalance/*.csv.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.data.build_master import OUT_PATH as MASTER_PATH

OUT_DIR = Path("reports/data_audit/imbalance")
TOL = 0.02
K_POS, K_NEG = 0.97, 1.03
# Candidate coefficients tested because the rule stops holding in 2026 (evidence only).
POS_CANDIDATES = (0.97, 0.94)
NEG_CANDIDATES = (1.03, 1.06)


def rule_table(df: pd.DataFrame, tol: float = TOL) -> pd.DataFrame:
    """Per hour: expected prices under the rule, whether they hold, and observed ratios."""
    lo = df[["ptf_imb", "smf"]].min(axis=1)
    hi = df[["ptf_imb", "smf"]].max(axis=1)
    out = pd.DataFrame(index=df.index)
    out["pos_expected"] = K_POS * lo
    out["neg_expected"] = K_NEG * hi
    out["pos_holds"] = (df["imb_price_pos"] - out["pos_expected"]).abs() <= tol
    out["neg_holds"] = (df["imb_price_neg"] - out["neg_expected"]).abs() <= tol
    out["both_hold"] = out["pos_holds"] & out["neg_holds"]
    out["pos_ratio"] = df["imb_price_pos"] / lo
    out["neg_ratio"] = df["imb_price_neg"] / hi
    present = df[["ptf_imb", "smf", "imb_price_pos", "imb_price_neg"]].notna().all(axis=1)
    return out[present]


def share_by(rule: pd.DataFrame, key: pd.Index, name: str) -> pd.DataFrame:
    g = rule.groupby(key)
    out = pd.DataFrame({
        "hours": g.size(),
        "share_pos_holds": g["pos_holds"].mean(),
        "share_neg_holds": g["neg_holds"].mean(),
        "share_both_hold": g["both_hold"].mean(),
        "median_pos_ratio": g["pos_ratio"].median(),
        "median_neg_ratio": g["neg_ratio"].median(),
    })
    out.index.name = name
    return out.reset_index()


def failure_runs(rule: pd.DataFrame) -> pd.DataFrame:
    """Contiguous runs of hours where the rule does not hold (both prices)."""
    bad = ~rule["both_hold"]
    run_id = (bad != bad.shift()).cumsum()
    rows = []
    for _, g in rule[bad].groupby(run_id[bad]):
        rows.append({
            "start": g.index.min(), "end": g.index.max(), "hours": len(g),
            "pos_holds_hours": int(g["pos_holds"].sum()),
            "neg_holds_hours": int(g["neg_holds"].sum()),
            "median_pos_ratio": g["pos_ratio"].median(),
            "median_neg_ratio": g["neg_ratio"].median(),
        })
    return pd.DataFrame(rows)


def coefficient_table(df: pd.DataFrame, since: str = "2025-12-01",
                      tol: float = TOL) -> pd.DataFrame:
    """Per month and system status: share of hours matching each candidate coefficient."""
    d = df.loc[since:].dropna(subset=["ptf_imb", "smf", "imb_price_pos", "imb_price_neg"])
    lo = d[["ptf_imb", "smf"]].min(axis=1)
    hi = d[["ptf_imb", "smf"]].max(axis=1)
    hits = pd.DataFrame(index=d.index)
    for k in POS_CANDIDATES:
        hits[f"pos_{k}"] = (d["imb_price_pos"] - k * lo).abs() <= tol
    for k in NEG_CANDIDATES:
        hits[f"neg_{k}"] = (d["imb_price_neg"] - k * hi).abs() <= tol
    hits["pos_none"] = ~hits[[f"pos_{k}" for k in POS_CANDIDATES]].any(axis=1)
    hits["neg_none"] = ~hits[[f"neg_{k}" for k in NEG_CANDIDATES]].any(axis=1)
    g = hits.groupby([d.index.strftime("%Y-%m"), d["system_status"]])
    out = g.mean()
    out.insert(0, "hours", g.size())
    out.index.names = ["month", "system_status"]
    return out.reset_index()


def unexplained_values(df: pd.DataFrame, since: str = "2026-01-01",
                       tol: float = TOL, top: int = 10) -> pd.DataFrame:
    """Most frequent prices in hours that match none of the candidate coefficients."""
    d = df.loc[since:].dropna(subset=["ptf_imb", "smf", "imb_price_pos", "imb_price_neg"])
    lo = d[["ptf_imb", "smf"]].min(axis=1)
    hi = d[["ptf_imb", "smf"]].max(axis=1)
    rows = []
    for col, base, ks in (("imb_price_pos", lo, POS_CANDIDATES),
                          ("imb_price_neg", hi, NEG_CANDIDATES)):
        none = pd.concat([(d[col] - k * base).abs() > tol for k in ks], axis=1).all(axis=1)
        counts = d.loc[none, col].round(2).value_counts().head(top)
        for value, n in counts.items():
            rows.append({"price": col, "value": value, "hours": int(n),
                         "unexplained_hours_total": int(none.sum())})
    return pd.DataFrame(rows)


def extremes(df: pd.DataFrame, cols: tuple[str, ...] = ("ptf", "smf")) -> pd.DataFrame:
    """Per year and price: max and min with the number of hours at that value, and mode."""
    rows = []
    for col in cols:
        for year, s in df[col].dropna().groupby(df[col].dropna().index.year):
            counts = s.round(2).value_counts()
            rows.append({
                "year": year, "price": col, "hours": len(s),
                "max": s.max(), "hours_at_max": int((s.round(2) == round(s.max(), 2)).sum()),
                "min": s.min(), "hours_at_min": int((s.round(2) == round(s.min(), 2)).sum()),
                "mode": counts.index[0], "hours_at_mode": int(counts.iloc[0]),
            })
    return pd.DataFrame(rows)


def status_costs(df: pd.DataFrame) -> pd.DataFrame:
    """Per year and system status: hours, share, mean ex-post costs."""
    d = df.dropna(subset=["system_status"])
    g = d.groupby([d.index.year, "system_status"])
    out = pd.DataFrame({
        "hours": g.size(),
        "mean_ex_post_c_short": g["ex_post_c_short"].mean(),
        "mean_ex_post_c_surplus": g["ex_post_c_surplus"].mean(),
        "median_ex_post_c_short": g["ex_post_c_short"].median(),
        "median_ex_post_c_surplus": g["ex_post_c_surplus"].median(),
    })
    out.index.names = ["year", "system_status"]
    out["share_of_year"] = out["hours"] / out.groupby(level="year")["hours"].transform("sum")
    return out.reset_index()


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.read_parquet(MASTER_PATH)
    rule = rule_table(df)
    tables = {
        "rule_by_year": share_by(rule, rule.index.year, "year"),
        "rule_by_month": share_by(rule, rule.index.strftime("%Y-%m"), "month"),
        "rule_by_status_year": share_by(
            rule, pd.MultiIndex.from_arrays(
                [rule.index.year, df.loc[rule.index, "system_status"]],
                names=["year", "system_status"]), "group"),
        "rule_failure_runs": failure_runs(rule),
        "rule_candidates_by_month_status": coefficient_table(df),
        "rule_unexplained_values_2026": unexplained_values(df),
        "price_extremes_by_year": extremes(df),
        "status_costs_by_year": status_costs(df),
    }
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        for name, table in tables.items():
            table.to_csv(OUT_DIR / f"{name}.csv", index=False, float_format="%.4f")
            shown = table if len(table) <= 40 else table.head(40)
            print(f"\n== {name} ({len(table)} rows)\n"
                  f"{shown.to_string(index=False, float_format='%.3f')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
