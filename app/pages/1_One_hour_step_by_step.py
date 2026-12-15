"""One hour step by step, 2025 validation (D-53, D-55): the cost ratio, the forecast and the
bids of one hour, the forecast distribution of the hour with the bids on it, and the day around
it. Details: all bids of the hour, the worked example check and the multi-day view. Reads
reports/dashboard/ and reports/presentation/worked_example.csv only."""

from datetime import date

import dashboard_common as common
import streamlit as st

from src.app import dashboard_charts as charts
from src.app import dashboard_data as dd
from src.app import dashboard_story as story

PAGE = "pages/1_One_hour_step_by_step.py"
common.header(common.STORY[1][1], "One hour step by step")
st.caption(f"Period: {dd.PERIODS[2025]}. {dd.NO_HOURLY_2026}")

ss = st.session_state
ss.setdefault("oh_case", "wind")
ss.setdefault("oh_day", dd.WORKED_HOUR.date())
ss.setdefault("oh_hour", dd.WORKED_HOUR.strftime("%H:%M"))


def to_worked_example() -> None:
    ss["oh_case"] = "wind"
    ss["oh_day"] = dd.WORKED_HOUR.date()
    ss["oh_hour"] = dd.WORKED_HOUR.strftime("%H:%M")


with st.container(horizontal=True, vertical_alignment="bottom"):
    case = st.segmented_control("Case", options=list(dd.CASES), key="oh_case", required=True,
                                format_func=lambda c: dd.CASES[c].title)
    fan, dec = common.hourly(case)
    day = st.date_input("Day", key="oh_day", min_value=dec.index.min().date(),
                        max_value=dec.index.max().date(), format="YYYY-MM-DD")
    day = day if isinstance(day, date) else dd.WORKED_HOUR.date()
    day_dec = dd.select_days(dec, day, day)
    options = [ts.strftime("%H:%M") for ts in day_dec.index]
    if options and ss.get("oh_hour") not in options:
        ss["oh_hour"] = options[0]
    hour = st.selectbox("Hour", options=options, key="oh_hour") if options else None
    st.button("Worked example hour", icon=":material/calculate:", key="oh_worked_button",
              on_click=to_worked_example,
              help=f"Wind, {dd.hour_text(dd.WORKED_HOUR)}: {dd.WORKED_LABEL}")

if not options:
    st.warning(f"{day} has no evaluated hours (gap day of the weather forecasts, D-26). "
               "Pick another day.", icon=":material/event_busy:")
    common.footer()
    st.stop()

ts = day_dec.index[options.index(hour)]
step = story.hour_step(fan, dec, ts, case, common.worked_example())
common.answer(story.hour_answer(step))
if case == "solar":
    st.caption(f"Solar: the τ̂ bid uses the uncalibrated quantiles. {dd.SOLAR_CAL_NOTE}")
elif ts == dd.WORKED_HOUR:
    st.caption(f"This is the hour of the worked example ({dd.WORKED_LABEL}).")

# ---------------------------------------------------------------- three steps
rule_name = dd.ARM_NAMES[step.tau_arm]
point_name = dd.ARM_NAMES["median_uncal"]
s1, s2, s3 = st.columns(3)
with s1, st.container(border=True, height="stretch"):
    st.markdown("**1 · Cost ratio → τ̂**")
    st.metric("τ̂ (estimated before delivery)", f"{step.tau_hat:.3f}",
              help="τ̂ = mean c_surplus / (mean c_surplus + mean c_short), means over the same "
                   "delivery hour of the 30 days up to D-2")
    if step.window_means is not None:
        w = step.window_means
        st.caption(f"30-day means of the same hour, {w['first_day']} to {w['last_day']} "
                   f"(from {dd.WORKED_EXAMPLE.as_posix()}): c_surplus "
                   f"{w['mean_c_surplus']:,.2f} and c_short {w['mean_c_short']:,.2f} TL/MWh, so "
                   f"τ̂ = {w['mean_c_surplus']:,.2f} / ({w['mean_c_surplus']:,.2f} + "
                   f"{w['mean_c_short']:,.2f}).")
    else:
        st.caption("The 30-day mean costs behind τ̂ are not stored in the hourly file.")
    st.caption(f"Realized in this hour, known only after delivery: c_surplus "
               f"{step.c_surplus:,.2f} TL/MWh, c_short {step.c_short:,.2f} TL/MWh, "
               f"τ* = {step.tau_star:.3f}.")
with s2, st.container(border=True, height="stretch"):
    st.markdown("**2 · Forecast → bid**")
    st.metric(rule_name, f"{step.bid_rule:,.1f} MWh",
              help=f"Technical name: {step.tau_arm}. The {dd.VARIANTS[step.kind]} forecast "
                   f"quantile at τ̂, interpolated between the 19 levels")
    st.metric(point_name, f"{step.bid_point:,.1f} MWh",
              help="Technical name: median_uncal. The 0.5 quantile of the uncalibrated "
                   "forecast")
    clipped = (f" τ̂ is outside the quantile levels, so the bid uses level {step.tau_used:.2f}."
               if step.tau_used != step.tau_hat else "")
    st.caption(f"Our rule bids the {dd.VARIANTS[step.kind]} forecast at level τ̂ = "
               f"{step.tau_hat:.3f}; a bid below zero is set to zero.{clipped}")
with s3, st.container(border=True, height="stretch"):
    st.markdown("**3 · Outcome**")
    st.metric("Realized generation", f"{step.y:,.1f} MWh")
    st.metric(f"Imbalance cost, {rule_name.split(':')[0].lower()}", f"{step.cost_rule:,.2f} TL",
              help=f"Technical name: cost_{step.tau_arm}")
    st.metric("vs point-forecast bid (uncalibrated median)", story.signed_tl(step.diff),
              help=f"Our rule minus the point-forecast bid: {step.cost_rule:,.2f} − "
                   f"{step.cost_point:,.2f} TL (bid {step.bid_point:,.1f} MWh, median_uncal). "
                   "The comparison of the primary hypothesis.")
    variant = dd.VARIANTS[step.kind]
    st.metric(f"vs median of the same {variant} distribution", story.signed_tl(step.diff_same),
              help=f"Our rule minus the median of the {variant} quantiles: "
                   f"{step.cost_rule:,.2f} − {step.cost_same:,.2f} TL (bid "
                   f"{step.bid_same:,.1f} MWh, {step.same_arm})."
                   + ("" if step.same_is_point else
                      " The comparison of Progress Report 2, Table 5.1."))
    st.caption("Positive: our rule cost more than the reference in this hour."
               + (" Solar: the τ̂ bid uses the uncalibrated quantiles, so both references are "
                  "the point-forecast bid." if step.same_is_point else ""))

note = story.worked_note(step, common.worked_example())
if note is not None:
    st.caption(note)

# ---------------------------------------------------------------- main chart
curves, paths, x_range = story.hour_curves(fan, step)
common.chart(f"Forecast distribution of {dd.hour_text(ts)} and the two bids",
             charts.hour_chart(curves, paths, x_range),
             alt="Forecast quantile curve of the selected hour: generation against quantile "
                 "level, with the tau-hat bid and the median bid read off the curve and the "
                 "realized generation as a vertical line")
st.caption("Blue curve: the 19 saved quantiles of the hour joined by lines (x: generation, "
           "y: quantile level). Our rule goes across at the height τ̂ to the curve and down to "
           "its bid (green); the point-forecast bid does the same at 0.5 (grey). Black: "
           + ("realized generation. Wind: our rule uses the calibrated quantiles (dark blue); "
              "the point-forecast bid is the median of the uncalibrated ones (light blue)."
              if case == "wind" else
              "realized generation. Solar: uncalibrated quantiles only."))

day_fan = dd.select_days(fan, day, day)
common.chart(f"The day around it: {day}",
             charts.fan_chart(dd.band_frame(day_fan, step.kind),
                              dd.line_frame(day_fan, day_dec, case, step.kind,
                                            with_median=False),
                              dd.wall_time(day_dec.index[[options.index(hour)]])[0],
                              height=260),
             alt="Forecast bands, realized generation and the two bids over the selected day; "
                 "the red line marks the selected hour")
st.caption(f"Bands: central 5–95%, 10–90% and 25–75% intervals of the {dd.VARIANTS[step.kind]} "
           "quantiles. Red dashed line: the selected hour.")

# ---------------------------------------------------------------- details
with common.details("all bids in this hour", icon=":material/table:"):
    st.dataframe(
        dd.hour_quantities(dec, ts), hide_index=True,
        column_config={
            "hour": "Hour",
            "y_mwh": common.mwh("Realized (MWh)"),
            "ptf": common.price("PTF (TL/MWh)"),
            "c_surplus": common.price("c_surplus (TL/MWh)",
                                      help="PTF minus the positive imbalance price"),
            "c_short": common.price("c_short (TL/MWh)",
                                    help="Negative imbalance price minus PTF"),
            "tau_hat": common.tau("τ̂ estimated", help="From the 30-day mean costs up to D-2"),
            "tau_star": common.tau("τ* realized", help="From the realized costs of the hour"),
        },
        alt="Realized generation, prices, unit costs and τ of the selected hour")
    st.dataframe(
        dd.hour_arms(dec, ts, case), hide_index=True,
        column_config={
            "bid": "Bid",
            "arm": "Technical name",
            "bid_mwh": common.mwh("Bid (MWh)"),
            "cost_tl": common.tl("Imbalance cost (TL)", decimals=2),
        },
        alt="Bid and imbalance cost of each bid in the selected hour")
    if case == "solar":
        st.caption(f"Solar has two bids in the hourly files. {dd.SOLAR_CAL_NOTE}")

with common.details(f"worked example check ({dd.WORKED_LABEL})", icon=":material/calculate:"):
    st.caption(f"Wind, {dd.hour_text(dd.WORKED_HOUR)}. Left: {dd.WORKED_EXAMPLE.as_posix()}. "
               "Right: the same hour in the exported hourly files. Tolerance: half a unit of "
               "the last decimal written by the export, so this table keeps 6 decimals. The "
               "worked example compares our rule with the calibrated median (median_cal); the "
               "outcome card above shows it and the point-forecast bid (median_uncal).")
    wind_fan, wind_dec = common.hourly("wind")
    comparison = dd.worked_example_comparison(common.worked_example(), wind_fan, wind_dec)
    n_match = int(comparison["match"].sum())
    if n_match == len(comparison):
        st.success(f"All {len(comparison)} values match.", icon=":material/check_circle:")
    else:
        st.error(f"{len(comparison) - n_match} of {len(comparison)} values differ.",
                 icon=":material/error:")
    st.dataframe(
        comparison, hide_index=True,
        column_config={
            "worked_example_csv": st.column_config.NumberColumn("worked_example.csv",
                                                                format="%,.6f"),
            "dashboard_value": st.column_config.NumberColumn("Dashboard file", format="%,.6f"),
            "abs_diff": st.column_config.NumberColumn("Abs. difference", format="%.2e"),
            "tolerance": st.column_config.NumberColumn("Tolerance", format="%.1e"),
        },
        alt="Worked example values next to the same hour of the exported hourly files")

with common.details(f"several days (at most {dd.MAX_DAYS})", icon=":material/date_range:"):
    ss.setdefault("md_range", dd.DEFAULT_RANGE)
    if case == "wind":
        kind = st.segmented_control("Quantiles", options=["cal", "uncal"], key="md_kind",
                                    default="cal", required=True,
                                    format_func=lambda k: dd.VARIANTS[k])
    else:
        kind = "uncal"
        st.caption(dd.SOLAR_CAL_NOTE)
    picked = st.date_input(f"Days (at most {dd.MAX_DAYS})", key="md_range",
                           min_value=fan.index.min().date(), max_value=fan.index.max().date(),
                           format="YYYY-MM-DD")
    picked = tuple(picked) if isinstance(picked, (tuple, list)) else (picked,)
    if not picked:
        picked = dd.DEFAULT_RANGE
    start, end, cut = dd.limit_range(picked[0], picked[-1])
    if cut:
        st.warning(f"The range is limited to {dd.MAX_DAYS} days: showing {start} to {end}.",
                   icon=":material/warning:")
    fan_win, dec_win = dd.select_days(fan, start, end), dd.select_days(dec, start, end)
    missing = dd.days_without_hours(dec, start, end)
    if missing:
        st.caption(f"{len(missing)} day(s) of the range have no evaluated hours (gap days of "
                   f"the weather forecasts, D-26): {', '.join(str(d) for d in missing)}.")
    if dec_win.empty:
        st.warning("No evaluated hours in the selected days (gap days are excluded).")
    else:
        shown = [dd.hour_text(t) for t in dec_win.index]
        st.caption(f"Showing {shown[0]} to {shown[-1]}, {len(shown)} evaluated hours "
                   f"({dd.CASES[case].title}, {dd.VARIANTS[kind]} quantiles).")
        selected = (dd.wall_time(dec_win.index[[dec_win.index.get_loc(ts)]])[0]
                    if ts in dec_win.index else None)
        common.chart(
            f"{dd.CASES[case].title}, {dd.VARIANTS[kind]} quantiles, {dd.PERIODS[2025]}",
            charts.fan_chart(dd.band_frame(fan_win, kind),
                             dd.line_frame(fan_win, dec_win, case, kind), selected),
            alt="Forecast intervals, median, realized generation and bids for the selected "
                "days")
        st.caption("Bands: central 5–95%, 10–90% and 25–75% intervals of the 19 saved "
                   f"quantiles. Median: the 0.5 quantile of the {dd.VARIANTS[kind]} quantiles "
                   "shown. Red line: the hour selected above, if it is in the range.")

common.next_page(PAGE)
common.footer()
