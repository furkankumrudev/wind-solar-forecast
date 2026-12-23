"""The charts of the site in its own type and colours (docs/SITE_DESIGN.md, D-58).

The charts are the Altair charts of src/app/dashboard_charts.py. This layer changes only how the
site draws them; the dashboard's own output does not change:

- Literata, the font of the page, for every label. vl-convert measures the labels with a static
  instance of the embedded subset (src/site/fonts/, regular weight at optical size 12), and the
  SVG is inlined in the page, where the browser draws it with the page's @font-face;
- axes, ticks and legend titles in graphite, grid lines pale, no frame around the plot;
- the dark grey of the intervals in ink, the red zero line of the five results in graphite;
- in the five results (rows named 'Wind: ...' and 'Solar: ...'), the solar rows in ochre;
- legend keys 'group, period' instead of 'group · period';
- two sizes: one for the figure column of wide screens and one for phones, where long row labels
  break into two lines and the legend has one column. Each is fitted to its width.

τ̂ in chart text: an italic τ, then a spacing circumflex (U+02C6) moved back over it, then the pen
moved forward so the text after it starts where Vega measured it (after a regular τ). The shifts
are computed from the glyph metrics of the embedded font (hat_shifts).
"""

from __future__ import annotations

import atexit
import copy
import html
import json
import math
import re
import shutil
import tempfile
from collections.abc import Callable
from functools import cache
from pathlib import Path

import altair as alt
import vl_convert as vlc

FONT_DIR = Path(__file__).with_name("fonts")
FONT_FILES = {"normal": "literata-roman.woff2", "italic": "literata-italic.woff2"}
FONT = "Literata"
VL_VERSION = ".".join(alt.SCHEMA_VERSION.lstrip("v").split(".")[:2])  # e.g. '6.4'

# colour tokens of the site (docs/SITE_DESIGN.md); the charts' other categorical colours stay
PAPER, INK, GRAPHITE = "#ffffff", "#000000", "#636363"
FORECAST, BAND, RULE, SOLAR = "#2171b5", "#deebf7", "#238b45", "#a6761d"
GRID = "#ebebeb"
RECOLOR = {"#252525": INK,  # intervals of the five results
           "#cb181d": GRAPHITE}  # their zero line
SOLAR_ROW = "indexof(datum.row, 'Solar') === 0"

HAT = "τ̂"  # τ with a combining circumflex (U+0302)
HAT_PLAIN = "τ-hat"  # in attribute values (aria labels of the marks)


@cache
def _font(style: str):  # -> fontTools.ttLib.TTFont
    from fontTools.ttLib import TTFont  # reading WOFF2 needs brotli (requirements.txt)

    return TTFont(FONT_DIR / FONT_FILES[style])


def glyph_metrics(style: str, char: str) -> tuple[float, float, float, float]:
    """(advance, left, right, bottom) of a glyph in em, at the default instance."""
    from fontTools.pens.boundsPen import BoundsPen

    font = _font(style)
    glyphs = font.getGlyphSet()
    name = font.getBestCmap()[ord(char)]
    pen = BoundsPen(glyphs)
    glyphs[name].draw(pen)
    upm = font["head"].unitsPerEm
    if pen.bounds is None:  # a glyph without outline (a space)
        return glyphs[name].width / upm, 0.0, 0.0, 0.0
    x0, y0, x1, _ = pen.bounds
    return glyphs[name].width / upm, x0 / upm, x1 / upm, y0 / upm


def italic_slope() -> float:
    """Horizontal run per unit of height of the italic (tan of the italic angle)."""
    return math.tan(math.radians(-_font("italic")["post"].italicAngle))


@cache
def hat_shifts() -> tuple[float, float]:
    """(back, forward) in em: after an italic τ, the circumflex is moved back so that its foot
    stands over the top of the slanted τ; after it, the pen moves to where a regular τ would
    have ended. back + advance of ˆ + forward = advance of regular τ − advance of italic τ."""
    tau_adv_r = glyph_metrics("normal", "τ")[0]
    tau_adv, tau_l, tau_r, _ = glyph_metrics("italic", "τ")
    hat_adv, hat_l, hat_r, hat_bottom = glyph_metrics("italic", "ˆ")
    slope = italic_slope()
    x_height = _font("italic")["OS/2"].sxHeight / _font("italic")["head"].unitsPerEm
    # centre of each glyph at a given height, following the slant
    tau_top = (tau_l + tau_r) / 2 + slope * (x_height / 2)
    hat_foot = (hat_l + hat_r) / 2 - slope * (hat_bottom - x_height) / 2
    back = tau_top - hat_foot - tau_adv
    forward = tau_adv_r - tau_adv - back - hat_adv
    return round(back, 3), round(forward, 3)


@cache
def register_fonts() -> Path:
    """Static instances of the embedded Literata (regular 400 and italic, optical size 12) in a
    temporary folder registered with vl-convert, so that labels are measured in the page font."""
    from fontTools.varLib import instancer

    folder = Path(tempfile.mkdtemp(prefix="site-fonts-"))
    atexit.register(shutil.rmtree, folder, True)
    for style, name in FONT_FILES.items():
        font = copy.deepcopy(_font(style))
        axes = {a.axisTag: a for a in font["fvar"].axes}
        limits = {"opsz": 12.0, **({"wght": 400.0} if "wght" in axes else {})}
        static = instancer.instantiateVariableFont(font, limits)
        static.flavor = None
        static.save(folder / name.replace(".woff2", ".ttf"))
    vlc.register_font_directory(str(folder))
    return folder


def _recolor(node: object) -> object:
    if isinstance(node, dict):
        return {k: _recolor(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_recolor(v) for v in node]
    if isinstance(node, str) and node.lower() in RECOLOR:
        return RECOLOR[node.lower()]
    return node


def _layers(spec: dict) -> list[dict]:
    return spec.get("layer", [spec])


LEGEND_LABEL = "replace(datum.label, ' · ', ', ')"
ROW_PX = 52  # height of a row of an interval chart on phones, with its label above
# rows of more than LONG characters break (on phones) after the first ': ', else before the
# first ' (', else after the first ', '
LONG = 20


def _split_at(sep: str, joined: str, rest: str) -> str:
    return (f"indexof(datum.label, '{sep}') > 0 ? "
            f"split(replace(datum.label, '{sep}', '{joined}'), '|') : {rest}")


SPLIT_LABEL = (f"length(datum.label) > {LONG} ? ("
               + _split_at(": ", ":|", _split_at(" (", "|(", _split_at(", ", ",|", "datum.label")))
               + ") : datum.label")


def _row_labels(spec: dict) -> None:
    """Two-line labels on the band (row) axis of bar and interval charts."""
    for layer in _layers(spec):
        y = layer.get("encoding", {}).get("y")
        if isinstance(y, dict) and y.get("type") == "nominal":
            axis = y.setdefault("axis", {})
            axis["labelExpr"] = SPLIT_LABEL
            axis["labelLimit"] = 260


def _is_interval(layer: dict) -> bool:
    mark = layer["mark"]
    return (mark["type"] if isinstance(mark, dict) else mark) == "rule" and (
        "x2" in layer.get("encoding", {}))


def _labels_above(spec: dict) -> None:
    """Interval charts on phones: each row label stands above its intervals, which then have
    the full width."""
    rows = 0
    for layer in _layers(spec):
        y = layer.get("encoding", {}).get("y")
        if isinstance(y, dict) and y.get("type") == "nominal":
            rows = max(rows, len(y["sort"]))
            y["scale"] = {**y.get("scale", {}), "paddingInner": 0.52, "paddingOuter": 0.42}
            y["axis"] = {**y.get("axis", {}), "labelAlign": "left", "labelPadding": 0,
                         "labelOffset": -ROW_PX / 2 + 5, "labelLimit": 350, "ticks": False,
                         "domain": False}
    spec["height"] = ROW_PX * rows


def _legend_keys(node: object) -> None:
    """'group, period' in the legend labels of every encoding that has a legend."""
    if isinstance(node, dict):
        legend = node.get("legend")
        if isinstance(legend, dict):
            legend["labelExpr"] = LEGEND_LABEL
        for v in node.values():
            _legend_keys(v)
    elif isinstance(node, list):
        for v in node:
            _legend_keys(v)


def _no_legends(node: object) -> None:
    """No legend on any encoding (an encoding with its own legend ignores the config)."""
    if isinstance(node, dict):
        if "legend" in node:
            node["legend"] = None
        for v in node.values():
            _no_legends(v)
    elif isinstance(node, list):
        for v in node:
            _no_legends(v)


def _solar_rows(spec: dict) -> None:
    """The five results: the marks of the solar rows in ochre, the others in ink."""
    for layer in _layers(spec)[1:]:  # layer 0 is the zero line
        mark = layer["mark"]
        if isinstance(mark, dict) and mark.get("color") == INK:
            layer.setdefault("encoding", {})["color"] = {
                "condition": {"test": SOLAR_ROW, "value": SOLAR}, "value": INK}


def config(size: int, narrow: bool, columns: int | None = None) -> dict:
    text = {"labelFont": FONT, "titleFont": FONT, "labelFontSize": size, "titleFontSize": size,
            "titleFontWeight": "normal"}
    return {
        "font": FONT,
        "background": PAPER,
        "view": {"stroke": None},
        "axis": {**text, "labelColor": GRAPHITE, "titleColor": GRAPHITE, "domainColor": GRAPHITE,
                 "tickColor": GRAPHITE, "gridColor": GRID, "titlePadding": 8,
                 # labels closer than 6 px are thinned out (every other one is hidden)
                 "labelSeparation": 6},
        # phones: fewer ticks on the horizontal axis, so its labels do not crowd
        # and labels of a discrete axis stay level, thinned out like the others
        **({"axisX": {"tickCount": 4, "labelAngle": 0, "labelOverlap": True}} if narrow
           else {}),
        "legend": {**text, "orient": "bottom", "direction": "vertical",
                   "columns": columns or (1 if narrow else 2), "columnPadding": 24,
                   "rowPadding": 4,
                   "labelColor": INK, "titleColor": GRAPHITE,
                   "labelLimit": 330 if narrow else 320, "titleLimit": 330,
                   "labelExpr": LEGEND_LABEL},
        "text": {"font": FONT},
    }


def spec(chart: alt.TopLevelMixin, width: int, narrow: bool = False,
         solar_rows: bool = False, columns: int | None = None, legend: bool = True,
         aria: bool = True, y_domain: tuple[float, float] | None = None) -> dict:
    """Vega-Lite spec of a dashboard chart at a plot width, in the site's type and colours
    (`columns`: of the legend; default two, one on phones; `legend=False`: no legend, for small
    multiples that share one key; `aria=False`: no accessible label on each mark, for charts
    whose marks need none: the chart's own label and its table carry the data; `y_domain`: the
    vertical scale, shared by small multiples)."""
    d = _recolor(chart.properties(width=width).to_dict())
    d.pop("config", None)
    d["config"] = config(12 if narrow else 13, narrow, columns)
    if not legend:
        _no_legends(d)
    if not aria:
        d["config"]["aria"] = False
    if y_domain is not None:
        for layer in _layers(d):
            y = layer.get("encoding", {}).get("y")
            if isinstance(y, dict) and "field" in y:
                y["scale"] = {**y.get("scale", {}), "domain": list(y_domain), "nice": False}
    _legend_keys(d)
    if any(_is_interval(layer) for layer in _layers(d)):
        # a scale on both sides of zero: its first and last label stand under their tick
        d["config"]["axis"]["labelFlush"] = False
        if narrow:
            _labels_above(d)
    elif narrow:
        _row_labels(d)
    if solar_rows:
        _solar_rows(d)
    return d


def legend_key(chart: alt.TopLevelMixin) -> tuple[str, list[tuple[str, str, list[int]]]]:
    """Title and entries (label, colour, dash) of the one legend of a chart whose colour and
    line style share a field (src/app/dashboard_charts._keyed_lines), in the site's colours:
    the key that small multiples drawn without legends share."""
    for layer in _layers(spec(chart, 100)):
        enc = layer.get("encoding", {})
        color, dash = enc.get("color", {}), enc.get("strokeDash", {})
        if "scale" in color and "scale" in dash:
            labels = [str(k).replace(" · ", ", ") for k in color["scale"]["domain"]]
            if dash["scale"]["domain"] != color["scale"]["domain"]:
                raise ValueError("colour and line style have different keys")
            return color.get("title", ""), list(zip(labels, color["scale"]["range"],
                                                    dash["scale"]["range"], strict=True))
    raise ValueError("no keyed legend in the chart")


def svg_size(svg: str) -> tuple[int, int]:
    m = re.search(r'<svg[^>]*\swidth="(\d+(?:\.\d+)?)"[^>]*\sheight="(\d+(?:\.\d+)?)"', svg)
    if not m:
        raise ValueError("SVG without width and height")
    return round(float(m.group(1))), round(float(m.group(2)))


def render(d: dict) -> str:
    register_fonts()
    svg = vlc.vegalite_to_svg(json.dumps(d), vl_version=VL_VERSION)
    if re.search(r"(?:href|src)\s*=\s*[\"']https?:|@import|@font-face|url\(\s*['\"]?https?:",
                 svg):
        raise ValueError("chart SVG refers to an outside resource")
    return _lean(_short_numbers(svg))


# Inside an SVG with role="img" (theme.inline) the parts are not read out one by one, so these
# attributes and empty paths only add bytes; the labels of the marks (aria-label) stay.
INERT = re.compile(r' (?:aria-hidden="true"|pointer-events="none"|opacity="1"|'
                   r'role="graphics-(?:object|symbol)"|aria-roledescription="[^"]*")')
EMPTY_PATH = re.compile(r'<path class="(?:background|foreground)"(?: aria-hidden="true")? '
                        r'd="(?:M0,0h0v0h0Z)?"(?: pointer-events="none")?(?: display="none")?/>')


def _lean(svg: str) -> str:
    return INERT.sub("", EMPTY_PATH.sub("", svg))


def _short_numbers(svg: str) -> str:
    """Coordinates in path data and transforms with at most two decimals (Vega writes up to
    sixteen; a hundredth of a pixel is not visible)."""
    def cut(m: re.Match[str]) -> str:
        return m.group(1) + re.sub(r"(\d+\.\d{2})\d+", r"\1", m.group(2)) + m.group(3)
    return re.sub(r'(\s(?:d|transform)=")([^"]*)(")', cut, svg)


def fitted_svg(chart: alt.TopLevelMixin, target: int, narrow: bool = False,
               solar_rows: bool = False, legend: bool = True, aria: bool = True,
               y_domain: tuple[float, float] | None = None) -> str:
    """SVG of the chart whose total width (plot, labels, legend) is at most `target` px and as
    close to it as the layout allows: drawn once at a guess, then at the plot width that the
    first drawing gives. A legend in two columns that is wider than `target` by itself is
    set in one column."""
    for columns in (None, 1):
        guess = target - 220
        svg = render(spec(chart, guess, narrow, solar_rows, columns, legend, aria, y_domain))
        for _ in range(8):
            w, _h = svg_size(svg)
            if target - 4 <= w <= target:
                break
            guess = max(80, guess + target - w - (1 if w > target else 0))
            svg = render(spec(chart, guess, narrow, solar_rows, columns, legend, aria,
                              y_domain))
        if svg_size(svg)[0] <= target:
            return svg
    raise ValueError(f"chart is {svg_size(svg)[0]} px wide, more than {target}")


def picture(chart: alt.TopLevelMixin, width: int, height: int,
            solar_rows: bool = False) -> str:
    """A chart as a small picture: its marks alone, without axes, grid, labels and legend."""
    margin = 3
    d = spec(chart, width - 2 * margin, solar_rows=solar_rows, legend=False, aria=False)
    d["height"], d["padding"], d["autosize"] = height - 2 * margin, margin, {"type": "none"}
    for layer in _layers(d):
        for name in ("x", "y"):
            channel = layer.get("encoding", {}).get(name)
            if isinstance(channel, dict) and "field" in channel:
                channel["axis"] = None
    return render(d)


def hats(svg: str) -> str:
    """τ̂ in the text of a chart SVG as an italic τ with a positioned circumflex; in attribute
    values (aria labels of the marks) as 'τ-hat'."""
    back, forward = hat_shifts()

    def text(m: re.Match[str]) -> str:
        first, *rest = m.group(1).split(HAT)
        out = first
        for part in rest:
            out += (f'<tspan font-style="italic">τ</tspan><tspan font-style="italic" '
                    f'dx="{back}em">ˆ</tspan><tspan dx="{forward}em">{part}</tspan>')
        return ">" + out + "<"

    svg = re.sub(r">([^<]*" + HAT + r"[^<]*)<", text, svg)
    return svg.replace(HAT, HAT_PLAIN)


MARKS = re.compile(r'(<g class="mark-([\w-]+) role-mark[^>]*>)(.*?)(</g>)', re.DOTALL)
LABEL = re.compile(r' aria-label="([^"]*)"')


def mark_labels(svg: str, say: Callable[[dict[str, str]], tuple[str, str]]) -> str:
    """The label Vega writes on every mark ('field: value; field: value') as a short text, which
    the page shows under the pointer and by which it finds the marks of a takeaway. `say` gives
    the name and the value of a mark; a line holds many values and keeps its name only, a
    reference line gets no label."""
    def group(m: re.Match[str]) -> str:
        def label(a: re.Match[str]) -> str:
            fields = dict(part.split(": ", 1) for part in html.unescape(a.group(1)).split("; "))
            if "v" in fields:
                return ""
            name, value = say(fields)
            text = name if m.group(2) == "line" else f"{name}: {value}"
            return f' aria-label="{html.escape(text)}"'
        return m.group(1) + LABEL.sub(label, m.group(3)) + m.group(4)
    return MARKS.sub(group, svg)


def inline(svg: str, prefix: str, cls: str, label: str) -> str:
    """The SVG made ready to sit in the page: ids and their references prefixed (one page holds
    many charts), the namespaces dropped (not needed in HTML), a class, and role="img" with
    `label` (escaped) as its accessible name."""
    ids = re.findall(r'\sid="([^"]+)"', svg)
    for i in ids:
        svg = (svg.replace(f'id="{i}"', f'id="{prefix}-{i}"')
               .replace(f"url(#{i})", f"url(#{prefix}-{i})")
               .replace(f'href="#{i}"', f'href="#{prefix}-{i}"'))
    if "xlink:" not in svg.replace('xmlns:xlink="http://www.w3.org/1999/xlink"', ""):
        svg = svg.replace(' xmlns:xlink="http://www.w3.org/1999/xlink"', "")
    svg = svg.replace(' xmlns="http://www.w3.org/2000/svg"', "", 1)
    svg, n = re.subn(r'^<svg([^>]*?) class="marks"',
                     lambda m: (f'<svg{m.group(1)} class="marks {cls}" role="img" '
                                f'aria-label="{label}" focusable="false"'), svg, count=1)
    if n != 1:
        raise ValueError("chart SVG does not start with <svg ... class=\"marks\">")
    return svg
