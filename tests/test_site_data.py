"""The explorer of the Data view (src/site/explore.py, D-62): any day of 2025.

The numbers embedded in the page are the cells of the hourly files, read again here with the csv
module and rounded to whole MWh, and the sums of a day are the sums of its cells; over the year
the costs add up to the saved totals of the 2025 validation. The picture of the year has the
shade of each hour, the bars have the height and the side of each day's cost difference, the
sentence about the year and the four example days follow from the same numbers.
In headless Edge or Chrome (skipped without one) at 1280 and 390 px every day of the year is
opened in both cases and its title, sentence and numbers are compared with the files; a day is
chosen with the pointer, by dragging, with the keys, the buttons and the date field; the hours
are read off the chart; the curves, the table and both CSVs hold the numbers of the files.
"""

from __future__ import annotations

import base64
import csv
import html
import io
import itertools
import json
import re
import tempfile
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import cache
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import tests.test_site as ts
from src.app import dashboard_data as dd
from src.site import cover, explore
from tests import site_probe

ROOT = dd.ROOT
CASES = ("wind", "solar")
NEW_YEAR = date(2025, 1, 1)
GAP = [date(2025, 8, d) for d in range(6, 12)]  # no weather forecast (D-26)
SERIES = ("q10_mwh", "q25_mwh", "q75_mwh", "q90_mwh", "our_bid_mwh", "point_bid_mwh",
          "generation_mwh")


@pytest.fixture(scope="module")
def page() -> str:
    return site_probe.built_page()


@cache
def hourly(case: str) -> dict[date, list[tuple[int, dict[str, Decimal]]]]:
    """day -> (hour, cells of the hour) from the two files of the case, unrounded. Decimals: the
    sum of a day can end in .5, where the last digit must not depend on the order of adding."""
    v = {"wind": "cal", "solar": "uncal"}[case]
    out = defaultdict(list)
    with (open(ROOT / f"reports/dashboard/hourly_fan_lightgbm_{case}_B_2025.csv",
               encoding="utf-8", newline="") as fan,
          open(ROOT / f"reports/dashboard/hourly_decision_lightgbm_{case}_B_2025.csv",
               encoding="utf-8", newline="") as decision):
        for f, d in zip(csv.DictReader(fan), csv.DictReader(decision), strict=True):
            assert f["time"] == d["time"] and f["time"].endswith(":00:00+03:00")
            t = datetime.fromisoformat(f["time"])
            out[t.date()].append((t.hour, {
                **{f"q{q}_mwh": Decimal(f[f"{v}_{lv}"])
                   for q, lv in (("10", "0.1"), ("25", "0.25"), ("75", "0.75"), ("90", "0.9"))},
                "our_bid_mwh": Decimal(d[f"bid_tau_{v}"]),
                "point_bid_mwh": Decimal(d["bid_median_uncal"]),
                "generation_mwh": Decimal(d["y_mwh"]),
                "ours": Decimal(d[f"cost_tau_{v}"]), "point": Decimal(d["cost_median_uncal"])}))
    return dict(out)


@cache
def day_sums(case: str) -> list[dict[str, int]]:
    """The numbers of each day of the year, rounded once, after adding up."""
    out = []
    for i in range(365):
        rows = [r for _, r in hourly(case).get(NEW_YEAR + timedelta(days=i), [])]
        out.append({
            "count": len(rows), "generation": round(sum(r["generation_mwh"] for r in rows)),
            "inside": sum(r["q10_mwh"] <= r["generation_mwh"] <= r["q90_mwh"] for r in rows),
            "ours": round(sum(r["ours"] for r in rows)),
            "point": round(sum(r["point"] for r in rows))})
    return out


def embedded(page: str) -> dict:
    return json.loads(re.search(r'<script type="application/json" id="year-data">(.*?)</script>',
                                page, flags=re.DOTALL).group(1))


@pytest.mark.parametrize("case", CASES)
def test_embedded_hours_are_the_cells_of_the_hourly_files(page: str, case: str) -> None:
    data = embedded(page)
    assert (data["year"], data["days"], tuple(data["series"])) == (2025, 365, SERIES)
    c = data["cases"][case]
    values = np.frombuffer(base64.b64decode(c["mwh"]), dtype="<i2").reshape(-1, len(SERIES))
    want = [[round(row[s]) for s in SERIES]
            for day in sorted(hourly(case)) for _, row in hourly(case)[day]]
    assert values.tolist() == want and len(want) == {"wind": 8616, "solar": 3976}[case]
    for i in range(365):  # the hours of a day follow one another
        hours = [h for h, _ in hourly(case).get(NEW_YEAR + timedelta(days=i), [])]
        assert hours == list(range(c["first"][i], c["first"][i] + c["count"][i])), i


@pytest.mark.parametrize("case", CASES)
def test_sums_of_the_days_add_up_to_the_saved_totals(page: str, case: str) -> None:
    c = embedded(page)["cases"][case]
    want = day_sums(case)
    for name in ("count", "generation", "inside", "ours", "point"):
        assert c[name] == [d[name] for d in want], name
    assert [NEW_YEAR + timedelta(days=i) for i, n in enumerate(c["count"]) if n == 0] == GAP
    with open(ROOT / "reports/test/decision_totals.csv", encoding="utf-8", newline="") as fh:
        saved = {r["arm"]: float(r["total_cost_tl_2025"]) for r in csv.DictReader(fh)
                 if (r["family"], r["case"], r["track"]) == ("lightgbm", case, "B")}
    ours = {"wind": "tau_cal", "solar": "tau_uncal"}[case]
    assert sum(c["ours"]) == pytest.approx(saved[ours], rel=1e-5)  # saved with six digits
    assert sum(c["point"]) == pytest.approx(saved["median_uncal"], rel=1e-5)


def test_sentences_about_the_year(page: str) -> None:
    """The count of days on which our bid cost less, and the change of the cost over the year."""
    said = dict(re.findall(r'<p class="year-says" data-case="(\w+)">(.*?)</p>', page))
    assert set(said) == set(CASES)
    for case in CASES:
        days = [d for d in day_sums(case) if d["count"]]
        cheaper = sum(d["ours"] < d["point"] for d in days)
        assert not any(d["ours"] == d["point"] for d in days)
        ours, point = (sum(d[k] for d in days) for k in ("ours", "point"))
        change = f"{abs(ours / point - 1) * 100:.2f}% {'less' if ours < point else 'more'}"
        assert f"n {cheaper} of {len(days)} days" in said[case]
        assert said[case].endswith(f"Over the whole year it cost {change}.")
    assert said["solar"].startswith("Before calibration, ")  # as its note says


def test_example_days_are_the_extremes(page: str) -> None:
    for case in CASES:
        days = [(i, d) for i, d in enumerate(day_sums(case)) if d["count"]]
        saved = {i: d["point"] - d["ours"] for i, d in days}
        made = {i: d["generation"] for i, d in days}
        want = [("Largest saving", max(saved, key=saved.get)),
                ("Largest extra cost", min(saved, key=saved.get)),
                ("Most generation", max(made, key=made.get)),
                ("Least generation", min(made, key=made.get))]
        assert saved[want[0][1]] > 0 > saved[want[1][1]]
        box = re.search(rf'<div class="picks" data-case="{case}">(.*?)</div>', page).group(1)
        assert re.findall(r'<button type="button" data-day="(\d+)">([^<]+)</button>', box) == [
            (str(i), text) for text, i in want]


def test_day_shown_first_is_no_chosen_example(page: str) -> None:
    """The first day of the cover, on which our bid cost more than the point-forecast bid."""
    first = embedded(page)["day"]
    assert NEW_YEAR + timedelta(days=first) == dd.DEFAULT_RANGE[0]
    assert f'value="{dd.DEFAULT_RANGE[0].isoformat()}"' in page
    assert day_sums("wind")[first]["ours"] > day_sums("wind")[first]["point"]


def year_part(page: str, case: str) -> str:
    return re.search(rf'<div class="year" data-case="{case}">(.*?)</div>(?=<div class="year)',
                     page, flags=re.DOTALL).group(1)


def luminance(rgb: tuple[int, int, int]) -> float:
    c = [v / 255 / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4
         for v in rgb]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


@pytest.mark.parametrize("case", CASES)
def test_picture_of_the_year_is_darker_where_more_was_generated(page: str, case: str) -> None:
    uri = re.search(r'<img class="year-map"[^>]* src="data:image/png;base64,([^"]+)"',
                    year_part(page, case)).group(1)
    image = Image.open(io.BytesIO(base64.b64decode(uri)))
    assert image.size == (365, 24)
    image = image.convert("RGB")
    made = {((day - NEW_YEAR).days, h): float(r["generation_mwh"])
            for day, rows in hourly(case).items() for h, r in rows}
    most = max(made.values())
    white = [(x, y) for x in range(365) for y in range(24)
             if image.getpixel((x, y)) == (255, 255, 255)]
    assert set(white).isdisjoint(made) and len(white) + len(made) == 365 * 24
    # one shade per step of the generation, each darker than the one before
    shade = {}
    for at, mwh in made.items():
        shade.setdefault(round(mwh / most * (explore.STEPS - 1)), set()).add(image.getpixel(at))
    assert all(len(s) == 1 for s in shade.values())
    light = [luminance(next(iter(shade[k]))) for k in sorted(shade)]
    assert all(a >= b for a, b in itertools.pairwise(light)) and light[0] > light[-1]
    key = re.search(r'<p class="year-key">(.*?)</p>', year_part(page, case)).group(1)
    assert f"{most:,.0f} MWh in an hour" in key
    assert ",".join(explore.RAMPS[case]) in key and "no forecast" in key  # the white


@pytest.mark.parametrize("case", CASES)
def test_bars_are_the_cost_differences_of_the_days(page: str, case: str) -> None:
    svg = re.search(r'<svg class="year-bars" viewBox="0 0 365 (\d+)".*?</svg>',
                    year_part(page, case), flags=re.DOTALL)
    zero = int(re.search(r'<path d="M0 (\d+)H365" stroke="#636363"/>', svg.group(0)).group(1))
    found = {}
    for color, d in re.findall(r'<path fill="([^"]+)" d="([^"]+)"/>', svg.group(0)):
        for x, y, v, h, back in re.findall(r"M(\d+) (\d+)v(-?[\d.]+)h(\d)v(-?[\d.]+)z", d):
            assert (int(y), h, float(back)) == (zero, "1", -float(v))
            found[int(x)] = (color, -float(v))
    for i, d in enumerate(day_sums(case)):
        want = (d["point"] - d["ours"]) / 1e5  # up: our bid cost less
        color, h = found.get(i, ("", 0.0))
        assert h == pytest.approx(want, abs=0.051), i
        assert color == ("" if h == 0 else cover.BID if h > 0 else explore.POINT), i
        assert 0 <= zero - h <= int(svg.group(1)), i  # inside the drawing
    # both cases on one scale, with the same labels of 10 million TL
    assert svg.group(1) == str(sum(explore.bar_scale(ROOT)))
    assert year_part(page, case).count("10 M TL") == 2


def test_explorer_says_what_it_shows(page: str) -> None:
    data = ts.view_section(page, "data")
    notes = dict(re.findall(r'<p class="note" data-case="(\w+)">(.*?)</p>', data))
    for case, note in notes.items():
        assert note.startswith(case.capitalize()) and dd.PERIODS[2025] in note
        assert note.endswith("<i>One day is an illustration, not evidence.</i>")
    assert "calibrated ranges" in notes["wind"]
    assert "before calibration" in notes["solar"] and "were not saved" in notes["solar"]
    sources = re.search(r'<figure class="block day".*?<div class="panel p-sources">(.*?)</figure>',
                        data, flags=re.DOTALL).group(1)
    for path in explore.FILES:
        assert f"<code>{path.as_posix()}</code>" in sources
    assert "rounded to whole numbers" in sources
    for case in CASES:
        for _, column in explore.columns(case).values():
            assert column in sources, column


# ------------------------------------------------------------------ in the browser
PROBE = r"""
<script>
addEventListener("load", function () { setTimeout(run, 50); });
function run() {
  var d = document, out = {width: innerWidth};
  function all(s, r) { return Array.prototype.slice.call((r || d).querySelectorAll(s)); }
  function shown(e) { return !!e && e.getClientRects().length > 0; }
  function id(i) { return d.getElementById(i); }
  var pick = id("year-pick"), plot = id("day-plot"), field = id("day-date"), saved = null;
  var read = id("day-read"), mark = d.querySelector(".day-mark"), hover = d.querySelector(".day-hover");
  function key(on, k) { on.dispatchEvent(new KeyboardEvent("keydown", {key: k, bubbles: true, cancelable: true})); }
  function pointer(on, type, x, y, kind, buttons) {
    on.dispatchEvent(new PointerEvent(type, {clientX: x, clientY: y, bubbles: true, pointerId: 7,
      pointerType: kind || "mouse", buttons: buttons || 0}));
  }
  function middle(e) { var b = e.getBoundingClientRect(); return b.left + b.width / 2; }
  function column(i) { var b = pick.getBoundingClientRect(); return b.left + (i + 0.5) / 365 * b.width; }
  function brief() {
    var facts = all("#day-facts [data-fact]").map(function (n) { return n.textContent; });
    return [id("day-title").textContent, id("day-says").textContent, facts, id("day-facts").hidden,
            all("#day-table tbody tr").length, pick.getAttribute("aria-valuenow"),
            pick.getAttribute("aria-valuetext"), field.value,
            Math.round((middle(mark) - column(Number(pick.getAttribute("aria-valuenow")) - 1)) * 10) / 10];
  }
  function link() {
    var a = id("day-csv");
    return {name: a.download, text: decodeURIComponent(a.href.slice(a.href.indexOf(",") + 1))};
  }
  function drawing() {
    var svg = plot.querySelector("svg"), b = plot.getBoundingClientRect();
    return {paths: all("path:not(.reader path)", svg).map(function (p) {
              return {d: p.getAttribute("d"), fill: p.getAttribute("fill"), stroke: p.getAttribute("stroke") || p.getAttribute("class")}; }),
            ticks: all("text.tick", svg).map(function (t) {
              return [t.textContent, Number(t.getAttribute("x")), Number(t.getAttribute("y"))]; }),
            none: svg.querySelector(".lab-g").textContent, wide: svg.getBoundingClientRect().right - b.right};
  }
  function table() {
    return {head: all("#day-table th").map(function (c) { return c.textContent; }),
            rows: all("#day-table tbody tr").map(function (r) {
              return all("td", r).map(function (c) { return c.textContent; }); })};
  }

  out.before = {drawn: !!plot.querySelector("svg")};  // nothing is drawn for a hidden view
  location.hash = "#/data";
  window.dispatchEvent(new HashChangeEvent("hashchange"));
  out.start = {state: brief(), hint: read.textContent, drawing: drawing(), table: table(), csv: link(),
    pressed: all("[data-day][aria-pressed=true]").length, role: pick.getAttribute("role"),
    range: [pick.getAttribute("aria-valuemin"), pick.getAttribute("aria-valuemax")]};

  /* every hour of the first day under the pointer */
  var made = plot.querySelector(".made").getAttribute("d").match(/-?[\d.]+/g).map(Number);
  var left = plot.querySelector("svg").getBoundingClientRect().left, dot = plot.querySelector(".reader circle");
  out.hours = [];
  for (var h = 0; h < made.length / 2; h++) {
    pointer(plot, "pointermove", left + made[2 * h] + 0.4, 0);
    out.hours.push({text: read.textContent, value: plot.getAttribute("aria-valuetext"),
      off: Math.max(Math.abs(middle(dot) - left - made[2 * h]), Math.abs(Number(dot.getAttribute("cy")) - made[2 * h + 1]))});
  }
  pointer(plot, "pointerleave", 0, 0);
  out.left = read.textContent;
  pointer(plot, "pointermove", left + made[20], 0, "touch");
  out.touch_move = read.textContent;  // a finger that scrolls past reads nothing
  pointer(plot, "pointerdown", left + made[20], 0, "touch", 1);
  out.touch = read.textContent;
  plot.focus();
  out.plot_keys = ["Home", "ArrowRight", "End", "ArrowRight", "ArrowLeft"].map(function (k) {
    key(plot, k); return read.textContent; });
  plot.blur();
  out.blurred = read.textContent;

  /* every day of the year, from the first to the last, with the right arrow key */
  out.days = {};
  ["wind", "solar"].forEach(function (kind) {
    d.querySelector('.explorer .case-switch button[data-case="' + kind + '"]').click();
    pick.focus();
    key(pick, "Home");
    out.days[kind] = [brief()];
    for (var i = 1; i < 366; i++) { key(pick, "ArrowRight"); out.days[kind].push(brief()); }
    key(pick, "ArrowDown"); key(pick, "PageDown"); key(pick, "ArrowUp"); key(pick, "ArrowLeft");
    out.days[kind + "_keys"] = pick.getAttribute("aria-valuenow");
    out.days[kind + "_shown"] = {year: all(".year").filter(shown).map(function (e) { return e.getAttribute("data-case"); }),
      picks: all(".picks").filter(shown).map(function (e) { return e.getAttribute("data-case"); }),
      notes: all(".day .note").filter(shown).map(function (e) { return e.getAttribute("data-case"); }),
      says: all(".year-says").filter(shown).map(function (e) { return e.getAttribute("data-case"); })};
    out.days[kind + "_picks"] = all('.picks[data-case="' + kind + '"] button').map(function (b) {
      b.click();
      return {day: Number(b.getAttribute("data-day")), state: brief(), csv: link(), drawing: drawing(), table: table(),
              pressed: all("[data-day][aria-pressed=true]").filter(shown).map(function (p) { return p.textContent; })};
    });
  });
  d.querySelector('.explorer .case-switch button[data-case="wind"]').click();

  /* the pointer on the year */
  var b = pick.getBoundingClientRect(), y = b.top + 20;
  function label(at) {
    var s = at.querySelector("span").getBoundingClientRect(), r = pick.getBoundingClientRect();
    return {text: at.querySelector("span").textContent, hidden: at.hidden,
            inside: s.left >= r.left - 1 && s.right <= r.right + 1};
  }
  out.pointer = [0, 99, 212, 364].map(function (i) {
    pointer(pick, "pointermove", column(i), y);
    var over = label(hover), before = pick.getAttribute("aria-valuenow");
    pointer(pick, "pointerdown", column(i), y, "mouse", 1);
    pointer(pick, "pointerup", column(i), y);
    return {day: i, hover: over, waited: before !== String(i + 1), now: pick.getAttribute("aria-valuenow"), mark: label(mark)};
  });
  pointer(pick, "pointerdown", b.left - 40, y, "touch", 1);
  out.drag = [pick.getAttribute("aria-valuenow")];
  [120, 121, 300].forEach(function (i) {
    pointer(pick, "pointermove", column(i), y, "touch", 1); out.drag.push(pick.getAttribute("aria-valuenow")); });
  pointer(pick, "pointermove", b.right + 40, y, "touch", 1);
  out.drag.push(pick.getAttribute("aria-valuenow"));
  pointer(pick, "pointerup", b.right + 40, y, "touch");
  pointer(pick, "pointermove", column(50), y, "touch");
  out.drag.push(pick.getAttribute("aria-valuenow"));  // moving without a button does nothing

  /* the buttons at the ends of the year, the date field */
  var prev = d.querySelector('[data-go="-1"]'), next = d.querySelector('[data-go="1"]');
  out.ends = [[prev.disabled, next.disabled]];
  prev.click();
  out.ends.push([prev.disabled, next.disabled, field.value]);
  key(pick, "Home");
  out.ends.push([prev.disabled, next.disabled, field.value]);
  function type(value) { field.value = value; field.dispatchEvent(new Event("change", {bubbles: true})); return brief(); }
  out.typed = type("2025-10-29");
  type("");
  out.typed_nothing = id("day-title").textContent;
  field.dispatchEvent(new Event("blur"));
  out.restored = field.value;
  out.gap = {state: type("2025-08-08"), drawing: drawing(), csv: link(), hint: read.textContent};
  key(plot, "ArrowRight");
  out.gap.read = read.textContent;

  /* the whole year as CSV: the file handed to the browser */
  var blob = null;
  URL.createObjectURL = function (f) { blob = f; return "#/data"; };
  HTMLAnchorElement.prototype.click = function () { saved = this.download; };
  var files = {};
  (function next(kinds) {
    if (!kinds.length) { out.files = files; parent.postMessage(JSON.stringify(out), "*"); return; }
    d.querySelector('.explorer .case-switch button[data-case="' + kinds[0] + '"]').dispatchEvent(new MouseEvent("click", {bubbles: true}));
    id("year-csv").dispatchEvent(new MouseEvent("click", {bubbles: true}));
    blob.arrayBuffer().then(function (a) {
      var bytes = new Uint8Array(a);
      files[kinds[0]] = {name: saved, mark: Array.prototype.slice.call(bytes, 0, 3), text: new TextDecoder().decode(bytes)};
      next(kinds.slice(1));
    });
  })(["wind", "solar"]);
}
</script>
"""

BROWSER = site_probe.browser()
needs_browser = pytest.mark.skipif(BROWSER is None, reason="no Edge or Chrome")


@pytest.fixture(scope="module", params=[1280, 390], ids=["1280px", "390px"])
def run(request: pytest.FixtureRequest, page: str) -> dict:
    if BROWSER is None:
        pytest.skip("no Edge or Chrome")
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        (tmp / "site.html").write_text(page.replace("</body>", PROBE + "</body>", 1),
                                       encoding="utf-8")
        done = site_probe.headless(BROWSER, tmp, "site.html#/", request.param, 800,
                                   ["--dump-dom", "--force-prefers-reduced-motion"])
    start = done.stdout.find('<pre id="probe">')
    if start < 0:
        raise RuntimeError(f"probe gave no result: {done.stderr[-800:]}")
    end = done.stdout.index("</pre>", start)
    return json.loads(html.unescape(done.stdout[start + len('<pre id="probe">'):end]))


def mwh(x: Decimal) -> str:
    return f"{round(x):,}"


def money(tl: int) -> str:
    return f"{tl / 1e6:.2f} million TL" if tl >= 1_000_000 else f"{tl:,} TL"


def day_state(case: str, i: int) -> list:
    """What the page shows for a day, from the files (the last item: the mark of the year stands
    on the column of the day)."""
    day, s = NEW_YEAR + timedelta(days=i), day_sums(case)[i]
    title = f"{day:%A}, {day.day} {day:%B} {day.year}"
    if s["count"]:
        diff = s["ours"] - s["point"]
        says = (f"Our bid cost {money(abs(diff))} {'less' if diff < 0 else 'more'} than the "
                "point-forecast bid.")
    else:
        says = "The weather forecast for this day is missing, so there was no bid."
    facts = [f"{s['generation']:,} MWh", f"{s['inside']} of {s['count']}", money(s["ours"]),
             money(s["point"])]
    return [title, says, facts, s["count"] == 0, s["count"], str(i + 1), f"{title}. {says}",
            day.isoformat(), 0]


def test_state_of_a_day_is_not_vacuous() -> None:
    assert day_state("wind", 212)[:2] == [
        "Friday, 1 August 2025", "Our bid cost 1.25 million TL more than the point-forecast bid."]
    assert day_state("wind", 219)[3] is True


@needs_browser
@pytest.mark.parametrize("case", CASES)
def test_every_day_of_the_year_shows_its_numbers(run: dict, case: str) -> None:
    states = run["days"][case]
    assert len(states) == 366 and states[365] == states[364]  # no day after the last one
    for i, got in enumerate(states[:365]):
        want = day_state(case, i)
        assert got[:8] == want[:8] and abs(got[8]) <= 0.6, i
    assert run["days"][f"{case}_keys"] == str(365 - 7 - 30 + 7 - 1)
    assert run["days"][f"{case}_shown"] == {k: [case] for k in ("year", "picks", "notes", "says")}


@needs_browser
def test_explorer_starts_with_the_first_day_of_the_cover(run: dict) -> None:
    assert run["before"] == {"drawn": False}
    start = run["start"]
    assert start["state"][:8] == day_state("wind", 212)[:8]
    assert start["role"] == "slider" and start["range"] == ["1", "365"]
    assert start["pressed"] == 0
    assert re.fullmatch(r"(Point at|Tap) an hour to read its numbers\.", start["hint"])


@needs_browser
def test_a_day_is_chosen_with_the_pointer(run: dict) -> None:
    for p in run["pointer"]:
        day = NEW_YEAR + timedelta(days=p["day"])
        name = f"{day.day} {day:%B}"
        assert p["hover"] == {"text": name, "hidden": False, "inside": True}, name
        assert p["waited"]  # pointing shows the date, only a click opens the day
        assert p["now"] == str(p["day"] + 1)
        assert p["mark"] == {"text": name, "hidden": False, "inside": True}, name
    assert run["drag"] == ["1", "121", "122", "301", "365", "365"]


@needs_browser
def test_buttons_and_date_field(run: dict) -> None:
    assert run["ends"] == [[False, True], [False, False, "2025-12-30"],
                           [True, False, "2025-01-01"]]
    assert run["typed"][:8] == day_state("wind", 301)[:8]
    assert run["typed_nothing"] == run["typed"][0]  # an empty field changes nothing
    assert run["restored"] == "2025-10-29"
    for case in CASES:
        box = run["days"][f"{case}_picks"]
        assert [p["pressed"] for p in box] == [["Largest saving"], ["Largest extra cost"],
                                               ["Most generation"], ["Least generation"]]
        assert all(p["state"][:8] == day_state(case, p["day"])[:8] for p in box)


@needs_browser
def test_a_day_without_a_forecast_shows_no_numbers(run: dict) -> None:
    gap = run["gap"]
    assert gap["state"][:8] == day_state("wind", 219)[:8]
    assert gap["drawing"]["none"] == "No forecast for this day"
    assert all(p["d"] in ("", None) for p in gap["drawing"]["paths"])
    assert gap["csv"]["text"] == "\ufefftime," + ",".join(SERIES) + "\n"
    assert gap["hint"] == gap["read"] == ""


def spoken(hour: int, row: dict[str, Decimal]) -> str:
    return (f"{hour:02d}:00: 80% range {mwh(row['q10_mwh'])} to {mwh(row['q90_mwh'])} MWh, our bid "
            f"{mwh(row['our_bid_mwh'])}, point-forecast bid {mwh(row['point_bid_mwh'])}, "
            f"generation {mwh(row['generation_mwh'])} MWh.")


@needs_browser
def test_hours_of_a_day_are_read_off_the_chart(run: dict) -> None:
    rows = hourly("wind")[date(2025, 8, 1)]
    assert len(run["hours"]) == len(rows) == 24
    for (h, row), got in zip(rows, run["hours"], strict=True):
        assert got["text"] == got["value"] == spoken(h, row)
        assert got["off"] < 0.6  # the dot is on the line of the generation
    hint = run["start"]["hint"]
    assert run["left"] == run["touch_move"] == run["blurred"] == hint
    assert run["touch"] == spoken(*rows[10])
    assert run["plot_keys"] == [spoken(*rows[h]) for h in (0, 1, 23, 23, 22)]


def csv_lines(case: str, days: list[date]) -> str:
    lines = ["time," + ",".join(SERIES)]
    for day in days:
        lines += [f"{day.isoformat()} {h:02d}:00," + ",".join(str(round(r[s])) for s in SERIES)
                  for h, r in hourly(case).get(day, [])]
    return "\n".join(lines) + "\n"


def opened_days(run: dict) -> list[tuple[str, date, dict]]:
    """The days whose drawing, table and CSV were kept: the first one and the eight examples."""
    days = [("wind", date(2025, 8, 1), run["start"])]
    return days + [(case, NEW_YEAR + timedelta(days=p["day"]), p) for case in CASES
                   for p in run["days"][f"{case}_picks"]]


@needs_browser
def test_table_and_csv_of_a_day_are_its_hours(run: dict) -> None:
    for case, day, got in opened_days(run):
        assert got["csv"]["name"] == f"{case}_{day.isoformat()}.csv"
        assert got["csv"]["text"] == "\ufeff" + csv_lines(case, [day]), (case, day)
        assert got["table"]["head"] == ["Hour", "10%", "25%", "75%", "90%", "Our bid",
                                        "Point-forecast bid", "Generation"]
        assert got["table"]["rows"] == [
            [f"{h:02d}:00", *(mwh(r[s]) for s in SERIES)] for h, r in hourly(case)[day]]


@needs_browser
@pytest.mark.parametrize("case", CASES)
def test_csv_of_the_year_is_every_hour_of_the_files(run: dict, case: str) -> None:
    got = run["files"][case]
    assert got["name"] == f"{case}_2025.csv"
    assert bytes(got["mark"]) == b"\xef\xbb\xbf"  # Excel then reads the file as UTF-8
    assert got["text"] == csv_lines(case, sorted(hourly(case)))


def curves(rows: list[tuple[int, dict[str, Decimal]]],
           ticks: list[list]) -> dict[str, list[float]]:
    """Colour (or class) of each path -> the coordinates it must have, on the scale that the
    labels of the axes give: x of an hour, y of a number of MWh."""
    levels = [(int(t.replace(",", "")), y - 4) for t, _, y in ticks if re.fullmatch(r"[\d,]+", t)]
    (zero, y0), (top, y1) = levels[0], levels[-1]
    assert zero == 0 and top >= max(r[s] for _, r in rows for s in SERIES)
    x0, x23 = (next(x for t, x, _ in ticks if t == hour) for hour in ("00:00", "23:00"))

    def line(series: str) -> list[tuple[float, float]]:
        return [(x0 + h / 23 * (x23 - x0), y0 - round(r[series]) * (y0 - y1) / top)
                for h, r in rows]

    points = {cover.RANGE_80: line("q90_mwh") + line("q10_mwh")[::-1],
              cover.RANGE_50: line("q75_mwh") + line("q25_mwh")[::-1],
              explore.POINT: line("point_bid_mwh"), cover.BID: line("our_bid_mwh"),
              "made": line("generation_mwh")}
    return {name: [n for p in of for n in p] for name, of in points.items()}


@needs_browser
def test_curves_have_the_heights_of_their_numbers(run: dict) -> None:
    for case, day, got in opened_days(run):
        drawn = {p["fill"] or p["stroke"]: [float(n) for n in re.findall(r"-?[\d.]+", p["d"])]
                 for p in got["drawing"]["paths"]}
        want = curves(hourly(case)[day], got["drawing"]["ticks"])
        assert set(drawn) == set(want)
        for name, numbers in want.items():
            assert drawn[name] == pytest.approx(numbers, abs=0.06), (case, day, name)
        assert got["drawing"]["wide"] <= 0.5


def test_colours_of_the_explorer_are_those_of_the_cover() -> None:
    colors = {name: color for name, _, color in explore.KEY}
    assert colors == {"80% range": cover.RANGE_80, "50% range": cover.RANGE_50,
                      "Our bid": cover.BID, "Point-forecast bid": explore.POINT,
                      "Generation": cover.GENERATION}
    assert "%(" not in explore.JS  # every colour of the page script comes from there
    assert set(re.findall(r'"(#[0-9a-f]{6})"', explore.JS)) == {
        cover.RANGE_80, cover.RANGE_50, cover.BID, explore.POINT}
