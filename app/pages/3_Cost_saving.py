"""Cost saving, 2025 validation and 2026 pre-registered test (D-55, D-60): where does the saving
come from? Three cards: the two steps from the point-forecast bid to our rule and both together.
Main chart: total cost of the five bids of LightGBM B. Details: all models and tracks, all
pre-registered comparisons, sensitivity, τ by hour, post-hoc diagnostics (reports/test/posthoc/)
and an exploratory what-if on the exported hourly 2025 files."""

import dashboard_common as common
import streamlit as st

from src.app import dashboard_charts as charts
from src.app import dashboard_data as dd
from src.app import dashboard_story as story

PAGE = "pages/3_Cost_saving.py"
common.header(common.STORY[3][1], "Cost saving")

saved_totals = common.report(dd.DECISION_TOTALS.as_posix())
totals = dd.decision_totals_long(saved_totals)
comp_wide = common.report(dd.COMPARISONS.as_posix())
case = common.pick_case()
common.answer(story.cost_short_answer(saved_totals, comp_wide, case))
common.result_cards(story.cost_steps(saved_totals, comp_wide, case))

main = totals[(totals["family"] == "lightgbm") & (totals["case"] == case)
              & (totals["track"] == "B")]
common.chart(f"Total imbalance cost of the five bids, {case}, {story.model_name('lightgbm_B')}",
             charts.totals_chart(main, value_labels=True, colors=charts.DARK),
             alt="Total imbalance cost of each bid, 2025 validation faint and 2026 "
                 "pre-registered test solid")
st.caption(f"Faint: {dd.PERIODS[2025]}; solid: {dd.PERIODS[2026]}. The periods cover different "
           "numbers of hours, so compare bids within a period. "
           f"{dd.ARM_NAMES['oracle_cal']}: bids at the realized τ*, known only after delivery. "
           f"Hover a bar for its technical name. Source: {dd.DECISION_TOTALS.as_posix()}.")


def all_models() -> None:
    with st.container(horizontal=True, vertical_alignment="bottom"):
        family = st.segmented_control("Model", options=list(story.FAMILY), key="cs_family",
                                      default="lightgbm", required=True,
                                      format_func=story.FAMILY.get, persist_state="session")
        track = st.segmented_control("Inputs", options=["B", "A"], key="cs_track", default="B",
                                     required=True,
                                     format_func={"B": "With weather (track B)",
                                                  "A": "Without weather (track A)"}.get,
                                     persist_state="session")
    sel = totals[(totals["family"] == family) & (totals["case"] == case)
                 & (totals["track"] == track)]
    name = f"{case}, {story.model_name(f'{family}_{track}')}"
    common.chart(f"Total imbalance cost per bid, {name}",
                 charts.totals_chart(sel, value_labels=True, colors=charts.DARK),
                 alt="Total imbalance cost of each bid in both periods")
    common.chart(f"Reduction against the point-forecast bid, {name}",
                 charts.reduction_chart(sel, colors=charts.DARK),
                 alt="Cost reduction of each bid relative to the point-forecast bid")
    rows = sel.assign(bid=sel["arm"].map(dd.ARM_NAMES), order=sel["arm"].map(dd.ARM_ORDER.index))
    common.table(
        rows.sort_values(["period", "order"]),
        {"period": "Period", "bid": "Bid", "total_cost_tl": common.tl("Total cost (TL)"),
         "reduction_vs_median_uncal": common.reduction("Reduction"),
         "cost_per_mwh_tl": common.price("Cost per MWh (TL)", help="Per MWh generated"),
         "cost_share_of_ptf_revenue": common.share(
             "Cost / revenue", help="Imbalance cost over the generation valued at the day-ahead "
                                    "price (PTF)"),
         "total_cost_eur": common.tl("Total cost (EUR)"), "hours": common.count("Hours"),
         "share_hours_tau_clipped": common.share(
             "τ outside 5–95%", help="Share of hours with a quantile level outside the 19 saved "
                                     "levels; the nearest level was used"),
         "hours_bid_set_to_zero": common.count(
             "Bids set to zero", help="Hours with a negative quantile, bid as zero"),
         "arm": "Technical name"},
        alt="Decision totals per bid and period")
    st.caption("Reduction = 1 − cost of the bid / cost of the point-forecast bid "
               f"(median_uncal). Source: {dd.DECISION_TOTALS.as_posix()}.")


def all_comparisons() -> None:
    comp = dd.comparisons_long(comp_wide).rename(columns={"row": "technical"})
    comp.insert(0, "row", comp.apply(story.comparison_name, axis=1))
    common.chart(
        "Cost reduction with 95% paired bootstrap intervals",
        charts.interval_chart(comp, "Cost reduction (positive: lower cost)",
                              colors=charts.DARK),
        alt="Point estimates and 95 percent intervals of each comparison relative to zero")
    st.caption("Thick bar: 95% interval with 1-day blocks; thin line: 7-day blocks; dot: point "
               "estimate. Intervals entirely right of zero read as a lower cost of the first "
               "bid or track named in the comparison.")
    common.table(
        comp.assign(role=comp["role"].str.replace("_", " ")),
        {"row": "Comparison", "period": "Period", **common.INTERVAL_COLUMNS,
         **common.READING_COLUMNS, "role": "Role in the test plan",
         "days": common.count("Days"), "comparison": "Technical name"},
        alt="Pre-registered comparisons with 95 percent intervals and their reading")
    st.caption("tau_cal: our rule; median_uncal: point-forecast bid. Source: "
               f"{dd.COMPARISONS.as_posix()} (reading rule of TEST_PLAN).")


def sensitivity() -> None:
    sens = dd.sensitivity_long(common.report(dd.SENSITIVITY.as_posix()))
    with st.container(horizontal=True, vertical_alignment="bottom"):
        analysis = st.segmented_control("What is varied", options=list(story.ANALYSES),
                                        key="cs_analysis", default="tau_window", required=True,
                                        format_func=story.ANALYSES.get,
                                        persist_state="session")
        family = st.segmented_control("Model", options=list(story.FAMILY),
                                      key="cs_sens_family", default="lightgbm", required=True,
                                      format_func=story.FAMILY.get, persist_state="session")
    sel = sens[(sens["analysis"] == analysis) & (sens["family"] == family)]
    sel = sel.assign(row=sel.apply(story.sensitivity_name, axis=1))
    common.chart(
        f"Reduction of our rule against the point-forecast bid, {story.ANALYSES[analysis]}, "
        f"{story.FAMILY[family]}",
        charts.interval_chart(sel, "Cost reduction (positive: lower cost)",
                              colors=charts.DARK),
        alt="Cost reduction of the calibrated tau bid for each setting with 95 percent "
            "intervals")
    st.caption("One setting is varied at a time; (main): the setting of the main run. B: with "
               f"weather; A: without. Source: {dd.SENSITIVITY.as_posix()}.")
    common.table(sel, {"row": "Setting", "period": "Period", **common.INTERVAL_COLUMNS,
                       "diff_tl": common.tl("Cost difference (TL)"),
                       "hours": common.count("Hours")},
                 alt="Sensitivity analyses of the decision result per setting and period")


def tau_by_hour() -> None:
    tau = common.tau_by_hour()
    common.chart(f"Mean estimated and realized τ by hour, {case}",
                 charts.tau_hour_chart(tau[tau["case"] == case], colors=charts.DARK),
                 alt="Mean estimated and mean realized tau for each delivery hour in both "
                     "periods", height=240)
    st.caption("τ̂: from the 30-day mean costs up to D-2; τ*: from the realized costs of the "
               "hour. Sources: reports/test/validation_2025/tau_by_hour.csv and "
               "reports/test/test_2026/tau_by_hour.csv.")


def posthoc() -> None:
    st.warning(f"Label: {dd.POSTHOC_LABEL}. Added after the test run; they do not change "
               "the pre-registered results.", icon=":material/info:")
    name = st.selectbox("Post-hoc table", options=list(story.POSTHOC_NOTES),
                        format_func=story.POSTHOC_NOTES.get, key="cs_posthoc_file",
                        persist_state="session")
    path = (dd.POSTHOC_DIR / name).as_posix()
    st.dataframe(common.report(path), hide_index=True,
                 alt="Selected post-hoc table, not pre-registered")
    st.caption(f"Source: {path}, every column as saved.")
    for png in dd.posthoc_files()[1]:
        st.image(str(dd.ROOT / png), caption=f"{png.as_posix()} ({dd.POSTHOC_LABEL})",
                 alt=f"Post-hoc figure {png.stem.replace('_', ' ')}, not pre-registered")


def whatif() -> None:
    st.warning(f"{dd.WHATIF_LABEL}. A fixed τ chosen after seeing the 2025 outcomes is not a "
               "rule known in advance.", icon=":material/experiment:")
    lo, hi, step = dd.TAU_SLIDER
    fixed = st.slider("Fixed quantile level τ", min_value=lo, max_value=hi, value=0.5,
                      step=step, key="cs_whatif_tau", format="%.2f", persist_state="session")
    kind = dd.WHATIF_KIND[case]
    arm = dd.CASES[case].tau_arm
    fan, dec = common.hourly(case)
    rule_total = dd.tau_hat_total(fan, dec, kind)
    fixed_total = dd.fixed_tau_total(fan, dec, kind, fixed)
    saved, saved_hours = dd.saved_total(arm, case)

    m1, m2 = st.columns(2)
    m1.metric("τ̂ rule, total 2025 (TL)", f"{rule_total:,.0f}", border=True, height="stretch",
              help=f"Bid: {dd.VARIANTS[kind]} quantile at the estimated τ̂ of each hour")
    m2.metric(f"Fixed τ = {fixed:.2f}, total 2025 (TL)", f"{fixed_total:,.0f}", border=True,
              delta=f"{fixed_total - rule_total:,.0f} TL vs τ̂ rule", delta_color="inverse")
    common.chart(
        f"{dd.CASES[case].title}, {dd.VARIANTS[kind]} quantiles, {dd.PERIODS[2025]}: "
        "total cost of a fixed τ (grey) and of the τ̂ rule (green line)",
        charts.whatif_chart(common.fixed_tau_curve(case), rule_total, fixed, fixed_total,
                            colors=charts.DARK),
        alt="Total 2025 cost of a fixed quantile level across levels, with the tau-hat rule "
            "as a horizontal line and the chosen level as a point")
    st.caption("Orange point: the chosen fixed τ. Bids: the quantile at τ, interpolated between "
               "the 19 levels and set to zero below zero; cost with src/decision/costs.py from "
               f"the exported hourly files (reports/dashboard/). Quantiles: {dd.VARIANTS[kind]}, "
               f"as in the arm {arm}.")
    if dd.same_at_saved_precision(rule_total, saved) and saved_hours == len(dec):
        st.success(f"Check: the τ̂ rule recomputed from the hourly files equals the saved total "
                   f"of {arm}, {saved:,.0f} TL ({dd.SAVED_TOTALS_2025.as_posix()}, 6 significant "
                   f"digits), {saved_hours} hours.", icon=":material/check_circle:")
    else:
        st.error(f"The τ̂ rule recomputed from the hourly files differs from the saved total of "
                 f"{arm}, {saved:,.0f} TL.", icon=":material/error:")


common.details("all models and tracks", all_models, icon=":material/bar_chart:")
common.details("all pre-registered comparisons", all_comparisons,
               icon=":material/compare_arrows:")
common.details("sensitivity analyses", sensitivity, icon=":material/tune:")
common.details("τ by delivery hour", tau_by_hour, icon=":material/schedule:")
common.details("post-hoc diagnostics (not pre-registered)", posthoc, icon=":material/science:")
common.details(f"what-if, a fixed τ against the τ̂ rule ({dd.WHATIF_LABEL.lower()})", whatif,
               icon=":material/experiment:")
common.next_page(PAGE)
common.footer()
