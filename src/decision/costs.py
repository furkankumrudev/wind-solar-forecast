"""Imbalance cost of a day-ahead bid, the cost ratio tau and the bid at tau (D-05, D-23, D-43,
D-46). No network.

Simplified settlement (D-46): the producer sells the national total as a price taker. For a
bid b and realized generation y in one hour, with the delivered prices of that hour:
    revenue = ptf * b + (y - b)^+ * p_pos - (b - y)^+ * p_neg
    cost    = ptf * y - revenue = c_surplus * (y - b)^+ + c_short * (b - y)^+
    c_short = p_neg - ptf,   c_surplus = ptf - p_pos.
If c_short + c_surplus != 0 the cost equals (c_short + c_surplus) * pinball_tau(y - b) with
tau = c_surplus / (c_surplus + c_short), so the best bid is the tau quantile of y.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

TAU_MIN, TAU_MAX = 0.05, 0.95  # end levels of the 19 forecast quantiles (D-34, D-43)
TAU_BOTH_NONPOSITIVE = 0.5  # both costs <= 0: the bid does not matter for the cost sign
TAU_WINDOW_DAYS = 30  # D-23, D-46
TAU_LAG_DAYS = 2  # the window ends on D-2 (D-46)


def unit_costs(ptf: pd.Series, p_pos: pd.Series, p_neg: pd.Series
               ) -> tuple[pd.Series, pd.Series]:
    """Cost per MWh of a shortfall (c_short) and of a surplus (c_surplus)."""
    return p_neg - ptf, ptf - p_pos


def revenue(y: pd.Series, b: pd.Series, ptf: pd.Series, p_pos: pd.Series, p_neg: pd.Series
            ) -> pd.Series:
    surplus = (y - b).clip(lower=0)
    short = (b - y).clip(lower=0)
    return ptf * b + surplus * p_pos - short * p_neg


def imbalance_cost(y: pd.Series, b: pd.Series, ptf: pd.Series, p_pos: pd.Series,
                   p_neg: pd.Series) -> pd.Series:
    """Revenue lost against selling the realized generation at ptf."""
    return ptf * y - revenue(y, b, ptf, p_pos, p_neg)


def pinball(u: pd.Series | np.ndarray, tau: pd.Series | np.ndarray | float):
    return np.maximum(tau * u, (tau - 1) * u)


def tau_from_costs(c_surplus: pd.Series, c_short: pd.Series) -> tuple[pd.Series, pd.Series]:
    """tau = c_surplus / (c_surplus + c_short) where both are positive. Otherwise: c_surplus <= 0
    gives TAU_MIN, c_short <= 0 gives TAU_MAX, both <= 0 gives TAU_BOTH_NONPOSITIVE. Returns
    tau and a flag per hour ('ok', 'surplus_nonpositive', 'short_nonpositive',
    'both_nonpositive')."""
    s_bad, e_bad = c_surplus <= 0, c_short <= 0
    flag = pd.Series("ok", index=c_surplus.index)
    flag[s_bad & ~e_bad] = "surplus_nonpositive"
    flag[e_bad & ~s_bad] = "short_nonpositive"
    flag[s_bad & e_bad] = "both_nonpositive"
    tau = (c_surplus / (c_surplus + c_short)).where(flag == "ok")
    tau[flag == "surplus_nonpositive"] = TAU_MIN
    tau[flag == "short_nonpositive"] = TAU_MAX
    tau[flag == "both_nonpositive"] = TAU_BOTH_NONPOSITIVE
    return tau.astype(float), flag


def window_means(s: pd.Series, hours: pd.DatetimeIndex, window: int = TAU_WINDOW_DAYS,
                 lag: int = TAU_LAG_DAYS) -> pd.Series:
    """Mean of `s` at the same hour of day over the `window` whole days ending on D - lag, for
    every hour of `hours`. NaN unless all `window` days have a value."""
    table = pd.DataFrame({"v": s.to_numpy(), "day": s.index.normalize(), "hour": s.index.hour})
    wide = table.pivot(index="day", columns="hour", values="v")
    full = pd.date_range(wide.index.min(), max(wide.index.max(), hours.normalize().max()),
                         freq="D", tz=wide.index.tz)
    means = wide.reindex(full).rolling(window, min_periods=window).mean().shift(lag)
    stacked = means.stack()
    idx = pd.DatetimeIndex([d + pd.Timedelta(hours=int(h)) for d, h in stacked.index])
    return pd.Series(stacked.to_numpy(), index=idx).reindex(hours)


def estimate_tau(c_short: pd.Series, c_surplus: pd.Series, hours: pd.DatetimeIndex,
                 window: int = TAU_WINDOW_DAYS) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """tau known at the origin: from the `window`-day means of the costs up to D-2 (D-46; 30
    days, other lengths only for the sensitivity analysis)."""
    m_short = window_means(c_short, hours, window)
    m_surplus = window_means(c_surplus, hours, window)
    tau, flag = tau_from_costs(m_surplus, m_short)
    return tau, flag, pd.DataFrame({"mean_c_short": m_short, "mean_c_surplus": m_surplus})


def quantile_at(q: pd.DataFrame, tau: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Bid at level tau by linear interpolation between the sorted quantiles (columns are the
    levels); tau is clipped to [TAU_MIN, TAU_MAX] (D-43). Returns the bid and whether tau was
    clipped."""
    levels = np.asarray(q.columns, dtype=float)
    t = tau.reindex(q.index).to_numpy(dtype=float)
    clipped = (t < levels[0]) | (t > levels[-1])
    t = np.clip(t, levels[0], levels[-1])
    i = np.clip(np.searchsorted(levels, t, side="right") - 1, 0, len(levels) - 2)
    w = (t - levels[i]) / (levels[i + 1] - levels[i])
    v = q.to_numpy(dtype=float)
    rows = np.arange(len(v))
    bid = v[rows, i] + w * (v[rows, i + 1] - v[rows, i])
    return pd.Series(bid, index=q.index), pd.Series(clipped, index=q.index)
