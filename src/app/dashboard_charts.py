"""Altair charts of the dashboard (D-52, D-54, D-55). Pure functions: each takes a table from
src/app/dashboard_data.py or src/app/dashboard_story.py and returns a chart; nothing is read
or computed here.

Fixed meaning of colors in every chart: realized generation in the strongest contrast to the page
(black on white, white on dark), point-forecast bid grey, our rule (tau-hat bid, calibrated)
green, forecast bands blue tones; line style 2025 validation dashed, 2026 pre-registered test
solid (bars and intervals: 2025 pale, 2026 solid). Every chart has at most one legend: series
that share a legend share one field and one scale. Titles are written by the pages above the
charts, so they are never cut (D-54).

The static site draws reliability_chart, coverage_chart, tau_hour_chart, interval_chart,
totals_chart and pinball_chart too, on a white page. What only the pages of the dashboard need is
an option (`colors`, `value_labels`) or added by for_page, so the charts of the site do not change
(D-60).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import altair as alt
import pandas as pd

from src.app.dashboard_data import ARM_NAMES, ARM_ORDER, PERIODS, REALIZED

TIME_TITLE = "Time (Europe/Istanbul, UTC+3)"
PERIOD_DOMAIN = [PERIODS[2025], PERIODS[2026]]
PERIOD_DASHES = {PERIODS[2025]: [6, 4], PERIODS[2026]: [1, 0]}
# Legend labels are long ("calibrated · 2026 pre-registered test"): no cut below 420 px.
LABEL_LIMIT = 420
# Opacity channels get the field order (sort), so Vega-Lite does not warn about an unsorted
# discrete field.
PERIOD_OPACITY = alt.Opacity("period:N", title="Period", sort=PERIOD_DOMAIN,
                             scale=alt.Scale(domain=PERIOD_DOMAIN, range=[0.35, 1.0]),
                             legend=alt.Legend(labelLimit=LABEL_LIMIT))
PERIOD_FILL = alt.FillOpacity("period:N", title="Period", sort=PERIOD_DOMAIN,
                              scale=alt.Scale(domain=PERIOD_DOMAIN, range=[0.25, 1.0]),
                              legend=alt.Legend(labelLimit=LABEL_LIMIT))
STROKE_LEGEND = {"symbolType": "stroke", "symbolStrokeWidth": 2.5, "symbolSize": 400,
                 "labelLimit": LABEL_LIMIT}


@dataclass(frozen=True)
class Palette:
    """The colors of the charts by their meaning, for one background."""

    background: str  # of the page; ring around the points of the intervals
    ink: str  # intervals with their points, values written in a chart
    realized: str  # realized generation and realized tau
    arms: dict[str, str]  # the bids
    tau_hat: str  # estimated tau by hour
    bands: tuple[str, ...]  # central intervals: widest first, nearest to the background
    forecast: dict[str, str]  # forecast curve of one hour, median of the forecast
    variants: dict[str, str]  # reliability and coverage before and after calibration
    baseline: str  # baseline models
    line: str  # reference lines, cost curve of a fixed tau
    half: str  # line at tau = 0.5
    mark: str  # zero line of the intervals, selected hour
    chosen: str  # chosen fixed tau


LIGHT = Palette(  # static site
    background="#ffffff", ink="#252525", realized="#000000",
    arms={"median_uncal": "#737373", "tau_cal": "#238b45", "tau_uncal": "#74c476",
          "median_cal": "#9e9ac8", "oracle_cal": "#bdbdbd"},
    tau_hat="#31a354", bands=("#deebf7", "#9ecae1", "#6baed6"),
    forecast={"calibrated": "#2171b5", "uncalibrated": "#9ecae1"},
    variants={"uncalibrated": "#e6550d", "calibrated": "#2171b5"},
    baseline="#969696", line="#636363", half="#bdbdbd", mark="#cb181d", chosen="#d94801")
# Pages of the dashboard. Chosen by contrast with the background and by the distance between the
# series of a chart, also as seen with red-green color blindness (tests/test_dashboard_app.py).
DARK = Palette(
    background="#12161c", ink="#e6e9ed", realized="#ffffff",
    arms={"median_uncal": "#aab4bf", "tau_cal": "#2bc279", "tau_uncal": "#a7e4a0",
          "median_cal": "#877bc2", "oracle_cal": "#666f7a"},
    tau_hat="#2bc279", bands=("#1d4264", "#28567e", "#346a9a"),
    forecast={"calibrated": "#4a96dc", "uncalibrated": "#4a6d8a"},
    variants={"uncalibrated": "#df814a", "calibrated": "#4a96dc"},
    baseline="#909aa5", line="#909aa5", half="#666f7a", mark="#f26d6d", chosen="#e09b34")


def series_color(name: str, colors: Palette = LIGHT) -> str:
    """Color of a named series, by the fixed meaning of the dashboard."""
    if name == REALIZED:
        return colors.realized
    for arm, label in ARM_NAMES.items():
        if name == label:
            return colors.arms[arm]
    for variant, color in colors.forecast.items():
        if name.endswith(f"({variant})"):
            return color
    raise KeyError(name)


LEGEND_ENTRY_PX = 240  # room for the longest legend label ("Forecast quantiles (uncalibrated)")
VALUE_LABEL_PX = 80  # room for the longest value label ("2026: −10.88%")
LABELLED_BAR_PX = 46  # height of one bid in the charts with value labels (two bars)


def for_page(figure: alt.TopLevelMixin, height: int | None = None,
             columns: int = 2) -> alt.TopLevelMixin:
    """The chart as the pages of the dashboard show it. The legend stands above the plot,
    without a title and in at most `columns` columns, as many as the page has room for; in a
    page with room for one it ends at the right edge, so its labels are not cut. `height`
    (default: the height of the chart) is the height of the plot alone, so a long legend makes
    the whole longer and never the plot smaller. Axis titles end at the right edge, so a narrow
    plot does not cut them, and x labels that would touch are left out."""
    page = "containerSize()[0]"
    fitting = f"clamp(floor({page} / {LEGEND_ENTRY_PX}), 1, {columns})"
    anchor = f"{page} < {2 * LEGEND_ENTRY_PX} ? 'end' : 'start'"
    if height is not None:
        figure = figure.properties(height=height)
    return (figure.properties(autosize=alt.AutoSizeParams(type="fit-x", contains="padding"))
            .configure_legend(orient="top", titleFontSize=0, titlePadding=0,
                              columns=alt.ExprRef(f"isFinite({page}) ? {fitting} : {columns}"),
                              layout=alt.ExprRef(f"{{offset: 14, top: {{anchor: {anchor}}}}}"))
            .configure_axisX(titleAnchor="end", labelAngle=0, labelOverlap=True,
                             labelSeparation=6))


def _rule(value: float, axis: str, color: str, dash: list[int] | None = None) -> alt.Chart:
    enc = {axis: alt.X("v:Q") if axis == "x" else alt.Y("v:Q")}
    return (alt.Chart(pd.DataFrame({"v": [value]}))
            .mark_rule(color=color, strokeWidth=1, strokeDash=dash or [1, 0]).encode(**enc))


def _keyed_lines(data: pd.DataFrame, group: str, group_colors: dict[str, str], title: str,
                 x: alt.X, y: alt.Y, tooltip: list) -> alt.Chart:
    """Lines per group and period with one legend: the field `key` ('<group> · <period>')
    carries both the color (by group) and the line style (by period)."""
    d = data.assign(key=data[group].astype(str) + " · " + data["period"])
    keys = [f"{g} · {p}" for g in group_colors for p in PERIOD_DOMAIN
            if f"{g} · {p}" in set(d["key"])]
    color_range = [group_colors[k.split(" · ")[0]] for k in keys]
    dash_range = [PERIOD_DASHES[k.split(" · ")[1]] for k in keys]
    legend = alt.Legend(**STROKE_LEGEND)
    return alt.Chart(d).mark_line(strokeWidth=2).encode(
        x=x, y=y,
        color=alt.Color("key:N", title=title, sort=keys,
                        scale=alt.Scale(domain=keys, range=color_range), legend=legend),
        strokeDash=alt.StrokeDash("key:N", title=title, sort=keys,
                                  scale=alt.Scale(domain=keys, range=dash_range),
                                  legend=legend),
        tooltip=tooltip)


def fan_chart(bands: pd.DataFrame, lines: pd.DataFrame, selected: pd.Timestamp | None,
              colors: Palette = LIGHT) -> alt.LayerChart:
    """Forecast bands, realized generation and bids over time, with one legend: bands and
    lines share the field `series` and one color scale. The time axis shows hours for one day
    and dates, each once, for a longer range."""
    days = (bands["time"].max() - bands["time"].min()).days + 1
    time_axis = (alt.Axis(format="%H:%M", tickCount=8) if days == 1 else
                 alt.Axis(format="%d %b", tickCount=alt.TimeIntervalStep(
                     interval="day", step=math.ceil(days / 10))))
    band_names = list(dict.fromkeys(bands["band"]))
    line_names = list(dict.fromkeys(lines["series"]))
    domain = band_names + line_names
    scale = alt.Scale(domain=domain, range=[*colors.bands[: len(band_names)],
                                            *(series_color(n, colors) for n in line_names)])
    color = alt.Color("series:N", title="Series", sort=domain, scale=scale,
                      legend=alt.Legend(symbolType="square", symbolSize=110,
                                        labelLimit=LABEL_LIMIT))
    b = bands.rename(columns={"band": "series"})
    layers: list = [  # widest band first, so narrower bands are drawn on top
        alt.Chart(b[b["series"] == name]).mark_area(opacity=1).encode(
            x=alt.X("time:T", title=TIME_TITLE, axis=time_axis),
            y=alt.Y("lower:Q", title="Generation (MWh)"), y2="upper:Q", color=color,
            tooltip=[alt.Tooltip("time:T", format="%Y-%m-%d %H:%M"),
                     alt.Tooltip("series:N", title="central interval"),
                     alt.Tooltip("lower:Q", format=",.1f"),
                     alt.Tooltip("upper:Q", format=",.1f")])
        for name in band_names]
    layers.append(alt.Chart(lines).mark_line(strokeWidth=2).encode(
        x="time:T", y="mwh:Q", color=color,
        tooltip=[alt.Tooltip("time:T", format="%Y-%m-%d %H:%M"), "series:N",
                 alt.Tooltip("mwh:Q", format=",.1f")]))
    if selected is not None:
        layers.append(alt.Chart(pd.DataFrame({"time": [selected]}))
                      .mark_rule(color=colors.mark, strokeWidth=1.5, strokeDash=[3, 2])
                      .encode(x="time:T"))
    return alt.layer(*layers).properties(height=280)


def hour_chart(curves: pd.DataFrame, paths: pd.DataFrame, x_range: tuple[float, float],
               colors: Palette = LIGHT) -> alt.LayerChart:
    """Forecast distribution of one hour: generation (x) against quantile level (y); a path at
    the bid level runs to the curve and down to the bid (green: tau-hat bid, grey: median);
    realized generation as a vertical line. One legend."""
    names = list(dict.fromkeys(curves["series"])) + list(dict.fromkeys(paths["series"]))
    color = alt.Color("series:N", title="Series", sort=names,
                      scale=alt.Scale(domain=names,
                                      range=[series_color(n, colors) for n in names]),
                      legend=alt.Legend(**STROKE_LEGEND))
    x = alt.X("mwh:Q", title="Generation (MWh)",
              scale=alt.Scale(domain=list(x_range), nice=False),
              axis=alt.Axis(format=",.0f", tickCount=8))
    y = alt.Y("level:Q", title="Quantile level (share of outcomes below)",
              scale=alt.Scale(domain=[0, 1]))
    curve = alt.Chart(curves).mark_line(point=True, strokeWidth=2).encode(
        x=x, y=y, color=color, detail="series:N", order="level:Q",
        tooltip=["series:N", alt.Tooltip("level:Q", format=".2f"),
                 alt.Tooltip("mwh:Q", format=",.1f")])
    guide = alt.Chart(paths).mark_line(strokeWidth=2.5).encode(
        x=x, y=y, color=color, detail="series:N", order="order:Q",
        tooltip=["series:N", alt.Tooltip("level:Q", format=".3f"),
                 alt.Tooltip("mwh:Q", format=",.1f")])
    return alt.layer(curve, guide).properties(height=260)


def reliability_chart(rel: pd.DataFrame, colors: Palette = LIGHT) -> alt.LayerChart:
    """Observed share below each quantile minus its nominal level."""
    tip = ["period:N", "variant:N", alt.Tooltip("level:Q", format=".2f"),
           alt.Tooltip("observed_share_below:Q", format=".1%"),
           alt.Tooltip("deviation:Q", format="+.1%")]
    lines = _keyed_lines(
        rel, "variant", colors.variants, "Quantiles and period",
        alt.X("level:Q", title="Nominal quantile level", scale=alt.Scale(domain=[0, 1])),
        alt.Y("deviation:Q", title="Observed share below − nominal level",
              axis=alt.Axis(format="%")), tip)
    return alt.layer(_rule(0, "y", colors.line), lines).properties(height=340)


def coverage_chart(cov: pd.DataFrame, level: int, colors: Palette = LIGHT) -> alt.LayerChart:
    """Monthly coverage of the central `level` percent interval with the nominal line."""
    col = f"coverage_{level}"
    tip = ["period:N", "variant:N", alt.Tooltip("month_start:T", format="%Y-%m"),
           alt.Tooltip("hours:Q", format=","), alt.Tooltip(f"{col}:Q", format=".1%")]
    lines = _keyed_lines(
        cov, "variant", colors.variants, "Quantiles and period",
        alt.X("month_start:T", title="Month", axis=alt.Axis(format="%Y-%m")),
        alt.Y(f"{col}:Q", title=f"Coverage of the {level}% interval", axis=alt.Axis(format="%")),
        tip)
    nominal = _rule(level / 100, "y", colors.line, dash=[2, 2])
    return alt.layer(nominal, lines).properties(height=300)


def pinball_chart(quality: pd.DataFrame, colors: Palette = LIGHT) -> alt.Chart:
    """Pinball loss per method (plain name in `name`, rows in the order of the frame), colored
    by variant as in the reliability charts (baselines grey, uncalibrated orange, calibrated
    blue), 2025 pale and 2026 solid; one legend (period). Columns: name, method, variant,
    period, pinball_mwh (used by the static site, D-56)."""
    names = list(dict.fromkeys(quality["name"]))
    variant = quality.drop_duplicates("name").set_index("name")["variant"]
    group_colors = {"baseline": colors.baseline, **colors.variants}
    scale = alt.Scale(domain=names, range=[group_colors[variant[n]] for n in names])
    return alt.Chart(quality).mark_bar(strokeWidth=1.2).encode(
        y=alt.Y("name:N", sort=names, title=None, axis=alt.Axis(labelLimit=320)),
        yOffset=alt.YOffset("period:N", sort=PERIOD_DOMAIN),
        x=alt.X("pinball_mwh:Q", title="Pinball loss, mean over hours and quantiles (MWh)",
                axis=alt.Axis(format=",.0f")),
        color=alt.Color("name:N", sort=names, legend=None, scale=scale),
        stroke=alt.Stroke("name:N", sort=names, legend=None, scale=scale),
        fillOpacity=PERIOD_FILL,
        tooltip=["name:N", alt.Tooltip("method:N", title="technical name"), "period:N",
                 alt.Tooltip("pinball_mwh:Q", format=",.1f")],
    ).properties(height=36 * len(names))


def _arm_frame(totals: pd.DataFrame) -> pd.DataFrame:
    return totals.assign(bid=totals["arm"].map(ARM_NAMES))


YEARS = {label: str(year) for year, label in PERIODS.items()}  # '2025 validation' -> '2025'


def _with_value_labels(bars: alt.Chart, d: pd.DataFrame, column: str, number: str,
                       colors: Palette) -> alt.LayerChart:
    """The bars with year and value written at their end ('2026: 3,804'), so the chart needs no
    legend. `number`: format of the value. A bar left of zero has its label right of zero. The
    x axis ends VALUE_LABEL_PX after the longest bar, at any width of the plot."""
    low, high = min(float(d[column].min()), 0.0), max(float(d[column].max()), 0.0)
    bars = bars.copy(deep=True)
    bars.encoding.x.scale = alt.Scale(nice=False, domainMin=low, domainMax=alt.ExprRef(
        f"{low} + {high - low} * width / max(width - {VALUE_LABEL_PX}, 1)"))
    value = d[column].map(lambda v: format(v, number).replace("-", "−"))
    label = d.assign(label=d["period"].map(YEARS) + ": " + value, end=d[column].clip(lower=0))
    text = alt.Chart(label).mark_text(
        align="left", dx=5, fontSize=12, color=colors.ink).encode(
        y=bars.encoding.y, yOffset=bars.encoding.yOffset, x="end:Q", text="label:N")
    return alt.layer(bars, text)


def totals_chart(totals: pd.DataFrame, value_labels: bool = False,
                 colors: Palette = LIGHT) -> alt.Chart | alt.LayerChart:
    """Total cost per arm (plain names), 2025 pale and 2026 solid. `value_labels`: year and
    value at the end of each bar (Vega has no legend for a fill opacity)."""
    d = _arm_frame(totals)
    arms = [a for a in ARM_ORDER if a in set(d["arm"])]
    names = [ARM_NAMES[a] for a in arms]
    scale = alt.Scale(domain=names, range=[colors.arms[a] for a in arms])
    bars = alt.Chart(d).mark_bar(strokeWidth=1.2).encode(
        y=alt.Y("bid:N", sort=names, title=None, axis=alt.Axis(labelLimit=320)),
        yOffset=alt.YOffset("period:N", sort=PERIOD_DOMAIN),
        # five ticks: with the default count the last two labels touch at narrow widths
        x=alt.X("total_cost_million_tl:Q", title="Total imbalance cost (million TL)",
                axis=alt.Axis(format=",.0f", tickCount=5)),
        color=alt.Color("bid:N", sort=names, legend=None, scale=scale),
        stroke=alt.Stroke("bid:N", sort=names, legend=None, scale=scale),
        fillOpacity=PERIOD_FILL,
        tooltip=["bid:N", alt.Tooltip("arm:N", title="technical name"), "period:N",
                 alt.Tooltip("hours:Q", format=","),
                 alt.Tooltip("total_cost_million_tl:Q", format=",.1f"),
                 alt.Tooltip("reduction_vs_median_uncal:Q", format=".2%")])
    if value_labels:
        return (_with_value_labels(bars, d, "total_cost_million_tl", ",.0f", colors)
                .properties(height=LABELLED_BAR_PX * len(arms)))
    return bars.properties(height=60 * len(arms))


def reduction_chart(totals: pd.DataFrame, colors: Palette = LIGHT) -> alt.LayerChart:
    """Cost reduction of each arm against the point-forecast bid, with year and value at the end
    of each bar."""
    d = _arm_frame(totals[totals["arm"] != "median_uncal"])
    arms = [a for a in ARM_ORDER if a in set(d["arm"])]
    names = [ARM_NAMES[a] for a in arms]
    scale = alt.Scale(domain=names, range=[colors.arms[a] for a in arms])
    bars = alt.Chart(d).mark_bar(strokeWidth=1.2).encode(
        y=alt.Y("bid:N", sort=names, title=None, axis=alt.Axis(labelLimit=320)),
        yOffset=alt.YOffset("period:N", sort=PERIOD_DOMAIN),
        x=alt.X("reduction_vs_median_uncal:Q", title="Reduction vs point-forecast bid",
                axis=alt.Axis(format="%", tickCount=5)),
        color=alt.Color("bid:N", sort=names, legend=None, scale=scale),
        stroke=alt.Stroke("bid:N", sort=names, legend=None, scale=scale),
        fillOpacity=PERIOD_FILL,
        tooltip=["bid:N", alt.Tooltip("arm:N", title="technical name"), "period:N",
                 alt.Tooltip("reduction_vs_median_uncal:Q", format=".2%")])
    labelled = _with_value_labels(bars, d, "reduction_vs_median_uncal", ".2%", colors)
    zero = _rule(0, "x", colors.line)
    return alt.layer(labelled, zero).properties(height=LABELLED_BAR_PX * len(arms))


def interval_chart(frame: pd.DataFrame, x_title: str,
                   colors: Palette = LIGHT) -> alt.LayerChart:
    """Point estimate with the 95% intervals of 1-day blocks (thick) and 7-day blocks (thin)
    per row, 2025 pale and 2026 solid, and a line at zero; one legend (period). Columns: row,
    period, reduction, reduction_ci_low_1d, reduction_ci_high_1d, reduction_ci_low_7d,
    reduction_ci_high_7d; optional technical. Rows keep the order of the frame."""
    rows = list(dict.fromkeys(frame["row"]))
    y = alt.Y("row:N", sort=rows, title=None, axis=alt.Axis(labelLimit=420))
    y_off = alt.YOffset("period:N", sort=PERIOD_DOMAIN)
    tip = ["row:N", "period:N", alt.Tooltip("reduction:Q", format=".2%"),
           alt.Tooltip("reduction_ci_low_1d:Q", format=".2%"),
           alt.Tooltip("reduction_ci_high_1d:Q", format=".2%"),
           alt.Tooltip("reduction_ci_low_7d:Q", format=".2%"),
           alt.Tooltip("reduction_ci_high_7d:Q", format=".2%")]
    if "technical" in frame.columns:
        tip.insert(1, alt.Tooltip("technical:N", title="technical name"))
    base = alt.Chart(frame).encode(y=y, yOffset=y_off, opacity=PERIOD_OPACITY, tooltip=tip)
    seven = base.mark_rule(strokeWidth=1.5, color=colors.ink).encode(
        x=alt.X("reduction_ci_low_7d:Q", title=x_title, axis=alt.Axis(format="%")),
        x2="reduction_ci_high_7d:Q")
    one = base.mark_rule(strokeWidth=6, color=colors.ink).encode(
        x="reduction_ci_low_1d:Q", x2="reduction_ci_high_1d:Q")
    point = base.mark_point(filled=True, size=70, color=colors.ink,
                            stroke=colors.background, strokeWidth=1).encode(x="reduction:Q")
    return (alt.layer(_rule(0, "x", colors.mark), seven, one, point)
            .properties(height=max(160, 40 * len(rows))))


def tau_hour_chart(tau: pd.DataFrame, colors: Palette = LIGHT) -> alt.LayerChart:
    tip = ["period:N", "tau:N", "hour:O", alt.Tooltip("value:Q", format=".3f")]
    lines = _keyed_lines(
        tau, "tau", {"estimated τ̂ (mean)": colors.tau_hat, "realized τ* (mean)": colors.realized},
        "τ and period",
        alt.X("hour:O", title="Delivery hour (Europe/Istanbul)"),
        alt.Y("value:Q", title="τ", scale=alt.Scale(domain=[0, 1])), tip)
    return alt.layer(_rule(0.5, "y", colors.half, dash=[2, 2]), lines).properties(height=320)


def whatif_chart(curve: pd.DataFrame, rule_total: float, fixed_tau: float, fixed_total: float,
                 colors: Palette = LIGHT) -> alt.LayerChart:
    """Yearly cost of a fixed tau over the grid (grey), the tau-hat rule (green line) and the
    chosen fixed tau (orange point). No legend; the page names the marks."""
    c = curve.assign(total_cost_million_tl=curve["total_cost_tl"] / 1e6)
    line = alt.Chart(c).mark_line(point={"color": colors.line}, color=colors.line).encode(
        x=alt.X("tau:Q", title="Fixed quantile level τ (same in every hour)",
                scale=alt.Scale(domain=[0, 1])),
        y=alt.Y("total_cost_million_tl:Q", title="Total imbalance cost 2025 (million TL)",
                scale=alt.Scale(zero=False), axis=alt.Axis(format=",.0f")),
        tooltip=[alt.Tooltip("tau:Q", format=".2f"),
                 alt.Tooltip("total_cost_million_tl:Q", format=",.1f")])
    rule = (alt.Chart(pd.DataFrame({"v": [rule_total / 1e6]}))
            .mark_rule(color=colors.arms["tau_cal"], strokeWidth=2)
            .encode(y="v:Q", tooltip=[alt.Tooltip("v:Q", title="τ̂ rule (million TL)",
                                                  format=",.1f")]))
    point = (alt.Chart(pd.DataFrame({"tau": [fixed_tau], "v": [fixed_total / 1e6]}))
             .mark_point(filled=True, size=120, color=colors.chosen, opacity=1)
             .encode(x="tau:Q", y="v:Q",
                     tooltip=[alt.Tooltip("tau:Q", format=".2f"),
                              alt.Tooltip("v:Q", title="fixed τ (million TL)",
                                          format=",.1f")]))
    return alt.layer(line, rule, point).properties(height=240)
