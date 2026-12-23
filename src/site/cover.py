"""The opening of the site (docs/SITE_DESIGN.md, D-61): what a reader sees before the chapters.

- The cover: the question, the title of the project, who made it, five days of wind as a picture
  (forecast range, our bid, what was produced) and the results of the 2026 test in sentences.
- How it works: the method in four steps, each with a small drawing that holds no data.

The five days are the default range of the hourly view of the dashboard (dd.DEFAULT_RANGE, D-54),
not days chosen for this picture; they hold the hour of the worked example (chapter 2). Every
value is a cell of the hourly files of 2025. The sentences are text of src/site/content.md with
placeholders. The page script (build_site.DAYS_JS) reads the numbers of the hour under the
pointer from the table of the figure and its place from the line of the realized generation.
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from statistics import NormalDist

import altair as alt
import numpy as np
import pandas as pd

from src.app import dashboard_charts as ch
from src.app import dashboard_data as dd
from src.site import chart_theme as theme

ROOT = dd.ROOT
WIDTH = 760  # chart SVG in eight of the twelve columns of a 1280 px window
HEIGHT = 320  # of the plot, in both sizes
DAYS = 5
# column of the table -> (file, column of the hourly file)
COLUMNS = {
    "q10_mwh": ("fan", "cal_0.1"), "q25_mwh": ("fan", "cal_0.25"),
    "q75_mwh": ("fan", "cal_0.75"), "q90_mwh": ("fan", "cal_0.9"),
    "our_bid_mwh": ("decision", "bid_tau_cal"), "generation_mwh": ("decision", "y_mwh"),
}
RANGE_80, RANGE_50 = theme.BAND, "#9ecae1"  # the two outer blues of the forecast bands
BID, GENERATION = ch.LIGHT.tau_hat, ch.LIGHT.realized
KEY = (("80% range", "area", RANGE_80), ("50% range", "area", RANGE_50),
       ("Our bid", "line", BID), ("Generation", "line", GENERATION))


def days_table(root: Path = ROOT) -> pd.DataFrame:
    """The hours of the five days: the 80% and 50% ranges of the calibrated wind forecast, our
    bid and the realized generation, as saved."""
    frames = dict(zip(("fan", "decision"), dd.read_case("wind", root), strict=True))
    days = {name: dd.select_days(f, *dd.DEFAULT_RANGE) for name, f in frames.items()}
    index = days["fan"].index
    hours = pd.date_range(index[0], index[-1], freq="h")
    if len(index) != 24 * DAYS or not index.equals(hours):
        raise ValueError(f"the {DAYS} days of the cover do not have all their hours")
    table = pd.DataFrame({name: days[f][c].to_numpy() for name, (f, c) in COLUMNS.items()})
    table.insert(0, "time", dd.wall_time(index))
    return table


def days_chart(table: pd.DataFrame) -> alt.LayerChart:
    """The two ranges, our bid and the realized generation over time; a day starts at each
    vertical line."""
    x = alt.X("time:T", title=None, axis=alt.Axis(
        tickCount=alt.TimeIntervalStep(interval="day", step=1), tickSize=16, labelAlign="left",
        labelOffset=4, labelPadding=-10, labelBound=False, labelOverlap=False,
        labelExpr=("timeFormat(datum.value, width < 400 ? '%-d %b' : '%-d %B')")))
    top = float(np.ceil(table.drop(columns="time").to_numpy().max() / 1000) * 1000)

    def y(column: str) -> alt.Y:
        return alt.Y(f"{column}:Q", title="MWh",
                     scale=alt.Scale(domain=[0, top], nice=False),
                     axis=alt.Axis(titleAngle=0, titleAlign="right", titleAnchor="end",
                                   titleX=-6, titleY=-8, format=",.0f",
                                   values=list(range(0, int(top) + 1, 2000))))

    base = alt.Chart(table).encode(x=x)
    return alt.layer(
        base.mark_area(color=RANGE_80).encode(y=y("q10_mwh"), y2="q90_mwh"),
        base.mark_area(color=RANGE_50).encode(y=y("q25_mwh"), y2="q75_mwh"),
        base.mark_line(color=BID, strokeWidth=1.75).encode(y=y("our_bid_mwh")),
        base.mark_line(color=GENERATION, strokeWidth=2.25).encode(y=y("generation_mwh")),
    ).properties(height=HEIGHT)


READER = (f'<g class="reader"><path d="M0,0V{HEIGHT}"/><circle r="4.5"/></g>')


def with_reader(svg: str) -> str:
    """The line of the realized generation gets a class (it is drawn once when the page opens,
    and the page script finds the place of each hour on it) and, after it, a hairline with a
    dot that the script moves to the hour being read."""
    svg, n = re.subn(rf'<path ([^>]*?stroke="{GENERATION}"[^>]*?stroke-width="2\.25"[^>]*)/>',
                     rf'<path class="came" pathLength="1" \1/>{READER}', svg)
    if n != 1:
        raise ValueError(f"{n} lines of the realized generation in the chart of the cover")
    return re.sub(r' aria-label="[^"]*"', "", svg)  # the numbers are read from the table


def key_html(key: tuple[tuple[str, str, str], ...] = KEY) -> str:
    """(text, 'area' or 'line', colour) as a line of samples above a chart."""
    items = []
    for text, kind, color in key:
        shape = (f'<rect width="20" height="12" y="1" fill="{color}"/>' if kind == "area" else
                 f'<line x1="0" x2="20" y1="7" y2="7" stroke="{color}" stroke-width="2.5"/>')
        items.append(f'<li><svg class="swatch" width="20" height="14" aria-hidden="true">'
                     f"{shape}</svg><span>{html.escape(text)}</span></li>")
    return f'<ul class="cover-key">{"".join(items)}</ul>'


def figure_html(charts: str, note: str) -> str:
    """The chart panel of the cover: the key above the chart, one line with the numbers of the
    hour being read (written by the page script) and the note."""
    return (f'{key_html()}<div id="days-plot">{charts}</div>'
            f'<p class="hour-read" id="hour-read"></p><p class="note">{note}</p>')


READING = re.compile(r"\b(supported|contradicted|no clear difference)\b")


def cover_html(h1: str, subtitle: str, byline: str, course: str, figure: str, heading: str,
               findings: str, how_to_read: str) -> str:
    """The first screen; every argument is HTML (`findings`: a list, in which the readings of
    the test plan are set in italic)."""
    findings = READING.sub(r"<i>\1</i>", findings)
    return (f'<section class="cover" aria-labelledby="title"><div class="wrap cover-grid">'
            f'<h1 id="title" tabindex="-1">{h1}</h1>'
            f'<p class="subtitle">{subtitle}</p>'
            f'<p class="byline"><span>{byline}</span> {course}</p>'
            f'<div class="cover-fig">{figure}</div>'
            f'<div class="findings"><h2>{heading}</h2>{findings}'
            f'<p class="how-read">{how_to_read}</p></div></div></section>')


W, H = 280, 132  # the drawings of the four steps, in units of their view box
BLUE, UNCAL = theme.FORECAST, "#fdbe85"  # calibrated; a tint of the orange of 'uncalibrated'
GREY = "#bdbdbd"


def _points(xs: np.ndarray, ys: np.ndarray) -> str:
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys, strict=True))


def _text(x: float, y: float, text: str, anchor: str = "middle", cls: str = "") -> str:
    c = f' class="{cls}"' if cls else ""
    return f'<text x="{x:g}" y="{y:g}" text-anchor="{anchor}"{c}>{html.escape(text)}</text>'


def _axis(x0: float, x1: float, y: float) -> str:
    return f'<line x1="{x0:g}" x2="{x1:g}" y1="{y:g}" y2="{y:g}" stroke="{theme.GRAPHITE}"/>'


def _drawing(label: str, *parts: str) -> str:
    return (f'<svg class="step-drawing" viewBox="0 0 {W} {H}" role="img" '
            f'aria-label="Schematic, no data: {html.escape(label)}">{"".join(parts)}</svg>')


def draw_forecast() -> str:
    """What is known today as a line, tomorrow as a range that opens."""
    now, base = 96, 108
    past = np.linspace(0, now, 33)
    y_past = 62 - 16 * np.sin(past / 17) - 7 * np.sin(past / 7)
    ahead = np.linspace(now, W, 41)
    t = (ahead - now) / (W - now)
    middle = y_past[-1] + (54 - y_past[-1]) * t - 13 * np.sin(t * 5.2)

    def band(width: float, color: str) -> str:
        half = width * np.sqrt(t)
        edge = _points(np.concatenate([ahead, ahead[::-1]]),
                       np.concatenate([middle - half, (middle + half)[::-1]]))
        return f'<polygon points="{edge}" fill="{color}"/>'

    return _drawing(
        "a line that ends today and a forecast range that opens over tomorrow",
        band(40, RANGE_80), band(20, RANGE_50),
        f'<polyline points="{_points(ahead, middle)}" fill="none" stroke="{BLUE}" '
        'stroke-width="2"/>',
        f'<polyline points="{_points(past, y_past)}" fill="none" stroke="{GENERATION}" '
        'stroke-width="2.25"/>',
        f'<circle cx="{now}" cy="{y_past[-1]:.1f}" r="3.5" fill="{GENERATION}"/>',
        _axis(0, W, base),
        f'<line x1="{now}" x2="{now}" y1="12" y2="{base}" stroke="{theme.GRAPHITE}" '
        'stroke-dasharray="2 3"/>',
        _text(now / 2, base + 17, "today"), _text((now + W) / 2, base + 17, "tomorrow"))


# ten outcomes as distances from the middle of their range (units of the drawing)
OUTCOMES = (6, -19, 11, 34, -8, -24, 3, 21, -37, 14)
HALF_BEFORE, HALF_AFTER = 15, 27


def inside(half: float) -> int:
    return sum(abs(o) <= half for o in OUTCOMES)


def draw_calibration() -> str:
    """The same ten outcomes against ranges that are too narrow and against wider ones."""
    middle, base = 54, 108

    def group(x0: float, half: float, color: str, text: str) -> str:
        out = []
        for i, o in enumerate(OUTCOMES):
            x = x0 + 6 + 12 * i
            out.append(f'<rect x="{x - 4}" y="{middle - half}" width="8" height="{2 * half}" '
                       f'fill="{color}"/>')
            hit = abs(o) <= half
            out.append(f'<circle cx="{x}" cy="{middle + o}" r="3" '
                       f'fill="{GENERATION if hit else theme.PAPER}" stroke="{GENERATION}" '
                       'stroke-width="1.25"/>')
        return "".join(out) + _text(x0 + 60, base + 17, text)

    n0, n1 = inside(HALF_BEFORE), inside(HALF_AFTER)
    return _drawing(
        f"the same ten outcomes, {n0} inside the ranges before calibration and {n1} after",
        group(4, HALF_BEFORE, UNCAL, f"before: {n0} of 10 inside"),
        group(156, HALF_AFTER, RANGE_50, f"after: {n1} of 10 inside"),
        _axis(4, 124, base), _axis(156, 276, base))


SHARE = 0.35  # share of the outcomes below the bid in the drawing of the rule


def draw_bid() -> str:
    """The distribution of one hour, cut by the bid in the proportion of the two costs."""
    base, left, right, sigma = 82, 20, 260, 40
    middle = (left + right) / 2
    bid = middle + sigma * NormalDist().inv_cdf(SHARE)
    xs = np.linspace(left, right, 81)

    def density(x: np.ndarray) -> np.ndarray:
        return base - 66 * np.exp(-((x - middle) / sigma) ** 2 / 2)

    def area(x: np.ndarray, color: str) -> str:
        edge = _points(np.concatenate([x, x[::-1]]),
                       np.concatenate([density(x), np.full(len(x), float(base))]))
        return f'<polygon points="{edge}" fill="{color}"/>'

    cut, y_bar = left + SHARE * (right - left), base + 12
    return _drawing(
        "the forecast of one hour, cut by the bid below its middle in the proportion of the "
        "cost of too much and the cost of too little",
        area(np.append(xs[xs < bid], bid), RANGE_50),
        area(np.insert(xs[xs > bid], 0, bid), RANGE_80),
        f'<polyline points="{_points(xs, density(xs))}" fill="none" stroke="{BLUE}" '
        'stroke-width="2"/>',
        f'<line x1="{middle:g}" x2="{middle:g}" y1="{base - 66}" y2="{base}" '
        f'stroke="{theme.GRAPHITE}" stroke-dasharray="3 3"/>',
        _axis(left, right, base),
        f'<line x1="{bid:.1f}" x2="{bid:.1f}" y1="6" y2="{base}" stroke="{BID}" '
        'stroke-width="2.5"/>',
        _text(bid - 6, 14, "bid", "end"), _text(middle + 6, 14, "middle", "start", "soft"),
        f'<rect x="{left}" y="{y_bar}" width="{cut - left - 2:.1f}" height="6" fill="{GREY}"/>',
        f'<rect x="{cut + 2:.1f}" y="{y_bar}" width="{right - cut - 2:.1f}" height="6" '
        f'fill="{GREY}"/>',
        f'<line x1="{cut:.1f}" x2="{cut:.1f}" y1="{y_bar - 4}" y2="{y_bar + 10}" '
        f'stroke="{BID}" stroke-width="2.5"/>',
        _text(left, base + 37, "cost of too much", "start"),
        _text(right, base + 37, "cost of too little", "end"))


def draw_test() -> str:
    """The order of the work: learn, choose on 2025, write the plan, test on 2026 once."""
    y, h = 46, 26
    return _drawing(
        "the models learn on the earlier years, settings are chosen on 2025, the plan is "
        "written, then one test on 2026",
        f'<rect x="4" y="{y}" width="92" height="{h}" fill="{theme.GRID}"/>',
        f'<rect x="99" y="{y}" width="74" height="{h}" fill="{GREY}"/>',
        f'<rect x="202" y="{y}" width="74" height="{h}" fill="{GENERATION}"/>',
        f'<line x1="187.5" x2="187.5" y1="{y - 12}" y2="{y + h + 12}" stroke="{GENERATION}" '
        'stroke-width="2"/>',
        _text(50, y + 17, "earlier years"), _text(136, y + 17, "2025"),
        _text(239, y + 17, "2026", cls="on-ink"),
        _text(50, y + h + 19, "learn"), _text(136, y + h + 19, "choose"),
        _text(239, y + h + 19, "test once"),
        _text(187.5, y - 18, "plan written"))


DRAWINGS = {"forecast": draw_forecast, "calibrate": draw_calibration, "bid": draw_bid,
            "test": draw_test}


def steps_html(steps: list[tuple[str, str, str, str]]) -> str:
    """(drawing, title, text, id of the chapter it leads to); title and text are HTML."""
    if [name for name, *_ in steps] != list(DRAWINGS):
        raise ValueError(f"content.md: the steps must be {list(DRAWINGS)}")
    items = "".join(
        f'<li>{DRAWINGS[name]()}<h3><a href="#/story/{chapter}">{title}</a></h3>'
        f"<p>{text}</p></li>" for name, title, text, chapter in steps)
    return (f'<ol class="steps">{items}</ol>'
            '<p class="drawn-note">The four drawings are schematic and hold no data.</p>')
