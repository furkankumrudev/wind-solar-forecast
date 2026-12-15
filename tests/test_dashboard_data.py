"""Dashboard data of 2025 (src/app/export_dashboard_data.py, D-52, D-53).

Synthetic tests: the decision of each hour equals src/decision/simulate.simulate, the pinball loss
equals run_baselines.pinball, the checks catch crossing, wrong offsets and totals that differ.
Output tests: the committed files in reports/dashboard/ against the manifest, run_info.csv,
forecast_quality.csv and the saved totals (they read only committed files).
Read-only guard: no module under src/app imports LightGBM, model code or run_test, directly or
through the modules it imports; no file of the dashboard (app/) imports them directly.
"""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.app import export_dashboard_data as ex
from src.data.build_master import OUT_PATH as MASTER_PATH
from src.data.fetch_epias import TZ
from src.decision import costs as dc
from src.decision import simulate as sim
from src.models import baselines as bl
from src.models import run_baselines as rb
from src.models.run_calibration import FORECAST_DIR

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "src" / "app"
FORBIDDEN = ("lightgbm", "sklearn", "statsmodels", "src.models", "src.evaluation",
             "src.features", "src.decision.simulate", "src.decision.sensitivity")
FILES = {f"hourly_{kind}_lightgbm_{case}_B_2025.csv": (kind, case)
         for case in ("wind", "solar") for kind in ("fan", "decision")}


# ---------------------------------------------------------------- read-only guard


def imported_modules(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names.update(f"{node.module}.{a.name}" for a in node.names)
    return names


def is_forbidden(name: str) -> bool:
    return any(name == f or name.startswith(f + ".") for f in FORBIDDEN)


def test_app_modules_import_no_model_code_directly() -> None:
    """src/app and the Streamlit pages of app/ (the views are also run in
    tests/test_dashboard_app.py to check what they load indirectly)."""
    modules = sorted(APP_DIR.glob("*.py")) + sorted((ROOT / "app").rglob("*.py"))
    assert any(p.parent.name == "pages" for p in modules)
    bad = {p.name: sorted(n for n in imported_modules(p) if is_forbidden(n)) for p in modules}
    assert not any(bad.values()), bad


def test_app_modules_load_no_model_code_transitively() -> None:
    code = ("import sys, importlib, pathlib\n"
            "for p in sorted(pathlib.Path('src/app').glob('*.py')):\n"
            "    importlib.import_module('src.app.' + p.stem if p.stem != '__init__' "
            "else 'src.app')\n"
            "print('\\n'.join(sorted(sys.modules)))\n")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                         text=True, check=True).stdout.split()
    assert "src.app.export_dashboard_data" in out
    assert [m for m in out if is_forbidden(m)] == []


def test_guard_detects_model_code_behind_simulate() -> None:
    """Negative control: simulate imports run_calibration and through it LightGBM, which is why
    src/app does not import simulate."""
    code = "import sys, src.decision.simulate\nprint('\\n'.join(sorted(sys.modules)))\n"
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                         text=True, check=True).stdout.split()
    assert {"lightgbm", "src.models.run_calibration", "src.models.run_lightgbm"} <= set(out)


# ---------------------------------------------------------------- same logic as the pipeline


def test_constants_match_pipeline() -> None:
    assert ex.ARMS == sim.ARMS
    assert ex.MASTER_PATH == MASTER_PATH
    assert ex.FORECAST_DIR == FORECAST_DIR
    assert ex.TZ == TZ
    assert ex.PRICE_START == sim.PRICE_START and ex.PRICE_END == sim.TEST_START
    assert set(ex.CASES["wind"]["arms"]) == set(sim.ARMS)
    assert ex.CASES["solar"]["arms"] == ("median_uncal", "tau_uncal")


def synthetic(days: int = 50, seed: int = 7) -> tuple[pd.Series, dict, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2025-01-01", periods=days * 24, freq="h", tz=TZ)
    ptf = pd.Series(rng.uniform(0, 3000, len(idx)), index=idx).round(2)
    ptf.iloc[::37] = 0.0
    pos = (0.97 * np.minimum(ptf, ptf + rng.normal(0, 400, len(idx)))).round(4)
    neg = (1.03 * np.maximum(ptf, ptf + rng.normal(0, 400, len(idx)))).round(4)
    neg.iloc[::53] = ptf.iloc[::53] - 5  # c_short negative in some hours
    p = pd.DataFrame({"ptf": ptf, "imb_price_pos": pos, "imb_price_neg": neg})
    p["c_short"], p["c_surplus"] = dc.unit_costs(p["ptf"], p["imb_price_pos"],
                                                 p["imb_price_neg"])
    p["rate"], p["system_status"], p["ptf_eur"], p["smf"] = 40.0, "x", ptf / 40, ptf
    hours = idx[idx >= idx[0] + pd.Timedelta(days=35)]
    levels = list(bl.QUANTILES)
    base = rng.uniform(-200, 4000, (len(hours), len(levels)))
    q = {k: pd.DataFrame(np.sort(base + off, axis=1), index=hours, columns=levels)
         for k, off in (("uncal", 0.0), ("cal", 150.0))}
    y = pd.Series(rng.uniform(0, 5000, len(hours)), index=hours)
    return y, q, p


def test_decide_equals_simulate() -> None:
    y, q, p = synthetic()
    tau_hat, _, _ = dc.estimate_tau(p["c_short"], p["c_surplus"], y.index)
    assert tau_hat.notna().all()
    ref, _ = sim.simulate(y, q, p, tau_hat)
    for case, spec in ex.CASES.items():
        h = ex.decide(y, {k: q[k] for k in spec["kinds"]}, p, tau_hat, spec["arms"])
        for arm in spec["arms"]:
            assert np.array_equal(h[f"bid_{arm}"], ref[f"bid_{arm}"]), (case, arm)
            assert np.array_equal(h[f"cost_{arm}"], ref[f"cost_{arm}"]), (case, arm)
        assert np.array_equal(h["tau_star"], ref["tau_oracle"])
        assert np.array_equal(h["tau_hat"], ref["tau_hat"])
        assert (h[["bid_" + a for a in spec["arms"]]] >= 0).all().all()


def test_decide_raises_on_non_finite_input() -> None:
    y, q, p = synthetic(days=40)
    tau_hat, _, _ = dc.estimate_tau(p["c_short"], p["c_surplus"], y.index)
    bad = q["uncal"].copy()
    bad.iloc[3, 4] = np.nan
    with pytest.raises(ValueError, match="forecasts"):
        ex.decide(y, {"uncal": bad}, p, tau_hat, ("median_uncal",))
    with pytest.raises(ValueError, match="estimated tau"):
        ex.decide(y, {"uncal": q["uncal"]}, p, tau_hat.iloc[1:], ("median_uncal",))


def test_pinball_equals_run_baselines() -> None:
    y, q, _ = synthetic(days=40)
    assert ex.pinball_mwh(y, q["uncal"]) == pytest.approx(rb.pinball(y, q["uncal"]),
                                                          rel=1e-12)


def test_check_helpers() -> None:
    q = pd.DataFrame([[1.0, 2.0, 3.0], [1.0, 3.0, 2.0], [2.0, 2.0, 2.0]],
                     columns=[0.05, 0.5, 0.95])
    assert ex.crossing_hours(q) == 1
    assert ex.same_at_saved_precision(326.0294, 326.029)
    assert not ex.same_at_saved_precision(326.0306, 326.029)
    assert ex.same_at_saved_precision(2703331234.5, 2.70333e9)
    assert not ex.same_at_saved_precision(2703336000.0, 2.70333e9)
    local = pd.date_range("2025-03-01", periods=3, freq="h", tz=TZ)
    assert ex.offsets_ok(local)
    assert not ex.offsets_ok(local.tz_convert("UTC"))
    assert not ex.offsets_ok(local.tz_localize(None))


def test_round_trip_keeps_offset_and_values() -> None:
    y, q, _ = synthetic(days=40)
    t = ex.parse_back(ex.to_csv_bytes(ex.fan_table(y, y * 0 + 9000.0, {"uncal": q["uncal"]})))
    assert (t.index == y.index).all()
    assert t["time"].str.endswith("+03:00").all()
    assert (t["label"] == ex.LABEL).all()
    assert np.abs(ex.quantile_frame(t, "uncal").to_numpy() - q["uncal"].to_numpy()).max() \
        <= 0.0005 + 1e-9


# ---------------------------------------------------------------- committed outputs


@pytest.fixture(scope="module")
def outputs() -> dict[str, pd.DataFrame]:
    return {name: ex.parse_back((ROOT / ex.OUT_DIR / name).read_bytes()) for name in FILES}


@pytest.fixture(scope="module")
def manifest() -> pd.DataFrame:
    return pd.read_csv(ROOT / ex.OUT_DIR / "manifest.csv").set_index("file")


def test_manifest_matches_files(manifest: pd.DataFrame, outputs: dict) -> None:
    assert sorted(manifest.index) == sorted(FILES)
    for name, t in outputs.items():
        m = manifest.loc[name]
        assert ex.sha256_lf(ROOT / ex.OUT_DIR / name) == m["sha256_lf"]
        assert (m["rows"], m["columns"]) == (len(t), t.shape[1])
        assert (m["label"], m["period"], m["command"]) == (ex.LABEL, ex.PERIOD, ex.COMMAND)
        assert m["source_paths"].startswith(ex.forecast_path(FILES[name][1]).as_posix())
        assert len(m["source_sha256"].split(";")) == len(m["source_paths"].split(";"))


@pytest.mark.parametrize("name", sorted(FILES))
def test_label_rows_and_time(name: str, outputs: dict) -> None:
    t, case = outputs[name], FILES[name][1]
    assert (t["label"] == ex.LABEL).all()
    assert len(t) == ex.expected_hours(case, ROOT / ex.RUN_INFO)
    assert t["time"].str.endswith("+03:00").all()
    assert t.index.is_unique and t.index.is_monotonic_increasing
    assert set(t.index.year) == {2025}


@pytest.mark.parametrize("case", ["wind", "solar"])
def test_fan_no_crossing_and_pinball(case: str, outputs: dict) -> None:
    t = outputs[f"hourly_fan_lightgbm_{case}_B_2025.csv"]
    quality = pd.read_csv(ROOT / ex.QUALITY)
    kinds = ex.CASES[case]["kinds"]
    assert bool([c for c in t.columns if c.startswith("cal_")]) == ("cal" in kinds)
    for kind in kinds:
        q = ex.quantile_frame(t, kind)
        assert list(q.columns) == list(bl.QUANTILES)
        assert ex.crossing_hours(q) == 0
        saved = quality[(quality["case"] == case)
                        & (quality["method"] == f"lightgbm_B_{kind}")]["pinball_mwh_2025"]
        assert ex.same_at_saved_precision(ex.pinball_mwh(t["y_mwh"], q), saved.iloc[0])


@pytest.mark.parametrize("case", ["wind", "solar"])
def test_decision_totals_match_saved(case: str, outputs: dict) -> None:
    t = outputs[f"hourly_decision_lightgbm_{case}_B_2025.csv"]
    arms = ex.CASES[case]["arms"]
    assert sorted(c[5:] for c in t.columns if c.startswith("cost_")) == sorted(arms)
    for path in ex.TOTALS[case]:
        ref = pd.read_csv(ROOT / path)
        ref = ref[(ref["family"] == "lightgbm") & (ref["case"] == case) & (ref["track"] == "B")]
        for arm in arms:
            r = ref[ref["arm"] == arm].iloc[0]
            assert int(r["hours"]) == len(t)
            assert ex.same_at_saved_precision(t[f"cost_{arm}"].sum(), r["total_cost_tl"]), \
                (path, arm)
