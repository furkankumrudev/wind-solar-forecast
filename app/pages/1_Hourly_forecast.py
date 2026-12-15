"""Hourly forecast, 2025 validation (D-53): fan of the saved quantiles, realized generation,
bids, the decision of one hour and the worked example. Reads reports/dashboard/ and
reports/presentation/worked_example.csv only."""

import dashboard_common as common
import streamlit as st

from src.app import dashboard_charts as charts
from src.app import dashboard_data as dd

common.header("Hourly forecast (2025 validation)", "Hourly forecast")
st.caption(dd.NO_HOURLY_2026)

ss = st.session_state
ss.setdefault("hf_case", "wind")
ss.setdefault("hf_range", dd.DEFAULT_RANGE)
ss.setdefault("hf_show_worked", False)
if "hf_kind" not in ss:  # the widget is not drawn for solar, so its state can be dropped
    ss["hf_kind"] = "cal"


def show_worked_example() -> None:
    ss["hf_case"] = "wind"
    ss["hf_kind"] = "cal"
    start, end = dd.DEFAULT_RANGE
    picked = ss.get("hf_range", ())
    if len(picked) != 2 or not (picked[0] <= dd.WORKED_HOUR.date() <= picked[1]):
        ss["hf_range"] = (start, end)
    ss["hf_hour"] = dd.hour_text(dd.WORKED_HOUR)
    ss["hf_show_worked"] = True


def hide_worked_example() -> None:
    ss["hf_show_worked"] = False


with st.container(horizontal=True, vertical_alignment="bottom"):
    case = st.segmented_control("Case", options=list(dd.CASES), key="hf_case", required=True,
                                format_func=lambda c: dd.CASES[c].title)
    if case == "wind":
        kind = st.segmented_control("Quantiles", options=["cal", "uncal"], key="hf_kind",
                                    required=True, format_func=lambda k: dd.VARIANTS[k])
    else:
        kind = "uncal"
    st.button("Show worked example", icon=":material/calculate:", key="hf_worked_button",
              on_click=show_worked_example,
              help=f"Wind, {dd.hour_text(dd.WORKED_HOUR)}: {dd.WORKED_LABEL}")
if case == "solar":
    st.caption(dd.SOLAR_CAL_NOTE)

fan, dec = common.hourly(case)
first_day, last_day = fan.index.min().date(), fan.index.max().date()
picked = st.date_input(f"Days (at most {dd.MAX_DAYS})", key="hf_range", min_value=first_day,
                       max_value=last_day, format="YYYY-MM-DD")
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
    st.caption(f"{len(missing)} day(s) of the range have no evaluated hours (gap days of the "
               f"weather forecasts, D-26): {', '.join(str(d) for d in missing)}.")
if dec_win.empty:
    st.warning("No evaluated hours in the selected days (gap days are excluded).")
    common.footer()
    st.stop()

options = [dd.hour_text(ts) for ts in dec_win.index]
if ss.get("hf_hour") not in options:
    ss["hf_hour"] = options[0]
st.caption(f"Showing {options[0]} to {options[-1]}, {len(options)} evaluated hours "
           f"({dd.CASES[case].title}, {dd.VARIANTS[kind]} quantiles).")

hour = st.select_slider("Hour for the decision table", options=options, key="hf_hour")
ts = dec_win.index[options.index(hour)]

st.altair_chart(
    charts.fan_chart(dd.band_frame(fan_win, kind), dd.line_frame(fan_win, dec_win, case, kind),
                     dd.wall_time(dec_win.index[[options.index(hour)]])[0],
                     f"{dd.CASES[case].title}, {dd.VARIANTS[kind]} quantiles, "
                     f"{dd.PERIODS[2025]}"),
    alt="Forecast intervals, median, realized generation and bids for the selected days; "
        "the red line marks the selected hour")
st.caption("Bands: central 5–95%, 10–90% and 25–75% intervals of the 19 saved quantiles. "
           f"Bids: median_uncal (median of the uncalibrated quantiles) and "
           f"{dd.CASES[case].tau_arm} (quantile at the estimated τ̂).")

st.subheader(f"Decision in the hour {hour}")
st.dataframe(
    dd.hour_quantities(dec, ts), hide_index=True,
    column_config={
        "hour": "Hour",
        "y_mwh": st.column_config.NumberColumn("Realized (MWh)", format="%.3f"),
        "ptf": st.column_config.NumberColumn("PTF (TL/MWh)", format="%.2f"),
        "c_surplus": st.column_config.NumberColumn(
            "c_surplus (TL/MWh)", format="%.4f", help="PTF minus the positive imbalance price"),
        "c_short": st.column_config.NumberColumn(
            "c_short (TL/MWh)", format="%.4f", help="Negative imbalance price minus PTF"),
        "tau_hat": st.column_config.NumberColumn(
            "τ̂ estimated", format="%.6f", help="From the 30-day mean costs up to D-2"),
        "tau_star": st.column_config.NumberColumn(
            "τ* realized", format="%.6f", help="From the realized costs of the hour"),
    },
    alt="Realized generation, prices, unit costs and τ of the selected hour")
st.dataframe(
    dd.hour_arms(dec, ts, case), hide_index=True,
    column_config={
        "arm": "Arm",
        "bid_mwh": st.column_config.NumberColumn("Bid (MWh)", format="%.3f"),
        "cost_tl": st.column_config.NumberColumn("Imbalance cost (TL)", format="%.2f"),
    },
    alt="Bid and imbalance cost of each arm in the selected hour")

if ss["hf_show_worked"]:
    st.subheader(f"Worked example: wind, {dd.hour_text(dd.WORKED_HOUR)}")
    st.caption(f"Label: {dd.WORKED_LABEL}. Left: reports/presentation/worked_example.csv. "
               "Right: the same hour in the exported hourly files. Tolerance: half a unit of "
               "the last decimal written by the export.")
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
                                                                format="%.6f"),
            "dashboard_value": st.column_config.NumberColumn("Dashboard file", format="%.6f"),
            "abs_diff": st.column_config.NumberColumn("Abs. difference", format="%.2e"),
            "tolerance": st.column_config.NumberColumn("Tolerance", format="%.1e"),
        },
        alt="Worked example values next to the same hour of the exported hourly files")
    st.button("Hide worked example", key="hf_hide_worked", on_click=hide_worked_example)

common.footer()
