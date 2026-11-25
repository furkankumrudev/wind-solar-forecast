"""Decision simulation on the validation year 2025 (D-43, D-45, D-46). No network.

Usage:
    python -m src.models.run_calibration   # writes the forecasts read here
    python -m src.decision.simulate

Models: wind and solar, tracks A long and B (linear quantile regression). Forecasts in MWh from
data/interim/calibration/ (uncalibrated, and calibrated with the cross-fit window chosen by
the rule of D-41). Prices from the master table, read from 2024-11-01 (for the tau window of
early 2025) to 2025-12-31; the test year 2026 is not read (D-38). Arms per hour:
    median_uncal: median of the uncalibrated distribution;
    tau_uncal:    uncalibrated quantile at the estimated tau;
    tau_cal:      calibrated quantile at the estimated tau;
    oracle_cal:   calibrated quantile at the tau of the realized costs of the hour (upper bound);
    median_cal:   median of the calibrated distribution (additional information).
Estimated tau: 30-day means of c_short and c_surplus at the same hour, window ending on D-2.
Costs (src/decision/costs.py) in TL, and in EUR with the daily rate ptf / ptf_eur. Differences
against median_uncal (and tau_cal against tau_uncal) with a paired bootstrap over delivery days
(1000 resamples, fixed seed). Results are validation results (D-45).
Outputs: reports/decision/ (CSV and PNG).
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.data import eda
from src.data.build_master import OUT_PATH as MASTER_PATH
from src.data.fetch_epias import TZ
from src.decision import costs as dc
from src.models import baselines as bl
from src.models.run_calibration import FORECAST_DIR

OUT_DIR = Path("reports/decision")
PRICE_START = pd.Timestamp("2024-11-01", tz=TZ)
TEST_START = pd.Timestamp("2026-01-01", tz=TZ)
MODELS = [("wind", "A"), ("wind", "B"), ("solar", "A"), ("solar", "B")]
LABELS = {"A": "A long", "B": "B"}
ARMS = {"median_uncal": ("uncal", "median"), "tau_uncal": ("uncal", "tau_hat"),
        "tau_cal": ("cal", "tau_hat"), "oracle_cal": ("cal", "tau_oracle"),
        "median_cal": ("cal", "median")}
REFERENCE = "median_uncal"
PAIRS = [(a, REFERENCE) for a in ARMS if a != REFERENCE] + [("tau_cal", "tau_uncal")]
BOOTSTRAP = 1000
SEED = 20251125


# ---------------------------------------------------------------- inputs


def load_prices() -> pd.DataFrame:
    m = pd.read_parquet(MASTER_PATH)
    m = m[(m.index >= PRICE_START) & (m.index < TEST_START)]  # 2026 is not read (D-38)
    p = m[["ptf", "ptf_eur", "smf", "imb_price_pos", "imb_price_neg", "system_status"]].copy()
    p["c_short"], p["c_surplus"] = dc.unit_costs(p["ptf"], p["imb_price_pos"], p["imb_price_neg"])
    return p


def eur_rate(p: pd.DataFrame) -> tuple[pd.Series, float]:
    """Daily TL per EUR: median of ptf / ptf_eur over the hours with ptf_eur >= 1 (ptf_eur has
    two decimals, so the ratio is distorted at lower prices), and the largest relative spread
    of that hourly ratio within a day."""
    r = (p["ptf"] / p["ptf_eur"]).where(p["ptf_eur"] >= 1)
    g = r.groupby(r.index.normalize())
    spread = float(((g.max() - g.min()) / g.median()).max())
    return pd.Series(g.median().reindex(p.index.normalize()).to_numpy(), index=p.index), spread


def load_forecasts(case: str, track: str) -> tuple[pd.Series, pd.DataFrame, pd.DataFrame, dict]:
    f = pd.read_parquet(FORECAST_DIR / f"{case}_{track}.parquet")
    levels = list(bl.QUANTILES)
    q = {k: f[[f"{k}_{lv}" for lv in levels]].set_axis(levels, axis=1) for k in ("uncal", "cal")}
    meta = {"window_days": int(f["cal_window_days"].iloc[0]),
            "pool_hours": int(f["cal_pool_hours"].iloc[0])}
    return f["y_mwh"], q["uncal"], q["cal"], meta


# ---------------------------------------------------------------- one model


def simulate(y: pd.Series, q: dict[str, pd.DataFrame], p: pd.DataFrame, tau_hat: pd.Series
             ) -> tuple[pd.DataFrame, dict[str, float]]:
    """Hourly bids and costs of every arm, and the checks of the cost identity."""
    p = p.reindex(y.index)
    tau_oracle, oracle_flag = dc.tau_from_costs(p["c_surplus"], p["c_short"])
    taus = {"median": pd.Series(0.5, index=y.index), "tau_hat": tau_hat.reindex(y.index),
            "tau_oracle": tau_oracle}
    h = pd.DataFrame({"y_mwh": y, "ptf": p["ptf"], "rate": p["rate"],
                      "system_status": p["system_status"], "tau_hat": taus["tau_hat"],
                      "tau_oracle": tau_oracle, "oracle_flag": oracle_flag})
    total = p["c_short"] + p["c_surplus"]
    defined = total != 0
    exact = (p["c_surplus"] / total).where(defined)
    checks = {"hours_cost_sum_zero": int((~defined).sum())}
    for arm, (dist, level) in ARMS.items():
        bid, clipped = dc.quantile_at(q[dist], taus[level])
        cost = dc.imbalance_cost(y, bid, p["ptf"], p["imb_price_pos"], p["imb_price_neg"])
        h[f"bid_{arm}"], h[f"clipped_{arm}"], h[f"cost_{arm}"] = bid, clipped, cost
        via_pinball = total * dc.pinball(y - bid, exact)
        checks[f"max_abs_diff_identity_{arm}"] = float((cost - via_pinball)[defined].abs().max())
        checks[f"max_abs_cost_where_sum_zero_{arm}"] = float(cost[~defined].abs().max()) \
            if (~defined).any() else 0.0
    return h, checks


def totals(h: pd.DataFrame) -> pd.DataFrame:
    rows = []
    revenue_ptf = float((h["ptf"] * h["y_mwh"]).sum())
    ref = h[f"cost_{REFERENCE}"].sum()
    for arm in ARMS:
        c = h[f"cost_{arm}"]
        rows.append({"arm": arm, "hours": len(h), "total_cost_tl": c.sum(),
                     "total_cost_eur": (c / h["rate"]).sum(),
                     "cost_per_mwh_tl": c.sum() / h["y_mwh"].sum(),
                     "cost_share_of_ptf_revenue": c.sum() / revenue_ptf,
                     "diff_vs_median_uncal_tl": c.sum() - ref,
                     "reduction_vs_median_uncal": 1 - c.sum() / ref,
                     "share_hours_tau_clipped": float(h[f"clipped_{arm}"].mean()),
                     "hours_negative_bid": int((h[f"bid_{arm}"] < 0).sum())})
    return pd.DataFrame(rows)


def bootstrap(h: pd.DataFrame, n: int = BOOTSTRAP, seed: int = SEED) -> pd.DataFrame:
    """Paired bootstrap over delivery days: the same resampled days for every arm."""
    daily = h[[f"cost_{a}" for a in ARMS]].groupby(h.index.normalize()).sum()
    daily.columns = list(ARMS)
    idx = np.random.default_rng(seed).integers(0, len(daily), (n, len(daily)))
    rows = []
    for a, b in PAIRS:
        ta, tb = daily[a].to_numpy()[idx].sum(axis=1), daily[b].to_numpy()[idx].sum(axis=1)
        diff, red = ta - tb, 1 - ta / tb
        rows.append({"arm": a, "against": b, "days": len(daily), "resamples": n,
                     "diff_tl": daily[a].sum() - daily[b].sum(),
                     "diff_tl_ci_low": np.percentile(diff, 2.5),
                     "diff_tl_ci_high": np.percentile(diff, 97.5),
                     "reduction": 1 - daily[a].sum() / daily[b].sum(),
                     "reduction_ci_low": np.percentile(red, 2.5),
                     "reduction_ci_high": np.percentile(red, 97.5)})
    return pd.DataFrame(rows)


def breakdown(h: pd.DataFrame, by: pd.Series, name: str) -> pd.DataFrame:
    rows = []
    for key, g in h.groupby(by):
        ref = g[f"cost_{REFERENCE}"].sum()
        for arm in ARMS:
            c = g[f"cost_{arm}"].sum()
            rows.append({name: key, "arm": arm, "hours": len(g), "total_cost_tl": c,
                         "diff_vs_median_uncal_tl": c - ref,
                         "reduction_vs_median_uncal": 1 - c / ref if ref != 0 else np.nan})
    return pd.DataFrame(rows)


def price_counts(h: pd.DataFrame, p: pd.DataFrame) -> dict[str, int]:
    p = p.reindex(h.index)
    out = {f"hours_{c}_nonpositive": int((p[c] <= 0).sum())
           for c in ("ptf", "smf", "imb_price_pos", "imb_price_neg")}
    out["hours_c_short_nonpositive"] = int((p["c_short"] <= 0).sum())
    out["hours_c_surplus_nonpositive"] = int((p["c_surplus"] <= 0).sum())
    return out


# ---------------------------------------------------------------- figures


def reduction_plot(b: pd.DataFrame) -> None:
    arms = [a for a in ARMS if a != REFERENCE]
    fig, axes = plt.subplots(1, len(MODELS), figsize=(16, 3.8), sharex=True)
    for ax, (case, track) in zip(axes, MODELS, strict=True):
        g = b[(b["case"] == case) & (b["track"] == track) & (b["against"] == REFERENCE)]
        g = g.set_index("arm").loc[arms[::-1]]
        y = np.arange(len(g))
        err = np.vstack([g["reduction"] - g["reduction_ci_low"],
                         g["reduction_ci_high"] - g["reduction"]]) * 100
        ax.barh(y, g["reduction"] * 100, color=eda.SERIES[0], height=0.5)
        ax.errorbar(g["reduction"] * 100, y, xerr=err, fmt="none", ecolor=eda.INK, capsize=3,
                    linewidth=1)
        ax.axvline(0, color=eda.INK_2, linewidth=1)
        ax.set_yticks(y, g.index)
        eda.style(ax, f"{case}, {LABELS[track]}", "Cost reduction vs median_uncal (%)", "")
    fig.suptitle("Imbalance cost reduction against the uncalibrated median bid, validation 2025 "
                 "(bars: 95% paired bootstrap interval over days)", color=eda.INK, x=0.01,
                 ha="left", fontsize=11)
    eda.save(fig, "cost_reduction.png", OUT_DIR)


def monthly_plot(mo: pd.DataFrame) -> None:
    arms = ["tau_uncal", "tau_cal", "oracle_cal"]
    fig, axes = plt.subplots(1, len(MODELS), figsize=(16, 4), sharey=True)
    for ax, (case, track) in zip(axes, MODELS, strict=True):
        g = mo[(mo["case"] == case) & (mo["track"] == track)]
        for i, arm in enumerate(arms):
            s = g[g["arm"] == arm]
            ax.plot(s["month"], s["reduction_vs_median_uncal"] * 100, color=eda.SERIES[i],
                    linewidth=2, marker="o", markersize=3, label=arm)
        ax.axhline(0, color=eda.INK_2, linewidth=1)
        ax.set_xticks(range(1, 13))
        eda.style(ax, f"{case}, {LABELS[track]}", "Month of 2025",
                  "Reduction vs median_uncal (%)" if ax is axes[0] else "")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=9, ncol=3, loc="lower center")
    fig.suptitle("Monthly imbalance cost reduction against the uncalibrated median bid, "
                 "validation 2025", color=eda.INK, x=0.01, ha="left", fontsize=11)
    eda.save(fig, "monthly_reduction.png", OUT_DIR, rect=(0, 0.06, 1, 1))


def tau_plot(h: dict[str, pd.DataFrame]) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(15, 3.8))
    w = h["wind"]
    bins = np.linspace(0, 1, 41)
    for i, (col, label) in enumerate([("tau_hat", "estimated tau (30 days to D-2)"),
                                      ("tau_oracle", "oracle tau (realized costs)")]):
        axes[i].hist(w[col], bins=bins, color=eda.SERIES[i])
        eda.style(axes[i], f"{label}, wind hours", "tau", "Hours")
        for lv in (dc.TAU_MIN, dc.TAU_MAX):
            axes[i].axvline(lv, color=eda.INK_2, linewidth=1, linestyle="--")
    for i, col in enumerate(["tau_hat", "tau_oracle"]):
        s = w[col].groupby(w.index.hour).mean()
        axes[2].plot(s.index, s, color=eda.SERIES[i], linewidth=2, marker="o", markersize=3,
                     label=col)
    eda.style(axes[2], "Mean tau by delivery hour, wind hours", "Delivery hour", "Mean tau")
    axes[2].set_ylim(0, 1)
    axes[2].legend(frameon=False, fontsize=8)
    fig.suptitle("Cost ratio tau, validation 2025 (dashed: end levels 0.05 and 0.95)",
                 color=eda.INK, x=0.01, ha="left", fontsize=11)
    eda.save(fig, "tau_distribution.png", OUT_DIR)


# ---------------------------------------------------------------- main


def main() -> int:
    p = load_prices()
    p["rate"], spread = eur_rate(p)
    out: dict[str, list[pd.DataFrame]] = {}
    tau_hours: dict[str, pd.DataFrame] = {}
    check_rows = []
    for case, track in MODELS:
        y, q_uncal, q_cal, meta = load_forecasts(case, track)
        tau_hat, tau_flag, means = dc.estimate_tau(p["c_short"], p["c_surplus"], y.index)
        h, checks = simulate(y, {"uncal": q_uncal, "cal": q_cal}, p, tau_hat)
        key = {"case": case, "track": track}
        t = totals(h).assign(**key, **{f"cal_{k}": v for k, v in meta.items()})
        out.setdefault("totals", []).append(t)
        out.setdefault("bootstrap", []).append(bootstrap(h).assign(**key))
        out.setdefault("monthly", []).append(
            breakdown(h, pd.Series(h.index.month, index=h.index), "month").assign(**key))
        out.setdefault("system_status", []).append(
            breakdown(h, h["system_status"], "system_status").assign(**key))
        check_rows.append({**key, **checks, **price_counts(h, p),
                           "hours": len(h), "hours_tau_hat_missing": int(tau_hat.isna().sum()),
                           **{f"tau_hat_{k}": int(v) for k, v in tau_flag.value_counts().items()},
                           **{f"tau_oracle_{k}": int(v)
                              for k, v in h["oracle_flag"].value_counts().items()},
                           "share_tau_hat_outside_levels": float(
                               ((tau_hat < dc.TAU_MIN) | (tau_hat > dc.TAU_MAX)).mean()),
                           "share_tau_oracle_outside_levels": float(
                               ((h["tau_oracle"] < dc.TAU_MIN)
                                | (h["tau_oracle"] > dc.TAU_MAX)).mean()),
                           "eur_rate_max_relative_spread_within_day": spread,
                           "days_without_eur_rate": int(h["rate"].isna().sum() // 24)})
        if track == "A":
            tau_hours[case] = h.join(means)
    tables = {k: pd.concat(v, ignore_index=True) for k, v in out.items()}
    tables["checks"] = pd.DataFrame(check_rows)
    tables["tau_by_hour"] = pd.concat([
        g.groupby(g.index.hour)[["tau_hat", "tau_oracle", "mean_c_short", "mean_c_surplus"]]
        .mean().rename_axis("hour").reset_index().assign(case=case)
        for case, g in tau_hours.items()], ignore_index=True)
    tables["tau_summary"] = pd.concat([
        g[["tau_hat", "tau_oracle"]].describe(percentiles=[0.05, 0.25, 0.5, 0.75, 0.95])
        .T.rename_axis("tau").reset_index().assign(case=case)
        for case, g in tau_hours.items()], ignore_index=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for key, t in tables.items():
        t.to_csv(OUT_DIR / f"{key}.csv", index=False, float_format="%.6g")
    reduction_plot(tables["bootstrap"])
    monthly_plot(tables["monthly"])
    tau_plot(tau_hours)
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        print(tables["checks"].T.to_string())
        print(tables["totals"].to_string(index=False, float_format=lambda v: f"{v:.4f}"))
        print(tables["bootstrap"].to_string(index=False, float_format=lambda v: f"{v:.4f}"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
