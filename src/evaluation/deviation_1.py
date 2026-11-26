"""Deviation 1 of docs/TEST_PLAN.md: solver status of the linear quantile regression in the
test retraining. No network.

Usage:
    python -m src.evaluation.deviation_1

In the test run (pre-registered) the interior-point solver of the linear quantile regression
stopped at its limit of 100 iterations without reaching its tolerance for some levels of
some models (DATA_NOTES 25). This script
    1. refits every linear model of the test run (main retraining and the refits of the
       sensitivity analyses) with the pre-registered limit 100 and reports the solver status
       per model and level: levels not converged, relative duality gap gap / (1 + |objective|)
       (converged when <= 1e-8), iterations, non-finite results;
    2. refits the models with levels not converged at the limit 100 with the limit 500
       (Deviation 1, as instructed by the student). A model that converged at the limit 100
       stopped before 100 iterations, so a larger limit gives the same fit; it is not refit;
    3. recomputes the affected results (linear QR wind A long and B: calibration, decision,
       comparisons of secondary hypothesis 4) with the limit 500 only if every refit is
       finite; otherwise no result of the limit 500 is reported (status.csv);
    4. solves every level not converged at the limit 100 also with an exact LP solver (HiGHS,
       quantile_regression.fit_exact) as a reference: relative excess of the check loss of the
       interior-point fit and the differences of its predictions on the rows it forecasts.
The rerun with the limit 100 must reproduce reports/test/test_2026/ (checked). The
pre-registered result stays the official result. Outputs: reports/test/deviation_1/ (CSV).
These outputs were produced on 2026-11-26 with the solver before the safeguards of D-51
(commit 9aefcd6). With the current solver the affected levels stop at the stall (status
"stalled") with the coefficients of the limit 100 (reports/test/code_safety/solver_stall.csv),
so a rerun of this script gives the limit-100 fits also for the limit 500. D-50 is closed
without a corrected result.
"""

from __future__ import annotations

import time

import numpy as np
import pandas as pd

from src.decision import costs as dc
from src.decision import sensitivity as ds
from src.decision import simulate as sim
from src.evaluation import run_test as rt
from src.features import build_features as bf
from src.features.info_set import MAIN_RUN
from src.models import calibration as cm
from src.models import quantile_regression as qr
from src.models import run_baselines as rb
from src.models import run_linear_quantile as rl

OUT_DIR = rt.OUT_DIR / "deviation_1"
PRE_DIR = rt.PERIODS["test"].out
LIMIT_PRE, LIMIT_DEV = 100, 500
FAMILY = "linear"
# (name, weather run, case, daytime share, tracks): every linear refit of the test run
CONFIGS = [("main", MAIN_RUN, "wind", 0.10, ("A", "B")),
           ("main", MAIN_RUN, "solar", 0.10, ("A", "B")),
           ("weather_run D-1 00 UTC", ds.SENSITIVITY_RUN, "wind", 0.10, ("B",)),
           ("weather_run D-1 00 UTC", ds.SENSITIVITY_RUN, "solar", 0.10, ("B",)),
           ("daytime_share 5%", MAIN_RUN, "solar", 0.05, ("A", "B")),
           ("daytime_share 20%", MAIN_RUN, "solar", 0.20, ("A", "B"))]
LABEL = {LIMIT_PRE: "pre-registered (limit 100)", LIMIT_DEV: "Deviation 1 (limit 500)"}


# ---------------------------------------------------------------- solver status


def convergence(info: pd.DataFrame) -> pd.DataFrame:
    """Per track: models, models with a level not converged, levels not converged, levels
    non-finite, largest relative gap (NaN if a level is non-finite), largest finite relative
    gap and largest number of iterations."""
    rows = []
    for track, g in info.groupby("track", sort=False):
        bad = g[~g["all_converged"].astype(bool)]
        nonfinite = int(g["levels_nonfinite"].sum())
        rows.append({"track": track, "models": len(g), "models_not_converged": len(bad),
                     "levels_fitted": 19 * len(g),
                     "levels_not_converged": int(g["levels_not_converged"].sum()),
                     "levels_nonfinite": nonfinite,
                     "max_relative_gap": float(g["max_relative_gap"].max())
                     if nonfinite == 0 else float("nan"),
                     "max_relative_gap_finite_levels": float(
                         g["max_relative_gap_finite_levels"].max()),
                     "max_iterations": int(g["max_iterations"].max()),
                     "blocks_not_converged": " ".join(bad["block"].astype(str)),
                     "fixed_model_converged": bool(g.loc[g["block"] == "fixed",
                                                         "all_converged"].iloc[0])})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- results of linear wind


def track_comparison(ha: pd.DataFrame, hb: pd.DataFrame) -> pd.DataFrame:
    """Track B against track A long in every arm on common hours (as simulate)."""
    common = ha.index.intersection(hb.index)
    da, db = sim.daily_costs(ha.loc[common]), sim.daily_costs(hb.loc[common])
    return pd.DataFrame([{"family": FAMILY, "case": "wind", "arm": arm, "hours": len(common),
                          "cost_A_tl": da[arm].sum(), "cost_B_tl": db[arm].sum(),
                          **sim.paired_bootstrap(db[arm], da[arm], k)}
                         for arm in sim.ARMS for k in sim.BLOCK_DAYS])


def wind_results(fc: dict, p: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Decision and comparisons of linear QR wind A long and B."""
    y = fc["y"]
    tau_hat, _, _ = dc.estimate_tau(p["c_short"], p["c_surplus"], y.index)
    hours, totals, boots = {}, [], []
    for (family, track), m in fc["models"].items():
        h, _ = sim.simulate(y, {"uncal": m["uncal"], "cal": m["cal"]}, p, tau_hat)
        hours[track] = h
        key = {"family": family, "case": "wind", "track": track}
        totals.append(sim.totals(h).assign(**key))
        boots.append(sim.bootstrap(h).assign(**key))
    boot = pd.concat(boots, ignore_index=True)
    mc = track_comparison(hours["A"], hours["B"])
    q, _, _ = rt.quality(fc, "wind")
    quality = pd.DataFrame(q)
    return {"totals": pd.concat(totals, ignore_index=True), "bootstrap": boot,
            "model_comparison": mc, "comparisons": rt.comparisons(boot, mc),
            "forecast_quality": quality[quality["method"].str.startswith(FAMILY)]}


SPECS = {"comparisons": (["role", "family", "case", "track", "comparison"],
                         ["reduction", "reduction_ci_low_1d", "reduction_ci_high_1d",
                          "reduction_ci_low_7d", "reduction_ci_high_7d", "diff_tl",
                          "category_1d", "category_7d", "fragile"]),
         "totals": (["family", "case", "track", "arm"],
                    ["total_cost_tl", "reduction_vs_median_uncal", "hours_bid_set_to_zero"]),
         "model_comparison": (["family", "case", "arm", "block_days"],
                              ["cost_A_tl", "cost_B_tl", "reduction", "reduction_ci_low",
                               "reduction_ci_high"]),
         "forecast_quality": (["case", "method"],
                              ["pinball_mwh", "mae_mwh", "coverage_80", "coverage_90",
                               "width_80_mwh", "reliability_mad"])}


def side_by_side(res: dict[int, dict[str, pd.DataFrame]]) -> dict[str, pd.DataFrame]:
    """Pre-registered result (saved file) next to the reruns (limit 100, and 500 if valid)."""
    out = {}
    for name, (keys, vals) in SPECS.items():
        mine = res[LIMIT_PRE][name][keys + vals]
        pre = pd.read_csv(PRE_DIR / f"{name}.csv").merge(mine[keys], on=keys)[keys + vals]
        t = pre.rename(columns={v: f"{v}_preregistered" for v in vals})
        for limit, r in res.items():
            t = t.merge(r[name][keys + vals].rename(
                columns={v: f"{v}_limit{limit}" for v in vals}), on=keys)
        out[f"old_new_{name}"] = t.assign(label="Deviation 1: the pre-registered value is "
                                                "the official result")
    return out


def check(t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Largest difference between the saved pre-registered values and the rerun with the
    limit 100."""
    rows = []
    for name, df in t.items():
        for c in [c for c in df.columns if c.endswith("_preregistered")]:
            base = c[: -len("_preregistered")]
            a, b = df[c], df[f"{base}_limit{LIMIT_PRE}"]
            if pd.api.types.is_numeric_dtype(a) and not pd.api.types.is_bool_dtype(a):
                diff = float((a - b).abs().max())
                rel = float(((a - b).abs() / a.abs().clip(lower=1e-12)).max())
            else:
                diff = rel = float((a.astype(str) != b.astype(str)).sum())
            rows.append({"table": name, "column": base, "max_abs_diff": diff,
                         "max_rel_diff": rel})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- exact reference


def exact_check(master: pd.DataFrame, runs: pd.DataFrame, gaps: set[str], case: str,
                share: float, track: str, info: pd.DataFrame) -> list[dict]:
    """Every level not converged at the limit 100: interior-point fit against HiGHS."""
    period = rt.PERIODS["test"]
    table = bf.build(master, case, runs, gaps, last=period.last_day, daytime_share=share)
    base = rb.baseline_forecasts(master, case, gaps, share, period.days)
    ok = rl.track_rows(table, case, track)
    train = table[ok & table["target_norm"].notna() & (table.index < base["train_end"])]
    before = table[ok & (table.index < base["train_end"])]
    later = table[ok & (table.index >= base["train_end"])]
    folds = {"fixed": (np.ones(len(train), dtype=bool), later)}
    for start, end, mask in cm.block_folds(train.index):
        folds[start.strftime("%Y-%m")] = (
            mask, before[(before.index >= start) & (before.index < end)])
    rows = []
    bad = info[(info["track"] == track) & (info["levels_not_converged"] > 0)]
    for _, r in bad.iterrows():
        mask, pred_rows = folds[str(r["block"])]
        fit_rows = train[mask]
        stats = rl.fit_stats(fit_rows, rl.columns(case, rl.TRACKS[track][0]))
        X, _ = rl.design(fit_rows, stats)
        Xp, _ = rl.design(pred_rows, stats)
        y = fit_rows["target_norm"].to_numpy()
        cap = pred_rows["capacity_target"].to_numpy()
        for tau in (float(v) for v in str(r["levels_not_converged_list"]).split()):
            ip = qr.fit(X, y, tau, max_iter=LIMIT_PRE)
            ex = qr.fit_exact(X, y, tau)
            loss_ip, loss_ex = qr.check_loss(y, X @ ip.coef, tau), qr.check_loss(y, X @ ex, tau)
            d = np.abs(Xp @ ip.coef - Xp @ ex)
            rows.append({"case": case, "track": track, "block": r["block"], "level": tau,
                         "training_rows": len(fit_rows), "predicted_rows": len(pred_rows),
                         "relative_gap_limit100": ip.relative_gap,
                         "check_loss_interior_point": loss_ip, "check_loss_exact": loss_ex,
                         "relative_excess_loss": (loss_ip - loss_ex) / loss_ex,
                         "mean_abs_pred_diff_norm": float(d.mean()),
                         "max_abs_pred_diff_norm": float(d.max()),
                         "mean_abs_pred_diff_mwh": float(np.nanmean(d * cap)),
                         "max_abs_pred_diff_mwh": float(np.nanmax(d * cap))})
    return rows


# ---------------------------------------------------------------- main


def main() -> int:
    t0 = time.perf_counter()
    period = rt.PERIODS["test"]
    p = sim.load_prices(*period.prices)
    p["rate"], _ = sim.eur_rate(p)
    inputs = {run: bf.load_inputs(run=run, test=True) for run in {c[1] for c in CONFIGS}}
    conv, infos, res, exact = [], [], {}, []
    status = []
    for name, run, case, share, tracks in CONFIGS:
        master, runs, gaps = inputs[run]
        key = {"config": name, "case": case}
        fc = rt.forecasts(master, runs, gaps, case, period, share=share, tracks=tracks,
                          families=(FAMILY,), max_iter=LIMIT_PRE)
        info = fc["fit_info"]
        conv.append(convergence(info).assign(limit=LIMIT_PRE, run=LABEL[LIMIT_PRE], **key))
        infos.append(info.assign(limit=LIMIT_PRE, run=LABEL[LIMIT_PRE], **key))
        if (name, case) == ("main", "wind"):
            res[LIMIT_PRE] = wind_results(fc, p)
        refit = tuple(t for t in tracks
                      if (info.loc[info["track"] == t, "levels_not_converged"] > 0).any())
        print(f"limit {LIMIT_PRE}, {name}, {case}: refit {refit}, "
              f"{time.perf_counter() - t0:.0f} s", flush=True)
        for t in refit:
            exact += exact_check(master, runs, gaps, case, share, t, info)
        print(f"exact reference, {name}, {case}: {time.perf_counter() - t0:.0f} s", flush=True)
        if not refit:
            continue
        fc5 = rt.forecasts(master, runs, gaps, case, period, share=share, tracks=refit,
                           families=(FAMILY,), max_iter=LIMIT_DEV)
        info5 = fc5["fit_info"]
        conv.append(convergence(info5).assign(limit=LIMIT_DEV, run=LABEL[LIMIT_DEV], **key))
        infos.append(info5.assign(limit=LIMIT_DEV, run=LABEL[LIMIT_DEV], **key))
        nonfinite = int(info5["levels_nonfinite"].sum())
        status.append({**key, "tracks_refit": " ".join(refit), "levels_nonfinite": nonfinite,
                       "result_limit500_reported": nonfinite == 0})
        if (name, case) == ("main", "wind") and nonfinite == 0:
            models = {**fc["models"], **fc5["models"]}
            if not fc5["common"].equals(fc["common"]):
                raise ValueError("evaluated hours differ between the limits")
            res[LIMIT_DEV] = wind_results({**fc, "models": models}, p)
        print(f"limit {LIMIT_DEV}, {name}, {case}: non-finite levels {nonfinite}, "
              f"{time.perf_counter() - t0:.0f} s", flush=True)
    first = ["limit", "run", "config", "case"]
    tables = {k: pd.concat(v, ignore_index=True) for k, v in
              (("convergence", conv), ("convergence_models", infos))}
    for k in tables:
        tables[k] = tables[k][first + [c for c in tables[k].columns if c not in first]]
    tables["status"] = pd.DataFrame(status)
    tables["exact_reference"] = pd.DataFrame(exact)
    tables.update(side_by_side(res))
    tables["check_limit100_vs_preregistered"] = check(
        {k: v for k, v in tables.items() if k.startswith("old_new_")})
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DIR.glob("*.csv"):  # outputs of an earlier run of this script
        old.unlink()
    for key, t in tables.items():
        t.to_csv(OUT_DIR / f"{key}.csv", index=False, float_format="%.6g")
    with pd.option_context("display.width", 250, "display.max_columns", 40,
                           "display.max_rows", 200):
        for key in ("convergence", "status", "exact_reference",
                    "check_limit100_vs_preregistered"):
            print(key)
            print(tables[key].to_string(index=False))
    print(f"total seconds: {time.perf_counter() - t0:.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
