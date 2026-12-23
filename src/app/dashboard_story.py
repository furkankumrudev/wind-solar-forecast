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
# the cards of the Summary page: key -> (title, what the cost is compared with)
CARDS: dict[str, tuple[str, str]] = {
    "wind_rule": ("Wind: our bidding rule", "than the point-forecast bid"),
    "wind_weather": ("Wind: weather forecasts", "than our rule without weather forecasts"),
    "solar_calibration": ("Solar: calibration", "than the τ̂ bid without calibration"),
}
CALIBRATION_KEY = {"wind": "wind_calibration", "solar": "solar_calibration"}
CATEGORY_COLORS = {"supported": "green", "contradicted": "red", "no clear difference": "gray"}
TEST_YEAR = 2026

# Plain names of the cases, models, comparisons and analyses (dashboard and static site).
CASE_NAME = {"wind": "Wind", "solar": "Solar"}
FAMILY = {"lightgbm": "LightGBM", "linear": "Linear QR"}
TRACK = {"B": "with weather (track B)", "A": "without weather (track A)"}
COMPARISON_WORDS = {"tau_cal_vs_median_uncal": "our rule vs point-forecast bid",
                    "tau_cal_vs_tau_uncal": "calibration of the τ̂ bid",
                    "B_vs_A": "weather forecasts (track B vs A)"}
ANALYSES = {"tau_window": "τ window", "weather_run": "Weather run",
            "daytime_share": "Solar daytime threshold"}  # in this order

WHAT_IS_COMPARED = (
    "A producer bids tomorrow's generation today and pays for the difference when it produces "
    "more or less. Two bids from the same forecast model are compared here: the "
    "**point-forecast bid**, which is the median of the forecast, and **our rule**, the τ̂ bid, "
    "which goes above or below the median depending on whether a surplus or a shortfall has "
    "been more expensive.")
KEY_TERMS = (
    ("Imbalance cost", "what the difference between the bid and the generation costs."),
    ("Point-forecast bid", "the median of the forecast."),
    ("Our rule", "the calibrated forecast at level τ̂."),
    ("τ̂", ("surplus cost / (surplus cost + shortfall cost), estimated from the 30 days before "
           "the bid. Below 0.5 a shortfall costs more, so our rule bids below the median.")),
    ("Calibration", "corrects the forecast probabilities with past forecast errors."),
    ("Track B, track A", "the model with and without weather forecasts."),
)


def model_name(model: str) -> str:
    """'lightgbm_B' -> 'LightGBM with weather (track B)'."""
    family, track = model.rsplit("_", 1)
    return f"{FAMILY[family]} {TRACK[track]}"


BASELINE_NAME = {"last_value": "Persistence: last value (D−1 09:00)",
                 "same_hour_d2": "Persistence: same hour, D−2",
                 "same_hour_d7": "Seasonal naive: same hour, D−7",
                 "climatology": "Climatology"}


def method_name(method: str) -> str:
    """'lightgbm_B_cal' -> 'LightGBM with weather (track B), calibrated'; baselines by name."""
    model, variant = dd.split_method(method)
    return BASELINE_NAME.get(model) or f"{model_name(model)}, {variant}"


# file name -> what the table holds (no result numbers); every CSV of reports/test/posthoc/,
# the diagnostics first, then the checks of the recomputed numbers
POSTHOC_NOTES: dict[str, str] = {
    "wind_tau_relation.csv": "Wind: estimated τ̂ against the realized τ*, by year (means, "
                             "correlations, shares).",
    "wind_tau_bins.csv": "Wind: mean realized τ* by decile of the estimated τ̂, by year.",
    "wind_pinball.csv": "Wind: mean pinball loss at the estimated and at the realized τ and the "
                        "cost of each bid, by year and model family.",
    "wind_differences.csv": "Wind: differences between the bids (calibration, the τ̂ rule) in "
                            "pinball loss, cost and bid, by year and model family.",
    "solar_residuals_by_month.csv": "Solar: median and mean residual by month, of the "
                                    "residuals feeding the calibration windows and of 2026.",
    "solar_zero_price_hours.csv": "Solar: daytime hours with a day-ahead price of at most "
                                  "1 TL/MWh, by month and year.",
    "solar_zero_price_residuals.csv": "Solar: residuals by month and price group (price at most "
                                      "1 TL/MWh or above).",
    "wind_check.csv": "Wind: the recomputed costs against the pre-registered totals.",
    "solar_check.csv": "Solar: the recomputed pinball losses against the pre-registered "
                       "results.",
    "solar_zero_price_check.csv": "Solar: the recomputed pinball losses of the price check "
                                  "against the pre-registered results.",
    "recompute_deviation.csv": "The post-hoc recomputations against the pre-registered "
                               "results, against the rounding of the saved values.",
    "recompute_display_margins.csv": "The post-hoc numbers quoted in Progress Report 2 against "
                                     "the saved values and their rounding.",
}


def comparison_name(row: pd.Series) -> str:
    """'Wind, LightGBM B: our rule vs point-forecast bid'; the track is left out of the weather
    comparison (it compares the tracks)."""
    track = "" if row["comparison"] == "B_vs_A" else f" {row['track']}"
    return (f"{CASE_NAME[row['case']]}, {FAMILY[row['family']]}{track}: "
            f"{COMPARISON_WORDS[row['comparison']]}")


def sensitivity_name(row: pd.Series) -> str:
    """'Wind B: 30 days (main)'."""
    main = " (main)" if bool(row["main_setting"]) else ""
    return f"{CASE_NAME[row['case']]} {row['track']}: {row['setting']}{main}"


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


def lower_or_higher(reduction: float) -> str:
    """Cost change in words from a reduction 1 - new / old: '7.53% lower', '10.99% higher'."""
    if round(abs(reduction) * 100, 2) == 0:
        return "less than 0.005% apart"
    return f"{amount(reduction)} {'lower' if reduction > 0 else 'higher'}"


def interval_words(low: float, high: float) -> str:
    """Interval of a reduction in the same words: '1.89% to 13.02% lower', '8.14% to 13.80%
    higher' or, around zero, '2.00% higher to 5.00% lower'."""
    if low >= 0:
        return f"{amount(low)} to {amount(high)} lower"
    if high <= 0:
        return f"{amount(high)} to {amount(low)} higher"
    return f"{amount(low)} higher to {amount(high)} lower"


@dataclass(frozen=True)
class Card:
    """One result, read from top to bottom: title, imbalance cost `value`, `than` what, the
    interval or another note, and the reading of the test plan as a badge."""

    title: str
    technical: str
    value: str
    than: str
    note: str
    reading: str
    color: str
    fragile: bool = False


def card(comp: pd.DataFrame, key: str, title: str = "", than: str = "",
         year: int = TEST_YEAR) -> Card:
    """A comparison of comparisons.csv; title and reference from CARDS unless given."""
    r = comparison_row(comp, key)
    low, high = float(r[f"reduction_ci_low_1d_{year}"]), float(r[f"reduction_ci_high_1d_{year}"])
    category = str(r[f"category_1d_{year}"])
    if not title:
        title, than = CARDS[key]
    return Card(title, technical_label(MAIN_COMPARISONS[key][1]),
                lower_or_higher(float(r[f"reduction_{year}"])), than,
                f"95% interval: {interval_words(low, high)}", category,
                CATEGORY_COLORS.get(category, "gray"), bool(r[f"fragile_{year}"]))


def cut_or_raised(reduction: float) -> str:
    return "cut" if reduction > 0 else "raised"


def reading(category: str, fragile: bool) -> str:
    return category + (", fragile" if fragile else "")


def summary_answer(comp: pd.DataFrame, year: int = TEST_YEAR) -> str:
    """Our rule against the point-forecast bid: wind (primary) and solar, each with its reading."""
    wind, solar = (comparison_row(comp, RULE_KEY[c]) for c in ("wind", "solar"))
    red_w, red_s = float(wind[f"reduction_{year}"]), float(solar[f"reduction_{year}"])
    read_w, read_s = (reading(str(r[f"category_1d_{year}"]), bool(r[f"fragile_{year}"]))
                      for r in (wind, solar))
    return (f"In the {dd.PERIODS[year]}, our rule {cut_or_raised(red_w)} the wind imbalance cost "
            f"by {amount(red_w)} against the point-forecast bid ({read_w}); the solar cost was "
            f"{lower_or_higher(red_s)} ({read_s}).")


def coverage(quality: pd.DataFrame, case: str, level: int,
             year: int = TEST_YEAR) -> tuple[float, float]:
    """Share of hours inside the central `level` percent interval of LightGBM B, before and
    after calibration (reports/test/forecast_quality.csv)."""
    q = quality[quality["case"] == case].set_index("method")[f"coverage_{level}_{year}"]
    return float(q["lightgbm_B_uncal"]), float(q["lightgbm_B_cal"])


def reliability_answer(quality: pd.DataFrame, case: str, year: int = TEST_YEAR) -> str:
    before, after = coverage(quality, case, 80, year)
    return (f"In the {dd.PERIODS[year]}, the 80% interval contained the {case} generation in "
            f"{pct(before, 1)} of the hours before calibration and in {pct(after, 1)} after it "
            "(target: 80%).")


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


def tau_step(totals: pd.DataFrame, case: str, year: int = TEST_YEAR) -> float:
    """Reduction of bidding at tau-hat instead of the median, uncalibrated quantiles of LightGBM
    B (tau_uncal vs median_uncal, reports/test/decision_totals.csv)."""
    t = totals[(totals["family"] == "lightgbm") & (totals["case"] == case)
               & (totals["track"] == "B") & (totals["arm"] == "tau_uncal")]
    if len(t) != 1:
        raise ValueError(f"tau_uncal, {case}: {len(t)} rows in decision_totals.csv")
    return float(t[f"reduction_vs_median_uncal_{year}"].iloc[0])


def cost_steps(totals: pd.DataFrame, comp: pd.DataFrame, case: str,
               year: int = TEST_YEAR) -> list[Card]:
    """The way from the point-forecast bid to our rule as cards: bid at tau-hat (not a
    pre-registered comparison: no interval and no reading), calibrate, and both together."""
    point = "than the point-forecast bid"
    first = Card("Step 1: bid at τ̂", "tau_uncal_vs_median_uncal",
                 lower_or_higher(tau_step(totals, case, year)), point,
                 "Point estimate, no interval", "not pre-registered", "gray")
    return [first, card(comp, CALIBRATION_KEY[case], "Step 2: calibrate the forecast",
                        "than step 1", year),
            card(comp, RULE_KEY[case], "Both steps: our rule", point, year)]


CALIBRATION_EFFECT = {"supported": "calibration lowered it",
                      "contradicted": "calibration raised it",
                      "no clear difference": "calibration made no clear difference"}


def cost_short_answer(totals: pd.DataFrame, comp: pd.DataFrame, case: str,
                      year: int = TEST_YEAR) -> str:
    """Which step moved the cost; the numbers of the steps are in the cards (cost_steps)."""
    cal, rule = (comparison_row(comp, k[case]) for k in (CALIBRATION_KEY, RULE_KEY))
    red = float(rule[f"reduction_{year}"])
    moved = "lowered" if tau_step(totals, case, year) > 0 else "raised"
    status = reading(str(rule[f"category_1d_{year}"]), bool(rule[f"fragile_{year}"]))
    return (f"In the {dd.PERIODS[year]}, bidding at τ̂ {moved} the {case} cost and "
            f"{CALIBRATION_EFFECT[str(cal[f'category_1d_{year}'])]}; our rule ended "
            f"{amount(red)} {'below' if red > 0 else 'above'} the point-forecast bid "
            f"({status}).")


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
        c_short=float(r["c_short"]), y=float(r["y_mwh"]),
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
    return (f"In this hour τ̂ = {step.tau_hat:.3f}, so {RULE_SUBJECT[step.tau_arm]} bids "
            f"{step.bid_rule:,.1f} MWh instead of the point-forecast bid of "
            f"{step.bid_point:,.1f} MWh; with {step.y:,.1f} MWh realized, it cost "
            f"{cost_gap(step.diff)} the point-forecast bid.")


def tau_note(step: HourStep) -> str:
    """What tau-hat means in this hour, in words; with the 30-day mean costs behind it where
    they are stored (the hour of the worked example)."""
    if step.tau_hat < 0.5:
        dear, cheap, side = "a missing MWh", "a surplus MWh", "below"
    else:
        dear, cheap, side = "a surplus MWh", "a missing MWh", "above"
    if step.tau_hat == 0.5:
        return "Exactly 0.5: a surplus and a missing MWh cost the same, so the bid is the median."
    so = f"the bid is {side} the median of its forecast"
    if step.window_means is None:
        return (f"{side.capitalize()} 0.5: over the 30 days before the bid, {dear} cost more on "
                f"average than {cheap} in this delivery hour, so {so}.")
    w = step.window_means
    c_s, c_m = f"{w['mean_c_surplus']:,.2f}", f"{w['mean_c_short']:,.2f}"
    return (f"From {w['first_day']} to {w['last_day']}, a surplus MWh cost {c_s} TL and a "
            f"missing MWh {c_m} TL on average in this delivery hour: τ̂ = {c_s} / ({c_s} + "
            f"{c_m}). {side.capitalize()} 0.5, so {so}.")


def bid_note(step: HourStep) -> str:
    """How the two bids are read off the forecast, with the exceptions that occur."""
    text = ("Our rule: the calibrated forecast at level τ̂. Point-forecast bid: the "
            "uncalibrated forecast at 0.5." if step.kind == "cal" else
            "Both bids from the uncalibrated forecast: at level τ̂ and at 0.5.")
    if step.tau_used != step.tau_hat:
        text += f" τ̂ is outside the 19 levels, so level {step.tau_used:.2f} is used."
    if min(step.bid_rule, step.bid_point) == 0:
        text += " A bid below zero is set to zero."
    return text


def cost_note(step: HourStep) -> str:
    """What was generated and what the tau-hat bid cost in this hour."""
    return (f"{step.y:,.1f} MWh were generated; the τ̂ bid cost {step.cost_rule:,.2f} TL. Plus: "
            "it cost more than the other bid; minus: less.")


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
