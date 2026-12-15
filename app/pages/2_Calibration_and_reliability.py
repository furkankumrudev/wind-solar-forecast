"""Calibration and reliability, 2025 validation and 2026 pre-registered test: saved summaries
of reports/test/ only (forecast_quality, reliability, monthly_coverage, frozen_windows)."""

import dashboard_common as common
import streamlit as st

from src.app import dashboard_charts as charts
from src.app import dashboard_data as dd

common.header("Calibration and reliability (2025 and 2026)", "Calibration and reliability")
st.caption(f"Periods: {dd.PERIODS[2025]} and {dd.PERIODS[2026]}. Saved summaries of "
           "reports/test/; nothing is recomputed. " + dd.NO_HOURLY_2026)

quality = common.report(dd.FORECAST_QUALITY.as_posix())
case = st.segmented_control("Case", options=["wind", "solar"], key="cr_case", required=True,
                            default="wind", format_func=str.capitalize)

# ---------------------------------------------------------------- forecast quality
st.subheader("Forecast quality")
methods = sorted(quality.loc[quality["case"] == case, "method"])
chosen = st.multiselect("Methods", options=methods, default=methods, key=f"cr_methods_{case}")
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
st.caption("Source: reports/test/forecast_quality.csv. Pinball loss: mean over the 19 levels "
           "and the evaluated hours (MWh).")

# ---------------------------------------------------------------- reliability
st.subheader("Reliability of the quantiles")
models = dd.calibrated_models(quality, case)
model = st.selectbox("Model (uncalibrated and calibrated)", options=models,
                     index=models.index("lightgbm_B") if "lightgbm_B" in models else 0,
                     key=f"cr_model_{case}")
rel = dd.reliability_long(common.report(dd.RELIABILITY.as_posix()), case, model)
common.chart(
    f"{case.capitalize()}, {model}: observed share below each quantile minus the nominal level",
    charts.reliability_chart(rel),
    alt="Deviation of the observed share below each quantile from its nominal level, "
        "uncalibrated and calibrated, in both periods")
st.caption("Zero means the share of hours below the quantile equals its level. Dashed: "
           f"{dd.PERIODS[2025]}; solid: {dd.PERIODS[2026]}. Source: reports/test/reliability.csv.")

# ---------------------------------------------------------------- monthly coverage
st.subheader("Monthly coverage")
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

# ---------------------------------------------------------------- frozen windows
st.subheader("Frozen calibration windows")
st.dataframe(common.frozen_windows(), hide_index=True,
             alt="Calibration window of each model as frozen for the test and applied in "
                 "both periods")
st.caption("Sources: reports/test/validation_2025/frozen_windows.csv and "
           "reports/test/test_2026/frozen_windows.csv. window: the columns kind, window_days "
           "and pool_hours in words; rolling windows of wind end on D-2; seasonal: the day one "
           "year earlier ± 45 days; union: the seasonal and the rolling window; h±1: hours "
           "h − 1 to h + 1 pooled (TEST_PLAN section 3, D-48).")

common.footer()
