"""The figures of the About view (docs/SITE_DESIGN.md, D-62).

- The map: Türkiye with the five places whose weather forecasts the models read.
- One day of bids: three real days of wind on a line of time that is drawn to scale, with the
  four moments between the weather forecast and the cost.
- The years: monthly mean generation of wind and sun since 2020, with the years the models learned
  on, the year their settings were chosen on and the year of the test.

Every value is read from a file under reports/; the outline of the country is
src/site/turkiye.json (Natural Earth, public domain). The texts are in src/site/content.md.
"""

from __future__ import annotations

import html
import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import altair as alt
import numpy as np
import pandas as pd

from src.app import dashboard_data as dd
from src.site import chart_theme as theme
from src.site import cover
from src.site.more_results import MWH

ROOT = dd.ROOT
OUTLINE = Path(__file__).with_name("turkiye.json")
PROFILES = {case: Path(f"reports/eda/normalization_check/{case}_monthly_profile_raw.csv")
            for case in ("wind", "solar")}
PERIODS = Path("reports/forecast_setup/periods.csv")
FILES = (*PROFILES.values(), PERIODS)
COLORS = {"wind": theme.INK, "solar": theme.SOLAR}


@dataclass(frozen=True)
class Part:
    """A figure of the About view: its chart (HTML), table and sources."""

    key: str
    chart: str
    table: pd.DataFrame
    formats: dict[str, Callable[[object], str]]
    sources: list[str]
    files: tuple[Path, ...]


# ---- the map

# the places of the weather forecasts (src/features/info_set.py, src/data/probe_weather.py):
# latitude, longitude and case
PLACES = {"Çanakkale": (40.15, 26.41, "wind"), "Balıkesir": (39.65, 27.89, "wind"),
          "İzmir": (38.42, 27.14, "wind"), "Konya": (37.87, 32.48, "solar"),
          "Şanlıurfa": (37.16, 38.80, "solar")}
WEST, EAST, SOUTH, NORTH = 25.6, 44.9, 35.75, 42.15
SQUEEZE = math.cos(math.radians((SOUTH + NORTH) / 2))  # a degree across against a degree up
MAP_WIDTH = 690
MAP_HEIGHT = round(MAP_WIDTH * (NORTH - SOUTH) / ((EAST - WEST) * SQUEEZE))


def share(lat: float, lon: float) -> tuple[float, float]:
    """Place on the map: share of its width from the left and of its height from the top."""
    return (lon - WEST) / (EAST - WEST), (NORTH - lat) / (NORTH - SOUTH)


def map_html(note: str) -> str:
    """The country as one shape; the names are text over it, so they keep their size."""
    path = ""
    for ring in json.loads(OUTLINE.read_text(encoding="utf-8"))["rings"]:
        points = [share(lat, lon) for lon, lat in ring]
        path += "M" + "L".join(f"{x * MAP_WIDTH:.1f} {y * MAP_HEIGHT:.1f}" for x, y in points) + "Z"
    names = ""
    for name, (lat, lon, case) in PLACES.items():
        x, y = share(lat, lon)
        names += (f'<li style="left:{x:.2%};top:{y:.2%}"><i style="background:{COLORS[case]}"></i>'
                  f"<span>{name}</span></li>")
    return (f'<figure class="map"><div class="map-area"><svg viewBox="0 0 {MAP_WIDTH} {MAP_HEIGHT}" '
            f'aria-hidden="true"><path d="{path}" fill="{theme.GRID}"/></svg><ul>{names}</ul></div>'
            f"<figcaption>{note}</figcaption></figure>")


# ---- one day of bids

FIRST = pd.Timestamp(dd.DEFAULT_RANGE[0])
DELIVERY = FIRST + timedelta(days=2)
# the four moments: hours after the start of the drawing and name (docs/FORECAST_SETUP.md: the
# weather run starts at 12:00 UTC two days ahead, 15:00 in Türkiye; the origin is 10:00 on the day
# before delivery)
WEATHER_RUN, ORIGIN = FIRST + timedelta(hours=15), FIRST + timedelta(days=1, hours=10)
END = DELIVERY + timedelta(days=1)
AFTER = 14  # hours of room behind the delivery day, where nothing is to scale
MAX_MWH, LABEL_MWH = 12000, 10000
UNKNOWN = "#bdbdbd"


def hours_from_start(t: pd.Timestamp) -> int:
    return int((t - WEATHER_RUN) / timedelta(hours=1))


MOMENTS = {"weather": hours_from_start(WEATHER_RUN), "bid": hours_from_start(ORIGIN),
           "delivery": hours_from_start(DELIVERY), "cost": hours_from_start(END)}


def date_text(t: pd.Timestamp) -> str:
    return f"{t.day} {t:%B}"


def moment_names() -> dict[str, str]:
    return {"weather": f"{date_text(WEATHER_RUN)}, {WEATHER_RUN:%H:%M}",
            "bid": f"{date_text(ORIGIN)}, {ORIGIN:%H:%M}", "delivery": date_text(DELIVERY),
            "cost": f"After {date_text(DELIVERY)}"}


def timeline_table(root: Path = ROOT) -> pd.DataFrame:
    """The hours drawn: generation from the weather run to the end of the delivery day, and the
    range and the bid of the delivery day only."""
    table = cover.days_table(root)
    table = table[(table["time"] >= WEATHER_RUN) & (table["time"] < END)].reset_index(drop=True)
    if len(table) != MOMENTS["cost"]:
        raise ValueError(f"{len(table)} hours for the line of time, expected {MOMENTS['cost']}")
    forecast = [c for c in table.columns if c not in ("time", "generation_mwh")]
    table.loc[table["time"] < DELIVERY, forecast] = np.nan
    return table


def timeline_svg(table: pd.DataFrame, phone: bool) -> str:
    """To scale up to the end of the delivery day. On wide screens the texts of the moments stand
    in columns of the same widths under it; on phones each moment has a number."""
    width, top, base = (360, 30, 170) if phone else (1160, 16, 186)
    px = width / (MOMENTS["cost"] + (0 if phone else AFTER))

    def x(hour: float) -> float:
        return hour * px

    def y(mwh: float) -> float:
        return base - mwh / MAX_MWH * (base - top)

    def line(rows: pd.DataFrame, column: str) -> str:
        return "M" + "L".join(f"{x(i):.1f},{y(v):.1f}" for i, v in rows[column].items())

    def area(rows: pd.DataFrame, low: str, high: str, color: str) -> str:
        back = [f"{x(i):.1f},{y(v):.1f}" for i, v in rows[low].items()][::-1]
        return f'<path d="{line(rows, high)}L{"L".join(back)}Z" fill="{color}"/>'

    bid, day = MOMENTS["bid"], MOMENTS["delivery"]
    known, dark, delivery = table.iloc[:bid], table.iloc[bid - 1:day + 1], table.iloc[day:]
    end = x(MOMENTS["cost"])
    level = f"{y(LABEL_MWH):.1f}"
    out = [f'<line x1="0" x2="{end:.1f}" y1="{level}" y2="{level}" class="grid"/>',
           f'<text x="8" y="{y(LABEL_MWH) - 5:.1f}" class="tick">{LABEL_MWH:,} MWh</text>',
           area(delivery, "q10_mwh", "q90_mwh", cover.RANGE_80),
           area(delivery, "q25_mwh", "q75_mwh", cover.RANGE_50)]
    for rows, column, color, stroke in ((delivery, "our_bid_mwh", cover.BID, 2),
                                        (dark, "generation_mwh", UNKNOWN, 1.5),
                                        (known, "generation_mwh", cover.GENERATION, 2.25),
                                        (delivery, "generation_mwh", cover.GENERATION, 2.25)):
        out.append(f'<path d="{line(rows, column)}" fill="none" stroke="{color}" '
                   f'stroke-width="{stroke}" stroke-linejoin="round"/>')
    out.append(f'<line x1="0" x2="{end:.1f}" y1="{base}" y2="{base}" class="axis"/>')
    if not phone:
        out.append(f'<line x1="{end:.1f}" x2="{width}" y1="{base}" y2="{base}" class="axis" '
                   'stroke-dasharray="3 4"/>')
        out.append(f'<text x="{(x(bid) + x(day)) / 2:.1f}" y="{base - 12}" text-anchor="middle" '
                   'class="lab-g">not known yet</text>')
    for n, hour in enumerate(MOMENTS.values(), start=1):
        at = min(max(x(hour), 0.5), width - 0.5)
        out.append(f'<line x1="{at:.1f}" x2="{at:.1f}" y1="{top - 6}" y2="{base}" class="axis"/>')
        if phone:
            anchor = "start" if n == 1 else "end" if n == len(MOMENTS) else "middle"
            out.append(f'<text x="{x(hour):.1f}" y="{top - 12}" text-anchor="{anchor}" '
                       f'class="lab">{n}</text>')
    label = (f"Three days of wind: generation until the bid, the forecast range and the bid for "
             f"{date_text(DELIVERY)}, and what was generated")
    return (f'<svg class="chart-{"narrow" if phone else "wide"}" viewBox="0 0 {width} {base + 1}" '
            f'role="img" aria-label="{label}">{"".join(out)}</svg>')


def timeline(texts: list[tuple[str, str]], root: Path = ROOT) -> Part:
    """`texts`: (moment, HTML) in the order of MOMENTS."""
    if [name for name, _ in texts] != list(MOMENTS):
        raise ValueError(f"content.md: the moments must be {list(MOMENTS)}")
    table, names = timeline_table(root), moment_names()
    steps = "".join(f"<li><h3>{names[name]}</h3><p>{text}</p></li>" for name, text in texts)
    chart = (cover.key_html() + timeline_svg(table, False) + timeline_svg(table, True)
             + f'<ol class="moments">{steps}</ol><p class="note">{FIRST.day} to '
             f"{date_text(DELIVERY)} {DELIVERY.year}, Türkiye time, {dd.PERIODS[2025]}: the first "
             "three days of the cover. LightGBM with weather forecasts, calibrated ranges. "
             "<i>One day is an illustration, not evidence.</i></p>")
    fan, decision = (dd.hourly_path(kind, "wind") for kind in ("fan", "decision"))
    return Part(
        key="one_day_of_bids", chart=chart,
        table=table.assign(time=table["time"].dt.strftime("%Y-%m-%d %H:%M")),
        formats=dict.fromkeys(cover.COLUMNS, MWH),
        sources=[(f"{fan.as_posix()}: the quantiles of the calibrated forecast for "
                  f"{date_text(DELIVERY)} {DELIVERY.year}"),
                 f"{decision.as_posix()}: our bid and the realized generation",
                 "docs/FORECAST_SETUP.md: the hours of the weather forecast and of the bid",
                 "Chart: src/site/about.timeline_svg (the first three days of the cover)"],
        files=(fan, decision))


# ---- the years

PHASES = {"train": "learn", "validation": "choose", "test": "test"}


def phase_starts(root: Path = ROOT) -> dict[str, pd.Timestamp]:
    """First day of the training, validation and test years, the same for wind and solar."""
    periods = dd.read_report(PERIODS, root)
    starts = periods.groupby("period")["start"].min()
    return {phase: pd.Timestamp(starts[phase]) for phase in PHASES}


def years_table(root: Path = ROOT) -> pd.DataFrame:
    """One row per month: mean generation of an hour, wind over all hours and solar over the
    daytime hours, as saved."""
    columns = {}
    for case, path in PROFILES.items():
        wide = dd.read_report(path, root).set_index("year")
        long = wide.rename(columns=int).stack().dropna()
        long.index = [pd.Timestamp(year=y, month=m, day=1) for y, m in long.index]
        columns[f"{case}_mwh"] = long.sort_index()
    return pd.DataFrame(columns).rename_axis("month").reset_index()


def years_chart(table: pd.DataFrame, starts: dict[str, pd.Timestamp]) -> alt.LayerChart:
    """Two lines; the names of the three phases stand at the top, each behind the line of its
    first day."""
    top = float(math.ceil(table.drop(columns="month").to_numpy(dtype=float)[~np.isnan(
        table.drop(columns="month").to_numpy(dtype=float))].max() / 2000) * 2000)
    x = alt.X("month:T", title=None, axis=alt.Axis(
        tickCount=alt.TimeIntervalStep(interval="year", step=1), tickSize=16, labelAlign="left",
        labelOffset=4, labelPadding=-10, labelBound=False, labelOverlap=False, grid=False,
        labelExpr="timeFormat(datum.value, width < 400 ? '’%y' : '%Y')"))

    def y(column: str) -> alt.Y:
        return alt.Y(f"{column}:Q", title="MWh in an hour",
                     scale=alt.Scale(domain=[0, top], nice=False),
                     axis=alt.Axis(titleAngle=0, titleAlign="left", titleAnchor="end", titleX=-40,
                                   titleY=-22, format=",.0f",
                                   values=list(range(0, int(top) + 1, 4000))))

    base = alt.Chart(table).encode(x=x)
    phases = alt.Chart(pd.DataFrame({"month": list(starts.values()),
                                     "name": [PHASES[p] for p in starts]})).encode(x="month:T")
    return alt.layer(
        phases.transform_filter("datum.name != 'learn'").mark_rule(
            color=theme.GRAPHITE, strokeDash=[2, 3]),
        phases.mark_text(align="left", baseline="top", dx=4, dy=2, color=theme.INK,
                         fontSize=alt.expr("width < 400 ? 11 : 14")).encode(y=alt.value(0), text="name:N"),
        *(base.mark_line(color=color, strokeWidth=2).encode(y=y(f"{case}_mwh"))
          for case, color in COLORS.items()),
    ).properties(height=300)


def years(texts: list[tuple[str, str]], root: Path = ROOT) -> Part:
    """`texts`: (phase, HTML) in the order of PHASES."""
    if [name for name, _ in texts] != list(PHASES):
        raise ValueError(f"content.md: the phases must be {list(PHASES)}")
    table, starts = years_table(root), phase_starts(root)
    chart = years_chart(table, starts)
    label = html.escape("Monthly mean generation of wind and solar since 2020, with the years of "
                        "learning, choosing and testing")
    svgs = "".join(
        theme.inline(theme.fitted_svg(chart, width, narrow=phone, aria=False), f"years-{name}",
                     f"chart-{name}", label)
        for name, width, phone in (("wide", cover.WIDTH, False), ("narrow", 360, True)))
    key = cover.key_html((("Wind, all hours", "line", COLORS["wind"]),
                          ("Solar, daytime hours", "line", COLORS["solar"])))
    last = {"train": starts["validation"].year - 1, "validation": None, "test": None}
    names = {p: f"{PHASES[p].capitalize()}: {starts[p].year}"
                + (f" to {last[p]}" if last[p] else "") for p in PHASES}
    phases = "".join(f"<div><h3>{names[name]}</h3><p>{text}</p></div>" for name, text in texts)
    return Part(
        key="monthly_generation",
        chart=(f'<div class="years"><div class="years-fig">{key}{svgs}</div>'
               f'<div class="phases">{phases}</div></div>'),
        table=table.assign(month=table["month"].dt.strftime("%Y-%m")),
        formats=dict.fromkeys(("wind_mwh", "solar_mwh"), MWH),
        sources=[f"{PROFILES['wind'].as_posix()}: mean of the hours of each month, wind",
                 f"{PROFILES['solar'].as_posix()}: mean of the daytime hours of each month, solar",
                 f"{PERIODS.as_posix()}: first day of the three periods",
                 "Chart: src/site/about.years_chart"],
        files=(*PROFILES.values(), PERIODS))


def words_html(words: list[tuple[str, str]]) -> str:
    """The glossary: (term, meaning), both HTML."""
    rows = "".join(f"<div><dt>{term}</dt><dd>{text}</dd></div>" for term, text in words)
    return f'<dl class="words">{rows}</dl>'


CSS = r"""
/* the About view */
.about-top{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));column-gap:24px;
  align-items:center;margin:0 0 104px}
.about-top>div{grid-column:1/span 5}
.ref .about-top h1{margin:0 0 24px}
.ref .about-top .intro{font-size:24px;line-height:35px;color:#000;margin:0;max-width:none}
.map{grid-column:6/-1;margin:0;padding-left:24px}
.map-area{position:relative}
.map-area svg{display:block;width:100%;height:auto}
.map-area ul{list-style:none;margin:0;padding:0;font-size:15px;line-height:20px}
.map-area li{position:absolute;margin:0;display:flex;align-items:center;gap:6px;
  transform:translate(-6px,-50%);white-space:nowrap}
.map-area li i{width:12px;height:12px;border-radius:50%;border:1.5px solid #fff}
.map figcaption{font-size:14px;line-height:20px;color:#636363;margin:10px 0 0;max-width:44em}
#view-about section{margin:0 0 104px}
.moments{list-style:none;margin:0;padding:0;display:grid;
  grid-template-columns:%(columns)s}
.moments li{margin:0;padding:12px 20px 4px 11px;border-left:1px solid #636363}
.ref .moments h3{font-size:18px;line-height:26px;margin:0 0 4px}
.moments p{font-size:16px;line-height:25px;margin:0}
.timeline svg:is(.chart-wide,.chart-narrow){display:block;width:100%;height:auto;
  overflow:visible}
.timeline svg.chart-wide{max-width:none}
.timeline svg.chart-narrow{display:none}
.timeline .cover-key{margin:0 0 14px}
.timeline .tabs,.years-block .tabs{margin-top:0}
.years{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));column-gap:24px}
.years-fig{grid-column:1/span 8;min-width:0}
.years-fig svg.chart-wide{max-width:none}
.phases{grid-column:9/span 4;padding-top:30px}
.ref .phases h3{font-size:21px;line-height:28px;margin:0 0 4px}
.phases p{margin:0 0 20px}
.words{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:22px 48px;margin:0;
  max-width:1080px}
.words dt{font-weight:560}
.words dd{margin:0}
.ends{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:40px 48px;
  border-top:1px solid #ebebeb;padding-top:40px}
#view-about .ends section{margin:0}
.ref .ends h2{font-size:21px;line-height:28px;margin:0 0 6px}
.ends :is(p,li){font-size:16px;line-height:25px}
.ends p{margin:0 0 10px}
@media (max-width:1100px){
  .ref .about-top .intro{font-size:21px;line-height:31px}
}
@media (max-width:899px){
  .about-top{display:block;margin:0 0 72px}
  .map{padding:32px 0 0;max-width:640px}
  #view-about section{margin:0 0 72px}
  .years{display:block}
  .phases{padding-top:24px;max-width:34em}
  .ends{grid-template-columns:repeat(2,minmax(0,1fr))}
  .timeline svg.chart-wide{display:none}
  .timeline svg.chart-narrow{display:block;max-width:560px}
  .moments{display:block;list-style:decimal;padding-left:1.3em;margin-top:18px;max-width:34em}
  .moments li{border:0;padding:0 0 14px 6px}
  .moments li::marker{font-weight:560}
}
@media (min-width:560px) and (max-width:899px){  /* the drawing for phones, larger: its text is not */
  .timeline svg.chart-narrow .tick{font-size:8px}
  .timeline svg.chart-narrow .lab{font-size:9.5px}
}
@media (max-width:559px){
  .ref .about-top .intro{font-size:19px;line-height:29px}
  .map-area ul{font-size:13px}
  .map-area li i{width:10px;height:10px}
  .map-area li:first-child span{position:relative;top:-7px}
  .words,.ends{grid-template-columns:minmax(0,1fr)}
}
""".replace("%(columns)s", " ".join(
    f"{b - a}fr" for a, b in zip(MOMENTS.values(), [*list(MOMENTS.values())[1:],
                                                    MOMENTS["cost"] + AFTER], strict=True)))
