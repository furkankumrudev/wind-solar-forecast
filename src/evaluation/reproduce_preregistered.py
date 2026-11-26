"""Reproduction of the pre-registered results after the code safety changes of 2026-11-26
(D-51): solver stops (stall, non-finite iterate) and errors on non-finite forecasts and
residuals. No network.

Usage:
    python -m src.evaluation.reproduce_preregistered

Reruns src/evaluation/run_test.py for 2025 (validation) and 2026 (test) with the current code
into data/interim/reproduction/ (not committed) and compares every table with the saved
pre-registered tables in reports/test/validation_2025/ and reports/test/test_2026/: numeric
columns by the largest absolute and relative difference, other columns by the number of
differing cells. Run times (`fit_seconds`, `seconds`) are not compared. Columns new in the
rerun (solver status of fit_info) are listed. Outputs: reports/test/code_safety/
reproduction.csv (per table and column) and reproduction_summary.csv (per period).
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import numpy as np
import pandas as pd

from src.evaluation import run_test as rt

OUT_DIR = rt.OUT_DIR / "code_safety"
RERUN_DIR = Path("data/interim/reproduction")
TIMING = {"fit_seconds", "seconds"}


def compare(old: pd.DataFrame, new: pd.DataFrame, table: str, period: str) -> list[dict]:
    """Cell by cell comparison of two tables with the same rows in the same order."""
    key = {"period": period, "table": table}
    if len(old) != len(new):
        return [{**key, "column": "(rows)", "kind": "rows", "rows_old": len(old),
                 "rows_new": len(new), "cells_differing": abs(len(old) - len(new))}]
    rows = []
    for col in new.columns:
        if col not in old.columns:
            rows.append({**key, "column": col, "kind": "new column (not compared)",
                         "rows_old": len(old), "rows_new": len(new)})
            continue
        if col in TIMING:
            continue
        a, b = old[col], new[col]
        row = {**key, "column": col, "rows_old": len(old), "rows_new": len(new)}
        if pd.api.types.is_numeric_dtype(a) and pd.api.types.is_numeric_dtype(b) \
                and not pd.api.types.is_bool_dtype(a):
            x, y = a.to_numpy(dtype=float), b.to_numpy(dtype=float)
            both_nan = np.isnan(x) & np.isnan(y)
            d = np.where(both_nan, 0.0, np.abs(x - y))
            rel = np.where(both_nan | (d == 0), 0.0, d / np.maximum(np.abs(x), 1e-300))
            row.update({"kind": "numeric", "max_abs_diff": float(np.nanmax(d)) if len(d) else 0.0,
                        "max_rel_diff": float(np.nanmax(rel)) if len(rel) else 0.0,
                        "cells_differing": int((np.isnan(x) != np.isnan(y)).sum()
                                               + ((d > 0) & ~np.isnan(d)).sum())})
        else:
            row.update({"kind": "other",
                        "cells_differing": int((a.astype(str) != b.astype(str)).sum())})
        rows.append(row)
    for col in old.columns:
        if col not in new.columns:
            rows.append({**key, "column": col, "kind": "missing in rerun",
                         "rows_old": len(old), "rows_new": len(new)})
    return rows


def main() -> int:
    rows = []
    for name in ("validation", "test"):
        period = rt.PERIODS[name]
        rerun = dataclasses.replace(period, out=RERUN_DIR / period.out.name)
        rt.run_period(rerun)
        for f in sorted(period.out.glob("*.csv")):
            rows += compare(pd.read_csv(f), pd.read_csv(rerun.out / f.name), f.stem, name)
        print(f"{name} rerun compared", flush=True)
    t = pd.DataFrame(rows)
    summary = []
    for name, g in t.groupby("period", sort=False):
        num = g[g["kind"] == "numeric"]
        summary.append({"period": name, "tables": g["table"].nunique(),
                        "numeric_columns": len(num),
                        "max_abs_diff": float(num["max_abs_diff"].max()),
                        "max_rel_diff": float(num["max_rel_diff"].max()),
                        "numeric_cells_differing": int(num["cells_differing"].sum()),
                        "other_columns": int((g["kind"] == "other").sum()),
                        "other_cells_differing": int(
                            g.loc[g["kind"] == "other", "cells_differing"].sum()),
                        "row_count_mismatches": int((g["kind"] == "rows").sum()),
                        "columns_missing_in_rerun": int((g["kind"] == "missing in rerun").sum()),
                        "new_columns": " ".join(g.loc[g["kind"] == "new column (not compared)",
                                                      "column"].unique())})
    s = pd.DataFrame(summary)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t.to_csv(OUT_DIR / "reproduction.csv", index=False, float_format="%.6g")
    s.to_csv(OUT_DIR / "reproduction_summary.csv", index=False, float_format="%.6g")
    with pd.option_context("display.width", 250, "display.max_columns", 30,
                           "display.max_colwidth", 200):
        print(s.T.to_string())
        print(t[(t["cells_differing"].fillna(0) > 0) | (t["kind"] != "numeric")]
              .to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
