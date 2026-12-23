"""The explorer of the Data view (docs/SITE_DESIGN.md, D-62): any day of 2025.

- The year in one picture: a column per day and a row per hour, darker where more was generated,
  and under it a bar per day for the cost difference between the two bids.
- The chosen day: the forecast range, both bids and the generation by hour, what the day cost, its
  table and its CSV.

Every number is a cell of the hourly files of the dashboard (2025 validation); the hours of 2026
were not saved (D-53). Here MWh are rounded to whole numbers and the hours of a day are added up:
generation, cost of each bid, hours inside the 80% range (its limits included, as in the
evaluation). The page script (JS) draws and formats these numbers and computes no others than the
difference of the two costs. Solar: the calibrated hours were not saved either, so its range and
its bid are those of the forecast before calibration, as in the dashboard.
"""

from __future__ import annotations

import base64
import html
import json
import math
import struct
import zlib
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd

from src.app import dashboard_data as dd
from src.site import chart_theme as theme
from src.site import cover

ROOT = dd.ROOT
CASES = ("wind", "solar")
YEAR, DAYS, HOURS = 2025, 365, 24
START = dd.DEFAULT_RANGE[0]  # the day shown first: the first day of the cover, not a chosen one
FILES = tuple(dd.hourly_path(kind, case) for case in CASES for kind in ("fan", "decision"))
OURS, POINT = cover.BID, "#737373"  # our bid as on the cover; the grey of the point-forecast bid

# darker for more: the wind in a sea blue apart from the blue of the forecasts, the sun in the
# ochre of the solar charts
RAMPS = {"wind": ("#e8f2f7", "#bcd9e5", "#88b6ca", "#548ba5", "#2d627c", "#173c4f", "#081b26"),
         "solar": ("#fff1d8", "#f8d193", "#e0a74a", "#b97d1a", "#865607", "#533204", "#2b1802")}
STEPS = 120  # shades of a ramp; index 0 of the picture is white: an hour without a forecast
BAR_UNIT = 1e5  # one unit of the bars: 100,000 TL


def columns(case: str) -> dict[str, tuple[str, str]]:
    """Name in the table and the CSV -> (file, column) of an hour, in the order embedded."""
    v = dd.WHATIF_KIND[case]  # 'cal' for wind, 'uncal' for solar
    return {"q10_mwh": ("fan", f"{v}_0.1"), "q25_mwh": ("fan", f"{v}_0.25"),
            "q75_mwh": ("fan", f"{v}_0.75"), "q90_mwh": ("fan", f"{v}_0.9"),
            "our_bid_mwh": ("decision", f"bid_tau_{v}"),
            "point_bid_mwh": ("decision", "bid_median_uncal"),
            "generation_mwh": ("decision", "y_mwh")}


@dataclass(frozen=True)
class Year:
    case: str
    hours: pd.DataFrame  # one row per saved hour: day (0 to 364), hour and the columns above
    days: pd.DataFrame  # one row per day: first hour, hours, generation, inside, ours, point


@cache
def read_year(case: str, root: Path = ROOT) -> Year:
    frames = dict(zip(("fan", "decision"), dd.read_case(case, root), strict=True))
    time = dd.wall_time(frames["fan"].index)
    if set(time.year) != {YEAR}:
        raise ValueError(f"{case}: hours outside {YEAR}")
    hours = pd.DataFrame({"day": time.dayofyear - 1, "hour": time.hour,
                          **{name: frames[f][c].to_numpy()
                             for name, (f, c) in columns(case).items()}})
    y = hours["generation_mwh"]
    v, dec = dd.WHATIF_KIND[case], frames["decision"]
    by_day = hours.assign(
        inside=(y >= hours["q10_mwh"]) & (y <= hours["q90_mwh"]),
        ours=dec[f"cost_tau_{v}"].to_numpy(), point=dec["cost_median_uncal"].to_numpy(),
    ).groupby("day")
    days = pd.DataFrame({"first": by_day["hour"].min(), "last": by_day["hour"].max(),
                         # fsum: the sum of a day can end in .5, and is then rounded the same
                         # way with every version of Python and pandas
                         "count": by_day.size(), "generation": by_day["generation_mwh"].agg(math.fsum),
                         "inside": by_day["inside"].sum(), "ours": by_day["ours"].agg(math.fsum),
                         "point": by_day["point"].agg(math.fsum)})
    if (days["last"] - days["first"] + 1 != days["count"]).any():
        raise ValueError(f"{case}: a day with a missing hour")
    days = days.drop(columns="last").reindex(range(DAYS), fill_value=0)
    return Year(case, hours, days)


def cheaper_days(case: str, root: Path = ROOT) -> tuple[int, int]:
    """Days on which our bid cost less than the point-forecast bid, and days with a forecast."""
    days = read_year(case, root).days
    with_forecast = days[days["count"] > 0]
    return int((with_forecast["ours"] < with_forecast["point"]).sum()), len(with_forecast)


def day_of(index: int) -> date:
    return date(YEAR, 1, 1) + timedelta(days=int(index))


def picks(case: str, root: Path = ROOT) -> list[tuple[str, int]]:
    """Days worth a look: (text of the button, day of the year from 0)."""
    days = read_year(case, root).days
    days = days[days["count"] > 0]
    saved = days["point"] - days["ours"]
    return [("Largest saving", int(saved.idxmax())), ("Largest extra cost", int(saved.idxmin())),
            ("Most generation", int(days["generation"].idxmax())),
            ("Least generation", int(days["generation"].idxmin()))]


def scale(case: str, root: Path = ROOT) -> tuple[int, int]:
    """Top of the vertical scale of the day chart and the step of its labels, in MWh."""
    most = float(read_year(case, root).hours[list(columns(case))].to_numpy().max())
    step = 2000 if most <= 12000 else 4000
    return int(np.ceil(most / step) * step), step


def year_data(root: Path = ROOT) -> str:
    """The numbers of the page script (JSON): per case the hours one after the other, seven
    whole numbers each (little-endian 16-bit integers in base64), and the sums of the days."""
    cases = {}
    for case in CASES:
        year = read_year(case, root)
        values = np.rint(year.hours[list(columns(case))].to_numpy())
        if np.abs(values).max() >= 2 ** 15:
            raise ValueError(f"{case}: a value does not fit 16 bits")
        top, step = scale(case, root)
        cases[case] = {"top": top, "step": step,
                       "mwh": base64.b64encode(values.astype("<i2").tobytes()).decode("ascii"),
                       **{c: np.rint(year.days[c]).astype(int).tolist()
                          for c in ("first", "count", "generation", "inside", "ours", "point")}}
    return json.dumps({"year": YEAR, "days": DAYS, "day": START.timetuple().tm_yday - 1,
                       "series": list(columns("wind")), "cases": cases}, separators=(",", ":"))


# ---- the picture of the year


def shades(case: str) -> list[str]:
    """White, then STEPS shades from the first to the last colour of the ramp."""
    stops = np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in RAMPS[case]], dtype=float)
    at = np.linspace(0, len(stops) - 1, STEPS)
    rgb = np.stack([np.interp(at, range(len(stops)), stops[:, k]) for k in range(3)], axis=1)
    return ["#ffffff", *("#{:02x}{:02x}{:02x}".format(*c) for c in np.rint(rgb).astype(int))]


def pixels(case: str, root: Path = ROOT) -> np.ndarray:
    """HOURS x DAYS indices into the shades: 0 without a value, else 1 (nothing generated) to
    STEPS (the most generated in an hour of the year)."""
    hours = read_year(case, root).hours
    y = hours["generation_mwh"].to_numpy()
    out = np.zeros((HOURS, DAYS), dtype=np.uint8)
    out[hours["hour"], hours["day"]] = 1 + np.rint(y / y.max() * (STEPS - 1)).astype(np.uint8)
    return out


def png(image: np.ndarray, colors: list[str]) -> bytes:
    """An 8-bit PNG with a palette. The pixels are stored, not compressed: the bytes then do not
    depend on the version of zlib, and two builds give the same page on every computer."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(
            ">I", zlib.crc32(kind + data))

    height, width = image.shape
    raw = b"".join(b"\0" + row.tobytes() for row in image)
    stored = (b"\x78\x01\x01" + struct.pack("<HH", len(raw), len(raw) ^ 0xFFFF) + raw
              + struct.pack(">I", zlib.adler32(raw)))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0))
            + chunk(b"PLTE", bytes.fromhex("".join(c[1:] for c in colors)))
            + chunk(b"IDAT", stored) + chunk(b"IEND", b""))


def saved(case: str, root: Path = ROOT) -> pd.Series:
    """What our bid saved against the point-forecast bid on each day, TL (negative: it cost
    more; 0 on the days without a forecast)."""
    days = read_year(case, root).days
    return days["point"] - days["ours"]


def bar_scale(root: Path = ROOT) -> tuple[int, int]:
    """Units of BAR_UNIT above and below the zero line, the same for wind and solar."""
    both = pd.concat([saved(case, root) for case in CASES]) / BAR_UNIT
    return int(np.ceil(both.max())), int(np.ceil(-both.min()))


def bars_svg(case: str, root: Path = ROOT) -> str:
    """A bar per day: up in the colour of our bid where it cost less, down in the grey of the
    point-forecast bid where that one cost less."""
    up, down = bar_scale(root)
    paths = {OURS: "", POINT: ""}
    for day, v in enumerate(saved(case, root) / BAR_UNIT):
        h = round(float(v), 1)
        if h:
            paths[OURS if h > 0 else POINT] += f"M{day} {up}v{-h:g}h1v{h:g}z"
    lines = "".join(f'<path d="M0 {up - v}H{DAYS}" stroke="{theme.GRID}"/>' for v in (100, -100))
    return (f'<svg class="year-bars" viewBox="0 0 {DAYS} {up + down}" '
            'preserveAspectRatio="none" aria-hidden="true">' + lines
            + "".join(f'<path fill="{c}" d="{p}"/>' for c, p in paths.items())
            + f'<path d="M0 {up}H{DAYS}" stroke="{theme.GRAPHITE}"/></svg>')


def percent(x: float) -> str:
    return f"{x * 100:.4g}%"


def year_html(case: str, root: Path = ROOT) -> str:
    """The picture of one case; its labels are text beside it, so they keep their size."""
    year = read_year(case, root)
    data = base64.b64encode(png(pixels(case, root), shades(case))).decode("ascii")
    hours = "".join(f'<span style="top:{percent(h / HOURS)}">{h:02d}:00</span>'
                    for h in (0, 6, 12, 18))
    months = "".join(
        f'<li style="left:{percent((date(YEAR, m, 1) - date(YEAR, 1, 1)).days / DAYS)}">'
        f"{date(YEAR, m, 1):%b}<span>{date(YEAR, m, 1):%B}</span></li>" for m in range(1, 13))
    up, down = bar_scale(root)
    money = "".join(f'<span style="top:{percent((up - v) / (up + down))}">{text}</span>'
                    for v, text in ((100, "10 M TL"), (0, "0"), (-100, "10 M TL")))
    most = year.hours["generation_mwh"].max()
    ramp = ",".join(RAMPS[case])
    return (f'<div class="year" data-case="{case}">'
            f'<div class="year-hours" aria-hidden="true">{hours}</div>'
            f'<img class="year-map" alt="" width="{DAYS}" height="{HOURS}" '
            f'src="data:image/png;base64,{data}">'
            f'<ol class="year-months" aria-hidden="true">{months}</ol>'
            f'<div class="year-money" aria-hidden="true">{money}</div>{bars_svg(case, root)}'
            '<p class="year-key"><span>0 <i class="ramp" '
            f'style="background:linear-gradient(to right,{ramp})"></i> {most:,.0f} MWh in an '
            'hour</span><span><i class="sw none"></i>no forecast</span>'
            f'<span><i class="sw" style="background:{OURS}"></i>our bid cost less'
            f'</span><span><i class="sw" style="background:{POINT}"></i>the point-forecast bid '
            "cost less</span></p></div>")


# ---- the chosen day

KEY = (("80% range", "area", cover.RANGE_80), ("50% range", "area", cover.RANGE_50),
       ("Our bid", "line", OURS), ("Point-forecast bid", "line", POINT),
       ("Generation", "line", cover.GENERATION))
FACTS = (("generation", "Generated"), ("inside", "Hours inside the 80% range"),
         ("ours", "Cost of our bid"), ("point", "Cost of the point-forecast bid"))
NOTES = {
    "wind": ("Wind, 2025 validation, Türkiye time. LightGBM with weather forecasts, calibrated "
             "ranges."),
    "solar": ("Solar, daytime hours, 2025 validation, Türkiye time. LightGBM with weather "
              "forecasts, ranges and bid before calibration: the calibrated hours were not "
              "saved."),
}


def sources_html(root: Path = ROOT) -> str:
    items = []
    for case in CASES:
        fan, dec = (dd.hourly_path(kind, case).as_posix() for kind in ("fan", "decision"))
        cols = columns(case)
        quantiles = ", ".join(c for f, c in cols.values() if f == "fan")
        bids = ", ".join(c for f, c in cols.values() if f == "decision")
        v = dd.WHATIF_KIND[case]
        items.append(f"<li>{case.capitalize()}: <code>{fan}</code> ({quantiles}) and "
                     f"<code>{dec}</code> ({bids}; cost_tau_{v}, cost_median_uncal).</li>")
    return (f"<ul>{''.join(items)}</ul><p>MWh are rounded to whole numbers. The numbers of a day "
            "are the sums of its saved hours, made by <code>src/site/explore.py</code> when the "
            f"page is built (code version {html.escape(dd.git_commit(root) or 'unknown')}).</p>")


def day_html(root: Path = ROOT) -> str:
    """The figure of the chosen day (filled by the page script) and what it cost."""
    tabs = "".join(
        f'<input type="radio" class="t-{name}" name="tabs-day" id="tab-day-{name}"'
        f'{" checked" if name == "chart" else ""}><label for="tab-day-{name}">{text}</label>'
        for name, text in (("chart", "Chart"), ("table", "Table"), ("sources", "Sources")))
    notes = "".join(f'<p class="note" data-case="{c}">{html.escape(t)} <i>One day is an '
                    "illustration, not evidence.</i></p>" for c, t in NOTES.items())
    facts = "".join(f'<div><dt>{text}</dt><dd data-fact="{name}"></dd></div>'
                    for name, text in FACTS)
    return (f'<figure class="block day" id="day" aria-labelledby="day-title">'
            '<figcaption id="day-title"></figcaption>'
            f'<div class="tabs">{tabs}'
            '<a class="tab-link" id="day-csv" href="#/data">Download CSV</a>'
            '<button type="button" class="tab-link" id="year-csv">Download all of 2025</button>'
            f'<div class="panel p-chart">{cover.key_html(KEY)}<div id="day-plot">'
            '<p class="nojs">This figure needs JavaScript.</p></div>'
            f'<p class="hour-read" id="day-read"></p>{notes}</div>'
            '<div class="panel p-table"><div class="table-frame"><div class="table-wrap" '
            'id="day-table"></div></div></div>'
            f'<div class="panel p-sources">{sources_html(root)}</div></div></figure>'
            '<div class="day-side"><p class="live" id="day-says"></p>'
            f'<dl class="day-facts" id="day-facts">{facts}</dl></div>')


def nav_html(root: Path = ROOT) -> str:
    first, last = day_of(0).isoformat(), day_of(DAYS - 1).isoformat()
    buttons = "".join(
        f'<div class="picks" data-case="{case}">'
        + "".join(f'<button type="button" data-day="{day}">{text}</button>'
                  for text, day in picks(case, root)) + "</div>" for case in CASES)
    return ('<div class="day-nav"><div class="day-step">'
            '<button type="button" data-go="-1">Previous day</button>'
            f'<input type="date" id="day-date" aria-label="Day" min="{first}" max="{last}" '
            f'value="{START.isoformat()}">'
            f'<button type="button" data-go="1">Next day</button></div>{buttons}</div>')


def explorer_html(switch: str, says: dict[str, str], root: Path = ROOT) -> str:
    """The whole explorer. `switch`: the Wind | Solar buttons; `says`: per case the sentence
    about its year (HTML)."""
    years = "".join(year_html(case, root) for case in CASES)
    sentences = "".join(f'<p class="year-says" data-case="{case}">{says[case]}</p>'
                        for case in CASES)
    return ('<div class="explorer" id="explorer" data-show="wind">'
            f'<div class="year-head">{switch}{sentences}</div><div class="year-box">{years}'
            '<div class="year-pick" id="year-pick">'
            '<div class="day-mark" hidden><span></span></div>'
            '<div class="day-hover" hidden><span></span></div></div></div>'
            f'{nav_html(root)}<div class="day-row">{day_html(root)}</div></div>')


CSS = r"""
/* the explorer of the Data view */
html:not(.js) :is(.day-nav,.day-side){display:none}
.year-head{display:flex;flex-wrap:wrap;align-items:center;gap:10px 28px;margin:24px 0 0}
.year-head>.case-switch{flex:none;margin:0}
.year-says{flex:1 1 24em;margin:0}
[data-show="wind"] :is(.year,.year-says,.picks,.note)[data-case="solar"],
[data-show="solar"] :is(.year,.year-says,.picks,.note)[data-case="wind"]{display:none}
.year-box{position:relative;padding-top:26px}
.year{display:grid;grid-template-columns:65px minmax(0,1fr)}
.year-hours,.year-money{position:relative;font-size:12px;line-height:16px;color:#636363}
.year-hours span,.year-money span{position:absolute;right:10px;transform:translateY(-50%);
  white-space:nowrap}
.year-hours span:first-child{transform:none}
.year-map{display:block;width:100%;height:168px;image-rendering:pixelated}
.year-months{grid-column:2;position:relative;height:28px;margin:0;padding:0;list-style:none;
  font-size:12px;line-height:16px;color:#636363}
.year-months li{position:absolute;top:0;margin:0;height:100%;padding:6px 0 0 5px;
  border-left:1px solid #bdbdbd}
.year-months span{display:none}
.year-bars{display:block;width:100%;height:96px}
.year-bars path{vector-effect:non-scaling-stroke;stroke-width:1;shape-rendering:crispEdges}
.year-key{grid-column:2;display:flex;flex-wrap:wrap;gap:2px 28px;margin:14px 0 0;font-size:14px;
  line-height:20px}
.year-key .ramp{display:inline-block;width:120px;height:10px;margin:0 4px;vertical-align:-1px}
.year-key .sw{display:inline-block;width:10px;height:10px;margin-right:7px}
.year-key .none{border:1px solid #969696}
.year-pick{position:absolute;left:65px;right:0;top:26px;height:292px;cursor:pointer;
  touch-action:pan-y;user-select:none}
.year-pick:focus{outline:none}
.year-pick:focus-visible{outline:2px solid #000;outline-offset:6px}
.day-mark,.day-hover{position:absolute;top:0;bottom:0;pointer-events:none}
.day-mark{border:2px solid #000;box-shadow:0 0 0 1px #fff;margin:0 -3px;min-width:7px}
.day-hover{border-left:1px dashed #000}
.day-mark span,.day-hover span{position:absolute;bottom:100%;left:50%;transform:translateX(-50%);
  padding:0 4px 5px;font-size:13px;line-height:16px;white-space:nowrap;background:#fff}
.day-mark span{font-weight:560}
.day-hover span{bottom:auto;top:calc(100% - 28px - 96px + 5px);padding:1px 6px 2px}
.day-nav{display:flex;flex-wrap:wrap;align-items:center;gap:12px 32px;margin:24px 0 0}
.day-step{display:flex;gap:8px}
.day-nav :is(button,input){font:inherit;font-size:15px;line-height:22px;color:#000;
  background:#fff;border:1px solid #636363;border-radius:4px;padding:5px 12px;margin:0}
.day-nav button{cursor:pointer}
.day-nav button:hover{background:#f2f2f2}
.day-nav button[aria-pressed="true"]{background:#000;color:#fff}
.day-nav button:disabled{color:#969696;border-color:#bdbdbd;cursor:default;background:#fff}
.picks{display:flex;flex-wrap:wrap;gap:8px}
.day-row{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));column-gap:24px;
  margin:28px 0 0;align-items:start}
.day{grid-column:1/span 8;min-width:0}
.day-side{grid-column:9/span 4;padding-top:42px}
.day-facts{margin:0}
.day-facts div{display:flex;justify-content:space-between;align-items:baseline;gap:16px;
  padding:7px 0;border-bottom:1px solid #ebebeb}
.day-facts dt{font-size:16px;line-height:24px}
.day-facts dd{margin:0;text-align:right;white-space:nowrap;
  font-variant-numeric:lining-nums tabular-nums}
#day-plot{position:relative;min-height:330px;cursor:crosshair;touch-action:pan-y}
#day-plot svg{display:block;max-width:100%;font-variant-numeric:lining-nums tabular-nums}
#day-plot:focus{outline:none}
#day-plot:focus-visible{outline:2px solid #000;outline-offset:4px}
#day-plot .made{fill:none;stroke:#000;stroke-width:2.25;stroke-linejoin:round}
#day-plot .bid{fill:none;stroke-width:2;stroke-linejoin:round}
#day-table td:not(:first-child),#day-table th:not(:first-child){text-align:right}
button.tab-link{font:inherit;font-size:14px;line-height:20px;background:none;border:0}
@media screen and (prefers-reduced-motion:no-preference){
  #day-plot path{transition:d .22s ease-out}
}
@media (min-width:900px){
  .year-months li{font-size:0}
  .year-months span{display:inline;font-size:12px}
}
@media (max-width:899px){
  .day-row{display:block}
  .day-side{padding-top:20px;max-width:34em}
}
@media (max-width:559px){
  .year{grid-template-columns:48px minmax(0,1fr)}
  .year-hours span,.year-money span{right:6px}
  .year-money{font-size:11px}
  .year-map{height:144px;image-rendering:auto}
  .year-pick{left:48px;height:268px}
  .year-months li{padding-left:3px;font-size:11px}
  .year-months li:nth-child(even){font-size:0}
  .day-step{width:100%}
  .day-nav :is(button,input){font-size:14px;padding:5px 9px}
  .day-nav input{flex:1;min-width:0}
  #day-plot{min-height:270px}
}
"""

JS = r"""
(function () {
  "use strict";
  /* the explorer of the Data view: draws the day chosen in the picture of the year from the
     numbers embedded in the page */
  var d = document, box = d.getElementById("explorer"), store = d.getElementById("year-data");
  if (!box || !store) return;
  var DATA = JSON.parse(store.textContent), WIDTH = DATA.series.length, LAST = DATA.days - 1;
  var NS = d.querySelector("svg").namespaceURI;
  var MONTHS = ("January February March April May June July August September October " +
                "November December").split(" ");
  var WEEK = "Sunday Monday Tuesday Wednesday Thursday Friday Saturday".split(" ");
  var HEAD = ["10%", "25%", "75%", "90%", "Our bid", "Point-forecast bid", "Generation"];
  var HINT = (window.matchMedia("(hover: none)").matches ? "Tap" : "Point at") +
    " an hour to read its numbers.";
  var pick = d.getElementById("year-pick"), plot = d.getElementById("day-plot");
  var read = d.getElementById("day-read"), says = d.getElementById("day-says");
  var facts = d.getElementById("day-facts"), field = d.getElementById("day-date");
  var mark = pick.querySelector(".day-mark"), hover = pick.querySelector(".day-hover");
  var kind = "wind", at = DATA.day, hour = -1, S = null;

  Object.keys(DATA.cases).forEach(function (name) {
    var c = DATA.cases[name], raw = atob(c.mwh), v = new DataView(new ArrayBuffer(raw.length)), n = 0;
    for (var i = 0; i < raw.length; i++) v.setUint8(i, raw.charCodeAt(i));
    c.all = [];
    for (i = 0; i < raw.length; i += 2) c.all.push(v.getInt16(i, true));
    c.start = c.count.map(function (m) { var s = n; n += m; return s; });
  });
  /* the hours of a day: [hour, then the numbers in the order of DATA.series] */
  function rows(name, i) {
    var c = DATA.cases[name], list = [];
    for (var h = 0; h < c.count[i]; h++) {
      var o = (c.start[i] + h) * WIDTH;
      list.push([c.first[i] + h].concat(c.all.slice(o, o + WIDTH)));
    }
    return list;
  }

  function day(i) { return new Date(Date.UTC(DATA.year, 0, 1 + i)); }
  function iso(i) { return day(i).toISOString().slice(0, 10); }
  function brief(i) { return day(i).getUTCDate() + " " + MONTHS[day(i).getUTCMonth()]; }
  function full(i) { return WEEK[day(i).getUTCDay()] + ", " + brief(i) + " " + DATA.year; }
  function clock(h) { return (h < 10 ? "0" : "") + h + ":00"; }
  function fmt(x, digits) {
    var p = Math.abs(x).toFixed(digits).split(".");
    p[0] = p[0].replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    return (x < 0 ? "−" : "") + p.join(".");
  }
  function money(x) { return x >= 1e6 ? fmt(x / 1e6, 2) + " million TL" : fmt(x, 0) + " TL"; }
  function el(name, attrs, parent, text) {
    var e = d.createElementNS(NS, name);
    Object.keys(attrs).forEach(function (a) { e.setAttribute(a, attrs[a]); });
    if (text !== undefined) e.textContent = text;
    parent.appendChild(e);
    return e;
  }

  /* the axes of the day chart: hours 00:00 to 23:00, MWh on one scale for the whole year */
  function frame() {
    var W = Math.round(plot.clientWidth), c = DATA.cases[kind];
    if (!W) return;
    var H = W < 520 ? 270 : 330, x0 = 52, x1 = W - 8, y0 = H - 26, y1 = 26;
    var svg = d.createElementNS(NS, "svg");
    S = {W: W, kind: kind, svg: svg,
         X: function (h) { return x0 + h / 23 * (x1 - x0); },
         Y: function (v) { return y0 - Math.max(v, 0) / c.top * (y0 - y1); },
         hourAt: function (x) { return Math.round((x - x0) / (x1 - x0) * 23); }};
    var size = {width: W, height: H, viewBox: "0 0 " + W + " " + H, "aria-hidden": "true"};
    Object.keys(size).forEach(function (a) { svg.setAttribute(a, size[a]); });
    for (var v = 0; v <= c.top; v += c.step) {
      el("line", {x1: x0, x2: x1, y1: S.Y(v), y2: S.Y(v), "class": v ? "grid" : "axis"}, svg);
      el("text", {x: x0 - 8, y: S.Y(v) + 4, "text-anchor": "end", "class": "tick"}, svg, fmt(v, 0));
    }
    el("text", {x: x0 - 8, y: 10, "text-anchor": "end", "class": "tick"}, svg, "MWh");
    [0, 6, 12, 18, 23].forEach(function (h) {
      el("line", {x1: S.X(h), x2: S.X(h), y1: y0, y2: y0 + 5, "class": "axis"}, svg);
      el("text", {x: S.X(h), y: y0 + 20, "class": "tick",
                  "text-anchor": h === 0 ? "start" : (h === 23 ? "end" : "middle")}, svg, clock(h));
    });
    S.r80 = el("path", {fill: "%(r80)s"}, svg);
    S.r50 = el("path", {fill: "%(r50)s"}, svg);
    S.point = el("path", {"class": "bid", stroke: "%(point)s"}, svg);
    S.ours = el("path", {"class": "bid", stroke: "%(ours)s"}, svg);
    S.made = el("path", {"class": "made"}, svg);
    S.none = el("text", {x: (x0 + x1) / 2, y: (y0 + y1) / 2, "text-anchor": "middle",
                         "class": "lab-g"}, svg);
    S.reader = el("g", {"class": "reader"}, svg);
    S.stem = el("path", {d: "M0," + y1 + "V" + y0}, S.reader);
    S.dot = el("circle", {r: 4.5}, S.reader);
    plot.textContent = "";
    plot.appendChild(svg);
  }
  function curves(list) {
    function line(k) {
      return list.map(function (r) { return S.X(r[0]).toFixed(1) + "," + S.Y(r[k]).toFixed(1); });
    }
    function area(lo, hi) { return "M" + line(hi).concat(line(lo).reverse()).join("L") + "Z"; }
    var some = list.length > 0;
    S.r80.setAttribute("d", some ? area(1, 4) : "");
    S.r50.setAttribute("d", some ? area(2, 3) : "");
    S.ours.setAttribute("d", some ? "M" + line(5).join("L") : "");
    S.point.setAttribute("d", some ? "M" + line(6).join("L") : "");
    S.made.setAttribute("d", some ? "M" + line(7).join("L") : "");
    S.none.textContent = some ? "" : "No forecast for this day";
  }

  function readHour(h) {
    var list = rows(kind, at);
    if (!list.length || !S) return;
    hour = Math.min(Math.max(h, list[0][0]), list[list.length - 1][0]);
    var r = list[hour - list[0][0]];
    read.textContent = clock(hour) + ": 80% range " + fmt(r[1], 0) + " to " + fmt(r[4], 0) +
      " MWh, our bid " + fmt(r[5], 0) + ", point-forecast bid " + fmt(r[6], 0) +
      ", generation " + fmt(r[7], 0) + " MWh.";
    S.reader.setAttribute("transform", "translate(" + S.X(hour).toFixed(1) + ",0)");
    S.dot.setAttribute("cy", S.Y(r[7]).toFixed(1));
    S.reader.classList.add("on");
    plot.setAttribute("aria-valuenow", String(hour));
    plot.setAttribute("aria-valuetext", read.textContent);
  }
  function rest() {
    read.textContent = rows(kind, at).length ? HINT : "";
    if (S) S.reader.classList.remove("on");
  }

  function csv(days) {
    var out = [["time"].concat(DATA.series).join(",")];
    days.forEach(function (i) {
      rows(kind, i).forEach(function (r) {
        out.push([iso(i) + " " + clock(r[0])].concat(r.slice(1)).join(","));
      });
    });
    return "\ufeff" + out.join("\n") + "\n";
  }
  function table(list) {
    return "<table><thead><tr><th scope=\"col\">Hour</th>" + HEAD.map(function (h) {
      return "<th scope=\"col\">" + h + "</th>";
    }).join("") + "</tr></thead><tbody>" + list.map(function (r) {
      return "<tr><td>" + clock(r[0]) + "</td>" + r.slice(1).map(function (v) {
        return "<td>" + fmt(v, 0) + "</td>";
      }).join("") + "</tr>";
    }).join("") + "</tbody></table>";
  }

  function update() {
    var c = DATA.cases[kind], list = rows(kind, at), n = list.length, diff = c.ours[at] - c.point[at];
    d.getElementById("day-title").textContent = full(at);
    if (!S || S.kind !== kind || S.W !== Math.round(plot.clientWidth)) frame();
    if (S) curves(list);
    rest();
    says.textContent = !n ? "The weather forecast for this day is missing, so there was no bid." :
      "Our bid cost " + money(Math.abs(diff)) + (diff < 0 ? " less" : " more") +
      " than the point-forecast bid.";
    facts.hidden = !n;
    var text = {generation: fmt(c.generation[at], 0) + " MWh", inside: c.inside[at] + " of " + n,
                ours: money(c.ours[at]), point: money(c.point[at])};
    Object.keys(text).forEach(function (k) {
      facts.querySelector('[data-fact="' + k + '"]').textContent = text[k];
    });
    d.getElementById("day-table").innerHTML = n ? table(list) : "";
    var link = d.getElementById("day-csv");
    link.href = "data:text/csv;charset=utf-8," + encodeURIComponent(csv([at]));
    link.download = kind + "_" + iso(at) + ".csv";
    if (field.value !== iso(at)) field.value = iso(at);
    mark.hidden = false;
    mark.style.left = at / DATA.days * 100 + "%";
    mark.style.width = "calc(" + 100 / DATA.days + "% + 6px)";
    name(mark, at);
    pick.setAttribute("aria-valuenow", String(at + 1));
    pick.setAttribute("aria-valuetext", full(at) + ". " + says.textContent);
    box.querySelectorAll("[data-go]").forEach(function (b) {
      b.disabled = at + Number(b.getAttribute("data-go")) < 0 || at + Number(b.getAttribute("data-go")) > LAST;
    });
    box.querySelectorAll("[data-day]").forEach(function (b) {
      b.setAttribute("aria-pressed", String(Number(b.getAttribute("data-day")) === at));
    });
  }
  /* the date over a mark of the year, kept inside the picture */
  function name(where, i) {
    var label = where.querySelector("span"), w;
    label.textContent = brief(i);
    label.style.marginLeft = "0";
    w = label.offsetWidth / 2;
    var x = (i + 0.5) / DATA.days * pick.clientWidth;
    label.style.marginLeft = Math.max(w - x, 0) - Math.max(x + w - pick.clientWidth, 0) + "px";
  }
  function choose(i) { at = Math.min(Math.max(i, 0), LAST); update(); }

  function dayAt(x) {
    var r = pick.getBoundingClientRect();
    return Math.min(Math.max(Math.floor((x - r.left) / r.width * DATA.days), 0), LAST);
  }
  var dragging = false;
  pick.addEventListener("pointerdown", function (e) {
    dragging = true;
    hover.hidden = true;
    try { pick.setPointerCapture(e.pointerId); } catch (err) { /* synthetic pointer */ }
    choose(dayAt(e.clientX));
  });
  pick.addEventListener("pointermove", function (e) {
    var i = dayAt(e.clientX);
    if (dragging) { if (i !== at) choose(i); return; }
    if (e.pointerType !== "mouse") return;
    hover.hidden = false;
    hover.style.left = (i + 0.5) / DATA.days * 100 + "%";
    name(hover, i);
  });
  ["pointerup", "pointercancel"].forEach(function (t) {
    pick.addEventListener(t, function () { dragging = false; });
  });
  pick.addEventListener("pointerleave", function () { hover.hidden = true; });
  pick.addEventListener("keydown", function (e) {
    var by = {ArrowRight: 1, ArrowLeft: -1, ArrowUp: 7, ArrowDown: -7, PageUp: 30, PageDown: -30,
              Home: -LAST, End: LAST}[e.key];
    if (!by) return;
    choose(at + by);
    e.preventDefault();
  });

  plot.addEventListener("pointerdown", function (e) { readAt(e.clientX); });
  plot.addEventListener("pointermove", function (e) {
    if (e.pointerType === "mouse" || e.buttons) readAt(e.clientX);
  });
  function readAt(x) { if (S) readHour(S.hourAt(x - S.svg.getBoundingClientRect().left)); }
  plot.addEventListener("pointerleave", function (e) {
    if (e.pointerType === "mouse" && !plot.matches(":focus-visible")) rest();
  });
  plot.addEventListener("focus", function () {
    if (plot.matches(":focus-visible")) readHour(hour < 0 ? 0 : hour);
  });
  plot.addEventListener("blur", rest);
  plot.addEventListener("keydown", function (e) {
    var by = {ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, Home: -23, End: 23}[e.key];
    if (!by) return;
    readHour(hour + by);
    e.preventDefault();
  });

  box.addEventListener("click", function (e) {
    var b = e.target.closest("button");
    if (!b) return;
    if (b.hasAttribute("data-go")) choose(at + Number(b.getAttribute("data-go")));
    else if (b.hasAttribute("data-day")) choose(Number(b.getAttribute("data-day")));
    else if (b.closest(".case-switch")) { kind = b.getAttribute("data-case"); hour = -1; update(); }
    else if (b.id === "year-csv") {
      var days = [], a = d.createElement("a");
      for (var i = 0; i <= LAST; i++) days.push(i);
      a.href = URL.createObjectURL(new Blob([csv(days)], {type: "text/csv;charset=utf-8"}));
      a.download = kind + "_" + DATA.year + ".csv";
      a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); }, 5000);
    }
  });
  field.addEventListener("change", function () {
    var t = Date.parse(field.value + "T00:00:00Z"), i = Math.round((t - day(0)) / 864e5);
    if (i >= 0 && i <= LAST) choose(i);
  });
  field.addEventListener("blur", function () { field.value = iso(at); });

  function slider(node, label, min, max) {
    var a = {role: "slider", tabindex: "0", "aria-label": label, "aria-valuemin": min,
             "aria-valuemax": max};
    Object.keys(a).forEach(function (k) { node.setAttribute(k, String(a[k])); });
  }
  slider(pick, "Day of " + DATA.year, 1, DATA.days);
  slider(plot, "Hour of the day", 0, 23);
  /* drawn when the view is shown for the first time and again when its width changes */
  function fit() { if (plot.clientWidth && (!S || S.W !== Math.round(plot.clientWidth))) update(); }
  d.addEventListener("viewshown", fit);
  window.addEventListener("resize", fit);
})();
"""
for _name, _color in (("r80", cover.RANGE_80), ("r50", cover.RANGE_50), ("ours", OURS),
                      ("point", POINT)):
    JS = JS.replace(f"%({_name})s", _color)
