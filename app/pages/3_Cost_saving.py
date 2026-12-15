"""Cost saving, 2025 validation and 2026 pre-registered test (D-55): where does the saving come
from? Main chart: total cost of the five bids of LightGBM B. Details: all models and tracks, all
pre-registered comparisons, sensitivity, τ by hour, post-hoc diagnostics (reports/test/posthoc/)
and an exploratory what-if on the exported hourly 2025 files."""

import dashboard_common as common
import streamlit as st

from src.app import dashboard_charts as charts
from src.app import dashboard_data as dd
from src.app import dashboard_story as story

PAGE = "pages/3_Cost_saving.py"
common.header(common.STORY[3][1], "Cost saving")

totals = dd.decision_totals_long(common.report(dd.DECISION_TOTALS.as_posix()))
comp_wide = common.report(dd.COMPARISONS.as_posix())
case = st.segmented_control("Case", options=["wind", "solar"], key="cs_case", required=True,
                            default="wind", format_func=str.capitalize)
common.answer(story.cost_answer(common.report(dd.DECISION_TOTALS.as_posix()), comp_wide, case))

# ---------------------------------------------------------------- main chart
main = totals[(totals["family"] == "lightgbm") & (totals["case"] == case)
              & (totals["track"] == "B")]
common.chart(f"Total imbalance cost of the five bids, LightGBM B, {case}",
             charts.totals_chart(main),
             alt="Total imbalance cost of each bid, 2025 validation pale and 2026 "
                 "pre-registered test solid")
st.caption(f"Pale: {dd.PERIODS[2025]}; solid: {dd.PERIODS[2026]}. The periods cover different "
           "numbers of hours, so compare bids within a period. "
           f"{dd.ARM_NAMES['oracle_cal']}: bids at the realized τ*, known only after delivery. "
           "Hover a bar for its technical name. Source: reports/test/decision_totals.csv.")

# ---------------------------------------------------------------- details
with common.details("all models and tracks", icon=":material/bar_chart:"):
    with st.container(horizontal=True, vertical_alignment="bottom"):
        family = st.segmented_control("Family", options=["lightgbm", "linear"],
                                      key="cs_family", default="lightgbm", required=True)
        track = st.segmented_control("Track", options=["B", "A"], key="cs_track",
                                     default="B", required=True,
                                     format_func=lambda t: {"B": "B (weather)",
                                                            "A": "A long (no weather)"}[t])
    sel = totals[(totals["family"] == family) & (totals["case"] == case)
                 & (totals["track"] == track)]
    name = f"{family} {case} {track}"
    left, right = st.columns(2)
    with left:
        common.chart(f"Total imbalance cost per bid, {name}", charts.totals_chart(sel),
                     alt="Total imbalance cost of each bid in both periods")
    with right:
        common.chart(f"Reduction against the point-forecast bid, {name}",
                     charts.reduction_chart(sel),
                     alt="Cost reduction of each bid relative to the point-forecast bid")
    st.dataframe(
        sel.assign(bid=sel["arm"].map(dd.ARM_NAMES))[
            ["period", "bid", "arm", "hours", "total_cost_tl", "total_cost_eur",
             "cost_per_mwh_tl", "cost_share_of_ptf_revenue", "reduction_vs_median_uncal",
             "share_hours_tau_clipped", "hours_bid_set_to_zero"]],
        hide_index=True,
        column_config={"bid": "Bid", "arm": "Technical name", "hours": common.count(),
                       "total_cost_tl": common.tl(), "total_cost_eur": common.tl(),
                       "cost_per_mwh_tl": common.price(),
                       "cost_share_of_ptf_revenue": common.share(),
                       "reduction_vs_median_uncal": common.reduction(),
                       "share_hours_tau_clipped": common.share(),
                       "hours_bid_set_to_zero": common.count()},
        alt="Decision totals per bid and period")
    st.caption("Reduction = 1 − cost of the bid / cost of the point-forecast bid "
               "(median_uncal). Source: reports/test/decision_totals.csv.")

with common.details("all pre-registered comparisons", icon=":material/compare_arrows:"):
    comp = dd.comparisons_long(comp_wide)
    st.dataframe(
        comp[["role", "comparison", "family", "case", "track", "period", "days", "reduction",
              "reduction_ci_low_1d", "reduction_ci_high_1d", "reduction_ci_low_7d",
              "reduction_ci_high_7d", "category_1d", "category_7d", "fragile"]],
        hide_index=True,
        column_config={"days": common.count(), "reduction": common.reduction(),
                       "reduction_ci_low_1d": common.reduction(),
                       "reduction_ci_high_1d": common.reduction(),
                       "reduction_ci_low_7d": common.reduction(),
                       "reduction_ci_high_7d": common.reduction(),
                       "category_1d": "Reading (1-day blocks)",
                       "category_7d": "Reading (7-day blocks)"},
        alt="Pre-registered comparisons with 95 percent intervals and their reading")
    common.chart(
        "Cost reduction with 95% paired bootstrap intervals",
        charts.interval_chart(comp, "Reduction (1 − compared / reference)"),
        alt="Point estimates and 95 percent intervals of each comparison relative to zero")
    st.caption("Thick bar: 95% interval with 1-day blocks; thin line: 7-day blocks; dot: point "
               "estimate. Intervals entirely right of zero read as a lower cost of the first "
               "bid or track named in the comparison. tau_cal: our rule; median_uncal: "
               "point-forecast bid. Source: reports/test/comparisons.csv (reading rule of "
               "TEST_PLAN).")

with common.details("sensitivity analyses", icon=":material/tune:"):
    sens = dd.sensitivity_long(common.report(dd.SENSITIVITY.as_posix()))
    with st.container(horizontal=True, vertical_alignment="bottom"):
        analysis = st.segmented_control("Analysis",
                                        options=list(dict.fromkeys(sens["analysis"])),
                                        key="cs_analysis", default="tau_window", required=True)
        s_family = st.segmented_control("Family", options=["lightgbm", "linear"],
                                        key="cs_sens_family", default="lightgbm",
                                        required=True)
    s_sel = sens[(sens["analysis"] == analysis) & (sens["family"] == s_family)]
    common.chart(
        f"Reduction of our rule against the point-forecast bid, {analysis}, {s_family}",
        charts.interval_chart(s_sel, "Reduction (1 − tau_cal / median_uncal)"),
        alt="Cost reduction of the calibrated tau bid for each setting with 95 percent "
            "intervals")
    st.dataframe(
        s_sel[["analysis", "setting", "family", "case", "track", "period", "main_setting",
               "hours", "diff_tl", "reduction", "reduction_ci_low_1d", "reduction_ci_high_1d",
               "reduction_ci_low_7d", "reduction_ci_high_7d"]],
        hide_index=True,
        column_config={"hours": common.count(), "diff_tl": common.tl(),
                       "reduction": common.reduction(), "reduction_ci_low_1d": common.reduction(),
                       "reduction_ci_high_1d": common.reduction(),
                       "reduction_ci_low_7d": common.reduction(),
                       "reduction_ci_high_7d": common.reduction()},
        alt="Sensitivity analyses of the decision result per setting and period")
    st.caption("One setting is varied at a time; main_setting marks the setting of the main "
               "run. Rows: by model (wind before solar, track B before A), then by setting. "
               "Source: reports/test/sensitivity.csv.")

with common.details("τ by delivery hour", icon=":material/schedule:"):
    tau = common.tau_by_hour()
    common.chart(f"Mean estimated and realized τ by hour, {case}",
                 charts.tau_hour_chart(tau[tau["case"] == case]),
                 alt="Mean estimated and mean realized tau for each delivery hour in both "
                     "periods")
    st.caption(f"Dashed: {dd.PERIODS[2025]}; solid: {dd.PERIODS[2026]}. τ̂: from the 30-day "
               "mean costs up to D-2; τ*: from the realized costs of the hour. Sources: "
               "reports/test/validation_2025/tau_by_hour.csv and "
               "reports/test/test_2026/tau_by_hour.csv.")

with st.expander("Details: post-hoc diagnostics (not pre-registered)", expanded=False,
                 icon=":material/science:"):
    st.warning(f"Label: {dd.POSTHOC_LABEL}. Added after the test run; they do not change "
               "the pre-registered results.", icon=":material/info:")
    csvs, pngs = dd.posthoc_files()
    picked = st.selectbox("Post-hoc table", options=[p.as_posix() for p in csvs],
                          key="cs_posthoc_file")
    st.dataframe(common.report(picked), hide_index=True,
                 alt="Selected post-hoc table, not pre-registered")
    for png in pngs:
        st.image(str(dd.ROOT / png), caption=f"{png.as_posix()} ({dd.POSTHOC_LABEL})",
                 alt=f"Post-hoc figure {png.stem.replace('_', ' ')}, not pre-registered")

with common.details(f"what-if, a fixed τ against the τ̂ rule ({dd.WHATIF_LABEL.lower()})",
                    icon=":material/experiment:"):
    st.warning(f"{dd.WHATIF_LABEL}. A fixed τ chosen after seeing the 2025 outcomes is not a "
               "rule known in advance.", icon=":material/experiment:")
    lo, hi, step = dd.TAU_SLIDER
    fixed = st.slider("Fixed quantile level τ", min_value=lo, max_value=hi, value=0.5,
                      step=step, key="cs_whatif_tau", format="%.2f")
    kind = dd.WHATIF_KIND[case]
    arm = dd.CASES[case].tau_arm
    fan, dec = common.hourly(case)
    rule_total = dd.tau_hat_total(fan, dec, kind)
    fixed_total = dd.fixed_tau_total(fan, dec, kind, fixed)
    saved, saved_hours = dd.saved_total(arm, case)
    matches = dd.same_at_saved_precision(rule_total, saved) and saved_hours == len(dec)

    m1, m2, m3 = st.columns(3)
    m1.metric("τ̂ rule, total 2025 (TL)", f"{rule_total:,.0f}", border=True,
              help=f"Bid: {dd.VARIANTS[kind]} quantile at the estimated τ̂ of each hour")
    m2.metric(f"Fixed τ = {fixed:.2f}, total 2025 (TL)", f"{fixed_total:,.0f}", border=True,
              delta=f"{fixed_total - rule_total:,.0f} TL vs τ̂ rule", delta_color="inverse")
    m3.metric(f"Saved total of {arm} (TL)", f"{saved:,.0f}", border=True,
              help=f"{dd.ARM_NAMES[arm]}: {dd.SAVED_TOTALS_2025.as_posix()}, 6 significant "
                   "digits")
    if matches:
        st.success(f"τ̂ rule recomputed from the hourly files = saved total of {arm} at the "
                   f"saved precision (6 significant digits), {saved_hours} hours.",
                   icon=":material/check_circle:")
    else:
        st.error(f"τ̂ rule recomputed from the hourly files differs from the saved total of "
                 f"{arm}.", icon=":material/error:")
    common.chart(
        f"{dd.CASES[case].title}, {dd.VARIANTS[kind]} quantiles, {dd.PERIODS[2025]}: "
        "total cost of a fixed τ (grey) and of the τ̂ rule (green line)",
        charts.whatif_chart(common.fixed_tau_curve(case), rule_total, fixed, fixed_total),
        alt="Total 2025 cost of a fixed quantile level across levels, with the tau-hat rule "
            "as a horizontal line and the chosen level as a point")
    st.caption("Bids: the quantile at τ, interpolated between the 19 levels and set to zero "
               "below zero; cost with src/decision/costs.py from the exported hourly files "
               f"(reports/dashboard/). Quantiles: {dd.VARIANTS[kind]}, as in the arm {arm}. "
               "Orange point: the chosen fixed τ.")

common.next_page(PAGE)
common.footer()
