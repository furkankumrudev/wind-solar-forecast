"""Static project site (D-56, D-57): src/site/content.md, src/site/placeholders.py and
src/site/build_site.py.

Placeholders: every {group.name} of content.md has a source; every cell is read again here
with the csv module (independent of pandas and of src/site) and equals the value used, and the
text shown equals the cell formatted by the rules of Progress Report 2 (reductions 2 decimals,
coverage 1 decimal, TL with thousands separator, tau 3 decimals). content.md has no
hand-written result number. The HTML is self-contained (no outside script, stylesheet, font or
image; one inline script), carries the Open-Meteo attribution and the disclaimer, is the same
byte for byte when built twice, and its takeaways agree with the CSVs (values and the directions
stated in the fixed text). Every chart has a short title from content.md, not the description in
its marker. τ̂ appears nowhere as τ + combining circumflex (U+0302): MathML in the text, a
positioned circumflex in the charts, 'τ-hat' in attributes. No chart is wider than the text and
no x-axis labels touch. The site loads no model code.

Pages (D-57): every menu link goes to a page with content, every #/route/<id> link to an element
of that page (featured cards, data cards, on-this-page lists, pagers); the Data page lists every
chart and every file read with its rows; Wind | Solar switches hold a wind and a solar chart,
and where content.md has a [TAKEAWAY SOLAR] block, a takeaway per case with the values of that
case (shown with its chart after a switch, checked in the browser too).
In headless Edge or Chrome (skipped without one; tests/site_probe.py) at 375 px no page is wider
than the window with any tab or switch, the menu folds behind its button and opens, and a data
card opens its chart in a dialog; at 1280 px the menu is shown.
"""

from __future__ import annotations

import base64
import calendar
import csv
import hashlib
import html
import io
import itertools
import re
import subprocess
import sys
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

import altair as alt
import pandas as pd
import pytest

from src.app import dashboard_data as dd
from src.app import dashboard_story as story
from src.site import build_site as bs
from src.site import placeholders as ph
from tests import site_probe
from tests.test_dashboard_data import imported_modules, is_forbidden

ROOT = Path(__file__).resolve().parents[1]
CONTENT_TEXT = bs.CONTENT.read_text(encoding="utf-8")
KEYS = bs.content_keys(CONTENT_TEXT)


@pytest.fixture(scope="module")
def page() -> str:
    return bs.build()


# ---------------------------------------------------------------- independent reading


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


# key -> the text expected from the raw cells, formatted here independently
EXPECTED = {
    "primary.reduction_2026": lambda r: pct(float(r["reduction"])),
    "primary.verdict_2026": reading,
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


# ---------------------------------------------------------------- placeholders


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


def test_git_commit_placeholder() -> None:
    assert ph.resolve("git.commit") == (dd.git_commit() or "unknown")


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
        ph.worked_diff({"cost_rule": 1.0, "cost_point": 2.0}, root)
    with pytest.raises(ValueError, match="content.md would be wrong"):
        ph.lgbm_vs_best_baseline({"lgbm": 900.0, **dict.fromkeys(ph.BASELINES, 800.0)}, root)


def test_a_selector_must_match_one_row() -> None:
    c = ph.cell(dd.COMPARISONS, {"case": "wind"}, "reduction_2026")
    with pytest.raises(ValueError, match="rows"):
        c.read()


# ---------------------------------------------------------------- content.md

METHOD_CONSTANTS = ("19", "5%", "95%", "80%", "10:00", "30 days", "two days", "D−2 12 UTC",
                    "0.5", "1 TL/MWh", "93472ba")
NOT_RESULTS = ("25058604", "CC BY 4.0")  # student number, licence version


def hand_written_numbers(text: str) -> list[str]:
    """Numbers left in a text after removing placeholders, inline code, link targets, section
    numbers, years, the method constants and the identifiers of NOT_RESULTS."""
    t = bs.PLACEHOLDER.sub(" ", text)
    t = re.sub(r"`[^`]*`", " ", t)
    t = re.sub(r"\]\([^)]*\)", "]", t)
    t = re.sub(r"^## \d+\. ", "## ", t, flags=re.MULTILINE)
    for s in sorted(METHOD_CONSTANTS + NOT_RESULTS, key=len, reverse=True):
        t = re.sub(r"(?<![\w.])" + re.escape(s) + r"(?![\w.]*\d)", " ", t)
    t = re.sub(r"(?<![\w.])20\d\d(?![\w.])", " ", t)
    return re.findall(r"\d[\d.,:]*%?", t)


def test_content_has_no_hand_written_result_number() -> None:
    assert hand_written_numbers(CONTENT_TEXT) == []


def test_hand_written_number_check_is_not_vacuous() -> None:
    assert hand_written_numbers("our rule cut the cost by 7.53% in 2026") == ["7.53%"]
    assert hand_written_numbers("it was 95.1% and 19 levels") == ["95.1%"]
    assert hand_written_numbers("a 0.53 correlation") == ["0.53"]


def test_every_chart_has_a_block_and_a_takeaway() -> None:
    descs = bs.chart_descriptions(CONTENT_TEXT)
    assert descs and set(descs) == set(bs.CHARTS)
    assert set(bs.SOLAR_CHARTS) <= set(bs.CHARTS)
    assert set(bs.CHARTS.values()) | set(bs.SOLAR_CHARTS.values()) == set(bs.BLOCKS)
    for desc, key in bs.SOLAR_CHARTS.items():  # the solar version of the same chart
        assert bs.CHARTS[desc].endswith("_wind") and key == bs.CHARTS[desc][:-5] + "_solar"
    blocks = [b.strip() for b in re.split(r"\n\s*\n", CONTENT_TEXT)]
    for i, b in enumerate(blocks):
        if b.startswith("[CHART: "):
            assert blocks[i + 1].startswith("[TAKEAWAY] "), b
        if b.startswith("[TAKEAWAY SOLAR] "):  # after the takeaway of a chart with a solar title
            assert blocks[i - 1].startswith("[TAKEAWAY] "), b
            assert blocks[i - 2].startswith("[CHART: ") and "\nSolar title: " in blocks[i - 2]


# ---------------------------------------------------------------- the HTML


def data_uris(text: str, attr: str) -> list[str]:
    return re.findall(attr + r'="(data:[^"]*)"', text)


def decode(uri: str) -> bytes:
    return base64.b64decode(uri.split(",", 1)[1])


def test_html_loads_nothing_from_outside(page: str) -> None:
    scripts = re.findall(r"<script([^>]*)>(.*?)</script>", page,
                         flags=re.DOTALL | re.IGNORECASE)
    assert len(scripts) == page.lower().count("<script") == 1
    attrs, code = scripts[0]
    assert attrs == ""  # inline, no src
    for bad in ("http", "//", "fetch", "XMLHttpRequest", "import", "eval", "Worker",
                "localStorage", "sessionStorage", "cookie", "src", "url("):
        assert bad not in code, bad
    assert "<link" not in page.lower()
    for bad in ("@import", "@font-face", "<iframe", "<object", "<embed"):
        assert bad not in page, bad
    assert not re.search(r"url\(\s*['\"]?(?!#)", page)  # only url(#id) of the schematic
    srcs = re.findall(r'\ssrc="([^"]*)"', page)
    assert srcs and all(s.startswith("data:image/svg+xml;base64,") for s in srcs)
    hrefs = re.findall(r'\shref="([^"]*)"', page)
    outside = {h for h in hrefs if not h.startswith(("#", "data:text/csv"))}
    assert outside == {"https://open-meteo.com/", "https://creativecommons.org/licenses/by/4.0/"}
    for uri in data_uris(page, "src"):
        svg = decode(uri).decode("utf-8")
        links = set(re.findall(r"https?://[^\"'\s)]+", svg))
        assert links <= {"http://www.w3.org/2000/svg", "http://www.w3.org/1999/xlink"}, links
        assert "@import" not in svg and "@font-face" not in svg and "<image" not in svg


def test_html_has_attribution_and_disclaimer(page: str) -> None:
    assert ('Weather data by <a href="https://open-meteo.com/">Open-Meteo.com</a>, licensed '
            'under <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>') in page
    assert "Retrospective analysis of historical data. Not a trading system or investment advice."\
        in page
    assert html.escape(dd.DISCLAIMER, quote=False) in page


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
        assert takeaway and re.search(rf'<div class="takeaway" id="{takeaway}"'
                                      rf'(?: data-case="{case}")?>', page), uid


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
    """No sentence is in two takeaway boxes of a page (Results: the solar decomposition
    sentence only under the switch of section 6, not again in 7), and in the whole site no box
    repeats another or holds the solar decomposition sentence but the one of section 6."""
    for route in ROUTES:  # defined below, read at run time
        seen: dict[str, int] = {}
        for i, text in enumerate(takeaways(page_section(page, route))):
            for s in sentences(text):
                assert seen.setdefault(s, i) == i, (route, s)
    texts = takeaways(page)
    assert len(texts) == len(set(texts))
    solar = ph.resolve("decomposition.solar_2026")
    assert sum(solar in t for t in texts) == 1
    assert re.search(r'<div class="takeaway" id="tk-totals_solar" data-case="solar">'
                     r'<span class="takeaway-label">Takeaway</span><p>In the 2026 '
                     r'pre-registered test \(LightGBM B, solar\)', page)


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
    box = re.search(r'<div class="takeaway" id="tk-reliability_solar_2">.*?<p>(.*?)</p></div>',
                    page, flags=re.DOTALL)
    assert box and "tk-reliability_solar_2" in page_section(page, "results")
    assert plain(box.group(1)) == expected
    # the same step and reading as in the decomposition sentence of section 6
    sentence, _ = decomposition_expected("solar")
    d = raw("decomposition.solar_2026")
    assert float(d["calibration"]) == change
    assert f"then changed it by {signed(-change)} ({reading(d, 'calibration_')})" in sentence


def test_cards_show_the_saved_values(page: str) -> None:
    cards = re.findall(r'<div class="card" data-case="(?:wind|solar)">(.*?)</div>', page,
                       flags=re.DOTALL)
    assert len(cards) == 3
    for key in ("primary.reduction_2026", "weather_wind.reduction_2026",
                "solar_cal.cost_increase_2026", "solar_cal.verdict_2026"):
        assert any(ph.resolve(key) in plain(c) for c in cards), key


def test_fixed_text_agrees_with_the_csvs() -> None:
    """The directions written in content.md (cards, takeaways and prose)."""
    wind = raw("primary.sentence_2026")
    assert float(wind["reduction"]) > 0  # card 1, section 5: lower cost, 'cut'
    assert float(raw("weather_wind.reduction_2026")["reduction"]) > 0  # card 2: lower cost
    solar_cal = raw("decomposition.solar_2026")
    assert float(solar_cal["calibration"]) < 0  # card 3, section 7: calibration raised the cost
    assert solar_cal["calibration_category"] == "contradicted"
    assert solar_cal["rule_category"] != "supported"  # 7: not clearly better
    hour = raw("we.diff_vs_point")
    assert float(hour["cost_rule"]) > float(hour["cost_point"])  # section 2: 'cost ... more'
    assert best_baseline_reduction(raw("pinball.lgbm_b_vs_best_baseline_2026")) > 0  # 'lower'
    assert best_baseline_reduction(raw("pinball.lgbm_b_vs_best_baseline_solar_2026")) > 0
    for case in ("wind", "solar"):  # section 4: the raw ranges were too narrow
        assert float(raw(f"cov.{case}_uncal_2026")["value"]) < 0.8
    zero = [int(raw(f"posthoc.zero_hours_{y}")["value"]) for y in (2025, 2026)]
    assert zero[1] > zero[0]  # section 7: many more near-zero price hours
    for y in (2025, 2026):  # section 8: the correlation was low
        assert abs(float(raw(f"posthoc.corr_{y}")["value"])) < 0.2


# ---------------------------------------------------------------- titles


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
    captions = [plain(c) for c in re.findall(r"<figcaption>(.*?)</figcaption>", page)]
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


def test_title_of_the_worked_hour_is_read_from_the_csv(page: str) -> None:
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


# ---------------------------------------------------------------- τ̂ and widths


def chart_svgs(page: str) -> list[str]:
    return [decode(u).decode("utf-8") for u in data_uris(page, "src")]


def test_no_bare_combining_hat_in_the_page_or_the_charts(page: str) -> None:
    assert bs.HAT == "τ\u0302"
    assert bs.HAT not in page
    svgs = chart_svgs(page)
    assert svgs and all(bs.HAT not in svg for svg in svgs)
    assert page.count(bs.HAT_MATHML) >= 10
    # spaces and punctuation around τ̂ are kept
    assert f"the rule estimates {bs.HAT_MATHML} from the average" in page
    assert f"{bs.HAT_MATHML} = {ph.resolve('we.tau_hat')}, so the rule" in page
    assert f"from the median to {bs.HAT_MATHML}, and calibrating" in page
    hat = f'τ<tspan dx="{bs.SVG_HAT_BACK}em">ˆ</tspan><tspan dx="{bs.SVG_HAT_FORWARD}em"> bid'
    assert sum(svg.count(hat) for svg in svgs) >= 4  # legend, five results, total cost


def test_hat_replacements() -> None:
    assert (bs.html_hats('<p>at τ̂ from, τ̂, and <img alt="the τ̂ bid"> τ̂</p>')
            == f'<p>at {bs.HAT_MATHML} from, {bs.HAT_MATHML}, and <img alt="the τ-hat bid"> '
               f"{bs.HAT_MATHML}</p>")
    with pytest.raises(ValueError, match="title"):
        bs.html_hats("<title>τ̂</title>")
    back, fwd = bs.SVG_HAT_BACK, bs.SVG_HAT_FORWARD
    assert (bs.svg_hats('<text x="1">a τ̂ b</text><path aria-label="τ̂ x"/><text>τ̂</text>')
            == f'<text x="1">a τ<tspan dx="{back}em">ˆ</tspan><tspan dx="{fwd}em"> b</tspan>'
               '</text><path aria-label="τ-hat x"/>'
               f'<text>τ<tspan dx="{back}em">ˆ</tspan></text>')


def test_hat_shifts_keep_the_advance_of_tau() -> None:
    """Back by (advance of τ + centre of ˆ − centre of τ), forward by (back − advance of ˆ);
    Arial metrics in em (see build_site)."""
    tau_adv, tau_centre, hat_adv, hat_centre = 0.395, 0.1973, 0.333, 0.1668
    back = tau_adv + hat_centre - tau_centre
    assert bs.SVG_HAT_BACK == pytest.approx(-back, abs=0.001)
    assert bs.SVG_HAT_FORWARD == pytest.approx(back - hat_adv, abs=0.001)
    assert bs.SVG_HAT_BACK + bs.SVG_HAT_FORWARD + hat_adv == pytest.approx(0, abs=0.001)


def test_no_chart_is_wider_than_the_text_and_five_results_fill_it(page: str) -> None:
    widths = {key: int(re.search(r'<img src="data:[^"]*" width="(\d+)"', body).group(1))
              for _, key, _, _, body in figures(page)}
    assert set(widths) == set(bs.BLOCKS)
    assert all(w <= bs.TEXT_WIDTH for w in widths.values()), widths
    assert bs.TEXT_WIDTH - 40 <= widths["comparisons"] <= bs.TEXT_WIDTH


# Arial advance widths (em) of the characters of axis labels (Arial is the sans-serif of the
# charts on Windows).
ARIAL = {**dict.fromkeys("0123456789", 0.556), ",": 0.278, ".": 0.278, "%": 0.889,
         "−": 0.584, "-": 0.333, " ": 0.278}
MIN_GAP_PX = 4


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
            w = px * sum(ARIAL.get(c, 0.6) for c in html.unescape(text))
            shift = {"start": 0, "middle": w / 2, "end": w}[anchor.group(1) if anchor
                                                              else "start"]
            labels.append((x - shift, x - shift + w, y, text))
        if len(labels) < 2 or len({round(y, 1) for _, _, y, _ in labels}) != 1:
            continue  # a vertical axis
        labels.sort()
        gaps += [(a[3], b[3], b[0] - a[1]) for a, b in itertools.pairwise(labels)]
    return gaps


def test_no_x_axis_labels_touch(page: str) -> None:
    svgs = {key: decode(re.search(r'<img src="(data:[^"]*)"', body).group(1)).decode("utf-8")
            for _, key, _, _, body in figures(page)}
    for key, svg in svgs.items():
        gaps = x_label_gaps(svg)
        assert gaps, key
        assert all(g >= MIN_GAP_PX for _, _, g in gaps), (key, gaps)


def test_x_label_check_finds_the_old_totals_axis() -> None:
    """src/app/dashboard_charts.totals_chart (site and dashboard) sets five x ticks; with the
    default count the last two labels of the wind totals nearly touch."""
    block = bs.totals_block(ROOT, "wind")
    assert block.chart.to_dict()["encoding"]["x"]["axis"]["tickCount"] == 5
    old = block.chart.encode(x=alt.X("total_cost_million_tl:Q", axis=alt.Axis(format=",.0f"),
                                     title="Total imbalance cost (million TL)"))
    assert min(g for _, _, g in x_label_gaps(bs.chart_svg(old, block.width))) < MIN_GAP_PX
    assert min(g for _, _, g in x_label_gaps(bs.chart_svg(block.chart, block.width))) \
        >= MIN_GAP_PX


def test_note_of_the_five_results_names_no_color_for_the_zero_line(page: str) -> None:
    """The zero line is thin and runs under the intervals; the note does not call it red."""
    note = bs.comparisons_block(ROOT).note
    assert "line at zero" in note and not re.search(r"\bred\b", note)
    assert "red zero line" not in page


# ---------------------------------------------------------------- read-only


def test_site_imports_no_model_code() -> None:
    modules = sorted((ROOT / "src" / "site").glob("*.py"))
    bad = {p.name: sorted(n for n in imported_modules(p) if is_forbidden(n)) for p in modules}
    assert not any(bad.values()), bad
    code = "import sys, src.site.build_site\nprint('\\n'.join(sorted(sys.modules)))\n"
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                         text=True, check=True).stdout.split()
    assert "src.site.placeholders" in out
    assert [m for m in out if is_forbidden(m)] == []


# ---------------------------------------------------------------- pages (D-57)

ROUTES = ["home", "problem", "forecasts", "results", "data", "about"]
LABELS = ["Home", "The problem", "Forecasts", "Results", "Data", "About"]


class Index(HTMLParser):
    """Ids and links of the page by route: the route of an element is the data-route of the
    <section class="page"> around it (None outside the pages)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str | None] = []  # one entry per open <section>
        self.ids: dict[str, str | None] = {}
        self.links: list[tuple[str, dict[str, str], str | None]] = []  # href, attrs, route
        self.pages: list[str] = []

    @property
    def route(self) -> str | None:
        return next((r for r in reversed(self.stack) if r), None)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag == "section":
            page = a.get("data-route") if "page" in a.get("class", "").split() else None
            if page:
                self.pages.append(page)
            self.stack.append(page)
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


def page_section(page: str, route: str) -> str:
    start = re.search(rf'<section class="page[^"]*" id="page-{route}" data-route="{route}">',
                      page).start()
    nxt = page.find('<section class="page', start + 1)
    return page[start:nxt if nxt > 0 else page.index("</main>")]


def test_menu_links_go_to_existing_routes(page: str, index: Index) -> None:
    menu = re.search(r'<ul class="menu">(.*?)</ul>', page).group(1)
    links = re.findall(r'<a href="#/(\w+)" data-route="(\w+)">([^<]+)</a>', menu)
    assert [r for r, _, _ in links] == ROUTES == index.pages
    assert all(r == d for r, d, _ in links)
    assert [html.unescape(t) for _, _, t in links] == LABELS


def test_every_route_has_content(page: str) -> None:
    for route in ROUTES:
        body = page_section(page, route)
        assert re.search(r"<h1>[^<]+", body), route
        assert len(plain(body)) > 500, route
        assert "<h2>" in body, route
        if route != "home":
            assert '<nav class="crumbs"' in body and 'href="#/home"' in body, route
            assert '<p class="page-intro">' in body, route
            assert '<aside class="otp"' in body and '<nav class="pager"' in body, route


def test_every_site_link_goes_to_a_route_and_an_element_of_it(index: Index) -> None:
    site_links = [(h, r) for h, _, r in index.links if h.startswith("#")]
    assert len(site_links) > 40
    for href, _ in site_links:
        assert href.startswith("#/"), href
        route, _, anchor = href[2:].partition("/")
        assert route in ROUTES, href
        if anchor:
            assert index.ids.get(anchor) == route, href


def test_pager_and_on_this_page_lists(page: str) -> None:
    for i, route in enumerate(ROUTES[1:], start=1):
        body = page_section(page, route)
        pager = re.search(r'<nav class="pager"[^>]*>(.*?)</nav>', body).group(1)
        want = [f"#/{ROUTES[i - 1]}"] + ([f"#/{ROUTES[i + 1]}"] if i + 1 < len(ROUTES) else [])
        assert re.findall(r'href="([^"]+)"', pager) == want, route
        toc = re.search(r'<aside class="otp".*?</aside>', body).group(0)
        sections = re.findall(r'<section id="([\w-]+)"><h2>', body)
        assert re.findall(rf'href="#/{route}/([\w-]+)"', toc) == sections and sections, route


FEATURED = {"Five key results with 95% intervals": "results",
            "The rule in one hour": "problem",
            "Are the wind forecast probabilities right?": "forecasts",
            "What did not work: solar": "results"}


def test_featured_cards_have_target_blocks(page: str, index: Index) -> None:
    cards = re.findall(r'<a class="feature" href="#/(\w+)/([\w-]+)"><span class="thumb">'
                       r'<img src="([^"]+)"[^>]*></span>.*?<span class="feature-title">(.*?)'
                       r'</span><span class="feature-text">(.*?)</span>', page)
    assert {plain(t): r for r, _, _, t, _ in cards} == FEATURED
    figs = {uid: body for uid, _, _, _, body in figures(page)}
    for route, anchor, img, title, text in cards:
        assert index.ids.get(anchor) == route, anchor
        assert plain(text).strip(), title
        if anchor.startswith("fig-"):  # the preview is the chart itself
            assert f'<img src="{img}"' in figs[anchor[4:]], title
        else:  # a section: the preview is its first chart
            section = re.search(rf'<section id="{anchor}">(.*?)</section>', page,
                                flags=re.DOTALL).group(1)
            assert img == re.search(r'<img src="([^"]+)"', section).group(1), title
    assert "featured-charts" in index.ids and index.ids["featured-charts"] == "home"


def test_data_page_lists_every_chart(page: str, index: Index) -> None:
    body = page_section(page, "data")
    cards = re.findall(r'<a class="data-card" href="#/(\w+)/fig-(\w+)" data-open="(\w+)">', body)
    keys = {uid: key for uid, key, _, _, _ in figures(page)}
    assert sorted(keys[u] for _, u, _ in cards) == sorted(bs.BLOCKS)
    for route, uid, opened in cards:
        assert uid == opened and index.ids[f"fig-{uid}"] == route


def test_data_files_list_the_files_read_and_their_rows(page: str) -> None:
    body = page_section(page, "data")
    rows = re.findall(r'<tr><td><code>(.*?)</code></td><td>.*?</td><td class="num">([\d,]+)'
                      r"</td></tr>", body)
    listed = {re.sub(r"<wbr>", "", f): int(n.replace(",", "")) for f, n in rows}
    used = {p.as_posix() for k in bs.BLOCKS for p in bs.BLOCKS[k](ROOT).files}
    used |= {c.file.as_posix() for p in ph.PLACEHOLDERS.values() for c in p.cells.values()}
    assert set(listed) == used
    for name, n in listed.items():
        with open(ROOT / name, encoding="utf-8", newline="") as fh:
            assert n == sum(1 for _ in csv.DictReader(fh)) > 0, name
    assert set(bs.FILE_NOTES) == {Path(f) for f in used}


def test_wind_solar_switches(page: str, index: Index) -> None:
    groups = re.findall(r'<div class="switch-group" id="grp-(\w+)" data-show="wind">'
                        r'<div class="case-switch"[^>]*>(.*?)</div>', page)
    assert len(groups) == len(bs.SOLAR_CHARTS) == 3
    assert [index.ids[f"grp-{g}"] for g, _ in groups] == ["forecasts", "forecasts", "results"]
    for uid, buttons in groups:
        assert re.findall(r'data-case="(\w+)" aria-pressed="(\w+)">(\w+)<', buttons) == [
            ("wind", "true", "Wind"), ("solar", "false", "Solar")]
        start = page.index(f'id="grp-{uid}"')
        inside = figures(page[start:])[:2]
        assert [c for _, _, c, _, _ in inside] == ["wind", "solar"], uid
        assert inside[0][1] == uid and inside[1][1] == uid[:-5] + "_solar"
        if SWITCH_TAKEAWAYS[uid][1] is None:  # one takeaway for both, after the switch
            assert inside[0][3] == inside[1][3] == f"tk-{uid}"
        else:  # a takeaway per case, inside the switch
            assert (inside[0][3], inside[1][3]) == (f"tk-{inside[0][0]}", f"tk-{inside[1][0]}")
            for _, _, case, tid, _ in inside:
                assert f'<div class="takeaway" id="{tid}" data-case="{case}">' in page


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


def test_footer_has_three_columns(page: str) -> None:
    footer = re.search(r'<footer class="site-footer">(.*?)</footer>', page,
                       flags=re.DOTALL).group(1)
    assert re.findall(r"<h2>(\w+)</h2>", footer) == ["Project", "Data", "Note"]
    for text in ("Furkan Kumru", "Melih Çınar", "EPİAŞ", "Open-Meteo.com", "CC BY 4.0",
                 html.escape(dd.DISCLAIMER, quote=False),
                 f"Code version {dd.git_commit() or 'unknown'}"):
        assert text in footer, text


def test_ids_are_unique(page: str) -> None:
    bs.check_ids(page)
    with pytest.raises(ValueError, match="twice"):
        bs.check_ids('<p id="a"></p><p id="a"></p>')


# ---------------------------------------------------------------- headless browser

BROWSER = site_probe.browser()
needs_browser = pytest.mark.skipif(BROWSER is None, reason="no Edge or Chrome")


@pytest.fixture(scope="module")
def narrow(page: str) -> dict:
    return site_probe.probe(page, 375, BROWSER)


@pytest.fixture(scope="module")
def desktop(page: str) -> dict:
    return site_probe.probe(page, 1280, BROWSER)


def check_routes(result: dict, width: int) -> None:
    assert result["width"] == width
    assert result["menu_routes"] == ROUTES
    for route, label in zip(ROUTES, LABELS, strict=True):
        res = result["routes"][route]
        assert res["shown"] == [route], route  # one page at a time
        assert res["text"] > 500 and res["current"] == label, route
        for state, o in res["overflow"].items():
            assert o["scroll"] <= o["client"] == width and o["wide"] == [], (route, state, o)
    switches = {r: result["routes"][r]["switches"] for r in ROUTES}
    assert switches == {"home": 0, "problem": 0, "forecasts": 2, "results": 1, "data": 0,
                        "about": 0}
    assert all(result["routes"][r]["solar_shown"] == n for r, n in switches.items())


def shown_takeaway(line: str) -> str:
    """The text a browser shows for a takeaway line (τ̂ is MathML: τ then ˆ)."""
    return re.sub(r"\s+", " ", expected_text(line).replace(bs.HAT, "τˆ")).strip()


def check_switch_takeaways(result: dict) -> None:
    """After a click on Solar (Wind) the one takeaway shown is the one of that case."""
    shown = {g["id"]: g for r in ("forecasts", "results")
             for g in result["routes"][r]["switch_takeaways"]}
    assert set(shown) == {f"grp-{k}" for k in SWITCH_TAKEAWAYS}
    for key, (wind_line, solar_line) in SWITCH_TAKEAWAYS.items():
        g = shown[f"grp-{key}"]
        assert g["wind"] == [shown_takeaway(wind_line)], key
        assert g["solar"] == [shown_takeaway(solar_line or wind_line)], key
        if solar_line is not None:
            assert g["wind"] != g["solar"], key


@needs_browser
def test_switch_shows_the_takeaway_of_its_case(narrow: dict, desktop: dict) -> None:
    check_switch_takeaways(narrow)
    check_switch_takeaways(desktop)


@needs_browser
def test_narrow_screen_no_overflow_and_the_menu_folds(narrow: dict) -> None:
    check_routes(narrow, 375)
    menu = narrow["menu"]
    assert not menu["nav_shown"] and menu["button_shown"] and menu["links_shown"] == 0
    opened = menu["after_click"]
    assert opened["nav_shown"] and opened["links_shown"] == len(ROUTES)
    assert opened["expanded"] == "true" and opened["overflow"]["wide"] == []
    assert not menu["after_second_click"]["nav_shown"]
    dialog = narrow["dialog"]
    assert dialog["open"] and dialog["figure"] and dialog["takeaway"] and dialog["closed"]
    assert 0 <= dialog["left"] < dialog["right"] <= 375
    assert dialog["hash"] == "#/data"  # the card opens the dialog, not the other page


@needs_browser
def test_desktop_shows_the_menu(desktop: dict) -> None:
    check_routes(desktop, 1280)
    assert desktop["menu"] == {"nav_shown": True, "button_shown": False,
                               "links_shown": len(ROUTES)}
    assert desktop["dialog"]["open"] and desktop["dialog"]["right"] <= 1280


@needs_browser
def test_probe_sees_overflow(page: str) -> None:
    """The overflow check is not vacuous: a 600 px box on the About page is found."""
    wide = page.replace("<h2>People</h2>", '<h2>People</h2><div style="width:600px">x</div>', 1)
    res = site_probe.probe(wide, 375, BROWSER)["routes"]["about"]["overflow"]["chart"]
    assert res["scroll"] > res["client"] and res["wide"]
