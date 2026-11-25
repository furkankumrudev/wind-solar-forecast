"""Tests for src.decision.costs (synthetic prices and forecasts)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data.fetch_epias import TZ
from src.decision import costs as dc
from src.models import baselines as bl

LEVELS = list(bl.QUANTILES)


def prices(n: int, seed: int = 0) -> tuple[pd.Series, ...]:
    idx = pd.date_range("2025-01-01", periods=n, freq="h", tz=TZ)
    rng = np.random.default_rng(seed)
    ptf = pd.Series(rng.uniform(0, 3400, n), index=idx)
    smf = pd.Series(rng.uniform(0, 3400, n), index=idx)
    ptf[:5] = 0.0  # hours with zero prices (all costs zero)
    smf[:5] = 0.0
    p_pos = 0.97 * np.minimum(ptf, smf)
    p_neg = 1.03 * np.maximum(ptf, smf)
    return ptf, p_pos, p_neg


def test_cost_matches_definition_and_pinball_identity() -> None:
    ptf, p_pos, p_neg = prices(500)
    rng = np.random.default_rng(1)
    y = pd.Series(rng.uniform(0, 10000, 500), index=ptf.index)
    b = pd.Series(rng.uniform(0, 10000, 500), index=ptf.index)
    cost = dc.imbalance_cost(y, b, ptf, p_pos, p_neg)
    c_short, c_surplus = dc.unit_costs(ptf, p_pos, p_neg)
    manual = np.where(y > b, (y - b) * (ptf - p_pos), (b - y) * (p_neg - ptf))
    assert np.allclose(cost, manual)
    total = c_short + c_surplus
    ok = total != 0
    via = total * dc.pinball(y - b, c_surplus / total)
    assert np.allclose(cost[ok], via[ok])
    assert (cost[~ok] == 0).all() and (~ok).sum() == 5
    assert (cost >= -1e-6).all()  # costs are never negative under the 0.97 / 1.03 rule


def test_tau_rules_for_nonpositive_costs() -> None:
    idx = pd.RangeIndex(4)
    s = pd.Series([1.0, 0.0, 2.0, 0.0], index=idx)
    e = pd.Series([3.0, 1.0, -1.0, 0.0], index=idx)
    tau, flag = dc.tau_from_costs(s, e)
    assert np.allclose(tau, [0.25, dc.TAU_MIN, dc.TAU_MAX, dc.TAU_BOTH_NONPOSITIVE])
    assert list(flag) == ["ok", "surplus_nonpositive", "short_nonpositive", "both_nonpositive"]


def test_tau_window_ends_on_d_minus_2_and_holds_30_days() -> None:
    idx = pd.date_range("2024-11-01", "2025-03-31 23:00", freq="h", tz=TZ)
    s = pd.Series(np.random.default_rng(2).uniform(0, 100, len(idx)), index=idx)
    day = pd.Timestamp("2025-02-15", tz=TZ)
    hours = bl.delivery_hours(pd.DatetimeIndex([day]))
    means = dc.window_means(s, hours)
    for h in (0, 9, 10, 23):  # window D-31 to D-2 at the same hour
        sel = s[(s.index.hour == h) & (s.index >= day - pd.Timedelta(days=31))
                & (s.index < day - pd.Timedelta(days=1))]
        assert len(sel) == 30
        assert np.isclose(means.iloc[h], sel.mean())
    poisoned = s.copy()
    poisoned[poisoned.index >= day - pd.Timedelta(days=1)] = 1e9  # D-1 and later
    pd.testing.assert_series_equal(means, dc.window_means(poisoned, hours))
    early = bl.delivery_hours(pd.DatetimeIndex([pd.Timestamp("2024-12-01", tz=TZ)]))
    assert dc.window_means(s, early).isna().all()  # fewer than 30 days before D-1


def test_quantile_at_interpolates_and_clips() -> None:
    idx = pd.date_range("2025-01-01", periods=5, freq="h", tz=TZ)
    q = pd.DataFrame(np.tile(np.arange(len(LEVELS), dtype=float) * 10, (5, 1)), index=idx,
                     columns=LEVELS)
    tau = pd.Series([0.05, 0.5, 0.525, 0.01, 0.99], index=idx)
    bid, clipped = dc.quantile_at(q, tau)
    assert np.allclose(bid, [0.0, 90.0, 95.0, 0.0, 180.0])
    assert list(clipped) == [False, False, False, True, True]
