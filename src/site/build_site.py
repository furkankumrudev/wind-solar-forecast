"""Static project site (D-56, D-57): one self-contained HTML file for the CD, opened by double
click, without internet.

    python -m src.site.build_site            # writes reports/site/index.html

The site has six pages in one file (D-57): Home, The problem, Forecasts, Results, Data and About,
shown one at a time by a small inline script from the address hash (#/home, #/problem,
#/forecasts, #/results, #/data, #/about; #/results/<id> opens a page at a block or section).
Without the script every page is shown, one under the other.

The text is src/site/content.md: '=== route | Label' starts a page; every {group.name}
placeholder in it is read from a saved CSV under reports/ by src/site/placeholders.py. The
charts are the Altair charts of src/app/dashboard_charts.py (same colors as the dashboard) on the
tables of src/app/dashboard_data.py and src/app/dashboard_story.py, rendered to SVG with
vl-convert and embedded as data URIs. Each chart has a short title (the 'Title: ' line under its
marker in content.md), the tabs Chart | Table | Sources | Download CSV (the CSV is embedded as a
data URI) and a one-sentence takeaway built from the saved files. A chart with a
'Solar title: ' line also has its solar version, and a Wind | Solar switch shows one of the two;
a '[TAKEAWAY SOLAR] ' block after its takeaway is the takeaway of the solar version, shown with
it (without one, the takeaway is shared and names both cases).

τ̂ (τ with a combining circumflex, U+0302) is drawn so that the hat cannot drift onto the next
character: as MathML in the page text, as a circumflex centred over τ in the chart labels, and
as 'τ-hat' in attribute values (alt texts), which cannot hold markup.

Nothing is fitted or forecast and nothing of 2026 is computed: only files under reports/ are read
(and the git HEAD for the code version). The output depends only on these files and the code, so
two builds give the same bytes. No script, stylesheet, font or image is loaded from outside the
file; the only script is inline.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import altair as alt
import numpy as np
import pandas as pd
import vl_convert as vlc

from src.app import dashboard_charts as ch
from src.app import dashboard_data as dd
from src.app import dashboard_story as story
from src.site import placeholders as ph

ROOT = dd.ROOT
CONTENT = Path(__file__).with_name("content.md")
OUT = Path("reports/site/index.html")
VL_VERSION = ".".join(alt.SCHEMA_VERSION.lstrip("v").split(".")[:2])  # e.g. '6.4'
PLACEHOLDER = re.compile(r"\{([a-z0-9_]+\.[a-z0-9_]+)\}")
CHART_WIDTH = 560  # width of the plot area; with axes and labels the SVG stays near 700 px
COMPARISONS_WIDTH = 495  # plot area of the five key results; with its row labels about 715 px
TEXT_WIDTH = 720  # width of the text column (CSS .content); no chart is wider
P25, P26 = dd.PERIODS[2025], dd.PERIODS[2026]
CASE_LABELS = {"wind": "Wind", "solar": "Solar", "both": "Wind and solar"}

# ---------------------------------------------------------------- chart blocks


@dataclass(frozen=True)
class Block:
    key: str  # name of the CSV and base of the ids in the page
    chart: alt.TopLevelMixin
    table: pd.DataFrame  # shown in the Table tab and downloaded as CSV
    formats: dict[str, Callable[[object], str]]
    sources: list[str]  # files under reports/ and the functions used
    note: str  # how to read the chart (labels only, no result numbers)
    alt_text: str  # also the one-line description on the Data page
    files: tuple[Path, ...]  # the files under reports/ the chart and table are read from
    case: str  # 'wind', 'solar' or 'both'
    width: int = CHART_WIDTH


def _f(fmt: str) -> Callable[[object], str]:
    def fn(x: object) -> str:
        if x is None or (isinstance(x, float) and math.isnan(x)):
            return ""
        return format(x, fmt).replace("-", "−")
    return fn


def _pct(digits: int) -> Callable[[object], str]:
    def fn(x: object) -> str:
        if x is None or (isinstance(x, float) and math.isnan(x)):
            return ""
        return story.pct(float(x), digits)
    return fn


MWH, TL0, TL2, TAU, LEVEL = _f(",.1f"), _f(",.0f"), _f(",.2f"), _f(".3f"), _f(".2f")
INT = _f(",d")
PCT1, PCT2 = _pct(1), _pct(2)

LINEAR, LGBM = "Linear QR", "LightGBM"
TRACKS = {"A": "A", "B": "B"}  # A: no weather inputs; B: weather forecasts (named in the note)
METHOD_NAMES = {
    "last_value": "Persistence: last value (D−1 09:00)",
    "same_hour_d2": "Persistence: same hour, D−2",
    "same_hour_d7": "Seasonal naive: same hour, D−7",
    "climatology": "Climatology",
    **{f"{fam}_{t}_{v}": f"{name}, {TRACKS[t]}, {dd.VARIANTS[v]}"
       for fam, name in (("linear", LINEAR), ("lightgbm", LGBM)) for t in ("A", "B")
       for v in ("uncal", "cal")},
}
HOURLY_FILES = {"fan": dd.hourly_path("fan", "wind"), "decision": dd.hourly_path("decision",
                                                                                  "wind")}


def worked_hour_block(root: Path) -> Block:
    fan, dec = dd.read_case("wind", root)
    worked = dd.read_worked_example(root)
    step = story.hour_step(fan, dec, dd.WORKED_HOUR, "wind", worked)
    curves, paths, x_range = story.hour_curves(fan, step)
    bids = pd.DataFrame({
        "series": [dd.ARM_NAMES["median_uncal"], dd.ARM_NAMES[step.tau_arm], dd.REALIZED],
        "level": [0.5, step.tau_hat, np.nan],
        "mwh": [step.bid_point, step.bid_rule, step.y],
        "cost_tl": [step.cost_point, step.cost_rule, np.nan]})
    table = pd.concat([bids, curves.assign(cost_tl=np.nan)], ignore_index=True)
    table.insert(0, "hour", dd.hour_text(dd.WORKED_HOUR))
    return Block(
        key="worked_hour", chart=ch.hour_chart(curves, paths, x_range), table=table,
        formats={"level": TAU, "mwh": MWH, "cost_tl": TL2},
        sources=[(f"{HOURLY_FILES['fan'].as_posix()}: the 19 calibrated and uncalibrated "
                  "quantiles of the hour"),
                 (f"{HOURLY_FILES['decision'].as_posix()}: realized generation, τ̂, bids and "
                  "imbalance cost of the hour"),
                 f"{dd.WORKED_EXAMPLE.as_posix()}: the worked example ({dd.WORKED_LABEL})",
                 ("Chart: src/app/dashboard_charts.hour_chart on "
                  "src/app/dashboard_story.hour_curves (the bids are read off the curve by "
                  "linear interpolation, as in the decision simulation)")],
        note=(f"{P25}, wind, LightGBM B; {dd.WORKED_LABEL}. Blue curves: the 19 forecast "
              "quantiles of the hour (dark: calibrated, light: uncalibrated). Grey path: the "
              "point-forecast bid at the median of the uncalibrated forecast; green path: our "
              "rule at τ̂ on the calibrated forecast. Black line: realized generation."),
        alt_text="Forecast distribution of one hour with the point-forecast bid, the τ̂ bid "
                 "and the realized generation",
        files=(HOURLY_FILES["fan"], HOURLY_FILES["decision"], dd.WORKED_EXAMPLE), case="wind")


def pinball_block(root: Path, case: str = "wind") -> Block:
    q = dd.read_report(dd.FORECAST_QUALITY, root)
    sel = q[q["case"] == case]
    unknown = set(sel["method"]) - set(METHOD_NAMES)
    if unknown:
        raise ValueError(f"methods without a plain name: {sorted(unknown)}")
    long = dd.with_model(dd.by_period(sel, ["case", "method"]))
    order = {m: i for i, m in enumerate(METHOD_NAMES)}
    long = long.assign(o=long["method"].map(order), p=long["period"].map({P25: 0, P26: 1}))
    long = long.sort_values(["o", "p"]).drop(columns=["o", "p"]).reset_index(drop=True)
    long.insert(0, "name", long["method"].map(METHOD_NAMES))
    table = long[["name", "method", "period", "hours", "pinball_mwh"]]
    return Block(
        key=f"pinball_{case}", chart=ch.pinball_chart(long), table=table,
        formats={"hours": INT, "pinball_mwh": MWH}, width=470,
        sources=[f"{dd.FORECAST_QUALITY.as_posix()}: column pinball_mwh of each {case} method",
                 "Chart: src/app/dashboard_charts.pinball_chart"],
        note=(f"{case.capitalize()}. Lower is better. QR: quantile regression; A: no weather "
              "inputs; B: with weather forecasts. Grey: baselines; orange: models, "
              f"uncalibrated; blue: models, calibrated. Pale bars: {P25}; solid bars: {P26}."),
        alt_text=f"Pinball loss of every {case} forecasting method in 2025 and 2026",
        files=(dd.FORECAST_QUALITY,), case=case)


def reliability_block(root: Path, case: str) -> Block:
    rel = dd.read_report(dd.RELIABILITY, root)
    data = dd.reliability_long(rel, case, "lightgbm_B")
    table = data[["case", "variant", "period", "level", "observed_share_below", "deviation"]]
    return Block(
        key=f"reliability_{case}", chart=ch.reliability_chart(data), table=table,
        formats={"level": LEVEL, "observed_share_below": PCT1, "deviation": PCT1},
        sources=[(f"{dd.RELIABILITY.as_posix()}: observed share below each quantile, "
                  f"{case}, LightGBM B"),
                 ("Chart: src/app/dashboard_charts.reliability_chart on "
                  "src/app/dashboard_data.reliability_long")],
        note=(f"{case.capitalize()}, LightGBM B. For each quantile level: the share of hours "
              "that fell below it minus the level itself; zero means the probabilities were "
              "right, below zero means too many outcomes above the quantile. Orange: "
              f"uncalibrated; blue: calibrated. Dashed: {P25}; solid: {P26}."),
        alt_text=f"Reliability of the {case} quantiles of LightGBM B, uncalibrated and "
                 "calibrated, 2025 and 2026",
        files=(dd.RELIABILITY,), case=case)


def comparisons_block(root: Path) -> Block:
    comp = dd.read_report(dd.COMPARISONS, root)
    main = story.main_comparisons(comp)
    table = main[["row", "period", "reduction", "reduction_ci_low_1d", "reduction_ci_high_1d",
                  "reduction_ci_low_7d", "reduction_ci_high_7d", "category_1d", "category_7d",
                  "fragile", "technical"]]
    pct_cols = [c for c in table.columns if c.startswith("reduction")]
    return Block(
        key="comparisons",
        chart=ch.interval_chart(main, "Cost reduction (positive: lower cost)"), table=table,
        formats=dict.fromkeys(pct_cols, PCT2), width=COMPARISONS_WIDTH,
        sources=[(f"{dd.COMPARISONS.as_posix()}: the five main comparisons of the test plan "
                  "(LightGBM)"),
                 ("Chart: src/app/dashboard_charts.interval_chart on "
                  "src/app/dashboard_story.main_comparisons")],
        # the zero line is thin and runs under the intervals, so the note does not name its color
        note=("Dot: estimate of the cost reduction. Thick bar: 95% interval with 1-day blocks; "
              f"thin line: 7-day blocks. Solid: {P26}; pale: {P25}. Right of the vertical line "
              "at zero: the first-named bid or track cost less."),
        alt_text="Cost reduction of the five main comparisons with 95 percent intervals",
        files=(dd.COMPARISONS,), case="both")


def totals_block(root: Path, case: str = "wind") -> Block:
    totals = dd.decision_totals_long(dd.read_report(dd.DECISION_TOTALS, root))
    sel = totals[(totals["family"] == "lightgbm") & (totals["case"] == case)
                 & (totals["track"] == "B")]
    sel = sel.assign(o=sel["arm"].map({a: i for i, a in enumerate(dd.ARM_ORDER)}),
                     p=sel["period"].map({P25: 0, P26: 1}))
    sel = sel.sort_values(["o", "p"]).drop(columns=["o", "p"]).reset_index(drop=True)
    table = sel.assign(bid=sel["arm"].map(dd.ARM_NAMES))[
        ["bid", "arm", "period", "hours", "total_cost_tl", "reduction_vs_median_uncal"]]
    return Block(
        key=f"totals_{case}", chart=ch.totals_chart(sel), table=table,
        formats={"hours": INT, "total_cost_tl": TL0, "reduction_vs_median_uncal": PCT2},
        width=420,
        sources=[(f"{dd.DECISION_TOTALS.as_posix()}: total imbalance cost of each bid, "
                  f"{case}, LightGBM B"),
                 ("Chart: src/app/dashboard_charts.totals_chart on "
                  "src/app/dashboard_data.decision_totals_long")],
        note=(f"{case.capitalize()}, LightGBM B. Pale bars: {P25}; solid bars: {P26}. Grey: "
              "point-forecast bid; green: our rule; light green: τ̂ bid on uncalibrated "
              "quantiles; purple: median of the calibrated forecast; pale grey: "
              "perfect-foresight bound (not achievable)."),
        alt_text=f"Total imbalance cost of the five bids, {case}, LightGBM B, 2025 and 2026",
        files=(dd.DECISION_TOTALS,), case=case)


# block key -> builder
BLOCKS: dict[str, Callable[[Path], Block]] = {
    "worked_hour": worked_hour_block,
    "pinball_wind": lambda root: pinball_block(root, "wind"),
    "pinball_solar": lambda root: pinball_block(root, "solar"),
    "reliability_wind": lambda root: reliability_block(root, "wind"),
    "reliability_solar": lambda root: reliability_block(root, "solar"),
    "comparisons": comparisons_block,
    "totals_wind": lambda root: totals_block(root, "wind"),
    "totals_solar": lambda root: totals_block(root, "solar"),
}

# [CHART: ...] text of content.md -> key of its block
CHARTS: dict[str, str] = {
    "one-hour forecast curve with the two bids, worked example hour, wind": "worked_hour",
    "pinball loss by method, wind, 2025 validation and 2026 test": "pinball_wind",
    "reliability, LightGBM B, wind, uncalibrated vs calibrated, 2025 dashed / 2026 solid":
        "reliability_wind",
    "five key comparisons with 95% intervals, 2025 pale / 2026 solid": "comparisons",
    "total cost of the five bids, LightGBM B, wind, 2025 pale / 2026 solid": "totals_wind",
    "reliability, LightGBM B, solar, uncalibrated vs calibrated": "reliability_solar",
}
# [CHART: ...] with a 'Solar title: ' line -> key of the solar block behind the Wind | Solar switch
SOLAR_CHARTS: dict[str, str] = {
    "pinball loss by method, wind, 2025 validation and 2026 test": "pinball_solar",
    "reliability, LightGBM B, wind, uncalibrated vs calibrated, 2025 dashed / 2026 solid":
        "reliability_solar",
    "total cost of the five bids, LightGBM B, wind, 2025 pale / 2026 solid": "totals_solar",
}

# files under reports/ named on the Data page -> what they hold (no result numbers)
FILE_NOTES: dict[Path, str] = {
    dd.COMPARISONS: ("The pre-registered comparisons of the test plan: cost difference, cost "
                     "reduction, 95% intervals with 1-day and 7-day blocks and reading, for "
                     "2025 and 2026."),
    dd.DECISION_TOTALS: ("Total imbalance cost of every bid (arm) by model family, case and "
                         "track, with the reduction against the point-forecast bid, for 2025 "
                         "and 2026."),
    dd.FORECAST_QUALITY: ("Forecast quality of every method and case: MAE, RMSE, pinball loss, "
                          "coverage and width of the 80% and 90% ranges, for 2025 and 2026."),
    dd.RELIABILITY: ("Observed share of outcomes below each of the 19 quantile levels, by case "
                     "and method, for 2025 and 2026."),
    ph.RUN_INFO: "First and last day, hours and days of the validation and test periods.",
    ph.ZERO_PRICE_HOURS: ("Post-hoc: solar daytime hours with a day-ahead price of at most "
                          "1 TL/MWh, by month, for 2025 and 2026."),
    ph.TAU_RELATION: ("Post-hoc: estimated τ̂ against the realized τ* for wind, by year "
                      "(means, correlations, shares)."),
    dd.WORKED_EXAMPLE: ("The worked-example hour (wind, LightGBM B, 2025): prices, costs, τ̂, "
                        "quantiles, bids and realized generation."),
    HOURLY_FILES["fan"]: ("Hourly forecasts of 2025, wind, LightGBM B: the 19 uncalibrated and "
                          "calibrated quantiles and realized generation."),
    HOURLY_FILES["decision"]: ("Hourly decisions of 2025, wind, LightGBM B: prices, costs, τ̂, "
                               "τ*, the bid and imbalance cost of every arm."),
}

# ---------------------------------------------------------------- rendering of charts


def chart_svg(chart: alt.TopLevelMixin, width: int) -> str:
    """SVG of a dashboard chart at the page width, with the legend below the plot."""
    spec = (chart.properties(width=width)
            .configure_legend(orient="bottom", direction="vertical", columns=2,
                              columnPadding=24, labelLimit=320, titleLimit=320,
                              labelFontSize=12, titleFontSize=12)
            .configure_axis(labelFontSize=12, titleFontSize=13)
            .configure_view(stroke="#d9d9d9"))
    svg = vlc.vegalite_to_svg(spec.to_json(), vl_version=VL_VERSION)
    if re.search(r"(?:href|src)\s*=\s*[\"']https?:|@import|@font-face|url\(\s*['\"]?https?:",
                 svg):
        raise ValueError("chart SVG refers to an outside resource")
    return svg_hats(svg)


HAT = "τ̂"  # τ̂: tau with a combining circumflex
# MathML in the font of the text (CSS math.hat), so τ̂ looks like the other τ of the page; the
# accent is a spacing circumflex (U+02C6) that does not stretch: '<mo>^</mo>' is drawn as a tall
# arrow-like hat in Edge.
HAT_MATHML = ('<math class="hat"><mover accent="true"><mi mathvariant="normal">τ</mi>'
              '<mo stretchy="false">ˆ</mo></mover></math>')
HAT_PLAIN = "τ-hat"  # in attribute values, which cannot hold markup
# Chart labels: a spacing circumflex (U+02C6) after τ, moved back over the centre of τ, then the
# pen moved forward so the text after it starts where it would after τ (net advance of τ). The
# shifts (em) come from the glyph metrics of Arial, the 'sans-serif' of the charts on Windows:
# centre of τ 0.197, advance 0.395; centre of the circumflex 0.167, advance 0.333; the
# circumflex sits just above the x-height, so no vertical shift is needed.
SVG_HAT_BACK, SVG_HAT_FORWARD = -0.365, 0.032


def svg_hats(svg: str) -> str:
    """τ̂ in the text of a chart SVG as τ with a positioned circumflex; elsewhere (aria labels
    of the marks) as 'τ-hat'."""
    def text_node(m: re.Match[str]) -> str:
        first, *rest = m.group(2).split(HAT)
        out = first
        for part in rest:
            out += f'τ<tspan dx="{SVG_HAT_BACK}em">ˆ</tspan>'
            if part:
                out += f'<tspan dx="{SVG_HAT_FORWARD}em">{part}</tspan>'
        return m.group(1) + out + "</text>"
    svg = re.sub(r"(<text\b[^>]*>)([^<]*)</text>", text_node, svg)
    return svg.replace(HAT, HAT_PLAIN)


def html_hats(page: str) -> str:
    """τ̂ in the page as MathML; in attribute values as 'τ-hat'. The spaces and punctuation
    around it are kept as they are."""
    title = re.search(r"<title>(.*?)</title>", page, flags=re.DOTALL)
    if title and HAT in title.group(1):
        raise ValueError("τ̂ in <title>, which cannot hold MathML")
    page = re.sub(r'(\s[\w:-]+=")([^"]*)(")',
                  lambda m: m.group(1) + m.group(2).replace(HAT, HAT_PLAIN) + m.group(3), page)
    return page.replace(HAT, HAT_MATHML)


def svg_size(svg: str) -> tuple[int, int]:
    m = re.search(r'<svg[^>]*\swidth="(\d+(?:\.\d+)?)"[^>]*\sheight="(\d+(?:\.\d+)?)"', svg)
    if not m:
        raise ValueError("SVG without width and height")
    return round(float(m.group(1))), round(float(m.group(2)))


def data_uri(data: bytes, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def csv_bytes(table: pd.DataFrame) -> bytes:
    """CSV of a table with a byte order mark (Excel then reads τ̂ and − correctly)."""
    return ("﻿" + table.to_csv(index=False, lineterminator="\n")).encode("utf-8")


def table_html(table: pd.DataFrame, formats: dict[str, Callable[[object], str]]) -> str:
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in table.columns)
    rows = []
    for rec in table.itertuples(index=False):
        cells = []
        for col, value in zip(table.columns, rec, strict=True):
            fmt = formats.get(col)
            text = fmt(value) if fmt else ("" if pd.isna(value) else str(value))
            cls = ' class="num"' if fmt else ""
            cells.append(f"<td{cls}>{html.escape(text)}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return (f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead>'
            f"<tbody>{''.join(rows)}</tbody></table></div>")


def sources_html(block: Block, takeaway_keys: list[str], root: Path) -> str:
    items = [f"<li>{markup(s)}</li>" for s in block.sources]
    cells = []
    for key in takeaway_keys:
        p = ph.PLACEHOLDERS[key]
        where = "; ".join(f"{c.file.as_posix()} [{c.selector()}] {c.column}"
                          for c in p.cells.values()) or ".git (HEAD)"
        cells.append(f"<li><code>{{{html.escape(key)}}}</code>: {html.escape(where)}</li>")
    out = "<p>Chart and table:</p><ul>" + "".join(items) + "</ul>"
    if cells:
        out += "<p>Takeaway, cell by cell:</p><ul>" + "".join(cells) + "</ul>"
    return out + (f"<p>Every value is read from these files by "
                  f"<code>python -m src.site.build_site</code>, code version "
                  f"{html.escape(dd.git_commit(root) or 'unknown')}.</p>")


@dataclass
class Figure:
    """One chart block placed in the page. `uid` is unique in the page; a block shown twice
    (the solar reliability, on Forecasts and on Results) has one uid per place."""

    uid: str
    block: Block
    title: str  # HTML (the 'Title: ' or 'Solar title: ' line of content.md)
    route: str
    section: str
    img: str  # data URI of the SVG
    width: int
    height: int
    takeaway_id: str = ""
    takeaway_keys: list[str] = field(default_factory=list)


def block_html(fig: Figure, root: Path) -> str:
    """A chart block: title, the tabs Chart | Table | Sources | Download CSV and the panels."""
    block, uid = fig.block, fig.uid
    img = (f'<img src="{fig.img}" width="{fig.width}" height="{fig.height}" '
           f'alt="{html.escape(block.alt_text)}">')
    csv = data_uri(csv_bytes(block.table), "text/csv;charset=utf-8")
    tabs = []
    for i, (name, label) in enumerate((("chart", "Chart"), ("table", "Table"),
                                       ("sources", "Sources"))):
        checked = " checked" if i == 0 else ""
        tabs.append(f'<input type="radio" class="t-{name}" name="tabs-{uid}" '
                    f'id="tab-{uid}-{name}"{checked}><label for="tab-{uid}-{name}">{label}</label>')
    takeaway = f' data-takeaway="{fig.takeaway_id}"' if fig.takeaway_id else ""
    return (f'<figure class="block" id="fig-{uid}" data-key="{block.key}" '
            f'data-case="{block.case}"{takeaway}>'
            f"<figcaption>{fig.title}</figcaption>"
            f'<div class="tabs">{"".join(tabs)}'
            f'<a class="tab-link" href="{csv}" download="{block.key}.csv">Download CSV</a>'
            f'<div class="panel p-chart">{img}<p class="note">{html.escape(block.note)}</p></div>'
            f'<div class="panel p-table">{table_html(block.table, block.formats)}</div>'
            f'<div class="panel p-sources">'
            f"{sources_html(block, fig.takeaway_keys, root)}</div>"
            "</div></figure>")


def takeaway_html(body: str, values: dict[str, str], tid: str = "", case: str = "") -> str:
    attrs = (f' id="{tid}"' if tid else "") + (f' data-case="{case}"' if case else "")
    return (f'<div class="takeaway"{attrs}><span class="takeaway-label">Takeaway</span>'
            f"<p>{inline(body, values)}</p></div>")


def switch_html(figs: list[Figure], root: Path, takeaways: list[str] | None = None) -> str:
    """Wind and solar version of a chart, each followed by its own takeaway when `takeaways` is
    given; the buttons show one of them (all without script)."""
    buttons = "".join(
        f'<button type="button" data-case="{f.block.case}" '
        f'aria-pressed="{"true" if i == 0 else "false"}">{CASE_LABELS[f.block.case]}</button>'
        for i, f in enumerate(figs))
    return (f'<div class="switch-group" id="grp-{figs[0].uid}" data-show="{figs[0].block.case}">'
            '<div class="case-switch" role="group" aria-label="Show the wind or the solar '
            f'chart">{buttons}</div>'
            + "".join(block_html(f, root) + (takeaways[i] if takeaways else "")
                      for i, f in enumerate(figs)) + "</div>")


# ---------------------------------------------------------------- schematic (no data)

SURPLUS_COLOR, SHORTFALL_COLOR = "#fee391", "#d4b9da"


def schematic_svg() -> str:
    """A made-up generation curve around a flat bid: surplus above the bid, shortfall below.
    No data; the shape is a fixed sum of two sines."""
    w, h, left, right, top, bottom = 680, 250, 40, 650, 16, 196
    bid = top + 0.52 * (bottom - top)
    t = np.linspace(0, 1, 121)
    shape = 0.55 * np.sin(2 * np.pi * (0.9 * t + 0.05)) + 0.3 * np.sin(2 * np.pi * (2.3 * t))
    ys = bid - 70 * shape
    xs = left + t * (right - left)
    curve = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys, strict=True))
    area = f"{curve} {right:.1f},{bid:.1f} {left:.1f},{bid:.1f}"
    gray, black = ch.ARM_COLORS["median_uncal"], ch.REALIZED_COLOR
    ly = h - 22

    def key(x: int, swatch: str, text: str) -> str:
        return f'{swatch}<text x="{x + 26}" y="{ly + 4}">{html.escape(text)}</text>'

    legend = "".join([
        key(left, f'<line x1="{left}" y1="{ly}" x2="{left + 20}" y2="{ly}" stroke="{black}" '
                  'stroke-width="2.5"/>', "Realized generation"),
        key(left + 175, f'<line x1="{left + 175}" y1="{ly}" x2="{left + 195}" y2="{ly}" '
                        f'stroke="{gray}" stroke-width="2.5" stroke-dasharray="6 4"/>', "Bid"),
        key(left + 245, f'<rect x="{left + 245}" y="{ly - 7}" width="20" height="14" '
                        f'fill="{SURPLUS_COLOR}"/>', "Surplus: more than the bid"),
        key(left + 450, f'<rect x="{left + 450}" y="{ly - 7}" width="20" height="14" '
                        f'fill="{SHORTFALL_COLOR}"/>', "Shortfall: less than the bid"),
    ])
    return (
        f'<svg class="schematic" viewBox="0 0 {w} {h}" role="img" '
        'aria-label="Schematic, no data: realized generation above and below a flat bid">'
        f'<defs><clipPath id="schematic-above"><rect x="0" y="0" width="{w}" height="{bid:.1f}"/>'
        f'</clipPath><clipPath id="schematic-below"><rect x="0" y="{bid:.1f}" width="{w}" '
        f'height="{h - bid:.1f}"/></clipPath></defs>'
        f'<polygon points="{area}" fill="{SURPLUS_COLOR}" clip-path="url(#schematic-above)"/>'
        f'<polygon points="{area}" fill="{SHORTFALL_COLOR}" clip-path="url(#schematic-below)"/>'
        f'<line x1="{left}" y1="{bid:.1f}" x2="{right}" y2="{bid:.1f}" stroke="{gray}" '
        'stroke-width="2.5" stroke-dasharray="6 4"/>'
        f'<polyline points="{curve}" fill="none" stroke="{black}" stroke-width="2.5"/>'
        f'<line x1="{left}" y1="{bottom}" x2="{right}" y2="{bottom}" stroke="#636363"/>'
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{bottom}" stroke="#636363"/>'
        f'<text x="{right}" y="{bottom + 18}" text-anchor="end">Hours of the delivery day'
        " →</text>"
        f'<text x="{left - 8}" y="{top + 4}" text-anchor="end" transform="rotate(-90 '
        f'{left - 8} {top + 4})">Generation →</text>'
        f'<text x="{right}" y="{top + 4}" text-anchor="end" class="stamp">'
        "Schematic, no data</text>"
        f"{legend}</svg>")


# Original drawings (no data): a three-bladed turbine and a sun, in the site colors.
BRAND, AMBER = "#0B3D3A", "#E3A21A"


def turbine(x: float, y: float, blade: float, base: float, color: str, turn: float = 0,
            hub: str = "") -> str:
    """Tower from the hub (x, y) down to `base`, three blades of length `blade`."""
    w, t = blade * 0.14, max(blade * 0.05, 0.7)
    tower = (f'<path d="M{x - t * 0.6:.2f} {y:.2f}H{x + t * 0.6:.2f}L{x + t * 1.4:.2f} '
             f'{base:.2f}H{x - t * 1.4:.2f}z" fill="{color}"/>')
    shape = (f"M0 0C{w:.2f} {-blade * 0.22:.2f} {w * 0.9:.2f} {-blade * 0.72:.2f} 0 "
             f"{-blade:.2f}C{-w * 0.55:.2f} {-blade * 0.72:.2f} {-w * 0.75:.2f} "
             f"{-blade * 0.22:.2f} 0 0z")
    blades = "".join(f'<path d="{shape}" transform="translate({x:.2f} {y:.2f}) '
                     f'rotate({turn + k * 120:g})"/>' for k in range(3))
    centre = (f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{blade * 0.12:.2f}" fill="{color}"'
              + (f' stroke="{hub}" stroke-width="{blade * 0.05:.2f}"' if hub else "") + "/>")
    return f'{tower}<g fill="{color}">{blades}</g>{centre}'


def sun(x: float, y: float, r: float, rays: int, inner: float, outer: float, width: float,
        start: float = -90, sweep: float = 360) -> str:
    step = sweep / rays if sweep < 360 else 360 / rays
    lines = "".join(
        f'<line x1="{x + inner * math.cos(a):.2f}" y1="{y + inner * math.sin(a):.2f}" '
        f'x2="{x + outer * math.cos(a):.2f}" y2="{y + outer * math.sin(a):.2f}"/>'
        for a in (math.radians(start + k * step)
                  for k in range(rays + (1 if sweep < 360 else 0))))
    return (f'<circle cx="{x}" cy="{y}" r="{r}" fill="{AMBER}"/><g stroke="{AMBER}" '
            f'stroke-width="{width}" stroke-linecap="round">{lines}</g>')


LOGO = ('<svg class="logo" viewBox="0 0 40 40" width="38" height="38" aria-hidden="true" '
        'focusable="false">' + sun(27.5, 12, 6.3, 4, 8.6, 11.2, 1.7, start=-90, sweep=180)
        + turbine(15, 17, 13, 38, "#fff", turn=8, hub=BRAND) + "</svg>")

HERO_ART = (
    '<svg class="hero-art" viewBox="0 0 320 300" width="320" height="300" aria-hidden="true" '
    'focusable="false">' + sun(214, 92, 42, 12, 54, 68, 5)
    + '<g fill="none" stroke="#13867a" stroke-width="3" stroke-linecap="round" opacity=".35">'
    '<path d="M18 150c26-12 52-12 78 0s52 12 78 0"/><path d="M40 182c22-10 44-10 66 0"/>'
    '<path d="M196 214c20-9 40-9 60 0s40 9 60 0"/></g>'
    + turbine(118, 108, 82, 284, BRAND, turn=14, hub="#f3f7f6")
    + turbine(248, 186, 46, 284, "#13867a", turn=40, hub="#f3f7f6")
    + '<path d="M12 285H308" stroke="#0B3D3A" stroke-width="2" stroke-linecap="round" '
    'opacity=".25"/></svg>')

# ---------------------------------------------------------------- text


def markup(text: str) -> str:
    """Escaped text with `code`, [links](https://...) and links to pages of the site
    ([Data](#/data))."""
    out = html.escape(text, quote=False)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    return re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+|#/[^)\s]*)\)", r'<a href="\2">\1</a>', out)


def inline(text: str, values: dict[str, str], strong: bool = False) -> str:
    parts = []
    for i, part in enumerate(PLACEHOLDER.split(text)):
        if i % 2:  # a placeholder key
            v = html.escape(values[part], quote=False)
            parts.append(f'<strong class="value">{v}</strong>' if strong else v)
        else:
            parts.append(markup(part))
    return "".join(parts)


def slug(text: str) -> str:
    s = re.sub(r"^\d+\.\s*", "", text).lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def content_keys(text: str) -> list[str]:
    return list(dict.fromkeys(PLACEHOLDER.findall(text)))


def chart_descriptions(text: str) -> list[str]:
    return re.findall(r"^\[CHART: (.+)\]$", text, flags=re.MULTILINE)


TITLE_PREFIX = "Title: "
SOLAR_PREFIX = "Solar title: "


def block_title(lines: list[str], values: dict[str, str]) -> str:
    """HTML of the 'Title: ' line that follows a [CHART: ...] or [SCHEMATIC: ...] marker; the
    text in brackets only says what to draw and is not shown."""
    if len(lines) < 2 or not lines[1].startswith(TITLE_PREFIX):
        raise ValueError(f"{lines[0]} needs one line '{TITLE_PREFIX}...' under it")
    return inline(lines[1][len(TITLE_PREFIX):].strip(), values)


def solar_title(lines: list[str], values: dict[str, str]) -> str | None:
    """HTML of the optional 'Solar title: ' line (third line of a [CHART: ...] block)."""
    if len(lines) == 2:
        return None
    if len(lines) != 3 or not lines[2].startswith(SOLAR_PREFIX):
        raise ValueError(f"{lines[0]}: only a line '{SOLAR_PREFIX}...' may follow the title")
    return inline(lines[2][len(SOLAR_PREFIX):].strip(), values)


# ---------------------------------------------------------------- the site model


@dataclass
class ChartRef:
    desc: str
    title: str
    solar_title: str | None


@dataclass
class TakeawayRef:
    body: str
    keys: list[str]
    tid: str = ""  # id of the box, set when it follows a chart
    solar_body: str | None = None  # the '[TAKEAWAY SOLAR] ' block after it
    solar_keys: list[str] = field(default_factory=list)


@dataclass
class FeaturedRef:
    route: str
    target: str  # a chart key or a section id of the page `route`
    title: str
    text: str


@dataclass
class Marker:
    name: str  # 'CHART INDEX' or 'DATA FILES'


@dataclass
class Section:
    sid: str
    title: str
    parts: list = field(default_factory=list)


@dataclass
class SitePage:
    route: str
    label: str
    kicker: str = ""
    h1: str = ""
    subtitle: str = ""
    intro: str = ""
    head: list = field(default_factory=list)  # parts before the first section
    sections: list[Section] = field(default_factory=list)


@dataclass
class Site:
    name: str = ""
    tagline: str = ""
    pages: list[SitePage] = field(default_factory=list)
    footer: list[Section] = field(default_factory=list)
    figures: list[Figure] = field(default_factory=list)

    def page(self, route: str) -> SitePage:
        for p in self.pages:
            if p.route == route:
                return p
        raise KeyError(f"no page '{route}'")


def _grouped(target: list, opening: str, closing: str, item: str) -> None:
    """Append `item` to the group that ends `target` (same opening tag), or start one."""
    if target and isinstance(target[-1], str) and target[-1].startswith(opening):
        target[-1] = target[-1][: -len(closing)] + item + closing
    else:
        target.append(opening + item + closing)


def parse(text: str, values: dict[str, str]) -> Site:
    """Blocks of content.md: 'Site: ', 'Tagline: ', '=== route | Label' (a page; 'footer' is the
    footer), 'Kicker: ', '# ', 'Subtitle: ', 'Intro: ', '## ' sections, '> ' disclaimer,
    '- ' lists, '[CARD case] ', '[BUTTON #/route] ', '[BUTTON-OUTLINE #/route] ',
    '[STEP] ' (title, then text), '[FEATURED route target] ' (title, then text),
    '[SCHEMATIC: ...]', '[CHART: ...]', '[TAKEAWAY] ', '[CHART INDEX]', '[DATA FILES]' and
    paragraphs."""
    site = Site()
    page: SitePage | None = None
    in_footer = False
    for raw in re.split(r"\n\s*\n", text.strip()):
        lines = raw.strip().splitlines()
        first = lines[0]
        joined = " ".join(line.strip() for line in lines)
        if m := re.fullmatch(r"=== ([a-z]+)(?: \| (.+))?", first):
            in_footer = m.group(1) == "footer"
            if not in_footer:
                page = SitePage(route=m.group(1), label=(m.group(2) or m.group(1)).strip())
                site.pages.append(page)
            continue
        if page is None and not in_footer:
            if first.startswith("Site: "):
                site.name = first[len("Site: "):].strip()
            elif first.startswith("Tagline: "):
                site.tagline = first[len("Tagline: "):].strip()
            else:
                raise ValueError(f"content.md: text before the first page: {first}")
            continue
        if in_footer:
            if first.startswith("## "):
                title = first[3:].strip()
                site.footer.append(Section(slug(title), title))
            elif first.startswith("- ") and site.footer:
                site.footer[-1].parts.extend(inline(line[2:].strip(), values) for line in lines)
            else:
                raise ValueError(f"content.md footer: only '## ' and '- ' lines: {first}")
            continue
        assert page is not None
        target = page.sections[-1].parts if page.sections else page.head
        if first.startswith("Kicker: "):
            page.kicker = inline(joined[len("Kicker: "):], values)
        elif first.startswith("# "):
            page.h1 = inline(first[2:].strip(), values)
        elif first.startswith("Subtitle: "):
            page.subtitle = inline(joined[len("Subtitle: "):], values)
        elif first.startswith("Intro: "):
            page.intro = inline(joined[len("Intro: "):], values)
        elif first.startswith("## "):
            title = first[3:].strip()
            page.sections.append(Section(slug(title), title))
        elif first.startswith("> "):
            body = " ".join(line[2:].strip() for line in lines)
            target.append(f'<p class="disclaimer">{inline(body, values)}</p>')
        elif first.startswith("- "):
            items = "".join(f"<li>{inline(line[2:].strip(), values)}</li>" for line in lines)
            target.append(f"<ul>{items}</ul>")
        elif m := re.match(r"\[CARD (wind|solar)\] ", joined):
            case = m.group(1)
            card = (f'<div class="card" data-case="{case}"><span class="tag tag-{case}">'
                    f"{CASE_LABELS[case]}</span>"
                    f"{inline(joined[m.end():], values, strong=True)}</div>")
            _grouped(target, '<div class="cards">', "</div>", card)
        elif m := re.match(r"\[BUTTON(-OUTLINE)? (#/[a-z]+)\] ", joined):
            cls = "btn-outline" if m.group(1) else "btn-primary"
            button = (f'<a class="btn {cls}" href="{m.group(2)}">'
                      f"{inline(joined[m.end():], values)}</a>")
            _grouped(target, '<p class="actions">', "</p>", button)
        elif first.startswith("[STEP] "):
            if len(lines) != 2:
                raise ValueError(f"{first}: a title line, then one text line")
            step = (f'<li class="step"><h3>{inline(first[len("[STEP] "):], values)}</h3>'
                    f"<p>{inline(lines[1].strip(), values)}</p></li>")
            _grouped(target, '<ol class="steps">', "</ol>", step)
        elif m := re.fullmatch(r"\[FEATURED ([a-z]+) ([a-z0-9_-]+)\] (.+)", first):
            if len(lines) != 2:
                raise ValueError(f"{first}: a title line, then one text line")
            target.append(FeaturedRef(m.group(1), m.group(2), inline(m.group(3), values),
                                      inline(lines[1].strip(), values)))
        elif re.fullmatch(r"\[SCHEMATIC: (.+)\]", first):
            target.append(f'<figure class="block schematic-block">'
                          f"<figcaption>{block_title(lines, values)}</figcaption>"
                          f"{schematic_svg()}</figure>")
        elif m := re.fullmatch(r"\[CHART: (.+)\]", first):
            desc = m.group(1)
            if desc not in CHARTS:
                raise KeyError(f"no chart for [CHART: {desc}]")
            solar = solar_title(lines, values)
            if (solar is not None) != (desc in SOLAR_CHARTS):
                raise ValueError(f"[CHART: {desc}]: 'Solar title:' line and SOLAR_CHARTS differ")
            target.append(ChartRef(desc, block_title(lines, values), solar))
        elif first.startswith("[TAKEAWAY] "):
            body = joined[len("[TAKEAWAY] "):]
            target.append(TakeawayRef(body, PLACEHOLDER.findall(body)))
        elif first.startswith("[TAKEAWAY SOLAR] "):
            prev = target[-1] if target else None
            if not isinstance(prev, TakeawayRef) or prev.solar_body is not None:
                raise ValueError(f"{first[:40]}...: must follow a [TAKEAWAY] block")
            prev.solar_body = joined[len("[TAKEAWAY SOLAR] "):]
            prev.solar_keys = PLACEHOLDER.findall(prev.solar_body)
        elif first in ("[CHART INDEX]", "[DATA FILES]"):
            target.append(Marker(first[1:-1]))
        else:
            target.append(f"<p>{inline(joined, values)}</p>")
    return site


def all_parts(site: Site):
    """(page, section id or '', parts list) in page order."""
    for page in site.pages:
        yield page, "", page.head
        for sec in page.sections:
            yield page, sec.sid, sec.parts


def resolve_charts(site: Site, values: dict[str, str], root: Path) -> None:
    """Replace the chart markers by their figures (a Wind | Solar switch where the content has a
    solar title), each with the placeholders of the takeaway that follows it, and the takeaway
    markers by the takeaway box."""
    svgs: dict[str, tuple[str, int, int]] = {}
    used: set[str] = set()

    def figure(key: str, title: str, page: SitePage, sid: str) -> Figure:
        block = BLOCKS[key](root)
        if key not in svgs:
            svg = chart_svg(block.chart, block.width)
            w, h = svg_size(svg)
            if w > TEXT_WIDTH:
                raise ValueError(f"chart {key} is {w} px wide, wider than the text "
                                 f"({TEXT_WIDTH})")
            svgs[key] = (data_uri(svg.encode("utf-8"), "image/svg+xml"), w, h)
        uid, n = key, 1
        while uid in used:
            n += 1
            uid = f"{key}_{n}"
        used.add(uid)
        img, w, h = svgs[key]
        fig = Figure(uid, block, title, page.route, sid, img, w, h)
        site.figures.append(fig)
        return fig

    for page, sid, parts in all_parts(site):
        for i, part in enumerate(parts):
            if not isinstance(part, ChartRef):
                continue
            figs = [figure(CHARTS[part.desc], part.title, page, sid)]
            if part.solar_title is not None:
                figs.append(figure(SOLAR_CHARTS[part.desc], part.solar_title, page, sid))
            nxt = parts[i + 1] if i + 1 < len(parts) else None
            tk = nxt if isinstance(nxt, TakeawayRef) else None
            if tk is not None and tk.solar_body is not None:
                # a takeaway per case, inside the switch: it changes with the chart
                if len(figs) != 2:
                    raise ValueError(f"[TAKEAWAY SOLAR] after [CHART: {part.desc}], which has "
                                     "no solar title")
                bodies = (tk.body, tk.solar_body)
                for f, keys in zip(figs, (tk.keys, tk.solar_keys), strict=True):
                    f.takeaway_id, f.takeaway_keys = f"tk-{f.uid}", keys
                boxes = [takeaway_html(b, values, f.takeaway_id, f.block.case)
                         for f, b in zip(figs, bodies, strict=True)]
                parts[i], parts[i + 1] = switch_html(figs, root, boxes), ""
                continue
            if tk is not None:  # one takeaway for the chart (and its solar version)
                tk.tid = f"tk-{figs[0].uid}"
                for f in figs:
                    f.takeaway_id, f.takeaway_keys = tk.tid, tk.keys
            parts[i] = (switch_html(figs, root) if len(figs) > 1
                        else block_html(figs[0], root))
        for i, part in enumerate(parts):
            if isinstance(part, TakeawayRef):
                if part.solar_body is not None:
                    raise ValueError("[TAKEAWAY SOLAR] only after the takeaway of a chart with "
                                     "a solar title")
                parts[i] = takeaway_html(part.body, values, part.tid)


def featured_html(site: Site, ref: FeaturedRef) -> str:
    """A card on Home: preview of a chart, title, one line; it opens the chart or section."""
    page = site.page(ref.route)
    figs = [f for f in site.figures if f.route == ref.route]
    by_uid = {f.uid: f for f in figs}
    if ref.target in by_uid:
        fig, anchor = by_uid[ref.target], f"fig-{ref.target}"
    elif ref.target in {s.sid for s in page.sections}:
        in_section = [f for f in figs if f.section == ref.target]
        if not in_section:
            raise ValueError(f"[FEATURED {ref.route} {ref.target}]: no chart in that section")
        fig, anchor = in_section[0], ref.target
    else:
        raise ValueError(f"[FEATURED {ref.route} {ref.target}]: no such chart or section")
    return (f'<a class="feature" href="#/{ref.route}/{anchor}">'
            f'<span class="thumb"><img src="{fig.img}" width="{fig.width}" '
            f'height="{fig.height}" alt=""></span><span class="feature-body">'
            f'<span class="feature-title">{ref.title}</span>'
            f'<span class="feature-text">{ref.text}</span>'
            f'<span class="feature-page">{html.escape(page.label)} →</span></span></a>')


def chart_index_html(site: Site) -> str:
    """Data page: one card per chart (a chart shown on two pages once); a click opens the
    block (script) or goes to it."""
    labels = {p.route: p.label for p in site.pages}
    first: dict[str, Figure] = {}
    routes: dict[str, list[str]] = {}
    for f in site.figures:
        first.setdefault(f.block.key, f)
        routes.setdefault(f.block.key, [])
        if f.route not in routes[f.block.key]:
            routes[f.block.key].append(f.route)
    cards = []
    for key, f in first.items():
        case = f.block.case
        where = ", ".join(labels[r] for r in routes[key])
        cards.append(
            f'<a class="data-card" href="#/{f.route}/fig-{f.uid}" data-open="{f.uid}">'
            f'<span class="tag tag-{case}">{CASE_LABELS[case]}</span>'
            f'<span class="data-card-title">{f.title}</span>'
            f'<span class="data-card-text">{html.escape(f.block.alt_text)}.</span>'
            f'<span class="data-card-meta">{html.escape(where)} · chart, table, sources, '
            "CSV</span></a>")
    return f'<div class="chart-index">{"".join(cards)}</div>'


def used_files(site: Site, keys: list[str]) -> list[Path]:
    files = {p for f in site.figures for p in f.block.files}
    files |= {c.file for k in keys for c in ph.PLACEHOLDERS[k].cells.values()}
    return sorted(files, key=lambda p: p.as_posix())


def data_files_html(site: Site, keys: list[str], root: Path) -> str:
    """Data page: every file under reports/ the site reads, what it holds and its rows."""
    rows = []
    for path in used_files(site, keys):
        if path not in FILE_NOTES:
            raise KeyError(f"{path.as_posix()} has no description in FILE_NOTES")
        n = len(dd.read_report(path, root))
        name = re.sub(r"([/_])", r"\1<wbr>", html.escape(path.as_posix()))
        rows.append(f"<tr><td><code>{name}</code></td>"
                    f"<td>{html.escape(FILE_NOTES[path])}</td><td class=\"num\">{n:,}</td></tr>")
    return ('<div class="table-wrap files"><table><thead><tr><th>File</th><th>Contents</th>'
            f'<th class="num">Rows</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
            "</div>")


def resolve_rest(site: Site, keys: list[str], root: Path) -> None:
    for _, _, parts in all_parts(site):
        for i, part in enumerate(parts):
            if isinstance(part, FeaturedRef):
                parts[i] = featured_html(site, part)
            elif isinstance(part, Marker):
                parts[i] = (chart_index_html(site) if part.name == "CHART INDEX"
                            else data_files_html(site, keys, root))
        # consecutive feature cards in one grid
        out: list = []
        for part in parts:
            if isinstance(part, str) and part.startswith('<a class="feature"'):
                _grouped(out, '<div class="features">', "</div>", part)
            else:
                out.append(part)
        parts[:] = out


# ---------------------------------------------------------------- page, style and script

CSS = """
:root{--ink:#23292c;--muted:#5a6569;--line:#dbe3e1;--soft:#f3f7f6;--brand:#0B3D3A;
--brand-2:#12524d;--teal:#13867a;--teal-dark:#0c6b62;--teal-bg:#e7f3f1;--amber:#E3A21A;
--amber-dark:#8a5d00;--amber-bg:#fcf3df;--radius:10px;--header:68px}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:#fff;color:var(--ink);font:17px/1.65 system-ui,-apple-system,
"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif}
a{color:var(--teal-dark)}
a:hover{color:var(--brand)}
:focus-visible{outline:3px solid var(--amber);outline-offset:2px}
code{font-family:ui-monospace,Consolas,"Courier New",monospace;font-size:.86em;
background:#eff3f2;padding:1px 5px;border-radius:4px;overflow-wrap:anywhere}
math.hat{font-family:inherit;font-size:1em}
.container{max-width:1140px;margin:0 auto;padding:0 24px}
[id]{scroll-margin-top:calc(var(--header) + 20px)}
.js .page{display:none}
.js .page.is-active{display:block}
/* header */
.site-header{position:sticky;top:0;z-index:20;background:var(--brand);color:#fff;
box-shadow:0 1px 3px rgba(0,0,0,.18)}
.bar{display:flex;align-items:center;gap:20px;min-height:var(--header)}
.brand{display:flex;align-items:center;gap:12px;color:#fff;text-decoration:none;
margin-right:auto;min-width:0}
.brand:hover{color:#fff}
.logo{flex:none}
.brand-name{display:block;font-weight:700;font-size:1.04rem;line-height:1.2}
.brand-sub{display:block;font-size:.76rem;line-height:1.3;color:#a9cdc8;letter-spacing:.02em}
.menu{display:flex;gap:2px;list-style:none;margin:0;padding:0}
.menu a{display:block;padding:8px 12px;border-radius:6px;color:#dcebe8;text-decoration:none;
font-size:.95rem;font-weight:500;line-height:1.3}
.menu a:hover{background:rgba(255,255,255,.08);color:#fff}
.menu a[aria-current="page"]{color:#fff;background:rgba(255,255,255,.1);
box-shadow:inset 0 -3px 0 var(--amber)}
.menu-button{display:none;align-items:center;gap:8px;font:inherit;font-size:.95rem;
font-weight:600;color:#fff;background:transparent;border:1px solid rgba(255,255,255,.35);
border-radius:6px;padding:7px 12px;cursor:pointer}
.menu-icon,.menu-icon::before,.menu-icon::after{display:block;width:16px;height:2px;
background:#fff;border-radius:1px}
.menu-icon{position:relative}
.menu-icon::before,.menu-icon::after{content:"";position:absolute;left:0}
.menu-icon::before{top:-5px}
.menu-icon::after{top:5px}
@media (max-width:920px){
.js .menu-button{display:inline-flex}
.js .site-nav{display:none;position:absolute;left:0;right:0;top:100%;background:var(--brand);
border-top:1px solid rgba(255,255,255,.14);padding:8px 16px 16px;
box-shadow:0 10px 20px rgba(0,0,0,.2)}
.js .nav-open .site-nav{display:block}
.js .menu{flex-direction:column;gap:2px}
.js .menu a{padding:11px 12px;font-size:1rem}
.js .menu a[aria-current="page"]{box-shadow:inset 3px 0 0 var(--amber)}
html:not(.js) .bar{flex-wrap:wrap;padding:8px 0}
html:not(.js) .menu{flex-wrap:wrap}}
@media (max-width:420px){.brand-sub{display:none}.brand-name{font-size:.98rem}}
/* home */
.hero{background:var(--soft);border-bottom:1px solid var(--line)}
.hero .container{padding-top:64px;padding-bottom:52px}
.hero-art{display:none}
@media (min-width:1080px){.hero .container{display:grid;
grid-template-columns:minmax(0,1fr) 320px;gap:56px;align-items:center}
.hero-art{display:block;width:100%;height:auto}}
.kicker{font-size:.8rem;font-weight:700;letter-spacing:.09em;text-transform:uppercase;
color:var(--teal-dark);margin:0 0 14px}
.hero h1{font-size:clamp(2.05rem,4.4vw,3.1rem);line-height:1.12;letter-spacing:-.02em;
margin:0 0 16px;max-width:860px}
.subtitle{font-size:1.22rem;line-height:1.45;color:#3b4649;margin:0 0 22px;max-width:780px}
.intro{font-size:1.08rem;max-width:740px;margin:0 0 28px}
.actions{display:flex;flex-wrap:wrap;gap:12px;margin:0 0 26px}
.btn{display:inline-block;padding:11px 22px;border-radius:8px;font-weight:600;
text-decoration:none;font-size:1rem;line-height:1.3;border:2px solid var(--teal-dark)}
.btn-primary{background:var(--teal-dark);color:#fff}
.btn-primary:hover{background:var(--brand);border-color:var(--brand);color:#fff}
.btn-outline{background:#fff;color:var(--teal-dark)}
.btn-outline:hover{background:var(--teal-bg);color:var(--brand)}
.disclaimer{font-size:.86rem;color:var(--muted);margin:0;padding-left:12px;
border-left:3px solid var(--amber)}
.home-body{padding-bottom:40px}
.home-body h2{font-size:1.55rem;line-height:1.25;letter-spacing:-.01em;margin:52px 0 18px}
.cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px}
.card{border:1px solid var(--line);border-top:4px solid var(--teal);border-radius:var(--radius);
padding:16px 20px 18px;font-size:.98rem;line-height:1.55;background:#fff}
.card[data-case="solar"]{border-top-color:var(--amber)}
.card .tag{display:table;margin-bottom:10px}
.card .value{font-size:1.3rem;line-height:1.2;color:var(--ink)}
.tag{display:inline-block;font-size:.7rem;font-weight:700;letter-spacing:.06em;
text-transform:uppercase;line-height:1.4;padding:2px 9px;border-radius:999px;
background:var(--teal-bg);color:var(--teal-dark)}
.tag-solar{background:var(--amber-bg);color:var(--amber-dark)}
.tag-both{background:#eceff0;color:#47535a}
.steps{list-style:none;margin:0;padding:0;display:grid;
grid-template-columns:repeat(3,minmax(0,1fr));gap:20px;counter-reset:step}
.step{counter-increment:step;border:1px solid var(--line);border-radius:var(--radius);
padding:20px;background:#fff}
.step::before{content:counter(step);display:flex;align-items:center;justify-content:center;
width:34px;height:34px;border-radius:50%;background:var(--teal-bg);color:var(--teal-dark);
font-weight:700;margin-bottom:12px}
.step:last-child::before{background:var(--amber-bg);color:var(--amber-dark)}
.step h3{font-size:1.1rem;line-height:1.3;margin:0 0 6px}
.step p{margin:0;font-size:.97rem;color:#3b4649}
.features{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}
.feature{display:flex;flex-direction:column;border:1px solid var(--line);
border-radius:var(--radius);overflow:hidden;text-decoration:none;color:inherit;
background:#fff;transition:border-color .15s,box-shadow .15s}
.feature:hover{color:inherit;border-color:#a9c4c0;box-shadow:0 6px 18px rgba(11,61,58,.08)}
.thumb{display:block;height:250px;padding:12px 14px;border-bottom:1px solid var(--line)}
.thumb img{display:block;width:100%;height:100%;object-fit:contain}
.feature-body{display:block;padding:14px 18px 16px}
.feature-title{display:block;font-weight:650;font-size:1.06rem;line-height:1.35}
.feature-text{display:block;font-size:.93rem;color:var(--muted);margin-top:4px;
line-height:1.5}
.feature-page{display:block;font-size:.86rem;font-weight:600;color:var(--teal-dark);
margin-top:10px}
/* inner pages */
.page-head{background:var(--soft);border-bottom:1px solid var(--line)}
.page-head .container{padding-top:26px;padding-bottom:30px}
.crumbs{font-size:.86rem;color:var(--muted);margin:0 0 10px}
.crumbs a{color:var(--teal-dark);text-decoration:none}
.crumbs a:hover{text-decoration:underline}
.crumbs span[aria-hidden]{margin:0 6px;color:#9aa7aa}
.page-head h1{font-size:clamp(1.85rem,3.4vw,2.45rem);line-height:1.15;letter-spacing:-.015em;
margin:0 0 10px}
.page-intro{font-size:1.12rem;line-height:1.55;color:#3b4649;margin:0;max-width:720px}
.page-body{display:grid;grid-template-columns:minmax(0,720px) 230px;gap:72px;
padding-bottom:56px}
.content{min-width:0;max-width:720px}
.content>section:first-child>h2{margin-top:36px}
.content h2{font-size:1.5rem;line-height:1.25;letter-spacing:-.01em;margin:52px 0 14px}
.content p{margin:0 0 16px}
.content ul{padding-left:22px;margin:0 0 16px}
.content li{margin:0 0 6px}
.otp{position:sticky;top:calc(var(--header) + 28px);align-self:start;margin-top:40px;
font-size:.9rem;border-left:2px solid var(--line);padding:2px 0 2px 18px}
.otp-title{font-weight:700;font-size:.72rem;text-transform:uppercase;letter-spacing:.09em;
color:var(--muted);margin:0 0 10px}
.otp ul{list-style:none;margin:0;padding:0}
.otp li{margin:0 0 9px;line-height:1.35}
.otp a{color:#3b4649;text-decoration:none}
.otp a:hover{color:var(--teal-dark);text-decoration:underline}
@media (max-width:1080px){.page-body{grid-template-columns:minmax(0,1fr);gap:0}
.otp{position:static;order:-1;margin:24px 0 0;border:1px solid var(--line);
border-radius:var(--radius);padding:14px 18px;max-width:720px}
.otp ul{columns:2;column-gap:28px}.otp li{break-inside:avoid}}
.pager{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:56px 0 0;
padding-top:24px;border-top:1px solid var(--line)}
.pager a{display:block;border:1px solid var(--line);border-radius:var(--radius);
padding:12px 16px;text-decoration:none;color:var(--teal-dark);font-weight:650;
transition:border-color .15s}
.pager a:hover{border-color:var(--teal)}
.pager small{display:block;font-size:.78rem;font-weight:500;color:var(--muted);
text-transform:uppercase;letter-spacing:.06em}
.pager .next{grid-column:2;text-align:right}
/* chart blocks */
figure{margin:28px 0}
figcaption{font-weight:650;font-size:1.1rem;line-height:1.35;margin-bottom:8px}
.schematic{width:100%;height:auto;font-size:13px;fill:#333}
.schematic .stamp{font-style:italic;fill:#8c8c8c}
.tabs{display:flex;flex-wrap:wrap;align-items:flex-end}
.tabs::after{content:"";order:8;flex:0 0 100%;border-top:1px solid var(--line)}
.tabs input{position:absolute;opacity:0;pointer-events:none}
.tabs label,.tab-link{padding:6px 14px;font-size:.9rem;cursor:pointer;color:var(--muted);
border:1px solid transparent;border-bottom:none;border-radius:6px 6px 0 0;margin-bottom:-1px}
.tab-link{margin-left:auto;text-decoration:none;color:var(--teal-dark);font-weight:600}
.tabs label:hover,.tab-link:hover{color:var(--ink)}
.tabs input:checked+label{color:var(--ink);border-color:var(--line);background:#fff;
font-weight:600}
.tabs input:focus-visible+label{outline:3px solid var(--amber)}
.panel{display:none;order:9;width:100%;padding:12px 0 0}
.t-chart:checked~.p-chart,.t-table:checked~.p-table,.t-sources:checked~.p-sources{display:block}
.panel img{max-width:100%;height:auto;display:block}
.note{font-size:.86rem;color:var(--muted);margin:8px 0 0;line-height:1.5}
.p-sources{font-size:.9rem;overflow-wrap:anywhere}
.p-sources ul{padding-left:20px;margin:4px 0 10px}
.table-wrap{max-height:440px;overflow:auto;border:1px solid var(--line);border-radius:6px}
table{border-collapse:collapse;font-size:.82rem;width:100%}
th,td{padding:5px 9px;border-bottom:1px solid #e8eeed;text-align:left;vertical-align:top}
th{position:sticky;top:0;background:#f6f9f8;font-weight:600}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.takeaway{background:var(--teal-bg);border-left:4px solid var(--teal);padding:12px 16px;
margin:8px 0 28px;border-radius:0 8px 8px 0}
.takeaway p{margin:0}
.takeaway-label{display:block;font-size:.72rem;font-weight:700;letter-spacing:.08em;
text-transform:uppercase;color:var(--teal-dark)}
.switch-group{margin:28px 0}
.switch-group figure{margin:0}
.case-switch{display:inline-flex;gap:2px;border:1px solid var(--line);border-radius:999px;
padding:3px;margin:0 0 12px;background:#fff}
.case-switch button{font:inherit;font-size:.86rem;font-weight:600;line-height:1.3;border:0;
background:none;color:var(--muted);padding:5px 16px;border-radius:999px;cursor:pointer}
.case-switch button:hover{color:var(--ink)}
.case-switch button[data-case="wind"][aria-pressed="true"]{background:var(--teal);color:#fff}
.case-switch button[data-case="solar"][aria-pressed="true"]{background:var(--amber);
color:#2b2100}
html:not(.js) .case-switch{display:none}
html:not(.js) .switch-group figure+figure{margin-top:28px}
.js .switch-group>[data-case]{display:none}
.js .switch-group[data-show="wind"]>[data-case="wind"],
.js .switch-group[data-show="solar"]>[data-case="solar"]{display:block}
.switch-group .takeaway{margin-top:20px}
/* data page */
.chart-index{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;
margin:0 0 16px}
.data-card{display:flex;flex-direction:column;align-items:flex-start;gap:6px;
border:1px solid var(--line);border-radius:var(--radius);padding:14px 16px;
text-decoration:none;color:inherit;transition:border-color .15s,box-shadow .15s}
.data-card:hover{color:inherit;border-color:#a9c4c0;box-shadow:0 6px 18px rgba(11,61,58,.08)}
.data-card-title{font-weight:650;line-height:1.35}
.data-card-text{font-size:.9rem;color:var(--muted);line-height:1.5}
.data-card-meta{margin-top:auto;font-size:.82rem;font-weight:600;color:var(--teal-dark)}
.files{max-height:none}
.files table{font-size:.86rem}
.files td:first-child{min-width:210px}
.files code{background:none;padding:0;overflow-wrap:normal}
/* dialog */
.chart-dialog{width:min(800px,calc(100vw - 24px));max-height:calc(100vh - 32px);padding:0;
border:1px solid var(--line);border-radius:12px;overflow:auto;color:var(--ink);
box-shadow:0 24px 60px rgba(0,0,0,.28)}
.chart-dialog::backdrop{background:rgba(8,32,30,.55)}
.dlg-head{position:sticky;top:0;z-index:1;display:flex;align-items:center;
justify-content:space-between;gap:12px;padding:10px 16px;background:#fff;
border-bottom:1px solid var(--line)}
.dlg-page{font-size:.92rem;font-weight:600;text-decoration:none}
.dlg-close{font:inherit;font-size:.9rem;font-weight:600;color:var(--ink);background:#fff;
border:1px solid var(--line);border-radius:6px;padding:5px 12px;cursor:pointer}
.dlg-body{padding:0 20px 12px}
.dlg-body figure{margin:16px 0}
/* footer */
.site-footer{background:var(--brand);color:#cfe2df;margin-top:24px;font-size:.92rem;
line-height:1.6}
.footer-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:40px;
padding-top:44px;padding-bottom:28px}
.site-footer h2{font-size:.76rem;font-weight:700;text-transform:uppercase;letter-spacing:.1em;
color:#fff;margin:0 0 12px}
.site-footer ul{list-style:none;margin:0;padding:0}
.site-footer li{margin:0 0 8px}
.site-footer a{color:#fff}
.site-footer a:hover{color:var(--amber)}
.site-footer code{background:rgba(255,255,255,.1);color:#fff}
.footer-base{display:flex;align-items:center;gap:10px;padding:16px 0 28px;
border-top:1px solid rgba(255,255,255,.14);font-size:.84rem;color:#a9cdc8}
.footer-base .logo{width:26px;height:26px}
/* narrow screens */
@media (max-width:860px){.cards,.steps{grid-template-columns:minmax(0,1fr)}
.footer-grid{grid-template-columns:minmax(0,1fr);gap:24px}}
@media (max-width:640px){body{font-size:16px}.container{padding-left:16px;padding-right:16px}
.hero .container{padding-top:40px;padding-bottom:36px}
.features,.chart-index{grid-template-columns:minmax(0,1fr)}
.thumb{height:200px}.otp ul{columns:1}
.files thead{display:none}
.files table,.files tbody,.files tr,.files td{display:block}
.files tr{padding:10px 12px;border-bottom:1px solid #e8eeed}
.files td{border:0;padding:1px 0}
.files td:first-child{min-width:0;font-weight:600}
.files td.num{text-align:left}
.files td.num::before{content:"Rows: ";color:var(--muted)}
.pager{grid-template-columns:minmax(0,1fr)}.pager .next{grid-column:1}
.content h2{font-size:1.32rem}}
@media print{.site-header,.otp,.pager,.case-switch,.tabs label,.tab-link,.actions,
.chart-dialog{display:none!important}.p-chart{display:block!important}
.p-table,.p-sources{display:none!important}
.js .switch-group>[data-case]{display:block}
.site-footer{background:#fff;color:#000}
.site-footer a,.site-footer h2{color:#000}}
"""

# Hash routes (#/route or #/route/<id>); an old in-page anchor (#<id>) opens the page that holds
# it. Pages, the menu, the Wind | Solar switches and the chart dialog of the Data page.
JS = """
(function () {
  var d = document, NAME = %(name)s, PAGES = %(pages)s;
  var ROUTES = PAGES.map(function (p) { return p[0]; });
  d.documentElement.className += " js";
  function all(sel, root) {
    return Array.prototype.slice.call((root || d).querySelectorAll(sel));
  }
  function parse(hash) {
    var h = hash.replace(/^#/, "");
    try { h = decodeURIComponent(h); } catch (e) { h = ""; }
    if (h.charAt(0) === "/") {
      var parts = h.slice(1).split("/");
      return { route: parts[0] || ROUTES[0], anchor: parts.slice(1).join("/") };
    }
    var el = h && d.getElementById(h), page = el && el.closest(".page");
    if (page) return { route: page.getAttribute("data-route"), anchor: h };
    return { route: ROUTES[0], anchor: "" };
  }
  function setCase(group, kind) {
    group.setAttribute("data-show", kind);
    all(".case-switch button", group).forEach(function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-case") === kind ? "true" : "false");
    });
  }
  function setMenu(open) {
    var h = d.querySelector(".site-header"), b = d.querySelector(".menu-button");
    h.classList.toggle("nav-open", open);
    b.setAttribute("aria-expanded", open ? "true" : "false");
  }
  function show() {
    var r = parse(location.hash);
    if (ROUTES.indexOf(r.route) < 0) r = { route: ROUTES[0], anchor: "" };
    all(".page").forEach(function (p) {
      p.classList.toggle("is-active", p.getAttribute("data-route") === r.route);
    });
    all(".menu a").forEach(function (a) {
      if (a.getAttribute("data-route") === r.route) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    });
    var label = PAGES[ROUTES.indexOf(r.route)][1];
    d.title = r.route === ROUTES[0] ? NAME : label + " \\u00b7 " + NAME;
    setMenu(false);
    var target = r.anchor && d.getElementById(r.anchor);
    if (target && target.closest(".page.is-active")) {
      var fig = target.closest("figure[data-case]");
      var group = fig && fig.closest(".switch-group");
      if (group) setCase(group, fig.getAttribute("data-case"));
      target.scrollIntoView();
    } else {
      window.scrollTo(0, 0);
    }
  }
  function openBlock(uid, href) {
    var dlg = d.getElementById("chart-dialog"), fig = d.getElementById("fig-" + uid);
    if (!dlg || !dlg.showModal || !fig) return false;
    var body = dlg.querySelector(".dlg-body"), parts = [fig];
    var tk = fig.getAttribute("data-takeaway");
    if (tk && d.getElementById(tk)) parts.push(d.getElementById(tk));
    body.innerHTML = "";
    parts.forEach(function (el) {
      var c = el.cloneNode(true);
      [c].concat(all("[id]", c)).forEach(function (n) { if (n.id) n.id += "-dlg"; });
      all("label[for]", c).forEach(function (n) { n.htmlFor += "-dlg"; });
      all("input[name]", c).forEach(function (n) { n.name += "-dlg"; });
      body.appendChild(c);
    });
    dlg.querySelector(".dlg-page").setAttribute("href", href);
    dlg.showModal();
    return true;
  }
  d.addEventListener("DOMContentLoaded", function () {
    all(".case-switch button").forEach(function (b) {
      b.addEventListener("click", function () {
        setCase(b.closest(".switch-group"), b.getAttribute("data-case"));
      });
    });
    var mb = d.querySelector(".menu-button");
    mb.addEventListener("click", function () {
      setMenu(mb.getAttribute("aria-expanded") !== "true");
    });
    d.addEventListener("keydown", function (e) { if (e.key === "Escape") setMenu(false); });
    all("a.data-card").forEach(function (a) {
      a.addEventListener("click", function (e) {
        if (openBlock(a.getAttribute("data-open"), a.getAttribute("href"))) e.preventDefault();
      });
    });
    var dlg = d.getElementById("chart-dialog");
    dlg.querySelector(".dlg-close").addEventListener("click", function () { dlg.close(); });
    dlg.querySelector(".dlg-page").addEventListener("click", function () { dlg.close(); });
    dlg.addEventListener("click", function (e) { if (e.target === dlg) dlg.close(); });
    dlg.addEventListener("close", function () { dlg.querySelector(".dlg-body").innerHTML = ""; });
    all('a[href^="#/"]').forEach(function (a) {
      a.addEventListener("click", function () {
        if (a.getAttribute("href") === location.hash) show();
      });
    });
    show();
  });
  window.addEventListener("hashchange", show);
})();
"""


def header_html(site: Site) -> str:
    items = "".join(f'<li><a href="#/{p.route}" data-route="{p.route}">'
                    f"{html.escape(p.label)}</a></li>" for p in site.pages)
    home = site.pages[0].route
    return (
        '<header class="site-header"><div class="container bar">'
        f'<a class="brand" href="#/{home}">{LOGO}<span class="brand-text">'
        f'<span class="brand-name">{html.escape(site.name)}</span>'
        f'<span class="brand-sub">{html.escape(site.tagline)}</span></span></a>'
        '<button type="button" class="menu-button" aria-expanded="false" '
        'aria-controls="site-nav"><span class="menu-icon" aria-hidden="true"></span>Menu'
        "</button>"
        f'<nav class="site-nav" id="site-nav" aria-label="Main"><ul class="menu">{items}</ul>'
        "</nav></div></header>")


def sections_html(page: SitePage) -> str:
    return "".join(f'<section id="{s.sid}"><h2>{html.escape(s.title)}</h2>'
                   f'{"".join(s.parts)}</section>' for s in page.sections)


def home_html(page: SitePage) -> str:
    head = (f'<p class="kicker">{page.kicker}</p>' if page.kicker else "")
    head += f"<h1>{page.h1}</h1>"
    head += f'<p class="subtitle">{page.subtitle}</p>' if page.subtitle else ""
    head += f'<p class="intro">{page.intro}</p>' if page.intro else ""
    return (f'<section class="page page-home" id="page-{page.route}" data-route="{page.route}">'
            f'<div class="hero"><div class="container"><div class="hero-text">{head}'
            f'{"".join(page.head)}</div>{HERO_ART}</div></div>'
            f'<div class="container home-body">{sections_html(page)}</div></section>')


def inner_html(site: Site, i: int) -> str:
    page = site.pages[i]
    home = site.pages[0]
    crumbs = (f'<nav class="crumbs" aria-label="Breadcrumb"><a href="#/{home.route}">'
              f'{html.escape(home.label)}</a><span aria-hidden="true">›</span>'
              f'<span aria-current="page">{html.escape(page.label)}</span></nav>')
    h1 = page.h1 or html.escape(page.label)
    intro = f'<p class="page-intro">{page.intro}</p>' if page.intro else ""
    toc = "".join(f'<li><a href="#/{page.route}/{s.sid}">{html.escape(s.title)}</a></li>'
                  for s in page.sections)
    pager = ""
    if i > 0:
        prev = site.pages[i - 1]
        pager += (f'<a class="prev" href="#/{prev.route}"><small>← Previous</small>'
                  f"{html.escape(prev.label)}</a>")
    if i + 1 < len(site.pages):
        nxt = site.pages[i + 1]
        pager += (f'<a class="next" href="#/{nxt.route}"><small>Next →</small>'
                  f"{html.escape(nxt.label)}</a>")
    return (f'<section class="page" id="page-{page.route}" data-route="{page.route}">'
            f'<div class="page-head"><div class="container">{crumbs}<h1>{h1}</h1>{intro}'
            '</div></div><div class="container page-body">'
            f'<div class="content">{"".join(page.head)}{sections_html(page)}'
            f'<nav class="pager" aria-label="Pages">{pager}</nav></div>'
            f'<aside class="otp" aria-label="On this page"><p class="otp-title">On this page</p>'
            f"<ul>{toc}</ul></aside></div></section>")


def footer_html(site: Site) -> str:
    cols = "".join(f'<div><h2>{html.escape(s.title)}</h2><ul>'
                   f'{"".join(f"<li>{p}</li>" for p in s.parts)}</ul></div>'
                   for s in site.footer)
    return (f'<footer class="site-footer"><div class="container footer-grid">{cols}</div>'
            f'<div class="container"><div class="footer-base">{LOGO}<span>'
            f"{html.escape(site.name)} · {html.escape(site.tagline)}</span></div></div>"
            "</footer>")


DIALOG = ('<dialog id="chart-dialog" class="chart-dialog" aria-label="Chart with its table, '
          'sources and CSV"><div class="dlg-head"><a class="dlg-page" href="#/data">Show on its '
          'page →</a><button type="button" class="dlg-close" autofocus>Close</button></div>'
          '<div class="dlg-body"></div></dialog>')


def render(site: Site) -> str:
    pages = [home_html(site.pages[0])]
    pages += [inner_html(site, i) for i in range(1, len(site.pages))]
    script = JS % {"name": json.dumps(site.name, ensure_ascii=False),
                   "pages": json.dumps([[p.route, p.label] for p in site.pages],
                                       ensure_ascii=False)}
    return html_hats(
        "<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(site.name)}</title>\n<style>{CSS}</style>\n"
        f"<script>{script}</script>\n</head>\n<body>\n"
        f"{header_html(site)}\n<main>{''.join(pages)}</main>\n{footer_html(site)}\n"
        f"{DIALOG}\n</body>\n</html>\n")


def check_ids(page: str) -> None:
    ids = re.findall(r'\sid="([^"]+)"', page)
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise ValueError(f"ids used twice: {dup}")


def build(root: Path = ROOT, content: Path = CONTENT) -> str:
    text = content.read_text(encoding="utf-8")
    keys = content_keys(text)
    values = ph.resolve_all(keys, root)
    site = parse(text, values)
    resolve_charts(site, values, root)
    resolve_rest(site, keys, root)
    out = render(site)
    check_ids(out)
    return out


def write(html_text: str, out: Path) -> bytes:
    data = html_text.encode("utf-8")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    return data


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / OUT)
    args = parser.parse_args(argv)
    data = write(build(), args.out)
    print(f"wrote {args.out} ({len(data):,} bytes, sha256 {hashlib.sha256(data).hexdigest()})")


if __name__ == "__main__":
    main()
