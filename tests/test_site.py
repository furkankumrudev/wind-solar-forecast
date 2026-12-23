"""Static project site (D-56, D-58, D-61): src/site/content.md, src/site/placeholders.py,
src/site/chart_theme.py and src/site/build_site.py.

Placeholders: every {group.name} of content.md has a source; every cell is read again here
with the csv module (independent of pandas and of src/site) and equals the value used, and the
text shown equals the cell formatted by the rules of Progress Report 2 (reductions 2 decimals,
coverage 1 decimal, TL with thousands separator, tau 3 decimals). content.md has no
hand-written result number. The HTML is self-contained (no outside script, stylesheet, image
or request; the fonts are embedded WOFF2; the charts are inline SVG), carries the Open-Meteo
attribution and the disclaimer, is the same byte for byte when built twice, and its takeaways
agree with the CSVs (values and the directions stated in the fixed text). Every chart has a
short title from content.md, not the description in its marker. τ̂ appears nowhere as τ +
combining circumflex (U+0302): MathML in the text, a positioned circumflex in the charts,
'τ-hat' in attributes. Every chart fits its column (640 px wide, 360 px on phones) and no
x-axis labels touch. The site loads no model code and uses none of the banned patterns of
docs/SITE_DESIGN.md (arrows in links, all-caps labels).

Views (D-58): the menu links go to the story (#/), Data and About; every #/view/<id> link to an
element of that view; the story holds the cover, 'How it works' and chapters 1–8 in the order
of content.md (the cover itself: tests/test_site_cover.py; the Data view: tests/test_site_data.py
and tests/test_site_more.py; the About view: tests/test_site_about.py);
the Data view has a picture of every chart of the story and every file read with its rows;
Wind | Solar switches hold a wind and a solar chart, and where content.md has a [TAKEAWAY SOLAR]
block, a takeaway per case with the values of that case. The marks a takeaway keeps when it is
read exist in its chart and are fewer than all.
In headless Edge or Chrome (skipped without one; tests/site_probe.py) at 1280, 1024, 768 and
390 px no view is wider than the window with any tab or switch, a switch shows the takeaway of
its case, a picture of the Data view opens the chart in a dialog that turns to the next one,
focus is visible, and on wide screens the figure stays in place while its takeaway is read and
dims the other marks.
"""

from __future__ import annotations

import calendar
import csv
import hashlib
import html
import io
import itertools
import json
import re
import subprocess
import sys
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote_to_bytes

import altair as alt
import pandas as pd
import pytest

from src.app import dashboard_charts as ch
from src.app import dashboard_data as dd
from src.app import dashboard_story as story
from src.site import about, cover, explore
from src.site import build_site as bs
from src.site import chart_theme as theme
from src.site import more_results as mr
from src.site import placeholders as ph
from tests import site_probe
from tests.test_dashboard_data import imported_modules, is_forbidden

ROOT = Path(__file__).resolve().parents[1]
CONTENT_TEXT = bs.CONTENT.read_text(encoding="utf-8")
KEYS = bs.content_keys(CONTENT_TEXT)


@pytest.fixture(scope="module")
def page() -> str:
    return site_probe.built_page()


def csv_cell(c: ph.Cell) -> str:
    """The raw text of a cell, read with the csv module."""
    with open(ROOT / c.file, encoding="utf-8", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if all(r[k] == v for k, v in c.where)]
    assert len(rows) == 1, (c.file, c.where, len(rows))
    return rows[0][c.column]


def raw(key: str) -> dict[str, str]:
    return {name: csv_cell(c) for name, c in ph.PLACEHOLDERS[key].cells.items()}


def pct(x: float, digits: int = 2) -> str:
    return f"{x * 100:.{digits}f}%".replace("-", "−")


def signed(x: float) -> str:
    return f"{x * 100:+.2f}%".replace("-", "−")


def reading(r: dict[str, str], prefix: str = "") -> str:
    fragile = r[f"{prefix}fragile"]
    assert fragile in ("True", "False")
    return r[f"{prefix}category"] + (", fragile" if fragile == "True" else "")


def day(ts: datetime) -> str:
    return f"{ts.day} {calendar.month_name[ts.month]} {ts.year}"


def best_baseline_reduction(r: dict[str, str]) -> float:
    return 1 - float(r["lgbm"]) / min(float(r[b]) for b in ph.BASELINES)


def effect(r: dict[str, str]) -> str:
    assert r["fragile"] == "False"  # the sentence does not name it
    return {"supported": "lowered", "contradicted": "raised",
            "no clear difference": "made no clear difference to"}[r["category"]]


# key -> the text expected from the raw cells, formatted here independently
EXPECTED = {
    "primary.reduction_2026": lambda r: pct(float(r["reduction"])),
    "primary.verdict_2026": reading,
    "wind_cal.effect_2026": effect,
    "solar_rule.effect_2026": effect,
    **{f"window.reduction_{days}_2026": lambda r: pct(float(r["reduction"]))
       for days in (7, 14, 60)},
    "weather_wind.reduction_2026": lambda r: pct(float(r["reduction"])),
    "weather_wind.verdict_2026": reading,
    "solar_cal.cost_increase_2026": lambda r: pct(-float(r["reduction"])),
    "solar_cal.verdict_2026": reading,
    "solar_cal.cost_change_2026": lambda r: signed(-float(r["reduction"])),
    "we.datetime": lambda r: (f"{day(datetime.fromisoformat(r['value']))} at "
                              f"{datetime.fromisoformat(r['value']):%H:%M} (Türkiye time)"),
    "we.hour": lambda r: (f"{day(datetime.fromisoformat(r['value']))}, "
                          f"{datetime.fromisoformat(r['value']):%H:%M}"),
    "we.tau_hat": lambda r: f"{float(r['value']):.3f}",
    "we.bid_tau": lambda r: f"{float(r['value']):,.1f}",
    "we.bid_point": lambda r: f"{float(r['value']):,.1f}",
    "we.realized": lambda r: f"{float(r['value']):,.1f}",
    "we.diff_vs_point": lambda r: f"{float(r['cost_rule']) - float(r['cost_point']):,.2f}",
    "pinball.lgbm_b_wind_2026": lambda r: f"{float(r['value']):,.1f}",
    "pinball.lgbm_b_vs_best_baseline_2026": lambda r: pct(best_baseline_reduction(r)),
    "pinball.lgbm_b_solar_2026": lambda r: f"{float(r['value']):,.1f}",
    "pinball.lgbm_b_vs_best_baseline_solar_2026": lambda r: pct(best_baseline_reduction(r)),
    "pinball.uncal_lower_solar_2026": lambda r: (
        f"; in 2026 the uncalibrated version was lower still ({float(r['uncal']):,.1f} MWh)"
        if float(r["uncal"]) < float(r["cal"]) else ""),
    "cov.wind_uncal_2026": lambda r: pct(float(r["value"]), 1),
    "cov.wind_cal_2026": lambda r: pct(float(r["value"]), 1),
    "cov.solar_uncal_2026": lambda r: pct(float(r["value"]), 1),
    "cov.solar_cal_2026": lambda r: pct(float(r["value"]), 1),
    "primary.sentence_2026": lambda r: (
        f"In the 2026 pre-registered test, our rule cut the wind imbalance cost by "
        f"{pct(float(r['reduction']))} against the point-forecast bid (95% interval of the "
        f"reduction {pct(float(r['low']))} to {pct(float(r['high']))}, 1-day blocks; reading: "
        f"{reading(r)})."),
    "posthoc.zero_hours_2025": lambda r: f"{int(r['value']):,}",
    "posthoc.zero_hours_2026": lambda r: f"{int(r['value']):,}",
    "posthoc.corr_2025": lambda r: f"{float(r['value']):.3f}",
    "posthoc.corr_2026": lambda r: f"{float(r['value']):.3f}",
    "test.period": lambda r: (f"{datetime.fromisoformat(r['first']).day} "
                              f"{calendar.month_name[datetime.fromisoformat(r['first']).month]}"
                              f" to {day(datetime.fromisoformat(r['last']))}"),
}


def decomposition_expected(case: str) -> tuple[str, list[str]]:
    """The dashboard sentence and the formatted cells it must contain."""
    r = raw(f"decomposition.{case}_2026")
    sentence = story.cost_answer(pd.read_csv(ROOT / dd.DECISION_TOTALS),
                                 pd.read_csv(ROOT / dd.COMPARISONS), case, 2026)
    parts = [signed(-float(r["tau_step"])), signed(-float(r["calibration"])),
             pct(abs(float(r["rule"]))), f"({reading(r, 'calibration_')})",
             f"({reading(r, 'rule_')})"]
    return sentence, parts


def test_every_placeholder_of_content_has_a_source_and_no_source_is_unused() -> None:
    assert KEYS, "content.md has no placeholder"
    assert set(KEYS) == set(ph.PLACEHOLDERS)
    for p in ph.PLACEHOLDERS.values():
        for c in p.cells.values():
            assert c.file.parts[0] == "reports", c.file
            assert (ROOT / c.file).is_file(), c.file


def test_every_cell_equals_the_csv() -> None:
    for key, p in ph.PLACEHOLDERS.items():
        values = ph.read_cells(key)
        for name, c in p.cells.items():
            text, value = csv_cell(c), values[name]
            if isinstance(value, bool):
                assert text == str(value), (key, name)
            elif isinstance(value, (int, float)):
                assert float(text) == float(value), (key, name)
            else:
                assert text == str(value), (key, name)


def test_every_placeholder_is_checked_here() -> None:
    others = {"decomposition.wind_2026", "decomposition.solar_2026", "git.commit",  # below
              "site.disclaimer"}
    years = {f"year.{case}_{name}" for case in ("wind", "solar")  # tests/test_site_data.py
             for name in ("cheaper", "days", "total")}
    assert set(EXPECTED) | others | years == set(ph.PLACEHOLDERS)


@pytest.mark.parametrize("key", sorted(EXPECTED))
def test_placeholder_text_is_the_formatted_cell(key: str) -> None:
    assert ph.resolve(key) == EXPECTED[key](raw(key))


@pytest.mark.parametrize("case", ["wind", "solar"])
def test_decomposition_is_the_dashboard_sentence_with_the_cells(case: str) -> None:
    sentence, parts = decomposition_expected(case)
    text = ph.resolve(f"decomposition.{case}_2026")
    assert text == sentence
    for part in parts:
        assert part in text, (case, part)


def test_uncalibrated_clause_follows_the_direction_of_the_csv() -> None:
    """The clause is written only when the uncalibrated pinball loss is the lower one."""
    render = ph.PLACEHOLDERS["pinball.uncal_lower_solar_2026"].render
    assert render({"cal": 609.7, "uncal": 543.2}, ROOT) == (
        "; in 2026 the uncalibrated version was lower still (543.2 MWh)")
    assert render({"cal": 543.2, "uncal": 609.7}, ROOT) == ""
    assert render({"cal": 543.2, "uncal": 543.2}, ROOT) == ""
    r = raw("pinball.uncal_lower_solar_2026")
    assert r["cal"] == raw("pinball.lgbm_b_solar_2026")["value"]  # the loss of the sentence
    shown = ph.resolve("pinball.uncal_lower_solar_2026")
    assert (shown != "") == (float(r["uncal"]) < float(r["cal"]))


def test_placeholders_that_are_not_results() -> None:
    assert ph.resolve("git.commit") == (dd.git_commit() or "unknown")
    assert ph.resolve("site.disclaimer") == dd.DISCLAIMER


@pytest.mark.parametrize("case", ["wind", "solar"])
def test_best_baseline_uses_every_baseline_of_the_file(case: str) -> None:
    with open(ROOT / dd.FORECAST_QUALITY, encoding="utf-8", newline="") as fh:
        methods = {r["method"] for r in csv.DictReader(fh) if r["case"] == case}
    baselines = {m for m in methods if not m.endswith(("_cal", "_uncal"))}
    assert baselines == set(ph.BASELINES)


def test_number_formats() -> None:
    assert ph.reduction(0.0752834) == "7.53%"
    assert ph.reduction(-0.10993) == "−10.99%"
    assert ph.coverage(0.647825) == "64.8%"
    assert ph.tau(0.3861461) == "0.386"
    assert ph.tl(1806.05) == "1,806.05"
    assert ph.mwh(5624.746) == "5,624.7"
    assert ph.count(383) == "383"
    with pytest.raises(ValueError):
        ph.count(1.5)


def test_direction_guards_stop_the_build() -> None:
    root = ROOT
    with pytest.raises(ValueError, match="content.md would be wrong"):
        ph.positive_reduction({"reduction": -0.01}, root)
    with pytest.raises(ValueError, match="content.md would be wrong"):
        ph.cost_increase({"reduction": 0.01}, root)
    with pytest.raises(ValueError, match="content.md would be wrong"):
        ph.effect({"category": "no clear difference", "fragile": True}, root)
    with pytest.raises(ValueError, match="content.md would be wrong"):
        ph.window_reduction({"reduction": 0.05, "low": 0.01, "high": 0.09}, root)
    with pytest.raises(ValueError, match="content.md would be wrong"):
        ph.worked_diff({"cost_rule": 1.0, "cost_point": 2.0}, root)
    with pytest.raises(ValueError, match="content.md would be wrong"):
        ph.lgbm_vs_best_baseline({"lgbm": 900.0, **dict.fromkeys(ph.BASELINES, 800.0)}, root)


def test_a_selector_must_match_one_row() -> None:
    c = ph.cell(dd.COMPARISONS, {"case": "wind"}, "reduction_2026")
    with pytest.raises(ValueError, match="rows"):
        c.read()


METHOD_CONSTANTS = ("19", "5%", "95%", "80%", "10:00", "30 days", "two days", "12:00 UTC",
                    "0.5", "1 TL/MWh", "93472ba", "7, 14 or 60 days", "chapter 5")
NOT_RESULTS = ("CC BY 4.0",)  # licence version


def hand_written_numbers(text: str) -> list[str]:
    """Numbers left in a text after removing placeholders, inline code, link targets, section
    numbers, years, the method constants and the identifiers of NOT_RESULTS."""
    t = bs.PLACEHOLDER.sub(" ", text)
    t = re.sub(r"`[^`]*`", " ", t)
    t = re.sub(r"\]\([^)]*\)", "]", t)
    t = re.sub(r"^## \d+\. ", "## ", t, flags=re.MULTILINE)
    t = re.sub(r"^\[STEP (\w+) \d\]", r"[STEP \1]", t, flags=re.MULTILINE)  # its chapter
    for s in sorted(METHOD_CONSTANTS + NOT_RESULTS, key=len, reverse=True):
        t = re.sub(r"(?<![\w.])" + re.escape(s) + r"(?![\w.]*\d)", " ", t)
    t = re.sub(r"(?<![\w.])20\d\d(?!\w|\.\d)", " ", t)  # a year, also before a full stop
    return re.findall(r"\d[\d.,:]*%?", t)


def test_content_has_no_hand_written_result_number() -> None:
    assert hand_written_numbers(CONTENT_TEXT) == []


def test_hand_written_number_check_is_not_vacuous() -> None:
    assert hand_written_numbers("our rule cut the cost by 7.53% in 2026") == ["7.53%"]
    assert hand_written_numbers("it was 95.1% and 19 levels") == ["95.1%"]
    assert hand_written_numbers("a 0.53 correlation") == ["0.53"]
    assert hand_written_numbers("Fall 2026–2027. It was 2026.5") == ["2026.5"]


def test_every_chart_has_a_block_and_a_takeaway() -> None:
    descs = re.findall(r"^\[CHART: (.+)\]$", CONTENT_TEXT, flags=re.MULTILINE)
    assert descs and set(descs) == set(bs.CHARTS)
    assert set(bs.SOLAR_CHARTS) <= set(bs.CHARTS)
    assert set(bs.CHARTS.values()) | set(bs.SOLAR_CHARTS.values()) == set(bs.BLOCKS)
    for desc, key in bs.SOLAR_CHARTS.items():  # the solar version of the same chart
        assert bs.CHARTS[desc].endswith("_wind") and key == bs.CHARTS[desc][:-5] + "_solar"
    blocks = [b.strip() for b in re.split(r"\n\s*\n", CONTENT_TEXT)]
    charts = [i for i, b in enumerate(blocks) if b.startswith("[CHART: ")]
    assert bs.CHARTS[blocks[charts[0]].splitlines()[0][8:-1]] == "days_wind"
    assert blocks[charts[0] + 1].startswith("Findings: ")  # the cover: findings, no takeaway
    for i, b in enumerate(blocks):
        if i in charts[1:]:
            assert blocks[i + 1].startswith("[TAKEAWAY] "), b
        if b.startswith("[TAKEAWAY SOLAR] "):  # after the takeaway of a chart with a solar title
            assert blocks[i - 1].startswith("[TAKEAWAY] "), b
            assert blocks[i - 2].startswith("[CHART: ") and "\nSolar title: " in blocks[i - 2]


def decode(uri: str) -> bytes:
    """The bytes of a percent-encoded data URI."""
    head, data = uri.split(",", 1)
    assert "base64" not in head
    return unquote_to_bytes(data)


SVG = re.compile(r'<svg[^>]* class="marks (chart-wide|chart-narrow|chart-panel)".*?</svg>',
                 flags=re.DOTALL)


def chart_svgs(page: str) -> list[str]:
    return [m.group(0) for m in SVG.finditer(page)]


SVG_NS = '"http://www.w3.org/2000/svg"'  # a namespace name in the script, not a request


def test_html_loads_nothing_from_outside(page: str) -> None:
    scripts = re.findall(r"<script([^>]*)>(.*?)</script>", page,
                         flags=re.DOTALL | re.IGNORECASE)
    assert len(scripts) == page.lower().count("<script") == 3
    assert [a for a, _ in scripts] == [' type="application/json" id="hour-data"',
                                       ' type="application/json" id="year-data"', ""]
    code = scripts[2][1]
    assert code.count(SVG_NS) == 1
    code = code.replace(SVG_NS, "")
    for bad in ("http", "//", "fetch", "XMLHttpRequest", "import", "eval", "Worker",
                "localStorage", "sessionStorage", "cookie", "src", "url("):
        assert bad not in code, bad
    assert "<link" not in page.lower()
    for bad in ("@import", "<iframe", "<object", "<embed", "<image", "<video", "<audio",
                "<source"):
        assert bad not in page, bad
    faces = re.findall(r"@font-face\{(.*?)\}", page)
    assert len(faces) == 2
    assert all(re.search(r"src:url\(data:font/woff2;base64,[A-Za-z0-9+/=]+\) format", f)
               for f in faces)
    for url in re.findall(r"url\(\s*['\"]?([^)'\"]{0,30})", page):
        assert url.startswith(("#", "data:font/woff2;")), url  # url(#id) of the schematic
    # the pictures of the year of the explorer, embedded
    images = re.findall(r"<img[^>]*>", page)
    assert len(images) == len(re.findall(r"\ssrc=", page)) == len(explore.CASES)
    assert all(re.search(r' src="data:image/png;base64,[A-Za-z0-9+/=]+">$', i) for i in images)
    hrefs = re.findall(r'\shref="([^"]*)"', page)
    outside = {h for h in hrefs if not h.startswith(("#", "data:text/csv"))}
    assert outside == {"https://open-meteo.com/", "https://creativecommons.org/licenses/by/4.0/"}
    svgs = chart_svgs(page)
    more = sum(1 if p.small else 2 for e in mr.entries(ROOT) for i in e.items for p in i.panels)
    charts = len(re.findall(r'<figure class="block" id="fig-', page)) + 1  # + the years (About)
    assert len(svgs) == 2 * charts + more
    for svg in svgs:
        links = set(re.findall(r"https?://[^\"'\s)]+", svg))
        assert links <= {"http://www.w3.org/1999/xlink"}, links
        assert "@import" not in svg and "<image" not in svg and "<foreignObject" not in svg


def test_html_has_attribution_and_disclaimer(page: str) -> None:
    """In the About view; the footer of every view leads there."""
    sources = about_part(page, "sources-and-licences")
    assert ('Weather data by <a href="https://open-meteo.com/">Open-Meteo.com</a>, licensed '
            'under <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>') \
        in sources
    for source in ("EPİAŞ Transparency Platform", "Natural Earth", "Literata"):
        assert source in sources, source
    assert html.escape(dd.DISCLAIMER, quote=False) in about_part(page, "what-it-is-not")


def about_part(page: str, sid: str) -> str:
    return re.search(rf'<section id="{sid}">(.*?)</section>', view_section(page, "about"),
                     flags=re.DOTALL).group(1)


def test_build_twice_gives_the_same_bytes(page: str, tmp_path: Path) -> None:
    a = bs.write(page, tmp_path / "a" / "index.html")
    b = bs.write(bs.build(), tmp_path / "b" / "index.html")
    assert hashlib.sha256(a).hexdigest() == hashlib.sha256(b).hexdigest()


FIGURE = re.compile(r'<figure class="block" id="fig-(\w+)" data-key="(\w+)" '
                    r'data-case="(\w+)"(?: data-takeaway="([\w-]+)")?>(.*?)</figure>',
                    flags=re.DOTALL)


def figures(page: str) -> list[tuple[str, str, str, str, str]]:
    """(uid, block key, case, takeaway id, body) of every chart block in the page."""
    return FIGURE.findall(page)


def test_every_chart_block_has_tabs_and_an_embedded_csv(page: str) -> None:
    figs = figures(page)
    assert {key for _, key, _, _, _ in figs} == set(bs.BLOCKS)
    for uid, key, case, takeaway, body in figs:
        block = bs.BLOCKS[key](ROOT)
        assert block.key == key and block.case == case
        for tab in ("chart", "table", "sources"):
            assert f'id="tab-{uid}-{tab}"' in body, (uid, tab)
        assert ">Download CSV</a>" in body and f'download="{key}.csv"' in body
        csv_uri = re.search(r'href="(data:text/csv[^"]*)"', body).group(1)
        got = pd.read_csv(io.StringIO(decode(csv_uri).decode("utf-8-sig")))
        assert list(got.columns) == list(block.table.columns), key
        assert len(got) == len(block.table) > 0, key
        if key == "days_wind":  # the cover: the findings beside it, no takeaway
            assert takeaway == ""
            continue
        assert takeaway and re.search(rf'<div class="takeaway" id="{takeaway}"'
                                      rf'(?: data-case="{case}")? data-step="\d+"', page), uid


def plain(fragment: str) -> str:
    """Text of an HTML fragment, with the MathML τ̂ written back as τ̂."""
    return html.unescape(re.sub(r"<[^>]+>", "", fragment.replace(bs.HAT_MATHML, bs.HAT)))


def takeaways(page: str) -> list[str]:
    boxes = re.findall(r'<div class="takeaway"[^>]*>.*?<p>(.*?)</p></div>', page,
                       flags=re.DOTALL)
    return [plain(b) for b in boxes]


def test_takeaways_are_the_content_with_the_saved_values(page: str) -> None:
    values = ph.resolve_all(KEYS)
    lines = re.findall(r"^\[TAKEAWAY(?: SOLAR)?\] (.+)$", CONTENT_TEXT, flags=re.MULTILINE)
    expected = [bs.PLACEHOLDER.sub(lambda m: values[m.group(1)], line) for line in lines]
    assert takeaways(page) == expected


def sentences(text: str) -> list[str]:
    return re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)


def test_no_takeaway_is_shown_twice(page: str) -> None:
    """No sentence is in two takeaway boxes of the story (the solar decomposition sentence
    only under the switch of chapter 6, not again in 7), and no box repeats another."""
    seen: dict[str, int] = {}
    for i, text in enumerate(takeaways(view_section(page, "story"))):
        for s in sentences(text):
            assert seen.setdefault(s, i) == i, s
    texts = takeaways(page)
    assert len(texts) == len(set(texts))
    solar = ph.resolve("decomposition.solar_2026")
    assert sum(solar in t for t in texts) == 1
    box = re.search(r'<div class="takeaway" id="tk-totals_solar" data-case="solar"[^>]*><p>'
                    r"(.*?)</p>", page).group(1)
    assert plain(box).startswith("In the 2026 pre-registered test (LightGBM B, solar)")


def test_solar_section_takeaway_is_built_from_the_csvs(page: str) -> None:
    """Section 7: the calibration step of the solar cost, the solar coverage before and after
    calibration and the near-zero price hours, formatted here from the raw cells."""
    change = float(raw("solar_cal.cost_change_2026")["reduction"])
    expected = (f"Calibration changed the 2026 solar cost by {signed(-change)} "
                f"({reading(raw('solar_cal.verdict_2026'))}), and the 80% range of the solar "
                f"model covered {pct(float(raw('cov.solar_cal_2026')['value']), 1)} of hours "
                f"after calibration against {pct(float(raw('cov.solar_uncal_2026')['value']), 1)}"
                f" before. Hours with a price of at most 1 TL/MWh: "
                f"{int(raw('posthoc.zero_hours_2025')['value']):,} in 2025 and "
                f"{int(raw('posthoc.zero_hours_2026')['value']):,} in 2026 (post-hoc).")
    box = re.search(r'<div class="takeaway" id="tk-reliability_solar_2"[^>]*>.*?<p>(.*?)</p></div>',
                    page, flags=re.DOTALL)
    assert box and "tk-reliability_solar_2" in view_section(page, "story")
    assert plain(box.group(1)) == expected
    # the same step and reading as in the decomposition sentence of section 6
    sentence, _ = decomposition_expected("solar")
    d = raw("decomposition.solar_2026")
    assert float(d["calibration"]) == change
    assert f"then changed it by {signed(-change)} ({reading(d, 'calibration_')})" in sentence


def test_fixed_text_agrees_with_the_csvs() -> None:
    """The directions written in content.md (the findings of the cover, takeaways and
    prose)."""
    wind = raw("primary.sentence_2026")
    assert float(wind["reduction"]) > 0  # findings, chapter 5: lower cost, 'cut'
    assert float(raw("weather_wind.reduction_2026")["reduction"]) > 0  # findings: 'lowered'
    solar_cal = raw("decomposition.solar_2026")
    assert float(solar_cal["calibration"]) < 0  # findings, 7: calibration raised the cost
    assert solar_cal["calibration_category"] == "contradicted"
    assert solar_cal["rule_category"] != "supported"  # 7: not clearly better
    hour = raw("we.diff_vs_point")
    assert float(hour["cost_rule"]) > float(hour["cost_point"])  # section 2: 'cost ... more'
    assert best_baseline_reduction(raw("pinball.lgbm_b_vs_best_baseline_2026")) > 0  # 'lower'
    assert best_baseline_reduction(raw("pinball.lgbm_b_vs_best_baseline_solar_2026")) > 0
    for case in ("wind", "solar"):  # section 4: the raw ranges were too narrow
        assert float(raw(f"cov.{case}_uncal_2026")["value"]) < 0.8
    # section 8: the main window has an interval without zero, the three others include it
    assert float(wind["low"]) > 0
    for days in (7, 14, 60):
        r = raw(f"window.reduction_{days}_2026")
        assert float(r["low"]) <= 0 <= float(r["high"]), days
    zero = [int(raw(f"posthoc.zero_hours_{y}")["value"]) for y in (2025, 2026)]
    assert zero[1] > zero[0]  # section 7: many more near-zero price hours
    for y in (2025, 2026):  # section 8: the correlation was low
        assert abs(float(raw(f"posthoc.corr_{y}")["value"])) < 0.2


def content_titles() -> list[str]:
    """The 'Title: ' line under each [CHART: ...] and [SCHEMATIC: ...] marker and the optional
    'Solar title: ' line after it, resolved."""
    values = ph.resolve_all(KEYS)
    titles = []
    for b in re.split(r"\n\s*\n", CONTENT_TEXT.strip()):
        lines = b.strip().splitlines()
        if lines[0].startswith(("[CHART: ", "[SCHEMATIC: ")):
            assert len(lines) in (2, 3) and lines[1].startswith("Title: "), lines[0]
            titles.append(bs.PLACEHOLDER.sub(lambda m: values[m.group(1)], lines[1][7:]))
            if len(lines) == 3:
                assert lines[2].startswith("Solar title: "), lines[0]
                titles.append(bs.PLACEHOLDER.sub(lambda m: values[m.group(1)], lines[2][13:]))
    return titles


def test_every_chart_has_a_short_title_not_its_description(page: str) -> None:
    captions = [plain(c) for c in re.findall(r"<figcaption>(.*?)</figcaption>",
                                             view_section(page, "story"))]
    titles = content_titles()
    # + the schematic
    assert captions == titles and len(titles) == len(bs.CHARTS) + len(bs.SOLAR_CHARTS) + 1
    markers = re.findall(r"^\[(?:CHART|SCHEMATIC): (.+)\]$", CONTENT_TEXT, flags=re.MULTILINE)
    for desc in markers:
        assert desc.lower() not in page.lower(), desc
    for title in titles:
        assert len(title) <= 60, title
        for style in ("pale", "solid", "dashed"):  # period styles belong in the notes
            assert style not in title.lower(), title


def test_title_of_the_worked_hour_is_read_from_the_csv() -> None:
    ts = datetime.fromisoformat(csv_cell(ph.worked("tau_hat", "hour")))
    assert f"The rule in one hour: {day(ts)}, {ts:%H:%M} (wind)" in content_titles()


def test_a_chart_marker_needs_a_title() -> None:
    with pytest.raises(ValueError, match="Title"):
        bs.block_title(["[CHART: x]"], {})
    with pytest.raises(ValueError, match="Title"):
        bs.block_title(["[CHART: x]", "a title without the prefix"], {})
    assert bs.solar_title(["[CHART: x]", "Title: a"], {}) is None
    assert bs.solar_title(["[CHART: x]", "Title: a", "Solar title: b"], {}) == "b"
    with pytest.raises(ValueError, match="Solar title"):
        bs.solar_title(["[CHART: x]", "Title: a", "b"], {})


def svg_hat(part: str) -> str:
    back, forward = theme.hat_shifts()
    return (f'<tspan font-style="italic">τ</tspan><tspan font-style="italic" dx="{back}em">ˆ'
            f'</tspan><tspan dx="{forward}em">{part}')


def test_no_bare_combining_hat_in_the_page_or_the_charts(page: str) -> None:
    assert bs.HAT == "τ\u0302"
    assert bs.HAT not in page
    svgs = chart_svgs(page)
    assert svgs and all(bs.HAT not in svg for svg in svgs)
    assert page.count(bs.HAT_MATHML) >= 10
    # spaces and punctuation around τ̂ are kept
    assert f"the rule estimates {bs.HAT_MATHML} from the average" in page
    assert (f'<span class="nb">{bs.HAT_MATHML} = {ph.resolve("we.tau_hat")}</span>, so the rule'
            in page)
    assert f"from the median to {bs.HAT_MATHML}, and calibrating" in page
    hat = svg_hat(" bid")
    assert sum(svg.count(hat) for svg in svgs) >= 8  # legend, five results, total cost; x2


def test_hat_replacements() -> None:
    assert (bs.html_hats('<p>at τ̂ from, τ̂, and <svg aria-label="the τ̂ bid"></svg> τ̂</p>')
            == f'<p>at {bs.HAT_MATHML} from, {bs.HAT_MATHML}, and '
               f'<svg aria-label="the τ-hat bid"></svg> {bs.HAT_MATHML}</p>')
    with pytest.raises(ValueError, match="title"):
        bs.html_hats("<title>τ̂</title>")
    assert (theme.hats('<text x="1">a τ̂ b</text><path aria-label="τ̂ x"/><text>τ̂</text>')
            == f'<text x="1">a {svg_hat(" b")}</tspan></text><path aria-label="τ-hat x"/>'
               f"<text>{svg_hat('')}</tspan></text>")


def test_hat_shifts_keep_the_advance_of_tau() -> None:
    """After the italic τ and its circumflex the pen stands where a regular τ ends (the chart
    labels were measured with it), and the circumflex is moved back over the τ."""
    back, forward = theme.hat_shifts()
    tau_regular = theme.glyph_metrics("normal", "τ")[0]
    tau_italic = theme.glyph_metrics("italic", "τ")[0]
    hat = theme.glyph_metrics("italic", "ˆ")[0]
    assert tau_italic + back + hat + forward == pytest.approx(tau_regular, abs=0.002)
    assert -tau_italic - hat < back < 0  # back over the τ, not past its left edge


def svg_width(svg: str) -> int:
    return int(re.search(r'<svg[^>]*\swidth="(\d+)"', svg).group(1))


def test_every_chart_fits_its_column(page: str) -> None:
    """Wide charts are drawn for the 640 px figure column (the cover: 760 px), phone charts for
    360 px; each is fitted to within 4 px of its width so that their text has the same size
    everywhere."""
    for uid, key, _, _, body in figures(page):
        wide, narrow = chart_svgs(body)
        assert 'class="marks chart-wide"' in wide and 'class="marks chart-narrow"' in narrow
        width = cover.WIDTH if key == "days_wind" else bs.FIG_WIDTH
        assert width - 4 <= svg_width(wide) <= width, uid
        assert bs.NARROW_WIDTH - 4 <= svg_width(narrow) <= bs.NARROW_WIDTH, uid
        assert 'font-family="Literata"' in wide and 'font-family="Literata"' in narrow, uid


MIN_GAP_PX = 4


def advance(text: str, px: float) -> float:
    """Width of a label in the embedded Literata (regular, the font the charts are measured
    and shown in)."""
    return px * sum(theme.glyph_metrics("normal", c)[0] for c in html.unescape(text))


def x_label_gaps(svg: str) -> list[tuple[str, str, float]]:
    """Gap in px between neighbouring shown labels of every horizontal axis of a chart SVG
    (labels that Vega hides against overlap have opacity 0)."""
    gaps = []
    for group in re.findall(r'<g class="mark-text role-axis-label"[^>]*>(.*?)</g>', svg):
        labels = []
        for attrs, text in re.findall(r"<text([^>]*)>([^<]*)</text>", group):
            if 'opacity="0"' in attrs:
                continue
            x, y = map(float, re.search(r"translate\(([^,]+),([^)]+)\)", attrs).groups())
            anchor = re.search(r'text-anchor="(\w+)"', attrs)
            px = float(re.search(r'font-size="([\d.]+)px"', attrs).group(1))
            w = advance(text, px)
            shift = {"start": 0, "middle": w / 2, "end": w}[anchor.group(1) if anchor
                                                              else "start"]
            labels.append((x - shift, x - shift + w, y, text))
        if len(labels) < 2 or len({round(y, 1) for _, _, y, _ in labels}) != 1:
            continue  # a vertical axis
        labels.sort()
        gaps += [(a[3], b[3], b[0] - a[1]) for a, b in itertools.pairwise(labels)]
    return gaps


def test_no_x_axis_labels_touch(page: str) -> None:
    for uid, _, _, _, body in figures(page):
        for svg in chart_svgs(body):
            gaps = x_label_gaps(svg)
            assert gaps, uid
            assert all(g >= MIN_GAP_PX for _, _, g in gaps), (uid, gaps)


def test_x_label_check_finds_touching_labels() -> None:
    """The check is not vacuous: the wind totals with the default tick count (before the
    dashboard set five ticks), drawn 160 px wide without the label separation of the site
    theme, have labels 2 px apart; with the separation, Vega hides one of them."""
    block = bs.totals_block(ROOT, "wind")
    assert block.chart.to_dict()["encoding"]["x"]["axis"]["tickCount"] == 5
    old = block.chart.encode(x=alt.X("total_cost_million_tl:Q", axis=alt.Axis(format=",.0f"),
                                     title="Total imbalance cost (million TL)"))
    spec = theme.spec(old, 160)
    assert spec["config"]["axis"]["labelSeparation"] == 6
    assert min(g for _, _, g in x_label_gaps(theme.render(spec))) >= MIN_GAP_PX
    del spec["config"]["axis"]["labelSeparation"]
    assert min(g for _, _, g in x_label_gaps(theme.render(spec))) < MIN_GAP_PX


def test_hour_chart_has_tau_across_like_the_figure_above_it() -> None:
    """The chart with both bids draws the hour as the one-hour figure of chapter 2 does (τ
    across, generation up) from the data and colours of the dashboard's chart, which keeps its
    own orientation."""
    block = bs.worked_hour_block(ROOT)
    site = block.chart.to_dict()
    for layer in site["layer"]:
        assert layer["encoding"]["x"]["field"] == "level"
        assert layer["encoding"]["x"]["scale"]["domain"] == [0, 1]
        assert layer["encoding"]["y"]["field"] == "mwh"
    fan, dec = dd.read_case("wind", ROOT)
    step = story.hour_step(fan, dec, dd.WORKED_HOUR, "wind", dd.read_worked_example(ROOT))
    curves, paths, mwh_range = story.hour_curves(fan, step)
    board = ch.hour_chart(curves, paths, mwh_range).to_dict()
    assert all(layer["encoding"]["x"]["field"] == "mwh" for layer in board["layer"])
    assert site["layer"][0]["encoding"]["color"] == board["layer"][0]["encoding"]["color"]
    assert site["layer"][1]["encoding"]["y"]["scale"]["domain"] == list(mwh_range)
    names = site["layer"][0]["encoding"]["color"]["scale"]["domain"]
    assert names == [*dict.fromkeys(curves["series"]), *dict.fromkeys(paths["series"])]
    # the guides: up from the τ axis to the curve, then left to the bid
    rule = paths[paths["series"] == dd.ARM_NAMES[step.tau_arm]].sort_values("order")
    assert list(rule["level"])[:2] == [step.tau_used] * 2 and list(rule["level"])[2] == 0
    assert list(rule["mwh"]) == [mwh_range[0], step.bid_rule_curve, step.bid_rule_curve]


def test_note_of_the_five_results_names_no_color_for_the_zero_line(page: str) -> None:
    """The zero line is thin and runs under the intervals; the note does not call it red."""
    note = bs.comparisons_block(ROOT).note
    assert "line at zero" in note and not re.search(r"\bred\b", note)
    assert "red zero line" not in page


def test_site_imports_no_model_code() -> None:
    modules = sorted((ROOT / "src" / "site").glob("*.py"))
    bad = {p.name: sorted(n for n in imported_modules(p) if is_forbidden(n)) for p in modules}
    assert not any(bad.values()), bad
    code = "import sys, src.site.build_site\nprint('\\n'.join(sorted(sys.modules)))\n"
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                         text=True, check=True).stdout.split()
    assert "src.site.placeholders" in out
    assert [m for m in out if is_forbidden(m)] == []


ROUTES = ["story", "data", "about"]
LABELS = ["The story", "Data", "About"]
HREFS = ["#/", "#/data", "#/about"]
SITE_NAME = "Wind and solar forecast value"


class Index(HTMLParser):
    """Ids and links of the page by view: the view of an element is the data-route of the
    <section class="view"> around it (None outside the views)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str | None] = []  # one entry per open <section>
        self.ids: dict[str, str | None] = {}
        self.links: list[tuple[str, dict[str, str], str | None]] = []  # href, attrs, view
        self.views: list[str] = []

    @property
    def route(self) -> str | None:
        return next((r for r in reversed(self.stack) if r), None)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag == "section":
            view = a.get("data-route") if "view" in a.get("class", "").split() else None
            if view:
                self.views.append(view)
            self.stack.append(view)
        if "id" in a:
            self.ids[a["id"]] = self.route
        if tag == "a" and "href" in a:
            self.links.append((a["href"], a, self.route))

    def handle_endtag(self, tag: str) -> None:
        if tag == "section":
            self.stack.pop()


@pytest.fixture(scope="module")
def index(page: str) -> Index:
    ix = Index()
    ix.feed(page)
    return ix


def view_section(page: str, route: str) -> str:
    start = re.search(rf'<section class="view" id="view-{route}" data-route="{route}">',
                      page).start()
    nxt = page.find('<section class="view"', start + 1)
    return page[start:nxt if nxt > 0 else page.index("</main>")]


def test_menu_links_go_to_the_views(page: str, index: Index) -> None:
    menu = re.search(r'<nav aria-label="Site">(.*?)</nav>', page).group(1)
    links = re.findall(r'<a href="([^"]+)" data-route="(\w+)"(?: aria-current="page")?>'
                       r"([^<]+)</a>", menu)
    assert [h for h, _, _ in links] == HREFS
    assert [r for _, r, _ in links] == ROUTES == index.views
    assert [html.unescape(t) for _, _, t in links] == LABELS
    assert re.search(rf'<a class="site-name" href="#/">{SITE_NAME}</a>', page)
    assert f"<title>{SITE_NAME}</title>" in page


def chapters(page: str) -> list[tuple[str, str, str]]:
    """(id, number, title) of the chapters of the story."""
    return re.findall(r'<section class="chapter[^"]*" id="([\w-]+)"[^>]*><h2><span '
                      r'class="ch-num">(\d+)</span>([^<]+)</h2>', page)


def test_every_view_has_content(page: str) -> None:
    story = view_section(page, "story")
    assert story.count('<section class="cover"') == 1
    assert re.search(r'<h1 id="title" tabindex="-1">Do honest forecast ranges make cheaper '
                     r"bids\?</h1>", story)
    found = chapters(story)
    titles = re.findall(r"^## (.+)$", CONTENT_TEXT, flags=re.MULTILINE)
    assert [n for _, n, _ in found] == [str(i) for i in range(1, 9)]
    assert titles[0] == "How it works"
    assert story.index('class="cover"') < story.index("<h2>How it works</h2>") < story.index(
        f'id="{found[0][0]}"')
    assert [html.unescape(t) for _, _, t in found] == [re.sub(r"^\d+\.\s*", "", t)
                                                       for t in titles[1:9]]
    assert found[-1][2] == "Limitations"
    for route, label in zip(ROUTES[1:], LABELS[1:], strict=True):
        body = view_section(page, route)
        assert f'<h1 tabindex="-1">{label}</h1>' in body, route
        assert '<p class="intro">' in body and "<h2>" in body, route
        assert len(plain(body)) > 1000, route
    heads = {r: re.findall(r"<h2>([^<]+)</h2>", view_section(page, r)) for r in ROUTES[1:]}
    assert heads == {
        "data": ["Any day of 2025", "Charts", "More results", "Source files"],
        "about": ["One day of bids, from weather forecast to cost",
                  "Seven years of data, one final test", "Words used here", "Who made it",
                  "What it is not", "Check a number", "Try the dashboard",
                  "Sources and licences", "Cite this work"]}


def test_every_site_link_goes_to_a_view_and_an_element_of_it(index: Index) -> None:
    site_links = [(h, r) for h, _, r in index.links if h.startswith("#")]
    assert len(site_links) > 15
    for href, _ in site_links:
        if not href.startswith("#/"):  # the skip link
            assert href == "#main" and "main" in index.ids, href
            continue
        route, _, anchor = href[2:].partition("/")
        if route == "" and not anchor:
            continue  # the story
        assert route in ROUTES, href
        if anchor:
            assert index.ids.get(anchor) == route, href


def test_no_banned_patterns(page: str) -> None:
    """docs/SITE_DESIGN.md: no arrows in links or buttons, no all-caps labels, no cards with a
    coloured top border; no ' · ' meta line in the text shown."""
    assert "→" not in page and "&rarr;" not in page
    style = re.search(r"<style>(.*?)</style>", page, flags=re.DOTALL).group(1)
    assert "uppercase" not in style and "border-top:3px" not in style
    body = re.sub(r"<(script|style)\b.*?</\1>", "", page, flags=re.DOTALL)
    assert " · " not in html.unescape(re.sub(r"<[^>]+>", "", body))


def pictures(page: str) -> list[tuple[str, str, str]]:
    """(place in the story, chart opened, title) of every picture of the Data view."""
    return re.findall(r'<li><a href="#/story/fig-(\w+)" data-open="(\w+)"><svg[^>]*>.*?</svg>'
                      r'<span class="pic-title">([^<]+)</span></a><p>[^<]+</p></li>',
                      view_section(page, "data"), flags=re.DOTALL)


def test_data_view_has_a_picture_of_every_chart_of_the_story(page: str, index: Index) -> None:
    """In the order of the story; a wind and a solar version are one picture, whose dialog has
    their switch (chapter 7 shows the solar reliability chart again)."""
    found = pictures(page)
    assert len(found) == view_section(page, "data").count('class="marks pic"') == 6
    assert all(place == uid and index.ids[f"fig-{uid}"] == "story" for place, uid, _ in found)
    story_keys = [key for _, key, _, _, _ in figures(view_section(page, "story"))]
    solar = {k[:-5] + "_solar" for _, k, _ in found if f"{k[:-5]}_solar" in bs.BLOCKS}
    assert [k for _, k, _ in found] == [k for k in dict.fromkeys(story_keys) if k not in solar]
    assert {k for _, k, _ in found} | solar == set(bs.BLOCKS)


def test_pictures_are_the_marks_of_their_charts(page: str) -> None:
    """No text and no axis: hidden from screen readers, the link has the title. As many marks
    as the chart has, in the same colours."""
    data = view_section(page, "data")
    figs = {key: body for uid, key, _, _, body in figures(page) if uid == key}
    for _, uid, _ in pictures(page):
        picture = re.search(rf'data-open="{uid}">(<svg[^>]*>.*?</svg>)', data,
                            flags=re.DOTALL).group(1)
        assert 'aria-hidden="true"' in picture and "<text" not in picture, uid
        assert "role-axis" not in picture and "role-legend" not in picture, uid
        assert marks(picture) == marks(chart_svgs(figs[uid])[0]) != [], uid


def marks(svg: str) -> list[tuple[str, str]]:
    """Fill and stroke of every mark, in the order drawn (without the reader of the cover)."""
    svg = re.sub(r'<g class="reader">.*?</g>', "", svg)
    groups = re.findall(r'<g class="mark-[\w-]+ role-mark[^>]*>(.*?)</g>', svg, flags=re.DOTALL)
    return [tuple("".join(re.findall(rf' {name}="([^"]+)"', tag)) for name in ("fill", "stroke"))
            for g in groups for tag in re.findall(r"<(?:path|rect|circle|line)\b[^>]*>", g)]


def test_data_files_list_the_files_read_and_their_rows(page: str) -> None:
    body = view_section(page, "data")
    rows = re.findall(r'<tr><td><code>(.*?)</code></td><td>.*?</td><td class="num">([\d,]+)'
                      r"</td></tr>", body)
    listed = {re.sub(r"<wbr>", "", f): int(n.replace(",", "")) for f, n in rows}
    used = {p.as_posix() for k in bs.BLOCKS for p in bs.BLOCKS[k](ROOT).files}
    used |= {c.file.as_posix() for p in ph.PLACEHOLDERS.values() for c in p.cells.values()}
    used |= {p.as_posix() for p in mr.files(mr.entries(ROOT))}  # More results
    used |= {p.as_posix() for p in (*explore.FILES, *about.FILES)}
    assert f"<h3>The {len(used)} files</h3>" in body
    assert set(listed) == used
    for name, n in listed.items():
        with open(ROOT / name, encoding="utf-8", newline="") as fh:
            assert n == sum(1 for _ in csv.DictReader(fh)) > 0, name
    assert set(bs.FILE_NOTES) == {Path(f) for f in used}


def test_wind_solar_switches(page: str, index: Index) -> None:
    groups = re.findall(r'<section class="chapter" id="([\w-]+)" data-show="wind"><h2>.*?'
                        r'<div class="figure-col" id="grp-(\w+)"><div class="case-switch"[^>]*>'
                        r"(.*?)</div>", page)
    assert len(groups) == len(bs.SOLAR_CHARTS) == 3
    assert all(index.ids[f"grp-{g}"] == "story" for _, g, _ in groups)
    for _, uid, buttons in groups:
        assert re.findall(r'data-case="(\w+)" aria-pressed="(\w+)">(\w+)<', buttons) == [
            ("wind", "true", "Wind"), ("solar", "false", "Solar")]
        start = page.index(f'id="grp-{uid}"')
        inside = figures(page[start:])[:2]
        assert [c for _, _, c, _, _ in inside] == ["wind", "solar"], uid
        assert inside[0][1] == uid and inside[1][1] == uid[:-5] + "_solar"
        if SWITCH_TAKEAWAYS[uid][1] is None:  # one takeaway for both cases
            assert inside[0][3] == inside[1][3] == f"tk-{uid}"
            assert re.search(rf'<div class="takeaway" id="tk-{uid}" data-step=', page)
        else:  # a takeaway per case
            assert (inside[0][3], inside[1][3]) == (f"tk-{inside[0][0]}", f"tk-{inside[1][0]}")
            for _, _, case, tid, _ in inside:
                assert f'<div class="takeaway" id="{tid}" data-case="{case}" data-step=' in page


def switch_takeaways() -> dict[str, tuple[str, str | None]]:
    """Key of the wind chart of each switch -> its [TAKEAWAY] line and its [TAKEAWAY SOLAR]
    line (None: one takeaway for both cases)."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", CONTENT_TEXT)]
    out = {}
    for i, b in enumerate(blocks):
        lines = b.splitlines()
        if lines[0].startswith("[CHART: ") and len(lines) == 3:
            solar = blocks[i + 2] if blocks[i + 2].startswith("[TAKEAWAY SOLAR] ") else None
            out[bs.CHARTS[lines[0][8:-1]]] = (
                blocks[i + 1][len("[TAKEAWAY] "):],
                solar[len("[TAKEAWAY SOLAR] "):] if solar else None)
    return out


SWITCH_TAKEAWAYS = switch_takeaways()


def expected_text(line: str) -> str:
    """A takeaway line of content.md with every placeholder formatted from the raw CSV cells
    (the decomposition sentence: the dashboard sentence, whose cells are checked above)."""
    def value(m: re.Match[str]) -> str:
        key = m.group(1)
        if key in EXPECTED:
            return EXPECTED[key](raw(key))
        case = re.fullmatch(r"decomposition\.(wind|solar)_2026", key).group(1)
        return decomposition_expected(case)[0]
    return bs.PLACEHOLDER.sub(value, line)


def test_switch_takeaways_have_the_values_of_their_case(page: str) -> None:
    """Pinball and total cost: a solar takeaway with the solar cells; reliability: the shared
    sentence, which names both cases."""
    assert {k: v[1] is not None for k, v in SWITCH_TAKEAWAYS.items()} == {
        "pinball_wind": True, "reliability_wind": False, "totals_wind": True}
    assert "best solar baseline" in SWITCH_TAKEAWAYS["pinball_wind"][1]
    assert SWITCH_TAKEAWAYS["totals_wind"][1] == "{decomposition.solar_2026}"
    assert "For solar" in SWITCH_TAKEAWAYS["reliability_wind"][0]
    for key, (wind_line, solar_line) in SWITCH_TAKEAWAYS.items():
        cases = [("wind", key, wind_line)]
        if solar_line is not None:
            cases.append(("solar", key[:-5] + "_solar", solar_line))
        for case, uid, line in cases:
            box = re.search(rf'<div class="takeaway" id="tk-{uid}"[^>]*>.*?<p>(.*?)</p></div>',
                            page, flags=re.DOTALL)
            assert plain(box.group(1)) == expected_text(line), (key, case)
    solar = expected_text(SWITCH_TAKEAWAYS["pinball_wind"][1])
    assert raw("pinball.lgbm_b_solar_2026")["value"][:3] in solar.replace(",", "")


def focus_of(page: str) -> dict[str, list[str]]:
    """Takeaway id -> the parts of mark labels it keeps (data-focus)."""
    return {tid: json.loads(html.unescape(f)) for tid, f in re.findall(
        r'<div class="takeaway" id="([\w-]+)"[^>]*? data-focus="([^"]+)"', page)}


def mark_labels(svg: str) -> list[str]:
    return [html.unescape(lab) for lab in re.findall(
        r'<g class="mark-[\w-]+ role-mark[^"]*"[^>]*>(.*?)</g>', svg, flags=re.DOTALL)
        for lab in re.findall(r'aria-label="([^"]*)"', lab)]


def kept(labels: list[str], stays: list[str]) -> list[str]:
    """The labels the page script keeps (site JS: highlight)."""
    return [lab for lab in labels if any(s in lab for s in stays)]


def test_takeaways_keep_marks_that_exist_and_dim_the_others(page: str) -> None:
    """Every part in a takeaway's focus matches a mark of its chart (wide and phone), and
    some marks are dimmed. The pinball takeaways keep LightGBM B calibrated and the best
    baseline of the CSV (and, for solar, the uncalibrated model the takeaway names)."""
    focus = focus_of(page)
    figs = {tid: body for _, _, _, tid, body in figures(page) if tid}
    assert set(focus) == {"tk-pinball_wind", "tk-pinball_solar", "tk-reliability_wind",
                          "tk-comparisons", "tk-totals_wind", "tk-totals_solar",
                          "tk-reliability_solar_2"}
    for tid, stays in focus.items():
        for svg in chart_svgs(figs[tid]):
            labels = mark_labels(svg)
            keep = kept(labels, stays)
            assert all(any(s in lab for lab in labels) for s in stays), tid
            assert 0 < len(keep) < len(labels), tid
            assert all("2026" in lab for lab in keep), tid
    for case, key in (("wind", "pinball.lgbm_b_vs_best_baseline_2026"),
                      ("solar", "pinball.lgbm_b_vs_best_baseline_solar_2026")):
        r = raw(key)
        best = min(ph.BASELINES, key=lambda b: float(r[b]))
        period = dd.PERIODS[2026]
        assert focus[f"tk-pinball_{case}"][:2] == [
            f"LightGBM, B, calibrated, {period}", f"{bs.METHOD_NAMES[best]}, {period}"], case
    assert f"LightGBM, B, uncalibrated, {dd.PERIODS[2026]}" in focus["tk-pinball_solar"]


def test_footer_is_one_sentence_and_a_link(page: str) -> None:
    """No names, course or code version (D-62); they are on the cover and in the About view."""
    footer = re.search(r'<footer class="site-footer">(.*?)</footer>', page,
                       flags=re.DOTALL).group(1)
    assert re.findall(r"<p>(.*?)</p>", footer) == [
        "A student project that looks back at past data. It is not investment advice.",
        '<a href="#/about/sources-and-licences">Sources and licences</a>']


def test_no_student_number_on_the_site(page: str) -> None:
    text = html.unescape(re.sub(r'(?:href|src)="data:[^"]*"', "", page))
    assert not re.search(r"(?<![\d.])\d{8}(?![\d.])", re.sub(
        r"<(script|style|svg)\b.*?</\1>", "", text, flags=re.DOTALL))
    assert "student number" not in page.lower()


def test_ids_are_unique(page: str) -> None:
    bs.check_ids(page)
    with pytest.raises(ValueError, match="twice"):
        bs.check_ids('<p id="a"></p><p id="a"></p>')


BROWSER = site_probe.browser()
needs_browser = pytest.mark.skipif(BROWSER is None, reason="no Edge or Chrome")
WIDTHS = [1280, 1024, 768, 390]


@pytest.fixture(scope="module", params=WIDTHS, ids=[f"{w}px" for w in WIDTHS])
def probed(request: pytest.FixtureRequest, page: str) -> dict:
    if BROWSER is None:
        pytest.skip("no Edge or Chrome")
    return site_probe.probe(page, request.param, BROWSER)


@needs_browser
def test_views_shown_one_at_a_time_without_overflow(probed: dict) -> None:
    width = probed["width"]
    assert probed["menu_routes"] == ROUTES and probed["menu_hrefs"] == HREFS
    assert probed["links_shown"] == len(ROUTES)
    for route, label in zip(ROUTES, LABELS, strict=True):
        res = probed["routes"][route]
        assert res["shown"] == [route], route  # one view at a time
        assert res["text"] > 1000 and res["current"] == label, route
        assert res["title"] == (SITE_NAME if route == "story" else f"{label} – {SITE_NAME}")
        for state, o in res["overflow"].items():
            assert o["scroll"] <= o["client"] == width and o["wide"] == [], (route, state, o)
    switches = {r: probed["routes"][r]["switches"] for r in ROUTES}
    assert switches == {"story": 3, "data": 0, "about": 0}
    assert all(probed["routes"][r]["solar_shown"] == n for r, n in switches.items())
    more = {r: probed["routes"][r]["more_switches"] for r in ROUTES}
    assert more == {"story": 0, "data": 3, "about": 0}  # explorer, monthly coverage, reliability
    assert all(probed["routes"][r]["more_solar"] == n for r, n in more.items())
    # More results: every entry closed on arrival (the overflow states above have them open)
    entries = {r: probed["routes"][r]["entries"] for r in ROUTES}
    # + the entry around the post-hoc tables and the list of the source files
    assert entries == {"story": 0, "data": len(mr.entries(ROOT)) + 2, "about": 0}
    assert all(probed["routes"][r]["entries_open"] == probed["routes"][r]["bodies_shown"] == 0
               for r in ROUTES)


@needs_browser
def test_more_results_open_by_route_and_keyboard(probed: dict) -> None:
    more = probed["more"]
    assert more["routes"] == {
        "more-coverage": {"open": ["more-coverage"], "show": "wind", "body": True,
                          "target": True},
        "res-reliability_all_solar": {"open": ["more-reliability_all"], "show": "solar",
                                      "body": True, "target": True},
        "res-posthoc_wind_check": {"open": ["more-posthoc", "more-posthoc_wind_check"],
                                   "show": None, "body": True, "target": True}}
    focus = more["focus"]
    assert focus["summary"] and focus["tab_index"] == 0 and focus["visible"]
    assert focus["outline"] == "solid 2px"
    assert focus["opened"] and focus["closed"]


@needs_browser
def test_wide_tables_fade_until_scrolled_to_the_end(probed: dict) -> None:
    fade = probed["more"]["fade"]
    assert fade["wider"]  # forecast quality is wider than its frame at every width tested
    assert (fade["start"], fade["start_after"]) == (True, "block")
    assert (fade["end"], fade["end_after"]) == (False, "none")
    assert fade["back"]
    assert fade["wrong"] == [] and 0 < fade["fading"] <= fade["frames"]


def shown_takeaway(line: str) -> str:
    """The text a browser shows for a takeaway line (τ̂ is MathML: τ then ˆ)."""
    return re.sub(r"\s+", " ", expected_text(line).replace(bs.HAT, "τˆ")).strip()


@needs_browser
def test_switch_shows_the_takeaway_of_its_case(probed: dict) -> None:
    shown = {g["grp"]: g for g in probed["routes"]["story"]["switch_takeaways"]}
    assert set(shown) == {f"grp-{k}" for k in SWITCH_TAKEAWAYS}
    for key, (wind_line, solar_line) in SWITCH_TAKEAWAYS.items():
        g = shown[f"grp-{key}"]
        assert g["wind"] == [shown_takeaway(wind_line)], key
        assert g["solar"] == [shown_takeaway(solar_line or wind_line)], key
        if solar_line is not None:
            assert g["wind"] != g["solar"], key


@needs_browser
def test_data_view_opens_a_chart_in_a_dialog(probed: dict) -> None:
    dialog = probed["dialog"]
    assert dialog["open"] and dialog["chart"] == 1 and dialog["takeaway"] and dialog["closed"]
    assert 0 <= dialog["left"] < dialog["right"] <= probed["width"]
    assert dialog["hash"] == "#/data"  # the picture opens the dialog, not the story
    # the chart of the cover: a picture in the dialog, its reader of hours stays on the cover
    assert probed["cover_dialog"] == {"open": True, "chart": 1, "sliders": 0, "focusable": 0}
    assert dialog["ids"] and all(i.endswith("-dlg") for i in dialog["ids"])


@needs_browser
def test_dialog_turns_through_every_chart(probed: dict, page: str) -> None:
    steps, uids = probed["dialog"]["steps"], [uid for _, uid, _ in pictures(page)]
    links = [f"#/story/fig-{uid}" for uid in uids]
    assert [s["link"] for s in steps] == links
    assert [s["count"] for s in steps] == [f"{i} of {len(uids)}" for i in range(1, len(uids) + 1)]
    assert [(s["first"], s["last"]) for s in steps] == [
        (i == 0, i == len(uids) - 1) for i in range(len(uids))]
    titles = {uid: plain(re.search(r"<figcaption>(.*?)</figcaption>", body).group(1))
              for uid, _, _, _, body in figures(page)}
    for uid, s in zip(uids, steps, strict=True):
        solar = uid[:-5] + "_solar"
        shown = ({"wind": uid, "solar": solar} if solar in bs.BLOCKS else {"one": uid})
        assert set(s["cases"]) == set(shown), uid
        for case, key in shown.items():
            seen = s["cases"][case]
            assert seen["title"] == [titles[key].replace(bs.HAT, "τˆ")], (uid, case)
            assert seen["charts"] == 1 and seen["wide"] <= 0, (uid, case)
            assert seen["takeaways"] == (uid != "days_wind"), (uid, case)
    assert probed["dialog"]["after_last"] == links[-1]  # no picture after the last one
    assert probed["dialog"]["back"] == links[-2]


@needs_browser
def test_figure_stays_and_the_takeaway_dims_other_marks_on_wide_screens(
        probed: dict, page: str) -> None:
    story = probed["story"]
    stays = focus_of(page)["tk-pinball_wind"]
    if probed["width"] >= 900:
        assert story["position"] == "sticky"
        assert story["col_top"] == pytest.approx(float(story["top"].removesuffix("px")), abs=1)
        assert story["chapter_top"] < story["col_top"]  # the chapter has moved on, not the figure
        assert story["active"] == story["takeaway_step"] == "2"
        at = story["at_takeaway"]
        assert at["dimmed"] > 0 and at["kept"]
        assert all(any(s in lab for s in stays) for lab in at["kept"])
        assert story["active_text"] == "1" and story["at_text"]["dimmed"] == 0
    else:  # phones: the figure is in the text, nothing dimmed
        assert story["position"] == "static"
        assert story["at_takeaway"]["dimmed"] == story["at_text"]["dimmed"] == 0


@needs_browser
def test_focus_is_visible(probed: dict) -> None:
    focus = probed["focus"]
    assert focus["link"] and focus["visible"] and focus["outline"] == "solid 2px"
    assert focus["plot"] and focus["plot_visible"] and focus["ring"] == "visible"
    assert focus["plot_outline"] == "none"  # the ring around the handle instead


@needs_browser
def test_probe_sees_overflow(page: str) -> None:
    """The overflow check is not vacuous: a 600 px box in the About view is found."""
    head = "<h2>Who made it</h2>"
    assert page.count(head) == 1
    wide = page.replace(head, head + '<div style="width:600px">x</div>', 1)
    res = site_probe.probe(wide, 390, BROWSER)["routes"]["about"]["overflow"]["chart"]
    assert res["scroll"] > res["client"] and res["wide"]
