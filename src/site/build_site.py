"""Static project site (D-56, D-57, D-58): one self-contained HTML file for the CD, opened by
double click, without internet.

    python -m src.site.build_site            # writes reports/site/index.html

Structure (D-58, docs/SITE_DESIGN.md): one story page (#/) that opens with the figure of one wind
hour (src/site/hero.py) and runs through chapters 1–8, and two reference views: Data (#/data:
every chart with its table, sources and CSV, and the files read with their rows) and About
(#/about). A small inline script shows one view at a time from the address hash; #/story/<id>,
#/data/<id> and #/about/<id> open a view at an element, and the routes of D-57 (#/home,
#/problem, #/forecasts, #/results and #/<route>/<id>) still lead to the same text. Without the
script every view is shown, one under the other.

On screens of 900 px and more, the figure of a chapter stays in view (position: sticky) while
its text moves on; when the takeaway reaches the middle of the window, the marks it speaks about
stay and the others are dimmed (IntersectionObserver). The marks are found by the labels Vega
writes into the SVG, so nothing is added to the numbers. Below 900 px the figures sit in the
text.

The text is src/site/content.md: '=== route | Label' starts a view; every {group.name}
placeholder in it is read from a saved CSV under reports/ by src/site/placeholders.py. The
charts are the Altair charts of src/app/dashboard_charts.py on the tables of
src/app/dashboard_data.py and src/app/dashboard_story.py, drawn by src/site/chart_theme.py in the
site's font and colours and inlined as SVG (a version for wide screens and one for phones). Each
chart has a short title (the 'Title: ' line under its marker in content.md), the tabs
Chart | Table | Sources | Download CSV (the CSV is embedded as a data URI) and a takeaway built
from the saved files. A chart with a 'Solar title: ' line also has its solar version, and a
Wind | Solar switch shows one of the two; a '[TAKEAWAY SOLAR] ' block after its takeaway is the
takeaway of the solar version, shown with it (without one, the takeaway is shared and names both
cases).

τ̂ (τ with a combining circumflex, U+0302) is drawn so that the hat cannot drift onto the next
character: as MathML in the page text, as a circumflex placed over an italic τ in the chart
labels, and as 'τ-hat' in attribute values, which cannot hold markup.

Nothing is fitted or forecast and nothing of 2026 is computed: only files under reports/ are read
(and the git HEAD for the code version). The output depends only on these files and the code, so
two builds give the same bytes. No script, stylesheet, font or image is loaded from outside the
file: the font (Literata, SIL OFL 1.1, src/site/fonts/) is embedded, the scripts are inline.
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

from src.app import dashboard_charts as ch
from src.app import dashboard_data as dd
from src.app import dashboard_story as story
from src.site import chart_theme as theme
from src.site import hero
from src.site import more_results as mr
from src.site import placeholders as ph

ROOT = dd.ROOT
CONTENT = Path(__file__).with_name("content.md")
OUT = Path("reports/site/index.html")
PLACEHOLDER = re.compile(r"\{([a-z0-9_]+\.[a-z0-9_]+)\}")
FIG_WIDTH = 640  # chart SVG in the figure column of a 1280 px window (columns 6-12)
NARROW_WIDTH = 360  # chart SVG on phones (below 560 px)
SMALL_WIDTH = 308  # small multiples of the Data view: two side by side in 640 px
P25, P26 = dd.PERIODS[2025], dd.PERIODS[2026]
CASE_LABELS = {"wind": "Wind", "solar": "Solar", "both": "Wind and solar"}
VIEWS = ("story", "data", "about")
# routes of the multi-page site (D-57) -> number of the story chapter they lead to (0: the top)
ALIASES = {"home": 0, "problem": 1, "forecasts": 3, "results": 5}
STATUS = ("pre-registered test", "post-hoc")  # set in italic where they qualify a claim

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
    solar_rows: bool = False  # rows named 'Solar: ...' drawn in ochre (chart_theme)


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


def hour_chart(curves: pd.DataFrame, paths: pd.DataFrame,
               mwh_range: tuple[float, float]) -> alt.LayerChart:
    """The one-hour chart of the dashboard (src/app/dashboard_charts.hour_chart, same data and
    colours) turned the way of the hero: quantile level τ across, generation up. The guide of a
    bid then rises from the τ axis to the curve and runs left to the bid; realized generation
    is a horizontal line. The dashboard keeps its own orientation."""
    names = list(dict.fromkeys(curves["series"])) + list(dict.fromkeys(paths["series"]))
    color = alt.Color("series:N", title="Series", sort=names,
                      scale=alt.Scale(domain=names, range=[ch.series_color(n) for n in names]),
                      legend=alt.Legend(**ch.STROKE_LEGEND))
    x = alt.X("level:Q", title="Quantile level τ (share of outcomes below)",
              scale=alt.Scale(domain=[0, 1]))
    y = alt.Y("mwh:Q", title="Generation (MWh)",
              scale=alt.Scale(domain=list(mwh_range), nice=False))
    curve = alt.Chart(curves).mark_line(point=True, strokeWidth=2).encode(
        x=x, y=y, color=color, detail="series:N", order="level:Q",
        tooltip=["series:N", alt.Tooltip("level:Q", format=".2f"),
                 alt.Tooltip("mwh:Q", format=",.1f")])
    guide = alt.Chart(paths).mark_line(strokeWidth=2.5).encode(
        x=x, y=y, color=color, detail="series:N", order="order:Q",
        tooltip=["series:N", alt.Tooltip("level:Q", format=".3f"),
                 alt.Tooltip("mwh:Q", format=",.1f")])
    return alt.layer(curve, guide).properties(height=380)


def worked_hour_block(root: Path) -> Block:
    fan, dec = dd.read_case("wind", root)
    worked = dd.read_worked_example(root)
    step = story.hour_step(fan, dec, dd.WORKED_HOUR, "wind", worked)
    curves, paths, mwh_range = story.hour_curves(fan, step)
    bids = pd.DataFrame({
        "series": [dd.ARM_NAMES["median_uncal"], dd.ARM_NAMES[step.tau_arm], dd.REALIZED],
        "level": [0.5, step.tau_hat, np.nan],
        "mwh": [step.bid_point, step.bid_rule, step.y],
        "cost_tl": [step.cost_point, step.cost_rule, np.nan]})
    table = pd.concat([bids, curves.assign(cost_tl=np.nan)], ignore_index=True)
    table.insert(0, "hour", dd.hour_text(dd.WORKED_HOUR))
    return Block(
        key="worked_hour", chart=hour_chart(curves, paths, mwh_range), table=table,
        formats={"level": TAU, "mwh": MWH, "cost_tl": TL2},
        sources=[(f"{HOURLY_FILES['fan'].as_posix()}: the 19 calibrated and uncalibrated "
                  "quantiles of the hour"),
                 (f"{HOURLY_FILES['decision'].as_posix()}: realized generation, τ̂, bids and "
                  "imbalance cost of the hour"),
                 f"{dd.WORKED_EXAMPLE.as_posix()}: the worked example ({dd.WORKED_LABEL})",
                 ("Chart: src/site/build_site.hour_chart (the dashboard's one-hour chart with "
                  "τ across and generation up, as in the figure at the top) on "
                  "src/app/dashboard_story.hour_curves (the bids are read off the curve by "
                  "linear interpolation, as in the decision simulation)")],
        note=(f"{P25}, wind, LightGBM B; {dd.WORKED_LABEL}. Blue curves: the 19 forecast "
              "quantiles of the hour (dark: calibrated, light: uncalibrated). Grey path: from "
              "0.5 up to the uncalibrated curve and across to the point-forecast bid; green "
              "path: from τ̂ up to the calibrated curve and across to our rule's bid. Black "
              "line: realized generation."),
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
        formats={"hours": INT, "pinball_mwh": MWH},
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
        formats=dict.fromkeys(pct_cols, PCT2), solar_rows=True,
        sources=[(f"{dd.COMPARISONS.as_posix()}: the five main comparisons of the test plan "
                  "(LightGBM)"),
                 ("Chart: src/app/dashboard_charts.interval_chart on "
                  "src/app/dashboard_story.main_comparisons")],
        # the zero line is thin and runs under the intervals, so the note does not name its color
        note=("Dot: estimate of the cost reduction. Thick bar: 95% interval with 1-day blocks; "
              f"thin line: 7-day blocks. Solid: {P26}; pale: {P25}. Right of the vertical line "
              "at zero: the first-named bid or track cost less. Solar rows in ochre."),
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
    dd.SENSITIVITY: ("The sensitivity analyses of the test plan (τ window, weather run, solar "
                     "daytime threshold): cost reduction of our rule with 95% intervals, for "
                     "2025 and 2026."),
    dd.MONTHLY_COVERAGE: ("Coverage of the 80% and 90% ranges and pinball loss of every "
                          "method, by case and month, for 2025 and 2026."),
    dd.FROZEN_WINDOWS[2025]: "Calibration window of each model, as applied in 2025.",
    dd.FROZEN_WINDOWS[2026]: "Calibration window of each model, as frozen for the 2026 test.",
    dd.TAU_BY_HOUR[2025]: "Mean estimated τ̂ and mean realized τ* by delivery hour and case, 2025.",
    dd.TAU_BY_HOUR[2026]: "Mean estimated τ̂ and mean realized τ* by delivery hour and case, 2026.",
}
for _name, _note in mr.POSTHOC_NOTES.items():  # the post-hoc tables of the Data view
    FILE_NOTES.setdefault(dd.POSTHOC_DIR / _name, f"Post-hoc: {_note}")


# ---------------------------------------------------------------- rendering of charts

HAT = theme.HAT  # τ̂: tau with a combining circumflex
# MathML in the font of the text: an italic τ (class sym; mathvariant="normal" keeps the letter
# itself, not the mathematical italic τ of another font) under a spacing circumflex (U+02C6)
# that does not stretch: '<mo>^</mo>' is drawn as a tall arrow-like hat in Edge.
HAT_MATHML = ('<math class="hat"><mover accent="true"><mi mathvariant="normal" class="sym">τ</mi>'
              '<mo stretchy="false">ˆ</mo></mover></math>')
HAT_PLAIN = theme.HAT_PLAIN  # in attribute values, which cannot hold markup


def chart_svgs(block: Block) -> tuple[str, str]:
    """The chart of a block for wide screens and for phones, τ̂ placed (chart_theme)."""
    return (theme.hats(theme.fitted_svg(block.chart, FIG_WIDTH, solar_rows=block.solar_rows)),
            theme.hats(theme.fitted_svg(block.chart, NARROW_WIDTH, narrow=True,
                                        solar_rows=block.solar_rows)))


def html_hats(page: str) -> str:
    """τ̂ in the page as MathML; in attribute values as 'τ-hat'. The spaces and punctuation
    around it are kept as they are."""
    title = re.search(r"<title>(.*?)</title>", page, flags=re.DOTALL)
    if title and HAT in title.group(1):
        raise ValueError("τ̂ in <title>, which cannot hold MathML")
    page = re.sub(r'(\s[\w:-]+=")([^"]*)(")',
                  lambda m: m.group(1) + m.group(2).replace(HAT, HAT_PLAIN) + m.group(3), page)
    return page.replace(HAT, HAT_MATHML)


svg_size = theme.svg_size


def data_uri(data: bytes, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def csv_bytes(table: pd.DataFrame) -> bytes:
    """CSV of a table with a byte order mark (Excel then reads τ̂ and − correctly)."""
    return ("﻿" + table.to_csv(index=False, lineterminator="\n")).encode("utf-8")


def table_html(table: pd.DataFrame, formats: dict[str, Callable[[object], str]],
               caption: str = "") -> str:
    cap = f"<caption>{caption}</caption>" if caption else ""
    head = "".join(f'<th scope="col">{html.escape(str(c))}</th>' for c in table.columns)
    rows = []
    for rec in table.itertuples(index=False):
        cells = []
        for col, value in zip(table.columns, rec, strict=True):
            fmt = formats.get(col)
            text = fmt(value) if fmt else ("" if pd.isna(value) else str(value))
            cls = ' class="num"' if fmt else ""
            cells.append(f"<td{cls}>{html.escape(text)}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return (f'<div class="table-frame"><div class="table-wrap"><table>{cap}<thead><tr>{head}'
            f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div></div>")


def sources_html(sources: list[str], takeaway_keys: list[str], root: Path) -> str:
    items = [f"<li>{markup(s)}</li>" for s in sources]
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


PERIOD_2026 = f"period: {P26}"


def focus(block: Block, root: Path) -> list[list[str]]:
    """What the takeaway of a chart speaks about, as groups of fragments of the marks' labels
    (a mark stays when its label holds every fragment of a group; the others are dimmed when the
    takeaway is read). Read from the same cells as the takeaway; [] dims nothing."""
    key = block.key
    if key.startswith("pinball_"):
        case = block.case
        cells = ph.read_cells("pinball.lgbm_b_vs_best_baseline_2026" if case == "wind"
                              else "pinball.lgbm_b_vs_best_baseline_solar_2026", root)
        best = min(ph.BASELINES, key=lambda b: float(cells[b]))
        names = [ph.LGBM_B, best]
        if case == "solar" and ph.resolve("pinball.uncal_lower_solar_2026", root):
            names.append("lightgbm_B_uncal")
        return [[f"name: {METHOD_NAMES[n]};", PERIOD_2026] for n in names]
    if key == "comparisons":
        primary = block.table.loc[block.table["technical"].str.startswith("primary"), "row"]
        return [[f"row: {primary.iloc[0]};", PERIOD_2026]]
    if key.startswith(("reliability_", "totals_")):
        return [[PERIOD_2026]]
    return []


@dataclass
class Figure:
    """One chart block placed in the story. `uid` is unique in the page; a block shown twice
    (the solar reliability, in chapters 4 and 7) has one uid per place."""

    uid: str
    block: Block
    title: str  # HTML (the 'Title: ' or 'Solar title: ' line of content.md)
    section: str
    wide: str  # SVG for the figure column
    narrow: str  # SVG for phones
    takeaway_id: str = ""
    takeaway_keys: list[str] = field(default_factory=list)


def block_html(fig: Figure, root: Path) -> str:
    """A chart block: title, then the panel shown (chart with its note, table or sources) and
    under it the line Chart | Table | Sources | Download CSV (radio buttons: no script)."""
    block, uid = fig.block, fig.uid
    label = html.escape(block.alt_text)
    charts = (theme.inline(fig.wide, f"{uid}-w", "chart-wide", label)
              + theme.inline(fig.narrow, f"{uid}-n", "chart-narrow", label))
    takeaway = f' data-takeaway="{fig.takeaway_id}"' if fig.takeaway_id else ""
    return (f'<figure class="block" id="fig-{uid}" data-key="{block.key}" '
            f'data-case="{block.case}"{takeaway}>'
            f"<figcaption>{fig.title}</figcaption>"
            + tabs_html(uid, block.key, block.table,
                        f'{charts}<p class="note">{html.escape(block.note)}</p>',
                        table_html(block.table, block.formats),
                        sources_html(block.sources, fig.takeaway_keys, root))
            + "</figure>")


def tabs_html(uid: str, key: str, table: pd.DataFrame, chart: str | None, table_part: str,
              sources: str) -> str:
    """The panels of a block (chart, table, sources; no chart panel when `chart` is None) and
    under them the line Chart | Table | Sources | Download CSV (radio buttons: no script)."""
    names = ((("chart", "Chart"),) if chart is not None else ()) + (("table", "Table"),
                                                                    ("sources", "Sources"))
    tabs = []
    for i, (name, text) in enumerate(names):
        checked = " checked" if i == 0 else ""
        tabs.append(f'<input type="radio" class="t-{name}" name="tabs-{uid}" '
                    f'id="tab-{uid}-{name}"{checked}><label for="tab-{uid}-{name}">{text}</label>')
    csv = data_uri(csv_bytes(table), "text/csv;charset=utf-8")
    chart_part = f'<div class="panel p-chart">{chart}</div>' if chart is not None else ""
    return (f'<div class="tabs">{"".join(tabs)}'
            f'<a class="tab-link" href="{csv}" download="{key}.csv">Download CSV</a>'
            f'{chart_part}<div class="panel p-table">{table_part}</div>'
            f'<div class="panel p-sources">{sources}</div></div>')


def takeaway_html(body: str, values: dict[str, str], tid: str, case: str, step: int,
                  groups: list[list[str]]) -> str:
    attrs = f' id="{tid}"' if tid else ""
    attrs += f' data-case="{case}"' if case else ""
    attrs += f' data-step="{step}"'
    if groups:
        attrs += f' data-focus="{html.escape(json.dumps(groups, ensure_ascii=False))}"'
    return f'<div class="takeaway"{attrs}><p>{inline(body, values)}</p></div>'


def switch_html(figs: list[Figure]) -> str:
    return case_switch_html([f.block.case for f in figs])


def case_switch_html(cases: list[str]) -> str:
    buttons = "".join(
        f'<button type="button" data-case="{case}" '
        f'aria-pressed="{"true" if i == 0 else "false"}">{CASE_LABELS[case]}</button>'
        for i, case in enumerate(cases))
    return ('<div class="case-switch" role="group" aria-label="Show the wind or the solar '
            f'chart">{buttons}</div>')


# ---------------------------------------------------------------- schematic (no data)

SURPLUS_COLOR, SHORTFALL_COLOR = "#fee391", "#d4b9da"


def schematic_svg() -> str:
    """A made-up generation curve around a flat bid: surplus above the bid, shortfall below.
    No data; the shape is a fixed sum of two sines."""
    w, h, left, right, top, bottom = 640, 250, 40, 620, 16, 196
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
                  'stroke-width="2.5"/>', "Realized"),
        key(left + 110, f'<line x1="{left + 110}" y1="{ly}" x2="{left + 130}" y2="{ly}" '
                        f'stroke="{gray}" stroke-width="2.5" stroke-dasharray="6 4"/>', "Bid"),
        key(left + 180, f'<rect x="{left + 180}" y="{ly - 7}" width="20" height="14" '
                        f'fill="{SURPLUS_COLOR}"/>', "Surplus: above the bid"),
        key(left + 375, f'<rect x="{left + 375}" y="{ly - 7}" width="20" height="14" '
                        f'fill="{SHORTFALL_COLOR}"/>', "Shortfall: below the bid"),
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
        f'<line x1="{left}" y1="{bottom}" x2="{right}" y2="{bottom}" stroke="{theme.GRAPHITE}"/>'
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{bottom}" stroke="{theme.GRAPHITE}"/>'
        f'<text x="{right}" y="{bottom + 18}" text-anchor="end" class="axis-label">Hours of the '
        "delivery day</text>"
        f'<text x="{left - 8}" y="{top + 4}" text-anchor="end" class="axis-label" '
        f'transform="rotate(-90 {left - 8} {top + 4})">Generation</text>'
        f'<text x="{right}" y="{top + 4}" text-anchor="end" class="stamp">'
        "Schematic, no data</text>"
        f"{legend}</svg>")


# ---------------------------------------------------------------- text


def markup(text: str) -> str:
    """Escaped text with `code`, [links](https://...) and links to views of the site
    ([Data](#/data))."""
    out = html.escape(text, quote=False)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    return re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+|#/[^)\s]*)\)", r'<a href="\2">\1</a>', out)


def status(text: str) -> str:
    """The status labels of claims in italic (they are never inside a tag or an attribute)."""
    for label in STATUS:
        text = text.replace(label, f"<i>{label}</i>")
    return text


def inline(text: str, values: dict[str, str]) -> str:
    parts = []
    for i, part in enumerate(PLACEHOLDER.split(text)):
        if i % 2:  # a placeholder key
            parts.append(html.escape(values[part], quote=False))
        else:
            parts.append(markup(part))
    return status("".join(parts))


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
class SchematicRef:
    title: str


@dataclass
class TakeawayRef:
    body: str
    keys: list[str]
    solar_body: str | None = None  # the '[TAKEAWAY SOLAR] ' block after it
    solar_keys: list[str] = field(default_factory=list)


@dataclass
class Marker:
    name: str  # 'HERO', 'CHART INDEX' or 'DATA FILES'


@dataclass
class Section:
    sid: str
    title: str
    parts: list = field(default_factory=list)

    @property
    def number(self) -> str:
        m = re.match(r"(\d+)\.\s", self.title)
        return m.group(1) if m else ""

    @property
    def name(self) -> str:
        return re.sub(r"^\d+\.\s*", "", self.title)


@dataclass
class View:
    route: str
    label: str
    h1: str = ""
    subtitle: str = ""
    note: str = ""
    intro: str = ""
    answer: str = ""
    head: list = field(default_factory=list)  # parts before the first section
    sections: list[Section] = field(default_factory=list)
    html: dict[str, str] = field(default_factory=dict)  # section id -> rendered section


@dataclass
class Site:
    name: str = ""
    views: list[View] = field(default_factory=list)
    footer: list[str] = field(default_factory=list)
    figures: list[Figure] = field(default_factory=list)

    def view(self, route: str) -> View:
        for v in self.views:
            if v.route == route:
                return v
        raise KeyError(f"no view '{route}'")


FIELDS = ("Subtitle", "Note", "Intro", "Answer")


def parse(text: str, values: dict[str, str]) -> Site:
    """Blocks of content.md: 'Site: ', '=== route | Label' (a view; 'footer' is the footer,
    one paragraph per block), '# ', 'Subtitle: ', 'Note: ', 'Intro: ', 'Answer: ', '[HERO]',
    '## ' sections, '- ' lists, '[SCHEMATIC: ...]', '[CHART: ...]', '[TAKEAWAY] ',
    '[TAKEAWAY SOLAR] ', '[CHART INDEX]', '[DATA FILES]', '[MORE RESULTS]' and paragraphs."""
    site = Site()
    view: View | None = None
    in_footer = False
    for raw in re.split(r"\n\s*\n", text.strip()):
        lines = raw.strip().splitlines()
        first = lines[0]
        joined = " ".join(line.strip() for line in lines)
        if m := re.fullmatch(r"=== ([a-z]+)(?: \| (.+))?", first):
            in_footer = m.group(1) == "footer"
            if not in_footer:
                if m.group(1) not in VIEWS:
                    raise ValueError(f"content.md: unknown view '{m.group(1)}'")
                view = View(route=m.group(1), label=(m.group(2) or m.group(1)).strip())
                site.views.append(view)
            continue
        if view is None and not in_footer:
            if first.startswith("Site: "):
                site.name = first[len("Site: "):].strip()
            else:
                raise ValueError(f"content.md: text before the first view: {first}")
            continue
        if in_footer:
            site.footer.append(inline(joined, values))
            continue
        assert view is not None
        target = view.sections[-1].parts if view.sections else view.head
        field_name = first.split(": ", 1)[0]
        if field_name in FIELDS and first.startswith(field_name + ": "):
            setattr(view, field_name.lower(), inline(joined[len(field_name) + 2:], values))
        elif first.startswith("# "):
            view.h1 = inline(first[2:].strip(), values)
        elif first.startswith("## "):
            title = first[3:].strip()
            view.sections.append(Section(slug(title), title))
        elif first.startswith("- "):
            items = "".join(f"<li>{inline(line[2:].strip(), values)}</li>" for line in lines)
            target.append(f"<ul>{items}</ul>")
        elif re.fullmatch(r"\[SCHEMATIC: (.+)\]", first):
            target.append(SchematicRef(block_title(lines, values)))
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
        elif first in ("[HERO]", "[CHART INDEX]", "[DATA FILES]", "[MORE RESULTS]"):
            target.append(Marker(first[1:-1]))
        else:
            target.append(f"<p>{inline(joined, values)}</p>")
    if [v.route for v in site.views] != list(VIEWS):
        raise ValueError(f"content.md: the views must be {VIEWS}")
    return site


# ---------------------------------------------------------------- the story


class Figures:
    """Builds the figures of the story: each block's SVGs are drawn once, every placement gets
    its own uid."""

    def __init__(self, site: Site, root: Path) -> None:
        self.site, self.root = site, root
        self.svgs: dict[str, tuple[str, str]] = {}
        self.used: set[str] = set()

    def __call__(self, key: str, title: str, sid: str) -> Figure:
        block = BLOCKS[key](self.root)
        if key not in self.svgs:
            self.svgs[key] = chart_svgs(block)
        uid, n = key, 1
        while uid in self.used:
            n += 1
            uid = f"{key}_{n}"
        self.used.add(uid)
        fig = Figure(uid, block, title, sid, *self.svgs[key])
        self.site.figures.append(fig)
        return fig


def chapter_html(sec: Section, make: Figures, values: dict[str, str], root: Path) -> str:
    """A chapter of the story: its heading and text steps on the left, its figure (and Wind |
    Solar switch) on the right, the takeaway as the last step. Below 900 px: one column in the
    order of content.md (text, figure, takeaway)."""
    out: list[str] = []
    pending: list[str] = []
    step = 0
    has_switch = has_figure = False

    def flush() -> None:
        nonlocal step
        if pending:
            step += 1
            out.append(f'<div class="step" data-step="{step}">{"".join(pending)}</div>')
            pending.clear()

    parts = sec.parts
    i = 0
    while i < len(parts):
        part = parts[i]
        if isinstance(part, str):
            pending.append(part)
        elif isinstance(part, SchematicRef):
            flush()
            has_figure = True
            out.append('<div class="figure-col"><figure class="block schematic-block">'
                       f"<figcaption>{part.title}</figcaption>{schematic_svg()}</figure></div>")
        elif isinstance(part, ChartRef):
            flush()
            if has_figure:
                raise ValueError(f"chapter '{sec.title}' has more than one figure")
            has_figure = True
            figs = [make(CHARTS[part.desc], part.title, sec.sid)]
            if part.solar_title is not None:
                figs.append(make(SOLAR_CHARTS[part.desc], part.solar_title, sec.sid))
            nxt = parts[i + 1] if i + 1 < len(parts) else None
            tk = nxt if isinstance(nxt, TakeawayRef) else None
            boxes = []
            if tk is not None:
                i += 1
                step += 1
                if tk.solar_body is not None:  # a takeaway per case: it changes with the chart
                    if len(figs) != 2:
                        raise ValueError(f"[TAKEAWAY SOLAR] after [CHART: {part.desc}], which "
                                         "has no solar title")
                    for f, body, keys in zip(figs, (tk.body, tk.solar_body),
                                             (tk.keys, tk.solar_keys), strict=True):
                        f.takeaway_id, f.takeaway_keys = f"tk-{f.uid}", keys
                        boxes.append(takeaway_html(body, values, f.takeaway_id, f.block.case,
                                                   step, focus(f.block, root)))
                else:  # one takeaway for the chart (and its solar version)
                    tid = f"tk-{figs[0].uid}"
                    for f in figs:
                        f.takeaway_id, f.takeaway_keys = tid, tk.keys
                    boxes.append(takeaway_html(tk.body, values, tid, "", step,
                                               focus(figs[0].block, root)))
            has_switch = len(figs) > 1
            col_id = f' id="grp-{figs[0].uid}"' if has_switch else ""
            out.append(f'<div class="figure-col"{col_id}>'
                       + (switch_html(figs) if has_switch else "")
                       + "".join(block_html(f, root) for f in figs) + "</div>")
            out.extend(boxes)
        elif isinstance(part, TakeawayRef):
            raise TypeError(f"chapter '{sec.title}': a takeaway must follow a chart")
        else:
            raise TypeError(f"chapter '{sec.title}': {type(part).__name__} not allowed here")
        i += 1
    flush()
    cls = "chapter" if has_figure else "chapter text-only"
    show = ' data-show="wind"' if has_switch else ""
    num = f'<span class="ch-num">{sec.number}</span>' if sec.number else ""
    return (f'<section class="{cls}" id="{sec.sid}"{show}>'
            f"<h2>{num}{html.escape(sec.name)}</h2>{''.join(out)}</section>")


# ---------------------------------------------------------------- Data and About


def file_rows(path: Path, root: Path) -> int:
    return len(dd.read_report(path, root))


def path_html(path: Path) -> str:
    return re.sub(r"([/_])", r"\1<wbr>", html.escape(path.as_posix()))


def chart_index_html(site: Site, root: Path) -> str:
    """Data view: every chart of the story by chapter, one row each: its title (opens the
    block in a dialog; without the script, the link goes to it in the story), what it shows,
    the files it is read from with their rows, and its CSV."""
    story_view = site.view("story")
    number = {sec.sid: sec.number for sec in story_view.sections}
    first: dict[str, Figure] = {}  # block key -> its first place in the story
    out = []
    for sec in story_view.sections:
        figs = [f for f in site.figures if f.section == sec.sid]
        if not figs:
            continue
        rows = []
        for f in figs:
            files = "".join(f"<li><code>{path_html(p)}</code> "
                            f'<span class="rows">{file_rows(p, root):,} rows</span></li>'
                            for p in f.block.files)
            csv = data_uri(csv_bytes(f.block.table), "text/csv;charset=utf-8")
            earlier = first.setdefault(f.block.key, f)
            also = ("" if earlier is f else
                    f'<p class="ix-also">Also in <a href="#/story/fig-{earlier.uid}">section '
                    f"{number[earlier.section]}</a>.</p>")
            rows.append(
                f'<li class="ix-row" data-case="{f.block.case}">'
                f'<p class="ix-title"><a href="#/story/fig-{f.uid}" data-open="{f.uid}">'
                f"{f.title}</a></p>"
                f'<p class="ix-text">{html.escape(f.block.alt_text)}. '
                f"{CASE_LABELS[f.block.case]}.</p>{also}"
                f'<ul class="ix-files">{files}</ul>'
                f'<p class="ix-csv"><a href="{csv}" download="{f.block.key}.csv">'
                "Download CSV</a></p></li>")
        out.append(f'<h3><span class="ch-num">{sec.number}</span>{html.escape(sec.name)}</h3>'
                   f'<ul class="index">{"".join(rows)}</ul>')
    return "".join(out)


def used_files(site: Site, keys: list[str], more: list[mr.Entry]) -> list[Path]:
    files = {p for f in site.figures for p in f.block.files}
    files |= {c.file for k in keys for c in ph.PLACEHOLDERS[k].cells.values()}
    files |= set(mr.files(more))
    return sorted(files, key=lambda p: p.as_posix())


def data_files_html(site: Site, keys: list[str], more: list[mr.Entry], root: Path) -> str:
    """Data view: every file under reports/ the site reads, what it holds and its rows."""
    rows = []
    for path in used_files(site, keys, more):
        if path not in FILE_NOTES:
            raise KeyError(f"{path.as_posix()} has no description in FILE_NOTES")
        rows.append(f"<tr><td><code>{path_html(path)}</code></td>"
                    f"<td>{html.escape(FILE_NOTES[path])}</td>"
                    f'<td class="num">{file_rows(path, root):,}</td></tr>')
    return ('<div class="table-frame"><div class="table-wrap files"><table><thead><tr>'
            '<th scope="col">File</th>'
            '<th scope="col">Contents</th><th scope="col" class="num">Rows</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div></div>')


def panel_html(item: mr.Item, uid: str, label: str) -> str:
    """The charts of a More results item: each panel with its title (if any), drawn for the
    wide column and for phones, or once as a small multiple; then the note."""
    out = []
    for i, panel in enumerate(item.panels):
        name = html.escape(f"{label}: {panel.title}" if panel.title else label)
        if panel.small:
            svgs = theme.inline(theme.hats(theme.fitted_svg(panel.chart, SMALL_WIDTH,
                                                            narrow=True, legend=False,
                                                            aria=False,
                                                            y_domain=panel.y_domain)),
                                f"{uid}-p{i}", "chart-panel", name)
        else:
            wide = theme.fitted_svg(panel.chart, FIG_WIDTH, solar_rows=item.solar_rows,
                                    aria=False)
            narrow = theme.fitted_svg(panel.chart, NARROW_WIDTH, narrow=True,
                                      solar_rows=item.solar_rows, aria=False)
            svgs = (theme.inline(theme.hats(wide), f"{uid}-p{i}-w", "chart-wide", name)
                    + theme.inline(theme.hats(narrow), f"{uid}-p{i}-n", "chart-narrow", name))
        title = (f'<p class="pan-title">{html.escape(panel.title)}</p>' if panel.title
                 else "")
        out.append(f'<div class="pan">{title}{svgs}</div>')
    small = all(p.small for p in item.panels)
    if small and len({repr(theme.legend_key(p.chart)) for p in item.panels}) != 1:
        raise ValueError(f"{item.key}: the small multiples have different keys")
    key = key_html(item.panels[0].chart) if small else ""
    return (f'{key}<div class="panels{" small" if small else ""}">{"".join(out)}</div>'
            f'<p class="note">{html.escape(item.note)}</p>')


def key_html(chart: alt.TopLevelMixin) -> str:
    """The legend that small multiples share: a line sample in the colour and dash of each
    key, read from the chart's own scales."""
    title, entries = theme.legend_key(chart)
    items = "".join(
        f'<li><svg class="swatch" width="28" height="10" aria-hidden="true">'
        f'<line x1="0" y1="5" x2="28" y2="5" stroke="{color}" stroke-width="2" '
        f'stroke-dasharray="{" ".join(map(str, dash))}"/></svg>'
        f"<span>{html.escape(label)}</span></li>"
        for label, color, dash in entries)
    return (f'<div class="key"><p class="key-title">{html.escape(title)}</p>'
            f'<ul>{items}</ul></div>')


def more_item_html(entry: mr.Entry, item: mr.Item, root: Path) -> str:
    uid = f"res-{item.key}"
    label = entry.text.rstrip(".") + ("" if item.case == "both"
                                      else f" {CASE_LABELS[item.case]}.")
    caption = status(html.escape(item.label)) if item.label else ""
    table = table_html(item.table, item.formats, caption)
    chart = panel_html(item, uid, label) if item.panels else None
    if chart is None:
        table += f'<p class="note">{html.escape(item.note)}</p>'
    return (f'<figure class="block result" id="{uid}" data-key="{item.key}" '
            f'data-case="{item.case}" aria-labelledby="more-{entry.key}-h">'
            + tabs_html(uid, item.key, item.table, chart, table,
                        sources_html(item.sources, [], root))
            + "</figure>")


GROUPS = {  # group of a More results entry -> (heading level of the entry, heading of the group)
    "": (3, None),
    "posthoc": (4, (3, "more-posthoc",
                    f"Post-hoc diagnostics ({status(html.escape(mr.POSTHOC))})")),
    "checks": (5, (4, "more-checks", "Checks of recomputed numbers")),
}


def more_html(entries: list[mr.Entry], root: Path) -> str:
    """Data view, More results: one closed entry each (<details>): its title and what it shows
    are the summary; opened, a Wind | Solar switch when it has a wind and a solar item, then
    the blocks. The post-hoc tables last, under their label: the diagnostics, then the checks
    of the recomputed numbers under their own heading."""
    out, seen = [], [""]
    for e in entries:
        if e.group not in GROUPS:
            raise ValueError(f"{e.key}: unknown group '{e.group}'")
        if (e.group == "") != all(i.label == "" for i in e.items):
            raise ValueError(f"{e.key}: post-hoc tables belong to a post-hoc group")
        if GROUPS[e.group][0] < GROUPS[seen[-1]][0]:
            raise ValueError(f"{e.key}: group '{e.group}' after '{seen[-1]}'")
        if e.group != seen[-1]:
            seen.append(e.group)
            n, gid, text = GROUPS[e.group][1]
            out.append(f'<h{n} class="more-group" id="{gid}">{text}</h{n}>')
        level = GROUPS[e.group][0]
        cases = [i.case for i in e.items]
        if len(cases) > 1 and cases != ["wind", "solar"]:
            raise ValueError(f"{e.key}: items {cases}, expected wind and solar")
        show = ' data-show="wind"' if len(cases) > 1 else ""
        switch = case_switch_html(cases) if len(cases) > 1 else ""
        out.append(f'<details class="more-entry lvl-{level}" id="more-{e.key}"{show}>'
                   f'<summary><h{level} id="more-{e.key}-h">{html_text(e.title)}</h{level}>'
                   f'<span class="more-text">{html.escape(e.text)}</span></summary>'
                   f'<div class="more-body">{switch}'
                   + "".join(more_item_html(e, i, root) for i in e.items) + "</div></details>")
    return f'<div class="more">{"".join(out)}</div>'


def html_text(text: str) -> str:
    return html.escape(text, quote=False)


def section_html(sec: Section) -> str:
    return (f'<section id="{sec.sid}"><h2>{html.escape(sec.name)}</h2>'
            f'{"".join(sec.parts)}</section>')


def resolve(site: Site, values: dict[str, str], keys: list[str], root: Path) -> None:
    """Story chapters with their figures first (the Data view lists them), then the markers of
    the Data view."""
    make = Figures(site, root)
    story_view = site.view("story")
    for sec in story_view.sections:
        story_view.html[sec.sid] = chapter_html(sec, make, values, root)
    more = mr.entries(root)
    markers = {"CHART INDEX": lambda: chart_index_html(site, root),
               "DATA FILES": lambda: data_files_html(site, keys, more, root),
               "MORE RESULTS": lambda: more_html(more, root)}
    for v in site.views[1:]:
        for sec in v.sections:
            for i, part in enumerate(sec.parts):
                if isinstance(part, Marker):
                    sec.parts[i] = markers[part.name]()
                elif not isinstance(part, str):
                    raise TypeError(f"{type(part).__name__} only in the story")


# ---------------------------------------------------------------- page, style and script

CSS = r"""
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:#fff;color:#000;font-family:Literata,Georgia,serif;font-size:18px;
  line-height:1.6;font-optical-sizing:auto;font-kerning:normal;
  font-variant-numeric:lining-nums proportional-nums}
a{color:inherit;text-decoration-thickness:1px;text-underline-offset:3px}
a:hover{text-decoration-thickness:2px}
:focus-visible{outline:2px solid #000;outline-offset:3px}
[tabindex="-1"]:focus{outline:none}
[hidden]{display:none!important}
[id]{scroll-margin-top:80px}
i,.sym{font-style:italic}
math{font-family:Literata,Georgia,serif;font-size:1em}
math.hat mo{font-style:italic}
code{font-family:inherit;font-size:.92em;overflow-wrap:anywhere}
h1,h2,h3{font-weight:560;margin:0}
p{margin:0 0 16px}
ul{margin:0 0 16px;padding-left:1.2em}
li{margin:0 0 6px}
.wrap{max-width:1280px;margin:0 auto;padding-left:60px;padding-right:60px}
.skip{position:absolute;left:16px;top:8px;z-index:40;background:#fff;padding:4px 8px;
  transform:translateY(-300%)}
.skip:focus{transform:none}
/* header */
.masthead{position:sticky;top:0;z-index:20;background:#fff;border-bottom:1px solid #ebebeb}
.masthead .wrap{display:flex;justify-content:space-between;align-items:baseline;gap:24px;
  padding-top:14px;padding-bottom:12px}
.site-name{font-size:18px;line-height:29px;font-weight:560;text-decoration:none}
.masthead nav a{margin-left:28px;text-decoration:none}
.masthead nav a:hover{text-decoration:underline}
.masthead nav a[aria-current="page"]{text-decoration:underline;text-decoration-thickness:2px;
  text-underline-offset:6px}
/* hero */
.hero{padding:40px 0 72px}
.hero-grid{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));column-gap:24px;
  row-gap:32px}
.hero h1{grid-column:1/span 8;font-size:60px;line-height:63px;letter-spacing:-0.01em;
  text-wrap:balance}
.subtitle{grid-column:9/span 4;align-self:end;font-size:21px;line-height:30px;color:#636363;
  margin:0 0 4px}
.hour{grid-column:1/-1;display:grid;grid-template-columns:subgrid;margin:0;align-items:start}
.lede{grid-column:1/span 6;margin:24px 0 0}
.answer{grid-column:7/span 6;margin:24px 0 0}
.plot-col{grid-column:1/span 8;min-width:0}
.readout{grid-column:9/span 4}
#plot{position:relative;min-height:470px;touch-action:pan-y}
#plot:focus{outline:none}
#plot svg{display:block;overflow:visible;font-variant-numeric:lining-nums tabular-nums}
#plot .nojs{font-size:14px;color:#636363;margin:0}
.hour-title{font-size:24px;line-height:30px}
.when{font-size:14px;line-height:20px;color:#636363;margin:6px 0 20px}
.live{font-size:21px;line-height:31px;margin:0 0 16px}
.num{font-variant-numeric:lining-nums tabular-nums;font-weight:560}
.aside{margin:0 0 24px}
.frac{font-size:21px;margin:0 0 8px;text-align:left;
  font-variant-numeric:lining-nums tabular-nums}
.frac-note,.fig-note{font-size:14px;line-height:20px;color:#636363;margin:0 0 8px}
.fig-note{margin:12px 0 0;max-width:46em}
details.sources{margin-top:24px;font-size:14px;line-height:20px}
details.sources summary{cursor:pointer;text-decoration:underline;text-decoration-thickness:1px;
  text-underline-offset:3px;list-style-position:inside}
details.sources p{margin:12px 0}
.tick{font-size:12px;fill:#636363}
.lab{font-size:14px;fill:#000}
.lab-g{font-size:14px;fill:#636363}
.lab,.lab-g{paint-order:stroke;stroke:#fff;stroke-width:5px;stroke-linejoin:round}
.grid{stroke:#ebebeb;stroke-width:1}
.axis{stroke:#636363;stroke-width:1}
.curve{fill:none;stroke:#2171b5;stroke-width:2.25;stroke-linejoin:round}
.lvl{fill:#2171b5}
.realized{stroke:#000;stroke-width:1.5}
.share{fill:#d9d9d9}
.cut{stroke:#238b45;stroke-width:1.5;stroke-dasharray:3 3}
.cut-tick{stroke:#238b45;stroke-width:3}
.median{fill:#807dba;stroke:#fff;stroke-width:1.5}
.ruledot{fill:#238b45;stroke:#fff;stroke-width:1.5}
.bidline{stroke:#000;stroke-width:1;stroke-dasharray:2 3}
.stem{stroke:#000;stroke-width:1;opacity:.35}
.gap{stroke:#636363;stroke-width:3}
.handle{fill:#fff;stroke:#000;stroke-width:2}
.thumb{fill:#000}
.handle.at-rule{fill:#238b45}
.handle.at-median{fill:#807dba}
.ring{fill:none;stroke:#000;stroke-width:1.5;visibility:hidden}
#plot:focus-visible .ring{visibility:visible}
.hit{fill:transparent;cursor:ew-resize}
@media (prefers-reduced-motion:no-preference){
  .realized.draw{stroke-dasharray:var(--len);stroke-dashoffset:var(--len);
    animation:draw 1.1s cubic-bezier(.25,.6,.2,1) .35s forwards}
  .after.draw{opacity:0;animation:show .35s ease-out 1.45s forwards}
  svg.marks .role-mark>*{transition:opacity .2s}
}
@keyframes draw{to{stroke-dashoffset:0}}
@keyframes show{to{opacity:1}}
/* story */
.story{padding-bottom:48px}
.chapter{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));
  grid-template-rows:auto auto auto auto 1fr;column-gap:24px;margin:0 0 120px}
.chapter>h2,.chapter>.step,.chapter>.takeaway{grid-column:1/span 5;max-width:34em}
.chapter>h2{font-size:36px;line-height:40px;margin:0 0 24px;text-wrap:balance}
.ch-num{display:block;font-size:18px;line-height:24px;color:#636363;font-weight:400;
  font-variant-numeric:lining-nums tabular-nums;margin-bottom:8px}
.chapter>.step{padding-bottom:26vh}
.chapter:not(:has(.takeaway))>.step{padding-bottom:0}
.takeaway p{font-size:21px;line-height:31px;margin:0}
.figure-col{grid-column:6/-1;grid-row:1/-1;align-self:start;position:sticky;top:80px;
  padding-left:24px;min-width:0}
.chapter.text-only>h2{grid-column:1/span 7}
.chapter.text-only>.step{grid-column:1/span 7;max-width:38em;padding-bottom:0}
[data-show="wind"] :is(.block,.takeaway)[data-case="solar"],
[data-show="solar"] :is(.block,.takeaway)[data-case="wind"]{display:none}
.case-switch{display:inline-flex;margin:0 0 16px;border:1px solid #636363;border-radius:4px}
.case-switch button{font:inherit;font-size:14px;line-height:20px;color:#636363;background:#fff;
  border:0;border-radius:3px;padding:5px 14px;cursor:pointer}
.case-switch button+button{border-left:1px solid #636363;border-radius:0 3px 3px 0}
.case-switch button[aria-pressed="true"]{background:#000;color:#fff}
.case-switch button[data-case="solar"][aria-pressed="true"]{background:#a6761d;color:#000}
.block{margin:0}
.block figcaption{font-size:24px;line-height:30px;font-weight:560;margin:0 0 12px}
.tabs{display:flex;flex-wrap:wrap;align-items:baseline;column-gap:20px}
.tabs>input{position:absolute;opacity:0;width:1px;height:1px;margin:0;pointer-events:none}
.tabs>label,.tab-link{font-size:14px;line-height:20px;color:#636363;cursor:pointer;
  padding:10px 0 4px;text-decoration:none}
.tabs>label:hover,.tab-link:hover{color:#000}
.tab-link{text-decoration:underline;text-decoration-thickness:1px;text-underline-offset:3px}
.tabs>input:checked+label{color:#000;text-decoration:underline;text-decoration-thickness:2px;
  text-underline-offset:5px}
.tabs>input:focus-visible+label{outline:2px solid #000;outline-offset:2px}
.panel{display:none;order:-1;flex:0 0 100%;min-width:0}
.t-chart:checked~.p-chart,.t-table:checked~.p-table,.t-sources:checked~.p-sources{display:block}
svg.marks{display:block;width:100%;height:auto;font-variant-numeric:normal}
svg.chart-wide{max-width:640px}
svg.chart-narrow{display:none}
svg.chart-panel{max-width:308px}
svg.marks .dim{opacity:.16}
.note{font-size:14px;line-height:20px;color:#636363;margin:8px 0 0;max-width:46em}
.p-sources,.p-table{font-size:14px;line-height:20px}
.p-sources{overflow-wrap:anywhere}
.p-sources p{margin:8px 0}
.p-sources ul{margin:0 0 8px}
.table-wrap{overflow-x:auto;max-width:100%}
/* a table wider than its frame: a fade at the right edge until it is scrolled to the end */
.table-frame{position:relative}
.table-frame::after{content:"";position:absolute;top:0;right:0;bottom:0;width:40px;
  pointer-events:none;background:linear-gradient(to right,rgba(255,255,255,0),#fff);
  display:none}
.table-frame.scrolls::after{display:block}
table{border-collapse:collapse;font-variant-numeric:lining-nums tabular-nums}
th,td{text-align:left;padding:4px 14px 4px 0;vertical-align:baseline;
  border-bottom:1px solid #ebebeb;font-weight:400}
thead th{color:#636363}
td.num,th.num,.n{text-align:right}
.schematic{display:block;width:100%;height:auto;font-size:13px}
.schematic text{fill:#000}
.schematic .axis-label{fill:#636363}
.schematic .stamp{font-style:italic;fill:#636363}
/* reference views */
.ref{padding-top:48px;padding-bottom:72px}
.ref h1{font-size:60px;line-height:63px;letter-spacing:-0.01em;margin:0 0 16px}
.ref .intro{font-size:21px;line-height:30px;color:#636363;max-width:34em;margin:0 0 48px}
.ref section{margin:0 0 56px}
.ref section>h2{font-size:36px;line-height:40px;margin:0 0 24px}
.ref section>p,.ref section>ul:not(.index){max-width:34em}
.ref h3{font-size:21px;line-height:30px;margin:32px 0 4px}
.ref h3 .ch-num{display:inline-block;margin:0 12px 0 0;font-size:21px;line-height:30px}
.index{list-style:none;padding:0;margin:0;border-top:1px solid #ebebeb}
.ix-row{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));column-gap:24px;
  padding:14px 0 12px;margin:0;border-bottom:1px solid #ebebeb}
.ix-title{grid-column:1/span 5;margin:0}
.ix-title a{font-weight:560}
.ix-text{grid-column:1/span 5;margin:2px 0 0;font-size:14px;line-height:20px;color:#636363}
.ix-also{grid-column:1/span 5;margin:2px 0 0;font-size:14px;line-height:20px;color:#636363}
.ix-files{grid-column:6/span 5;grid-row:1/span 2;list-style:none;padding:0;margin:0;
  font-size:14px;line-height:20px}
.ix-files li{margin:0 0 2px}
.more{border-bottom:1px solid #ebebeb}
.more-entry{border-top:1px solid #ebebeb}
.more-entry>summary{display:block;list-style:none;cursor:pointer;position:relative;
  padding:16px 0 16px 28px}
.more-entry>summary::-webkit-details-marker{display:none}
/* the disclosure mark: a chevron pointing right when closed, down when open */
.more-entry>summary::before{content:"";position:absolute;left:4px;width:7px;height:7px;
  border-right:2px solid #000;border-bottom:2px solid #000;transform:rotate(-45deg)}
.more-entry[open]>summary::before{transform:rotate(45deg)}
.lvl-3>summary::before{top:27px}
.lvl-4>summary::before{top:25px}
.lvl-5>summary::before{top:24px}
.more-entry>summary:hover :is(h3,h4,h5){text-decoration:underline;text-underline-offset:4px;
  text-decoration-thickness:1px}
.more-entry>summary:focus-visible{outline:2px solid #000;outline-offset:2px}
.more-entry>summary :is(h3,h4,h5){margin:0}
.ref .more-entry h4{font-size:18px;line-height:27px}
.ref .more-entry h5{font-size:17px;line-height:26px;font-weight:560}
.more-text{display:block;margin:2px 0 0;max-width:34em;color:#636363}
.more-body{padding:0 0 32px 28px}
.more-entry .case-switch{margin:0 0 4px}
.ref .more-group{font-size:24px;line-height:30px;margin:64px 0 16px}
.ref h4.more-group{font-size:20px;line-height:28px;margin:40px 0 12px}
.more-group+.more-entry{border-top:1px solid #ebebeb}
.panels.small{display:grid;grid-template-columns:repeat(2,minmax(0,308px));column-gap:24px}
.pan-title{font-weight:560;margin:16px 0 4px}
.pan:first-child .pan-title,.panels.small .pan-title{margin-top:8px}
caption{text-align:left;font-style:italic;color:#636363;padding:0 0 4px}
.result td,.result th{white-space:nowrap}
.key{margin:8px 0 0;font-size:14px;line-height:20px}
.key-title{margin:0 0 4px;color:#636363}
.key ul{list-style:none;padding:0;margin:0;display:grid;
  grid-template-columns:repeat(2,minmax(0,max-content));column-gap:24px;row-gap:2px}
.key li{display:flex;align-items:center;gap:8px}
.key .swatch{flex:none}
.rows{color:#636363;white-space:nowrap}
.ix-csv{grid-column:11/span 2;grid-row:1;justify-self:end;margin:0;font-size:14px;
  line-height:24px}
.files table{width:100%;font-size:14px;line-height:20px}
.files td:first-child{width:32%}
.chart-dialog{width:min(760px,calc(100vw - 32px));max-height:calc(100vh - 32px);
  padding:20px 24px 24px;border:1px solid #636363;border-radius:4px}
.chart-dialog::backdrop{background:rgba(255,255,255,.88)}
.dlg-head{display:flex;justify-content:space-between;gap:16px;font-size:14px;margin:0 0 12px}
.dlg-close{font:inherit;font-size:14px;background:#fff;border:1px solid #636363;
  border-radius:4px;padding:3px 12px;cursor:pointer}
.dlg-body .takeaway{margin-top:16px}
/* footer */
.site-footer{border-top:1px solid #ebebeb;padding:28px 0 48px;font-size:14px;line-height:20px;
  color:#636363}
.foot-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));column-gap:24px}
.foot-grid p{margin:0 0 8px}
@media (max-width:1100px){.wrap{padding-left:32px;padding-right:32px}}
@media (max-width:899px){
  .hero-grid{grid-template-columns:minmax(0,1fr);row-gap:20px}
  .hero h1,.subtitle,.hour,.plot-col,.readout,.lede,.answer{grid-column:1/-1}
  .subtitle{margin:0 0 12px}
  .hour{display:block}
  .readout{margin-top:28px;max-width:34em}
  .lede,.answer{max-width:34em;margin-top:0}
  .chapter{display:block;margin:0 0 80px}
  .chapter>.step{padding-bottom:0}
  .figure-col{position:static;padding:8px 0 24px}
  .masthead{position:static}
  .ix-row{display:block}
  .ix-files{margin-top:8px}
  .ix-csv{margin-top:4px}
  .foot-grid{grid-template-columns:minmax(0,1fr)}
}
@media (max-width:559px){
  body{font-size:17px}
  .wrap{padding-left:16px;padding-right:16px}
  .masthead .wrap{flex-direction:column;gap:2px;padding-top:14px}
  .masthead nav a{margin:0 24px 0 0}
  .hero{padding-top:24px}
  .hero h1,.ref h1{font-size:36px;line-height:40px}
  .subtitle{font-size:18px;line-height:27px}
  .live,.takeaway p{font-size:18px;line-height:28px}
  .chapter>h2,.ref section>h2{font-size:28px;line-height:34px}
  #plot{min-height:360px}
  svg.chart-wide{display:none}
  svg.chart-narrow{display:block;max-width:430px}
  .panels.small{grid-template-columns:minmax(0,1fr)}
  .key ul{grid-template-columns:minmax(0,1fr)}
  .more-body{padding-left:0}  /* the charts and tables keep the full width */
  .files thead{display:none}
  .files tr{display:block;padding:10px 0;border-bottom:1px solid #ebebeb}
  .files td{display:block;border:0;padding:0;width:auto!important;text-align:left}
  .files td.num::after{content:" rows"}
  .chart-dialog{padding:16px}
}
"""

HERO_JS = r"""
(function () {
  "use strict";
  var data = document.getElementById("hour-data"), plot = document.getElementById("plot");
  if (!data || !plot) return;
  var D = JSON.parse(data.textContent);
  var it = D.items;
  var L = D.levels.map(Number);
  var Q = D.levels.map(function (lv) { return Number(it["cal_q" + lv]); });
  var Y = Number(it.y_realized), CS = Number(it.c_surplus), CK = Number(it.c_short);
  var TH = Number(it.tau_hat);
  var SNAP = 0.006;
  var STOPS = [];
  for (var k = 5; k <= 95; k++) { if (k / 100 !== TH) STOPS.push(k / 100); }
  STOPS.push(TH);
  STOPS.sort(function (a, b) { return a - b; });

  /* costs.quantile_at: linear interpolation between the sorted quantiles, tau clipped to the
     levels; a bid below zero is set to zero (simulate, D-46) */
  function bidAt(t) {
    var n = L.length;
    t = Math.min(Math.max(t, L[0]), L[n - 1]);
    var c = 0;
    while (c < n && L[c] <= t) c++;
    var i = Math.min(Math.max(c - 1, 0), n - 2);
    var w = (t - L[i]) / (L[i + 1] - L[i]);
    var b = Q[i] + w * (Q[i + 1] - Q[i]);
    return b < 0 ? 0 : b;
  }
  /* costs.imbalance_cost per hour: c_surplus * (y - b)+ + c_short * (b - y)+ */
  function costAt(b) { return CS * Math.max(Y - b, 0) + CK * Math.max(b - Y, 0); }
  function fmt(x, d) {
    var s = x.toFixed(d), neg = s.charAt(0) === "-";
    if (neg) s = s.slice(1);
    var p = s.split(".");
    p[0] = p[0].replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    return (neg ? "−" : "") + p.join(".");
  }

  var live = document.getElementById("live");
  var NS = "http://www.w3.org/2000/svg";
  var state = {t: TH, drawn: false, width: 0};
  var S = null;

  function el(name, attrs, parent, text) {
    var e = document.createElementNS(NS, name);
    for (var a in attrs) e.setAttribute(a, attrs[a]);
    if (text !== undefined) e.textContent = text;
    if (parent) parent.appendChild(e);
    return e;
  }
  function set(e, attrs) { for (var a in attrs) e.setAttribute(a, attrs[a]); }
  function tauLabel(parent, x, y, anchor, cls, value) {
    /* tau-hat = value: italic tau, a spacing circumflex moved back over it */
    var t = el("text", {x: x, y: y, "text-anchor": anchor, "class": cls}, parent);
    el("tspan", {"font-style": "italic"}, t, "τ");
    el("tspan", {dx: "-0.42em", dy: "-0.08em"}, t, "ˆ");
    el("tspan", {dx: "0.05em", dy: "0.08em"}, t, " = " + value);
    return t;
  }

  function draw() {
    var W = Math.round(plot.clientWidth);
    if (!W) return;
    state.width = W;
    var narrow = W < 520;
    var H = narrow ? 360 : 470;
    var m = {l: narrow ? 42 : 56, r: narrow ? 10 : 16, t: 30, b: narrow ? 92 : 98};
    var x0 = m.l, x1 = W - m.r, yTop = m.t, yBot = H - m.b;
    var lo = Math.floor(Math.min(Q[0], Y) / 500) * 500;
    var hi = Math.ceil(Math.max(Q[Q.length - 1], Y) / 500) * 500;
    function X(t) { return x0 + t * (x1 - x0); }
    function V(v) { return yBot - (v - lo) / (hi - lo) * (yBot - yTop); }
    var svg = el("svg", {width: W, height: H, viewBox: "0 0 " + W + " " + H,
                         "aria-hidden": "true", "data-x0": x0, "data-x1": x1});
    plot.textContent = "";
    plot.appendChild(svg);  /* in the page first, so its labels can be measured */
    var anim = state.drawn ? "" : " draw";

    for (var v = Math.ceil(lo / 1000) * 1000; v <= hi; v += 1000) {
      el("line", {x1: x0, x2: x1, y1: V(v), y2: V(v), "class": "grid"}, svg);
      el("text", {x: x0 - 8, y: V(v) + 4, "text-anchor": "end", "class": "tick"}, svg, fmt(v, 0));
    }
    el("text", {x: x0 - 8, y: yTop - 14, "text-anchor": "end", "class": "tick"}, svg, "MWh");
    el("line", {x1: x0, x2: x1, y1: yBot, y2: yBot, "class": "axis"}, svg);
    [0, 0.25, 0.5, 0.75, 1].forEach(function (t) {
      el("line", {x1: X(t), x2: X(t), y1: yBot, y2: yBot + 5, "class": "axis"}, svg);
      el("text", {x: X(t), y: yBot + 19, "text-anchor": t === 0 ? "start" : (t === 1 ? "end" : "middle"),
                  "class": "tick"}, svg, String(t));
    });
    var title = el("text", {x: X(1), y: yBot + 38, "text-anchor": "end", "class": "lab-g"}, svg,
                   "Quantile level ");
    el("tspan", {"font-style": "italic"}, title, "τ");

    /* the two mean costs cut the axis at tau-hat; a label that would meet the other one moves
       to a second line */
    var yb = yBot + 52, gapPx = 2;
    el("rect", {x: X(0), y: yb, width: Math.max(X(TH) - X(0) - gapPx, 0), height: 6,
                "class": "share"}, svg);
    el("rect", {x: X(TH) + gapPx, y: yb, width: Math.max(X(1) - X(TH) - gapPx, 0), height: 6,
                "class": "share"}, svg);
    el("line", {x1: X(TH), x2: X(TH), y1: yb - 4, y2: yb + 10, "class": "cut-tick"}, svg);
    var left = el("text", {x: X(0), y: yb + 26, "text-anchor": "start", "class": "lab"}, svg,
                  "too much " + fmt(Number(it.mean_c_surplus_window), 2) + " TL/MWh");
    var right = el("text", {x: X(1), y: yb + 26, "text-anchor": "end", "class": "lab"}, svg,
                   "too little " + fmt(Number(it.mean_c_short_window), 2) + " TL/MWh");
    var bottom = yb + 26;
    if (X(0) + left.getComputedTextLength() + 16 > X(1) - right.getComputedTextLength()) {
      bottom = yb + 46;
      right.setAttribute("y", bottom);
    }
    H = bottom + 10;
    set(svg, {height: H, viewBox: "0 0 " + W + " " + H});

    /* tau-hat guide from the cut up to the curve */
    var bTH = bidAt(TH), b50 = bidAt(0.5);
    el("line", {x1: X(TH), x2: X(TH), y1: yb - 4, y2: V(bTH), "class": "cut"}, svg);

    /* the forecast: 19 quantiles joined by straight lines (the interpolation of the bid) */
    var pts = L.map(function (l, i) { return X(l) + "," + V(Q[i]); }).join(" ");
    el("polyline", {points: pts, "class": "curve"}, svg);
    L.forEach(function (l, i) { el("circle", {cx: X(l), cy: V(Q[i]), r: 2.4, "class": "lvl"}, svg); });
    el("circle", {cx: X(0.5), cy: V(b50), r: 5, "class": "median"}, svg);
    el("circle", {cx: X(TH), cy: V(bTH), r: 5, "class": "ruledot"}, svg);
    /* layers: the lines of the bid under the labels, the handle on top */
    var lines = el("g", {}, svg);

    /* what happened */
    el("line", {x1: x0, x2: x1, y1: V(Y), y2: V(Y), "class": "realized" + anim,
                style: "--len:" + (x1 - x0)}, svg);
    var fixed = [
      el("text", {x: x0 + 2, y: V(Y) - 9, "text-anchor": "start", "class": "lab after" + anim},
         svg, "Generation came in at " + fmt(Y, 1) + " MWh"),
      tauLabel(svg, X(TH) - 7, yBot - 10, "end", "lab", fmt(TH, 3)),
      el("text", {x: X(0.5) + 4, y: V(b50) + 22, "text-anchor": "start", "class": "lab-g"}, svg,
         "median of this forecast")];

    var g = el("g", {}, svg);
    S = {svg: svg, X: X, V: V, x0: x0, x1: x1, yTop: yTop, yBot: yBot, narrow: narrow,
         curve: L.map(function (l, i) { return [X(l), V(Q[i])]; }),
         boxes: fixed.map(function (t) { return t.getBBox(); }).concat(
           [[X(0.5), V(b50)], [X(TH), V(bTH)]].map(function (p) {  /* the two dots */
             return {x: p[0] - 6, y: p[1] - 6, width: 12, height: 12}; })),
         stem: el("line", {"class": "stem"}, lines),
         bidline: el("line", {"class": "bidline"}, lines),
         gap: el("line", {"class": "gap after" + anim}, lines),
         gapText: el("text", {"class": "lab-g gap-label after" + anim, "text-anchor": "start"}, g),
         ring: el("circle", {r: 12, "class": "ring"}, g),
         handle: el("circle", {r: 7, "class": "handle"}, g),
         thumb: el("path", {"class": "thumb"}, g)};
    var hit = el("rect", {x: x0, y: yTop - 10, width: x1 - x0, height: yBot - yTop + 10,
                          "class": "hit"}, svg);
    hit.addEventListener("pointerdown", down);
    hit.addEventListener("pointermove", move);
    hit.addEventListener("pointerup", up);
    hit.addEventListener("pointercancel", up);
    state.drawn = true;
    update(state.t);
    document.documentElement.setAttribute("data-hero", "ready");
  }

  /* does the segment a-b pass through the box r (grown by pad)? sampled every 2 px */
  function crosses(a, b, r, pad) {
    var n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 2));
    for (var i = 0; i <= n; i++) {
      var px = a[0] + (b[0] - a[0]) * i / n, py = a[1] + (b[1] - a[1]) * i / n;
      if (px >= r.x - pad && px <= r.x + r.width + pad && py >= r.y - pad &&
          py <= r.y + r.height + pad) return true;
    }
    return false;
  }
  function meets(r, q, pad) {
    return r.x - pad < q.x + q.width && q.x < r.x + r.width + pad &&
           r.y - pad < q.y + q.height && q.y < r.y + r.height + pad;
  }
  /* The gap label: the first place, in this order, that stays in the plot and meets neither
     the curve, the realized and bid lines, the other labels nor the dots: long text, then
     short; first the side of the gap away from the curve (left when generation is above the
     bid: the curve is below the bid there; right when it is below), then the other side;
     halfway along the gap, then nearer its ends. No such place: no label (the sentence beside
     the figure gives the number). */
  function placeGap(x, yb, yr, surplus, gap) {
    var t = S.gapText, segs = [], lines = [[[S.x0, yr], [S.x1, yr]], [[S.x0, yb], [x, yb]]];
    for (var i = 1; i < S.curve.length; i++) segs.push([S.curve[i - 1], S.curve[i]]);
    segs = segs.concat(lines);
    var texts = [fmt(gap, 1) + " MWh " + (surplus ? "beyond the bid" : "short of the bid"),
                 fmt(gap, 1) + " MWh"];
    var sides = surplus ? [-1, 1] : [1, -1], spots = [0.5, 0.3, 0.7];
    t.style.display = "";
    if (Math.abs(yr - yb) > 24) {
      for (var a = 0; a < texts.length; a++) {
        t.textContent = texts[a];
        for (var b = 0; b < sides.length; b++) {
          for (var c = 0; c < spots.length; c++) {
            set(t, {x: x + 10 * sides[b], "text-anchor": sides[b] < 0 ? "end" : "start",
                    y: yb + (yr - yb) * spots[c] + 5});
            var r = t.getBBox(), ok = r.x >= S.x0 && r.x + r.width <= S.x1 &&
              r.y >= S.yTop - 20 && r.y + r.height <= S.yBot - 4;
            for (var k = 0; ok && k < segs.length; k++) ok = !crosses(segs[k][0], segs[k][1], r, 3);
            for (var m = 0; ok && m < S.boxes.length; m++) ok = !meets(r, S.boxes[m], 3);
            if (ok) return;
          }
        }
      }
    }
    t.style.display = "none";
  }

  function out(name, text) { live.querySelector('[data-out="' + name + '"]').textContent = text; }

  function update(t) {
    state.t = t;
    var b = bidAt(t), c = costAt(b), surplus = Y > b, gap = Math.abs(Y - b);
    var x = S.X(t), yb = S.V(b), yr = S.V(Y);
    set(S.stem, {x1: x, x2: x, y1: S.yBot, y2: yb});
    set(S.bidline, {x1: S.x0, x2: x, y1: yb, y2: yb});
    set(S.gap, {x1: x, x2: x, y1: yb + (surplus ? -9 : 9), y2: yr});
    S.gap.style.display = Math.abs(yr - yb) > 14 ? "" : "none";
    placeGap(x, yb, yr, surplus, gap);
    set(S.handle, {cx: x, cy: yb});
    set(S.ring, {cx: x, cy: yb});
    /* slider thumb on the tau axis: a bar with a notch either side */
    set(S.thumb, {d: "M" + (x - 9) + "," + (S.yBot - 4) + "h18v8h-18z" +
                     "M" + (x - 14) + "," + S.yBot + "l4,-4v8z" +
                     "M" + (x + 14) + "," + S.yBot + "l-4,-4v8z"});
    S.handle.setAttribute("class", "handle" + (t === TH ? " at-rule" : (t === 0.5 ? " at-median" : "")));

    live.setAttribute("data-tau", String(t));
    live.setAttribute("data-bid", String(b));
    live.setAttribute("data-cost", String(c));
    out("tau", fmt(t, 3));
    out("bid", fmt(b, 1));
    out("gap", fmt(gap, 1));
    out("side", surplus ? "more" : "less");
    out("each", surplus ? "beyond" : "short of");
    out("price", fmt(surplus ? CS : CK, 2));
    out("cost", fmt(c, 2));
    plot.setAttribute("aria-valuenow", String(t));
    plot.setAttribute("aria-valuetext", "tau " + fmt(t, 3) + ", bid " + fmt(b, 1) +
                      " MWh, cost " + fmt(c, 2) + " TL");
  }

  function snap(t) {
    if (Math.abs(t - TH) < SNAP) return TH;
    return Math.min(Math.max(Math.round(t * 100), 5), 95) / 100;
  }
  function tauAt(clientX) {
    var r = S.svg.getBoundingClientRect();
    return snap((clientX - r.left - S.x0) / (S.x1 - S.x0));
  }
  var dragging = false;
  function down(e) {
    dragging = true;
    try { e.target.setPointerCapture(e.pointerId); } catch (err) { /* synthetic pointer */ }
    plot.focus({preventScroll: true});
    update(tauAt(e.clientX));
  }
  function move(e) { if (dragging) update(tauAt(e.clientX)); }
  function up() { dragging = false; }

  function step(n) {
    var i = STOPS.indexOf(state.t);
    if (i < 0) i = STOPS.indexOf(snap(state.t));
    update(STOPS[Math.min(Math.max(i + n, 0), STOPS.length - 1)]);
  }
  plot.addEventListener("keydown", function (e) {
    var keys = {ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, PageUp: 10, PageDown: -10};
    if (e.key in keys) step(keys[e.key]);
    else if (e.key === "Home") update(STOPS[0]);
    else if (e.key === "End") update(STOPS[STOPS.length - 1]);
    else return;
    e.preventDefault();
  });

  plot.setAttribute("role", "slider");
  plot.setAttribute("tabindex", "0");
  plot.setAttribute("aria-label", "Quantile level of the bid");
  plot.setAttribute("aria-valuemin", String(STOPS[0]));
  plot.setAttribute("aria-valuemax", String(STOPS[STOPS.length - 1]));
  plot.setAttribute("aria-describedby", "live");
  draw();
  if (window.ResizeObserver) {
    new ResizeObserver(function () {
      var w = Math.round(plot.clientWidth);
      if (w && w !== state.width) draw();
    }).observe(plot);
  }
})();
"""

SITE_JS = r"""
(function () {
  "use strict";
  var d = document, NAME = %(name)s, VIEWS = %(views)s, ALIASES = %(aliases)s;
  d.documentElement.classList.add("js");
  function all(sel, root) { return Array.prototype.slice.call((root || d).querySelectorAll(sel)); }
  var current = "story";
  function viewOf(el) { var v = el.closest(".view"); return v ? v.getAttribute("data-route") : current; }
  function parse(hash) {
    var h = (hash || "").replace(/^#/, "");
    try { h = decodeURIComponent(h); } catch (e) { h = ""; }
    if (h.charAt(0) !== "/") {
      var el = h && d.getElementById(h);
      return el ? {view: viewOf(el), id: h} : {view: "story", id: ""};
    }
    var parts = h.slice(1).split("/"), name = parts[0], id = parts.slice(1).join("/");
    if (name === "") return {view: "story", id: ""};
    if (VIEWS.hasOwnProperty(name)) return {view: name, id: id};
    if (ALIASES.hasOwnProperty(name)) return {view: "story", id: id || ALIASES[name]};
    return {view: "story", id: ""};
  }
  function setCase(chapter, kind) {
    chapter.setAttribute("data-show", kind);
    fitSticky();
    all(".case-switch button", chapter).forEach(function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-case") === kind ? "true" : "false");
    });
    highlight(chapter);
  }

  /* the marks a takeaway speaks about stay, the others are dimmed (wide screens only) */
  var wide = window.matchMedia ? window.matchMedia("(min-width: 900px)") : {matches: false};
  function shown(el) { return !!el && el.getClientRects().length > 0; }
  function highlight(chapter) {
    var step = chapter.getAttribute("data-active") || "1", groups = [];
    all('.takeaway[data-step="' + step + '"]', chapter).filter(shown).forEach(function (t) {
      groups = groups.concat(JSON.parse(t.getAttribute("data-focus") || "[]"));
    });
    var on = wide.matches && groups.length > 0;
    all("svg.marks .role-mark > [aria-label]", chapter).forEach(function (m) {
      var label = m.getAttribute("aria-label");
      var keep = !on || label.indexOf("v: ") === 0 || groups.some(function (g) {
        return g.every(function (f) { return label.indexOf(f) >= 0; });
      });
      m.classList.toggle("dim", !keep);
    });
  }
  /* On wide screens the figure column sticks 80 px below the top of the window; one taller
     than the window sticks by its bottom edge instead, so all of it can be read without a
     scroll bar of its own. The last step gets the room below it that keeps the figure in place
     while that step is read in the middle of the window. */
  function fitSticky() {
    all(".chapter").forEach(function (ch) {
      var col = ch.querySelector(".figure-col"), steps = all(":scope > [data-step]", ch);
      var last = steps.length ? steps[steps.length - 1].getAttribute("data-step") : "";
      steps.forEach(function (s) { s.style.paddingBottom = ""; });
      if (!col) return;
      col.style.top = "";
      if (!wide.matches) return;
      var vh = window.innerHeight, h = col.offsetHeight, top = 80;
      if (h > vh - 96) { top = vh - h - 16; col.style.top = top + "px"; }
      steps.forEach(function (s) {
        if (s.getAttribute("data-step") !== last || !shown(s)) return;
        var need = top + h - (vh / 2 + s.offsetHeight / 2);
        if (need > 0) s.style.paddingBottom = Math.ceil(need) + "px";
      });
    });
  }
  /* the step being read: the last one whose top has passed 55% of the window height (the
     lower edge of the band the observer watches, so every change of it is reported) */
  function activeStep(chapter) {
    var line = window.innerHeight * 0.55, act = "1";
    all(":scope > [data-step]", chapter).filter(shown).forEach(function (s) {
      if (s.getBoundingClientRect().top <= line) act = s.getAttribute("data-step");
    });
    return act;
  }
  function follow(chapter) {
    chapter.setAttribute("data-active", activeStep(chapter));
    highlight(chapter);
  }
  /* after a change of the layout (window size, fonts): room, sticky top and active steps */
  function refresh() {
    fitSticky();
    all(".chapter").forEach(follow);
    fades();
  }
  function watchSteps() {
    if (!("IntersectionObserver" in window)) return;
    function seen(entries) {
      var chapters = [];
      entries.forEach(function (e) {
        var c = e.target.closest(".chapter");
        if (chapters.indexOf(c) < 0) chapters.push(c);
      });
      chapters.forEach(follow);
    }
    /* the document as root: the band then also holds in a frame (an implicit root is the
       window of the top page, and there the margin of a frame from another origin is ignored) */
    var io, band = "-45% 0px -45% 0px";
    try { io = new IntersectionObserver(seen, {root: d, rootMargin: band}); }
    catch (e) { io = new IntersectionObserver(seen, {rootMargin: band}); }
    all(".chapter > [data-step]").forEach(function (s) { io.observe(s); });
    if (wide.addEventListener) {
      wide.addEventListener("change", refresh);
    }
  }

  var dlg = null;
  function closeDialog() { if (dlg && dlg.open) dlg.close(); }
  /* a table wider than its frame shows a fade at the right edge until it is scrolled to the end;
     tables in closed entries, hidden tabs or the other case measure 0 and show none */
  function fade(wrap) {
    var rest = wrap.scrollWidth - wrap.clientWidth - wrap.scrollLeft;
    wrap.parentNode.classList.toggle("scrolls", wrap.clientWidth > 0 && rest > 1);
  }
  function fades(root) {
    all(".table-frame > .table-wrap", root || d).forEach(function (w) {
      if (!w.hasAttribute("data-fade")) {
        w.setAttribute("data-fade", "");
        w.addEventListener("scroll", function () { fade(w); }, {passive: true});
      }
      fade(w);
    });
  }

  function openBlock(uid) {
    var fig = d.getElementById("fig-" + uid);
    if (!dlg || !dlg.showModal || !fig) return false;
    var body = dlg.querySelector(".dlg-body"), parts = [fig];
    var tk = fig.getAttribute("data-takeaway");
    if (tk && d.getElementById(tk)) parts.push(d.getElementById(tk));
    body.textContent = "";
    parts.forEach(function (el) {
      var c = el.cloneNode(true);
      [c].concat(all("[id]", c)).forEach(function (n) { if (n.id) n.id += "-dlg"; });
      all("label[for]", c).forEach(function (n) { n.htmlFor += "-dlg"; });
      all("input[name]", c).forEach(function (n) { n.name += "-dlg"; });
      all(".dim", c).forEach(function (n) { n.classList.remove("dim"); });
      c.removeAttribute("data-step");
      body.appendChild(c);
    });
    dlg.querySelector(".dlg-page").setAttribute("href", "#/story/fig-" + uid);
    dlg.showModal();
    all("[data-fade]", body).forEach(function (w) { w.removeAttribute("data-fade"); });
    fades(body);
    return true;
  }

  function show(initial) {
    closeDialog();
    var r = parse(location.hash);
    current = r.view;
    Object.keys(VIEWS).forEach(function (name) {
      d.getElementById("view-" + name).hidden = name !== r.view;
    });
    all(".masthead nav a").forEach(function (a) {
      if (a.getAttribute("data-route") === r.view) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    });
    d.title = r.view === "story" ? NAME : VIEWS[r.view] + " – " + NAME;
    fades();
    var target = r.id && d.getElementById(r.id);
    if (target && viewOf(target) === r.view) {
      for (var p = target; p; p = p.parentElement) if (p.tagName === "DETAILS") p.open = true;
      var fig = target.closest("figure[data-case]"), chapter = fig && fig.closest("[data-show]");
      if (chapter) setCase(chapter, fig.getAttribute("data-case"));
      fades();
      target.scrollIntoView();
    } else if (!initial) {
      window.scrollTo(0, 0);
      var h1 = d.querySelector("#view-" + r.view + " h1");
      if (h1) h1.focus({preventScroll: true});
    }
  }

  function start() {
    dlg = d.getElementById("chart-dialog");
    all(".case-switch button").forEach(function (b) {
      b.addEventListener("click", function () { setCase(b.closest("[data-show]"), b.getAttribute("data-case")); });
    });
    all("a[data-open]").forEach(function (a) {
      a.addEventListener("click", function (e) { if (openBlock(a.getAttribute("data-open"))) e.preventDefault(); });
    });
    dlg.querySelector(".dlg-close").addEventListener("click", function () { dlg.close(); });
    dlg.querySelector(".dlg-page").addEventListener("click", function () { dlg.close(); });
    dlg.addEventListener("click", function (e) { if (e.target === dlg) dlg.close(); });
    dlg.addEventListener("close", function () { dlg.querySelector(".dlg-body").textContent = ""; });
    all('a[href^="#/"]').forEach(function (a) {
      a.addEventListener("click", function () { if (a.getAttribute("href") === location.hash) show(false); });
    });
    window.addEventListener("hashchange", function () { show(false); });
    /* opening an entry, a tab or the other case shows tables that measured 0 */
    d.addEventListener("toggle", function (e) { fades(e.target); }, true);
    d.addEventListener("change", function () { fades(); });
    d.addEventListener("click", function (e) {
      if (e.target.closest && e.target.closest(".case-switch")) fades();
    });
    fitSticky();
    show(true);
    fades();
    watchSteps();
    all(".chapter").forEach(follow);
    window.addEventListener("resize", refresh);
    window.addEventListener("load", refresh);
    if (d.fonts && d.fonts.ready) d.fonts.ready.then(refresh);
  }
  if (d.readyState === "loading") d.addEventListener("DOMContentLoaded", start); else start();
})();
"""


def route_href(route: str) -> str:
    return "#/" if route == "story" else f"#/{route}"


def header_html(site: Site) -> str:
    links = []
    for v in site.views:  # the story is the current view until the script says otherwise
        current = ' aria-current="page"' if v.route == "story" else ""
        links.append(f'<a href="{route_href(v.route)}" data-route="{v.route}"{current}>'
                     f"{html.escape(v.label)}</a>")
    links = "".join(links)
    return ('<a class="skip" href="#main">Skip to the text</a>'
            '<header class="masthead"><div class="wrap">'
            f'<a class="site-name" href="#/">{html.escape(site.name)}</a>'
            f'<nav aria-label="Site">{links}</nav></div></header>')


def story_html(site: Site, root: Path) -> str:
    v = site.view("story")
    if not any(isinstance(p, Marker) and p.name == "HERO" for p in v.head):
        raise ValueError("content.md: the story needs a [HERO] marker")
    top = hero.hero_html(v.h1, v.subtitle, v.note, v.intro, v.answer, root)
    chapters = "".join(v.html[s.sid] for s in v.sections)
    return (f'<section class="view" id="view-story" data-route="story">{top}'
            f'<div class="wrap story">{chapters}</div></section>')


def reference_html(v: View) -> str:
    intro = f'<p class="intro">{v.intro}</p>' if v.intro else ""
    return (f'<section class="view" id="view-{v.route}" data-route="{v.route}">'
            f'<div class="wrap ref"><h1 tabindex="-1">{html.escape(v.label)}</h1>{intro}'
            f'{"".join(section_html(s) for s in v.sections)}</div></section>')


def footer_html(site: Site) -> str:
    paras = "".join(f"<p>{p}</p>" for p in site.footer)
    return f'<footer class="site-footer"><div class="wrap foot-grid">{paras}</div></footer>'


DIALOG = ('<dialog id="chart-dialog" class="chart-dialog" aria-label="Chart with its table, '
          'sources and CSV"><div class="dlg-head"><a class="dlg-page" href="#/">Show it in the '
          'story</a><button type="button" class="dlg-close" autofocus>Close</button></div>'
          '<div class="dlg-body"></div></dialog>')


def render(site: Site, root: Path) -> str:
    alias_ids = {}
    for name, number in ALIASES.items():
        secs = [s for s in site.view("story").sections if s.number == str(number)]
        alias_ids[name] = secs[0].sid if secs else ""
    script = (SITE_JS.replace("%(name)s", json.dumps(site.name, ensure_ascii=False))
              .replace("%(views)s", json.dumps({v.route: v.label for v in site.views},
                                               ensure_ascii=False))
              .replace("%(aliases)s", json.dumps(alias_ids)))
    views = story_html(site, root) + "".join(reference_html(v) for v in site.views[1:])
    return html_hats(
        "<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(site.name)}</title>\n"
        f"<style>\n{hero.font_faces(root)}\n{CSS}</style>\n</head>\n<body>\n"
        f'{header_html(site)}\n<main id="main">{views}</main>\n{footer_html(site)}\n'
        f"{DIALOG}\n"
        f'<script type="application/json" id="hour-data">{hero.hour_data(root)}</script>\n'
        f"<script>{HERO_JS}{script}</script>\n</body>\n</html>\n")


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
    resolve(site, values, keys, root)
    out = render(site, root)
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
