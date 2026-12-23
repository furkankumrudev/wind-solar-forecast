"""One hour step by step, 2025 validation (D-53, D-55, D-60): the cost ratio, the bids and the
cost of one hour as three cards, the forecast distribution of the hour with the bids on it, and
the day around it. Details: all bids of the hour, the worked example check, the multi-day view
and the sources of the hourly files. Reads reports/dashboard/ and
reports/presentation/worked_example.csv only."""

from datetime import date

import dashboard_common as common
import streamlit as st

from src.app import dashboard_charts as charts
from src.app import dashboard_data as dd
from src.app import dashboard_story as story

PAGE = "pages/1_One_hour_step_by_step.py"
EXAMPLES = {"worked": "Worked example (wind)", "saving": "Largest saving of 2025",
            "extra cost": "Largest extra cost of 2025"}
common.header(common.STORY[1][1], "One hour step by step")
st.caption(f"Period: {dd.PERIODS[2025]}, LightGBM with weather. {dd.NO_HOURLY_2026}")

ss = st.session_state
ss.setdefault("oh_day", dd.WORKED_HOUR.date())
ss.setdefault("oh_hour", dd.WORKED_HOUR.strftime("%H:%M"))


def show_example() -> None:
    """Move the case, the day and the hour to the example picked in the menu."""
    name = ss["oh_example"]
    if name == "worked":
        ss[common.CASE_KEY], ts = "wind", dd.WORKED_HOUR
    else:
        shown = ss[common.CASE_KEY]
        ts = dd.extreme_hours(common.hourly(shown)[1], shown)[name]
    ss["oh_day"], ss["oh_hour"] = ts.date(), ts.strftime("%H:%M")


with st.container(horizontal=True, vertical_alignment="bottom"):
    case = common.pick_case()
    fan, dec = common.hourly(case)
    day = st.date_input("Day", key="oh_day", min_value=dec.index.min().date(),
                        max_value=dec.index.max().date(), format="YYYY-MM-DD", width=160,
                        persist_state="session")
    day = day if isinstance(day, date) else dd.WORKED_HOUR.date()
    st.menu_button("Example hours", options=list(EXAMPLES), format_func=EXAMPLES.get,
                   key="oh_example", on_click=show_example, icon=":material/bookmark:",
                   help="The worked example and the two extremes of the year against the "
                        "point-forecast bid")

day_dec = dd.select_days(dec, day, day)
options = [ts.strftime("%H:%M") for ts in day_dec.index]
if not options:
    st.warning(f"{day} has no evaluated hours (gap day of the weather forecasts, D-26). "
               "Pick another day.", icon=":material/event_busy:")
    common.footer()
    st.stop()
if ss["oh_hour"] not in options:  # solar has daytime hours only
    ss["oh_hour"] = options[len(options) // 2]
hour = st.select_slider("Hour", options=options, key="oh_hour", persist_state="session")

ts = day_dec.index[options.index(hour)]
step = story.hour_step(fan, dec, ts, case, common.worked_example())
common.answer(story.hour_answer(step))

s1, s2, s3 = st.columns(3)
with s1, st.container(border=True, height="stretch"):
    st.markdown("**1 · Cost ratio**")
    st.metric("τ̂ (estimated before the bid)", f"{step.tau_hat:.3f}",
              help="τ̂ = mean c_surplus / (mean c_surplus + mean c_short), means over the same "
                   "delivery hour of the 30 days up to D-2")
    st.caption(story.tau_note(step))
with s2, st.container(border=True, height="stretch"):
    st.markdown("**2 · Bid**")
    st.metric(dd.ARM_NAMES[step.tau_arm], f"{step.bid_rule:,.1f} MWh",
              help=f"Technical name: {step.tau_arm}. The {dd.VARIANTS[step.kind]} forecast "
                   f"quantile at τ̂, interpolated between the 19 levels")
    st.metric(dd.ARM_NAMES["median_uncal"], f"{step.bid_point:,.1f} MWh",
              help="Technical name: median_uncal. The 0.5 quantile of the uncalibrated "
                   "forecast")
    st.caption(story.bid_note(step))
with s3, st.container(border=True, height="stretch"):
    st.markdown("**3 · Cost in this hour**")
    st.metric("vs point-forecast bid", story.signed_tl(step.diff),
              help=f"{dd.ARM_NAMES[step.tau_arm]} minus the point-forecast bid: "
                   f"{step.cost_rule:,.2f} − {step.cost_point:,.2f} TL (median_uncal). The "
                   "comparison of the primary hypothesis.")
    if not step.same_is_point:
        st.metric("vs median bid (calibrated)", story.signed_tl(step.diff_same),
                  help=f"Our rule minus the median of the same calibrated forecast: "
                       f"{step.cost_rule:,.2f} − {step.cost_same:,.2f} TL (bid "
                       f"{step.bid_same:,.1f} MWh, median_cal). The comparison of Progress "
                       "Report 2, Table 5.1.")
    st.caption(story.cost_note(step))

if case == "solar":
    st.caption(f"The τ̂ bid of solar uses the uncalibrated quantiles here. {dd.SOLAR_CAL_NOTE}")
for name, extreme in dd.extreme_hours(dec, case).items():
    if ts == extreme:
        st.caption(f"The {case} hour of 2025 with the largest {name} of the τ̂ bid against the "
                   f"point-forecast bid ({dd.WORKED_LABEL}).")
note = story.worked_note(step, common.worked_example())
if note is not None:
    st.caption(f"Hour of the worked example ({dd.WORKED_LABEL}). {note}")

curves, paths, x_range = story.hour_curves(fan, step)
common.chart(f"Forecast distribution of {dd.hour_text(ts)} and the two bids",
             charts.hour_chart(curves, paths, x_range, colors=charts.DARK),
             alt="Forecast quantile curve of the selected hour: generation against quantile "
                 "level, with the tau-hat bid and the median bid read off the curve and the "
                 "realized generation as a vertical line", columns=3)
st.caption("Start on the left at height τ̂, go across to the curve and down: that is the τ̂ bid "
           "(green). The point-forecast bid does the same at 0.5 (grey). "
           + ("Our rule uses the calibrated curve (bright blue), the point-forecast bid the "
              "uncalibrated one (dark blue)." if case == "wind" else
              "Solar: uncalibrated quantiles only."))

day_fan = dd.select_days(fan, day, day)
common.chart(f"The day around it: {day}",
             charts.fan_chart(dd.band_frame(day_fan, step.kind),
                              dd.line_frame(day_fan, day_dec, case, step.kind,
                                            with_median=False),
                              dd.wall_time(day_dec.index[[options.index(hour)]])[0],
                              colors=charts.DARK),
             alt="Forecast bands, realized generation and the two bids over the selected day; "
                 "the red line marks the selected hour", height=190, columns=3)
st.caption(f"Bands: central 5–95%, 10–90% and 25–75% intervals of the {dd.VARIANTS[step.kind]} "
           "quantiles. Red dashed line: the selected hour.")


def all_bids() -> None:
    common.table(
        dd.hour_quantities(dec, ts),
        {"y_mwh": common.mwh("Realized (MWh)"),
         "ptf": common.price("Day-ahead price (TL/MWh)", help="PTF"),
         "c_surplus": common.price("Surplus cost (TL/MWh)",
                                   help="c_surplus: PTF minus the positive imbalance price"),
         "c_short": common.price("Shortfall cost (TL/MWh)",
                                 help="c_short: negative imbalance price minus PTF"),
         "tau_hat": common.tau("τ̂ estimated", help="From the 30-day mean costs up to D-2"),
         "tau_star": common.tau("τ* realized", help="From the realized costs of the hour")},
        alt="Realized generation, prices, unit costs and τ of the selected hour")
    common.table(
        dd.hour_arms(dec, ts, case),
        {"bid": "Bid", "bid_mwh": common.mwh("Bid (MWh)"),
         "cost_tl": common.tl("Imbalance cost (TL)", decimals=2), "arm": "Technical name"},
        alt="Bid and imbalance cost of each bid in the selected hour")
    st.caption("The surplus cost, the shortfall cost and τ* are known only after delivery."
               + (f" Solar has two bids in the hourly files. {dd.SOLAR_CAL_NOTE}"
                  if case == "solar" else ""))


def worked_check() -> None:
    st.caption(f"Wind, {dd.hour_text(dd.WORKED_HOUR)}. Left: {dd.WORKED_EXAMPLE.as_posix()}. "
               "Right: the same hour in the exported hourly files. Tolerance: half a unit of "
               "the last decimal written by the export, so this table keeps 6 decimals. The "
               "worked example compares our rule with the calibrated median (median_cal); the "
               "cost card above shows it and the point-forecast bid (median_uncal).")
    wind_fan, wind_dec = common.hourly("wind")
    comparison = dd.worked_example_comparison(common.worked_example(), wind_fan, wind_dec)
    n_match = int(comparison["match"].sum())
    if n_match == len(comparison):
        st.success(f"All {len(comparison)} values match.", icon=":material/check_circle:")
    else:
        st.error(f"{len(comparison) - n_match} of {len(comparison)} values differ.",
                 icon=":material/error:")
    common.table(
        comparison,
        {"item": "Item", "worked_example_csv": common.number("Worked example", "%,.6f"),
         "dashboard_value": common.number("Hourly files", "%,.6f"),
         "abs_diff": common.number("Difference", "%.2e"),
         "tolerance": common.number("Tolerance", "%.1e"), "match": "Match",
         "dashboard_file": "Hourly file", "column": "Column"},
        alt="Worked example values next to the same hour of the exported hourly files")


def several_days() -> None:
    ss.setdefault("md_range", dd.DEFAULT_RANGE)
    if case == "wind":
        ss.setdefault("md_kind", "cal")
        kind = st.segmented_control("Quantiles", options=["cal", "uncal"], key="md_kind",
                                    required=True, format_func=dd.VARIANTS.get,
                                    persist_state="session")
    else:
        kind = "uncal"
        st.caption(dd.SOLAR_CAL_NOTE)
    picked = st.date_input(f"Days (at most {dd.MAX_DAYS})", key="md_range",
                           min_value=fan.index.min().date(), max_value=fan.index.max().date(),
                           format="YYYY-MM-DD", width=280, persist_state="session")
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
        return
    shown = [dd.hour_text(t) for t in dec_win.index]
    st.caption(f"Showing {shown[0]} to {shown[-1]}, {len(shown)} evaluated hours "
               f"({dd.CASES[case].title}, {dd.VARIANTS[kind]} quantiles).")
    selected = (dd.wall_time(dec_win.index[[dec_win.index.get_loc(ts)]])[0]
                if ts in dec_win.index else None)
    common.chart(
        f"{dd.CASES[case].title}, {dd.VARIANTS[kind]} quantiles, {dd.PERIODS[2025]}",
        charts.fan_chart(dd.band_frame(fan_win, kind),
                         dd.line_frame(fan_win, dec_win, case, kind), selected,
                         colors=charts.DARK),
        alt="Forecast intervals, median, realized generation and bids for the selected days",
        columns=3)
    st.caption("Bands: central 5–95%, 10–90% and 25–75% intervals of the 19 saved quantiles. "
               f"Median: the 0.5 quantile of the {dd.VARIANTS[kind]} quantiles shown. Red "
               "line: the hour selected above, if it is in the range.")


def hourly_sources() -> None:
    common.table(common.manifest_sources(),
                 {"file": "File", "period": "Period", "source_paths": "Made from",
                  "source_sha256 (first 12)": "SHA-256 of the sources (first 12)",
                  "command": "Command"},
                 alt="Source files and SHA-256 prefixes of the exported hourly files")
    st.caption(f"Source: {dd.MANIFEST.as_posix()}.")


common.details("all bids in this hour", all_bids, icon=":material/table:")
common.details(f"several days (at most {dd.MAX_DAYS})", several_days,
               icon=":material/date_range:")
common.details(f"worked example check ({dd.WORKED_LABEL})", worked_check,
               icon=":material/calculate:")
common.details("sources of the hourly data", hourly_sources, icon=":material/description:")
common.next_page(PAGE)
common.footer()
