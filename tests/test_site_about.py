"""The About view (src/site/about.py, D-62): the map, one day of bids on a line of time, the
years of data and the words used.

The places on the map are those of the weather inputs of the models, at their coordinates, inside
the outline of the country. The line of time starts with the weather run and has the bid, the
delivery day and its end at their hours; its curves are the cells of the hourly files, and only
what was known at the bid is drawn in black before the delivery day. The years are the cells of
the monthly profiles, with the first days of the three periods of periods.csv; what the texts say
about the periods holds in that file. In headless Edge or Chrome (skipped without one) no label
of the map or of the years covers another one at 1280, 768 and 390 px, and on wide screens each
text stands under its part of the line of time.
"""

from __future__ import annotations

import csv
import html
import io
import json
import re
import tempfile
from pathlib import Path

import pandas as pd
import pytest

import tests.test_site as ts
from src.app import dashboard_data as dd
from src.data import probe_weather
from src.features import info_set
from src.site import about, cover
from src.site import build_site as bs
from tests import site_probe

ROOT = dd.ROOT
FIRST_HOUR = pd.Timestamp("2025-08-01 15:00")  # 12:00 UTC two days before delivery
BID_HOUR = pd.Timestamp("2025-08-02 10:00")
DELIVERY = pd.Timestamp("2025-08-03")


@pytest.fixture(scope="module")
def page() -> str:
    return site_probe.built_page()


@pytest.fixture(scope="module")
def view(page: str) -> str:
    return ts.view_section(page, "about")


def figure(view: str, key: str) -> str:
    return re.search(rf'<figure class="block [\w-]+" id="fig-{key}">(.*?)</figure>', view,
                     flags=re.DOTALL).group(1)


def csv_rows(path: Path | str) -> list[dict[str, str]]:
    with open(ROOT / path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


# ---- the map


def test_places_are_the_weather_inputs_of_the_models() -> None:
    plain = str.maketrans("çğıöşüİ", "cgiosui")
    used = {**dict.fromkeys(info_set.WIND_LOCATIONS, "wind"),
            **dict.fromkeys(info_set.SOLAR_LOCATIONS, "solar")}
    assert {name.translate(plain).lower().translate(plain): place
            for name, place in about.PLACES.items()} == {
        name: (*probe_weather.LOCATIONS[name][:2], case) for name, case in used.items()}


def inside(x: float, y: float, ring: list[list[float]]) -> bool:
    odd = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) / (y2 - y1) * (x2 - x1):
            odd = not odd
    return odd


def test_places_stand_inside_the_outline_drawn(view: str) -> None:
    """The points of the drawing, read back into degrees, are the saved outline, and every name
    has its point at its place."""
    saved = json.loads(about.OUTLINE.read_text(encoding="utf-8"))
    assert "Natural Earth" in saved["source"] and "public domain" in saved["source"]
    rings = saved["rings"]
    drawn = re.search(r'<svg viewBox="0 0 (\d+) (\d+)" aria-hidden="true"><path d="([^"]+)"', view)
    width, height = int(drawn.group(1)), int(drawn.group(2))
    for ring, path in zip(rings, drawn.group(3).split("Z")[:-1], strict=True):
        points = [tuple(map(float, p.split())) for p in path[1:].split("L")]
        assert len(points) == len(ring)
        for (x, y), (lon, lat) in zip(points, ring, strict=True):
            assert 0 <= x <= width and 0 <= y <= height
            assert about.WEST + x / width * (about.EAST - about.WEST) == pytest.approx(lon, abs=.01)
            assert about.NORTH - y / height * (about.NORTH - about.SOUTH) == pytest.approx(
                lat, abs=.01)
    names = re.findall(r'<li style="left:([\d.]+)%;top:([\d.]+)%"><i style="background:([^"]+)">'
                       r"</i><span>([^<]+)</span></li>", view)
    assert [n for *_, n in names] == list(about.PLACES)
    for left, top, color, name in names:
        lat, lon, case = about.PLACES[name]
        assert any(inside(lon, lat, ring) for ring in rings), name
        assert about.WEST + float(left) / 100 * (about.EAST - about.WEST) == pytest.approx(
            lon, abs=.01)
        assert about.NORTH - float(top) / 100 * (about.NORTH - about.SOUTH) == pytest.approx(
            lat, abs=.01)
        assert color == about.COLORS[case]


def test_note_of_the_map_counts_the_places(view: str) -> None:
    words = {2: "two", 3: "three", 5: "five"}
    n = {case: sum(p[2] == case for p in about.PLACES.values()) for case in ("wind", "solar")}
    note = re.search(r"<figcaption>(.*?)</figcaption></figure>", view).group(1)
    assert (f"read for {words[sum(n.values())]} places: {words[n['wind']]} for wind (black) and "
            f"{words[n['solar']]} for solar (ochre)") in note


# ---- one day of bids


def test_moments_are_those_of_the_forecast_setup(view: str) -> None:
    """The weather run D-2 12:00 UTC, the bid at the forecast origin, the last known hour."""
    run = DELIVERY - pd.Timedelta(days=2) + pd.Timedelta(hours=12)
    assert info_set.MAIN_RUN == "d2_12z"
    assert run.tz_localize("UTC").tz_convert(dd.TZ).tz_localize(None) == FIRST_HOUR
    assert info_set.origin(DELIVERY).tz_localize(None) == BID_HOUR
    known = info_set.last_observed(DELIVERY).tz_localize(None)
    assert known == FIRST_HOUR + pd.Timedelta(hours=18)  # where the black line ends
    assert about.MOMENTS == {"weather": 0, "bid": 19, "delivery": 33, "cost": 57}
    assert (about.WEATHER_RUN, about.ORIGIN, about.DELIVERY) == (FIRST_HOUR, BID_HOUR, DELIVERY)
    steps = re.findall(r"<li><h3>([^<]+)</h3><p>", figure(view, "one_day_of_bids"))
    assert steps == ["1 August, 15:00", "2 August, 10:00", "3 August", "After 3 August"]


def hours() -> list[dict[str, float | pd.Timestamp]]:
    """The 57 hours drawn, from the hourly files."""
    out = []
    for fan, dec in zip(csv_rows(dd.hourly_path("fan", "wind")),
                        csv_rows(dd.hourly_path("decision", "wind")), strict=True):
        t = pd.Timestamp(fan["time"]).tz_localize(None)
        if FIRST_HOUR <= t < DELIVERY + pd.Timedelta(days=1):
            out.append({"time": t, "generation_mwh": float(dec["y_mwh"]),
                        "our_bid_mwh": float(dec["bid_tau_cal"]),
                        **{f"q{int(lv * 100)}_mwh": float(fan[f"cal_{lv}"])
                           for lv in (0.1, 0.25, 0.75, 0.9)}})
    assert len(out) == 57
    return out


def test_table_has_the_forecast_of_the_delivery_day_only(view: str) -> None:
    uri = re.search(r'href="(data:text/csv[^"]*)" download="one_day_of_bids\.csv"', view).group(1)
    got = pd.read_csv(io.StringIO(ts.decode(uri).decode("utf-8-sig")))
    want = hours()
    assert list(got["time"]) == [f"{h['time']:%Y-%m-%d %H:%M}" for h in want]
    for column in cover.COLUMNS:
        for i, h in enumerate(want):
            if column == "generation_mwh" or h["time"] >= DELIVERY:
                assert got[column][i] == h[column], (column, h["time"])
            else:  # not known at the bid
                assert pd.isna(got[column][i]), (column, h["time"])


@pytest.mark.parametrize("phone", [False, True], ids=["wide", "phone"])
def test_line_of_time_is_to_scale(view: str, phone: bool) -> None:
    svg = re.search(rf'<svg class="chart-{"narrow" if phone else "wide"}" viewBox="0 0 (\d+) (\d+)"'
                    r'.*?</svg>', figure(view, "one_day_of_bids"), flags=re.DOTALL)
    width, body = int(svg.group(1)), svg.group(0)
    verticals = [float(x) for x in re.findall(
        r'<line x1="([\d.]+)" x2="\1" y1="[\d.]+" y2="[\d.]+" class="axis"/>', body)]
    px = width / (57 if phone else 57 + about.AFTER)
    assert verticals == pytest.approx([0.5, 19 * px, 33 * px, min(57 * px, width - .5)], abs=.06)
    base = float(re.search(r'x1="0" x2="[\d.]+" y1="([\d.]+)" y2="\1" class="axis"/>',
                           body).group(1))
    level = float(re.search(r'y1="([\d.]+)" y2="\1" class="grid"/>', body).group(1))
    per_mwh = (base - level) / about.LABEL_MWH
    assert f">{about.LABEL_MWH:,} MWh</text>" in body
    all_hours = hours()

    def points(first: int, last: int, column: str) -> list[float]:
        return [n for i in range(first, last + 1)
                for n in (i * px, base - all_hours[i][column] * per_mwh)]

    lines = re.findall(r'<path d="([^"]+)" fill="none" stroke="([^"]+)"', body)
    drawn = [(color, [float(n) for n in re.findall(r"[\d.]+", d)]) for d, color in lines]
    # our bid for the day; the generation in black up to the last hour known at the bid
    # (09:00), in grey until midnight, in black again on the delivery day
    want = [(cover.BID, points(33, 56, "our_bid_mwh")),
            (about.UNKNOWN, points(18, 33, "generation_mwh")),
            (cover.GENERATION, points(0, 18, "generation_mwh")),
            (cover.GENERATION, points(33, 56, "generation_mwh"))]
    assert [c for c, _ in drawn] == [c for c, _ in want]
    for (_, got), (_, numbers) in zip(drawn, want, strict=True):
        assert got == pytest.approx(numbers, abs=.16)
    areas = re.findall(r'<path d="([^"]+)Z" fill="(#[0-9a-f]{6})"/>', body)
    assert [c for _, c in areas] == [cover.RANGE_80, cover.RANGE_50]
    for (d, _), (low, high) in zip(areas, (("q10_mwh", "q90_mwh"), ("q25_mwh", "q75_mwh")),
                                   strict=True):
        got = [float(n) for n in re.findall(r"[\d.]+", d)]
        back = points(33, 56, low)
        pairs = [back[i:i + 2] for i in range(0, len(back), 2)][::-1]
        assert got == pytest.approx(points(33, 56, high) + [n for p in pairs for n in p], abs=.16)


def test_line_of_time_is_marked_as_an_example(view: str) -> None:
    body = figure(view, "one_day_of_bids")
    assert dd.PERIODS[2025] in body
    assert "<i>One day is an illustration, not evidence.</i>" in body
    assert cover.key_html() in body


# ---- the years


def test_years_are_the_cells_of_the_monthly_profiles(view: str) -> None:
    uri = re.search(r'href="(data:text/csv[^"]*)" download="monthly_generation\.csv"', view)
    got = pd.read_csv(io.StringIO(ts.decode(uri.group(1)).decode("utf-8-sig")))
    n = 0
    for case, path in about.PROFILES.items():
        saved = {f"{r['year']}-{int(m):02d}": float(v) for r in csv_rows(path)
                 for m, v in r.items() if m != "year" and v}
        shown = got.dropna(subset=f"{case}_mwh").set_index("month")[f"{case}_mwh"].to_dict()
        assert shown == saved, case
        n = max(n, len(saved))
    assert len(got) == n == 81 and list(got["month"]) == sorted(got["month"])


def periods(name: str, track: str = "") -> set[tuple[str, str]]:
    return {(r["start"], r["end"]) for r in csv_rows(about.PERIODS)
            if r["period"] == name and track in ("", r["track"])}


def test_texts_about_the_years_hold_in_the_periods_file(view: str) -> None:
    body = figure(view, "monthly_generation")
    assert re.findall(r"<div><h3>([^<]+)</h3>", body) == ["Learn: 2020 to 2024", "Choose: 2025",
                                                          "Test: 2026"]
    assert periods("train", "A") == {("2020-01-01", "2024-12-31")}
    assert periods("train", "B") == {("2024-03-16", "2024-12-31")}
    assert "Those with weather forecasts start in March 2024" in body
    assert periods("validation") == {("2025-01-01", "2025-12-31")}
    ends = {r["target"]: r["end"] for r in csv_rows(about.PERIODS) if r["period"] == "test"}
    assert ends == {"wind_rt": "2026-09-30", "sun_uevm": "2026-08-31"}
    assert "up to September for wind and August for solar" in body
    assert "Then the models learn again, with 2025 included." in body
    plan = (ROOT / "docs/TEST_PLAN.md").read_text(encoding="utf-8")
    assert re.search(r"Retrain every model .{0,90}on training plus validation data", plan)


def test_chart_of_the_years_draws_its_table() -> None:
    table, starts = about.years_table(ROOT), about.phase_starts(ROOT)
    assert {p: str(t.date()) for p, t in starts.items()} == {
        "train": "2020-01-01", "validation": "2025-01-01", "test": "2026-01-01"}
    spec = about.years_chart(table, starts).to_dict()
    sets = sorted((pd.DataFrame(rows) for rows in spec["datasets"].values()), key=len)
    assert list(sets[0]["name"]) == ["learn", "choose", "test"]
    assert list(pd.to_datetime(sets[0]["month"])) == list(starts.values())
    drawn = sets[1].assign(month=pd.to_datetime(sets[1]["month"]))
    pd.testing.assert_frame_equal(drawn, table, check_dtype=False)
    top = max(layer["encoding"]["y"]["scale"]["domain"][1] for layer in spec["layer"]
              if "scale" in layer["encoding"].get("y", {}))
    assert table.drop(columns="month").max().max() <= top


# ---- words and the end


def test_words_are_explained_once(view: str) -> None:
    words = re.findall(r"<div><dt>(.*?)</dt><dd>(.*?)</dd></div>", view)
    names = [ts.plain(w) for w, _ in words]
    assert names == ["Day-ahead bid", "Imbalance cost", "Point-forecast bid", "Quantile",
                     "80% range", "Calibration", f"{bs.HAT} (tau hat)", "Pinball loss",
                     "Track A, track B", "Pre-registered"]
    for name, (_, meaning) in zip(names, words, strict=True):
        text = ts.plain(meaning)
        assert text[0].isupper() and text.endswith("."), name
        assert len(text) < 140, name  # one or two short sentences


def test_command_and_plan_named_in_about_exist(view: str) -> None:
    assert "<code>streamlit run app/Summary.py</code>" in view
    assert (ROOT / "app/Summary.py").is_file()
    assert "<code>docs/TEST_PLAN.md</code>, fixed in commit 93472ba" in view
    assert (ROOT / "docs/TEST_PLAN.md").is_file()


# ------------------------------------------------------------------ in the browser
PROBE = r"""
<script>
addEventListener("load", function () { setTimeout(run, 50); });
function run() {
  var d = document, out = {width: innerWidth};
  function all(s, r) { return Array.prototype.slice.call((r || d).querySelectorAll(s)); }
  function shown(e) { return e.getClientRects().length > 0; }
  function box(e) { var b = e.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; }
  location.hash = "#/about";
  window.dispatchEvent(new HashChangeEvent("hashchange"));
  out.map = {area: box(d.querySelector(".map-area")), names: all(".map-area li span").map(box),
             dots: all(".map-area li i").map(box)};
  var svg = all(".timeline svg").filter(function (s) { return shown(s) && !s.closest(".cover-key"); })[0];
  out.timeline = {numbers: all("text.lab", svg).map(function (t) { return t.textContent; }),
    lines: all("line.axis", svg).map(box).filter(function (b) { return b[2] - b[0] < 3; }).map(function (b) { return (b[0] + b[2]) / 2; }),
    steps: all(".moments li").map(function (l) { return l.getBoundingClientRect().left; }),
    text: all("text", svg).map(function (t) { return parseFloat(getComputedStyle(t).fontSize) * svg.getScreenCTM().a; })};
  var years = all(".years-fig svg.marks").filter(shown);
  out.years = {charts: years.length, labels: all("text", years[0]).filter(function (t) {
    return t.textContent && t.getAttribute("opacity") !== "0"; }).map(function (t) { return [t.textContent].concat(box(t)); }),
    area: box(years[0])};
  var foot = d.querySelector(".site-footer");
  out.footer = foot.innerText.trim().split(/\n+/);
  d.querySelector(".site-footer a").click();
  setTimeout(function () {
    out.sources = {hash: location.hash, top: d.getElementById("sources-and-licences").getBoundingClientRect().top,
                   height: innerHeight};
    parent.postMessage(JSON.stringify(out), "*");
  }, 300);
}
</script>
"""

BROWSER = site_probe.browser()
needs_browser = pytest.mark.skipif(BROWSER is None, reason="no Edge or Chrome")


@pytest.fixture(scope="module", params=[1280, 768, 390], ids=["1280px", "768px", "390px"])
def run(request: pytest.FixtureRequest, page: str) -> dict:
    if BROWSER is None:
        pytest.skip("no Edge or Chrome")
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        (tmp / "site.html").write_text(page.replace("</body>", PROBE + "</body>", 1),
                                       encoding="utf-8")
        done = site_probe.headless(BROWSER, tmp, "site.html#/", request.param, 800,
                                   ["--dump-dom"])
    start = done.stdout.find('<pre id="probe">')
    if start < 0:
        raise RuntimeError(f"probe gave no result: {done.stderr[-800:]}")
    end = done.stdout.index("</pre>", start)
    return json.loads(html.unescape(done.stdout[start + len('<pre id="probe">'):end]))


def meet(a: list[float], b: list[float]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


@needs_browser
def test_names_on_the_map_do_not_meet(run: dict) -> None:
    left, _, right, _ = run["map"]["area"]
    names, dots = run["map"]["names"], run["map"]["dots"]
    assert len(names) == len(dots) == 5
    for i, a in enumerate(names):
        assert left <= a[0] and a[2] <= right, i
        # the line boxes are higher than the letters: 3 px of each may touch
        others = [b for j, b in enumerate(names) if j != i] + dots
        assert not any(meet([a[0], a[1] + 3, a[2], a[3] - 3], b) for b in others), i


@needs_browser
def test_texts_stand_under_their_part_of_the_line_of_time(run: dict) -> None:
    line = run["timeline"]
    assert len(line["lines"]) == 4
    if run["width"] >= 900:
        assert line["numbers"] == []
        assert line["steps"] == pytest.approx(line["lines"], abs=1.6)
    else:  # numbers over the lines, the texts as a numbered list
        assert line["numbers"] == ["1", "2", "3", "4"]
        assert len(set(line["steps"])) == 1
    assert all(10.5 <= px <= 16.5 for px in line["text"]), line["text"]


@needs_browser
def test_labels_of_the_years_do_not_meet(run: dict) -> None:
    years = run["years"]
    assert years["charts"] == 1
    labels, (left, _, right, _) = years["labels"], years["area"]
    assert {"learn", "choose", "test"} < {t for t, *_ in labels}
    for i, (name, *a) in enumerate(labels):
        assert left - 1 <= a[0] and a[2] <= right + 1, name
        for other, *b in labels[i + 1:]:
            assert not meet(a, b), (name, other)


@needs_browser
def test_footer_leads_to_the_sources(run: dict) -> None:
    assert run["footer"] == [
        "A student project that looks back at past data. It is not investment advice.",
        "Sources and licences"]
    assert run["sources"]["hash"] == "#/about/sources-and-licences"
    assert 0 <= run["sources"]["top"] < run["sources"]["height"]
