"""A copy without data/ (a clone or an unpacked zip): the steps stop with a short message."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def run(tmp_path: Path, statements: str) -> subprocess.CompletedProcess[str]:
    """Python in an empty working directory, with the project code importable."""
    code = f"import runpy, sys; sys.path.insert(0, {str(ROOT)!r}); {statements}"
    return subprocess.run([sys.executable, "-X", "utf8", "-c", code], cwd=tmp_path, check=False,
                          capture_output=True, encoding="utf-8", timeout=120)


@pytest.mark.parametrize("module", ["src.models.run_baselines", "src.decision.simulate",
                                    "src.features.periods"])
def test_step_without_data_explains_what_is_missing(tmp_path: Path, module: str) -> None:
    gaps = tmp_path / "reports" / "data_audit"
    gaps.mkdir(parents=True)
    (gaps / "weather_known_gaps.csv").write_bytes(
        (ROOT / "reports" / "data_audit" / "weather_known_gaps.csv").read_bytes())
    r = run(tmp_path, f"sys.argv = ['x']; runpy.run_module({module!r}, run_name='__main__')")
    assert r.returncode == 1
    assert "Not found: " in r.stderr and "README.md" in r.stderr, r.stderr
    assert "Traceback" not in r.stderr


def test_other_errors_keep_their_traceback(tmp_path: Path) -> None:
    for code in ("open('reports/none.csv')", "raise ValueError('x')", "raise FileNotFoundError"):
        r = run(tmp_path, f"import src; {code}")
        assert r.returncode == 1 and "Traceback" in r.stderr and "Not found: " not in r.stderr
