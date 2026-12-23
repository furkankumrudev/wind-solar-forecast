"""Read-only dashboard (app/ and src/app/; D-52 to D-55, D-60).

AppTest: the four pages (Summary and three views) open without an exception, carry the
disclaimer, the question as title, a one-sentence short answer, closed "Details" sections and the
footer. A section computes and sends its content only while it is open, and
every section opens for wind and solar. Cards and short answers equal the values of the saved
CSVs (read here directly). Tables round percentages and do not depend on the language of the
browser. One hour: the bid on the forecast curve is the quantile at tau-hat (independent linear
interpolation) and equals the exported bid; the default hour is the worked example. Charts: at
most one legend each, plain names and only the colors of the dark palette, which can be read on
the background of the page and told apart. Matches: the worked example equals the same
hour of the exported hourly files, and the tau-hat rule of the what-if equals the saved yearly
totals. Read-only guard: app/ and src/app/ load no LightGBM, no model code and no run_test, even
indirectly; running every page opens no file for writing in the repository and reads data only
under reports/ (and the git HEAD for the commit id).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tomllib
from collections.abc import Sequence
from datetime import date
from functools import cache
from itertools import combinations, pairwise
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.proto.WidgetStates_pb2 import WidgetStates
from streamlit.testing.v1 import AppTest

from src.app import dashboard_charts as charts
from src.app import dashboard_data as dd
from src.app import dashboard_story as story
from tests.test_dashboard_data import imported_modules, is_forbidden

ROOT = Path(__file__).resolve().parents[1]
UI_DIR = ROOT / "app"
ENTRY = UI_DIR / "Summary.py"
PAGES = {"one_hour": "pages/1_One_hour_step_by_step.py",
         "reliability": "pages/2_Reliability.py",
         "cost": "pages/3_Cost_saving.py"}
# the "Details" sections of each page, in their order (names of the functions of the page)
SECTIONS: dict[str | None, tuple[str, ...]] = {
    None: ("numbers", "how_to_read"),
    "one_hour": ("all_bids", "several_days", "worked_check", "hourly_sources"),
    "reliability": ("other_models", "monthly_coverage", "forecast_quality",
                    "calibration_windows"),
    "cost": ("all_models", "all_comparisons", "sensitivity", "tau_by_hour", "posthoc", "whatif")}
CASES = ("wind", "solar")
VIEWS = [(None, None)] + [(p, c) for p in PAGES for c in CASES]
ANSWER_PREFIX = "**Short answer.** "  # app/dashboard_common.py
BADGE_COLORS = {"supported": "green", "contradicted": "red", "no clear difference": "gray"}
TIMEOUT = 120


def open_app(page: str | None = None, case: str | None = None,
             sections: Sequence[str] = ()) -> AppTest:
    """The dashboard on a page, with a case chosen and `sections` of the details open."""
    at = AppTest.from_file(str(ENTRY), default_timeout=TIMEOUT).run()
    if page is not None:
        at.switch_page(PAGES[page]).run()
    if case is not None:
        at.segmented_control(key="case").set_value(case).run()
    if sections:
        for name in sections:
            at.session_state[f"open_{name}"] = True
        at.run()
    return at


@cache
def full_view(page: str | None, case: str | None) -> AppTest:
    """A page with all its details open (shared by the tests: do not change its widgets)."""
    return open_app(page, case, SECTIONS[page])


def captions(at: AppTest) -> list[str]:
    return [c.value for c in at.caption]


def answers(at: AppTest) -> list[str]:
    return [m.value.removeprefix(ANSWER_PREFIX) for m in at.markdown
            if m.value.startswith(ANSWER_PREFIX)]


def metrics(at: AppTest) -> dict[str, str]:
    return {m.label: m.value for m in at.metric}


def specs(at: AppTest) -> list[dict]:
    return [json.loads(e.proto.spec) for e in at.get("vega_lite_chart")]


def pct(x: float) -> str:  # cost reductions: 2 decimals, as in Progress Report 2
    return f"{x * 100:.2f}%".replace("-", "−")


def lower_or_higher(reduction: float) -> str:
    return f"{abs(reduction) * 100:.2f}% {'lower' if reduction > 0 else 'higher'}"


def interval(low: float, high: float) -> str:
    """Interval of a cost reduction in the words of the cards."""
    a, b = f"{abs(low) * 100:.2f}%", f"{abs(high) * 100:.2f}%"
    if low > 0:
        return f"{a} to {b} lower"
    return f"{b} to {a} higher" if high < 0 else f"{a} higher to {b} lower"


def category(comp: pd.DataFrame, case: str, name: str) -> str:
    rows = comp[(comp["family"] == "lightgbm") & (comp["case"] == case)
                & (comp["track"] == "B") & (comp["comparison"] == name)]
    if rows.empty:
        return "point estimate; not a pre-registered comparison"
    assert len(rows) == 1
    r = rows.iloc[0]
    return r["category_1d_2026"] + (", fragile" if r["fragile_2026"] else "")


def comparison(comp: pd.DataFrame, role: str, case: str, track: str, name: str) -> pd.Series:
    rows = comp[(comp["role"] == role) & (comp["family"] == "lightgbm")
                & (comp["case"] == case) & (comp["track"] == track)
                & (comp["comparison"] == name)]
    assert len(rows) == 1
    return rows.iloc[0]


def steps_2026(case: str) -> tuple[pd.DataFrame, float, pd.Series, pd.Series]:
    """comparisons.csv, the reduction of bidding at tau-hat, and the rows of the calibration and
    of our rule (LightGBM B)."""
    t = pd.read_csv(dd.ROOT / dd.DECISION_TOTALS)
    t = t[(t["family"] == "lightgbm") & (t["case"] == case) & (t["track"] == "B")]
    first = float(t.set_index("arm").loc["tau_uncal", "reduction_vs_median_uncal_2026"])
    comp = pd.read_csv(dd.ROOT / dd.COMPARISONS)
    cal_role, rule_role = {"wind": ("secondary_1_calibration", "primary"),
                           "solar": ("secondary_3_solar", "secondary_3_solar")}[case]
    return (comp, first, comparison(comp, cal_role, case, "B", "tau_cal_vs_tau_uncal"),
            comparison(comp, rule_role, case, "B", "tau_cal_vs_median_uncal"))


def expected_card(r: pd.Series, than: str) -> tuple[str, str, str]:
    """Value, caption and reading of the card of a comparison (2026)."""
    words = interval(r["reduction_ci_low_1d_2026"], r["reduction_ci_high_1d_2026"])
    name = r["category_1d_2026"]
    return (lower_or_higher(r["reduction_2026"]), f"{than}  \n95% interval: {words}",
            f":{BADGE_COLORS[name]}-badge[{name}]")


def shown_cards(at: AppTest) -> list[tuple[str, str, str]]:
    values = [m.value for m in at.metric if m.label == "Imbalance cost"]
    notes = [c for c in captions(at) if "  \n" in c]
    badges = [m.value for m in at.markdown if "-badge[" in m.value and "fragile" not in m.value]
    return list(zip(values, notes, badges, strict=True))


@pytest.mark.parametrize("page", [None, *PAGES])
def test_pages_open_with_question_answer_and_footer(page: str | None) -> None:
    at = open_app(page)
    assert not at.exception, [e.value for e in at.exception]
    assert at.info[0].value == dd.DISCLAIMER
    assert len(at.title) == 1 and at.title[0].value.endswith("?")
    found = answers(at)
    assert len(found) == 1 and found[0].endswith(".") and ". " not in found[0], found
    assert not at.sidebar.markdown and not at.sidebar.caption  # only the names of the pages
    commit = dd.git_commit()
    assert commit or not (ROOT / ".git").exists()  # an unpacked zip has no .git
    footer = at.main.caption[-1].value
    assert footer.startswith(dd.OPEN_METEO) and "EPIAS Transparency Platform" in footer
    assert footer.endswith(
        f"Code version (git commit): {f'`{commit}`' if commit else 'not available'}")


@pytest.mark.parametrize("page", [None, *PAGES])
def test_details_are_closed_and_computed_only_while_open(page: str | None) -> None:
    at = open_app(page)
    assert len(at.expander) == len(SECTIONS[page])
    assert all(e.label.startswith("Details: ") for e in at.expander)
    assert not any(e.proto.expanded or e.children for e in at.expander)
    assert len(specs(at)) == (2 if page == "one_hour" else 1) and not at.dataframe
    first = SECTIONS[page][0]
    at.session_state[f"open_{first}"] = True
    at.run()
    assert [bool(e.children) for e in at.expander] == [n == first for n in SECTIONS[page]]
    at.session_state[f"open_{first}"] = False
    at.run()
    assert not any(e.children for e in at.expander) and not at.dataframe


@pytest.mark.parametrize(("page", "case"), VIEWS)
def test_every_section_opens(page: str | None, case: str | None) -> None:
    at = full_view(page, case)
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error
    assert all(e.children for e in at.expander)
    labels = (dd.POSTHOC_LABEL, dd.WHATIF_LABEL)  # the only warnings are these two labels
    assert all(any(label in w.value for label in labels) for w in at.warning)


def go(at: AppTest, page: str | None, browser: bool) -> None:
    """Move to another page. A browser sends no widget values of the page it leaves, AppTest
    sends all of them, and Streamlit keeps a value differently in the two cases."""
    at.switch_page(PAGES[page] if page else ENTRY.name)
    at._run(WidgetStates()) if browser else at.run()
    assert not at.exception, (page, [e.value for e in at.exception])


@pytest.mark.parametrize("browser", [True, False])
@pytest.mark.parametrize("case", [None, "solar"])
def test_case_is_kept_between_pages(case: str | None, browser: bool) -> None:
    """Also when the reader never touched the choice: the second page then failed (D-60)."""
    at = open_app()
    go(at, "one_hour", browser)
    if case:
        at.segmented_control(key="case").set_value(case).run()
    for page in ("reliability", None, "cost", "one_hour", "cost", "reliability", None, "one_hour"):
        go(at, page, browser)
        if page is None:
            continue
        assert at.segmented_control(key="case").value == (case or "wind")
        if page != "one_hour":  # the answer of the hour names the bid, not the case
            assert f" {case or 'wind'} " in answers(at)[0]


@pytest.mark.parametrize("browser", [True, False])
def test_day_and_hour_are_kept_between_pages(browser: bool) -> None:
    at = open_app("one_hour", "solar")
    at.date_input(key="oh_day").set_value(date(2025, 3, 4)).run()
    at.select_slider(key="oh_hour").set_value("15:00").run()
    for page in ("reliability", None, "one_hour"):
        go(at, page, browser)
    assert at.segmented_control(key="case").value == "solar"
    assert at.date_input(key="oh_day").value == date(2025, 3, 4)
    assert at.select_slider(key="oh_hour").value == "15:00"


def test_chosen_hour_is_kept_while_the_day_has_it() -> None:
    at = open_app("one_hour")
    at.select_slider(key="oh_hour").set_value("13:00").run()
    at.segmented_control(key="case").set_value("solar").run()
    for day in (date(2025, 12, 20), date(2025, 6, 20)):  # 9 and 13 daytime hours
        at.date_input(key="oh_day").set_value(day).run()
        assert at.select_slider(key="oh_hour").value == "13:00"
    at.select_slider(key="oh_hour").set_value("18:00").run()
    at.date_input(key="oh_day").set_value(date(2025, 12, 20)).run()  # dark at 18:00
    options = at.select_slider(key="oh_hour").options
    assert "18:00" not in options
    assert at.select_slider(key="oh_hour").value == options[len(options) // 2]


def settings() -> dict:
    return tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))


def test_story_order_and_entry_file() -> None:
    assert ENTRY.name == "Summary.py"
    assert sorted(p.relative_to(UI_DIR).as_posix() for p in (UI_DIR / "pages").glob("*.py")) \
        == sorted(PAGES.values())
    assert sorted(p.name for p in UI_DIR.glob("*.py")) == ["Summary.py", "dashboard_common.py"]
    config = settings()
    assert config["client"]["toolbarMode"] == "viewer"
    assert config["server"]["showEmailPrompt"] is False  # the first start must not wait
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "streamlit run app/Summary.py" in readme
    at = open_app()
    nxt = at.page_link[-1].proto  # "Next" link (the page is stored by its url name)
    assert nxt.page == "One_hour_step_by_step"
    assert nxt.label == "Next: How does the bidding rule decide in one hour?"
    titles = [open_app(p).title[0].value for p in PAGES]
    assert titles == ["How does the bidding rule decide in one hour?",
                      "Can the forecast probabilities be trusted?",
                      "Where does the saving come from?"]
    assert at.title[0].value == "Did the τ̂ bid reduce imbalance cost?"


def test_summary_details_explain_labels_and_scope() -> None:
    at = full_view(None, None)
    body = "\n".join(m.value for m in at.markdown)
    assert dd.NO_HOURLY_2026 in body and "Research question" in body
    for term, meaning in story.KEY_TERMS:
        assert f"- **{term}**: {meaning}" in body
    assert "realized generation white" in body
    for label in (*dd.PERIODS.values(), dd.POSTHOC_LABEL, dd.WORKED_LABEL, dd.WHATIF_LABEL):
        assert label in body
    names = [t.value for t in at.dataframe if "Technical name" in t.value.columns]
    assert len(names) == 1 and names[0]["Technical name"].tolist() == list(dd.ARM_NAMES)


def test_all_dashboard_paths_are_under_reports() -> None:
    paths = [v for v in vars(dd).values() if isinstance(v, Path) and v != dd.ROOT]
    paths += [p for v in vars(dd).values() if isinstance(v, dict) for p in v.values()
              if isinstance(p, Path)]
    paths += [dd.hourly_path(k, c) for k in ("fan", "decision") for c in dd.CASES]
    assert len(paths) >= 15
    assert all(p.as_posix().startswith("reports/") for p in paths), paths


def test_plain_names() -> None:
    assert dd.ARM_NAMES == {
        "median_uncal": "Point-forecast bid (median)",
        "tau_cal": "Our rule: τ̂ bid (calibrated)",
        "tau_uncal": "τ̂ bid (uncalibrated)",
        "median_cal": "Median bid (calibrated)",
        "oracle_cal": "Perfect-foresight bound (not achievable)"}


def test_summary_cards_and_answer_match_comparisons_csv() -> None:
    comp = pd.read_csv(dd.ROOT / dd.COMPARISONS)
    rows = [comparison(comp, "primary", "wind", "B", "tau_cal_vs_median_uncal"),
            comparison(comp, "secondary_2_weather", "wind", "B vs A long", "B_vs_A"),
            comparison(comp, "secondary_3_solar", "solar", "B", "tau_cal_vs_tau_uncal")]
    than = ("than the point-forecast bid", "than our rule without weather forecasts",
            "than the τ̂ bid without calibration")
    at = open_app()
    assert shown_cards(at) == [expected_card(r, t) for r, t in zip(rows, than, strict=True)]
    # the values printed in Progress Report 2 (Table 6.2) for the three cards
    assert [m.value for m in at.metric] == ["7.53% lower", "37.66% lower", "10.99% higher"]
    fragile = [m.value for m in at.markdown if "-badge[" in m.value and "fragile" in m.value]
    assert len(fragile) == sum(bool(r["fragile_2026"]) for r in rows)
    solar = comparison(comp, "secondary_3_solar", "solar", "B", "tau_cal_vs_median_uncal")
    wind_red = rows[0]["reduction_2026"]
    expected = (
        f"In the 2026 pre-registered test, our rule {'cut' if wind_red > 0 else 'raised'} the "
        f"wind imbalance cost by {abs(wind_red) * 100:.2f}% against the point-forecast bid "
        f"({category(comp, 'wind', 'tau_cal_vs_median_uncal')}); the solar cost was "
        f"{lower_or_higher(solar['reduction_2026'])} "
        f"({category(comp, 'solar', 'tau_cal_vs_median_uncal')}).")
    assert answers(at) == [expected]


def test_card_marks_fragile_and_rising_cost() -> None:
    comp = pd.read_csv(dd.ROOT / dd.COMPARISONS)
    mask = (comp["role"] == "primary") & (comp["family"] == "lightgbm")
    comp.loc[mask, ["fragile_2026", "reduction_2026", "category_1d_2026",
                    "reduction_ci_low_1d_2026", "reduction_ci_high_1d_2026"]] = [
        True, -0.123, "contradicted", -0.2, -0.05]
    c = story.card(comp, "wind_rule")
    assert c.fragile and c.value == "12.30% higher" and c.color == "red"
    assert c.note == "95% interval: 5.00% to 20.00% higher"
    assert "raised the wind imbalance cost by 12.30%" in story.summary_answer(comp)
    assert "(contradicted, fragile)" in story.summary_answer(comp)


def test_words_for_reductions_and_intervals() -> None:
    assert story.lower_or_higher(0.0752834) == "7.53% lower"
    assert story.lower_or_higher(-0.10993) == "10.99% higher"
    assert story.lower_or_higher(-0.00004) == "less than 0.005% apart"
    assert story.interval_words(0.0189, 0.1302) == "1.89% to 13.02% lower"
    assert story.interval_words(-0.138, -0.0814) == "8.14% to 13.80% higher"
    assert story.interval_words(-0.0547, 0.0341) == "5.47% higher to 3.41% lower"


def column_formats(table) -> dict[str, dict]:
    """Number format settings per column of a table element."""
    return {name: config.get("type_config") or {}
            for name, config in json.loads(table.proto.columns).items()}


@pytest.mark.parametrize(("page", "case"), VIEWS)
def test_tables_do_not_use_the_percent_format_of_the_browser(page: str | None,
                                                            case: str | None) -> None:
    """Streamlit's own percent format follows the language of the browser ("%7,53" next to
    "8,616" hours) and cuts decimals when a step is set, so no table uses it."""
    tables = full_view(page, case).dataframe
    assert tables
    for table in tables:
        for name, config in column_formats(table).items():
            assert config.get("format") not in ("percent", "localized", "compact"), name
            assert config.get("step") is None, name


def test_summary_table_rounds_as_progress_report_2() -> None:
    table = full_view(None, None).dataframe[0]
    main = story.main_comparisons(pd.read_csv(dd.ROOT / dd.COMPARISONS))
    columns = [c for c in main.columns if c.startswith("reduction")]
    assert len(columns) == 5
    for name in columns:
        assert column_formats(table)[name]["format"] == "%.2f%%"
        assert [f"{v:.2f}%" for v in table.value[name]] == [
            pct(v).replace("−", "-") for v in main[name]]
    test = table.value[table.value["period"] == dd.PERIODS[2026]].set_index("row")["reduction"]
    # 7.528% must not appear as 7.52% (the value printed in Progress Report 2 is 7.53%)
    assert f"{test['Wind: our rule vs point-forecast bid']:.2f}%" == "7.53%"


def test_summary_chart_has_the_five_main_comparisons() -> None:
    comp = pd.read_csv(dd.ROOT / dd.COMPARISONS)
    main = story.main_comparisons(comp)
    assert list(dict.fromkeys(main["row"])) == [
        "Wind: our rule vs point-forecast bid", "Wind: calibration of the τ̂ bid",
        "Wind: weather forecasts (track B vs A)", "Solar: our rule vs point-forecast bid",
        "Solar: calibration of the τ̂ bid"]
    assert len(main) == 10 and set(main["period"]) == set(dd.PERIODS.values())
    r = comparison(comp, "secondary_1_calibration", "wind", "B", "tau_cal_vs_tau_uncal")
    got = main[(main["key"] == "wind_calibration") & (main["period"] == dd.PERIODS[2025])]
    assert got["reduction_ci_low_7d"].item() == r["reduction_ci_low_7d_2025"]


@pytest.mark.parametrize("case", CASES)
def test_reliability_answer_and_cards_match_forecast_quality_csv(case: str) -> None:
    q = pd.read_csv(dd.ROOT / dd.FORECAST_QUALITY)
    q = q[q["case"] == case].set_index("method")
    share = {(v, level): f"{q.loc[f'lightgbm_B_{v}', f'coverage_{level}_2026'] * 100:.1f}%"
             for v in ("uncal", "cal") for level in (80, 90)}
    at = open_app("reliability", case)
    expected = (
        f"In the 2026 pre-registered test, the 80% interval contained the {case} generation in "
        f"{share['uncal', 80]} of the hours before calibration and in {share['cal', 80]} after "
        "it (target: 80%).")
    assert answers(at) == [expected]
    assert metrics(at) == {f"{level}% interval contained the outcome in":
                           f"{share['cal', level]} of hours" for level in (80, 90)}
    for level in (80, 90):
        assert (f"after calibration; {share['uncal', level]} before it. Target: {level}%."
                in captions(at))
    assert any("Reading: above zero: quantile too high; below zero: too low." in c
               for c in captions(at))


@pytest.mark.parametrize("case", CASES)
def test_forecast_quality_table_has_plain_names_best_first(case: str) -> None:
    q = pd.read_csv(dd.ROOT / dd.FORECAST_QUALITY)
    methods = set(q.loc[q["case"] == case, "method"])
    table = open_app("reliability", case, ["forecast_quality"]).dataframe[0].value
    assert set(table["method"]) == methods and len(table) == 2 * len(methods)
    assert table["name"].nunique() == len(methods)
    assert not set(table["name"]) & methods  # no technical name in the first column
    for _, rows in table.groupby("period"):
        assert rows["pinball_mwh"].is_monotonic_increasing
    assert story.method_name("lightgbm_B_uncal") == "LightGBM with weather (track B), uncalibrated"
    assert story.method_name("climatology") == "Climatology"


@pytest.mark.parametrize("case", CASES)
def test_cost_answer_and_steps_match_saved_csvs(case: str) -> None:
    comp, first, cal, rule = steps_2026(case)
    at = open_app("cost", case)
    assert not at.exception
    point = "than the point-forecast bid"
    assert shown_cards(at) == [
        (lower_or_higher(first), f"{point}  \nPoint estimate, no interval",
         ":gray-badge[not pre-registered]"),
        expected_card(cal, "than step 1"), expected_card(rule, point)]
    effect = {"supported": "calibration lowered it", "contradicted": "calibration raised it",
              "no clear difference": "calibration made no clear difference"}
    red = rule["reduction_2026"]
    expected = (
        f"In the 2026 pre-registered test, bidding at τ̂ {'lowered' if first > 0 else 'raised'} "
        f"the {case} cost and {effect[cal['category_1d_2026']]}; our rule ended "
        f"{abs(red) * 100:.2f}% {'below' if red > 0 else 'above'} the point-forecast bid "
        f"({category(comp, case, 'tau_cal_vs_median_uncal')}).")
    assert answers(at) == [expected]
    # readings as in comparisons.csv for 2026
    assert [cal["category_1d_2026"], rule["category_1d_2026"]] == {
        "wind": ["no clear difference", "supported"],
        "solar": ["contradicted", "no clear difference"]}[case]


@pytest.mark.parametrize("case", CASES)
def test_cost_answer_of_the_site_gives_each_step_and_its_status(case: str) -> None:
    comp, first, cal, rule = steps_2026(case)

    def change(reduction: float) -> str:  # cost change = -reduction, signed
        return f"{-reduction * 100:+.2f}%".replace("-", "−")

    red = rule["reduction_2026"]
    expected = (
        f"In the 2026 pre-registered test (LightGBM B, {case}), bidding at τ̂ instead of the "
        f"median changed the cost by {change(first)} "
        f"({category(comp, case, 'tau_uncal_vs_median_uncal')}); calibrating the quantiles "
        f"then changed it by {change(cal['reduction_2026'])} "
        f"({category(comp, case, 'tau_cal_vs_tau_uncal')}); "
        f"our rule ended {abs(red) * 100:.2f}% {'below' if red > 0 else 'above'} the "
        f"point-forecast bid ({category(comp, case, 'tau_cal_vs_median_uncal')}).")
    assert story.cost_answer(pd.read_csv(dd.ROOT / dd.DECISION_TOTALS), comp, case) == expected


def test_all_models_table_is_in_the_order_of_the_chart() -> None:
    at = open_app("cost", sections=["all_models"])
    at.segmented_control(key="cs_family").set_value("linear").run()
    at.segmented_control(key="cs_track").set_value("A").run()
    assert not at.exception
    table = at.dataframe[0].value
    t = pd.read_csv(dd.ROOT / dd.DECISION_TOTALS)
    t = t[(t["family"] == "linear") & (t["case"] == "wind") & (t["track"] == "A")]
    t = t.set_index("arm")
    for year, period in dd.PERIODS.items():
        rows = table[table["period"] == period]
        assert rows["arm"].tolist() == [a for a in dd.ARM_ORDER if a in t.index]
        assert rows["total_cost_tl"].tolist() == t.loc[
            rows["arm"], f"total_cost_tl_{year}"].tolist()
        assert rows["reduction_vs_median_uncal"].tolist() == pytest.approx(
            (100 * t.loc[rows["arm"], f"reduction_vs_median_uncal_{year}"]).tolist())


def interp_bid(fan: pd.DataFrame, ts: pd.Timestamp, kind: str, tau: float) -> float:
    """Independent reference: linear interpolation over the 19 saved levels, tau clipped to
    the end levels, bid set to zero below zero."""
    levels = np.round(np.arange(1, 20) * 0.05, 2)
    values = np.array([fan.loc[ts, f"{kind}_{lv:g}"] for lv in levels], dtype=float)
    return max(float(np.interp(np.clip(tau, 0.05, 0.95), levels, values)), 0.0)


@pytest.mark.parametrize("case", CASES)
def test_one_hour_bid_is_the_quantile_at_tau_hat(case: str) -> None:
    fan, dec = dd.read_case(case)
    kind = story.HOUR_KIND[case]
    rng = np.random.default_rng(20251125)
    hours = list(dec.index[np.sort(rng.choice(len(dec), size=40, replace=False))])
    if case == "wind":
        hours.append(dd.WORKED_HOUR)
    half = {k: 0.5 * 10 ** -dd.ex.DECIMALS[k] for k in ("mwh", "tau")}
    levels = np.round(np.arange(1, 20) * 0.05, 2)
    for ts in hours:
        step = story.hour_step(fan, dec, ts, case)
        assert step.bid_rule_curve == pytest.approx(
            interp_bid(fan, ts, kind, step.tau_hat), abs=1e-9)
        assert step.bid_point_curve == pytest.approx(
            interp_bid(fan, ts, "uncal", 0.5), abs=1e-9)
        # against the exported bids (computed before rounding): tau-hat is saved at 6 and
        # quantiles and bids at 3 decimals, so allow the slope of the curve times half a unit
        # of tau plus half a unit of the quantile and of the bid
        q = np.array([fan.loc[ts, f"{kind}_{lv:g}"] for lv in levels], dtype=float)
        i = min(int(np.searchsorted(levels, step.tau_used)), 18)
        slope = abs(q[i] - q[max(i - 1, 0)]) / 0.05
        tol = slope * half["tau"] + 2 * half["mwh"] + 1e-9
        assert abs(step.bid_rule_curve - step.bid_rule) <= tol, (ts, tol)
        assert abs(step.bid_point_curve - step.bid_point) <= 2 * half["mwh"] + 1e-9, ts
        _, paths, (lo, hi) = story.hour_curves(fan, step)
        green = paths[paths["series"] == dd.ARM_NAMES[step.tau_arm]].sort_values("order")
        assert green["level"].tolist() == [step.tau_used, step.tau_used, 0.0]
        assert green["mwh"].tolist()[1:] == [step.bid_rule_curve] * 2
        assert lo <= min(step.bid_rule_curve, step.y) and hi >= max(step.bid_rule_curve, step.y)
    # clipping: tau outside the levels uses the end quantiles
    ts = hours[0]
    assert story.interpolated_bid(fan, ts, kind, 0.01) == pytest.approx(
        max(fan.loc[ts, f"{kind}_0.05"], 0.0))
    assert story.interpolated_bid(fan, ts, kind, 0.99) == pytest.approx(
        max(fan.loc[ts, f"{kind}_0.95"], 0.0))


def test_one_hour_bid_equals_the_worked_example_interpolation() -> None:
    fan, dec = dd.read_case("wind")
    w = dd.read_worked_example().set_index("item")["value"]
    step = story.hour_step(fan, dec, dd.WORKED_HOUR, "wind", dd.read_worked_example())
    lower, upper = float(w["tau_hat_lower_level"]), float(w["tau_hat_upper_level"])
    weight = float(w["tau_hat_weight"])
    manual = (float(w[f"cal_q{lower:.2f}"]) * (1 - weight)
              + float(w[f"cal_q{upper:.2f}"]) * weight)
    assert step.bid_rule_curve == pytest.approx(manual, abs=2e-3)
    assert step.bid_rule_curve == pytest.approx(float(w["bid_tau_hat"]), abs=2e-3)
    assert step.window_means is not None
    assert step.window_means["mean_c_surplus"] == float(w["mean_c_surplus_window"])


def test_default_hour_is_the_worked_example() -> None:
    at = open_app("one_hour")
    assert not at.exception
    assert at.segmented_control(key="case").value == "wind"
    assert at.date_input(key="oh_day").value == dd.WORKED_HOUR.date() == date(2025, 8, 1)
    assert at.select_slider(key="oh_hour").value == "02:00"
    w = dd.read_worked_example().set_index("item")["value"]
    shown = metrics(at)
    assert shown["τ̂ (estimated before the bid)"] == f"{float(w['tau_hat']):.3f}"
    assert shown[dd.ARM_NAMES["tau_cal"]] == f"{float(w['bid_tau_hat']):,.1f} MWh"
    text = captions(at)
    assert any(f"{float(w['y_realized']):,.1f} MWh were generated; the τ̂ bid cost "
               f"{float(w['cost_tau_hat']):,.2f} TL." in c for c in text)
    assert any(f"{float(w['mean_c_surplus_window']):,.2f}" in c
               and f"{float(w['mean_c_short_window']):,.2f}" in c for c in text)
    assert any(dd.WORKED_LABEL in c for c in text)
    _, dec = dd.read_case("wind")
    r = dec.loc[dd.WORKED_HOUR]
    assert shown[dd.ARM_NAMES["median_uncal"]] == f"{r['bid_median_uncal']:,.1f} MWh"
    expected = (
        f"In this hour τ̂ = {r['tau_hat']:.3f}, so our rule bids {r['bid_tau_cal']:,.1f} MWh "
        f"instead of the point-forecast bid of {r['bid_median_uncal']:,.1f} MWh; with "
        f"{r['y_mwh']:,.1f} MWh realized, it cost "
        f"{r['cost_tau_cal'] - r['cost_median_uncal']:,.2f} TL more than the point-forecast bid.")
    assert answers(at) == [expected]


def test_cost_card_shows_both_references_of_the_worked_hour() -> None:
    fan, dec = dd.read_case("wind")
    w = dd.read_worked_example().set_index("item")["value"]
    r = dec.loc[dd.WORKED_HOUR]
    step = story.hour_step(fan, dec, dd.WORKED_HOUR, "wind", dd.read_worked_example())
    # reference of Progress Report 2, Table 5.1: the calibrated median (worked_example.csv)
    assert step.same_arm == "median_cal"
    assert abs(step.diff_same - float(w["cost_tau_hat_minus_cost_median"])) <= 0.01
    assert abs(step.cost_same - float(w["cost_median"])) <= 0.005
    assert abs(step.bid_same - float(w["bid_median"])) <= 0.0005
    # reference of the primary hypothesis: the uncalibrated median (hourly decision file)
    assert step.diff == r["cost_tau_cal"] - r["cost_median_uncal"]
    at = open_app("one_hour")
    shown = metrics(at)
    assert shown["vs point-forecast bid"] == \
        f"{r['cost_tau_cal'] - r['cost_median_uncal']:+,.2f} TL"
    assert shown["vs median bid (calibrated)"] == \
        f"{float(w['cost_tau_hat_minus_cost_median']):+,.2f} TL"
    note = ("Progress Report 2 (Table 5.1) compares our rule with the calibrated median "
            f"({float(w['bid_median']):,.1f} MWh, {float(w['cost_median']):,.2f} TL); the "
            "primary hypothesis compares it with the uncalibrated median "
            f"({r['bid_median_uncal']:,.1f} MWh, {r['cost_median_uncal']:,.2f} TL).")
    assert f"Hour of the worked example ({dd.WORKED_LABEL}). {note}" in captions(at)
    # another hour: no note
    at.select_slider(key="oh_hour").set_value("03:00").run()
    assert not any("Progress Report 2" in c for c in captions(at))


def test_solar_references_coincide() -> None:
    fan, dec = dd.read_case("solar")
    for ts in dec.index[::500]:
        step = story.hour_step(fan, dec, ts, "solar")
        assert step.same_is_point and step.diff_same == step.diff
    assert "vs median bid (calibrated)" not in metrics(open_app("one_hour", "solar"))


def test_notes_of_the_hour_name_the_dearer_side_and_the_exceptions() -> None:
    fan, dec = dd.read_case("wind")
    low, high = dec.index[dec["tau_hat"] < 0.5][0], dec.index[dec["tau_hat"] > 0.5][0]
    note = story.tau_note(story.hour_step(fan, dec, low, "wind"))
    assert note.startswith("Below 0.5") and "a missing MWh cost more on average than" in note
    assert note.endswith("the bid is below the median of its forecast.")
    note = story.tau_note(story.hour_step(fan, dec, high, "wind"))
    assert note.startswith("Above 0.5") and "a surplus MWh cost more on average than" in note
    dec = dec.copy()
    dec.loc[low, ["tau_hat", "bid_tau_cal"]] = [0.02, 0.0]
    note = story.bid_note(story.hour_step(fan, dec, low, "wind"))
    assert "τ̂ is outside the 19 levels, so level 0.05 is used." in note
    assert note.endswith("A bid below zero is set to zero.")
    dec.loc[low, "tau_hat"] = 0.5
    assert story.tau_note(story.hour_step(fan, dec, low, "wind")).startswith("Exactly 0.5")


@pytest.mark.parametrize("case", CASES)
def test_example_hours(case: str) -> None:
    _, dec = dd.read_case(case)
    diff = dec[f"cost_{dd.CASES[case].tau_arm}"] - dec["cost_median_uncal"]
    at = open_app("one_hour", case)
    for name, ts in (("saving", diff.idxmin()), ("extra cost", diff.idxmax())):
        assert dd.extreme_hours(dec, case)[name] == ts
        at.menu_button(key="oh_example").click(name).run()
        assert not at.exception
        assert at.segmented_control(key="case").value == case
        assert at.date_input(key="oh_day").value == ts.date()
        assert at.select_slider(key="oh_hour").value == ts.strftime("%H:%M")
        assert metrics(at)["vs point-forecast bid"] == f"{diff[ts]:+,.2f} TL".replace("-", "−")
        assert any(f"{case} hour of 2025 with the largest {name}" in c for c in captions(at))
    at.menu_button(key="oh_example").click("worked").run()  # also from solar
    assert at.segmented_control(key="case").value == "wind"
    assert at.date_input(key="oh_day").value == dd.WORKED_HOUR.date()
    assert at.select_slider(key="oh_hour").value == "02:00"
    assert not any("largest" in c for c in captions(at))


def test_worked_example_check() -> None:
    at = open_app("one_hour", sections=["worked_check"])
    assert [s.value for s in at.success] == [f"All {len(dd.WORKED_ITEMS)} values match."]
    assert len(at.dataframe) == 1
    table = at.dataframe[0].value
    assert table["match"].all() and len(table) == len(dd.WORKED_ITEMS)


def test_all_bids_of_the_hour_equal_the_hourly_file() -> None:
    _, dec = dd.read_case("wind")
    r = dec.loc[dd.WORKED_HOUR]
    quantities, bids = (t.value for t in open_app("one_hour", sections=["all_bids"]).dataframe)
    assert quantities.iloc[0].tolist() == r[list(quantities.columns)].tolist()
    assert list(quantities.columns) == ["y_mwh", "ptf", "c_surplus", "c_short", "tau_hat",
                                        "tau_star"]
    assert set(bids["arm"]) == set(dd.ARM_ORDER)
    assert bids["bid_mwh"].tolist() == [r[f"bid_{a}"] for a in bids["arm"]]
    assert bids["cost_tl"].tolist() == [r[f"cost_{a}"] for a in bids["arm"]]


def test_one_hour_gap_day_and_solar() -> None:
    at = open_app("one_hour")
    at.date_input(key="oh_day").set_value(date(2025, 8, 6)).run()
    assert not at.exception
    assert any("has no evaluated hours" in w.value for w in at.warning)
    at.date_input(key="oh_day").set_value(date(2025, 8, 1)).run()
    at.segmented_control(key="case").set_value("solar").run()
    assert not at.exception
    _, dec = dd.read_case("solar")  # daytime hours only, so 02:00 moves into the day
    hours = dd.select_days(dec, date(2025, 8, 1), date(2025, 8, 1)).index.strftime("%H:%M")
    assert at.select_slider(key="oh_hour").value == hours[len(hours) // 2]
    assert any(dd.SOLAR_CAL_NOTE in c for c in captions(at))
    shown = metrics(at)
    assert dd.ARM_NAMES["tau_uncal"] in shown and dd.ARM_NAMES["tau_cal"] not in shown
    at.session_state["open_several_days"] = True
    at.run()
    assert "md_kind" not in [w.key for w in at.segmented_control]


def test_default_range_has_no_gap_day() -> None:
    assert dd.DEFAULT_RANGE == (date(2025, 8, 1), date(2025, 8, 5))
    assert dd.DEFAULT_RANGE[0] <= dd.WORKED_HOUR.date() <= dd.DEFAULT_RANGE[1]
    for case in dd.CASES:
        _, dec = dd.read_case(case)
        assert dd.days_without_hours(dec, *dd.DEFAULT_RANGE) == []
    _, dec = dd.read_case("wind")  # control: the next day is a gap day (D-26)
    assert dd.days_without_hours(dec, date(2025, 8, 5), date(2025, 8, 6)) == [date(2025, 8, 6)]


def test_several_days_default_range() -> None:
    at = open_app("one_hour", sections=["several_days"])
    assert at.date_input(key="md_range").value == dd.DEFAULT_RANGE
    assert "Showing 2025-08-01 00:00 to 2025-08-05 23:00, 120 evaluated hours " \
           "(Wind LightGBM B, calibrated quantiles)." in captions(at)
    assert not at.warning
    assert not any("have no evaluated hours" in c for c in captions(at))


def test_limit_range() -> None:
    assert dd.limit_range(date(2025, 1, 1), date(2025, 1, 31)) == (
        date(2025, 1, 1), date(2025, 1, 31), False)
    assert dd.limit_range(date(2025, 1, 1), date(2025, 2, 1)) == (
        date(2025, 1, 1), date(2025, 1, 31), True)
    assert dd.limit_range(date(2025, 3, 5), date(2025, 3, 1)) == (
        date(2025, 3, 1), date(2025, 3, 5), False)


def test_several_days_range_is_cut_to_31_days() -> None:
    at = open_app("one_hour", sections=["several_days"])
    at.date_input(key="md_range").set_value((date(2025, 1, 1), date(2025, 3, 31))).run()
    assert not at.exception
    assert any("limited to 31 days" in w.value for w in at.warning)
    shown = [c for c in captions(at) if c.startswith("Showing ")]
    assert len(shown) == 1 and shown[0].startswith("Showing 2025-01-01 00:00 to 2025-01-31")


def test_line_series_names() -> None:
    assert list(dd.line_series("wind", "cal")) == [
        "Realized generation", "Median of the forecast (calibrated)",
        "Point-forecast bid (median)", "Our rule: τ̂ bid (calibrated)"]
    assert list(dd.line_series("solar", "uncal", with_median=False)) == [
        "Realized generation", "Point-forecast bid (median)", "τ̂ bid (uncalibrated)"]


LEGEND_CHANNELS = {"color", "fill", "stroke", "opacity", "fillOpacity", "strokeOpacity",
                   "strokeDash", "strokeWidth", "shape", "size", "angle"}


def legend_fields(spec: dict) -> set[str]:
    """Fields of all encodings that draw a legend, in all (nested) layers. Encodings of the
    same field share one legend (shared scales; no independent resolution is used)."""
    out: set[str] = set()
    for channel, enc in spec.get("encoding", {}).items():
        if (channel in LEGEND_CHANNELS and isinstance(enc, dict) and "field" in enc
                and enc.get("legend", {}) is not None):
            out.add(enc["field"])
    for layer in spec.get("layer", []):
        out |= legend_fields(layer)
    return out


def walk_encodings(spec: dict):
    yield from spec.get("encoding", {}).items()
    for layer in spec.get("layer", []):
        yield from walk_encodings(layer)


@pytest.mark.parametrize(("page", "case"), VIEWS)
def test_every_chart_has_at_most_one_legend(page: str | None, case: str | None) -> None:
    found = specs(full_view(page, case))
    assert found
    for spec in found:
        assert "resolve" not in spec, spec.get("resolve")
        assert len(legend_fields(spec)) <= 1, legend_fields(spec)
    assert len(legend_fields(found[0])) == 1  # the main chart names its series or periods


@pytest.mark.parametrize(("page", "case"), VIEWS)
def test_page_charts_keep_plot_and_legend_whole(page: str | None, case: str | None) -> None:
    """The height belongs to the plot (fit-x), so a legend of many lines never squeezes it, and
    the number of legend columns follows the width of the page, not of the plot: a legend that
    grows after the chart is laid out would lose its first line."""
    for spec in specs(full_view(page, case)):
        assert spec["autosize"] == {"type": "fit-x", "contains": "padding"}
        assert spec["height"] >= 150
        legend = spec["config"]["legend"]
        assert legend["orient"] == "top"
        assert "containerSize()" in legend["columns"]["expr"]
        assert "width" not in legend["columns"]["expr"]


SORTED_CHANNELS = {"opacity", "fillOpacity", "strokeOpacity", "strokeWidth", "size"}


@pytest.mark.parametrize("page", [None, *PAGES])
def test_legend_labels_are_not_cut_and_discrete_opacity_is_sorted(page: str | None) -> None:
    """Every legend allows long labels (labelLimit), and nominal fields on opacity-like
    channels carry their order (Vega-Lite warns about unsorted discrete fields otherwise)."""
    n_legends = 0
    for spec in specs(full_view(page, None if page is None else "wind")):
        for channel, enc in walk_encodings(spec):
            if not isinstance(enc, dict) or "field" not in enc:
                continue
            if channel in LEGEND_CHANNELS and enc.get("legend", {}) is not None:
                n_legends += 1
                assert enc.get("legend", {}).get("labelLimit", 0) >= 400, (channel, enc)
            if channel in SORTED_CHANNELS and enc.get("type") == "nominal":
                assert enc.get("sort"), (channel, enc)
    assert n_legends > 0


@pytest.mark.parametrize(("palette", "realized", "point", "rule"), [
    (charts.LIGHT, "#000000", "#737373", "#238b45"),  # static site
    (charts.DARK, "#ffffff", "#aab4bf", "#2bc279")])  # dashboard
def test_fixed_colors(palette: charts.Palette, realized: str, point: str, rule: str) -> None:
    assert charts.series_color(dd.REALIZED, palette) == realized
    assert charts.series_color(dd.ARM_NAMES["median_uncal"], palette) == point
    assert charts.series_color(dd.ARM_NAMES["tau_cal"], palette) == rule
    assert set(palette.arms) == set(dd.ARM_ORDER)
    assert all(c.startswith("#") and c[5:] > c[1:3] for c in palette.bands)  # blue tones
    assert charts.PERIOD_DASHES == {dd.PERIODS[2025]: [6, 4], dd.PERIODS[2026]: [1, 0]}


def palette_colors(palette: charts.Palette) -> set[str]:
    out: set[str] = set()
    for value in vars(palette).values():
        out.update([value] if isinstance(value, str) else
                   value.values() if isinstance(value, dict) else value)
    return out


@pytest.mark.parametrize(("page", "case"), VIEWS)
def test_page_charts_use_only_the_dark_palette(page: str | None, case: str | None) -> None:
    """A color of the light palette would hardly be seen (realized generation is black there)."""
    for spec in specs(full_view(page, case)):
        found = set(re.findall(r"#[0-9a-fA-F]{6}\b", json.dumps(spec)))
        assert found and found <= palette_colors(charts.DARK), found - palette_colors(charts.DARK)


def test_theme_is_always_dark_and_fits_the_charts() -> None:
    theme = settings()["theme"]
    assert theme["base"] == "dark"
    assert "light" not in theme and "dark" not in theme  # these sections would offer a choice
    assert theme["backgroundColor"] == charts.DARK.background
    assert theme["textColor"] == charts.DARK.ink


def linear_rgb(color: str) -> np.ndarray:
    c = np.array([int(color[i:i + 2], 16) for i in (1, 3, 5)]) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def contrast(a: str, b: str) -> float:
    """Contrast ratio of WCAG 2: 1 (equal) to 21 (black on white)."""
    dark, light = sorted(float(linear_rgb(c) @ [0.2126, 0.7152, 0.0722]) for c in (a, b))
    return (light + 0.05) / (dark + 0.05)


# Linear RGB as seen with normal vision and with red-green color blindness (Machado, Oliveira and
# Fernandes 2009, severity 1.0)
VISION = {"normal": np.eye(3),
          "protanopia": np.array([[0.152286, 1.052583, -0.204868],
                                  [0.114503, 0.786281, 0.099216],
                                  [-0.003882, -0.048116, 1.051998]]),
          "deuteranopia": np.array([[0.367322, 0.860646, -0.227968],
                                    [0.280085, 0.672501, 0.047413],
                                    [-0.011820, 0.042940, 0.968881]])}
LMS = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]])
OKLAB = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                  [1.9779984951, -2.4285922050, 0.4505937099],
                  [0.0259040371, 0.7827717662, -0.8086757660]])


def distance(a: str, b: str, vision: str) -> float:
    """Distance of two colors in OKLab, times 100 (black to white: 100)."""
    x, y = (OKLAB @ np.cbrt(LMS @ np.clip(VISION[vision] @ linear_rgb(c), 0, 1)) for c in (a, b))
    return 100 * float(np.linalg.norm(x - y))


def test_dark_colors_can_be_read_and_told_apart() -> None:
    d = charts.DARK
    for color in palette_colors(d) - {d.background, *d.bands}:
        assert contrast(color, d.background) >= 3, color
    assert contrast(d.ink, d.background) >= 7  # text
    assert min(contrast(a, b) for a, b in pairwise((d.background, *d.bands))) >= 1.3
    lines = {name: d.arms[name] for name in ("median_uncal", "tau_cal", "tau_uncal")}
    assert min(contrast(c, d.bands[-1]) for c in (*lines.values(), d.realized)) >= 2.4
    together = [  # series of one chart
        (d.realized, lines["median_uncal"], lines["tau_cal"], *d.forecast.values()),
        (d.realized, lines["median_uncal"], lines["tau_uncal"], d.forecast["uncalibrated"]),
        tuple(d.variants.values()), (d.tau_hat, d.realized),
        (d.line, lines["tau_cal"], d.chosen),
        *pairwise(d.arms[a] for a in dd.ARM_ORDER)]  # neighbouring bars
    for a, b in {pair for series in together for pair in combinations(series, 2)}:
        assert distance(a, b, "normal") >= 15, (a, b)
        assert min(distance(a, b, v) for v in ("protanopia", "deuteranopia")) >= 8, (a, b)


def fan_spec(first: date, last: date) -> dict:
    fan, dec = dd.read_case("wind")
    fan, dec = dd.select_days(fan, first, last), dd.select_days(dec, first, last)
    return charts.fan_chart(dd.band_frame(fan, "cal"),
                            dd.line_frame(fan, dec, "wind", "cal", with_median=False),
                            None, colors=charts.DARK).to_dict()


def test_fan_chart_has_one_legend_with_fixed_colors() -> None:
    spec = fan_spec(*dd.DEFAULT_RANGE)
    assert legend_fields(spec) == {"series"}
    scale = spec["layer"][-1]["encoding"]["color"]["scale"]
    colors = dict(zip(scale["domain"], scale["range"], strict=True))
    assert colors[dd.REALIZED] == charts.DARK.realized
    assert colors[dd.ARM_NAMES["median_uncal"]] == charts.DARK.arms["median_uncal"]
    assert colors[dd.ARM_NAMES["tau_cal"]] == charts.DARK.arms["tau_cal"]
    fan, _ = dd.read_case("wind")
    bands = dd.band_frame(dd.select_days(fan, *dd.DEFAULT_RANGE), "cal")["band"]
    assert tuple(colors[b] for b in dict.fromkeys(bands)) == charts.DARK.bands


@pytest.mark.parametrize(("last", "form", "ticks"), [
    (date(2025, 8, 1), "%H:%M", 8),
    (date(2025, 8, 5), "%d %b", {"interval": "day", "step": 1}),
    (date(2025, 8, 31), "%d %b", {"interval": "day", "step": 4})])
def test_fan_chart_writes_hours_or_each_date_once(last: date, form: str,
                                                  ticks: int | dict) -> None:
    axis = fan_spec(date(2025, 8, 1), last)["layer"][0]["encoding"]["x"]["axis"]
    assert (axis["format"], axis["tickCount"]) == (form, ticks)


def test_period_legend_shows_line_style() -> None:
    rel = dd.reliability_long(pd.read_csv(dd.ROOT / dd.RELIABILITY), "wind", "lightgbm_B")
    spec = charts.reliability_chart(rel).to_dict()
    assert legend_fields(spec) == {"key"}
    lines = spec["layer"][1]["encoding"]
    assert lines["color"]["title"] == lines["strokeDash"]["title"]
    assert lines["strokeDash"]["legend"]["symbolType"] == "stroke"
    dash = dict(zip(lines["strokeDash"]["scale"]["domain"], lines["strokeDash"]["scale"]["range"],
                    strict=True))
    assert dash == {f"{v} · {p}": charts.PERIOD_DASHES[p] for v in ("uncalibrated", "calibrated")
                    for p in dd.PERIODS.values()}


def lightgbm_b(case: str) -> pd.DataFrame:
    totals = dd.decision_totals_long(pd.read_csv(dd.ROOT / dd.DECISION_TOTALS))
    return totals[(totals["family"] == "lightgbm") & (totals["case"] == case)
                  & (totals["track"] == "B")]


def test_totals_chart_uses_plain_names_with_technical_tooltip() -> None:
    spec = charts.totals_chart(lightgbm_b("wind")).to_dict()  # as drawn by the static site
    assert "layer" not in spec and spec["height"] == 300
    enc = spec["encoding"]
    assert enc["y"]["sort"] == [dd.ARM_NAMES[a] for a in dd.ARM_ORDER]
    colors = dict(zip(enc["color"]["scale"]["domain"], enc["color"]["scale"]["range"],
                      strict=True))
    assert colors[dd.ARM_NAMES["tau_cal"]] == "#238b45"
    assert colors[dd.ARM_NAMES["median_uncal"]] == "#737373"
    assert any(t.get("field") == "arm" and t.get("title") == "technical name"
               for t in enc["tooltip"])
    assert legend_fields(spec) == {"period"}


@pytest.mark.parametrize("case", CASES)
def test_value_labels_give_year_and_value_of_each_bar(case: str) -> None:
    """The bars have no legend (Vega draws none for a fill opacity), so every bar is labelled."""
    sel = lightgbm_b(case)
    years = sel["period"].str[:4]
    text = charts.totals_chart(sel, value_labels=True).layer[1].data
    assert text["label"].tolist() == [f"{y}: {v:,.0f}" for y, v in zip(
        years, sel["total_cost_million_tl"], strict=True)]
    rest = sel[sel["arm"] != "median_uncal"]
    text = charts.reduction_chart(rest).layer[0].layer[1].data
    assert text["label"].tolist() == [f"{y}: {pct(v)}" for y, v in zip(
        years[rest.index], rest["reduction_vs_median_uncal"], strict=True)]
    # a bar left of zero is labelled right of the zero line
    assert text["end"].tolist() == [max(v, 0.0) for v in rest["reduction_vs_median_uncal"]]


def test_sensitivity_settings_sorted() -> None:
    sens = dd.sensitivity_long(pd.read_csv(dd.ROOT / dd.SENSITIVITY))
    expected = {"tau_window": ["7 days", "14 days", "30 days", "60 days"],
                "daytime_share": ["5%", "10%", "20%"],
                "weather_run": ["D-2 12 UTC", "D-1 00 UTC"]}
    for (analysis, *_), g in sens.groupby(["analysis", "family", "case", "track", "period"]):
        assert g["setting"].tolist() == expected[analysis]
    rows = sens.loc[(sens["analysis"] == "tau_window") & (sens["family"] == "lightgbm"), "row"]
    assert list(dict.fromkeys(rows))[:4] == [f"lightgbm wind B | tau_window = {d} days"
                                              for d in (7, 14, 30, 60)]


@pytest.mark.parametrize("analysis", ["tau_window", "weather_run", "daytime_share"])
def test_every_sensitivity_analysis_opens(analysis: str) -> None:
    at = open_app("cost", sections=["sensitivity"])
    for family in ("lightgbm", "linear"):
        at.segmented_control(key="cs_analysis").set_value(analysis).run()
        at.segmented_control(key="cs_sens_family").set_value(family).run()
        assert not at.exception
        sens = pd.read_csv(dd.ROOT / dd.SENSITIVITY)
        rows = sens[(sens["analysis"] == analysis) & (sens["family"] == family)]
        assert len(at.dataframe[0].value) == 2 * len(rows) > 0


def test_setting_key() -> None:
    assert sorted(["60 days", "7 days", "30 days", "14 days"], key=dd.setting_key) == [
        "7 days", "14 days", "30 days", "60 days"]
    assert sorted(["20%", "5%", "10%"], key=dd.setting_key) == ["5%", "10%", "20%"]
    assert sorted(["D-1 00 UTC", "D-2 12 UTC"], key=dd.setting_key) == [
        "D-2 12 UTC", "D-1 00 UTC"]


def test_frozen_window_text() -> None:
    fw = dd.frozen_windows().set_index(["period", "family", "case", "track"])["window"]
    v = dd.PERIODS[2026]
    assert fw[(v, "lightgbm", "wind", "B")] == "rolling 180 d, h±1"
    assert fw[(v, "linear", "wind", "A")] == "rolling 60 d, h±1"
    assert fw[(v, "lightgbm", "solar", "B")] == "seasonal ±45 d, previous year, own hour"
    assert fw[(v, "lightgbm", "solar", "A")] == "union: seasonal + 30 d, own hour"


def test_worked_example_matches_hourly_files() -> None:
    fan, dec = dd.read_case("wind")
    worked = dd.read_worked_example()
    assert set(worked["label"]) == {dd.WORKED_LABEL}
    cmp = dd.worked_example_comparison(worked, fan, dec)
    assert len(cmp) == len(dd.WORKED_ITEMS) == 29
    assert cmp["match"].all(), cmp[~cmp["match"]]


def test_worked_example_comparison_detects_a_difference() -> None:
    fan, dec = dd.read_case("wind")
    dec = dec.copy()
    dec.loc[dd.WORKED_HOUR, "bid_tau_cal"] += 0.002
    cmp = dd.worked_example_comparison(dd.read_worked_example(), fan, dec)
    assert cmp.loc[~cmp["match"], "item"].tolist() == ["bid_tau_hat"]


@pytest.mark.parametrize("case", CASES)
def test_whatif_tau_hat_rule_equals_saved_total(case: str) -> None:
    fan, dec = dd.read_case(case)
    kind = dd.WHATIF_KIND[case]
    arm = dd.CASES[case].tau_arm
    assert arm == {"wind": "tau_cal", "solar": "tau_uncal"}[case]
    saved, hours = dd.saved_total(arm, case)
    assert hours == len(dec)
    assert dd.same_at_saved_precision(dd.tau_hat_total(fan, dec, kind), saved)
    # a fixed tau of 0.5 is the median arm of the same quantiles
    median, _ = dd.saved_total(f"median_{kind}", case)
    assert dd.same_at_saved_precision(dd.fixed_tau_total(fan, dec, kind, 0.5), median)


def test_whatif_detects_a_wrong_rule() -> None:
    fan, dec = dd.read_case("wind")
    saved, _ = dd.saved_total("tau_cal", "wind")
    assert not dd.same_at_saved_precision(dd.tau_hat_total(fan, dec, "uncal"), saved)


def test_whatif_curve_grid() -> None:
    fan, dec = dd.read_case("solar")
    curve = dd.fixed_tau_curve(fan, dec, "uncal")
    assert curve["tau"].tolist() == pytest.approx([round(0.05 * k, 2) for k in range(1, 20)])
    assert curve["total_cost_tl"].notna().all()


def test_whatif_view_reports_the_match() -> None:
    at = open_app("cost", sections=["whatif"])
    assert any("saved total of tau_cal" in s.value for s in at.success)
    assert any(dd.WHATIF_LABEL in w.value for w in at.warning)
    at.segmented_control(key="case").set_value("solar").run()
    at.slider(key="cs_whatif_tau").set_value(0.3).run()
    assert not at.exception
    assert any("saved total of tau_uncal" in s.value for s in at.success)
    assert not at.error
    fan, dec = dd.read_case("solar")
    assert metrics(at)["Fixed τ = 0.30, total 2025 (TL)"] == \
        f"{dd.fixed_tau_total(fan, dec, 'uncal', 0.3):,.0f}"


def test_posthoc_section_is_closed_and_labelled_and_offers_every_file() -> None:
    at = open_app("cost")
    exp = [e for e in at.expander
           if e.label == "Details: post-hoc diagnostics (not pre-registered)"]
    assert len(exp) == 1
    assert exp[0].proto.expanded is False
    csvs, pngs = dd.posthoc_files()
    assert csvs and pngs
    assert all(set(pd.read_csv(dd.ROOT / p)["label"]) == {dd.POSTHOC_LABEL} for p in csvs)
    assert {p.name for p in csvs} == set(story.POSTHOC_NOTES)
    at.session_state["open_posthoc"] = True
    at.run()
    assert at.selectbox(key="cs_posthoc_file").options == list(story.POSTHOC_NOTES.values())
    at.selectbox(key="cs_posthoc_file").set_value("solar_check.csv").run()
    assert not at.exception
    saved = pd.read_csv(dd.ROOT / dd.POSTHOC_DIR / "solar_check.csv")
    pd.testing.assert_frame_equal(at.dataframe[0].value, saved, check_dtype=False)


PROBE = r"""
import json, os, sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
opened = []

def hook(event, args):
    if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
        path, mode, flags = args[0], args[1], args[2] if len(args) > 2 else 0
        opened.append([os.fsdecode(path), mode if isinstance(mode, str) else None,
                       flags if isinstance(flags, int) else 0])

sys.addaudithook(hook)
from streamlit.testing.v1 import AppTest

at = AppTest.from_file(str(root / "app" / "Summary.py"), default_timeout=120).run()
errors = [e.value for e in at.exception]
sections_seen = 0
for page, sections in json.loads(sys.argv[2]):
    if page:
        at.switch_page(page).run()
    for name in sections:
        at.session_state["open_" + name] = True
    at.run()
    sections_seen += sum(bool(e.children) for e in at.expander)
    errors += [e.value for e in at.exception]
    for case in ("solar", "wind") if page else ():
        at.segmented_control(key="case").set_value(case).run()
        errors += [e.value for e in at.exception]
    if page.endswith("1_One_hour_step_by_step.py"):
        for name in ("saving", "worked"):
            at.menu_button(key="oh_example").click(name).run()
    if page.endswith("3_Cost_saving.py"):
        at.slider(key="cs_whatif_tau").set_value(0.3).run()
    errors += [e.value for e in at.exception]
print(json.dumps({"errors": errors, "modules": sorted(sys.modules), "opened": opened,
                  "sections": sections_seen}))
"""


def write_access(mode: str | None, flags: int) -> bool:
    if mode is not None:
        return any(ch in mode for ch in "wax+")
    bits = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
    return bool(flags & bits)


@pytest.fixture(scope="module")
def probe() -> dict:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
    plan = json.dumps([(PAGES.get(page, ""), names) for page, names in SECTIONS.items()])
    out = subprocess.run([sys.executable, "-c", PROBE, str(ROOT), plan], cwd=ROOT,
                         capture_output=True, text=True, encoding="utf-8", env=env,
                         check=True, timeout=600)
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_app_files_import_no_model_code_directly() -> None:
    files = sorted(UI_DIR.rglob("*.py"))
    assert len(files) == 5
    bad = {p.name: sorted(n for n in imported_modules(p) if is_forbidden(n)) for p in files}
    assert not any(bad.values()), bad


def test_views_load_no_model_code_even_indirectly(probe: dict) -> None:
    assert probe["errors"] == []
    assert probe["sections"] == sum(len(names) for names in SECTIONS.values())  # all were run
    modules = set(probe["modules"])
    assert {"src.app.dashboard_data", "src.app.dashboard_charts", "src.app.dashboard_story",
            "streamlit"} <= modules
    assert sorted(m for m in modules if is_forbidden(m)) == []
    assert not any(m == "lightgbm" or m.startswith(("src.models", "src.evaluation"))
                   or "run_test" in m for m in modules)


def test_views_write_nothing_and_read_data_only_under_reports(probe: dict) -> None:
    inside = []
    env = Path(sys.prefix).resolve()  # the virtual environment may sit in the repository
    for path, mode, flags in probe["opened"]:
        if path.lower() == os.devnull:  # not a file; Python 3.11 resolves it inside the repository
            continue
        p = Path(path)
        p = (p if p.is_absolute() else ROOT / p).resolve()
        if p.is_relative_to(ROOT) and not p.is_relative_to(env):
            inside.append((p.relative_to(ROOT).as_posix(), mode, flags))
    assert inside, "the audit hook saw no file of the repository"
    writes = [(p, m, f) for p, m, f in inside if write_access(m, f)]
    assert writes == []
    data = sorted({p for p, _, _ in inside
                   if not p.endswith((".py", ".pyc")) and not Path(p).is_dir()})
    allowed = ("reports/", ".git/", ".streamlit/config.toml")
    assert all(p.startswith(allowed) for p in data), data
    for case in ("wind", "solar"):  # positive control: the hook sees the files read
        assert dd.hourly_path("fan", case).as_posix() in data
    assert dd.WORKED_EXAMPLE.as_posix() in data
    assert dd.COMPARISONS.as_posix() in data
