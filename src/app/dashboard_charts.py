"""Altair charts of the dashboard (D-52, D-54). Pure functions: each takes a table from
src/app/dashboard_data.py and returns a chart; nothing is read or computed here.

Titles are not part of the charts: the pages write them above each chart, so that a long title
is never cut by the chart width (D-54). Line style marks the period everywhere: 2025 validation
dashed, 2026 pre-registered test solid; the period legend shows the line style.
"""

from __future__ import annotations

import altair as alt
import pandas as pd

from src.app.dashboard_data import ARM_ORDER, PERIODS

TIME_TITLE = "Time (Europe/Istanbul, UTC+3)"
PERIOD_DOMAIN = [PERIODS[2025], PERIODS[2026]]
STROKE_LEGEND = {"symbolType": "stroke", "symbolStrokeWidth": 2, "symbolSize": 400}
PERIOD_DASH = alt.StrokeDash(
    "period:N", title="Period", scale=alt.Scale(domain=PERIOD_DOMAIN, range=[[6, 4], [1, 0]]),
    legend=alt.Legend(symbolStrokeColor="#525252", **STROKE_LEGEND))
PERIOD_COLOR = alt.Color("period:N", title="Period",
                         scale=alt.Scale(domain=PERIOD_DOMAIN, range=["#9e9ac8", "#54278f"]))
VARIANT_COLOR = alt.Color(
    "variant:N", title="Quantiles",
    scale=alt.Scale(domain=["uncalibrated", "calibrated"], range=["#e6550d", "#3182bd"]),
    legend=alt.Legend(**STROKE_LEGEND))
BAND_COLORS = ["#deebf7", "#9ecae1", "#6baed6"]  # widest band lightest
LINE_COLORS = ["#252525", "#08519c", "#d94801", "#31a354"]
LINE_DASHES = [[1, 0], [1, 0], [6, 3], [2, 2]]  # realized, median, bid median, bid tau


def _rule(value: float, axis: str, color: str = "#636363",
          dash: list[int] | None = None) -> alt.Chart:
    enc = {axis: alt.X("v:Q") if axis == "x" else alt.Y("v:Q")}
    return (alt.Chart(pd.DataFrame({"v": [value]}))
            .mark_rule(color=color, strokeWidth=1, strokeDash=dash or [1, 0]).encode(**enc))


def _lines_by_period(data: pd.DataFrame, x: alt.X, y: alt.Y, color: alt.Color,
                     tooltip: list) -> alt.LayerChart:
    """Lines styled by period and small points without a period encoding, so the period legend
    shows the line style, not dots. `color` should carry a stroke legend (STROKE_LEGEND)."""
    lines = alt.Chart(data).mark_line(strokeWidth=2).encode(
        x=x, y=y, color=color, strokeDash=PERIOD_DASH, detail="period:N", tooltip=tooltip)
    points = alt.Chart(data).mark_point(filled=True, size=28).encode(
        x=x, y=y, color=color, tooltip=tooltip)
    return alt.layer(lines, points)


def fan_chart(bands: pd.DataFrame, lines: pd.DataFrame,
              selected: pd.Timestamp | None) -> alt.LayerChart:
    """Central intervals as nested bands (one legend), and realized generation, median and the
    two bids (one legend that shows the line styles)."""
    band_names = list(dict.fromkeys(bands["band"]))
    band_color = alt.Color("band:N", title="Central interval",
                           scale=alt.Scale(domain=band_names,
                                           range=BAND_COLORS[: len(band_names)]))
    band_layers = [  # widest first, so narrower bands are drawn on top
        alt.Chart(bands[bands["band"] == name]).mark_area(opacity=1).encode(
            x=alt.X("time:T", title=TIME_TITLE),
            y=alt.Y("lower:Q", title="Generation (MWh)"), y2="upper:Q", color=band_color,
            tooltip=[alt.Tooltip("time:T", format="%Y-%m-%d %H:%M"), "band:N",
                     alt.Tooltip("lower:Q", format=",.1f"),
                     alt.Tooltip("upper:Q", format=",.1f")])
        for name in band_names]
    series = list(dict.fromkeys(lines["series"]))
    series_line = alt.Chart(lines).mark_line(strokeWidth=2).encode(
        x="time:T", y="mwh:Q",
        color=alt.Color("series:N", title="Series", sort=series,
                        scale=alt.Scale(domain=series, range=LINE_COLORS[: len(series)]),
                        legend=alt.Legend(**STROKE_LEGEND)),
        strokeDash=alt.StrokeDash("series:N", title="Series", sort=series,
                                  scale=alt.Scale(domain=series,
                                                  range=LINE_DASHES[: len(series)]),
                                  legend=alt.Legend(**STROKE_LEGEND)),
        tooltip=[alt.Tooltip("time:T", format="%Y-%m-%d %H:%M"), "series:N",
                 alt.Tooltip("mwh:Q", format=",.1f")])
    layers: list = [alt.layer(*band_layers), series_line]
    if selected is not None:
        layers.append(alt.Chart(pd.DataFrame({"time": [selected]}))
                      .mark_rule(color="#cb181d", strokeWidth=1.5).encode(x="time:T"))
    return alt.layer(*layers).resolve_scale(color="independent").properties(height=380)


def reliability_chart(rel: pd.DataFrame) -> alt.LayerChart:
    """Observed share below each quantile minus its nominal level."""
    tip = ["period:N", "variant:N", alt.Tooltip("level:Q", format=".2f"),
           alt.Tooltip("observed_share_below:Q", format=".1%"),
           alt.Tooltip("deviation:Q", format="+.1%")]
    body = _lines_by_period(
        rel, alt.X("level:Q", title="Nominal quantile level", scale=alt.Scale(domain=[0, 1])),
        alt.Y("deviation:Q", title="Observed share below − nominal level",
              axis=alt.Axis(format="%")),
        VARIANT_COLOR, tip)
    return alt.layer(_rule(0, "y"), body).properties(height=320)


def coverage_chart(cov: pd.DataFrame, level: int) -> alt.LayerChart:
    """Monthly coverage of the central `level` percent interval with the nominal line."""
    col = f"coverage_{level}"
    tip = ["period:N", "variant:N", alt.Tooltip("month_start:T", format="%Y-%m"),
           alt.Tooltip("hours:Q", format=","), alt.Tooltip(f"{col}:Q", format=".1%")]
    body = _lines_by_period(
        cov, alt.X("month_start:T", title="Month", axis=alt.Axis(format="%Y-%m")),
        alt.Y(f"{col}:Q", title=f"Coverage of the {level}% interval", axis=alt.Axis(format="%")),
        VARIANT_COLOR, tip)
    return alt.layer(_rule(level / 100, "y", dash=[2, 2]), body).properties(height=300)


def totals_chart(totals: pd.DataFrame) -> alt.Chart:
    arms = [a for a in ARM_ORDER if a in set(totals["arm"])]
    return alt.Chart(totals).mark_bar().encode(
        x=alt.X("arm:N", sort=arms, title="Arm"),
        xOffset=alt.XOffset("period:N", sort=PERIOD_DOMAIN),
        y=alt.Y("total_cost_million_tl:Q", title="Total imbalance cost (million TL)",
                axis=alt.Axis(format=",.0f")),
        color=PERIOD_COLOR,
        tooltip=["period:N", "arm:N", alt.Tooltip("hours:Q", format=","),
                 alt.Tooltip("total_cost_million_tl:Q", format=",.1f"),
                 alt.Tooltip("reduction_vs_median_uncal:Q", format=".1%")],
    ).properties(height=320)


def reduction_chart(totals: pd.DataFrame) -> alt.LayerChart:
    data = totals[totals["arm"] != "median_uncal"]
    arms = [a for a in ARM_ORDER if a in set(data["arm"])]
    bars = alt.Chart(data).mark_bar().encode(
        x=alt.X("arm:N", sort=arms, title="Arm"),
        xOffset=alt.XOffset("period:N", sort=PERIOD_DOMAIN),
        y=alt.Y("reduction_vs_median_uncal:Q", title="Reduction vs median_uncal",
                axis=alt.Axis(format="%")),
        color=PERIOD_COLOR,
        tooltip=["period:N", "arm:N",
                 alt.Tooltip("reduction_vs_median_uncal:Q", format=".1%")])
    return alt.layer(_rule(0, "y"), bars).properties(height=320)


def interval_chart(frame: pd.DataFrame, x_title: str) -> alt.LayerChart:
    """Point estimate with the 95% intervals of 1-day blocks (thick) and 7-day blocks (thin)
    per row and period, and a line at zero. Columns: row, period, reduction,
    reduction_ci_low_1d, reduction_ci_high_1d, reduction_ci_low_7d, reduction_ci_high_7d.
    Rows keep the order of the frame."""
    rows = list(dict.fromkeys(frame["row"]))
    y = alt.Y("row:N", sort=rows, title=None, axis=alt.Axis(labelLimit=420))
    y_off = alt.YOffset("period:N", sort=PERIOD_DOMAIN)
    tip = ["row:N", "period:N", alt.Tooltip("reduction:Q", format=".1%"),
           alt.Tooltip("reduction_ci_low_1d:Q", format=".1%"),
           alt.Tooltip("reduction_ci_high_1d:Q", format=".1%"),
           alt.Tooltip("reduction_ci_low_7d:Q", format=".1%"),
           alt.Tooltip("reduction_ci_high_7d:Q", format=".1%")]
    base = alt.Chart(frame).encode(y=y, yOffset=y_off, color=PERIOD_COLOR, tooltip=tip)
    seven = base.mark_rule(strokeWidth=1.5, opacity=0.6).encode(
        x=alt.X("reduction_ci_low_7d:Q", title=x_title, axis=alt.Axis(format="%")),
        x2="reduction_ci_high_7d:Q")
    one = base.mark_rule(strokeWidth=5).encode(x="reduction_ci_low_1d:Q",
                                               x2="reduction_ci_high_1d:Q")
    point = base.mark_point(filled=True, size=45, opacity=1).encode(x="reduction:Q")
    return (alt.layer(_rule(0, "x"), seven, one, point)
            .properties(height=max(160, 34 * len(rows))))


def tau_hour_chart(tau: pd.DataFrame) -> alt.LayerChart:
    tip = ["period:N", "tau:N", "hour:O", alt.Tooltip("value:Q", format=".3f")]
    body = _lines_by_period(
        tau, alt.X("hour:O", title="Delivery hour (Europe/Istanbul)"),
        alt.Y("value:Q", title="τ", scale=alt.Scale(domain=[0, 1])),
        alt.Color("tau:N", title="Series", scale=alt.Scale(range=["#3182bd", "#636363"]),
                  legend=alt.Legend(**STROKE_LEGEND)), tip)
    return alt.layer(_rule(0.5, "y", color="#bdbdbd", dash=[2, 2]), body).properties(height=320)


def whatif_chart(curve: pd.DataFrame, rule_total: float, fixed_tau: float,
                 fixed_total: float) -> alt.LayerChart:
    """Yearly cost of a fixed tau over the grid, the chosen fixed tau and the tau_hat rule."""
    c = curve.assign(total_cost_million_tl=curve["total_cost_tl"] / 1e6)
    line = alt.Chart(c).mark_line(point=True, color="#636363").encode(
        x=alt.X("tau:Q", title="Fixed quantile level τ (same in every hour)",
                scale=alt.Scale(domain=[0, 1])),
        y=alt.Y("total_cost_million_tl:Q", title="Total imbalance cost 2025 (million TL)",
                scale=alt.Scale(zero=False), axis=alt.Axis(format=",.0f")),
        tooltip=[alt.Tooltip("tau:Q", format=".2f"),
                 alt.Tooltip("total_cost_million_tl:Q", format=",.1f")])
    rule = (alt.Chart(pd.DataFrame({"v": [rule_total / 1e6]}))
            .mark_rule(color="#31a354", strokeWidth=2)
            .encode(y="v:Q", tooltip=[alt.Tooltip("v:Q", title="τ̂ rule (million TL)",
                                                  format=",.1f")]))
    point = (alt.Chart(pd.DataFrame({"tau": [fixed_tau], "v": [fixed_total / 1e6]}))
             .mark_point(filled=True, size=120, color="#d94801")
             .encode(x="tau:Q", y="v:Q",
                     tooltip=[alt.Tooltip("tau:Q", format=".2f"),
                              alt.Tooltip("v:Q", title="fixed τ (million TL)",
                                          format=",.1f")]))
    return alt.layer(line, rule, point).properties(height=320)
