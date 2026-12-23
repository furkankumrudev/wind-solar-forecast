"""Summary: entry page of the read-only dashboard (D-52, D-53, D-55, D-60).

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
st.markdown(story.WHAT_IS_COMPARED)
common.answer(story.summary_answer(comp))
common.result_cards([story.card(comp, key) for key in story.CARDS])

main = story.main_comparisons(comp)
common.chart("Cost reduction of the five main comparisons, with 95% intervals",
             charts.interval_chart(main, "Cost reduction (positive: lower cost)",
                                   colors=charts.DARK),
             alt="Point estimate and 95 percent intervals of the cost reduction of the five "
                 "main comparisons, 2025 validation faint and 2026 pre-registered test solid, "
                 "with a line at zero")
st.caption("Dot: estimate. Thick bar: 95% interval with 1-day blocks; thin line: 7-day blocks. "
           "Right of the red zero line: the first-named bid or track cost less. Cards and chart: "
           f"LightGBM, {dd.COMPARISONS.as_posix()}; the cards show the {dd.PERIODS[2026]}.")


def numbers() -> None:
    common.table(main, {"row": "Comparison", "period": "Period", **common.INTERVAL_COLUMNS,
                        **common.READING_COLUMNS, "technical": "Technical name"},
                 alt="The five main comparisons with their intervals and readings in both "
                     "periods")
    st.caption("Cost reduction = 1 − cost of the first-named bid or track / cost of the second; "
               "positive: lower cost.")


def how_to_read() -> None:
    st.markdown(
        "**Research question.** Do calibrated probabilistic forecast intervals reduce the "
        "imbalance cost of day-ahead bidding compared with a single point forecast?\n\n"
        "Main case: hourly wind generation in Türkiye. Second case: solar generation (daytime "
        "hours only). Models: LightGBM (shown by default, with weather forecasts: track B) and "
        "linear quantile regression, with 19 quantile levels, calibrated per level. Decision: "
        "the bid is the quantile of the forecast at the estimated cost ratio τ̂ (newsvendor "
        "rule), compared with bidding the median.")
    st.markdown("**Key terms**\n" + "\n".join(
        f"- **{term}**: {meaning}" for term, meaning in story.KEY_TERMS))
    st.markdown("**The bids**")
    st.dataframe(
        [{"Name in the dashboard": name, "Technical name": arm} for arm, name in
         dd.ARM_NAMES.items()],
        hide_index=True, alt="Plain names of the five bids and their technical names")
    st.markdown(
        "**Labels**\n"
        f"- **{dd.PERIODS[2025]}**: the validation year, used to choose the settings.\n"
        f"- **{dd.PERIODS[2026]}**: the test year, run once; settings, comparisons and reading "
        "rules were fixed in advance in the test plan.\n"
        f"- **{dd.POSTHOC_LABEL}**: diagnostics added after the test run.\n"
        f"- **{dd.WORKED_LABEL}**: the worked example of one hour.\n"
        f"- **{dd.WHATIF_LABEL}**: the what-if of a fixed τ.\n"
        "- Readings: **supported** (interval above zero), **contradicted** (below zero), "
        "**no clear difference** (interval contains zero); **fragile** when 1-day and 7-day "
        "blocks read differently.")
    st.markdown(
        "**Colors** (the same on every page): realized generation white; point-forecast bid "
        "grey; our rule green (the uncalibrated τ̂ bid light green); forecast bands and "
        "forecast quantiles blue tones; perfect-foresight bound dark grey. Lines: "
        f"{dd.PERIODS[2025]} dashed, {dd.PERIODS[2026]} solid; bars and intervals: 2025 "
        "faint, 2026 solid.")
    st.markdown(
        "**Data scope**\n"
        f"- {dd.NO_HOURLY_2026}\n"
        "- The hourly files of 2025 are re-derived from saved quantiles and prices and "
        "reproduce the saved yearly totals (`reports/dashboard/manifest.csv`).\n"
        "- The dashboard only reads saved files under `reports/`: it trains no model, produces "
        "no forecast and computes nothing for 2026.")


common.details("numbers behind the chart", numbers, icon=":material/table:")
common.details("how to read this dashboard", how_to_read, icon=":material/menu_book:")
common.next_page("Summary.py")
common.footer()
