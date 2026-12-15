"""Summary: entry page of the read-only dashboard (D-52, D-53, D-55).

Run from the repository root:
    streamlit run app/Summary.py
"""

import dashboard_common as common
import streamlit as st

from src.app import dashboard_charts as charts
from src.app import dashboard_data as dd
from src.app import dashboard_story as story

common.header(common.STORY[0][1], "Summary")
comp = common.report(dd.COMPARISONS.as_posix())
common.answer(story.summary_answer(comp))

# ---------------------------------------------------------------- three cards (2026)
st.caption(f"Cards: {dd.PERIODS[2026]}, LightGBM. Cost reduction = 1 − cost of the first bid "
           "or track / cost of the second; positive means a lower cost. Source: "
           "reports/test/comparisons.csv.")
for column, key in zip(st.columns(len(story.CARD_KEYS)), story.CARD_KEYS, strict=True):
    c = story.card(comp, key)
    with column, st.container(border=True, height="stretch"):
        st.markdown(f"**{c.label}**", help=f"Technical name: {c.technical}")
        st.metric("Cost reduction", c.value)
        st.caption(c.sentence)
        with st.container(horizontal=True, gap="small"):
            st.badge(c.category, color=c.category_color,
                     help="Reading rule of the test plan, 95% interval with 1-day blocks")
            if c.fragile:
                st.badge("fragile: 7-day blocks read differently", color="orange",
                         icon=":material/warning:")

# ---------------------------------------------------------------- main chart
main = story.main_comparisons(comp)
common.chart("Cost reduction of the five main comparisons, with 95% intervals",
             charts.interval_chart(main, "Cost reduction (positive: lower cost)"),
             alt="Point estimate and 95 percent intervals of the cost reduction of the five "
                 "main comparisons, 2025 validation pale and 2026 pre-registered test solid, "
                 "with a line at zero")
st.caption(f"Dot: estimate. Thick bar: 95% interval with 1-day blocks; thin line: 7-day blocks. "
           f"Solid: {dd.PERIODS[2026]}; pale: {dd.PERIODS[2025]}. Right of the red zero line: "
           "the first-named bid or track cost less. Hover a row for its technical name.")

# ---------------------------------------------------------------- details
with common.details("numbers behind the chart", icon=":material/table:"):
    st.dataframe(
        main[["row", "period", "reduction", "reduction_ci_low_1d", "reduction_ci_high_1d",
              "reduction_ci_low_7d", "reduction_ci_high_7d", "category_1d", "category_7d",
              "fragile", "technical"]],
        hide_index=True,
        column_config={"row": "Comparison", "reduction": common.reduction("Cost reduction"),
                       "reduction_ci_low_1d": common.reduction(),
                       "reduction_ci_high_1d": common.reduction(),
                       "reduction_ci_low_7d": common.reduction(),
                       "reduction_ci_high_7d": common.reduction(),
                       "category_1d": "Reading (1-day blocks)",
                       "category_7d": "Reading (7-day blocks)",
                       "technical": "Technical name"},
        alt="The five main comparisons with their intervals and readings in both periods")

with common.details("how to read this dashboard", icon=":material/menu_book:"):
    st.markdown(
        "**Research question.** Do calibrated probabilistic forecast intervals reduce the "
        "imbalance cost of day-ahead bidding compared with a single point forecast?\n\n"
        "Main case: hourly wind generation in Türkiye. Second case: solar generation (daytime "
        "hours only). Models: LightGBM (shown by default, with weather forecasts: track B) and "
        "linear quantile regression, with 19 quantile levels, calibrated per level. Decision: "
        "the bid is the quantile of the forecast at the estimated cost ratio τ̂ (newsvendor "
        "rule), compared with bidding the median.")
    st.markdown("**The bids**")
    st.dataframe(
        [{"Name in the dashboard": name, "Technical name": arm} for arm, name in
         dd.ARM_NAMES.items()],
        hide_index=True, alt="Plain names of the five bids and their technical names")
    st.markdown(
        "**Labels**\n"
        f"- **{dd.PERIODS[2025]}**: the validation year, used to choose the settings.\n"
        f"- **{dd.PERIODS[2026]}**: the test year, run once with the frozen settings of the "
        "test plan.\n"
        f"- **{dd.POSTHOC_LABEL}**: diagnostics added after the test run.\n"
        f"- **{dd.WORKED_LABEL}**: the worked example of one hour.\n"
        f"- **{dd.WHATIF_LABEL}**: the what-if of a fixed τ.\n"
        "- Readings: **supported** (interval above zero), **contradicted** (below zero), "
        "**no clear difference** (interval contains zero); **fragile** when 1-day and 7-day "
        "blocks read differently.")
    st.markdown(
        "**Colors** (the same on every page): realized generation black; point-forecast bid "
        "grey; our rule green (the uncalibrated τ̂ bid light green); forecast bands and "
        "forecast quantiles blue tones; perfect-foresight bound pale grey. Lines: "
        f"{dd.PERIODS[2025]} dashed, {dd.PERIODS[2026]} solid; bars and intervals: 2025 "
        "pale, 2026 solid.")
    st.markdown(
        "**Data scope**\n"
        f"- {dd.NO_HOURLY_2026}\n"
        "- The hourly files of 2025 are re-derived from saved quantiles and prices and "
        "reproduce the saved yearly totals (`reports/dashboard/manifest.csv`).\n"
        "- The dashboard only reads saved files under `reports/`: it trains no model, produces "
        "no forecast and computes nothing for 2026.")
    st.markdown("**Pages**")
    for page, question in common.STORY:
        st.page_link(page, label=question, icon=":material/arrow_right:")

common.next_page("Summary.py")
common.footer()
