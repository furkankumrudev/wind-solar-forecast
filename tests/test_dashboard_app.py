"""Read-only dashboard (app/ and src/app/; D-52, D-53).

AppTest: the entry page and the three views open without an exception, carry the disclaimer
and the footer, limit the day range, show the worked example and the what-if check.
Matches: the worked example of reports/presentation/worked_example.csv equals the same hour of
the exported hourly files, and the tau-hat rule of the what-if, recomputed from the exported
hourly files, equals the saved yearly totals of tau_cal (wind) and tau_uncal (solar).
Read-only guard: app/ and src/app/ load no LightGBM, no model code and no run_test, even
indirectly; running every view opens no file for writing in the repository and reads data
only under reports/ (and the git HEAD for the commit id).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from src.app import dashboard_data as dd
from tests.test_dashboard_data import imported_modules, is_forbidden

ROOT = Path(__file__).resolve().parents[1]
UI_DIR = ROOT / "app"
ENTRY = UI_DIR / "streamlit_app.py"
PAGES = {"hourly": "pages/1_Hourly_forecast.py",
         "calibration": "pages/2_Calibration_and_reliability.py",
         "cost": "pages/3_Imbalance_cost_and_tau.py"}
TIMEOUT = 120


def open_app(page: str | None = None) -> AppTest:
    at = AppTest.from_file(str(ENTRY), default_timeout=TIMEOUT).run()
    if page is not None:
        at.switch_page(PAGES[page]).run()
    return at


def captions(at: AppTest) -> list[str]:
    return [c.value for c in at.caption]


# ---------------------------------------------------------------- pages open


@pytest.mark.parametrize("page", [None, *PAGES])
def test_pages_open_with_disclaimer_and_footer(page: str | None) -> None:
    at = open_app(page)
    assert not at.exception, [e.value for e in at.exception]
    assert at.info[0].value == dd.DISCLAIMER
    text = captions(at)
    assert dd.OPEN_METEO in text
    assert any(c.startswith("Code version (git commit): `") for c in text), text
    assert any(e.label.startswith("Hourly data sources") for e in at.expander)


def test_entry_links_views_and_states_scope() -> None:
    at = open_app()
    assert len(at.page_link) == 3
    body = "\n".join(m.value for m in at.markdown)
    assert dd.NO_HOURLY_2026 in body
    for label in (*dd.PERIODS.values(), dd.POSTHOC_LABEL, dd.WORKED_LABEL, dd.WHATIF_LABEL):
        assert label in body


def test_all_dashboard_paths_are_under_reports() -> None:
    paths = [v for v in vars(dd).values() if isinstance(v, Path) and v != dd.ROOT]
    paths += [p for v in vars(dd).values() if isinstance(v, dict) for p in v.values()
              if isinstance(p, Path)]
    paths += [dd.hourly_path(k, c) for k in ("fan", "decision") for c in dd.CASES]
    assert len(paths) >= 15
    assert all(p.as_posix().startswith("reports/") for p in paths), paths


# ---------------------------------------------------------------- hourly view


def test_hourly_default_range() -> None:
    at = open_app("hourly")
    assert at.date_input(key="hf_range").value == dd.DEFAULT_RANGE
    _, dec = dd.read_case("wind")
    expected = dd.select_days(dec, *dd.DEFAULT_RANGE)
    options = at.select_slider(key="hf_hour").options
    assert options == [dd.hour_text(ts) for ts in expected.index]
    assert options[0] == "2025-08-01 00:00"
    assert not at.warning
    missing = dd.days_without_hours(dec, *dd.DEFAULT_RANGE)  # weather gap days (D-26)
    if missing:
        assert any(c.startswith(f"{len(missing)} day(s) of the range have no evaluated hours")
                   for c in captions(at))


def test_limit_range() -> None:
    assert dd.limit_range(date(2025, 1, 1), date(2025, 1, 31)) == (
        date(2025, 1, 1), date(2025, 1, 31), False)
    assert dd.limit_range(date(2025, 1, 1), date(2025, 2, 1)) == (
        date(2025, 1, 1), date(2025, 1, 31), True)
    assert dd.limit_range(date(2025, 3, 5), date(2025, 3, 1)) == (
        date(2025, 3, 1), date(2025, 3, 5), False)


def test_hourly_range_is_cut_to_31_days() -> None:
    at = open_app("hourly")
    at.date_input(key="hf_range").set_value((date(2025, 1, 1), date(2025, 3, 31))).run()
    assert not at.exception
    assert any("limited to 31 days" in w.value for w in at.warning)
    options = at.select_slider(key="hf_hour").options
    assert options[0] == "2025-01-01 00:00"
    assert options[-1] <= "2025-01-31 23:00"
    assert len(options) <= dd.MAX_DAYS * 24


def test_solar_shows_uncalibrated_only() -> None:
    at = open_app("hourly")
    at.segmented_control(key="hf_case").set_value("solar").run()
    assert not at.exception
    assert dd.SOLAR_CAL_NOTE in captions(at)
    assert "hf_kind" not in [w.key for w in at.segmented_control]
    assert any("uncalibrated quantiles" in c for c in captions(at))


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


def test_worked_example_button() -> None:
    at = open_app("hourly")
    at.segmented_control(key="hf_case").set_value("solar").run()
    at.button(key="hf_worked_button").click().run()
    assert not at.exception
    assert at.segmented_control(key="hf_case").value == "wind"
    assert at.segmented_control(key="hf_kind").value == "cal"
    assert at.select_slider(key="hf_hour").value == "2025-08-01 02:00"
    assert [s.value for s in at.success] == [f"All {len(dd.WORKED_ITEMS)} values match."]
    assert any(dd.WORKED_LABEL in c for c in captions(at))
    tables = [d.value for d in at.dataframe if "worked_example_csv" in d.value.columns]
    assert len(tables) == 1
    assert tables[0]["match"].all() and len(tables[0]) == len(dd.WORKED_ITEMS)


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
    at.segmented_control(key="ic_whatif_case").set_value("solar").run()
    at.slider(key="ic_whatif_tau").set_value(0.3).run()
    assert not at.exception
    assert any("saved total of tau_uncal" in s.value for s in at.success)
    assert not at.error


def test_posthoc_expander_is_closed_and_labelled() -> None:
    at = open_app("cost")
    exp = [e for e in at.expander if e.label == "Post-hoc diagnostics (not pre-registered)"]
    assert len(exp) == 1
    assert exp[0].proto.expanded is False
    csvs, pngs = dd.posthoc_files()
    assert csvs and pngs
    assert all(set(pd.read_csv(dd.ROOT / p)["label"]) == {dd.POSTHOC_LABEL} for p in csvs)


# ---------------------------------------------------------------- read-only guard

PROBE = r"""
import json, os, sys
from datetime import date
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

at = AppTest.from_file(str(root / "app" / "streamlit_app.py"), default_timeout=120).run()
errors = [e.value for e in at.exception]
for page in sys.argv[2:]:
    at.switch_page(page).run()
    errors += [e.value for e in at.exception]
    if page.endswith("1_Hourly_forecast.py"):
        at.button(key="hf_worked_button").click().run()
        at.segmented_control(key="hf_case").set_value("solar").run()
    if page.endswith("3_Imbalance_cost_and_tau.py"):
        at.segmented_control(key="ic_whatif_case").set_value("solar").run()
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
    assert {"src.app.dashboard_data", "src.app.dashboard_charts", "streamlit"} <= modules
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
    assert all(p.startswith(("reports/", ".git/")) for p in data), data
    for case in ("wind", "solar"):  # positive control: the hook sees the files read
        assert dd.hourly_path("fan", case).as_posix() in data
    assert dd.WORKED_EXAMPLE.as_posix() in data
