"""Reliability, 2025 validation and 2026 pre-registered test (D-55, D-60): can the forecast
probabilities be trusted? Two cards with the coverage of the 80% and 90% intervals; main chart:
reliability of LightGBM B, uncalibrated and calibrated. Details: other models, monthly coverage,
forecast quality and the frozen windows. Saved summaries of reports/test/ only."""

import dashboard_common as common
import streamlit as st

from src.app import dashboard_charts as charts
from src.app import dashboard_data as dd
from src.app import dashboard_story as story

PAGE = "pages/2_Reliability.py"
MAIN_MODEL = "lightgbm_B"
PLOT_PX = 240
common.header(common.STORY[2][1], "Reliability")

quality = common.report(dd.FORECAST_QUALITY.as_posix())
reliability = common.report(dd.RELIABILITY.as_posix())
case = common.pick_case()
name = story.CASE_NAME[case]
common.answer(story.reliability_answer(quality, case))

for column, level in zip(st.columns(2), (80, 90), strict=True):
    before, after = story.coverage(quality, case, level)
    with column, st.container(border=True, height="stretch"):
        st.metric(f"{level}% interval contained the outcome in",
                  f"{story.pct(after, 1)} of hours",
                  help=f"Central interval of LightGBM with weather after calibration, "
                       f"{dd.PERIODS[story.TEST_YEAR]}")
        st.caption(f"after calibration; {story.pct(before, 1)} before it. Target: {level}%.")

common.chart(f"{name}, {story.model_name(MAIN_MODEL)}: observed share below each quantile minus "
             "its level",
             charts.reliability_chart(dd.reliability_long(reliability, case, MAIN_MODEL),
                                      colors=charts.DARK),
             alt="Deviation of the observed share below each quantile from its nominal level, "
                 "uncalibrated and calibrated, 2025 dashed and 2026 solid", height=PLOT_PX)
st.caption("Zero: the share of hours below the quantile equals its level, as it should. Reading: "
           "above zero: quantile too high; below zero: too low. Sources: "
           f"{dd.RELIABILITY.as_posix()} and {dd.FORECAST_QUALITY.as_posix()}.")

models = dd.calibrated_models(quality, case)


def other_models() -> None:
    other = st.selectbox("Model (uncalibrated and calibrated)",
                         options=[m for m in models if m != MAIN_MODEL],
                         format_func=story.model_name, key="rl_other", persist_state="session")
    common.chart(f"{name}, {story.model_name(other)}: observed share below each quantile minus "
                 "its level",
                 charts.reliability_chart(dd.reliability_long(reliability, case, other),
                                          colors=charts.DARK),
                 alt="Reliability of another model, uncalibrated and calibrated, in both "
                     "periods", height=PLOT_PX)
    st.caption("Linear QR: linear quantile regression.")


def monthly_coverage() -> None:
    model = st.selectbox("Model", options=models, index=models.index(MAIN_MODEL),
                         format_func=story.model_name, key="rl_cov_model",
                         persist_state="session")
    cov = dd.coverage_long(common.report(dd.MONTHLY_COVERAGE.as_posix()), case, model)
    for column, level in zip(st.columns(2), (80, 90), strict=True):
        with column:
            common.chart(f"Monthly coverage, {level}% central interval (nominal {level}%)",
                         charts.coverage_chart(cov, level, colors=charts.DARK),
                         alt=f"Monthly coverage of the central {level} percent interval against "
                             "the nominal line", height=180)
    st.caption(f"{name}, {story.model_name(model)}. Dotted grey line: nominal coverage. Source: "
               f"{dd.MONTHLY_COVERAGE.as_posix()}.")


def forecast_quality() -> None:
    rows = dd.by_period(quality[quality["case"] == case], ["case", "method"])
    rows = rows.assign(name=rows["method"].map(story.method_name))
    common.table(
        rows.sort_values(["period", "pinball_mwh"]),
        {"name": "Forecast", "period": "Period",
         "pinball_mwh": common.mwh("Pinball loss (MWh)",
                                   help="Mean over the 19 levels and the evaluated hours"),
         "mae_mwh": common.mwh("MAE (MWh)", help="Mean absolute error of the median"),
         "rmse_mwh": common.mwh("RMSE (MWh)", help="Root mean squared error of the median"),
         "coverage_80": common.share("80% coverage"),
         "coverage_90": common.share("90% coverage"),
         "width_80_mwh": common.mwh("80% width (MWh)"),
         "width_90_mwh": common.mwh("90% width (MWh)"),
         "reliability_mad": common.share(
             "Mean deviation", help="Mean absolute deviation of the observed share below each "
                                    "quantile from its level"),
         "crossing_share_before_sort": common.share(
             "Crossing hours", help="Share of hours with crossing quantiles before sorting"),
         "share_hours_calibrated": common.share("Hours calibrated"),
         "hours": common.count("Hours"), "method": "Technical name"},
        alt="Forecast quality per method and period: errors, pinball loss, coverage and width")
    st.caption("Lowest pinball loss first within each period: the lower, the better the whole "
               f"distribution. Source: {dd.FORECAST_QUALITY.as_posix()}.")


def calibration_windows() -> None:
    rows = common.frozen_windows()
    models = (rows["family"] + "_" + rows["track"]).map(story.model_name)
    common.table(
        rows.assign(model=models, case=rows["case"].map(story.CASE_NAME)),
        {"case": "Case", "model": "Model", "period": "Period", "window": "Window",
         "kind": "Type", "window_days": common.count("Days"),
         "pool_hours": common.count("Pooled hours (±)"),
         "matches_2025_choice": "Same as chosen in 2025"},
        alt="Calibration window of each model as frozen for the test and applied in both "
            "periods")
    st.caption("Window: the next three columns in words. Rolling windows of wind end on D-2; "
               "seasonal: the day one year earlier ± 45 days; union: the seasonal and the "
               "rolling window; h±1: hours h − 1 to h + 1 pooled (TEST_PLAN section 3, D-48). "
               "Sources: reports/test/validation_2025/frozen_windows.csv and "
               "reports/test/test_2026/frozen_windows.csv.")


common.details("other models", other_models, icon=":material/stacked_line_chart:")
common.details("monthly coverage", monthly_coverage, icon=":material/calendar_month:")
common.details("forecast quality table", forecast_quality, icon=":material/table:")
common.details("frozen calibration windows", calibration_windows, icon=":material/ac_unit:")
common.next_page(PAGE)
common.footer()
