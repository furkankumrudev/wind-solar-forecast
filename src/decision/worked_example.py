"""Worked example of one hour for the presentation: illustrative, not evidence. No network, no
model fitting, no new result.

Usage:
    python -m src.decision.worked_example

The hour was fixed by the student before its outcome was looked at: 2025-08-01 02:00
Europe/Istanbul, wind, LightGBM track B, main settings (calibration window rolling 180 days,
pooling 1 hour, TEST_PLAN section 3; tau window 30 days ending on D-2, D-46; weather run
d2_12z). Reads only existing outputs of the validation year 2025: the forecasts
data/interim/calibration/lightgbm_wind_B.parquet and the prices of the master table before
2026-01-01 (simulate.load_prices, D-38). Stops if the day is a D-26 gap day.

Bids and costs come from the functions of the decision simulation: costs.estimate_tau and
simulate.simulate on the whole validation year, as in src/decision/simulate.py. The yearly
totals are compared with reports/decision/totals.csv, so the hour is the one of the reported
run. Arms shown: median_cal (median of the calibrated, sorted quantiles) and tau_cal
(calibrated quantile at the estimated tau); bids below zero are set to zero (D-46).
Output: reports/presentation/worked_example.csv (long table, every row labelled).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.data import fetch_weather as fw
from src.data.fetch_epias import TZ
from src.decision import costs as dc
from src.decision import simulate as sim
from src.evaluation.run_test import FROZEN
from src.features.info_set import MAIN_RUN

HOUR = pd.Timestamp("2025-08-01 02:00", tz=TZ)
FAMILY, CASE, TRACK = "lightgbm", "wind", "B"
LABEL = "illustrative single hour, not evidence"
OUT_PATH = Path("reports/presentation/worked_example.csv")
TOTALS_PATH = sim.OUT_DIR / "totals.csv"
BIDS = {"median": "median_cal", "tau_hat": "tau_cal"}  # bid name -> arm of simulate.ARMS
TOTALS_RTOL = 1e-5  # totals.csv is written with 6 significant digits


def check_hour(hour: pd.Timestamp, gaps_path: Path = fw.KNOWN_GAPS_PATH) -> None:
    """Stop if the hour is outside the validation year or on a D-26 gap day of the main run."""
    if not (pd.Timestamp("2025-01-01", tz=TZ) <= hour < sim.TEST_START):
        raise SystemExit(f"{hour} is not in the validation year 2025.")
    gap_days = fw.known_gap_days(fw.load_known_gaps(gaps_path), MAIN_RUN, permanent_only=False)
    if hour.strftime("%Y-%m-%d") in gap_days:
        raise SystemExit(f"{hour.date()} is a D-26 gap day: stopped, ask the student.")


def check_main_settings(meta: dict) -> None:
    kind, days, pool = FROZEN[(FAMILY, CASE, TRACK)]
    if kind != "rolling" or meta != {"window_days": days, "pool_hours": pool}:
        raise SystemExit(f"Forecast file has calibration {meta}, main setting is "
                         f"{(kind, days, pool)}.")


def totals_rel_diff(h: pd.DataFrame) -> float:
    """Largest relative difference of the yearly arm totals against reports/decision/totals.csv."""
    ref = pd.read_csv(TOTALS_PATH)
    ref = ref[(ref["family"] == FAMILY) & (ref["case"] == CASE) & (ref["track"] == TRACK)]
    ref = ref.set_index("arm")["total_cost_tl"]
    new = sim.totals(h).set_index("arm")["total_cost_tl"]
    if set(ref.index) != set(new.index) or int(sim.totals(h)["hours"].iloc[0]) != len(h):
        raise SystemExit("Arms or hours differ from reports/decision/totals.csv.")
    return float(((new - ref) / ref).abs().max())


def window_days(hour: pd.Timestamp) -> pd.DatetimeIndex:
    """The TAU_WINDOW_DAYS whole days ending on D - TAU_LAG_DAYS (D-46)."""
    last = hour.normalize() - pd.Timedelta(days=dc.TAU_LAG_DAYS)
    return pd.date_range(end=last, periods=dc.TAU_WINDOW_DAYS, freq="D")


def bracket(levels: np.ndarray, tau: float) -> tuple[float, float, float]:
    """Neighbouring levels of tau (clipped to the level range) and the interpolation weight."""
    t = float(np.clip(tau, levels[0], levels[-1]))
    i = int(np.clip(np.searchsorted(levels, t, side="right") - 1, 0, len(levels) - 2))
    return float(levels[i]), float(levels[i + 1]), (t - levels[i]) / (levels[i + 1] - levels[i])


def example_rows(hour: pd.Timestamp, p: pd.DataFrame, q_cal: pd.DataFrame, h: pd.DataFrame,
                 tau_flag: pd.Series, means: pd.DataFrame, totals_diff: float) -> pd.DataFrame:
    rows: list[tuple[str, str, object, str, str]] = []

    def add(section: str, item: str, value: object, unit: str = "", note: str = "") -> None:
        if isinstance(value, (float, np.floating)):
            value = float(value)
        elif isinstance(value, (bool, np.bool_)):
            value = bool(value)
        rows.append((section, item, value, unit, note))

    r, ph = h.loc[hour], p.loc[hour]
    y = float(r["y_mwh"])

    # 1. prices, unit costs and realized tau*
    s = "1_prices"
    for c in ("ptf", "smf", "imb_price_pos", "imb_price_neg"):
        add(s, c, ph[c], "TL/MWh", "master table")
    c_surplus, c_short = float(ph["c_surplus"]), float(ph["c_short"])
    add(s, "c_surplus", c_surplus, "TL/MWh", "ptf - imb_price_pos")
    add(s, "c_short", c_short, "TL/MWh", "imb_price_neg - ptf")
    tau_star = c_surplus / (c_surplus + c_short)
    add(s, "tau_star", tau_star, "", "c_surplus / (c_surplus + c_short), realized costs")
    add(s, "tau_star_flag", r["oracle_flag"], "", "costs.tau_from_costs")

    # 2. estimated tau (30-day rule)
    s = "2_tau_hat"
    days = window_days(hour)
    add(s, "window_first_day", days[0].strftime("%Y-%m-%d"), "", "same delivery hour")
    add(s, "window_last_day", days[-1].strftime("%Y-%m-%d"), "", "D-2")
    add(s, "window_days", len(days), "days", "D-46")
    add(s, "mean_c_short_window", means.loc[hour, "mean_c_short"], "TL/MWh")
    add(s, "mean_c_surplus_window", means.loc[hour, "mean_c_surplus"], "TL/MWh")
    tau_hat = float(r["tau_hat"])
    add(s, "tau_hat", tau_hat, "", "mean_c_surplus / (mean_c_surplus + mean_c_short)")
    add(s, "tau_hat_flag", tau_flag.loc[hour], "", "costs.tau_from_costs")
    add(s, "tau_hat_clipped", r["clipped_tau_cal"], "",
        f"clipped to [{dc.TAU_MIN}, {dc.TAU_MAX}] by costs.quantile_at")

    # 3. calibrated sorted quantiles, bids and realized generation
    s = "3_bids"
    levels = np.asarray(q_cal.columns, dtype=float)
    qh = q_cal.loc[hour].to_numpy(dtype=float)
    for lv, v in zip(levels, qh, strict=True):
        add(s, f"cal_q{lv:.2f}", v, "MWh", "calibrated, sorted")
    add(s, "cal_quantiles_sorted", bool(np.all(np.diff(qh) >= 0)), "", "19 levels non-decreasing")
    lo, hi, w = bracket(levels, tau_hat)
    add(s, "tau_hat_lower_level", lo)
    add(s, "tau_hat_upper_level", hi)
    add(s, "tau_hat_weight", w, "", "(tau_hat - lower) / (upper - lower)")
    for name, arm in BIDS.items():
        add(s, f"bid_{name}", r[f"bid_{arm}"], "MWh", f"arm {arm}, simulate.simulate")
        add(s, f"bid_{name}_set_to_zero", r[f"bid_negative_{arm}"], "", "bid below zero (D-46)")
    add(s, "y_realized", y, "MWh", "rt-gen wind")

    # 4. costs from the simulation
    s = "4_costs"
    for name, arm in BIDS.items():
        b = float(r[f"bid_{arm}"])
        add(s, f"surplus_{name}", max(y - b, 0.0), "MWh", "(y - b)^+")
        add(s, f"shortfall_{name}", max(b - y, 0.0), "MWh", "(b - y)^+")
        add(s, f"cost_{name}", r[f"cost_{arm}"], "TL", f"arm {arm}, costs.imbalance_cost")
    add(s, "cost_tau_hat_minus_cost_median", r["cost_tau_cal"] - r["cost_median_cal"], "TL")

    # 5. identity cost = (c_surplus + c_short) * pinball_tau*(y - b)
    s = "5_identity"
    for name, arm in BIDS.items():
        b = float(r[f"bid_{arm}"])
        rhs = (c_surplus + c_short) * float(dc.pinball(y - b, tau_star))
        add(s, f"identity_rhs_{name}", rhs, "TL", "(c_surplus + c_short) * pinball_tau*(y - b)")
        add(s, f"identity_diff_{name}", float(r[f"cost_{arm}"]) - rhs, "TL", "cost - rhs")

    # 6. consistency checks of this example
    s = "6_checks"
    sel = p[(p.index.hour == hour.hour) & p.index.normalize().isin(days)]
    add(s, "window_hours_found", len(sel), "hours", "prices at the same hour in the window")
    add(s, "window_mean_c_short_direct_diff",
        sel["c_short"].mean() - means.loc[hour, "mean_c_short"], "TL/MWh", "direct - function")
    add(s, "window_mean_c_surplus_direct_diff",
        sel["c_surplus"].mean() - means.loc[hour, "mean_c_surplus"], "TL/MWh",
        "direct - function")
    i_lo, i_hi = list(levels).index(lo), list(levels).index(hi)
    manual = qh[i_lo] + w * (qh[i_hi] - qh[i_lo])
    add(s, "tau_hat_bid_manual_diff", max(manual, 0.0) - float(r["bid_tau_cal"]), "MWh",
        "manual interpolation - function")
    add(s, "median_bid_vs_cal_q0.50_diff", float(r["bid_median_cal"]) - max(qh[levels == 0.5][0],
                                                                         0.0), "MWh")
    add(s, "yearly_totals_max_rel_diff", totals_diff, "",
        "all arms, against reports/decision/totals.csv (6 significant digits)")

    out = pd.DataFrame(rows, columns=["section", "item", "value", "unit", "note"])
    return out.assign(hour=hour.isoformat(), case=CASE, model=f"{FAMILY} {TRACK}",
                      label=LABEL)[["label", "hour", "case", "model", "section", "item", "value",
                                    "unit", "note"]]


def main() -> int:
    check_hour(HOUR)
    p = sim.load_prices()
    if p.index.max() >= sim.TEST_START:
        raise SystemExit("Prices of 2026 were read.")
    p["rate"], _ = sim.eur_rate(p)
    y, q_uncal, q_cal, meta = sim.load_forecasts(FAMILY, CASE, TRACK)
    check_main_settings(meta)
    if HOUR not in y.index:
        raise SystemExit(f"{HOUR} has no forecast in the validation output.")
    tau_hat, tau_flag, means = dc.estimate_tau(p["c_short"], p["c_surplus"], y.index)
    h, _ = sim.simulate(y, {"uncal": q_uncal, "cal": q_cal}, p, tau_hat)
    diff = totals_rel_diff(h)
    if diff > TOTALS_RTOL:
        raise SystemExit(f"Yearly totals differ from {TOTALS_PATH} (relative {diff:.2e}).")
    out = example_rows(HOUR, p, q_cal, h, tau_flag, means, diff)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT_PATH, index=False)
    print(f"{LABEL}: {HOUR}, {CASE}, {FAMILY} {TRACK}, calibration {meta}")
    with pd.option_context("display.width", 200, "display.max_rows", 200,
                           "display.max_colwidth", 70):
        print(out[["section", "item", "value", "unit", "note"]].to_string(index=False))
    print(f"Written: {OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
