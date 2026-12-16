"""Altair charts of the dashboard (D-52, D-54, D-55). Pure functions: each takes a table from
src/app/dashboard_data.py or src/app/dashboard_story.py and returns a chart; nothing is read
or computed here.

Fixed meaning of colors on every page: realized generation black, point-forecast bid grey,
our rule (tau-hat bid, calibrated) green, forecast bands blue tones; line style 2025
validation dashed, 2026 pre-registered test solid (bars and intervals: 2025 pale, 2026 solid).
Every chart has at most one legend: series that share a legend share one field and one scale.
Titles are written by the pages above the charts, so they are never cut (D-54).
"""

from __future__ import annotations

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

REALIZED_COLOR = "#000000"
ARM_COLORS = {"median_uncal": "#737373", "tau_cal": "#238b45", "tau_uncal": "#74c476",
              "median_cal": "#9e9ac8", "oracle_cal": "#bdbdbd"}
FORECAST_COLORS = {"calibrated": "#2171b5", "uncalibrated": "#9ecae1"}
BAND_COLORS = ["#deebf7", "#9ecae1", "#6baed6"]  # widest band lightest
VARIANT_COLORS = {"uncalibrated": "#e6550d", "calibrated": "#2171b5"}
TAU_COLORS = {"estimated τ̂ (mean)": "#31a354", "realized τ* (mean)": "#000000"}
INTERVAL_COLOR = "#252525"


def series_color(name: str) -> str:
    """Color of a named series, by the fixed meaning of the dashboard."""
    if name == REALIZED:
        return REALIZED_COLOR
    for arm, label in ARM_NAMES.items():
        if name == label:
            return ARM_COLORS[arm]
    for variant, color in FORECAST_COLORS.items():
        if name.endswith(f"({variant})"):
            return color
    raise KeyError(name)


def _rule(value: float, axis: str, color: str = "#636363",
          dash: list[int] | None = None) -> alt.Chart:
    enc = {axis: alt.X("v:Q") if axis == "x" else alt.Y("v:Q")}
    return (alt.Chart(pd.DataFrame({"v": [value]}))
            .mark_rule(color=color, strokeWidth=1, strokeDash=dash or [1, 0]).encode(**enc))


def _keyed_lines(data: pd.DataFrame, group: str, colors: dict[str, str], title: str,
                 x: alt.X, y: alt.Y, tooltip: list) -> alt.Chart:
    """Lines per group and period with one legend: the field `key` ('<group> · <period>')
    carries both the color (by group) and the line style (by period)."""
    d = data.assign(key=data[group].astype(str) + " · " + data["period"])
    keys = [f"{g} · {p}" for g in colors for p in PERIOD_DOMAIN
            if f"{g} · {p}" in set(d["key"])]
    color_range = [colors[k.split(" · ")[0]] for k in keys]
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


# ---------------------------------------------------------------- hourly views (2025)


def fan_chart(bands: pd.DataFrame, lines: pd.DataFrame,
              selected: pd.Timestamp | None, height: int = 360) -> alt.LayerChart:
    """Forecast bands, realized generation and bids over time, with one legend: bands and
    lines share the field `series` and one color scale."""
    band_names = list(dict.fromkeys(bands["band"]))
    line_names = list(dict.fromkeys(lines["series"]))
    domain = band_names + line_names
    scale = alt.Scale(domain=domain, range=BAND_COLORS[: len(band_names)]
                      + [series_color(n) for n in line_names])
    color = alt.Color("series:N", title="Series", sort=domain, scale=scale,
                      legend=alt.Legend(symbolType="square", symbolSize=150,
                                        labelLimit=LABEL_LIMIT))
    b = bands.rename(columns={"band": "series"})
    layers: list = [  # widest band first, so narrower bands are drawn on top
        alt.Chart(b[b["series"] == name]).mark_area(opacity=1).encode(
            x=alt.X("time:T", title=TIME_TITLE),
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
                      .mark_rule(color="#cb181d", strokeWidth=1.5, strokeDash=[3, 2])
                      .encode(x="time:T"))
    return alt.layer(*layers).properties(height=height)


def hour_chart(curves: pd.DataFrame, paths: pd.DataFrame,
               x_range: tuple[float, float]) -> alt.LayerChart:
    """Forecast distribution of one hour: generation (x) against quantile level (y); a path at
    the bid level runs to the curve and down to the bid (green: tau-hat bid, grey: median);
    realized generation as a black vertical line. One legend."""
    names = list(dict.fromkeys(curves["series"])) + list(dict.fromkeys(paths["series"]))
    color = alt.Color("series:N", title="Series", sort=names,
                      scale=alt.Scale(domain=names, range=[series_color(n) for n in names]),
                      legend=alt.Legend(**STROKE_LEGEND))
    x = alt.X("mwh:Q", title="Generation (MWh)",
              scale=alt.Scale(domain=list(x_range), nice=False))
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
    return alt.layer(curve, guide).properties(height=380)


# ---------------------------------------------------------------- reliability


def reliability_chart(rel: pd.DataFrame) -> alt.LayerChart:
    """Observed share below each quantile minus its nominal level."""
    tip = ["period:N", "variant:N", alt.Tooltip("level:Q", format=".2f"),
           alt.Tooltip("observed_share_below:Q", format=".1%"),
           alt.Tooltip("deviation:Q", format="+.1%")]
    lines = _keyed_lines(
        rel, "variant", {v: VARIANT_COLORS[v] for v in ("uncalibrated", "calibrated")},
        "Quantiles and period",
        alt.X("level:Q", title="Nominal quantile level", scale=alt.Scale(domain=[0, 1])),
        alt.Y("deviation:Q", title="Observed share below − nominal level",
              axis=alt.Axis(format="%")), tip)
    return alt.layer(_rule(0, "y"), lines).properties(height=340)


def coverage_chart(cov: pd.DataFrame, level: int) -> alt.LayerChart:
    """Monthly coverage of the central `level` percent interval with the nominal line."""
    col = f"coverage_{level}"
    tip = ["period:N", "variant:N", alt.Tooltip("month_start:T", format="%Y-%m"),
           alt.Tooltip("hours:Q", format=","), alt.Tooltip(f"{col}:Q", format=".1%")]
    lines = _keyed_lines(
        cov, "variant", {v: VARIANT_COLORS[v] for v in ("uncalibrated", "calibrated")},
        "Quantiles and period",
        alt.X("month_start:T", title="Month", axis=alt.Axis(format="%Y-%m")),
        alt.Y(f"{col}:Q", title=f"Coverage of the {level}% interval", axis=alt.Axis(format="%")),
        tip)
    return alt.layer(_rule(level / 100, "y", dash=[2, 2]), lines).properties(height=300)


# ---------------------------------------------------------------- forecast quality

BASELINE_COLOR = "#969696"
VARIANT_GROUP_COLORS = {"baseline": BASELINE_COLOR, **VARIANT_COLORS}


def pinball_chart(quality: pd.DataFrame) -> alt.Chart:
    """Pinball loss per method (plain name in `name`, rows in the order of the frame), colored
    by variant as in the reliability charts (baselines grey, uncalibrated orange, calibrated
    blue), 2025 pale and 2026 solid; one legend (period). Columns: name, method, variant,
    period, pinball_mwh (used by the static site, D-56)."""
    names = list(dict.fromkeys(quality["name"]))
    variant = quality.drop_duplicates("name").set_index("name")["variant"]
    colors = [VARIANT_GROUP_COLORS[variant[n]] for n in names]
    return alt.Chart(quality).mark_bar(strokeWidth=1.2).encode(
        y=alt.Y("name:N", sort=names, title=None, axis=alt.Axis(labelLimit=320)),
        yOffset=alt.YOffset("period:N", sort=PERIOD_DOMAIN),
        x=alt.X("pinball_mwh:Q", title="Pinball loss, mean over hours and quantiles (MWh)",
                axis=alt.Axis(format=",.0f")),
        color=alt.Color("name:N", sort=names, legend=None,
                        scale=alt.Scale(domain=names, range=colors)),
        stroke=alt.Stroke("name:N", sort=names, legend=None,
                          scale=alt.Scale(domain=names, range=colors)),
        fillOpacity=PERIOD_FILL,
        tooltip=["name:N", alt.Tooltip("method:N", title="technical name"), "period:N",
                 alt.Tooltip("pinball_mwh:Q", format=",.1f")],
    ).properties(height=36 * len(names))


# ---------------------------------------------------------------- cost


def _arm_frame(totals: pd.DataFrame) -> pd.DataFrame:
    return totals.assign(bid=totals["arm"].map(ARM_NAMES))


def totals_chart(totals: pd.DataFrame) -> alt.Chart:
    """Total cost per arm (plain names), 2025 pale and 2026 solid; one legend (period)."""
    d = _arm_frame(totals)
    arms = [a for a in ARM_ORDER if a in set(d["arm"])]
    names = [ARM_NAMES[a] for a in arms]
    return alt.Chart(d).mark_bar(strokeWidth=1.2).encode(
        y=alt.Y("bid:N", sort=names, title=None, axis=alt.Axis(labelLimit=320)),
        yOffset=alt.YOffset("period:N", sort=PERIOD_DOMAIN),
        # five ticks: with the default count the last two labels touch at narrow widths
        x=alt.X("total_cost_million_tl:Q", title="Total imbalance cost (million TL)",
                axis=alt.Axis(format=",.0f", tickCount=5)),
        color=alt.Color("bid:N", sort=names, legend=None,
                        scale=alt.Scale(domain=names, range=[ARM_COLORS[a] for a in arms])),
        stroke=alt.Stroke("bid:N", sort=names, legend=None,
                          scale=alt.Scale(domain=names, range=[ARM_COLORS[a] for a in arms])),
        fillOpacity=PERIOD_FILL,
        tooltip=["bid:N", alt.Tooltip("arm:N", title="technical name"), "period:N",
                 alt.Tooltip("hours:Q", format=","),
                 alt.Tooltip("total_cost_million_tl:Q", format=",.1f"),
                 alt.Tooltip("reduction_vs_median_uncal:Q", format=".2%")],
    ).properties(height=60 * len(arms))


def reduction_chart(totals: pd.DataFrame) -> alt.LayerChart:
    d = _arm_frame(totals[totals["arm"] != "median_uncal"])
    arms = [a for a in ARM_ORDER if a in set(d["arm"])]
    names = [ARM_NAMES[a] for a in arms]
    bars = alt.Chart(d).mark_bar(strokeWidth=1.2).encode(
        y=alt.Y("bid:N", sort=names, title=None, axis=alt.Axis(labelLimit=320)),
        yOffset=alt.YOffset("period:N", sort=PERIOD_DOMAIN),
        x=alt.X("reduction_vs_median_uncal:Q", title="Reduction vs point-forecast bid",
                axis=alt.Axis(format="%")),
        color=alt.Color("bid:N", sort=names, legend=None,
                        scale=alt.Scale(domain=names, range=[ARM_COLORS[a] for a in arms])),
        stroke=alt.Stroke("bid:N", sort=names, legend=None,
                          scale=alt.Scale(domain=names, range=[ARM_COLORS[a] for a in arms])),
        fillOpacity=PERIOD_FILL,
        tooltip=["bid:N", alt.Tooltip("arm:N", title="technical name"), "period:N",
                 alt.Tooltip("reduction_vs_median_uncal:Q", format=".2%")])
    return alt.layer(_rule(0, "x"), bars).properties(height=60 * len(arms))


def interval_chart(frame: pd.DataFrame, x_title: str) -> alt.LayerChart:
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
    seven = base.mark_rule(strokeWidth=1.5, color=INTERVAL_COLOR).encode(
        x=alt.X("reduction_ci_low_7d:Q", title=x_title, axis=alt.Axis(format="%")),
        x2="reduction_ci_high_7d:Q")
    one = base.mark_rule(strokeWidth=6, color=INTERVAL_COLOR).encode(
        x="reduction_ci_low_1d:Q", x2="reduction_ci_high_1d:Q")
    point = base.mark_point(filled=True, size=70, color=INTERVAL_COLOR,
                            stroke="#ffffff", strokeWidth=1).encode(x="reduction:Q")
    return (alt.layer(_rule(0, "x", color="#cb181d"), seven, one, point)
            .properties(height=max(160, 40 * len(rows))))


def tau_hour_chart(tau: pd.DataFrame) -> alt.LayerChart:
    tip = ["period:N", "tau:N", "hour:O", alt.Tooltip("value:Q", format=".3f")]
    lines = _keyed_lines(
        tau, "tau", TAU_COLORS, "τ and period",
        alt.X("hour:O", title="Delivery hour (Europe/Istanbul)"),
        alt.Y("value:Q", title="τ", scale=alt.Scale(domain=[0, 1])), tip)
    return alt.layer(_rule(0.5, "y", color="#bdbdbd", dash=[2, 2]), lines).properties(height=320)


def whatif_chart(curve: pd.DataFrame, rule_total: float, fixed_tau: float,
                 fixed_total: float) -> alt.LayerChart:
    """Yearly cost of a fixed tau over the grid (grey), the tau-hat rule (green line) and the
    chosen fixed tau (orange point). No legend; the page names the marks."""
    c = curve.assign(total_cost_million_tl=curve["total_cost_tl"] / 1e6)
    line = alt.Chart(c).mark_line(point=True, color="#636363").encode(
        x=alt.X("tau:Q", title="Fixed quantile level τ (same in every hour)",
                scale=alt.Scale(domain=[0, 1])),
        y=alt.Y("total_cost_million_tl:Q", title="Total imbalance cost 2025 (million TL)",
                scale=alt.Scale(zero=False), axis=alt.Axis(format=",.0f")),
        tooltip=[alt.Tooltip("tau:Q", format=".2f"),
                 alt.Tooltip("total_cost_million_tl:Q", format=",.1f")])
    rule = (alt.Chart(pd.DataFrame({"v": [rule_total / 1e6]}))
            .mark_rule(color=ARM_COLORS["tau_cal"], strokeWidth=2)
            .encode(y="v:Q", tooltip=[alt.Tooltip("v:Q", title="τ̂ rule (million TL)",
                                                  format=",.1f")]))
    point = (alt.Chart(pd.DataFrame({"tau": [fixed_tau], "v": [fixed_total / 1e6]}))
             .mark_point(filled=True, size=120, color="#d94801")
             .encode(x="tau:Q", y="v:Q",
                     tooltip=[alt.Tooltip("tau:Q", format=".2f"),
                              alt.Tooltip("v:Q", title="fixed τ (million TL)",
                                          format=",.1f")]))
    return alt.layer(line, rule, point).properties(height=320)
