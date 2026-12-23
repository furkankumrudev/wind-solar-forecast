"""The opening of the site (src/site/cover.py, docs/SITE_DESIGN.md, D-61).

Cover: the five days are the default days of the dashboard's hourly view and hold the hour of
the worked example; every number of their table is the cell of the hourly file (read here with
the csv module), and the lines and ranges of the chart stand where those numbers put them. The
findings are the saved cells, formatted here again, and every word in italic is the reading in
comparisons.csv. How it works: four drawings marked as schematic, whose counts and proportions
agree with what they show.

Also checked here, because they came with the cover: the labels of the chart marks, which the
page shows under the pointer, are the cells of their year; the sentence of chapter 8 about the
two weather choices holds in the tables by year; the print rules leave out what only works on a
screen.

In headless Edge or Chrome (skipped without one), at 1280 px and at 390 px with reduced motion:
every hour of the five days is read with the pointer and with the keyboard, the label of a mark
is shown under the pointer, and Back returns to the place in the story the reader left.
"""

from __future__ import annotations

import csv
import html
import itertools
import json
import re
import tempfile
from pathlib import Path
from statistics import NormalDist

import pandas as pd
import pytest

import tests.test_site as ts
from src.app import dashboard_data as dd
from src.site import build_site as bs
from src.site import chart_theme as theme
from src.site import cover
from src.site import placeholders as ph
from tests import site_probe

ROOT = dd.ROOT
BROWSER = site_probe.browser()
needs_browser = pytest.mark.skipif(BROWSER is None, reason="no Edge or Chrome")
HOURS = 24 * cover.DAYS


@pytest.fixture(scope="module")
def page() -> str:
    return site_probe.built_page()


@pytest.fixture(scope="module")
def table() -> pd.DataFrame:
    return cover.days_table(ROOT)


def part(page: str) -> str:
    return re.search(r'<section class="cover".*?</section>', page, flags=re.DOTALL).group(0)


def overview(page: str) -> str:
    return re.search(r'<section class="overview".*?</section>', page, flags=re.DOTALL).group(0)


def hourly(kind: str) -> list[dict[str, str]]:
    """The rows of the five days in an hourly wind file, read with the csv module."""
    first, last = (pd.Timestamp(d).date().isoformat() for d in dd.DEFAULT_RANGE)
    with open(ROOT / dd.hourly_path(kind, "wind"), encoding="utf-8", newline="") as fh:
        return [r for r in csv.DictReader(fh) if first <= r["time"][:10] <= last]


# ------------------------------------------------------------------ the five days
def test_five_days_are_the_dashboard_days_with_the_worked_hour(table: pd.DataFrame) -> None:
    """The days are not picked for the picture: the hourly view of the dashboard opens with
    them, and they hold the hour of chapter 2."""
    days = sorted({str(t)[:10] for t in table["time"]})
    first, last = (pd.Timestamp(d).date().isoformat() for d in dd.DEFAULT_RANGE)
    assert (days[0], days[-1]) == (first, last) and len(days) == cover.DAYS
    assert len(table) == HOURS
    assert pd.Timestamp(dd.WORKED_HOUR).date().isoformat() in days


def test_five_days_are_no_showcase_of_the_rule() -> None:
    """On these days our bid cost more than the point-forecast bid."""
    rows = hourly("decision")
    ours, point = (sum(float(r[c]) for r in rows) for c in ("cost_tau_cal", "cost_median_uncal"))
    assert ours > point


def test_five_days_are_the_cells_of_the_hourly_files(table: pd.DataFrame) -> None:
    rows = {kind: hourly(kind) for kind in ("fan", "decision")}
    assert all(len(r) == HOURS for r in rows.values())
    for name, (kind, column) in cover.COLUMNS.items():
        assert list(table[name]) == [float(r[column]) for r in rows[kind]], name
    times = [r["time"][:16].replace("T", " ") for r in rows["fan"]]
    assert [str(t)[:16].replace("T", " ") for t in table["time"]] == times
    assert (table["q10_mwh"] <= table["q25_mwh"]).all()
    assert (table["q75_mwh"] <= table["q90_mwh"]).all()


def numbers(path: str) -> list[tuple[float, float]]:
    n = [float(x) for x in re.findall(r"-?[\d.]+", path)]
    return list(zip(n[::2], n[1::2], strict=True))


def test_chart_draws_the_numbers_of_its_table(page: str, table: pd.DataFrame) -> None:
    """Both sizes: each line and both edges of each range pass through the values (a hundredth
    of a pixel is 0.3 MWh)."""
    svgs = ts.chart_svgs(part(page))
    assert len(svgs) == 2
    for svg in svgs:
        paths = [p for g in re.findall(r'<g class="mark-(?:area|line) role-mark[^>]*>(.*?)</g>',
                                       svg, flags=re.DOTALL)
                 for p in re.findall(r'\sd="(M[^"]+)"', g)]
        area80, area50, bid, came = (numbers(p) for p in paths[:4])
        assert len(came) == len(bid) == HOURS and len(area80) == len(area50) == 2 * HOURS
        # the scale from the axis: 0 at the bottom, the top value at 0
        top = max(float(t.replace(",", "")) for t in re.findall(r">([\d,]+)</text>", svg)
                  if t != "0")

        def values(points: list[tuple[float, float]], top: float = top) -> list[float]:
            return [top * (1 - y / cover.HEIGHT) for _, y in points]

        for got, name in ((values(bid), "our_bid_mwh"), (values(came), "generation_mwh"),
                          (sorted(values(area80)), None), (sorted(values(area50)), None)):
            if name:
                assert got == pytest.approx(list(table[name]), abs=0.5), name
        assert sorted(values(area80)) == pytest.approx(
            sorted([*table["q10_mwh"], *table["q90_mwh"]]), abs=0.5)
        assert sorted(values(area50)) == pytest.approx(
            sorted([*table["q25_mwh"], *table["q75_mwh"]]), abs=0.5)
        steps = [b[0] - a[0] for a, b in itertools.pairwise(came)]
        assert max(steps) - min(steps) < 0.03  # equal hours


def test_key_names_every_colour_of_the_chart(page: str) -> None:
    body = part(page)
    key = re.search(r'<ul class="cover-key">(.*?)</ul>', body).group(1)
    assert re.findall(r"<span>([^<]+)</span>", key) == [k for k, _, _ in cover.KEY]
    marks = re.findall(r'<g class="mark-(?:area|line) role-mark[^>]*>(.*?)</g>',
                       ts.chart_svgs(body)[0], flags=re.DOTALL)
    for (_, kind, color), mark in zip(cover.KEY, marks, strict=True):
        assert color in key
        assert f'{"fill" if kind == "area" else "stroke"}="{color}"' in mark


def test_five_days_carry_their_labels(page: str) -> None:
    note = re.search(r'<p class="note">(.*?)</p>', part(page)).group(1)
    first, last = (pd.Timestamp(d) for d in dd.DEFAULT_RANGE)
    assert note.startswith(f"{first.day}–{last.day} {last:%B %Y}, Türkiye time, 2025 validation.")
    assert note.endswith("<i>Illustrative days, not evidence.</i>")


# ------------------------------------------------------------------ the findings
def reduction(key: str) -> float:
    return float(ts.raw(key)["reduction"])


def test_findings_are_the_cells_of_the_2026_test(page: str) -> None:
    before, after = (ts.pct(float(ts.raw(f"cov.wind_{v}_2026")["value"]), 1)
                     for v in ("uncal", "cal"))
    expected = [
        (f"For wind, our bidding rule lowered the imbalance cost by "
         f"{ts.pct(reduction('primary.reduction_2026'))} against the point-forecast bid "
         f"({ts.reading(ts.raw('primary.verdict_2026'))})."),
        (f"Calibration made the wind ranges more honest: the 80% range held {after} of hours "
         f"instead of {before}. It made no clear difference to the cost."),
        (f"Adding weather forecasts to the model lowered the wind cost by "
         f"{ts.pct(reduction('weather_wind.reduction_2026'))} "
         f"({ts.reading(ts.raw('weather_wind.verdict_2026'))})."),
        (f"For solar, our rule made no clear difference to the cost, and calibration raised it "
         f"by {ts.pct(-reduction('solar_cal.cost_increase_2026'))} "
         f"({ts.reading(ts.raw('solar_cal.verdict_2026'))}).")]
    box = re.search(r'<div class="findings">(.*?)</div>', part(page), flags=re.DOTALL).group(1)
    assert [ts.plain(li) for li in re.findall(r"<li>(.*?)</li>", box)] == expected
    # closer to 80% after calibration than before: 'more honest'
    uncal, cal = (float(ts.raw(f"cov.wind_{v}_2026")["value"]) for v in ("uncal", "cal"))
    assert abs(cal - 0.8) < abs(uncal - 0.8)


def test_words_in_italics_are_the_readings_of_the_test(page: str) -> None:
    box = re.search(r'<div class="findings">(.*?)</div>', part(page), flags=re.DOTALL).group(1)
    shown = re.findall(r"<i>([^<]+)</i>", box)
    keys = ("primary.verdict_2026", "wind_cal.effect_2026", "weather_wind.verdict_2026",
            "solar_rule.effect_2026", "solar_cal.verdict_2026")
    assert shown == [ts.raw(k)["category"] for k in keys]
    assert "words in italics are the readings of the test plan" in box
    assert 'href="#/story/the-test-did-the-rule-save-money"' in box


def test_head_names_the_project_and_the_people(page: str) -> None:
    body = part(page)
    subtitle = ts.plain(re.search(r'<p class="subtitle">(.*?)</p>', body).group(1))
    assert subtitle == ("Probabilistic forecasting of wind and solar generation in Türkiye and "
                        "the decision value of prediction intervals")
    byline = ts.plain(re.search(r'<p class="byline">(.*?)</p>', body).group(1))
    assert byline.startswith("Furkan Kumru, advised by Doç. Dr. Melih Çınar ")
    assert "Yıldız Technical University" in byline
    # the title of the citation in the About view
    title = "Probabilistic Forecasting of Wind and Solar Generation in Türkiye and the Decision"
    assert title in page and title.lower().replace("ü", "u") in subtitle.lower().replace("ü", "u")


# ------------------------------------------------------------------ how it works
def test_four_steps_lead_to_their_chapters(page: str) -> None:
    body = overview(page)
    links = re.findall(r'<h3><a href="#/story/([\w-]+)">([^<]+)</a></h3>', body)
    numbers_by_id = {cid: n for cid, n, _ in ts.chapters(page)}
    assert [(numbers_by_id[c], t) for c, t in links] == [
        ("3", "Forecast a range"), ("4", "Make the probabilities honest"),
        ("2", "Bid the right quantile"), ("5", "Test it once")]
    drawings = re.findall(r'<svg class="step-drawing"[^>]*aria-label="([^"]*)"', body)
    assert len(drawings) == 4 and all(d.startswith("Schematic, no data: ") for d in drawings)
    assert "The four drawings are schematic and hold no data." in body


def test_drawing_of_calibration_counts_what_it_shows() -> None:
    svg = cover.draw_calibration()
    boxes = [tuple(map(float, r)) for r in re.findall(
        r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"', svg)]
    dots = [(float(x), float(y), fill) for x, y, fill in re.findall(
        r'<circle cx="([\d.]+)" cy="([\d.]+)" r="3" fill="([^"]+)"', svg)]
    assert len(boxes) == len(dots) == 20
    hits = []
    for (x, y, w, h), (cx, cy, fill) in zip(boxes, dots, strict=True):
        assert x <= cx <= x + w
        hits.append(y <= cy <= y + h)
        assert (fill == cover.GENERATION) == hits[-1]  # a filled dot is inside its range
    before, after = sum(hits[:10]), sum(hits[10:])
    assert f"before: {before} of 10 inside" in svg and f"after: {after} of 10 inside" in svg
    assert before < after == 8  # an 80% range
    # the same ten outcomes on both sides
    assert [d[1] for d in dots[:10]] == [d[1] for d in dots[10:]]


def test_drawing_of_the_rule_cuts_costs_and_outcomes_in_the_same_share() -> None:
    """The green line has the share of the outcomes on its left that the bar gives to 'cost of
    too much', and it stands below the middle because that cost is the smaller one."""
    svg = cover.draw_bid()
    axis = re.search(rf'<line x1="([\d.]+)" x2="([\d.]+)" y1="82" y2="82" '
                     rf'stroke="{theme.GRAPHITE}"/>', svg)
    left, right = float(axis.group(1)), float(axis.group(2))
    bid, cut = (float(x) for x in re.findall(
        rf'<line x1="([\d.]+)" x2="[\d.]+" [^>]*stroke="{cover.BID}"', svg))
    middle = (left + right) / 2
    share = NormalDist(middle, 40).cdf(bid)
    assert share == pytest.approx(cover.SHARE, abs=0.001)
    assert (cut - left) / (right - left) == pytest.approx(share, abs=0.001)
    assert bid < middle and share < 0.5


# ------------------------------------------------------------------ labels under the pointer
def test_labels_of_the_marks_are_the_cells_of_their_year(page: str) -> None:
    """Cost reductions with their intervals, total costs and pinball losses of the story."""
    labels = [lab for svg in ts.chart_svgs(ts.view_section(page, "story"))
              for lab in ts.mark_labels(svg)]
    years = tuple(dd.PERIODS)
    comparisons = pd.read_csv(ROOT / dd.COMPARISONS)
    totals = pd.read_csv(ROOT / dd.DECISION_TOTALS)
    quality = pd.read_csv(ROOT / dd.FORECAST_QUALITY)

    def interval(r: pd.Series, y: int) -> str:
        low, high = r[f"reduction_ci_low_1d_{y}"], r[f"reduction_ci_high_1d_{y}"]
        return f"{ts.pct(r[f'reduction_{y}'])} (95% interval {ts.pct(low)} to {ts.pct(high)})"

    cells = {
        "intervals": {(y, interval(r, y)) for y in years for _, r in comparisons.iterrows()},
        "costs": {(y, f"{v / 1e6:,.1f} million TL") for y in years
                  for v in totals[f"total_cost_tl_{y}"]},
        "losses": {(y, f"{v:,.1f} MWh") for y in years
                   for c in quality.columns if c.startswith("pinball") and c.endswith(str(y))
                   for v in quality[c]}}
    patterns = {"intervals": r"[−\d.]+% \(95% interval [^)]*\)", "costs": r"[\d,.]+ million TL",
                "losses": r"[\d,.]+ MWh"}
    expected = {"intervals": 10, "costs": 20, "losses": 48}  # wind and solar, both years
    for name, pattern in patterns.items():
        found = {(int(m.group(1)), m.group(2)) for lab in labels
                 if (m := re.search(rf", (20\d\d)[^:]*: ({pattern})$", lab))}
        assert len(found) == expected[name], name
        assert found <= cells[name], (name, found - cells[name])


def test_a_mark_label_never_shows_a_raw_number(page: str) -> None:
    for svg in ts.chart_svgs(page):
        for lab in ts.mark_labels(svg):
            assert not re.search(r"\d\.\d{4,}", lab), lab
    value = {"row": "a", "period": "p", "reduction": "−0.0087", "reduction_ci_low_1d": "0.5",
             "reduction_ci_high_1d": "7.53%"}
    assert bs.interval_label(value) == ("a, p", "−0.87% (95% interval 50.00% to 7.53%)")


# ------------------------------------------------------------------ chapter 8 and print
def test_weather_choices_hold_in_the_tables_of_2024_and_2025() -> None:
    """Chapter 8: hour alignment (D-28) and the wind locations (D-29) were chosen with tables
    that also covered 2026; the years before point to the same choices."""
    t = pd.read_csv(ROOT / "reports/data_audit/weather/hour_alignment_best.csv",
                    dtype={"year": str})
    t = t[t["kind"] == "d2_12z"]
    assert "2026" in set(t["year"])
    wind = t[(t["feature"] == "wind_speed_100m") & (t["transform"] == "speed")]
    for year in ("2024", "2025"):
        sun = t[t["feature"].str.contains("radiation") & (t["year"] == year)]
        assert len(sun) and (sun["best_shift_k"] == -1).all(), year
        w = wind[wind["year"] == year].set_index("location")
        assert w.loc["mean_wind_3", "best_shift_k"] == 0, year
        kept = [w.loc[p, "corr_k0"] for p in ("canakkale", "izmir", "balikesir")]
        assert w.loc["hatay", "corr_k0"] < 0.25 and min(kept) > 0.6, year
        assert w.loc["mean_wind_3", "corr_k0"] > w.loc["mean_wind_4", "corr_k0"], year


def test_print_leaves_out_what_needs_a_screen(page: str) -> None:
    rules = bs.PRINT_CSS[bs.PRINT_CSS.index("@media print{"):]
    # after the styles of the views, which they change
    assert page.count("@media print{") == 1
    assert page.index("@media print{") > page.index(".about-top{") > page.index(".year-box{")
    hidden = re.search(r"([^{}]+)\{display:none!important\}", rules).group(1)
    for name in (".masthead", ".case-switch", ".tabs>label", ".tab-link", ".hour-read", ".tip",
                 ".screen", ".sources", ".day-nav", ".day-hover"):
        assert name in hidden, name
    assert "position:static!important" in rules  # the figure beside the text
    assert "svg.marks .dim{opacity:1}" in rules


# ------------------------------------------------------------------ in the browser
PROBE = r"""
<script>
addEventListener("load", function () { setTimeout(run, 50); });
function run() {
  var d = document, out = {width: innerWidth};
  function all(s, r) { return Array.prototype.slice.call((r || d).querySelectorAll(s)); }
  function shown(e) { return e.getClientRects().length > 0; }
  var plot = d.getElementById("days-plot"), read = d.getElementById("hour-read");
  var svg = all("svg", plot).filter(shown), line, m, n;
  out.charts = svg.length;
  svg = svg[0];
  line = svg.querySelector(".came");
  m = line.getScreenCTM();
  n = line.getAttribute("d").match(/-?[\d.]+/g).map(Number);
  function at(i) { return {x: n[2 * i] * m.a + m.e, y: n[2 * i + 1] * m.d + m.f}; }
  function state(i) {
    var reader = svg.querySelector(".reader"), dot = reader.querySelector("circle");
    var b = dot.getBoundingClientRect(), p = at(i);
    return {text: read.textContent, on: reader.classList.contains("on"),
            off: Math.max(Math.abs(b.left + b.width / 2 - p.x), Math.abs(b.top + b.height / 2 - p.y)),
            now: plot.getAttribute("aria-valuenow"), value: plot.getAttribute("aria-valuetext")};
  }
  function point(type, i, kind, down) {
    var p = at(i);
    plot.dispatchEvent(new PointerEvent(type, {clientX: p.x + 0.4, clientY: p.y, bubbles: true,
      pointerType: kind, buttons: down ? 1 : 0}));
    return state(i);
  }
  function key(k) {
    plot.dispatchEvent(new KeyboardEvent("keydown", {key: k, bubbles: true, cancelable: true}));
    return state(Number(plot.getAttribute("aria-valuenow")));
  }
  out.hint = read.textContent;
  out.motion = getComputedStyle(line).animationName;
  out.hours = [];
  for (var i = 0; i < n.length / 2; i++) out.hours.push(point("pointermove", i, "mouse"));
  plot.dispatchEvent(new PointerEvent("pointerleave", {pointerType: "mouse"}));
  out.left = state(0);
  out.touch_move = point("pointermove", 30, "touch");        // scrolling over the chart
  out.touch = point("pointerdown", 30, "touch", true);
  plot.focus();
  out.focus = {is: plot === d.activeElement, role: plot.getAttribute("role"),
               max: plot.getAttribute("aria-valuemax")};
  out.keys = {home: key("Home"), right: key("ArrowRight"), day: key("PageUp"),
              back: key("ArrowLeft"), end: key("End"), after_end: key("ArrowRight")};
  plot.blur();
  out.blurred = state(0);

  /* the label of a mark under the pointer */
  function tip() {
    var t = d.querySelector(".tip");
    return !t || t.hidden ? null : {text: t.textContent, hats: t.querySelectorAll("math").length,
      box: t.getBoundingClientRect().toJSON()};
  }
  out.tips = [];
  ["pinball_wind", "comparisons", "totals_wind", "reliability_wind"].forEach(function (k) {
    all("#fig-" + k + " .role-mark > [aria-label]").filter(shown).forEach(function (mark, i) {
      if (i % 3) return;
      var b = mark.getBoundingClientRect();
      mark.dispatchEvent(new PointerEvent("pointermove", {bubbles: true, pointerType: "mouse",
        clientX: b.left + b.width / 2, clientY: b.top + b.height / 2}));
      out.tips.push({label: mark.getAttribute("aria-label"), tip: tip()});
    });
  });
  d.querySelector("h1").dispatchEvent(new PointerEvent("pointermove", {bubbles: true}));
  out.tip_after = tip();

  /* Back: real navigation, as a reader does it */
  var place = d.getElementById("the-test-did-the-rule-save-money");
  window.scrollTo(0, Math.round(place.getBoundingClientRect().top + scrollY));
  out.back = {before: Math.round(scrollY)};
  d.querySelector('.masthead nav a[data-route="data"]').click();
  setTimeout(function () {
    out.back.data = {y: Math.round(scrollY), hash: location.hash,
                     view: all(".view").filter(shown).map(function (v) { return v.id; }).join()};
    history.back();
    setTimeout(function () {
      out.back.after = {y: Math.round(scrollY), hash: location.hash,
                        view: all(".view").filter(shown).map(function (v) { return v.id; }).join()};
      parent.postMessage(JSON.stringify(out), "*");
    }, 600);
  }, 400);
}
</script>
"""


def probe(page: str, width: int, extra: list[str]) -> dict:
    exe = site_probe.find_browser(BROWSER)
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        (tmp / "site.html").write_text(page.replace("</body>", PROBE + "</body>", 1),
                                       encoding="utf-8")
        run = site_probe.headless(exe, tmp, "site.html#/", width, 800, ["--dump-dom", *extra])
    start = run.stdout.find('<pre id="probe">')
    if start < 0:
        raise RuntimeError(f"probe gave no result: {run.stderr[-800:]}")
    end = run.stdout.index("</pre>", start)
    return json.loads(html.unescape(run.stdout[start + len('<pre id="probe">'):end]))


@pytest.fixture(scope="module", params=[(1280, []), (390, ["--force-prefers-reduced-motion"])],
                ids=["1280px", "390px-reduced-motion"])
def run(request: pytest.FixtureRequest, page: str) -> dict:
    if BROWSER is None:
        pytest.skip("no Edge or Chrome")
    width, extra = request.param
    return probe(page, width, extra)


def spoken(row: pd.Series) -> str:
    """The sentence of an hour, from the table formatted here."""
    t = pd.Timestamp(row["time"])
    v = {c: ph.mwh(float(row[c])) for c in cover.COLUMNS}
    return (f"{t.day} {t:%B} {t.year}, {t:%H:%M}: 80% range {v['q10_mwh']} to {v['q90_mwh']} MWh, "
            f"our bid {v['our_bid_mwh']} MWh, generation {v['generation_mwh']} MWh.")


@needs_browser
def test_every_hour_is_read_under_the_pointer(run: dict, table: pd.DataFrame) -> None:
    assert run["charts"] == 1  # the wide or the phone chart
    assert re.fullmatch(r"(Point at|Tap) an hour to read its numbers\.", run["hint"])
    assert len(run["hours"]) == HOURS
    for (i, row), got in zip(table.iterrows(), run["hours"], strict=True):
        assert got["text"] == got["value"] == spoken(row)
        assert got["on"] and got["now"] == str(i) and got["off"] < 0.6  # the dot on the line
    assert run["left"]["text"] == run["hint"] and not run["left"]["on"]
    assert not run["touch_move"]["on"]  # a finger that scrolls past reads nothing
    assert run["touch"]["text"] == spoken(table.iloc[30])


@needs_browser
def test_hours_are_read_with_the_keyboard(run: dict, table: pd.DataFrame) -> None:
    assert run["focus"] == {"is": True, "role": "slider", "max": str(HOURS - 1)}
    for name, i in (("home", 0), ("right", 1), ("day", 25), ("back", 24), ("end", HOURS - 1),
                    ("after_end", HOURS - 1)):
        assert run["keys"][name]["text"] == spoken(table.iloc[i]), name
    assert run["blurred"]["text"] == run["hint"]


@needs_browser
def test_generation_is_drawn_once_and_not_with_reduced_motion(run: dict) -> None:
    assert (run["motion"] == "none") == (run["width"] < 600)


@needs_browser
def test_label_of_a_mark_is_shown_under_the_pointer(run: dict) -> None:
    assert len(run["tips"]) > 15
    for t in run["tips"]:
        assert t["tip"], t["label"]
        assert t["tip"]["text"] == t["label"].replace(bs.HAT_PLAIN, "τˆ")
        assert t["tip"]["hats"] == t["label"].count(bs.HAT_PLAIN)
        box = t["tip"]["box"]
        assert 0 <= box["left"] and box["right"] <= run["width"], t["label"]
    assert any(t["tip"]["hats"] for t in run["tips"])
    assert run["tip_after"] is None


@needs_browser
def test_back_returns_to_the_place_the_reader_left(run: dict) -> None:
    back = run["back"]
    assert back["before"] > 2000
    assert back["data"] == {"y": 0, "hash": "#/data", "view": "view-data"}
    assert back["after"]["view"] == "view-story"
    assert back["after"]["y"] == pytest.approx(back["before"], abs=2)
