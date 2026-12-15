"""Reliability, 2025 validation and 2026 pre-registered test (D-55): can the forecast
probabilities be trusted? Main chart: reliability of LightGBM B, uncalibrated and calibrated.
Details: other models, monthly coverage, forecast quality and the frozen windows. Saved
summaries of reports/test/ only."""

import dashboard_common as common
import streamlit as st

from src.app import dashboard_charts as charts
from src.app import dashboard_data as dd
from src.app import dashboard_story as story

PAGE = "pages/2_Reliability.py"
MAIN_MODEL = "lightgbm_B"
common.header(common.STORY[2][1], "Reliability")

quality = common.report(dd.FORECAST_QUALITY.as_posix())
case = st.segmented_control("Case", options=["wind", "solar"], key="rl_case", required=True,
                            default="wind", format_func=str.capitalize)
common.answer(story.reliability_answer(quality, case))

# ---------------------------------------------------------------- main chart
reliability = common.report(dd.RELIABILITY.as_posix())
st.markdown(f"**{case.capitalize()}, LightGBM B: observed share below each quantile minus its "
            "level**")
st.caption("Reading: above zero: quantile too high; below zero: too low.")
st.altair_chart(charts.reliability_chart(dd.reliability_long(reliability, case, MAIN_MODEL)),
                alt="Deviation of the observed share below each quantile from its nominal "
                    "level, uncalibrated and calibrated, 2025 dashed and 2026 solid")
st.caption(f"Zero: the share of hours below the quantile equals its level. Dashed: "
           f"{dd.PERIODS[2025]}; solid: {dd.PERIODS[2026]}. Source: reports/test/reliability.csv "
           "and reports/test/forecast_quality.csv.")

# ---------------------------------------------------------------- details
models = dd.calibrated_models(quality, case)
with common.details("other models", icon=":material/stacked_line_chart:"):
    others = [m for m in models if m != MAIN_MODEL]
    other = st.selectbox("Model (uncalibrated and calibrated)", options=others,
                         key=f"rl_other_{case}")
    common.chart(f"{case.capitalize()}, {other}: observed share below each quantile minus its "
                 "level",
                 charts.reliability_chart(dd.reliability_long(reliability, case, other)),
                 alt="Reliability of another model, uncalibrated and calibrated, in both "
                     "periods")
    st.caption("A: track A long (no weather forecasts); B: track B (with weather forecasts). "
               "linear: linear quantile regression.")

with common.details("monthly coverage", icon=":material/calendar_month:"):
    model = st.selectbox("Model", options=models, index=models.index(MAIN_MODEL),
                         key=f"rl_cov_model_{case}")
    cov = dd.coverage_long(common.report(dd.MONTHLY_COVERAGE.as_posix()), case, model)
    left, right = st.columns(2)
    with left:
        common.chart("Monthly coverage, 80% central interval (nominal 80%)",
                     charts.coverage_chart(cov, 80),
                     alt="Monthly coverage of the central 80 percent interval against the "
                         "nominal line")
    with right:
        common.chart("Monthly coverage, 90% central interval (nominal 90%)",
                     charts.coverage_chart(cov, 90),
                     alt="Monthly coverage of the central 90 percent interval against the "
                         "nominal line")
    st.caption(f"{case.capitalize()}, {model}. Dashed: {dd.PERIODS[2025]}; solid: "
               f"{dd.PERIODS[2026]}; dotted grey line: nominal coverage. "
               "Source: reports/test/monthly_coverage.csv.")

with common.details("forecast quality table", icon=":material/table:"):
    methods = sorted(quality.loc[quality["case"] == case, "method"])
    chosen = st.multiselect("Methods", options=methods, default=methods,
                            key=f"rl_methods_{case}")
    q_long = dd.with_model(dd.by_period(quality[(quality["case"] == case)
                                                & quality["method"].isin(chosen)],
                                        ["case", "method"]))
    st.dataframe(
        q_long, hide_index=True,
        column_config={"hours": common.count(), "coverage_80": common.share(),
                       "coverage_90": common.share(),
                       "crossing_share_before_sort": common.share(),
                       "share_hours_calibrated": common.share(), "mae_mwh": common.mwh(),
                       "rmse_mwh": common.mwh(), "pinball_mwh": common.mwh(),
                       "width_80_mwh": common.mwh(), "width_90_mwh": common.mwh(),
                       "reliability_mad": common.share(
                           help="Mean absolute deviation of the observed share below each "
                                "quantile from its level")},
        alt="Forecast quality per method and period: errors, pinball loss, coverage and width")
    st.caption("Source: reports/test/forecast_quality.csv. Pinball loss: mean over the 19 "
               "levels and the evaluated hours (MWh).")

with common.details("frozen calibration windows", icon=":material/ac_unit:"):
    st.dataframe(common.frozen_windows(), hide_index=True,
                 alt="Calibration window of each model as frozen for the test and applied in "
                     "both periods")
    st.caption("Sources: reports/test/validation_2025/frozen_windows.csv and "
               "reports/test/test_2026/frozen_windows.csv. window: the columns kind, "
               "window_days and pool_hours in words; rolling windows of wind end on D-2; "
               "seasonal: the day one year earlier ± 45 days; union: the seasonal and the "
               "rolling window; h±1: hours h − 1 to h + 1 pooled (TEST_PLAN section 3, D-48).")

common.next_page(PAGE)
common.footer()
