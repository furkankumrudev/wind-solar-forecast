"""Static project site (D-56): one self-contained HTML file for the CD, opened by double click,
without internet.

    python -m src.site.build_site            # writes reports/site/index.html

The text is src/site/content.md; every {group.name} placeholder in it is read from a saved CSV
under reports/ by src/site/placeholders.py. The charts are the Altair charts of
src/app/dashboard_charts.py (same colors as the dashboard) on the tables of
src/app/dashboard_data.py and src/app/dashboard_story.py, rendered to SVG with vl-convert and
embedded as data URIs. Each chart has a short title (the 'Title: ' line under its marker in
content.md), the tabs Chart | Table | Sources | Download CSV (the CSV is embedded as a data URI)
and a one-sentence takeaway built from the saved files.

τ̂ (τ with a combining circumflex, U+0302) is drawn so that the hat cannot drift onto the next
character: as MathML in the page text, as a circumflex centred over τ in the chart labels, and
as 'τ-hat' in attribute values (alt texts), which cannot hold markup.

Nothing is fitted or forecast and nothing of 2026 is computed: only files under reports/ are read
(and the git HEAD for the code version). The output depends only on these files and the code, so
two builds give the same bytes. No script, stylesheet or font is loaded from outside the file.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html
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
TEXT_WIDTH = 720  # width of the text column (CSS .wrap); no chart is wider
P25, P26 = dd.PERIODS[2025], dd.PERIODS[2026]

# ---------------------------------------------------------------- chart blocks


@dataclass(frozen=True)
class Block:
    key: str  # id in the page and name of the CSV
    chart: alt.TopLevelMixin
    table: pd.DataFrame  # shown in the Table tab and downloaded as CSV
    formats: dict[str, Callable[[object], str]]
    sources: list[str]  # files under reports/ and the functions used
    note: str  # how to read the chart (labels only, no result numbers)
    alt_text: str
    width: int = CHART_WIDTH
    extra: dict[str, str] = field(default_factory=dict)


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
                 "and the realized generation")


def pinball_block(root: Path) -> Block:
    q = dd.read_report(dd.FORECAST_QUALITY, root)
    wind = q[q["case"] == "wind"]
    unknown = set(wind["method"]) - set(METHOD_NAMES)
    if unknown:
        raise ValueError(f"methods without a plain name: {sorted(unknown)}")
    long = dd.with_model(dd.by_period(wind, ["case", "method"]))
    order = {m: i for i, m in enumerate(METHOD_NAMES)}
    long = long.assign(o=long["method"].map(order), p=long["period"].map({P25: 0, P26: 1}))
    long = long.sort_values(["o", "p"]).drop(columns=["o", "p"]).reset_index(drop=True)
    long.insert(0, "name", long["method"].map(METHOD_NAMES))
    table = long[["name", "method", "period", "hours", "pinball_mwh"]]
    return Block(
        key="pinball", chart=ch.pinball_chart(long), table=table,
        formats={"hours": INT, "pinball_mwh": MWH}, width=470,
        sources=[f"{dd.FORECAST_QUALITY.as_posix()}: column pinball_mwh of each wind method",
                 "Chart: src/app/dashboard_charts.pinball_chart"],
        note=(f"Wind. Lower is better. QR: quantile regression; A: no weather inputs; B: "
              "with weather forecasts. Grey: baselines; orange: models, uncalibrated; blue: "
              f"models, calibrated. Pale bars: {P25}; solid bars: {P26}."),
        alt_text="Pinball loss of every wind forecasting method in 2025 and 2026")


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
                 "calibrated, 2025 and 2026")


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
        note=("Dot: estimate of the cost reduction. Thick bar: 95% interval with 1-day blocks; "
              f"thin line: 7-day blocks. Solid: {P26}; pale: {P25}. Right of the red zero "
              "line: the first-named bid or track cost less."),
        alt_text="Cost reduction of the five main comparisons with 95 percent intervals")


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
        alt_text="Total imbalance cost of the five bids, wind, LightGBM B, 2025 and 2026")


# [CHART: ...] text of content.md -> block
CHARTS: dict[str, Callable[[Path], Block]] = {
    "one-hour forecast curve with the two bids, worked example hour, wind": worked_hour_block,
    "pinball loss by method, wind, 2025 validation and 2026 test": pinball_block,
    "reliability, LightGBM B, wind, uncalibrated vs calibrated, 2025 dashed / 2026 solid":
        lambda root: reliability_block(root, "wind"),
    "five key comparisons with 95% intervals, 2025 pale / 2026 solid": comparisons_block,
    "total cost of the five bids, LightGBM B, wind, 2025 pale / 2026 solid": totals_block,
    "reliability, LightGBM B, solar, uncalibrated vs calibrated":
        lambda root: reliability_block(root, "solar"),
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


HAT = "τ\u0302"  # τ̂: tau with a combining circumflex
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
    return ("\ufeff" + table.to_csv(index=False, lineterminator="\n")).encode("utf-8")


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


def block_html(block: Block, title: str, takeaway_keys: list[str], root: Path) -> str:
    """A chart block; `title` is HTML (the 'Title: ' line of content.md)."""
    svg = chart_svg(block.chart, block.width)
    w, h = svg_size(svg)
    if w > TEXT_WIDTH:
        raise ValueError(f"chart {block.key} is {w} px wide, wider than the text ({TEXT_WIDTH})")
    k = block.key
    img = (f'<img src="{data_uri(svg.encode("utf-8"), "image/svg+xml")}" width="{w}" '
           f'height="{h}" alt="{html.escape(block.alt_text)}">')
    csv = data_uri(csv_bytes(block.table), "text/csv;charset=utf-8")
    tabs = []
    for i, (name, label) in enumerate((("chart", "Chart"), ("table", "Table"),
                                       ("sources", "Sources"))):
        checked = " checked" if i == 0 else ""
        tabs.append(f'<input type="radio" class="t-{name}" name="tabs-{k}" '
                    f'id="tab-{k}-{name}"{checked}><label for="tab-{k}-{name}">{label}</label>')
    return (f'<figure class="block" id="fig-{k}">'
            f"<figcaption>{title}</figcaption>"
            f'<div class="tabs">{"".join(tabs)}'
            f'<a class="tab-link" href="{csv}" download="{k}.csv">Download CSV</a>'
            f'<div class="panel p-chart">{img}<p class="note">{html.escape(block.note)}</p></div>'
            f'<div class="panel p-table">{table_html(block.table, block.formats)}</div>'
            f'<div class="panel p-sources">{sources_html(block, takeaway_keys, root)}</div>'
            "</div></figure>")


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


# ---------------------------------------------------------------- text


def markup(text: str) -> str:
    """Escaped text with `code` and [links](url)."""
    out = html.escape(text, quote=False)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    return re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', out)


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


@dataclass
class Page:
    title: str = ""
    header: list[str] = field(default_factory=list)
    sections: list[tuple[str, str, list[str]]] = field(default_factory=list)  # id, title, html


def parse(text: str, values: dict[str, str], root: Path) -> Page:
    """Blocks of content.md: '# ' title, '## ' sections, '> ' disclaimer, '- ' lists,
    '[CARD] ', '[SCHEMATIC: ...]', '[CHART: ...]', '[TAKEAWAY] ' and paragraphs."""
    page = Page()
    for raw in re.split(r"\n\s*\n", text.strip()):
        lines = raw.strip().splitlines()
        first = lines[0]
        target = page.header if not page.sections else page.sections[-1][2]
        if first.startswith("# "):
            page.title = first[2:].strip()
        elif first.startswith("## "):
            title = first[3:].strip()
            page.sections.append((slug(title), title, []))
        elif first.startswith("> "):
            body = " ".join(line[2:].strip() for line in lines)
            target.append(f'<p class="disclaimer">{inline(body, values)}</p>')
        elif first.startswith("- "):
            items = "".join(f"<li>{inline(line[2:].strip(), values)}</li>" for line in lines)
            target.append(f"<ul>{items}</ul>")
        elif first.startswith("[CARD] "):
            card = inline(" ".join(lines)[len("[CARD] "):], values, strong=True)
            if target and target[-1].startswith('<div class="cards">'):
                target[-1] = target[-1][: -len("</div>")] + f'<div class="card">{card}</div></div>'
            else:
                target.append(f'<div class="cards"><div class="card">{card}</div></div>')
        elif re.fullmatch(r"\[SCHEMATIC: (.+)\]", first):
            target.append(f'<figure class="block schematic-block">'
                          f"<figcaption>{block_title(lines, values)}</figcaption>"
                          f"{schematic_svg()}</figure>")
        elif m := re.fullmatch(r"\[CHART: (.+)\]", first):
            desc = m.group(1)
            if desc not in CHARTS:
                raise KeyError(f"no chart for [CHART: {desc}]")
            # filled below, when the takeaway that follows is known
            target.append(("CHART", desc, block_title(lines, values)))  # type: ignore[arg-type]
        elif first.startswith("[TAKEAWAY] "):
            body = " ".join(lines)[len("[TAKEAWAY] "):]
            keys = PLACEHOLDER.findall(body)
            target.append(("TAKEAWAY", body, keys))  # type: ignore[arg-type]
        else:
            cls = ""
            if not page.sections:
                cls = ' class="lede"' if len(page.header) == 0 else ' class="byline"'
            target.append(f"<p{cls}>{inline(' '.join(lines), values)}</p>")
    for _, _, parts in [("", "", page.header), *page.sections]:
        resolve_blocks(parts, values, root)
    return page


TITLE_PREFIX = "Title: "


def block_title(lines: list[str], values: dict[str, str]) -> str:
    """HTML of the 'Title: ' line that follows a [CHART: ...] or [SCHEMATIC: ...] marker; the
    text in brackets only says what to draw and is not shown."""
    if len(lines) != 2 or not lines[1].startswith(TITLE_PREFIX):
        raise ValueError(f"{lines[0]} needs one line '{TITLE_PREFIX}...' under it")
    return inline(lines[1][len(TITLE_PREFIX):].strip(), values)


def resolve_blocks(parts: list, values: dict[str, str], root: Path) -> None:
    """Replace the chart markers by their figure, each with the placeholders of the takeaway
    that follows it, and the takeaway markers by the green box."""
    for i, part in enumerate(parts):
        if isinstance(part, tuple) and part[0] == "CHART":
            nxt = parts[i + 1] if i + 1 < len(parts) else None
            keys = nxt[2] if isinstance(nxt, tuple) and nxt[0] == "TAKEAWAY" else []
            parts[i] = block_html(CHARTS[part[1]](root), part[2], keys, root)
    for i, part in enumerate(parts):
        if isinstance(part, tuple) and part[0] == "TAKEAWAY":
            parts[i] = (f'<div class="takeaway"><span class="takeaway-label">Takeaway</span>'
                        f"<p>{inline(part[1], values)}</p></div>")


CSS = """
:root{--text:#1b1b1b;--muted:#5c5c5c;--line:#dcdcdc;--accent:#1f4e79;--green:#2e7d32;
--green-bg:#edf6ee}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:#fff;color:var(--text);font:17px/1.6 system-ui,-apple-system,
"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif}
.wrap{max-width:760px;margin:0 auto;padding:0 20px}
header{border-bottom:1px solid var(--line);padding:40px 0 20px}
h1{font-size:2rem;line-height:1.2;margin:0 0 12px;letter-spacing:-.01em}
h2{font-size:1.45rem;line-height:1.25;margin:48px 0 12px;padding-top:8px}
.lede{font-size:1.2rem;color:#333;margin:0 0 12px}
.byline{font-size:.9rem;color:var(--muted);margin:0 0 16px}
.disclaimer{font-size:.9rem;background:#f4f4f4;border-left:4px solid #8c8c8c;padding:8px 12px;
margin:0}
nav.toc{border-bottom:1px solid var(--line);padding:14px 0;font-size:.92rem}
nav.toc ul{margin:6px 0 0;padding:0;list-style:none;columns:2;column-gap:32px}
nav.toc a{color:var(--accent);text-decoration:none}
nav.toc a:hover{text-decoration:underline}
a{color:var(--accent)}
code{font-family:ui-monospace,Consolas,"Courier New",monospace;font-size:.88em;
background:#f3f3f3;padding:1px 4px;border-radius:3px}
.cards{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin:12px 0}
.card{border:1px solid var(--line);border-top:4px solid var(--accent);border-radius:4px;
padding:12px 14px;font-size:.95rem;line-height:1.45}
.card .value{font-size:1.05rem}
figure{margin:24px 0}
figcaption{font-weight:650;font-size:1.08rem;margin-bottom:6px}
math.hat{font-family:inherit;font-size:1em}
.schematic{width:100%;height:auto;font-size:13px;fill:#333}
.schematic .stamp{font-style:italic;fill:#8c8c8c}
.tabs{display:flex;flex-wrap:wrap;align-items:flex-end;border-bottom:1px solid var(--line)}
.tabs input{position:absolute;opacity:0;pointer-events:none}
.tabs label,.tab-link{padding:6px 14px;font-size:.9rem;cursor:pointer;color:var(--muted);
border:1px solid transparent;border-bottom:none;border-radius:4px 4px 0 0;margin-bottom:-1px}
.tab-link{margin-left:auto;text-decoration:none;color:var(--accent)}
.tabs label:hover,.tab-link:hover{color:var(--text)}
.tabs input:checked+label{color:var(--text);border-color:var(--line);background:#fff;
font-weight:600}
.tabs input:focus-visible+label{outline:2px solid var(--accent)}
.panel{display:none;order:9;width:100%;padding:12px 0 0}
.t-chart:checked~.p-chart,.t-table:checked~.p-table,.t-sources:checked~.p-sources{display:block}
.panel img{max-width:100%;height:auto;display:block}
.note{font-size:.85rem;color:var(--muted);margin:8px 0 0;line-height:1.45}
.p-sources{font-size:.9rem}
.p-sources ul{padding-left:20px;margin:4px 0 10px}
.table-wrap{max-height:440px;overflow:auto;border:1px solid var(--line)}
table{border-collapse:collapse;font-size:.82rem;width:100%}
th,td{padding:4px 8px;border-bottom:1px solid #eee;text-align:left;vertical-align:top}
th{position:sticky;top:0;background:#fafafa;font-weight:600}
td.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.takeaway{background:var(--green-bg);border-left:4px solid var(--green);padding:10px 14px;
margin:8px 0 24px;border-radius:0 4px 4px 0}
.takeaway p{margin:0}
.takeaway-label{display:block;font-size:.75rem;font-weight:700;letter-spacing:.06em;
text-transform:uppercase;color:var(--green)}
footer{border-top:1px solid var(--line);margin-top:48px;padding:16px 20px 40px;
font-size:.85rem;color:var(--muted)}
@media (max-width:640px){.cards{grid-template-columns:1fr}nav.toc ul{columns:1}
h1{font-size:1.6rem}}
@media print{nav.toc,.tabs label,.tab-link{display:none}.p-chart{display:block!important}
.p-table,.p-sources{display:none!important}}
"""


def render(page: Page, root: Path) -> str:
    toc = "".join(f'<li><a href="#{sid}">{html.escape(title)}</a></li>'
                  for sid, title, _ in page.sections)
    sections = "".join(f'<section id="{sid}"><h2>{html.escape(title)}</h2>{"".join(parts)}'
                       "</section>" for sid, title, parts in page.sections)
    commit = html.escape(dd.git_commit(root) or "unknown")
    return html_hats(
        "<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(page.title)}</title>\n<style>{CSS}</style>\n</head>\n<body>\n"
        f'<header><div class="wrap"><h1>{html.escape(page.title)}</h1>'
        f'{"".join(page.header)}</div></header>\n'
        f'<nav class="toc"><div class="wrap"><strong>Contents</strong><ul>{toc}</ul></div></nav>\n'
        f'<main class="wrap">{sections}</main>\n'
        f'<footer class="wrap"><p>{html.escape(dd.DISCLAIMER)}</p>'
        "<p>Built by <code>python -m src.site.build_site</code> from the saved files under "
        f"<code>reports/</code>, code version {commit}. Static prototype (D-56); it works "
        "offline and loads nothing from outside this file.</p></footer>\n</body>\n</html>\n")


def build(root: Path = ROOT, content: Path = CONTENT) -> str:
    text = content.read_text(encoding="utf-8")
    values = ph.resolve_all(content_keys(text), root)
    return render(parse(text, values, root), root)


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
