"""Plain-language layer of the simplified dashboard (D-55). Pure functions, no Streamlit.

Every number in a sentence or card is read from a saved file (reports/test/*.csv or the
exported hourly files of 2025) and only formatted here; nothing of 2026 is computed. The
one-hour view interpolates the saved quantiles of 2025 at the saved tau-hat with
src/decision/costs.py, as the decision simulation does, to draw the bid on the forecast curve.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.app import dashboard_data as dd
from src.decision import costs as dc

# ---------------------------------------------------------------- the main comparisons

# key -> (plain label, selection in reports/test/comparisons.csv)
MAIN_COMPARISONS: dict[str, tuple[str, dict[str, str]]] = {
    "wind_rule": ("Wind: our rule vs point-forecast bid",
                  {"role": "primary", "family": "lightgbm", "case": "wind", "track": "B",
                   "comparison": "tau_cal_vs_median_uncal"}),
    "wind_calibration": ("Wind: calibration of the τ̂ bid",
                         {"role": "secondary_1_calibration", "family": "lightgbm",
                          "case": "wind", "track": "B", "comparison": "tau_cal_vs_tau_uncal"}),
    "wind_weather": ("Wind: weather forecasts (track B vs A)",
                     {"role": "secondary_2_weather", "family": "lightgbm", "case": "wind",
                      "track": "B vs A long", "comparison": "B_vs_A"}),
    "solar_rule": ("Solar: our rule vs point-forecast bid",
                   {"role": "secondary_3_solar", "family": "lightgbm", "case": "solar",
                    "track": "B", "comparison": "tau_cal_vs_median_uncal"}),
    "solar_calibration": ("Solar: calibration of the τ̂ bid",
                          {"role": "secondary_3_solar", "family": "lightgbm", "case": "solar",
                           "track": "B", "comparison": "tau_cal_vs_tau_uncal"}),
}
CARD_KEYS = ("wind_rule", "wind_weather", "solar_calibration")
CALIBRATION_KEY = {"wind": "wind_calibration", "solar": "solar_calibration"}
CATEGORY_COLORS = {"supported": "green", "contradicted": "red", "no clear difference": "gray"}
TEST_YEAR = 2026


# Cost reductions and cost changes with 2 decimals, as in Progress Report 2; coverage with 1.
def pct(x: float, digits: int = 2) -> str:
    """Share as a percentage with a typographic minus, e.g. 0.07528 -> '7.53%'."""
    return f"{x * 100:.{digits}f}%".replace("-", "−")


def amount(x: float, digits: int = 2) -> str:
    return f"{abs(x) * 100:.{digits}f}%"


def signed(x: float, digits: int = 2) -> str:
    """Signed percentage, e.g. 0.00873 -> '+0.87%', -0.0833 -> '−8.33%'."""
    return f"{x * 100:+.{digits}f}%".replace("-", "−")


def technical_label(sel: dict[str, str]) -> str:
    return f"{sel['role']} | {sel['family']} {sel['case']} {sel['track']} | {sel['comparison']}"


def comparison_row(comp: pd.DataFrame, key: str) -> pd.Series:
    _, sel = MAIN_COMPARISONS[key]
    mask = np.ones(len(comp), dtype=bool)
    for col, value in sel.items():
        mask &= (comp[col] == value).to_numpy()
    rows = comp[mask]
    if len(rows) != 1:
        raise ValueError(f"comparison {key}: {len(rows)} rows in comparisons.csv")
    return rows.iloc[0]


def main_comparisons(comp: pd.DataFrame) -> pd.DataFrame:
    """The five main comparisons by period, with plain row labels (in the order of
    MAIN_COMPARISONS) and the technical label for the tooltip."""
    rows = []
    for key, (label, sel) in MAIN_COMPARISONS.items():
        r = comparison_row(comp, key)
        for year, period in dd.PERIODS.items():
            rows.append({"key": key, "row": label, "technical": technical_label(sel),
                         "period": period,
                         **{c: r[f"{c}_{year}"] for c in
                            ("reduction", "reduction_ci_low_1d", "reduction_ci_high_1d",
                             "reduction_ci_low_7d", "reduction_ci_high_7d", "category_1d",
                             "category_7d", "fragile")}})
    return pd.DataFrame(rows)


def change_words(reduction: float, noun: str = "cost") -> str:
    """'cost fell by 7.53%' / 'cost rose by 10.99%' from a reduction 1 - new / old."""
    if round(abs(reduction) * 100, 2) == 0:
        return f"{noun} changed by less than 0.005%"
    return f"{noun} {'fell' if reduction > 0 else 'rose'} by {amount(reduction)}"


@dataclass(frozen=True)
class Card:
    key: str
    label: str
    technical: str
    reduction: float
    value: str
    sentence: str
    category: str
    category_color: str
    fragile: bool


def card(comp: pd.DataFrame, key: str, year: int = TEST_YEAR) -> Card:
    label, sel = MAIN_COMPARISONS[key]
    r = comparison_row(comp, key)
    red = float(r[f"reduction_{year}"])
    lo, hi = float(r[f"reduction_ci_low_1d_{year}"]), float(r[f"reduction_ci_high_1d_{year}"])
    category = str(r[f"category_1d_{year}"])
    sentence = (f"{change_words(red).capitalize()} (95% interval of the reduction "
                f"{pct(lo)} to {pct(hi)}, 1-day blocks).")
    return Card(key, label, technical_label(sel), red, pct(red), sentence, category,
                CATEGORY_COLORS.get(category, "gray"), bool(r[f"fragile_{year}"]))


def cut_or_raised(reduction: float) -> str:
    return "cut" if reduction > 0 else "raised"


def reading(category: str, fragile: bool) -> str:
    return category + (", fragile" if fragile else "")


def summary_answer(comp: pd.DataFrame) -> str:
    c = card(comp, "wind_rule")
    return (f"In the {dd.PERIODS[TEST_YEAR]}, our rule {cut_or_raised(c.reduction)} the wind "
            f"imbalance cost by {amount(c.reduction)} against the point-forecast bid "
            f"(LightGBM, track B; reading: {reading(c.category, c.fragile)}).")


def reliability_answer(quality: pd.DataFrame, case: str, year: int = TEST_YEAR) -> str:
    q = quality[quality["case"] == case].set_index("method")
    unc = float(q.loc["lightgbm_B_uncal", f"coverage_80_{year}"])
    cal = float(q.loc["lightgbm_B_cal", f"coverage_80_{year}"])
    return (f"In the {dd.PERIODS[year]}, the 80% interval of LightGBM B covered {pct(unc, 1)} "
            f"of the {case} hours uncalibrated and {pct(cal, 1)} calibrated (nominal 80%).")


RULE_KEY = {"wind": "wind_rule", "solar": "solar_rule"}
NOT_PRE_REGISTERED = "point estimate; not a pre-registered comparison"


def step_status(comp: pd.DataFrame, case: str, comparison: str,
                year: int = TEST_YEAR) -> str:
    """Reading of a LightGBM B comparison in comparisons.csv (with ', fragile' if so), or
    NOT_PRE_REGISTERED if the file has no such comparison."""
    rows = comp[(comp["family"] == "lightgbm") & (comp["case"] == case)
                & (comp["track"] == "B") & (comp["comparison"] == comparison)]
    if rows.empty:
        return NOT_PRE_REGISTERED
    if len(rows) != 1:
        raise ValueError(f"{comparison}, {case}: {len(rows)} rows in comparisons.csv")
    r = rows.iloc[0]
    return reading(str(r[f"category_1d_{year}"]), bool(r[f"fragile_{year}"]))


def cost_answer(totals: pd.DataFrame, comp: pd.DataFrame, case: str,
                year: int = TEST_YEAR) -> str:
    """The two steps from the point-forecast bid to our rule, each with its status: bidding
    at tau-hat (tau_uncal vs median_uncal, from decision_totals.csv), then calibrating
    (tau_cal vs tau_uncal), and the total (tau_cal vs median_uncal) from comparisons.csv.
    Steps as cost changes (+: cost rose), the total as a reduction."""
    t = totals[(totals["family"] == "lightgbm") & (totals["case"] == case)
               & (totals["track"] == "B")].set_index("arm")
    tau_step = float(t.loc["tau_uncal", f"reduction_vs_median_uncal_{year}"])
    cal_step = float(comparison_row(comp, CALIBRATION_KEY[case])[f"reduction_{year}"])
    rule = float(comparison_row(comp, RULE_KEY[case])[f"reduction_{year}"])
    return (f"In the {dd.PERIODS[year]} (LightGBM B, {case}), bidding at τ̂ instead of the "
            f"median changed the cost by {signed(-tau_step)} "
            f"({step_status(comp, case, 'tau_uncal_vs_median_uncal', year)}); calibrating the "
            f"quantiles then changed it by {signed(-cal_step)} "
            f"({step_status(comp, case, 'tau_cal_vs_tau_uncal', year)}); our rule ended "
            f"{amount(rule)} {'below' if rule > 0 else 'above'} the point-forecast bid "
            f"({step_status(comp, case, 'tau_cal_vs_median_uncal', year)}).")


# ---------------------------------------------------------------- one hour (2025 validation)

HOUR_KIND = {"wind": "cal", "solar": "uncal"}  # quantiles of the tau-hat bid of the case


@dataclass(frozen=True)
class HourStep:
    ts: pd.Timestamp
    case: str
    kind: str
    tau_arm: str
    tau_hat: float
    tau_used: float  # clipped to [0.05, 0.95] as costs.quantile_at does
    tau_star: float
    c_surplus: float
    c_short: float
    ptf: float
    y: float
    bid_rule: float  # hourly decision file
    bid_point: float
    cost_rule: float
    cost_point: float
    bid_rule_curve: float  # interpolated on the saved quantiles at tau_used, clipped at zero
    bid_point_curve: float
    window_means: dict[str, float] | None  # 30-day means from worked_example.csv, if stored
    same_arm: str  # median of the distribution of the tau-hat bid: median_cal or median_uncal
    bid_same: float
    cost_same: float

    @property
    def diff(self) -> float:
        """Cost of the tau-hat bid minus cost of the point-forecast bid (TL); the reference of
        the primary hypothesis (median_uncal)."""
        return self.cost_rule - self.cost_point

    @property
    def diff_same(self) -> float:
        """Cost of the tau-hat bid minus cost of the median of the same distribution (TL); for
        wind median_cal, the reference of Progress Report 2, Table 5.1."""
        return self.cost_rule - self.cost_same

    @property
    def same_is_point(self) -> bool:
        return self.same_arm == "median_uncal"


def interpolated_bid(fan: pd.DataFrame, ts: pd.Timestamp, kind: str, tau: float) -> float:
    """Bid of one hour at level `tau` with costs.quantile_at (clipped to the end levels) and
    set to zero below zero, as in the decision simulation."""
    q = dd.ex.quantile_frame(fan.loc[[ts]], kind)
    bid, _ = dc.quantile_at(q, pd.Series(float(tau), index=q.index))
    return max(float(bid.iloc[0]), 0.0)


def worked_window_means(worked: pd.DataFrame | None, ts: pd.Timestamp,
                        case: str) -> dict[str, float] | None:
    if worked is None or case != "wind" or ts != dd.WORKED_HOUR:
        return None
    v = worked.set_index("item")["value"]
    return {"mean_c_surplus": float(v["mean_c_surplus_window"]),
            "mean_c_short": float(v["mean_c_short_window"]),
            "tau_hat": float(v["tau_hat"]), "first_day": str(v["window_first_day"]),
            "last_day": str(v["window_last_day"])}


def hour_step(fan: pd.DataFrame, dec: pd.DataFrame, ts: pd.Timestamp, case: str,
              worked: pd.DataFrame | None = None) -> HourStep:
    kind = HOUR_KIND[case]
    tau_arm = dd.CASES[case].tau_arm
    r = dec.loc[ts]
    tau_hat = float(r["tau_hat"])
    tau_used = float(np.clip(tau_hat, dc.TAU_MIN, dc.TAU_MAX))
    same_arm = f"median_{kind}"
    return HourStep(
        ts=ts, case=case, kind=kind, tau_arm=tau_arm, tau_hat=tau_hat, tau_used=tau_used,
        tau_star=float(r["tau_star"]), c_surplus=float(r["c_surplus"]),
        c_short=float(r["c_short"]), ptf=float(r["ptf"]), y=float(r["y_mwh"]),
        bid_rule=float(r[f"bid_{tau_arm}"]), bid_point=float(r["bid_median_uncal"]),
        cost_rule=float(r[f"cost_{tau_arm}"]), cost_point=float(r["cost_median_uncal"]),
        bid_rule_curve=interpolated_bid(fan, ts, kind, tau_used),
        bid_point_curve=interpolated_bid(fan, ts, "uncal", 0.5),
        window_means=worked_window_means(worked, ts, case), same_arm=same_arm,
        bid_same=float(r[f"bid_{same_arm}"]), cost_same=float(r[f"cost_{same_arm}"]))


RULE_SUBJECT = {"tau_cal": "our rule", "tau_uncal": "the uncalibrated τ̂ rule"}


def signed_tl(x: float) -> str:
    """Signed TL amount with a typographic minus, e.g. '+1,806.05 TL', '−426,818.08 TL'."""
    return f"{x:+,.2f} TL".replace("-", "−")


def cost_gap(diff: float) -> str:
    """'1,806.05 TL more than' / '... less than' / 'the same as'."""
    if diff == 0:
        return "the same as"
    return f"{abs(diff):,.2f} TL {'more' if diff > 0 else 'less'} than"


def hour_answer(step: HourStep) -> str:
    same = ("" if step.same_is_point else
            f" and {cost_gap(step.diff_same)} the median of the same calibrated distribution")
    return (f"In this hour τ̂ = {step.tau_hat:.3f}, so {RULE_SUBJECT[step.tau_arm]} bids "
            f"{step.bid_rule:,.1f} MWh instead of the point-forecast bid of "
            f"{step.bid_point:,.1f} MWh; with {step.y:,.1f} MWh realized, it cost "
            f"{cost_gap(step.diff)} the point-forecast bid{same}.")


def worked_note(step: HourStep, worked: pd.DataFrame) -> str | None:
    """The two references of the worked-example hour: the calibrated median of Progress
    Report 2, Table 5.1 (worked_example.csv) and the uncalibrated median of the primary
    hypothesis (hourly decision file), each as bid and cost."""
    if step.case != "wind" or step.ts != dd.WORKED_HOUR:
        return None
    v = worked.set_index("item")["value"]
    return (f"Progress Report 2 (Table 5.1) compares our rule with the calibrated median "
            f"({float(v['bid_median']):,.1f} MWh, {float(v['cost_median']):,.2f} TL); the "
            f"primary hypothesis compares it with the uncalibrated median "
            f"({step.bid_point:,.1f} MWh, {step.cost_point:,.2f} TL).")


def hour_curves(fan: pd.DataFrame, step: HourStep) -> tuple[pd.DataFrame, pd.DataFrame,
                                                             tuple[float, float]]:
    """Data of the one-hour chart: the quantile curve(s) (series, level, mwh), the guide paths
    (series, order, mwh, level: from the left edge at the bid level to the curve, then down to
    the bid) with the realized generation as a vertical path, and the x range."""
    kinds = [step.kind] + (["uncal"] if step.kind == "cal" else [])
    curves = []
    for kind in kinds:
        q = dd.ex.quantile_frame(fan.loc[[step.ts]], kind).iloc[0]
        curves.append(pd.DataFrame({"series": f"Forecast quantiles ({dd.VARIANTS[kind]})",
                                    "level": q.index.to_numpy(dtype=float),
                                    "mwh": q.to_numpy(dtype=float)}))
    curve = pd.concat(curves, ignore_index=True)
    xs = np.concatenate([curve["mwh"].to_numpy(), [step.y, step.bid_rule_curve,
                                                   step.bid_point_curve]])
    span = float(xs.max() - xs.min()) or 1.0
    lo, hi = float(xs.min() - 0.05 * span), float(xs.max() + 0.05 * span)

    def guide(name: str, level: float, bid: float) -> pd.DataFrame:
        return pd.DataFrame({"series": name, "order": [0, 1, 2], "mwh": [lo, bid, bid],
                             "level": [level, level, 0.0]})

    paths = pd.concat([
        guide(dd.ARM_NAMES["median_uncal"], 0.5, step.bid_point_curve),
        guide(dd.ARM_NAMES[step.tau_arm], step.tau_used, step.bid_rule_curve),
        pd.DataFrame({"series": dd.REALIZED, "order": [0, 1], "mwh": [step.y, step.y],
                      "level": [0.0, 1.0]}),
    ], ignore_index=True)
    return curve, paths, (lo, hi)
