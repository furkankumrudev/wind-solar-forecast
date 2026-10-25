"""Tests for src.models.run_baselines (metrics and the untouched test year)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data.fetch_epias import TZ
from src.models import baselines as bl
from src.models import run_baselines as rb


def test_pinball_known_value() -> None:
    y = pd.Series([10.0, 0.0])
    q = pd.DataFrame({0.1: [8.0, 2.0], 0.9: [12.0, 4.0]})
    # hour 1: 0.1*2 and (1-0.9)*2; hour 2 (over-forecast): (1-0.1)*2 and (1-0.9)*4
    assert np.isclose(rb.pinball(y, q), (0.2 + 0.2 + 1.8 + 0.4) / 4)


def test_metrics_coverage_and_width() -> None:
    y = pd.Series([1.0, 5.0])
    q = pd.DataFrame({lv: [0.0 + lv * 4, 0.0 + lv * 4] for lv in bl.QUANTILES})
    m = rb.metrics(y, pd.Series([2.0, 2.0]), q, pd.Series([10.0, 10.0]))
    assert m["coverage_80"] == 0.5 and np.isclose(m["width_80_mwh"], 3.2)
    assert np.isclose(m["mae_mwh"], 2.0) and np.isclose(m["mae_norm"], 0.2)


def test_validation_results_do_not_depend_on_test_year() -> None:
    idx = pd.date_range("2020-01-01", "2026-02-28 23:00", freq="h", tz=TZ)
    rng = np.random.default_rng(2)
    day = np.clip(np.sin((idx.hour - 6) / 12 * np.pi), 0, None)
    master = pd.DataFrame({"wind_rt": rng.uniform(0, 100, len(idx)),
                           "sun_rt": day * 10 + rng.uniform(0, 1, len(idx)) * day,
                           "sun_uevm": day * 50 + rng.uniform(0, 5, len(idx)) * day}, index=idx)
    gaps = {"2025-08-06"}
    a = rb.run_case(master, "solar", gaps)["metrics"]
    poisoned = master.copy()
    poisoned[poisoned.index >= rb.TEST_START] = 1e9
    b = rb.run_case(poisoned, "solar", gaps)["metrics"]
    pd.testing.assert_frame_equal(a, b)
    assert a["hours"].iloc[0] > 0
