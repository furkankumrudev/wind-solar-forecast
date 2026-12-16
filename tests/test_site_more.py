"""More results of the Data view (src/site/more_results.py, D-58 update): every table is the
source CSV (cell by cell, by period where the file has a column per year), every chart draws
the rows of its table, and the page holds exactly those tables, CSVs and charts. The size
limit, the two builds with the same bytes, outside requests and overflow at 1280 to 390 px are
checked for the whole page in tests/test_site.py and tests/test_site_hero.py."""

from __future__ import annotations

import base64
import html
import math
import re

import pandas as pd
import pytest

import tests.test_site as ts
from src.app import dashboard_data as dd
from src.site import build_site as bs
from src.site import more_results as mr
from tests import site_probe

ROOT = dd.ROOT
YEARS = tuple(dd.PERIODS.items())


@pytest.fixture(scope="module")
def page() -> str:
    return site_probe.built_page()


@pytest.fixture(scope="module")
def entries() -> list[mr.Entry]:
    return mr.entries(ROOT)


def items(found: list[mr.Entry]) -> list[mr.Item]:
    return [i for e in found for i in e.items]


def same(a: object, b: object) -> bool:
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    return a == b


def chart_rows(chart: object) -> pd.DataFrame:
    """The largest dataset of a chart: the rows it draws (the others are reference lines)."""
    sets = chart.to_dict()["datasets"]
    return pd.DataFrame(max(sets.values(), key=len))


def check_by_period(file: pd.DataFrame, table: pd.DataFrame, ids: list[str],
                    renames: dict[str, str] | None = None) -> None:
    """Every row of a file with columns <name>_2025 and <name>_2026 is two rows of the table,
    one per period, with the same values."""
    renames = renames or {}
    assert len(table) == 2 * len(file)
    for _, r in file.iterrows():
        for year, period in YEARS:
            mask = table["period"] == period
            for c in ids:
                mask &= table[c] == r[c]
            row = table[mask]
            assert len(row) == 1, (dict(r[ids]), period)
            for col in [c for c in file.columns if c.endswith(f"_{year}")]:
                name = renames.get(col[:-5], col[:-5])
                assert same(row.iloc[0][name], r[col]), (dict(r[ids]), col)


# ---------------------------------------------------------------- the list


def test_entries_titles_and_order(entries: list[mr.Entry]) -> None:
    head = [(e.key, e.title) for e in entries[:7]]
    assert head == [("comparisons_all", "All pre-registered comparisons"),
                    ("sensitivity", "Sensitivity analyses"),
                    ("tau_by_hour", f"{bs.HAT} and τ* by delivery hour"),
                    ("coverage", "Monthly coverage"),
                    ("reliability_all", "Reliability of all models"),
                    ("forecast_quality", "Forecast quality, all methods"),
                    ("frozen_windows", "Frozen calibration windows")]
    posthoc = entries[7:]
    csvs, _ = dd.posthoc_files(ROOT)
    assert sorted(e.title for e in posthoc) == sorted(p.name for p in csvs)
    assert all(i.label == mr.POSTHOC == "post-hoc, not pre-registered"
               for e in posthoc for i in e.items)
    assert all(i.label == "" for e in entries[:7] for i in e.items)
    cases = {e.key: [i.case for i in e.items] for e in entries}
    assert {k: v for k, v in cases.items() if len(v) > 1} == {
        "coverage": ["wind", "solar"], "reliability_all": ["wind", "solar"]}


# ---------------------------------------------------------------- tables = files


def test_all_comparisons_are_the_file() -> None:
    comp = dd.read_report(dd.COMPARISONS, ROOT)
    item = mr.comparisons(ROOT)
    check_by_period(comp, item.table, ["role", "family", "case", "track", "comparison"])
    assert item.table.groupby("period")["name"].nunique().tolist() == [len(comp)] * 2
    drawn = chart_rows(item.panels[0].chart)
    cols = ["period", "reduction", "reduction_ci_low_1d", "reduction_ci_high_1d",
            "reduction_ci_low_7d", "reduction_ci_high_7d"]
    got = drawn.rename(columns={"row": "name"})[["name", *cols]]
    assert got.reset_index(drop=True).equals(item.table[["name", *cols]])
    # rows by role as the test plan orders them, primary first
    roles = list(dict.fromkeys(item.table["role"]))
    assert roles == [r for r in mr.ROLE_ORDER if r in roles]


def test_sensitivity_is_the_file() -> None:
    sens = dd.read_report(dd.SENSITIVITY, ROOT)
    item = mr.sensitivity(ROOT)
    check_by_period(sens, item.table, ["analysis", "setting", "family", "case", "track"],
                    {"main": "main_setting", "reduction_ci_low": "reduction_ci_low_1d",
                     "reduction_ci_high": "reduction_ci_high_1d"})
    assert [p.title for p in item.panels] == list(mr.ANALYSES.values())
    for (analysis, _), panel in zip(mr.ANALYSES.items(), item.panels, strict=True):
        want = item.table[(item.table["analysis"] == analysis)
                          & (item.table["family"] == "lightgbm")]
        drawn = chart_rows(panel.chart)
        assert list(drawn["row"]) == list(want["name"])
        assert list(drawn["reduction"]) == list(want["reduction"])
        main = want.loc[want["main_setting"], "name"]
        assert len(main) and all(n.endswith(" (main)") for n in main)


def test_tau_by_hour_is_the_two_files() -> None:
    item = mr.tau_by_hour(ROOT)
    t = item.table
    n = 0
    for year, path in dd.TAU_BY_HOUR.items():
        f = dd.read_report(path, ROOT)
        n += 2 * len(f)
        for _, r in f.iterrows():
            for col, name in (("tau_hat", "estimated τ̂ (mean)"),
                              ("tau_oracle", "realized τ* (mean)")):
                v = t[(t["period"] == dd.PERIODS[year]) & (t["case"] == r["case"])
                      & (t["hour"] == r["hour"]) & (t["tau"] == name)]["value"]
                assert v.tolist() == [r[col]], (year, dict(r))
    assert len(t) == n
    assert [p.title for p in item.panels] == ["Wind", "Solar"]
    for case, panel in zip(mr.CASES, item.panels, strict=True):
        drawn = chart_rows(panel.chart)
        want = t[t["case"] == case]
        assert sorted(drawn["value"]) == sorted(want["value"])


@pytest.mark.parametrize("case", mr.CASES)
def test_monthly_coverage_is_the_file(case: str) -> None:
    cov = dd.read_report(dd.MONTHLY_COVERAGE, ROOT)
    item = mr.coverage(ROOT, case)
    t = item.table
    sel = cov[(cov["case"] == case) & cov["method"].isin(["lightgbm_B_uncal", "lightgbm_B_cal"])]
    assert len(t) == len(sel) > 0
    for _, r in sel.iterrows():
        variant = dd.VARIANTS[r["method"].rsplit("_", 1)[1]]
        month = f"{r['period'][:4]}-{int(r['month']):02d}"
        row = t[(t["variant"] == variant) & (t["month"] == month)
                & (t["period"] == dd.PERIOD_TEXT[r["period"]])]
        assert len(row) == 1, (variant, month)
        for col in ("hours", "coverage_80", "coverage_90", "pinball_mwh"):
            assert row.iloc[0][col] == r[col], (variant, month, col)
    for level, panel in zip((80, 90), item.panels, strict=True):
        assert panel.title == f"{level}% central range" and panel.small
        drawn = chart_rows(panel.chart)
        assert sorted(drawn[f"coverage_{level}"]) == sorted(t[f"coverage_{level}"])


@pytest.mark.parametrize("case", mr.CASES)
def test_reliability_of_all_models_is_the_file(case: str) -> None:
    rel = dd.read_report(dd.RELIABILITY, ROOT)
    item = mr.reliability(ROOT, case)
    models = ["lightgbm_B", "lightgbm_A", "linear_B", "linear_A"]
    methods = [f"{m}_{v}" for m in models for v in ("uncal", "cal")]
    want = rel[(rel["case"] == case) & rel["method"].isin(methods)]
    want = pd.concat([want[want["method"] == m] for m in methods], ignore_index=True)
    assert item.table.reset_index(drop=True).equals(want)
    assert [p.title for p in item.panels] == ["LightGBM B", "LightGBM A", "Linear QR B",
                                              "Linear QR A"]
    lo, hi = item.panels[0].y_domain
    assert all(p.y_domain == (lo, hi) and p.small for p in item.panels)
    devs = want[["deviation_2025", "deviation_2026"]].to_numpy()
    assert lo <= devs.min() and devs.max() <= hi and lo <= 0 <= hi
    for model, panel in zip(models, item.panels, strict=True):
        drawn = chart_rows(panel.chart)
        rows = want[want["method"].str.startswith(model + "_")]
        assert sorted(drawn["deviation"]) == sorted(
            [*rows["deviation_2025"], *rows["deviation_2026"]])


def test_forecast_quality_is_the_file() -> None:
    q = dd.read_report(dd.FORECAST_QUALITY, ROOT)
    item = mr.forecast_quality(ROOT)
    check_by_period(q, item.table, ["case", "method"])
    assert not item.panels


def test_frozen_windows_are_the_two_files() -> None:
    item = mr.frozen_windows(ROOT)
    files = pd.concat([dd.read_report(p, ROOT) for p in dd.FROZEN_WINDOWS.values()],
                      ignore_index=True)
    t = item.table
    assert t.drop(columns=["period", "window"]).equals(files)
    assert list(t["window"]) == [dd.window_text(k, d, h) for k, d, h in
                                 zip(files["kind"], files["window_days"], files["pool_hours"],
                                     strict=True)]
    assert not item.panels


def test_posthoc_tables_are_the_files_as_saved(entries: list[mr.Entry]) -> None:
    for e in entries[7:]:
        (item,) = e.items
        saved = pd.read_csv(ROOT / dd.POSTHOC_DIR / e.title, dtype=str, keep_default_na=False)
        assert item.table.equals(saved), e.title
        assert set(saved["label"]) == {mr.POSTHOC}
        assert all(item.formats[c](v) == v for c in item.formats for v in saved[c])


# ---------------------------------------------------------------- the page


def view(page: str) -> str:
    return ts.view_section(page, "data")


def block(page: str, key: str) -> str:
    m = re.search(rf'<figure class="block result" id="res-{key}" data-key="{key}" '
                  r'data-case="\w+" aria-labelledby="more-[\w]+-h">(.*?)</figure>', page,
                  flags=re.DOTALL)
    assert m, key
    return m.group(1)


def test_section_is_last_in_the_data_view_with_its_sentence(page: str) -> None:
    body = view(page)
    assert re.findall(r'<section id="([\w-]+)"><h2>', body) == ["charts", "data-files",
                                                                 "more-results"]
    sentence = ("The interactive dashboard adds any hour of 2025 and an exploratory fixed-τ "
                'what-if; see <a href="#/about">About</a>.')
    assert f'<section id="more-results"><h2>More results</h2><p>{sentence}</p>' in body


def test_every_item_shows_its_table_csv_and_charts(page: str,
                                                   entries: list[mr.Entry]) -> None:
    body = view(page)
    for e in entries:
        level = "h4" if e.items[0].label else "h3"
        title = bs.html_hats(html.escape(e.title, quote=False))
        assert f'<{level} id="more-{e.key}-h">{title}</{level}>' in body, e.key
        for item in e.items:
            part = block(body, item.key)
            caption = bs.status(html.escape(item.label)) if item.label else ""
            assert bs.html_hats(bs.table_html(item.table, item.formats, caption)) in part
            uri = re.search(r'href="(data:text/csv[^"]*)" download="([\w]+)\.csv"', part)
            assert uri.group(2) == item.key
            assert base64.b64decode(uri.group(1).split(",", 1)[1]) == bs.csv_bytes(item.table)
            tabs = re.findall(rf'id="tab-res-{item.key}-(\w+)"', part)
            assert tabs == (["chart", "table", "sources"] if item.panels
                            else ["table", "sources"])
            svgs = ts.chart_svgs(part)
            assert len(svgs) == sum(1 if p.small else 2 for p in item.panels), item.key
            for p in item.panels:
                if p.title:
                    assert f'<p class="pan-title">{bs.html_hats(p.title)}</p>' in part
            for svg in svgs:
                cls = re.search(r'class="marks (chart-\w+)"', svg).group(1)
                width = ts.svg_width(svg)
                limit = {"chart-wide": bs.FIG_WIDTH, "chart-narrow": bs.NARROW_WIDTH,
                         "chart-panel": bs.SMALL_WIDTH}[cls]
                assert width <= limit and 'role="img"' in svg, (item.key, cls, width)
                assert all(g >= ts.MIN_GAP_PX for _, _, g in ts.x_label_gaps(svg)), item.key
            if all(p.small for p in item.panels) and item.panels:  # one shared key
                assert part.count('<div class="key">') == 1


def test_posthoc_heading_and_every_table_carry_the_label(page: str,
                                                         entries: list[mr.Entry]) -> None:
    body = view(page)
    label = "<i>post-hoc</i>, not pre-registered"
    assert (f'<h3 class="more-group" id="more-posthoc">Post-hoc diagnostics ({label})</h3>'
            in body)
    head = body.index('id="more-posthoc"')
    for e in entries:
        part = block(body, e.items[0].key)
        if e.items[0].label:
            assert body.index(f'id="res-{e.items[0].key}"') > head
            assert f"<caption>{label}</caption>" in part
        else:
            assert body.index(f'id="res-{e.items[0].key}"') < head
            assert "<caption>" not in part


def test_switches_show_wind_first(page: str) -> None:
    body = view(page)
    for key in ("coverage", "reliability_all"):
        m = re.search(rf'<div class="more-entry" id="more-{key}" data-show="wind">(.*?)'
                      r'<figure', body, flags=re.DOTALL)
        assert m, key
        assert re.findall(r'data-case="(\w+)" aria-pressed="(\w+)"', m.group(1)) == [
            ("wind", "true"), ("solar", "false")]
    assert body.count('data-show="wind"') == 2


ALLOWED = ("(1 − ", "1-day", "7-day", "90%", "D−2", "h±1", "h − 1", "h + 1", "Progress Report 2",
           f"± {dd.SEASONAL_HALF_WIDTH_DAYS} days")


def test_texts_hold_no_result_number(entries: list[mr.Entry]) -> None:
    texts = [e.title for e in entries] + [e.text for e in entries]
    texts += [i.note for i in items(entries)] + [p.title for i in items(entries)
                                                 for p in i.panels]
    texts += list(mr.POSTHOC_NOTES.values())
    texts += [bs.FILE_NOTES[p] for p in mr.files(entries)]
    for text in texts:
        for a in ALLOWED:
            text = text.replace(a, " ")
        assert ts.hand_written_numbers(text) == [], text


def test_number_check_of_the_texts_is_not_vacuous() -> None:
    assert ts.hand_written_numbers("coverage was 78.6% in 2026") == ["78.6%"]
