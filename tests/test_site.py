"""Static project site (D-56): src/site/content.md, src/site/placeholders.py and
src/site/build_site.py.

Placeholders: every {group.name} of content.md has a source; every cell is read again here
with the csv module (independent of pandas and of src/site) and equals the value used, and the
text shown equals the cell formatted by the rules of Progress Report 2 (reductions 2 decimals,
coverage 1 decimal, TL with thousands separator, tau 3 decimals). content.md has no
hand-written result number. The HTML is self-contained (no outside script, stylesheet, font or
image), carries the Open-Meteo attribution and the disclaimer, is the same byte for byte when
built twice, and its takeaways agree with the CSVs (values and the directions stated in the
fixed text). Every chart has a short title from content.md, not the description in its marker.
τ̂ appears nowhere as τ + combining circumflex (U+0302): MathML in the text, a positioned
circumflex in the charts, 'τ-hat' in attributes. No chart is wider than the text. The site loads
no model code.
"""

from __future__ import annotations

import base64
import calendar
import csv
import hashlib
import html
import io
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from src.app import dashboard_data as dd
from src.app import dashboard_story as story
from src.site import build_site as bs
from src.site import placeholders as ph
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


def test_git_commit_placeholder() -> None:
    assert ph.resolve("git.commit") == (dd.git_commit() or "unknown")


def test_best_baseline_uses_every_baseline_of_the_file() -> None:
    with open(ROOT / dd.FORECAST_QUALITY, encoding="utf-8", newline="") as fh:
        methods = {r["method"] for r in csv.DictReader(fh) if r["case"] == "wind"}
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
    blocks = [b.strip() for b in re.split(r"\n\s*\n", CONTENT_TEXT)]
    for i, b in enumerate(blocks):
        if b.startswith("[CHART: "):
            assert blocks[i + 1].startswith("[TAKEAWAY] "), b


# ---------------------------------------------------------------- the HTML


def data_uris(text: str, attr: str) -> list[str]:
    return re.findall(attr + r'="(data:[^"]*)"', text)


def decode(uri: str) -> bytes:
    return base64.b64decode(uri.split(",", 1)[1])


def test_html_loads_nothing_from_outside(page: str) -> None:
    assert "<script" not in page.lower()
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


def test_every_chart_block_has_tabs_and_an_embedded_csv(page: str) -> None:
    for build_block in bs.CHARTS.values():
        block = build_block(ROOT)
        k = block.key
        fig = re.search(rf'<figure class="block" id="fig-{k}">(.*?)</figure>', page)
        assert fig, k
        body = fig.group(1)
        for tab in ("chart", "table", "sources"):
            assert f'id="tab-{k}-{tab}"' in body, (k, tab)
        assert ">Download CSV</a>" in body and f'download="{k}.csv"' in body
        csv_uri = re.search(r'href="(data:text/csv[^"]*)"', body).group(1)
        got = pd.read_csv(io.StringIO(decode(csv_uri).decode("utf-8-sig")))
        assert list(got.columns) == list(block.table.columns), k
        assert len(got) == len(block.table) > 0, k
        assert '<div class="takeaway">' in page[fig.end():fig.end() + 200], k


def plain(fragment: str) -> str:
    """Text of an HTML fragment, with the MathML τ̂ written back as τ̂."""
    return html.unescape(re.sub(r"<[^>]+>", "", fragment.replace(bs.HAT_MATHML, bs.HAT)))


def takeaways(page: str) -> list[str]:
    boxes = re.findall(r'<div class="takeaway">.*?<p>(.*?)</p></div>', page, flags=re.DOTALL)
    return [plain(b) for b in boxes]


def test_takeaways_are_the_content_with_the_saved_values(page: str) -> None:
    values = ph.resolve_all(KEYS)
    lines = re.findall(r"^\[TAKEAWAY\] (.+)$", CONTENT_TEXT, flags=re.MULTILINE)
    expected = [bs.PLACEHOLDER.sub(lambda m: values[m.group(1)], line) for line in lines]
    assert takeaways(page) == expected


def test_cards_show_the_saved_values(page: str) -> None:
    cards = re.findall(r'<div class="card">(.*?)</div>', page, flags=re.DOTALL)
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
    for case in ("wind", "solar"):  # section 4: the raw ranges were too narrow
        assert float(raw(f"cov.{case}_uncal_2026")["value"]) < 0.8
    zero = [int(raw(f"posthoc.zero_hours_{y}")["value"]) for y in (2025, 2026)]
    assert zero[1] > zero[0]  # section 7: many more near-zero price hours
    for y in (2025, 2026):  # section 8: the correlation was low
        assert abs(float(raw(f"posthoc.corr_{y}")["value"])) < 0.2


# ---------------------------------------------------------------- titles


def content_titles() -> list[str]:
    """The 'Title: ' line under each [CHART: ...] and [SCHEMATIC: ...] marker, resolved."""
    values = ph.resolve_all(KEYS)
    titles = []
    for b in re.split(r"\n\s*\n", CONTENT_TEXT.strip()):
        lines = b.strip().splitlines()
        if lines[0].startswith(("[CHART: ", "[SCHEMATIC: ")):
            assert len(lines) == 2 and lines[1].startswith("Title: "), lines[0]
            titles.append(bs.PLACEHOLDER.sub(lambda m: values[m.group(1)], lines[1][7:]))
    return titles


def test_every_chart_has_a_short_title_not_its_description(page: str) -> None:
    captions = [plain(c) for c in re.findall(r"<figcaption>(.*?)</figcaption>", page)]
    titles = content_titles()
    assert captions == titles and len(titles) == len(bs.CHARTS) + 1  # + the schematic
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
    widths = dict(re.findall(r'id="fig-(\w+)".*?<img src="data:[^"]*" width="(\d+)"', page))
    assert set(widths) == {bs.CHARTS[d](ROOT).key for d in bs.CHARTS}
    assert all(int(w) <= bs.TEXT_WIDTH for w in widths.values()), widths
    assert bs.TEXT_WIDTH - 40 <= int(widths["comparisons"]) <= bs.TEXT_WIDTH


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
