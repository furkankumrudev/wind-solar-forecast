"""Static project site (D-56, D-57, D-58, D-61, D-62): one self-contained HTML file for the CD,
opened by double click, without internet.

    python -m src.site.build_site            # writes reports/site/index.html

Structure (docs/SITE_DESIGN.md): one story page (#/) that opens as a preview of the thesis
(src/site/cover.py: the question, the authors, five days of wind and the results of the 2026 test,
then the method in four steps) and runs through chapters 1–8, and two reference views. Data
(#/data) opens with any day of 2025 (src/site/explore.py), then shows the charts of the story as
pictures that open in a dialog, the results the story leaves out (src/site/more_results.py) and the
files read. About (#/about, src/site/about.py) explains the project: a map, one day of bids on a
line of time, the years of data, the words used, then the credits, sources and licences. A small
inline script shows one view at a time from the address hash; #/story/<id>, #/data/<id> and
#/about/<id> open a view at an element, and the routes of D-57 (#/home, #/problem, #/forecasts,
#/results and #/<route>/<id>) still lead to the same text. Without the script every view is shown,
one under the other.

On screens of 900 px and more, the figure of a chapter stays in view (position: sticky) while
its text moves on; when the takeaway reaches the middle of the window, the marks it speaks about
stay and the others are dimmed (IntersectionObserver). The marks are found by the labels Vega
writes into the SVG, so nothing is added to the numbers. Below 900 px the figures sit in the
text. The figure of chapter 2 (src/site/one_hour.py) runs over both columns.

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
import hashlib
import html
import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

import altair as alt
import numpy as np
import pandas as pd

from src.app import dashboard_charts as ch
from src.app import dashboard_data as dd
from src.app import dashboard_story as story
from src.site import about, cover, explore, one_hour
from src.site import chart_theme as theme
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


@dataclass(frozen=True)
class Block:
    key: str  # name of the CSV and base of the ids in the page
    chart: alt.TopLevelMixin
    table: pd.DataFrame  # shown in the Table tab and downloaded as CSV
    formats: dict[str, Callable[[object], str]]
    sources: list[str]  # files under reports/ and the functions used
    note: str  # how to read the chart (labels only, no result numbers)
    alt_text: str  # read out in place of the drawing
    files: tuple[Path, ...]  # the files under reports/ the chart and table are read from
    case: str  # 'wind', 'solar' or 'both'
    solar_rows: bool = False  # rows named 'Solar: ...' drawn in ochre (chart_theme)
    say: Callable[[dict[str, str]], tuple[str, str]] | None = None  # name and value of a mark
    width: int = FIG_WIDTH  # of the chart on wide screens
    finish: Callable[[str], str] = str  # last change of the finished SVG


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
    **story.BASELINE_NAME,
    **{f"{fam}_{t}_{v}": f"{name}, {TRACKS[t]}, {dd.VARIANTS[v]}"
       for fam, name in (("linear", LINEAR), ("lightgbm", LGBM)) for t in ("A", "B")
       for v in ("uncal", "cal")},
}
HOURLY_FILES = {"fan": dd.hourly_path("fan", "wind"), "decision": dd.hourly_path("decision",
                                                                                  "wind")}


NOT_EVIDENCE = "Illustrative days, not evidence."


def days_block(root: Path) -> Block:
    table = cover.days_table(root)
    first, last = table["time"].iloc[0], table["time"].iloc[-1]
    return Block(
        key="days_wind", chart=cover.days_chart(table),
        table=table.assign(time=table["time"].dt.strftime("%Y-%m-%d %H:%M")),
        formats=dict.fromkeys(cover.COLUMNS, MWH),
        sources=[(f"{HOURLY_FILES['fan'].as_posix()}: the 10%, 25%, 75% and 90% quantiles of "
                  "the calibrated forecast"),
                 (f"{HOURLY_FILES['decision'].as_posix()}: our rule's bid and realized "
                  "generation"),
                 ("The days are the ones the hourly view of the dashboard opens with "
                  "(src/app/dashboard_data.DEFAULT_RANGE); they were not picked for this page"),
                 "Chart: src/site/cover.days_chart"],
        note=(f"{one_hour.window_text(str(first), str(last))}, Türkiye time, {P25}. LightGBM "
              f"with weather forecasts, calibrated ranges. {NOT_EVIDENCE}"),
        alt_text="Five days of wind: the calibrated forecast range, our rule's bid and the "
                 "realized generation, hour by hour",
        files=(HOURLY_FILES["fan"], HOURLY_FILES["decision"]), case="wind",
        width=cover.WIDTH, finish=cover.with_reader)


def hour_chart(curves: pd.DataFrame, paths: pd.DataFrame,
               mwh_range: tuple[float, float]) -> alt.LayerChart:
    """The one-hour chart of the dashboard (src/app/dashboard_charts.hour_chart, same data, light
    colours) turned the way of the figure of chapter 2 (src/site/one_hour.py): quantile level τ
    across, generation up. The guide of a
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
                  "τ across and generation up, as in the figure above it) on "
                  "src/app/dashboard_story.hour_curves (the bids are read off the curve by "
                  "linear interpolation, as in the decision simulation)")],
        note=(f"{P25}, wind, LightGBM B; {dd.WORKED_LABEL}. Blue curves: the 19 forecast "
              "quantiles of the hour (dark: calibrated, light: uncalibrated). Grey path: from "
              "0.5 up to the uncalibrated curve and across to the point-forecast bid; green "
              "path: from τ̂ up to the calibrated curve and across to our rule's bid. Black "
              "line: realized generation."),
        alt_text="Forecast distribution of one hour with the point-forecast bid, the τ̂ bid "
                 "and the realized generation",
        files=(HOURLY_FILES["fan"], HOURLY_FILES["decision"], dd.WORKED_EXAMPLE), case="wind",
        say=lambda v: (v["series"], f"{v['mwh']} MWh at level {v['level']}"))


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
        note=(f"{case.capitalize()}. Pinball loss: the mean error of the 19 quantiles, weighted "
              "by their level; lower is better. QR: quantile regression; A: no weather "
              "inputs; B: with weather forecasts. Grey: baselines; orange: models, "
              f"uncalibrated; blue: models, calibrated. Pale bars: {P25}; solid bars: {P26}."),
        alt_text=f"Pinball loss of every {case} forecasting method in 2025 and 2026",
        files=(dd.FORECAST_QUALITY,), case=case,
        say=lambda v: (f"{v['name']}, {v['period']}", f"{v['pinball_mwh']} MWh"))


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
        note=(f"{case.capitalize()}, LightGBM with weather forecasts (B). For each quantile "
              "level: the share of hours "
              "that fell below it minus the level itself; zero means the probabilities were "
              "right, below zero means too many outcomes above the quantile. Orange: "
              f"uncalibrated; blue: calibrated. Dashed: {P25}; solid: {P26}."),
        alt_text=f"Reliability of the {case} quantiles of LightGBM B, uncalibrated and "
                 "calibrated, 2025 and 2026",
        files=(dd.RELIABILITY,), case=case,
        say=lambda v: (f"{v['variant']}, {v['period']}", v["deviation"]))


def interval_label(v: dict[str, str]) -> tuple[str, str]:
    """Vega formats only the field a mark is placed by; the others arrive as plain numbers."""
    def percent(text: str) -> str:
        if text.endswith("%"):
            return text
        return f"{float(text.replace('−', '-')):.2%}".replace("-", "−")
    value, low, high = (percent(v[k]) for k in
                        ("reduction", "reduction_ci_low_1d", "reduction_ci_high_1d"))
    return f"{v['row']}, {v['period']}", f"{value} (95% interval {low} to {high})"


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
        files=(dd.COMPARISONS,), case="both",
        say=interval_label)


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
        note=(f"{case.capitalize()}, LightGBM with weather forecasts (B). Pale bars: {P25}; "
              f"solid bars: {P26}. Grey: "
              "point-forecast bid; green: our rule; light green: τ̂ bid on uncalibrated "
              "quantiles; purple: median of the calibrated forecast; pale grey: "
              "perfect-foresight bound (not achievable)."),
        alt_text=f"Total imbalance cost of the five bids, {case}, LightGBM B, 2025 and 2026",
        files=(dd.DECISION_TOTALS,), case=case,
        say=lambda v: (f"{v['bid']}, {v['period']}", f"{v['total_cost_million_tl']} million TL"))


# block key -> builder
BLOCKS: dict[str, Callable[[Path], Block]] = {
    "days_wind": days_block,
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
    "forecast range, our bid and realized generation, wind, five days": "days_wind",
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
FILE_NOTES |= {
    dd.hourly_path("fan", "solar"): ("Hourly forecasts of 2025, solar daytime hours, LightGBM B: "
                                     "the 19 uncalibrated quantiles and realized generation."),
    dd.hourly_path("decision", "solar"): ("Hourly decisions of 2025, solar daytime hours, "
                                          "LightGBM B: prices, costs, τ̂, the bids on "
                                          "uncalibrated quantiles and their imbalance cost."),
    about.PROFILES["wind"]: "Mean wind generation of an hour, by year and month, from 2020.",
    about.PROFILES["solar"]: ("Mean solar generation of a daytime hour, by year and month, from "
                              "2020."),
    about.PERIODS: ("First and last day and number of days of the training, validation and test "
                    "periods."),
}
for _name, _note in mr.POSTHOC_NOTES.items():  # the post-hoc tables of the Data view
    FILE_NOTES.setdefault(dd.POSTHOC_DIR / _name, f"Post-hoc: {_note}")


HAT = theme.HAT  # τ̂: tau with a combining circumflex
# MathML in the font of the text: an italic τ (class sym; mathvariant="normal" keeps the letter
# itself, not the mathematical italic τ of another font) under a spacing circumflex (U+02C6)
# that does not stretch: '<mo>^</mo>' is drawn as a tall arrow-like hat in Edge.
HAT_MATHML = ('<math class="hat"><mover accent="true"><mi mathvariant="normal" class="sym">τ</mi>'
              '<mo stretchy="false">ˆ</mo></mover></math>')
HAT_PLAIN = theme.HAT_PLAIN  # in attribute values, which cannot hold markup


def chart_svgs(block: Block) -> tuple[str, str]:
    """The chart of a block for wide screens and for phones, τ̂ placed (chart_theme)."""
    wide, narrow = (theme.fitted_svg(block.chart, width, narrow=phone,
                                     solar_rows=block.solar_rows)
                    for width, phone in ((block.width, False), (NARROW_WIDTH, True)))
    if block.say:
        wide, narrow = theme.mark_labels(wide, block.say), theme.mark_labels(narrow, block.say)
    return block.finish(theme.hats(wide)), block.finish(theme.hats(narrow))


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
    """Percent-encoded: for the numbers of a CSV a quarter shorter than base64."""
    return f"data:{mime},{quote(data, safe=',:;/()+=*|')}"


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


def focus(block: Block, root: Path) -> list[str]:
    """What the takeaway of a chart speaks about, as parts of the marks' labels (a mark stays
    when its label holds one of them; the others are dimmed when the takeaway is read). Read
    from the same cells as the takeaway; [] dims nothing."""
    key = block.key
    if key.startswith("pinball_"):
        case = block.case
        cells = ph.read_cells("pinball.lgbm_b_vs_best_baseline_2026" if case == "wind"
                              else "pinball.lgbm_b_vs_best_baseline_solar_2026", root)
        best = min(ph.BASELINES, key=lambda b: float(cells[b]))
        names = [ph.LGBM_B, best]
        if case == "solar" and ph.resolve("pinball.uncal_lower_solar_2026", root):
            names.append("lightgbm_B_uncal")
        return [f"{METHOD_NAMES[n]}, {P26}" for n in names]
    if key == "comparisons":
        primary = block.table.loc[block.table["technical"].str.startswith("primary"), "row"]
        return [f"{primary.iloc[0]}, {P26}"]
    if key.startswith(("reliability_", "totals_")):
        return [P26]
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
    note = html.escape(block.note).replace(NOT_EVIDENCE, f"<i>{NOT_EVIDENCE}</i>")
    return (f'<figure class="block" id="fig-{uid}" data-key="{block.key}" '
            f'data-case="{block.case}"{takeaway}>'
            f"<figcaption>{fig.title}</figcaption>"
            + tabs_html(uid, block.key, block.table,
                        (cover.figure_html(charts, note) if block.finish is cover.with_reader
                         else f'{charts}<p class="note">{note}</p>'),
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
                  stays: list[str]) -> str:
    attrs = f' id="{tid}"' if tid else ""
    attrs += f' data-case="{case}"' if case else ""
    attrs += f' data-step="{step}"'
    if stays:
        attrs += f' data-focus="{html.escape(json.dumps(stays, ensure_ascii=False))}"'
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


SURPLUS_COLOR, SHORTFALL_COLOR = "#fee391", "#d4b9da"


def schematic_svg(phone: bool = False) -> str:
    """A made-up generation curve around a flat bid: surplus above the bid, shortfall below.
    No data; the shape is a fixed sum of two sines. Drawn once for wide screens and once for
    phones, where the key takes two lines, so that its text keeps its size."""
    w, h, left, right, top, bottom = ((360, 262, 26, 356, 24, 180) if phone else
                                      (640, 250, 40, 620, 16, 196))
    bid = top + 0.52 * (bottom - top)
    t = np.linspace(0, 1, 121)
    shape = 0.55 * np.sin(2 * np.pi * (0.9 * t + 0.05)) + 0.3 * np.sin(2 * np.pi * (2.3 * t))
    ys = bid - (60 if phone else 70) * shape
    xs = left + t * (right - left)
    curve = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys, strict=True))
    area = f"{curve} {right:.1f},{bid:.1f} {left:.1f},{bid:.1f}"
    gray, black = ch.LIGHT.arms["median_uncal"], ch.LIGHT.realized
    size = "narrow" if phone else "wide"

    def line(x: float, y: float, color: str, dash: str = "") -> str:
        return (f'<line x1="{x}" y1="{y}" x2="{x + 20}" y2="{y}" stroke="{color}" '
                f'stroke-width="2.5"{dash}/>')

    def box(x: float, y: float, color: str) -> str:
        return f'<rect x="{x}" y="{y - 7}" width="20" height="14" fill="{color}"/>'

    y0 = h - 40 if phone else h - 22
    y1 = h - 14 if phone else y0
    places = (((0, y0), (178, y0), (0, y1), (178, y1)) if phone else
              ((left, y0), (left + 110, y0), (left + 180, y0), (left + 375, y0)))
    dashed = ' stroke-dasharray="6 4"'
    keys = ((lambda x, y: line(x, y, black), "Realized"),
            (lambda x, y: line(x, y, gray, dashed), "Bid"),
            (lambda x, y: box(x, y, SURPLUS_COLOR), "Surplus: above the bid"),
            (lambda x, y: box(x, y, SHORTFALL_COLOR), "Shortfall: below the bid"))
    legend = "".join(f'{draw(x, y)}<text x="{x + 26}" y="{y + 4}">{text}</text>'
                     for (draw, text), (x, y) in zip(keys, places, strict=True))
    return (
        f'<svg class="schematic chart-{size}" viewBox="0 0 {w} {h}" role="img" '
        'aria-label="Schematic, no data: realized generation above and below a flat bid">'
        f'<defs><clipPath id="above-{size}"><rect x="0" y="0" width="{w}" height="{bid:.1f}"/>'
        f'</clipPath><clipPath id="below-{size}"><rect x="0" y="{bid:.1f}" width="{w}" '
        f'height="{h - bid:.1f}"/></clipPath></defs>'
        f'<polygon points="{area}" fill="{SURPLUS_COLOR}" clip-path="url(#above-{size})"/>'
        f'<polygon points="{area}" fill="{SHORTFALL_COLOR}" clip-path="url(#below-{size})"/>'
        f'<line x1="{left}" y1="{bid:.1f}" x2="{right}" y2="{bid:.1f}" stroke="{gray}" '
        f'stroke-width="2.5"{dashed}/>'
        f'<polyline points="{curve}" fill="none" stroke="{black}" stroke-width="2.5"/>'
        f'<line x1="{left}" y1="{bottom}" x2="{right}" y2="{bottom}" stroke="{theme.GRAPHITE}"/>'
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{bottom}" stroke="{theme.GRAPHITE}"/>'
        f'<text x="{right}" y="{bottom + 18}" text-anchor="end" class="axis-label">Hours of the '
        "delivery day</text>"
        f'<text x="{left - 8}" y="{top + 4}" text-anchor="end" class="axis-label" '
        f'transform="rotate(-90 {left - 8} {top + 4})">Generation</text>'
        f'<text x="{right}" y="{12 if phone else top + 4}" text-anchor="end" class="stamp">'
        "Schematic, no data</text>"
        f"{legend}</svg>")


def markup(text: str) -> str:
    """Escaped text with `code`, [links](https://...) and links to views of the site
    ([Data](#/data))."""
    out = html.escape(text, quote=False)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    return re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+|#/[^)\s]*)\)", r'<a href="\2">\1</a>', out)


def status(text: str) -> str:
    """The status labels of claims in italic (they are never inside a tag or an attribute),
    not broken at their hyphen."""
    for label in STATUS:
        text = text.replace(label, f'<i class="nb">{label}</i>')
    return text


def math_text(text: str) -> str:
    """The symbols of the decision rule in running text: τ in italic, 'c_surplus' and 'c_short'
    with a subscript, and 'τ̂ = 0.386' kept on one line."""
    text = re.sub(r"\bc_(surplus|short)\b", r'<i class="sym">c</i><sub>\1</sub>', text)
    text = re.sub(rf"{HAT} = [\d.]+\d", lambda m: f'<span class="nb">{m.group(0)}</span>', text)
    return re.sub("τ(?!\u0302)", '<i class="sym">τ</i>', text)


def inline(text: str, values: dict[str, str]) -> str:
    parts = []
    for i, part in enumerate(PLACEHOLDER.split(text)):
        if i % 2:  # a placeholder key
            parts.append(html.escape(values[part], quote=False))
        else:
            parts.append(markup(part))
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", "".join(parts))
    return status(math_text(re.sub(r"(?<=\w)'(?=\w)", "’", text)))


def slug(text: str) -> str:
    s = re.sub(r"^\d+\.\s*", "", text).lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def content_keys(text: str) -> list[str]:
    return list(dict.fromkeys(PLACEHOLDER.findall(text)))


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
    name: str  # 'DATA FILES' or 'MORE RESULTS'


@dataclass
class ListRef:
    """A marker of LISTS with its texts: '- name: text' lines and, for a figure, its title."""

    name: str
    title: str
    items: list[tuple[str, str]]


@dataclass
class PictureRef:
    """One chart of the gallery of the Data view: '[PICTURE key] title' and its text."""

    key: str  # key of its block
    title: str
    text: str


@dataclass
class StepRef:
    """One step of 'How it works': '[STEP drawing chapter] title' and its text."""

    drawing: str  # key of cover.DRAWINGS
    chapter: str  # number of the chapter it leads to
    title: str
    text: str


@dataclass
class OneHourRef:
    note: str  # the 'Note: ' line under [ONE HOUR]


@dataclass
class DetailsRef:
    title: str  # the chart after it is closed under this line until opened


@dataclass
class Section:
    sid: str
    title: str
    parts: list = field(default_factory=list)
    text_only: bool = False  # set by resolve()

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
    byline: str = ""
    course: str = ""
    findings: str = ""  # the heading of the list on the cover
    how_to_read: str = ""
    intro: str = ""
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


FIELDS = ("Subtitle", "Byline", "Course", "Findings", "How to read", "Intro")
LISTS = ("EXPLORER", "MAP", "TIMELINE", "YEARS", "WORDS")


def list_ref(name: str, lines: list[str], values: dict[str, str]) -> ListRef:
    title, items = "", []
    for line in lines:
        if line.startswith(TITLE_PREFIX):
            title = inline(line[len(TITLE_PREFIX):], values)
        elif line.startswith("- ") and ": " in line:
            items.append(tuple(inline(part, values) for part in line[2:].split(": ", 1)))
        else:
            raise ValueError(f"content.md: [{name}] takes a title and '- name: text' lines: {line}")
    return ListRef(name, title, items)


def parse(text: str, values: dict[str, str]) -> Site:
    """Blocks of content.md: 'Site: ', '=== route | Label' (a view; 'footer' is the footer,
    one paragraph per block), '# ', the lines of FIELDS, '## ' sections, '- ' lists,
    '[SCHEMATIC: ...]', '[CHART: ...]', '[TAKEAWAY] ', '[TAKEAWAY SOLAR] ', '[STEP ...] ',
    '[FORMULA]', '[ONE HOUR]', '[DETAILS] ', '[PICTURE ...] ', the markers of LISTS,
    '[DATA FILES]', '[MORE RESULTS]' and paragraphs."""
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
            setattr(view, field_name.lower().replace(" ", "_"),
                    inline(joined[len(field_name) + 2:], values))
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
        elif m := re.fullmatch(r"\[STEP (\w+) (\d+)\] (.+)", first):
            target.append(StepRef(m.group(1), m.group(2), inline(m.group(3), values),
                                  inline(joined[len(first) + 1:], values)))
        elif first == "[FORMULA]":
            target.append(one_hour.RULE)
        elif first == "[ONE HOUR]":
            if len(lines) < 2 or not lines[1].startswith("Note: "):
                raise ValueError("[ONE HOUR] needs one line 'Note: ...' under it")
            target.append(OneHourRef(inline(" ".join(lines[1:])[len("Note: "):], values)))
        elif first.startswith("[DETAILS] "):
            target.append(DetailsRef(inline(joined[len("[DETAILS] "):], values)))
        elif m := re.fullmatch(r"\[PICTURE (\w+)\] (.+)", first):
            target.append(PictureRef(m.group(1), inline(m.group(2), values),
                                     inline(joined[len(first) + 1:], values)))
        elif first[1:-1] in LISTS:
            target.append(list_ref(first[1:-1], lines[1:], values))
        elif first in ("[DATA FILES]", "[MORE RESULTS]"):
            target.append(Marker(first[1:-1]))
        else:
            target.append(f"<p>{inline(joined, values)}</p>")
    if [v.route for v in site.views] != list(VIEWS):
        raise ValueError(f"content.md: the views must be {VIEWS}")
    return site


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


def chart_parts(part: ChartRef, tk: TakeawayRef | None, step: int, sid: str, make: Figures,
                values: dict[str, str], root: Path) -> tuple[list[Figure], list[str]]:
    """The figures of a chart (wind, and solar with a 'Solar title: ' line) and its takeaway: one
    for both or, with a '[TAKEAWAY SOLAR] ' block, one per case, which changes with the chart."""
    figs = [make(CHARTS[part.desc], part.title, sid)]
    if part.solar_title is not None:
        figs.append(make(SOLAR_CHARTS[part.desc], part.solar_title, sid))
    if tk is None:
        return figs, []
    if tk.solar_body is None:
        tid = f"tk-{figs[0].uid}"
        for f in figs:
            f.takeaway_id, f.takeaway_keys = tid, tk.keys
        return figs, [takeaway_html(tk.body, values, tid, "", step, focus(figs[0].block, root))]
    if len(figs) != 2:
        raise ValueError(f"[TAKEAWAY SOLAR] after [CHART: {part.desc}], which has no solar title")
    boxes = []
    for f, body, keys in zip(figs, (tk.body, tk.solar_body), (tk.keys, tk.solar_keys),
                             strict=True):
        f.takeaway_id, f.takeaway_keys = f"tk-{f.uid}", keys
        boxes.append(takeaway_html(body, values, f.takeaway_id, f.block.case, step,
                                   focus(f.block, root)))
    return figs, boxes


def chapter_html(sec: Section, make: Figures, values: dict[str, str], root: Path) -> str:
    """A chapter of the story: its heading and text steps on the left, its figure (and Wind |
    Solar switch) on the right, the takeaway as the last step. Below 900 px: one column in the
    order of content.md (text, figure, takeaway). The figure of one hour runs over both columns
    under the text; a chart after a [DETAILS] line is closed under it until opened."""
    out: list[str] = []
    pending: list[str] = []
    step = 0
    layout, show, closed = " text-only", "", ""

    def flush() -> None:
        nonlocal step
        if pending:
            step += 1
            out.append(f'<div class="step" data-step="{step}">{"".join(pending)}</div>')
            pending.clear()

    parts = list(sec.parts)
    while parts:
        part = parts.pop(0)
        if isinstance(part, str):
            pending.append(part)
            continue
        flush()
        if isinstance(part, DetailsRef):
            closed = part.title
            continue
        if not closed and layout != " text-only":
            raise ValueError(f"chapter '{sec.title}' has more than one figure")
        if isinstance(part, OneHourRef):
            layout = " full-figure"
            out.append(one_hour.figure_html(part.note, root))
        elif isinstance(part, SchematicRef):
            layout = ""
            out.append('<div class="figure-col"><figure class="block schematic-block">'
                       f"<figcaption>{part.title}</figcaption>{schematic_svg()}"
                       f"{schematic_svg(phone=True)}</figure></div>")
        elif isinstance(part, ChartRef):
            tk = parts.pop(0) if parts and isinstance(parts[0], TakeawayRef) else None
            step += tk is not None
            figs, boxes = chart_parts(part, tk, step, sec.sid, make, values, root)
            blocks = "".join(block_html(f, root) for f in figs)
            if closed:
                out.append(f'<details class="compare"><summary>{closed}</summary>'
                           f'<div class="compare-body">{blocks}{"".join(boxes)}</div></details>')
                closed = ""
                continue
            layout = ""
            switch = group = ""
            if len(figs) > 1:
                switch, group = switch_html(figs), f' id="grp-{figs[0].uid}"'
                show = ' data-show="wind"'
            out.append(f'<div class="figure-col"{group}>{switch}{blocks}</div>')
            out.extend(boxes)
        else:
            raise TypeError(f"chapter '{sec.title}': {type(part).__name__} not allowed here")
    flush()
    return (f'<section class="chapter{layout}" id="{sec.sid}"{show}>'
            f'<h2><span class="ch-num">{sec.number}</span>{html.escape(sec.name)}</h2>'
            f'{"".join(out)}</section>')


def overview_html(sec: Section, chapters: dict[str, str]) -> str:
    """'How it works': the intro and the steps; `chapters`: number of a chapter -> its id."""
    text = "".join(p for p in sec.parts if isinstance(p, str))
    steps = [(p.drawing, p.title, p.text, chapters[p.chapter]) for p in sec.parts
             if isinstance(p, StepRef)]
    return (f'<section class="overview" id="{sec.sid}"><h2>{html.escape(sec.name)}</h2>'
            f'<div class="lede">{text}</div>{cover.steps_html(steps)}</section>')


def file_rows(path: Path, root: Path) -> int:
    return len(dd.read_report(path, root))


def path_html(path: Path) -> str:
    return re.sub(r"([/_])", r"\1<wbr>", html.escape(path.as_posix()))


PICTURE = (372, 176)  # of a chart in the gallery: a third of the text width at 1280 px


def gallery_html(pictures: list[PictureRef], site: Site) -> str:
    """Data view: every chart of the story as a small picture that opens it in a dialog; without
    the script the link goes to its place in the story. A chart with a wind and a solar version
    is one picture: the dialog has their switch."""
    figs = {f.uid: f for f in site.figures}
    opened = {p.key for p in pictures} | {SOLAR_CHARTS[d] for d, k in CHARTS.items()
                                          if d in SOLAR_CHARTS and k in {p.key for p in pictures}}
    if opened != set(BLOCKS) or len(pictures) != len({p.key for p in pictures}):
        raise ValueError("content.md: the pictures do not show every chart once")
    items = []
    for p in pictures:
        block = figs[p.key].block
        svg = theme.inline(theme.picture(block.chart, *PICTURE, solar_rows=block.solar_rows),
                           f"pic-{p.key}", "pic", "")
        svg = svg.replace(' role="img" aria-label=""', ' aria-hidden="true"', 1)
        items.append(f'<li><a href="#/story/fig-{p.key}" data-open="{p.key}">{svg}'
                     f'<span class="pic-title">{p.title}</span></a><p>{p.text}</p></li>')
    return f'<ul class="gallery">{"".join(items)}</ul>'


def explorer_html(part: ListRef, root: Path) -> str:
    says = dict(part.items)
    if list(says) != list(explore.CASES):
        raise ValueError(f"content.md: [EXPLORER] needs the lines {explore.CASES}")
    return explore.explorer_html(case_switch_html(list(explore.CASES)), says, root)


def part_html(part: about.Part, title: str, cls: str, root: Path) -> str:
    """A figure of the About view with the same line of tabs as the charts of the story."""
    return (f'<figure class="block {cls}" id="fig-{part.key}"><figcaption>{title}</figcaption>'
            + tabs_html(part.key, part.key, part.table, part.chart,
                        table_html(part.table, part.formats), sources_html(part.sources, [], root))
            + "</figure>")


def used_files(site: Site, keys: list[str], more: list[mr.Entry]) -> list[Path]:
    files = {p for f in site.figures for p in f.block.files}
    files |= {c.file for k in keys for c in ph.PLACEHOLDERS[k].cells.values()}
    files |= {*explore.FILES, *about.FILES}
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
    return (f'<details class="more-entry lvl-3" id="files"><summary><h3>The {len(rows)} files'
            '</h3></summary><div class="more-body"><div class="table-frame">'
            '<div class="table-wrap files"><table><thead><tr><th scope="col">File</th>'
            '<th scope="col">Contents</th><th scope="col" class="num">Rows</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div></div></div></details>')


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


def entry_html(e: mr.Entry, level: int, root: Path) -> str:
    """A closed entry (<details>): its title and one line are the summary; opened, a Wind | Solar
    switch when it has a wind and a solar item, then the blocks."""
    cases = [i.case for i in e.items]
    if len(cases) > 1 and cases != ["wind", "solar"]:
        raise ValueError(f"{e.key}: items {cases}, expected wind and solar")
    show = ' data-show="wind"' if len(cases) > 1 else ""
    switch = case_switch_html(cases) if len(cases) > 1 else ""
    text = f"<code>{html.escape(e.text)}</code>" if e.group else html.escape(e.text)
    return (f'<details class="more-entry lvl-{level}" id="more-{e.key}"{show}>'
            f'<summary><h{level} id="more-{e.key}-h">{html_text(e.title)}</h{level}>'
            f'<span class="more-text">{text}</span></summary><div class="more-body">{switch}'
            + "".join(more_item_html(e, i, root) for i in e.items) + "</div></details>")


def more_html(entries: list[mr.Entry], root: Path) -> str:
    """Data view, More results. The post-hoc tables come last, together under one entry with
    their label: the diagnostics, then the checks of the recomputed numbers."""
    groups = [e.group for e in entries]
    if groups != sorted(groups, key=("", "posthoc", "checks").index):
        raise ValueError(f"the entries of More results are out of order: {groups}")
    for e in entries:
        if (e.group == "") != all(i.label == "" for i in e.items):
            raise ValueError(f"{e.key}: post-hoc tables belong to a post-hoc group")

    def group(name: str, level: int) -> str:
        return "".join(entry_html(e, level, root) for e in entries if e.group == name)

    return (f'<div class="more">{group("", 3)}'
            '<details class="more-entry lvl-3" id="more-posthoc"><summary><h3>Looked at after the '
            f'test</h3><span class="more-text">Diagnostics and checks, {status(mr.POSTHOC)}.</span>'
            f'</summary><div class="more-body">{group("posthoc", 4)}'
            '<h4 class="more-group" id="more-checks">Checks of recomputed numbers</h4>'
            f'{group("checks", 4)}</div></details></div>')


def html_text(text: str) -> str:
    return html.escape(text, quote=False)


def section_html(sec: Section) -> str:
    return (f'<section id="{sec.sid}"><h2>{html.escape(sec.name)}</h2>'
            f'{"".join(sec.parts)}</section>')


def resolve(site: Site, values: dict[str, str], keys: list[str], root: Path) -> None:
    """The cover and the story chapters with their figures first (the Data view shows them), then
    the parts of the Data and About views."""
    make = Figures(site, root)
    story_view = site.view("story")
    story_view.html[""] = first_screen_html(story_view, make, root)
    chapters = {sec.number: sec.sid for sec in story_view.sections}
    for sec in story_view.sections:
        story_view.html[sec.sid] = (chapter_html(sec, make, values, root) if sec.number
                                    else overview_html(sec, chapters))
    more = mr.entries(root)
    markers = {"DATA FILES": lambda: data_files_html(site, keys, more, root),
               "MORE RESULTS": lambda: more_html(more, root)}
    lists = {"EXPLORER": lambda p: explorer_html(p, root),
             "MAP": lambda p: about.map_html(dict(p.items)["note"]),
             "TIMELINE": lambda p: part_html(about.timeline(p.items, root), p.title, "timeline",
                                             root),
             "YEARS": lambda p: part_html(about.years(p.items, root), p.title, "years-block", root),
             "WORDS": lambda p: about.words_html(p.items)}

    def rendered(parts: list) -> list[str]:
        out, pictures = [], [p for p in parts if isinstance(p, PictureRef)]
        for part in parts:
            if isinstance(part, Marker):
                out.append(markers[part.name]())
            elif isinstance(part, ListRef):
                out.append(lists[part.name](part))
            elif isinstance(part, PictureRef):
                if part is pictures[0]:
                    out.append(gallery_html(pictures, site))
            elif isinstance(part, str):
                out.append(part)
            else:
                raise TypeError(f"{type(part).__name__} only in the story")
        return out

    for v in site.views[1:]:
        v.head = rendered(v.head)
        for sec in v.sections:
            sec.text_only = all(isinstance(p, str) for p in sec.parts)
            sec.parts = rendered(sec.parts)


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
b{font-weight:600}
sub{font-size:.72em;line-height:0;vertical-align:-.28em}
.nb{white-space:nowrap}
math{font-family:Literata,Georgia,serif;font-size:1em}
math.hat mo{font-style:italic}
code{font-family:inherit;font-size:.92em;overflow-wrap:anywhere}
h1,h2,h3{font-weight:560;margin:0}
p{margin:0 0 16px}
p,li{text-wrap:pretty}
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
/* cover */
.cover{padding:32px 0 88px}
.cover-grid{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));column-gap:24px}
.cover h1{grid-column:1/span 8;font-size:60px;line-height:63px;letter-spacing:-0.01em;
  text-wrap:balance}
.subtitle{grid-column:9/span 4;align-self:end;font-size:20px;line-height:28px;margin:0 0 4px}
.byline{grid-column:1/-1;font-size:15px;line-height:22px;color:#636363;margin:14px 0 26px}
.byline span{display:block;color:#000}
.cover-fig{grid-column:1/span 8;min-width:0}
.cover-fig .block figcaption{margin-bottom:6px}
.cover-fig svg.chart-wide{max-width:none}
.cover-fig .table-wrap{max-height:420px;overflow:auto}
.cover-key{list-style:none;padding:0;margin:0 0 10px;display:flex;flex-wrap:wrap;
  gap:2px 22px;font-size:14px;line-height:20px}
.cover-key li{display:flex;align-items:center;gap:8px;margin:0}
.cover-key .swatch{flex:none}
#days-plot{cursor:crosshair;touch-action:pan-y}
#days-plot:focus{outline:none}
#days-plot:focus-visible{outline:2px solid #000;outline-offset:4px}
.reader{visibility:hidden}
.reader.on{visibility:visible}
.reader path{fill:none;stroke:#000;stroke-width:1;stroke-dasharray:2 3}
.reader circle{fill:#fff;stroke:#000;stroke-width:2}
.hour-read{font-size:14px;line-height:20px;margin:4px 0 0;
  font-variant-numeric:lining-nums tabular-nums}
.hour-read:empty{display:none}
.cover .note{margin-top:2px}
.findings{grid-column:9/span 4}
.findings h2{font-size:24px;line-height:30px;margin:0 0 14px}
.findings ul{list-style:none;padding:0;margin:0}
.findings li{margin:0 0 14px}
.how-read{font-size:14px;line-height:20px;color:#636363;margin:0}
/* how it works */
.overview{margin:0 0 128px}
.overview>h2{font-size:36px;line-height:40px;margin:0 0 20px}
.lede p{font-size:21px;line-height:31px;max-width:38em;margin:0}
.steps{list-style:none;padding:0;margin:40px 0 0;display:grid;
  grid-template-columns:repeat(4,minmax(0,1fr));column-gap:24px}
.steps li{margin:0;display:grid;grid-row:span 3;grid-template-rows:subgrid;row-gap:0;
  align-items:start}
.steps h3{font-size:21px;line-height:28px;margin:14px 0 6px}
.steps p{margin:0}
.step-drawing{display:block;width:100%;max-width:300px;height:auto;font-size:13px}
.step-drawing .soft{fill:#636363}
.step-drawing .on-ink{fill:#fff}
.drawn-note{font-size:14px;line-height:20px;color:#636363;margin:20px 0 0}
/* one hour (chapter 2) */
.hour{grid-column:1/-1;display:grid;grid-template-columns:subgrid;margin:16px 0 0;
  align-items:start}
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
.frac,.rule{font-size:21px;width:fit-content;margin:0 0 8px;
  font-variant-numeric:lining-nums tabular-nums}
.rule{font-size:24px;margin:8px 0 22px}
.rule mtext{font-size:.68em}
.frac-note,.fig-note{font-size:14px;line-height:20px;color:#636363;margin:0 0 8px}
.fig-note{margin:12px 0 0;max-width:46em}
details.sources{margin-top:24px;font-size:14px;line-height:20px}
.sources summary,.compare summary{cursor:pointer;text-decoration:underline;
  text-decoration-thickness:1px;text-underline-offset:3px;list-style-position:inside}
.compare{grid-column:1/-1;margin:28px 0 0}
.compare-body{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));column-gap:24px;
  margin:20px 0 0}
.compare .block{grid-column:1/span 7}
.compare .takeaway{grid-column:9/span 4}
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
/* the one movement of the page: the generation of the five days is drawn once */
@media screen and (prefers-reduced-motion:no-preference){
  .cover .came:not(.drawn){stroke-dasharray:1;stroke-dashoffset:1;
    animation:draw 1.8s cubic-bezier(.35,.1,.3,1) .3s forwards}
  svg.marks .role-mark>*{transition:opacity .2s}
}
@keyframes draw{to{stroke-dashoffset:0}}
/* story */
.story{padding-bottom:48px}
.chapter{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));
  grid-template-rows:auto auto auto auto 1fr;column-gap:24px;margin:0 0 112px}
.chapter.full-figure{grid-template-rows:none}
.chapter:last-child{margin-bottom:40px}
.chapter>h2,.chapter>.step,.chapter>.takeaway{grid-column:1/span 5;max-width:34em}
.chapter>h2{font-size:36px;line-height:40px;margin:0 0 24px;text-wrap:balance}
.ch-num{display:block;font-size:18px;line-height:24px;color:#636363;font-weight:400;
  font-variant-numeric:lining-nums tabular-nums;margin-bottom:8px}
.chapter>.step{padding-bottom:9vh}
.chapter:not(:has(>.takeaway))>.step{padding-bottom:0}
.takeaway p{font-size:21px;line-height:31px;margin:0}
.figure-col{grid-column:6/-1;grid-row:1/-1;align-self:start;position:sticky;top:80px;
  padding-left:24px;min-width:0}
.chapter:is(.text-only,.full-figure)>h2{grid-column:1/span 7}
.chapter:is(.text-only,.full-figure)>.step{grid-column:1/span 7;max-width:38em;
  padding-bottom:0}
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
/* the value of the bar, dot or line under the pointer */
.tip{position:fixed;z-index:30;max-width:min(320px,calc(100vw - 16px));margin:0;padding:5px 9px;
  background:#fff;border:1px solid #636363;border-radius:4px;font-size:14px;line-height:20px;
  font-variant-numeric:lining-nums tabular-nums;pointer-events:none}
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
td.num,th.num{font-weight:400}
svg.schematic{width:100%;height:auto;font-size:13px}
.schematic text{fill:#000}
.schematic .axis-label{fill:#636363}
.schematic .stamp{font-style:italic;fill:#636363}
/* reference views */
.ref{padding-top:48px;padding-bottom:72px}
.ref h1{font-size:60px;line-height:63px;letter-spacing:-0.01em;margin:0 0 16px}
.ref .intro{font-size:21px;line-height:30px;color:#636363;max-width:40em;margin:0 0 48px}
.ref section{margin:0 0 56px}
.ref section>h2{font-size:36px;line-height:40px;margin:0 0 24px}
.ref section>p,.ref section>ul:not(.gallery){max-width:38em}
.ref h3{font-size:21px;line-height:30px;margin:32px 0 4px}
.ref h3 .ch-num{display:inline-block;margin:0 12px 0 0;font-size:21px;line-height:30px}
.gallery{list-style:none;padding:0;margin:32px 0 0;display:grid;
  grid-template-columns:repeat(3,minmax(0,1fr));gap:44px 24px}
.gallery li{margin:0}
.gallery a{display:block;text-decoration:none}
.gallery svg{display:block;width:100%;height:auto}
.pic-title{display:block;margin:14px 0 2px;font-weight:560;text-decoration:underline;
  text-decoration-thickness:1px;text-underline-offset:3px}
.gallery a:hover .pic-title{text-decoration-thickness:2px}
.gallery p{margin:0;font-size:16px;line-height:25px;color:#636363}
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
.more-entry>summary:hover :is(h3,h4){text-decoration:underline;text-underline-offset:4px;
  text-decoration-thickness:1px}
.more-entry>summary:focus-visible{outline:2px solid #000;outline-offset:2px}
.more-entry>summary :is(h3,h4){margin:0}
.ref .more-entry h4{font-size:18px;line-height:27px}
.more-text{display:block;margin:2px 0 0;color:#636363}
.more-body{padding:0 0 32px 28px}
.more-entry .case-switch{margin:0 0 4px}
.ref .more-group{font-size:20px;line-height:28px;margin:40px 0 12px}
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
.files table{width:100%;font-size:14px;line-height:20px}
.files td:first-child{width:32%}
.chart-dialog{width:min(760px,calc(100vw - 32px));max-height:calc(100vh - 32px);
  padding:20px 24px 24px;border:1px solid #636363;border-radius:4px}
.chart-dialog::backdrop{background:rgba(255,255,255,.88)}
.dlg-head{display:flex;align-items:center;gap:8px;font-size:14px;margin:0 0 18px}
.dlg-head button{font:inherit;font-size:14px;background:#fff;color:#000;border:1px solid #636363;
  border-radius:4px;padding:3px 12px;cursor:pointer}
.dlg-head button:hover{background:#f2f2f2}
.dlg-head button:disabled{color:#969696;border-color:#bdbdbd;background:#fff;cursor:default}
.dlg-count{color:#636363;margin-left:4px}
.dlg-close{margin-left:auto}
.dlg-foot{font-size:14px;line-height:20px;margin:18px 0 0}
.dlg-body .takeaway{margin-top:16px}
/* footer */
.site-footer{border-top:1px solid #ebebeb;padding:32px 0 44px}
.site-footer .wrap{display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px 32px}
.site-footer p{margin:0}
@media (max-width:1100px){
  .wrap{padding-left:32px;padding-right:32px}
  .cover h1{font-size:48px;line-height:52px}
  .findings li,.steps p{font-size:16px;line-height:25px}
}
@media (max-width:899px){
  .cover-grid{display:block}
  .cover{padding-bottom:64px}
  .subtitle{margin:12px 0 0}
  .byline{margin-bottom:24px}
  .findings{margin-top:40px;max-width:34em}
  .findings li{font-size:18px;line-height:28px}
  .overview{margin-bottom:88px}
  .steps{grid-template-columns:repeat(2,minmax(0,1fr))}
  .steps li:nth-child(n+3) .step-drawing{margin-top:32px}
  .hour,.compare-body{display:block}
  .readout{margin-top:28px;max-width:34em}
  .compare .takeaway{margin-top:20px}
  .chapter{display:block;margin:0 0 80px}
  .chapter>.step{padding-bottom:0}
  .figure-col{position:static;padding:8px 0 24px}
  .masthead{position:static}
  .gallery{grid-template-columns:repeat(2,minmax(0,1fr))}
}
@media (max-width:559px){
  body{font-size:17px}
  .wrap{padding-left:16px;padding-right:16px}
  .masthead .wrap{flex-direction:column;gap:2px;padding-top:14px}
  .masthead nav a{margin:0 24px 0 0}
  .cover{padding-top:20px}
  .cover h1,.ref h1{font-size:36px;line-height:40px}
  .subtitle{font-size:18px;line-height:26px}
  .findings li,.steps p{font-size:17px;line-height:27px}
  .live,.takeaway p,.lede p{font-size:18px;line-height:28px}
  .overview>h2,.chapter>h2,.ref section>h2{font-size:28px;line-height:34px}
  .steps{grid-template-columns:minmax(0,1fr)}
  .steps li+li .step-drawing{margin-top:32px}
  .rule{font-size:19px}
  #plot{min-height:360px}
  svg.chart-wide{display:none}
  svg.chart-narrow{display:block;max-width:430px}
  .panels.small{grid-template-columns:minmax(0,1fr)}
  .gallery{gap:28px 16px}
  .gallery p{display:none}
  .pic-title{font-size:16px;line-height:23px;margin-top:8px}
  .ref .intro{font-size:18px;line-height:28px}
  .key ul{grid-template-columns:minmax(0,1fr)}
  .more-body{padding-left:0}  /* the charts and tables keep the full width */
  .files thead{display:none}
  .files tr{display:block;padding:10px 0;border-bottom:1px solid #ebebeb}
  .files td{display:block;border:0;padding:0;width:auto!important;text-align:left}
  .files td.num::after{content:" rows"}
  .chart-dialog{padding:16px}
}
"""

PRINT_CSS = r"""
/* print: the view shown, in one column; a chart, a takeaway or a step stays on one page, a
   heading with the text under it */
@media print{
  @page{margin:16mm 15mm}
  body{font-size:11pt;line-height:1.45}
  .masthead,.skip,.case-switch,.tabs>label,.tab-link,.hour-read,.sources,.tip,.screen,
  .compare:not([open]),.day-nav,.day-hover{display:none!important}
  .sw,.ramp,.map-area i{-webkit-print-color-adjust:exact;print-color-adjust:exact}
  .wrap{padding:0}
  .cover{padding:0 0 24px}
  .cover h1,.ref h1{font-size:28pt;line-height:1.1}
  .overview,.chapter,.ref section{margin:0 0 28px}
  .overview>h2,.chapter>h2,.ref section>h2{font-size:18pt;line-height:1.2;margin:0 0 10px}
  .lede p,.live,.takeaway p,.subtitle{font-size:12.5pt;line-height:1.4}
  .findings li,.steps p{font-size:11pt;line-height:1.4}
  .steps{margin-top:16px}
  .cover-grid,.chapter,.hour,.compare-body,.day-row,.about-top,.years{display:block}
  .map{padding:16px 0 0}
  #day-plot{min-height:0}
  #day-plot svg{height:auto}
  .figure-col{position:static!important;padding:0 0 12px}
  .chapter>[data-step]{padding-bottom:12px!important}
  .chapter>.step,.chapter:is(.text-only,.full-figure)>.step,.chapter>.takeaway,.lede p,.note,
  .fig-note,.readout,.findings{max-width:none}
  h1,h2,h3,h4,figcaption,.block figcaption{break-after:avoid;break-inside:avoid}
  .block,.plot-col,.readout,.takeaway,.steps li,.findings li,.chapter li,.year-box,.day-side,.map,
  .gallery li,.words>div,.ends section{break-inside:avoid}
  p{orphans:3;widows:3}
  svg.marks .dim{opacity:1}
  .site-footer{padding:12px 0 0;break-inside:avoid}
}
"""

DAYS_JS = r"""
(function () {
  "use strict";
  /* the five days of the cover: the numbers of the hour under the pointer, or of the hour chosen
     with the arrow keys, read from the table of the figure */
  var d = document, plot = d.getElementById("days-plot"), out = d.getElementById("hour-read");
  if (!plot || !out) return;
  function list(nodes, fn) { return Array.prototype.map.call(nodes, fn); }
  var MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
                "September", "October", "November", "December"];
  var HINT = (window.matchMedia("(hover: none)").matches ? "Tap" : "Point at") +
    " an hour to read its numbers.";
  var rows = list(plot.closest("figure").querySelectorAll("tbody tr"), function (tr) {
    return list(tr.cells, function (c) { return c.textContent; });
  });
  var charts = list(plot.querySelectorAll("svg"), function (svg) {
    var line = svg.querySelector(".came"), n = line.getAttribute("d").match(/-?[\d.]+/g).map(Number);
    var pts = [];
    for (var i = 0; i + 1 < n.length; i += 2) pts.push([n[i], n[i + 1]]);
    line.addEventListener("animationend", function () { line.classList.add("drawn"); });
    return {svg: svg, line: line, pts: pts, reader: svg.querySelector(".reader")};
  });
  var last = rows.length - 1, at = -1;
  if (charts.some(function (c) { return c.pts.length !== rows.length; })) return;

  function when(t) {  /* '2025-08-01 14:00' */
    var p = t.split(/[- ]/);
    return Number(p[2]) + " " + MONTHS[Number(p[1]) - 1] + " " + p[0] + ", " + p[3];
  }
  function read(i) {
    at = Math.min(Math.max(i, 0), last);
    var r = rows[at];
    out.textContent = when(r[0]) + ": 80% range " + r[1] + " to " + r[4] + " MWh, our bid " +
      r[5] + " MWh, generation " + r[6] + " MWh.";
    charts.forEach(function (c) {
      c.reader.setAttribute("transform", "translate(" + c.pts[at][0] + ",0)");
      c.reader.querySelector("circle").setAttribute("cy", c.pts[at][1]);
      c.reader.classList.add("on");
    });
    plot.setAttribute("aria-valuenow", String(at));
    plot.setAttribute("aria-valuetext", out.textContent);
  }
  function rest() {
    out.textContent = HINT;
    charts.forEach(function (c) { c.reader.classList.remove("on"); });
  }
  function hourAt(clientX) {
    var c = charts.filter(function (k) { return k.svg.getClientRects().length > 0; })[0];
    var m = c.line.getScreenCTM(), x = (clientX - m.e) / m.a;
    return Math.round((x - c.pts[0][0]) / (c.pts[last][0] - c.pts[0][0]) * last);
  }
  plot.addEventListener("pointerdown", function (e) { read(hourAt(e.clientX)); });
  plot.addEventListener("pointermove", function (e) {
    if (e.pointerType === "mouse" || e.buttons) read(hourAt(e.clientX));
  });
  plot.addEventListener("pointerleave", function (e) {
    if (e.pointerType === "mouse" && !plot.matches(":focus-visible")) rest();
  });
  plot.addEventListener("focus", function () { if (plot.matches(":focus-visible")) read(Math.max(at, 0)); });
  plot.addEventListener("blur", rest);
  plot.addEventListener("keydown", function (e) {
    var by = {ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, PageUp: 24, PageDown: -24,
              Home: -last, End: last}[e.key];
    if (!by) return;
    read(at + by);
    e.preventDefault();
  });
  var role = {role: "slider", tabindex: "0", "aria-label": "Hour of the five days",
              "aria-valuemin": "0", "aria-valuemax": String(last), "aria-valuenow": "0"};
  Object.keys(role).forEach(function (k) { plot.setAttribute(k, role[k]); });
  rest();
})();
"""

ONE_HOUR_JS = r"""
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
  var state = {t: TH, width: 0};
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
    el("line", {x1: x0, x2: x1, y1: V(Y), y2: V(Y), "class": "realized"}, svg);
    var fixed = [
      el("text", {x: x0 + 2, y: V(Y) - 9, "text-anchor": "start", "class": "lab"}, svg,
         "Generation came in at " + fmt(Y, 1) + " MWh"),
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
         gap: el("line", {"class": "gap"}, lines),
         gapText: el("text", {"class": "lab-g gap-label", "text-anchor": "start"}, g),
         ring: el("circle", {r: 12, "class": "ring"}, g),
         handle: el("circle", {r: 7, "class": "handle"}, g),
         thumb: el("path", {"class": "thumb"}, g)};
    var hit = el("rect", {x: x0, y: yTop - 10, width: x1 - x0, height: yBot - yTop + 10,
                          "class": "hit"}, svg);
    hit.addEventListener("pointerdown", down);
    hit.addEventListener("pointermove", move);
    hit.addEventListener("pointerup", up);
    hit.addEventListener("pointercancel", up);
    update(state.t);
    document.documentElement.setAttribute("data-hour", "ready");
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

TIP_JS = r"""
(function () {
  "use strict";
  /* the name and value of the bar, dot or line under the pointer: the label of the mark */
  var d = document, hat = d.querySelector("math.hat"), tip = d.createElement("p"), on = null;
  tip.className = "tip";
  tip.setAttribute("aria-hidden", "true");
  tip.hidden = true;
  d.body.appendChild(tip);
  function hide() { tip.hidden = true; on = null; }
  function show(mark, x, y) {
    if (mark !== on) {
      on = mark;
      tip.textContent = "";
      mark.getAttribute("aria-label").split("%(hat)s").forEach(function (part, i) {
        if (i) tip.appendChild(hat.cloneNode(true));
        tip.appendChild(d.createTextNode(part));
      });
      (mark.closest("dialog") || d.body).appendChild(tip);
      tip.hidden = false;
    }
    var w = tip.offsetWidth, h = tip.offsetHeight, above = y - h - 14;
    tip.style.left = Math.max(8, Math.min(x - w / 2, window.innerWidth - w - 8)) + "px";
    tip.style.top = (above < 8 ? y + 20 : above) + "px";
  }
  function look(e) {
    var mark = e.target.closest ? e.target.closest("svg.marks .role-mark > [aria-label]") : null;
    if (mark) show(mark, e.clientX, e.clientY); else if (on) hide();
  }
  d.addEventListener("pointermove", look, {passive: true});
  d.addEventListener("pointerdown", look, {passive: true});
  d.addEventListener("scroll", hide, {passive: true, capture: true});
})();
""".replace("%(hat)s", HAT_PLAIN)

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
    var step = chapter.getAttribute("data-active") || "1", stays = [];
    all('.takeaway[data-step="' + step + '"]', chapter).filter(shown).forEach(function (t) {
      stays = stays.concat(JSON.parse(t.getAttribute("data-focus") || "[]"));
    });
    var on = wide.matches && stays.length > 0;
    all("svg.marks .role-mark > [aria-label]", chapter).forEach(function (m) {
      var label = m.getAttribute("aria-label");
      m.classList.toggle("dim", on && !stays.some(function (s) { return label.indexOf(s) >= 0; }));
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

  /* a chart of the story in the dialog, with its takeaway; one with a wind and a solar version
     comes with their switch. Previous and Next follow the pictures of the Data view. */
  var opened = "";
  function pictures() {
    return all("a[data-open]").map(function (a) { return a.getAttribute("data-open"); });
  }
  function turn(n) { var next = pictures()[pictures().indexOf(opened) + n]; if (next) openBlock(next); }
  function openBlock(uid) {
    var fig = d.getElementById("fig-" + uid), group = d.getElementById("grp-" + uid);
    if (!dlg || !dlg.showModal || !fig) return false;
    var body = dlg.querySelector(".dlg-body"), says = [];
    var parts = group ? all(".case-switch, .block", group) : [fig];
    parts.forEach(function (el) {
      var tk = d.getElementById(el.getAttribute("data-takeaway"));
      if (tk && says.indexOf(tk) < 0) says.push(tk);
    });
    opened = uid;
    body.textContent = "";
    body.removeAttribute("data-show");
    parts.concat(says).forEach(function (el) {
      var c = el.cloneNode(true);
      [c].concat(all("[id]", c)).forEach(function (n) { if (n.id) n.id += "-dlg"; });
      all("label[for]", c).forEach(function (n) { n.htmlFor += "-dlg"; });
      all("input[name]", c).forEach(function (n) { n.name += "-dlg"; });
      all(".dim", c).forEach(function (n) { n.classList.remove("dim"); });
      all("[role=slider]", c).forEach(function (n) {
        n.removeAttribute("role");
        n.removeAttribute("tabindex");
      });
      all(".reader, .hour-read", c).forEach(function (n) { n.remove(); });
      c.removeAttribute("data-step");
      body.appendChild(c);
    });
    if (group) setCase(body, "wind");
    dlg.querySelector(".dlg-page").setAttribute("href", "#/story/fig-" + uid);
    var order = pictures(), at = order.indexOf(uid);
    dlg.querySelector(".dlg-count").textContent = (at + 1) + " of " + order.length;
    all("[data-turn]", dlg).forEach(function (b) {
      b.disabled = !order[at + Number(b.getAttribute("data-turn"))];
    });
    if (!dlg.open) dlg.showModal();
    dlg.scrollTop = 0;
    all("[data-fade]", body).forEach(function (w) { w.removeAttribute("data-fade"); });
    fades(body);
    return true;
  }

  /* The reading position is kept in the entry of the browser history: Back, Forward and a
     reload return to it; a link goes to its element or to the top of its view. */
  function keep() {
    try { history.replaceState({y: Math.round(window.scrollY)}, ""); }
    catch (e) { /* refused in some frames: every link still works */ }
  }
  function kept() {
    var s = history.state;
    return s && typeof s.y === "number" ? s.y : null;
  }

  /* `y`: the position to return to (null: a link was followed); `first`: the page opens */
  function show(y, first) {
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
    d.dispatchEvent(new Event("viewshown"));  /* what is drawn to its width (the explorer) */
    var target = r.id && d.getElementById(r.id);
    if (target && viewOf(target) === r.view) {
      for (var p = target; p; p = p.parentElement) if (p.tagName === "DETAILS") p.open = true;
      var fig = target.closest("figure[data-case]"), chapter = fig && fig.closest("[data-show]");
      if (chapter) setCase(chapter, fig.getAttribute("data-case"));
      fades();
      if (y === null) target.scrollIntoView();
    } else if (y === null && !first) {
      window.scrollTo(0, 0);
      var h1 = d.querySelector("#view-" + r.view + " h1");
      if (h1) h1.focus({preventScroll: true});
    }
    if (y !== null) window.scrollTo(0, y);
  }

  function start() {
    dlg = d.getElementById("chart-dialog");
    all("a[data-open]").forEach(function (a) {
      a.addEventListener("click", function (e) { if (openBlock(a.getAttribute("data-open"))) e.preventDefault(); });
    });
    all("[data-turn]", dlg).forEach(function (b) {
      b.addEventListener("click", function () { turn(Number(b.getAttribute("data-turn"))); });
    });
    dlg.addEventListener("keydown", function (e) {
      if (e.target.tagName !== "INPUT" && (e.key === "ArrowRight" || e.key === "ArrowLeft")) {
        turn(e.key === "ArrowRight" ? 1 : -1);
      }
    });
    dlg.querySelector(".dlg-close").addEventListener("click", function () { dlg.close(); });
    dlg.querySelector(".dlg-page").addEventListener("click", function () { dlg.close(); });
    dlg.addEventListener("click", function (e) { if (e.target === dlg) dlg.close(); });
    dlg.addEventListener("close", function () { dlg.querySelector(".dlg-body").textContent = ""; });
    all('a[href^="#/"]').forEach(function (a) {
      a.addEventListener("click", function () {
        if (a.getAttribute("href") === location.hash) show(null); else keep();
      });
    });
    window.addEventListener("hashchange", function () { show(kept()); });
    var place = kept(), still = 0;
    if ("scrollRestoration" in history) history.scrollRestoration = "manual";
    window.addEventListener("scroll", function () {
      clearTimeout(still);
      still = setTimeout(keep, 200);
    }, {passive: true});
    /* opening an entry, a tab or the other case shows tables that measured 0 */
    d.addEventListener("toggle", function (e) { fades(e.target); }, true);
    d.addEventListener("change", function () { fades(); });
    d.addEventListener("click", function (e) {
      var b = e.target.closest && e.target.closest(".case-switch button");
      if (!b) return;
      setCase(b.closest("[data-show]"), b.getAttribute("data-case"));
      fades();
    });
    fitSticky();
    show(place, true);
    fades();
    watchSteps();
    all(".chapter").forEach(follow);
    window.addEventListener("resize", refresh);
    window.addEventListener("load", refresh);
    if (d.fonts && d.fonts.ready) d.fonts.ready.then(function () {
      refresh();
      if (place !== null) window.scrollTo(0, place);  /* the lines have their final height */
    });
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


def first_screen_html(v: View, make: Figures, root: Path) -> str:
    """The cover: its head in content.md holds one chart and the list of findings."""
    if [type(p) for p in v.head] != [ChartRef, str]:
        raise ValueError("content.md: the head of the story needs one chart and one list")
    chart, findings = v.head
    figure = block_html(make(CHARTS[chart.desc], chart.title, ""), root)
    return cover.cover_html(v.h1, v.subtitle, v.byline, v.course, figure, v.findings, findings,
                            v.how_to_read)


def story_html(site: Site) -> str:
    v = site.view("story")
    chapters = "".join(v.html[s.sid] for s in v.sections)
    return (f'<section class="view" id="view-story" data-route="story">{v.html[""]}'
            f'<div class="wrap story">{chapters}</div></section>')


def reference_html(v: View) -> str:
    """The Data or the About view. Text before its first section stands beside the title (the map
    of About); the sections of text alone that end a view stand side by side."""
    title = f'<h1 tabindex="-1">{html.escape(v.label)}</h1>'
    title += f'<p class="intro">{v.intro}</p>' if v.intro else ""
    if v.head:
        title = f'<div class="about-top"><div>{title}</div>{"".join(v.head)}</div>'
    last = len(v.sections)
    while last and v.sections[last - 1].text_only:
        last -= 1
    ends = "".join(section_html(s) for s in v.sections[last:])
    return (f'<section class="view" id="view-{v.route}" data-route="{v.route}">'
            f'<div class="wrap ref">{title}{"".join(section_html(s) for s in v.sections[:last])}'
            + (f'<div class="ends">{ends}</div>' if ends else "") + "</div></section>")


def footer_html(site: Site) -> str:
    paras = "".join(f"<p>{p}</p>" for p in site.footer)
    return f'<footer class="site-footer"><div class="wrap">{paras}</div></footer>'


DIALOG = ('<dialog id="chart-dialog" class="chart-dialog" aria-label="Chart with its table, '
          'sources and CSV"><div class="dlg-head"><button type="button" data-turn="-1">Previous'
          '</button><button type="button" data-turn="1">Next</button><span class="dlg-count">'
          '</span><button type="button" class="dlg-close" autofocus>Close</button></div>'
          '<div class="dlg-body"></div><p class="dlg-foot"><a class="dlg-page" href="#/">Read '
          'about it in the story</a></p></dialog>')


def render(site: Site, root: Path) -> str:
    alias_ids = {}
    for name, number in ALIASES.items():
        secs = [s for s in site.view("story").sections if s.number == str(number)]
        alias_ids[name] = secs[0].sid if secs else ""
    script = (SITE_JS.replace("%(name)s", json.dumps(site.name, ensure_ascii=False))
              .replace("%(views)s", json.dumps({v.route: v.label for v in site.views},
                                               ensure_ascii=False))
              .replace("%(aliases)s", json.dumps(alias_ids)))
    views = story_html(site) + "".join(reference_html(v) for v in site.views[1:])
    return html_hats(
        "<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(site.name)}</title>\n"
        f"<style>\n{one_hour.font_faces(root)}\n{CSS}{explore.CSS}{about.CSS}{PRINT_CSS}"
        "</style>\n</head>\n<body>\n"
        f'{header_html(site)}\n<main id="main">{views}</main>\n{footer_html(site)}\n'
        f"{DIALOG}\n"
        f'<script type="application/json" id="hour-data">{one_hour.hour_data(root)}</script>\n'
        f'<script type="application/json" id="year-data">{explore.year_data(root)}</script>\n'
        f"<script>{DAYS_JS}{ONE_HOUR_JS}{TIP_JS}{explore.JS}{script}</script>\n</body>\n"
        "</html>\n")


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
