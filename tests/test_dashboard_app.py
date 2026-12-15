"""Read-only dashboard (app/ and src/app/; D-52, D-53, D-54, D-55).

AppTest: the four pages (Summary and three views) open without an exception, carry the
disclaimer, the question as title, a one-sentence short answer, closed "Details" expanders and
the footer. Cards and short answers equal the values of the saved CSVs (read here directly).
One hour: the bid on the forecast curve is the quantile at tau-hat (independent linear
interpolation) and equals the exported bid; the default hour is the worked example. Charts: at
most one legend each, fixed colors and plain names. Matches: the worked example equals the same
hour of the exported hourly files, and the tau-hat rule of the what-if equals the saved yearly
totals. Read-only guard: app/ and src/app/ load no LightGBM, no model code and no run_test, even
indirectly; running every page opens no file for writing in the repository and reads data only
under reports/ (and the git HEAD for the commit id).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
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
CASE_KEY = {"one_hour": "oh_case", "reliability": "rl_case", "cost": "cs_case"}
OLD_PAGES = ("streamlit_app.py", "Overview.py", "pages/1_Hourly_forecast.py",
             "pages/2_Calibration_and_reliability.py", "pages/3_Imbalance_cost_and_tau.py")
ANSWER_PREFIX = "**Short answer.** "  # app/dashboard_common.py
TIMEOUT = 120


def open_app(page: str | None = None) -> AppTest:
    at = AppTest.from_file(str(ENTRY), default_timeout=TIMEOUT).run()
    if page is not None:
        at.switch_page(PAGES[page]).run()
    return at


def captions(at: AppTest) -> list[str]:
    return [c.value for c in at.caption]


def answers(at: AppTest) -> list[str]:
    return [m.value.removeprefix(ANSWER_PREFIX) for m in at.markdown
            if m.value.startswith(ANSWER_PREFIX)]


def specs(at: AppTest) -> list[dict]:
    return [json.loads(e.proto.spec) for e in at.get("vega_lite_chart")]


def pct(x: float) -> str:  # cost reductions: 2 decimals, as in Progress Report 2
    return f"{x * 100:.2f}%".replace("-", "−")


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


# ---------------------------------------------------------------- pages open


@pytest.mark.parametrize("page", [None, *PAGES])
def test_pages_open_with_question_answer_details_and_footer(page: str | None) -> None:
    at = open_app(page)
    assert not at.exception, [e.value for e in at.exception]
    assert at.info[0].value == dd.DISCLAIMER
    assert len(at.title) == 1 and at.title[0].value.endswith("?")
    found = answers(at)
    assert len(found) == 1 and found[0].endswith(".") and ". " not in found[0], found
    assert len(specs(at)) >= 1
    assert at.expander and all(e.proto.expanded is False for e in at.expander)
    assert all(e.label.startswith(("Details: ", "Hourly data sources")) for e in at.expander)
    text = captions(at)
    assert dd.OPEN_METEO in text
    assert any(c.startswith("Code version (git commit): `") for c in text), text
    assert any(e.label.startswith("Hourly data sources") for e in at.expander)


def test_story_order_and_entry_file() -> None:
    assert ENTRY.name == "Summary.py"
    assert sorted(p.relative_to(UI_DIR).as_posix() for p in (UI_DIR / "pages").glob("*.py")) \
        == sorted(PAGES.values())
    assert not any((UI_DIR / old).exists() for old in OLD_PAGES)
    config = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert config["client"]["toolbarMode"] == "viewer"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "streamlit run app/Summary.py" in readme and "app/Overview.py" not in readme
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
    at = open_app()
    body = "\n".join(m.value for m in at.markdown)
    assert dd.NO_HOURLY_2026 in body and "Research question" in body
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


# ---------------------------------------------------------------- cards and short answers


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
    at = open_app()
    assert [m.label for m in at.metric] == ["Cost reduction"] * 3
    assert [m.value for m in at.metric] == [pct(r["reduction_2026"]) for r in rows]
    text = captions(at)
    badges = [m.value for m in at.markdown if "-badge[" in m.value]
    colors = {"supported": "green", "contradicted": "red", "no clear difference": "gray"}
    for r in rows:
        red = r["reduction_2026"]
        word = "fell" if red > 0 else "rose"
        assert any(c.startswith(f"Cost {word} by {abs(red) * 100:.2f}%") for c in text)
        assert f":{colors[r['category_1d_2026']]}-badge[{r['category_1d_2026']}]" in badges
    n_fragile = sum(bool(r["fragile_2026"]) for r in rows)
    assert sum("fragile" in b for b in badges) == n_fragile
    primary = rows[0]
    expected = (
        f"In the 2026 pre-registered test, our rule "
        f"{'cut' if primary['reduction_2026'] > 0 else 'raised'} the wind imbalance cost by "
        f"{abs(primary['reduction_2026']) * 100:.2f}% against the point-forecast bid "
        f"(LightGBM, track B; reading: {primary['category_1d_2026']}).")
    assert answers(at) == [expected]


def test_card_marks_fragile_and_rising_cost() -> None:
    comp = pd.read_csv(dd.ROOT / dd.COMPARISONS)
    mask = (comp["role"] == "primary") & (comp["family"] == "lightgbm")
    comp.loc[mask, ["fragile_2026", "reduction_2026", "category_1d_2026"]] = [
        True, -0.123, "contradicted"]
    c = story.card(comp, "wind_rule")
    assert c.fragile and c.value == "−12.30%" and c.category_color == "red"
    assert c.sentence.startswith("Cost rose by 12.30%")


def test_reductions_have_two_decimals_as_in_progress_report_2() -> None:
    at = open_app()
    # the values printed in Progress Report 2 (Table 6.2) for the three cards
    assert [m.value for m in at.metric] == ["7.53%", "37.66%", "−10.99%"]
    tables = [d for d in at.dataframe if "reduction_ci_low_1d" in d.value.columns]
    assert len(tables) == 1
    config = json.loads(tables[0].proto.columns)
    for col in ("reduction", "reduction_ci_low_1d", "reduction_ci_high_7d"):
        assert config[col]["type_config"]["format"] == "percent"
        assert config[col]["type_config"]["step"] == 0.0001  # 2 decimals in percent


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


@pytest.mark.parametrize("case", ["wind", "solar"])
def test_reliability_answer_matches_forecast_quality_csv(case: str) -> None:
    q = pd.read_csv(dd.ROOT / dd.FORECAST_QUALITY)
    q = q[q["case"] == case].set_index("method")
    unc, cal = q.loc["lightgbm_B_uncal", "coverage_80_2026"], q.loc["lightgbm_B_cal",
                                                                    "coverage_80_2026"]
    at = open_app("reliability")
    at.segmented_control(key="rl_case").set_value(case).run()
    expected = (
        f"In the 2026 pre-registered test, the 80% interval of LightGBM B covered "
        f"{unc * 100:.1f}% of the {case} hours uncalibrated and {cal * 100:.1f}% calibrated "
        "(nominal 80%).")
    assert answers(at) == [expected]
    assert "Reading: above zero: quantile too high; below zero: too low." in captions(at)


@pytest.mark.parametrize("case", ["wind", "solar"])
def test_cost_answer_matches_saved_csvs(case: str) -> None:
    t = pd.read_csv(dd.ROOT / dd.DECISION_TOTALS)
    t = t[(t["family"] == "lightgbm") & (t["case"] == case) & (t["track"] == "B")]
    t = t.set_index("arm")["reduction_vs_median_uncal_2026"]
    comp = pd.read_csv(dd.ROOT / dd.COMPARISONS)
    role = {"wind": "secondary_1_calibration", "solar": "secondary_3_solar"}[case]
    cal = comparison(comp, role, case, "B", "tau_cal_vs_tau_uncal")["reduction_2026"]
    rule = comparison(comp, "primary" if case == "wind" else "secondary_3_solar", case, "B",
                      "tau_cal_vs_median_uncal")["reduction_2026"]
    at = open_app("cost")
    at.segmented_control(key="cs_case").set_value(case).run()
    assert not at.exception

    def change(reduction: float) -> str:  # cost change = -reduction, signed
        return f"{-reduction * 100:+.2f}%".replace("-", "−")

    expected = (
        f"In the 2026 pre-registered test (LightGBM B, {case}), bidding at τ̂ instead of the "
        f"median changed the cost by {change(t['tau_uncal'])} "
        f"({category(comp, case, 'tau_uncal_vs_median_uncal')}); calibrating the quantiles "
        f"then changed it by {change(cal)} ({category(comp, case, 'tau_cal_vs_tau_uncal')}); "
        f"our rule ended {abs(rule) * 100:.2f}% {'below' if rule > 0 else 'above'} the "
        f"point-forecast bid ({category(comp, case, 'tau_cal_vs_median_uncal')}).")
    assert answers(at) == [expected]
    # statuses as read in comparisons.csv for 2026
    status = {"wind": ("point estimate; not a pre-registered comparison",
                       "no clear difference", "supported"),
              "solar": ("point estimate; not a pre-registered comparison", "contradicted",
                        "no clear difference")}[case]
    assert all(f"({s})" in expected for s in status)


# ---------------------------------------------------------------- one hour


def interp_bid(fan: pd.DataFrame, ts: pd.Timestamp, kind: str, tau: float) -> float:
    """Independent reference: linear interpolation over the 19 saved levels, tau clipped to
    the end levels, bid set to zero below zero."""
    levels = np.round(np.arange(1, 20) * 0.05, 2)
    values = np.array([fan.loc[ts, f"{kind}_{lv:g}"] for lv in levels], dtype=float)
    return max(float(np.interp(np.clip(tau, 0.05, 0.95), levels, values)), 0.0)


@pytest.mark.parametrize("case", ["wind", "solar"])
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
    assert at.segmented_control(key="oh_case").value == "wind"
    assert at.date_input(key="oh_day").value == dd.WORKED_HOUR.date() == date(2025, 8, 1)
    assert at.selectbox(key="oh_hour").value == "02:00"
    w = dd.read_worked_example().set_index("item")["value"]
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["τ̂ (estimated before delivery)"] == f"{float(w['tau_hat']):.3f}"
    assert metrics[dd.ARM_NAMES["tau_cal"]] == f"{float(w['bid_tau_hat']):,.1f} MWh"
    assert metrics["Realized generation"] == f"{float(w['y_realized']):,.1f} MWh"
    assert metrics["Imbalance cost, our rule"] == f"{float(w['cost_tau_hat']):,.2f} TL"
    text = captions(at)
    assert any(f"{float(w['mean_c_surplus_window']):,.2f}" in c
               and f"{float(w['mean_c_short_window']):,.2f}" in c for c in text)
    assert any(dd.WORKED_LABEL in c for c in text)
    _, dec = dd.read_case("wind")
    r = dec.loc[dd.WORKED_HOUR]
    assert answers(at)[0].startswith(
        f"In this hour τ̂ = {r['tau_hat']:.3f}, so our rule bids {r['bid_tau_cal']:,.1f} MWh "
        f"instead of the point-forecast bid of {r['bid_median_uncal']:,.1f} MWh")
    assert answers(at)[0].endswith(
        f"it cost {r['cost_tau_cal'] - r['cost_median_uncal']:,.2f} TL more than the "
        f"point-forecast bid and {r['cost_tau_cal'] - r['cost_median_cal']:,.2f} TL more than "
        "the median of the same calibrated distribution.")


def test_outcome_card_shows_both_references_of_the_worked_hour() -> None:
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
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["vs point-forecast bid (uncalibrated median)"] == \
        f"{r['cost_tau_cal'] - r['cost_median_uncal']:+,.2f} TL"
    assert metrics["vs median of the same calibrated distribution"] == \
        f"{float(w['cost_tau_hat_minus_cost_median']):+,.2f} TL"
    note = ("Progress Report 2 (Table 5.1) compares our rule with the calibrated median "
            f"({float(w['bid_median']):,.1f} MWh, {float(w['cost_median']):,.2f} TL); the "
            "primary hypothesis compares it with the uncalibrated median "
            f"({r['bid_median_uncal']:,.1f} MWh, {r['cost_median_uncal']:,.2f} TL).")
    assert note in captions(at)
    # another hour: no note
    at.selectbox(key="oh_hour").set_value("03:00").run()
    assert not any(c.startswith("Progress Report 2") for c in captions(at))


def test_solar_references_coincide() -> None:
    fan, dec = dd.read_case("solar")
    for ts in dec.index[::500]:
        step = story.hour_step(fan, dec, ts, "solar")
        assert step.same_is_point and step.diff_same == step.diff
        assert "same calibrated distribution" not in story.hour_answer(step)


def test_worked_example_button_and_check() -> None:
    at = open_app("one_hour")
    at.segmented_control(key="oh_case").set_value("solar").run()
    assert at.selectbox(key="oh_hour").value != "02:00"  # solar: daytime hours only
    at.button(key="oh_worked_button").click().run()
    assert not at.exception
    assert at.segmented_control(key="oh_case").value == "wind"
    assert at.selectbox(key="oh_hour").value == "02:00"
    assert [s.value for s in at.success] == [f"All {len(dd.WORKED_ITEMS)} values match."]
    tables = [d.value for d in at.dataframe if "worked_example_csv" in d.value.columns]
    assert len(tables) == 1
    assert tables[0]["match"].all() and len(tables[0]) == len(dd.WORKED_ITEMS)


def test_one_hour_gap_day_and_solar() -> None:
    at = open_app("one_hour")
    at.date_input(key="oh_day").set_value(date(2025, 8, 6)).run()
    assert not at.exception
    assert any("has no evaluated hours" in w.value for w in at.warning)
    at.date_input(key="oh_day").set_value(date(2025, 8, 1)).run()
    at.segmented_control(key="oh_case").set_value("solar").run()
    assert not at.exception
    assert dd.SOLAR_CAL_NOTE in captions(at)
    assert "md_kind" not in [w.key for w in at.segmented_control]
    metrics = {m.label for m in at.metric}
    assert dd.ARM_NAMES["tau_uncal"] in metrics and dd.ARM_NAMES["tau_cal"] not in metrics


# ---------------------------------------------------------------- several days (details)


def test_default_range_has_no_gap_day() -> None:
    assert dd.DEFAULT_RANGE == (date(2025, 8, 1), date(2025, 8, 5))
    assert dd.DEFAULT_RANGE[0] <= dd.WORKED_HOUR.date() <= dd.DEFAULT_RANGE[1]
    for case in dd.CASES:
        _, dec = dd.read_case(case)
        assert dd.days_without_hours(dec, *dd.DEFAULT_RANGE) == []
    _, dec = dd.read_case("wind")  # control: the next day is a gap day (D-26)
    assert dd.days_without_hours(dec, date(2025, 8, 5), date(2025, 8, 6)) == [date(2025, 8, 6)]


def test_several_days_default_range() -> None:
    at = open_app("one_hour")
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
    at = open_app("one_hour")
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


# ---------------------------------------------------------------- charts: legends, colors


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


@pytest.mark.parametrize(("page", "case"), [(None, None)] + [
    (p, c) for p in PAGES for c in ("wind", "solar")])
def test_every_chart_has_at_most_one_legend(page: str | None, case: str | None) -> None:
    at = open_app(page)
    if page is not None:
        at.segmented_control(key=CASE_KEY[page]).set_value(case).run()
    found = specs(at)
    assert found
    for spec in found:
        assert "resolve" not in spec, spec.get("resolve")
        assert len(legend_fields(spec)) <= 1, legend_fields(spec)
    assert len(legend_fields(found[0])) == 1  # the main chart names its series or periods


SORTED_CHANNELS = {"opacity", "fillOpacity", "strokeOpacity", "strokeWidth", "size"}


@pytest.mark.parametrize("page", [None, *PAGES])
def test_legend_labels_are_not_cut_and_discrete_opacity_is_sorted(page: str | None) -> None:
    """Every legend allows long labels (labelLimit), and nominal fields on opacity-like
    channels carry their order (Vega-Lite warns about unsorted discrete fields otherwise)."""
    at = open_app(page)
    n_legends = 0
    for spec in specs(at):
        for channel, enc in walk_encodings(spec):
            if not isinstance(enc, dict) or "field" not in enc:
                continue
            if channel in LEGEND_CHANNELS and enc.get("legend", {}) is not None:
                n_legends += 1
                assert enc.get("legend", {}).get("labelLimit", 0) >= 400, (channel, enc)
            if channel in SORTED_CHANNELS and enc.get("type") == "nominal":
                assert enc.get("sort"), (channel, enc)
    assert n_legends > 0


def test_fixed_colors() -> None:
    assert charts.series_color(dd.REALIZED) == "#000000"
    assert charts.series_color(dd.ARM_NAMES["median_uncal"]) == charts.ARM_COLORS[
        "median_uncal"] == "#737373"
    assert charts.series_color(dd.ARM_NAMES["tau_cal"]) == "#238b45"
    assert all(c.startswith("#") and c[5:] > c[1:3] for c in charts.BAND_COLORS)  # blue tones
    assert charts.PERIOD_DASHES == {dd.PERIODS[2025]: [6, 4], dd.PERIODS[2026]: [1, 0]}


def test_fan_chart_has_one_legend_with_fixed_colors() -> None:
    fan, dec = dd.read_case("wind")
    fan, dec = dd.select_days(fan, *dd.DEFAULT_RANGE), dd.select_days(dec, *dd.DEFAULT_RANGE)
    spec = charts.fan_chart(dd.band_frame(fan, "cal"),
                            dd.line_frame(fan, dec, "wind", "cal", with_median=False),
                            None).to_dict()
    assert legend_fields(spec) == {"series"}
    scale = spec["layer"][-1]["encoding"]["color"]["scale"]
    colors = dict(zip(scale["domain"], scale["range"], strict=True))
    assert colors[dd.REALIZED] == "#000000"
    assert colors[dd.ARM_NAMES["median_uncal"]] == "#737373"
    assert colors[dd.ARM_NAMES["tau_cal"]] == "#238b45"
    assert [colors[b] for b in dict.fromkeys(dd.band_frame(fan, "cal")["band"])] == \
        charts.BAND_COLORS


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


def test_totals_chart_uses_plain_names_with_technical_tooltip() -> None:
    totals = dd.decision_totals_long(pd.read_csv(dd.ROOT / dd.DECISION_TOTALS))
    sel = totals[(totals["family"] == "lightgbm") & (totals["case"] == "wind")
                 & (totals["track"] == "B")]
    spec = charts.totals_chart(sel).to_dict()
    enc = spec["encoding"]
    assert enc["y"]["sort"] == [dd.ARM_NAMES[a] for a in dd.ARM_ORDER]
    colors = dict(zip(enc["color"]["scale"]["domain"], enc["color"]["scale"]["range"],
                      strict=True))
    assert colors[dd.ARM_NAMES["tau_cal"]] == "#238b45"
    assert colors[dd.ARM_NAMES["median_uncal"]] == "#737373"
    assert any(t.get("field") == "arm" and t.get("title") == "technical name"
               for t in enc["tooltip"])
    assert legend_fields(spec) == {"period"}


# ---------------------------------------------------------------- ordering and windows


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


# ---------------------------------------------------------------- worked example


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


# ---------------------------------------------------------------- what-if


@pytest.mark.parametrize("case", ["wind", "solar"])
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
    at = open_app("cost")
    assert any("saved total of tau_cal" in s.value for s in at.success)
    assert any(dd.WHATIF_LABEL in w.value for w in at.warning)
    at.segmented_control(key="cs_case").set_value("solar").run()
    at.slider(key="cs_whatif_tau").set_value(0.3).run()
    assert not at.exception
    assert any("saved total of tau_uncal" in s.value for s in at.success)
    assert not at.error


def test_posthoc_expander_is_closed_and_labelled() -> None:
    at = open_app("cost")
    exp = [e for e in at.expander
           if e.label == "Details: post-hoc diagnostics (not pre-registered)"]
    assert len(exp) == 1
    assert exp[0].proto.expanded is False
    csvs, pngs = dd.posthoc_files()
    assert csvs and pngs
    assert all(set(pd.read_csv(dd.ROOT / p)["label"]) == {dd.POSTHOC_LABEL} for p in csvs)


# ---------------------------------------------------------------- read-only guard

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
for page in sys.argv[2:]:
    at.switch_page(page).run()
    errors += [e.value for e in at.exception]
    if page.endswith("1_One_hour_step_by_step.py"):
        at.segmented_control(key="oh_case").set_value("solar").run()
        at.button(key="oh_worked_button").click().run()
    if page.endswith("2_Reliability.py"):
        at.segmented_control(key="rl_case").set_value("solar").run()
    if page.endswith("3_Cost_saving.py"):
        at.segmented_control(key="cs_case").set_value("solar").run()
        at.slider(key="cs_whatif_tau").set_value(0.3).run()
    errors += [e.value for e in at.exception]
print(json.dumps({"errors": errors, "modules": sorted(sys.modules), "opened": opened}))
"""


def write_access(mode: str | None, flags: int) -> bool:
    if mode is not None:
        return any(ch in mode for ch in "wax+")
    bits = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
    return bool(flags & bits)


@pytest.fixture(scope="module")
def probe() -> dict:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
    out = subprocess.run([sys.executable, "-c", PROBE, str(ROOT), *PAGES.values()], cwd=ROOT,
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
