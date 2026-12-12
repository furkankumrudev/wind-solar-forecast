from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.data.fetch_epias import TZ
from src.decision import worked_example as we


def gap_file(tmp_path: Path, day: str, kind: str = "d2_12z") -> Path:
    path = tmp_path / "gaps.csv"
    pd.DataFrame({"kind": [kind], "delivery_day": [day], "permanent": [True]}).to_csv(
        path, index=False)
    return path


def test_check_hour_stops_on_main_run_gap_day(tmp_path: Path) -> None:
    hour = pd.Timestamp("2025-08-01 02:00", tz=TZ)
    with pytest.raises(SystemExit, match="gap day"):
        we.check_hour(hour, gap_file(tmp_path, "2025-08-01"))
    we.check_hour(hour, gap_file(tmp_path, "2025-08-01", kind="d1_00z"))  # not the main run
    we.check_hour(hour, gap_file(tmp_path, "2025-08-02"))


def test_check_hour_stops_outside_validation_year(tmp_path: Path) -> None:
    path = gap_file(tmp_path, "2025-08-06")
    for hour in ("2024-12-31 23:00", "2026-01-01 00:00"):
        with pytest.raises(SystemExit, match="validation year"):
            we.check_hour(pd.Timestamp(hour, tz=TZ), path)


def test_window_and_bracket() -> None:
    days = we.window_days(pd.Timestamp("2025-08-01 02:00", tz=TZ))
    assert len(days) == 30
    assert (days[0].strftime("%Y-%m-%d"), days[-1].strftime("%Y-%m-%d")) == (
        "2025-07-01", "2025-07-30")
    levels = np.round(np.arange(0.05, 0.951, 0.05), 2)
    lo, hi, w = we.bracket(levels, 0.386)
    assert (lo, hi) == (0.35, 0.40) and w == pytest.approx(0.72)
    assert we.bracket(levels, 0.01)[:2] == (0.05, 0.10)  # clipped to the lowest level
