"""Differences between the post-hoc recomputation of the forecasts (src/evaluation/posthoc.py,
src/evaluation/posthoc_price.py) and the pre-registered results, and whether they can change the
post-hoc numbers quoted in Progress Report 2 at the decimal shown. Post-hoc, not
pre-registered. Reads only saved CSV files: nothing is recomputed, nothing is corrected.

Usage:
    python -m src.evaluation.recompute_deviation

(1) recompute_deviation.csv: every saved check of the post-hoc scripts (wind_check.csv:
    yearly cost per arm; solar_check.csv and solar_zero_price_check.csv: pinball loss) with its
    pre-registered reference (reports/test/{validation_2025,test_2026}/totals.csv and
    forecast_quality.csv). The references are saved with 6 significant digits, so a difference
    up to half a unit of the 6th digit ("saved half unit") is not a measurable deviation. Hours of
    the post-hoc tables against run_info.csv.
(2) recompute_display_margins.csv: the post-hoc numbers of Progress Report 2 (section 6, post-hoc
    diagnostic 1) with the saved value, the decimal shown, the distance of the saved value to the
    nearest rounding boundary of that decimal, and whether the number depends on the forecasts
    (the tau numbers depend only on the prices and on the evaluated hours).
The hourly forecasts of the pre-registered run were not saved (run_test.py keeps only tables),
so the hourly bids of the two runs cannot be compared directly.
"""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd

LABEL = "post-hoc, not pre-registered"
POSTHOC = Path("reports/test/posthoc")
PERIOD_DIRS = {2025: Path("reports/test/validation_2025"), 2026: Path("reports/test/test_2026")}
RUN_INFO = Path("reports/test/run_info.csv")
SIGNIFICANT = 6
# (shown in Progress Report 2, file, row selection, column, depends on the forecasts)
DISPLAYED = [
    ("0.110", "wind_tau_relation.csv", {"year": 2025}, "pearson", False),
    ("0.091", "wind_tau_relation.csv", {"year": 2026}, "pearson", False),
    ("0.567", "wind_tau_relation.csv", {"year": 2025}, "mean_tau_hat", False),
    ("0.452", "wind_tau_relation.csv", {"year": 2026}, "mean_tau_hat", False),
    ("0.482", "wind_tau_relation.csv", {"year": 2026}, "mean_tau_realized", False),
    ("504.5", "wind_pinball.csv", {"year": 2026, "family": "lightgbm", "arm": "tau_uncal"},
     "mean_pinball_at_tau_hat_mwh", True),
    ("470.1", "wind_pinball.csv", {"year": 2026, "family": "lightgbm", "arm": "tau_cal"},
     "mean_pinball_at_tau_hat_mwh", True),
    ("553.0", "wind_pinball.csv", {"year": 2026, "family": "lightgbm", "arm": "tau_uncal"},
     "mean_pinball_at_realized_tau_mwh", True),
    ("552.4", "wind_pinball.csv", {"year": 2026, "family": "lightgbm", "arm": "tau_cal"},
     "mean_pinball_at_realized_tau_mwh", True),
    ("34.5", "wind_differences.csv",
     {"year": 2026, "family": "lightgbm", "difference": "tau_cal - tau_uncal"},
     "pinball_at_tau_hat_mwh", True),
]


def half_unit(value: float, digits: int = SIGNIFICANT) -> float:
    """Half a unit of the last significant digit of `value` written with `digits` digits."""
    if value == 0:
        return 0.0
    return 0.5 * 10 ** (math.floor(math.log10(abs(value))) - (digits - 1))


def boundary_distance(value: float, decimals: int) -> float:
    """Distance of `value` to the nearest rounding boundary (x.5 units) at `decimals`."""
    x = abs(value) * 10 ** decimals
    return abs((x - math.floor(x)) - 0.5) / 10 ** decimals


def select(t: pd.DataFrame, where: dict) -> pd.Series:
    m = pd.Series(True, index=t.index)
    for k, v in where.items():
        m &= t[k] == v
    rows = t[m]
    if len(rows) != 1:
        raise ValueError(f"{where}: {len(rows)} rows")
    return rows.iloc[0]


def deviation_row(source: str, year: int, family: str, track: str, item: str, quantity: str,
                  unit: str, measured: float, reference: float, hours: int | None,
                  hours_pre: int | None) -> dict:
    hu = half_unit(reference)
    return {"label": LABEL, "source": source, "year": year, "family": family, "track": track,
            "item": item, "quantity": quantity, "unit": unit, "abs_diff": measured,
            "reference": reference, "saved_half_unit": hu, "ratio_to_saved_half_unit":
            measured / hu, "within_saved_precision": measured <= hu * (1 + 1e-9),
            "rel_diff": measured / abs(reference), "hours": hours,
            "hours_preregistered": hours_pre}


def deviations(posthoc: Path = POSTHOC) -> pd.DataFrame:
    run_info = pd.read_csv(RUN_INFO)
    run_info["year"] = run_info["first_day"].str[:4].astype(int)
    hours = run_info.set_index("year")
    rows = []
    wc = pd.read_csv(posthoc / "wind_check.csv")
    wp = pd.read_csv(posthoc / "wind_pinball.csv")
    for _, r in wc.iterrows():
        ref = select(pd.read_csv(PERIOD_DIRS[r["year"]] / "totals.csv"),
                     {"family": r["family"], "case": "wind", "track": "B", "arm": r["arm"]})
        h = select(wp, {"year": r["year"], "family": r["family"], "arm": r["arm"]})["hours"]
        rows.append(deviation_row("wind_check.csv", r["year"], r["family"], "B", r["arm"],
                                  "total cost", "TL", r["abs_diff_cost_vs_preregistered_tl"],
                                  ref["total_cost_tl"], int(h), int(ref["hours"])))
    sc = pd.read_csv(posthoc / "solar_check.csv")
    for _, r in sc.iterrows():
        q = select(pd.read_csv(PERIOD_DIRS[2026] / "forecast_quality.csv"),
                   {"case": "solar", "method": f"lightgbm_{r['track']}_{r['forecast']}"})
        rows.append(deviation_row("solar_check.csv", 2026, "lightgbm", r["track"],
                                  r["forecast"], "pinball loss", "MWh",
                                  r["abs_diff_pinball_vs_preregistered_mwh"], q["pinball_mwh"],
                                  int(r["hours"]), int(q["hours"])))
    zc = pd.read_csv(posthoc / "solar_zero_price_check.csv")
    for _, r in zc.iterrows():
        q = select(pd.read_csv(PERIOD_DIRS[r["year"]] / "forecast_quality.csv"),
                   {"case": "solar", "method": f"lightgbm_{r['track']}_uncal"})
        rows.append(deviation_row("solar_zero_price_check.csv", r["year"], "lightgbm",
                                  r["track"], "uncal", "pinball loss", "MWh",
                                  r["abs_diff_pinball_vs_preregistered_mwh"], q["pinball_mwh"],
                                  int(r["hours"]), int(r["hours_preregistered"])))
    tr = pd.read_csv(posthoc / "wind_tau_relation.csv")
    for _, r in tr.iterrows():
        rows.append({"label": LABEL, "source": "wind_tau_relation.csv", "year": r["year"],
                     "family": "lightgbm", "track": "B", "item": "tau relation",
                     "quantity": "hours", "unit": "hours", "hours": int(r["hours"]),
                     "hours_preregistered": int(hours.loc[r["year"], "wind_hours"])})
    return pd.DataFrame(rows)


def margins(dev: pd.DataFrame, posthoc: Path = POSTHOC) -> pd.DataFrame:
    """Margin of each displayed number to its rounding boundary, against the largest relative
    difference the saved cost checks of the same year cannot resolve."""
    cost = dev[dev["quantity"] == "total cost"]
    rows = []
    for shown, file, where, column, forecast_dependent in DISPLAYED:
        saved = float(select(pd.read_csv(posthoc / file), where)[column])
        decimals = len(shown.split(".")[1])
        dist = boundary_distance(saved, decimals)
        hidden = float((cost.loc[cost["year"] == where["year"], "saved_half_unit"]
                        / cost.loc[cost["year"] == where["year"], "reference"].abs()).max())
        rows.append({
            "label": LABEL, "shown_in_report": shown, "file": file,
            "row": "; ".join(f"{k}={v}" for k, v in where.items()), "column": column,
            "saved_value": saved, "saved_value_half_unit": half_unit(saved),
            "rounded_to_shown_decimals": f"{abs(saved):.{decimals}f}",
            "matches_report": f"{abs(saved):.{decimals}f}" == shown,
            "distance_to_rounding_boundary": dist,
            "relative_distance": dist / abs(saved),
            "depends_on_forecasts": forecast_dependent,
            "largest_rel_diff_hidden_by_saved_cost_checks": hidden if forecast_dependent
            else float("nan"),
            "margin_factor": dist / abs(saved) / hidden if forecast_dependent
            else float("nan")})
    return pd.DataFrame(rows)


def main() -> int:
    dev = deviations()
    mar = margins(dev)
    dev.to_csv(POSTHOC / "recompute_deviation.csv", index=False, float_format="%.6g")
    mar.to_csv(POSTHOC / "recompute_display_margins.csv", index=False, float_format="%.6g")
    with pd.option_context("display.width", 250, "display.max_columns", 30,
                           "display.max_rows", 100):
        print(dev.drop(columns="label").to_string(index=False))
        print()
        print(mar.drop(columns=["label", "file", "row"]).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
