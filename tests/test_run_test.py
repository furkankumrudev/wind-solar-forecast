"""Tests for src.evaluation.run_test (reading rule, frozen windows, period settings)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data.fetch_epias import TZ
from src.evaluation import run_test as rt
from src.models import baselines as bl
from src.models import calibration as cm


def test_reading_rule_and_fragile_label() -> None:
    assert rt.category(0.01, 0.2) == "supported"
    assert rt.category(-0.2, -0.01) == "contradicted"
    assert rt.category(-0.01, 0.2) == "no clear difference"
    one = {"days": 10, "diff_tl": -1.0, "diff_tl_ci_low": -2.0, "diff_tl_ci_high": -0.5,
           "reduction": 0.05, "reduction_ci_low": 0.01, "reduction_ci_high": 0.09}
    seven = {**one, "reduction_ci_low": -0.01}
    s = pd.DataFrame([one, seven], index=pd.Index([1, 7], name="block_days"))
    row = rt._comparison_row("lightgbm", "wind", "B", "tau_cal_vs_median_uncal", s)
    assert row["role"] == "primary"
    assert (row["category_1d"], row["category_7d"], row["fragile"]) == (
        "supported", "no clear difference", True)


def test_roles_follow_the_test_plan() -> None:
    assert rt.role("lightgbm", "wind", "B", "tau_cal_vs_tau_uncal") == "secondary_1_calibration"
    assert rt.role("lightgbm", "wind", "B", "B_vs_A") == "secondary_2_weather"
    assert rt.role("lightgbm", "solar", "A", "tau_cal_vs_median_uncal") == "secondary_3_solar"
    assert rt.role("linear", "wind", "B", "tau_cal_vs_median_uncal") == "secondary_4_linear"
    assert rt.role("lightgbm", "wind", "A", "tau_cal_vs_median_uncal") == "additional"


def test_frozen_windows_match_2025_choices_and_rolling_equals_shifts() -> None:
    assert rt.check_frozen()["matches_2025_choice"].all()
    idx = pd.date_range("2024-01-01", "2025-06-30 23:00", freq="h", tz=TZ)
    res = pd.DataFrame(np.random.default_rng(3).normal(0, 0.1, (len(idx), len(bl.QUANTILES))),
                       index=idx, columns=list(bl.QUANTILES))
    days = pd.date_range("2025-05-01", "2025-05-10", freq="D", tz=TZ)
    a, _ = rt.frozen_shifts(res, days, "wind", "rolling", 60, 1)
    b, _ = cm.shifts(res, days, cm.window_end(days, "wind"), 60, 1)
    pd.testing.assert_frame_equal(a, b)
    _, n = rt.frozen_shifts(res, days, "solar", "seasonal", 0, 0)
    assert (n == 91).all()


def test_validation_period_reads_no_2026_data() -> None:
    v = rt.PERIODS["validation"]
    assert not v.test and v.last_day == "2025-12-31"
    assert v.prices[1] == pd.Timestamp("2026-01-01", tz=TZ)
    t = rt.PERIODS["test"]
    assert t.days == (pd.Timestamp("2026-01-01", tz=TZ), pd.Timestamp("2026-09-30", tz=TZ))
