"""Altair charts of the dashboard (D-52). Pure functions: each takes a table from
src/app/dashboard_data.py and returns a chart; nothing is read or computed here.

Line style marks the period everywhere: 2025 validation dashed, 2026 pre-registered test solid.
"""

from __future__ import annotations

import altair as alt
import pandas as pd

from src.app.dashboard_data import ARM_ORDER, PERIODS

TIME_TITLE = "Time (Europe/Istanbul, UTC+3)"
PERIOD_DOMAIN = [PERIODS[2025], PERIODS[2026]]
PERIOD_DASH = alt.StrokeDash("period:N", title="Period",
                             scale=alt.Scale(domain=PERIOD_DOMAIN, range=[[6, 4], [1, 0]]))
PERIOD_COLOR = alt.Color("period:N", title="Period",
                         scale=alt.Scale(domain=PERIOD_DOMAIN, range=["#9e9ac8", "#54278f"]))
VARIANT_COLOR = alt.Color("variant:N", title="Quantiles",
                          scale=alt.Scale(domain=["uncalibrated", "calibrated"],
                                          range=["#e6550d", "#3182bd"]))
BAND_COLORS = ["#deebf7", "#9ecae1", "#6baed6"]  # widest band lightest
LINE_COLORS = ["#252525", "#08519c", "#d94801", "#31a354"]


def _zero_rule(value: float = 0.0, axis: str = "x") -> alt.Chart:
    data = pd.DataFrame({"v": [value]})
    enc = {axis: alt.X("v:Q") if axis == "x" else alt.Y("v:Q")}
    return alt.Chart(data).mark_rule(color="#636363", strokeWidth=1).encode(**enc)


def fan_chart(bands: pd.DataFrame, lines: pd.DataFrame, selected: pd.Timestamp | None,
              title: str) -> alt.LayerChart:
    """Central intervals as nested bands, realized generation, median forecast and two bids."""
    band_names = list(dict.fromkeys(bands["band"]))
    band_scale = alt.Scale(domain=band_names, range=BAND_COLORS[: len(band_names)])
    layers: list[alt.Chart] = []
    for name in band_names:  # widest first, so narrower bands are drawn on top
        layers.append(
            alt.Chart(bands[bands["band"] == name]).mark_area(opacity=1).encode(
                x=alt.X("time:T", title=TIME_TITLE),
                y=alt.Y("lower:Q", title="Generation (MWh)"),
                y2="upper:Q",
                color=alt.Color("band:N", title="Central interval", scale=band_scale),
                tooltip=[alt.Tooltip("time:T", format="%Y-%m-%d %H:%M"), "band:N",
                         alt.Tooltip("lower:Q", format=",.0f"),
                         alt.Tooltip("upper:Q", format=",.0f")]))
    series = list(dict.fromkeys(lines["series"]))
    line_scale = alt.Scale(domain=series, range=LINE_COLORS[: len(series)])
    dash_scale = alt.Scale(domain=series, range=[[1, 0], [1, 0], [5, 3], [2, 2]][: len(series)])
    layers.append(
        alt.Chart(lines).mark_line(strokeWidth=1.8).encode(
            x="time:T", y="mwh:Q",
            color=alt.Color("series:N", title="Series", scale=line_scale),
            strokeDash=alt.StrokeDash("series:N", scale=dash_scale, legend=None),
            tooltip=[alt.Tooltip("time:T", format="%Y-%m-%d %H:%M"), "series:N",
                     alt.Tooltip("mwh:Q", format=",.1f")]))
    if selected is not None:
        sel = pd.DataFrame({"time": [selected]})
        layers.append(alt.Chart(sel).mark_rule(color="#cb181d", strokeWidth=1.5).encode(
            x="time:T"))
    return (alt.layer(*layers).resolve_scale(color="independent")
            .properties(title=title, height=380))


def reliability_chart(rel: pd.DataFrame, title: str) -> alt.LayerChart:
    """Observed share below each quantile minus its nominal level."""
    base = alt.Chart(rel).encode(
        x=alt.X("level:Q", title="Nominal quantile level", scale=alt.Scale(domain=[0, 1])),
        y=alt.Y("deviation:Q", title="Observed share below − nominal level"),
        color=VARIANT_COLOR, strokeDash=PERIOD_DASH,
        detail="period:N",
        tooltip=["period:N", "variant:N", alt.Tooltip("level:Q", format=".2f"),
                 alt.Tooltip("observed_share_below:Q", format=".4f"),
                 alt.Tooltip("deviation:Q", format="+.4f")])
    return (alt.layer(_zero_rule(axis="y"), base.mark_line(point=True))
            .properties(title=title, height=320))


def coverage_chart(cov: pd.DataFrame, level: int) -> alt.LayerChart:
    """Monthly coverage of the central `level` percent interval with the nominal line."""
    col = f"coverage_{level}"
    base = alt.Chart(cov).encode(
        x=alt.X("month_start:T", title="Month", axis=alt.Axis(format="%Y-%m")),
        y=alt.Y(f"{col}:Q", title=f"Coverage of the {level}% interval",
                axis=alt.Axis(format="%")),
        color=VARIANT_COLOR, strokeDash=PERIOD_DASH, detail="period:N",
        tooltip=["period:N", "variant:N", alt.Tooltip("month_start:T", format="%Y-%m"),
                 "hours:Q", alt.Tooltip(f"{col}:Q", format=".3f")])
    nominal = (alt.Chart(pd.DataFrame({"v": [level / 100]}))
               .mark_rule(color="#636363", strokeDash=[2, 2]).encode(y="v:Q"))
    return (alt.layer(nominal, base.mark_line(point=True))
            .properties(title=f"Monthly coverage, {level}% central interval (nominal "
                              f"{level}%)", height=300))


def totals_chart(totals: pd.DataFrame, title: str) -> alt.Chart:
    arms = [a for a in ARM_ORDER if a in set(totals["arm"])]
    return alt.Chart(totals).mark_bar().encode(
        x=alt.X("arm:N", sort=arms, title="Arm"),
        xOffset=alt.XOffset("period:N", sort=PERIOD_DOMAIN),
        y=alt.Y("total_cost_million_tl:Q", title="Total imbalance cost (million TL)"),
        color=PERIOD_COLOR,
        tooltip=["period:N", "arm:N", "hours:Q",
                 alt.Tooltip("total_cost_million_tl:Q", format=",.2f"),
                 alt.Tooltip("reduction_vs_median_uncal:Q", format=".2%")],
    ).properties(title=title, height=320)


def reduction_chart(totals: pd.DataFrame, title: str) -> alt.LayerChart:
    data = totals[totals["arm"] != "median_uncal"]
    arms = [a for a in ARM_ORDER if a in set(data["arm"])]
    bars = alt.Chart(data).mark_bar().encode(
        x=alt.X("arm:N", sort=arms, title="Arm"),
        xOffset=alt.XOffset("period:N", sort=PERIOD_DOMAIN),
        y=alt.Y("reduction_vs_median_uncal:Q", title="Reduction vs median_uncal",
                axis=alt.Axis(format="%")),
        color=PERIOD_COLOR,
        tooltip=["period:N", "arm:N",
                 alt.Tooltip("reduction_vs_median_uncal:Q", format=".2%")])
    return alt.layer(_zero_rule(axis="y"), bars).properties(title=title, height=320)


def interval_chart(frame: pd.DataFrame, title: str, x_title: str) -> alt.LayerChart:
    """Point estimate with the 95% intervals of 1-day blocks (thick) and 7-day blocks (thin)
    per row and period, and a line at zero. Columns: row, period, reduction,
    reduction_ci_low_1d, reduction_ci_high_1d, reduction_ci_low_7d, reduction_ci_high_7d."""
    rows = list(dict.fromkeys(frame["row"]))
    y = alt.Y("row:N", sort=rows, title=None, axis=alt.Axis(labelLimit=420))
    y_off = alt.YOffset("period:N", sort=PERIOD_DOMAIN)
    tip = ["row:N", "period:N", alt.Tooltip("reduction:Q", format=".2%"),
           alt.Tooltip("reduction_ci_low_1d:Q", format=".2%"),
           alt.Tooltip("reduction_ci_high_1d:Q", format=".2%"),
           alt.Tooltip("reduction_ci_low_7d:Q", format=".2%"),
           alt.Tooltip("reduction_ci_high_7d:Q", format=".2%")]
    base = alt.Chart(frame).encode(y=y, yOffset=y_off, color=PERIOD_COLOR, tooltip=tip)
    seven = base.mark_rule(strokeWidth=1.5, opacity=0.6).encode(
        x=alt.X("reduction_ci_low_7d:Q", title=x_title, axis=alt.Axis(format="%")),
        x2="reduction_ci_high_7d:Q")
    one = base.mark_rule(strokeWidth=5).encode(x="reduction_ci_low_1d:Q",
                                               x2="reduction_ci_high_1d:Q")
    point = base.mark_point(filled=True, size=45, opacity=1).encode(
        x="reduction:Q")
    return (alt.layer(_zero_rule(axis="x"), seven, one, point)
            .properties(title=title, height=max(160, 34 * len(rows))))


def tau_hour_chart(tau: pd.DataFrame, title: str) -> alt.LayerChart:
    lines = alt.Chart(tau).mark_line(point=True).encode(
        x=alt.X("hour:O", title="Delivery hour (Europe/Istanbul)"),
        y=alt.Y("value:Q", title="τ", scale=alt.Scale(domain=[0, 1])),
        color=alt.Color("tau:N", title="Series",
                        scale=alt.Scale(range=["#3182bd", "#636363"])),
        strokeDash=PERIOD_DASH, detail="period:N",
        tooltip=["period:N", "tau:N", "hour:O", alt.Tooltip("value:Q", format=".3f")])
    half = (alt.Chart(pd.DataFrame({"v": [0.5]}))
            .mark_rule(color="#bdbdbd", strokeDash=[2, 2]).encode(y="v:Q"))
    return alt.layer(half, lines).properties(title=title, height=320)


def whatif_chart(curve: pd.DataFrame, rule_total: float, fixed_tau: float, fixed_total: float,
                 title: str) -> alt.LayerChart:
    """Yearly cost of a fixed tau over the grid, the chosen fixed tau and the tau_hat rule."""
    c = curve.assign(total_cost_million_tl=curve["total_cost_tl"] / 1e6)
    line = alt.Chart(c).mark_line(point=True, color="#636363").encode(
        x=alt.X("tau:Q", title="Fixed quantile level τ (same in every hour)",
                scale=alt.Scale(domain=[0, 1])),
        y=alt.Y("total_cost_million_tl:Q", title="Total imbalance cost 2025 (million TL)",
                scale=alt.Scale(zero=False)),
        tooltip=[alt.Tooltip("tau:Q", format=".2f"),
                 alt.Tooltip("total_cost_million_tl:Q", format=",.2f")])
    rule = (alt.Chart(pd.DataFrame({"v": [rule_total / 1e6], "label": ["τ̂ rule"]}))
            .mark_rule(color="#31a354", strokeWidth=2)
            .encode(y="v:Q", tooltip=[alt.Tooltip("v:Q", title="τ̂ rule (million TL)",
                                                  format=",.2f")]))
    point = (alt.Chart(pd.DataFrame({"tau": [fixed_tau], "v": [fixed_total / 1e6]}))
             .mark_point(filled=True, size=120, color="#d94801")
             .encode(x="tau:Q", y="v:Q",
                     tooltip=[alt.Tooltip("tau:Q", format=".2f"),
                              alt.Tooltip("v:Q", title="fixed τ (million TL)",
                                          format=",.2f")]))
    return alt.layer(line, rule, point).properties(title=title, height=320)
