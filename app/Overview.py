"""Entry page of the read-only dashboard (D-52, D-53).

Run from the repository root:
    streamlit run app/streamlit_app.py
"""

import dashboard_common as common
import streamlit as st

from src.app import dashboard_data as dd

common.header("Probabilistic wind and solar forecasts and their decision value",
              "Dashboard: wind and solar forecasts")

st.markdown(
    "**Research question.** Do calibrated probabilistic forecast intervals reduce the imbalance "
    "cost of day-ahead bidding compared with a single point forecast?\n\n"
    "Main case: hourly wind generation in Türkiye. Second case: solar generation (daytime "
    "hours only). Models: LightGBM and linear quantile regression with 19 quantile levels, "
    "with and without weather forecasts, calibrated per quantile level. Decision: the bid is "
    "a quantile of the forecast distribution at the estimated cost ratio τ̂ (newsvendor rule), "
    "compared with bidding the median.")

st.subheader("Views")
with st.container(border=True):
    st.page_link("pages/1_Hourly_forecast.py", label="Hourly forecast (2025 validation)",
                 icon=":material/show_chart:")
    st.caption("Forecast fan, realized generation and bids for up to 31 days of 2025; "
               "the decision of one hour and the worked example.")
with st.container(border=True):
    st.page_link("pages/2_Calibration_and_reliability.py",
                 label="Calibration and reliability (2025 and 2026)",
                 icon=":material/tune:")
    st.caption("Forecast quality, reliability of the quantiles, monthly coverage and the "
               "frozen calibration windows.")
with st.container(border=True):
    st.page_link("pages/3_Imbalance_cost_and_tau.py",
                 label="Imbalance cost and τ (2025 and 2026)", icon=":material/payments:")
    st.caption("Decision totals, pre-registered comparisons, sensitivity analyses, τ by hour, "
               "post-hoc diagnostics and an exploratory what-if of a fixed τ.")

st.subheader("Data scope")
st.markdown(
    f"- {dd.NO_HOURLY_2026}\n"
    "- The hourly files of 2025 are re-derived from saved quantiles and prices and reproduce "
    "the saved yearly totals (`reports/dashboard/manifest.csv`).\n"
    "- The dashboard only reads saved files under `reports/`: it trains no model, produces no "
    "forecast and computes nothing for 2026.")

st.subheader("Labels")
st.markdown(
    f"- **{dd.PERIODS[2025]}**: the validation year, used to choose the settings.\n"
    f"- **{dd.PERIODS[2026]}**: the test year, run once with the frozen settings of the test "
    "plan.\n"
    f"- **{dd.POSTHOC_LABEL}**: diagnostics added after the test run.\n"
    f"- **{dd.WORKED_LABEL}**: the worked example of one hour.\n"
    f"- **{dd.WHATIF_LABEL}**: the what-if of a fixed τ.")

common.footer()
