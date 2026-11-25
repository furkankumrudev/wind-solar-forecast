"""LightGBM quantile models on the validation year 2025 (tracks A long and B), compared with the
baselines and the linear quantile regression on the same hours (D-47). No network.

Usage:
    python -m src.models.run_lightgbm

The test year 2026 is not read (D-38); tuning does not read 2025 either (src/models/
lightgbm_quantile.py). Training rows and end of training as in run_linear_quantile. Outputs:
reports/models/lightgbm/ (comparison with baselines and linear models, tuning grid, chosen
settings and trees per level, reliability, crossing, run times; CSV and PNG).
"""

from __future__ import annotations

import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from src.data import eda
from src.evaluation import reliability as rel
from src.features import build_features as bf
from src.models import baselines as bl
from src.models import lightgbm_quantile as lq
from src.models import run_baselines as rb
from src.models import run_linear_quantile as rl

OUT_DIR = Path("reports/models/lightgbm")
TRACKS = ("A", "B")
PARAMS_PATH = OUT_DIR / "chosen_params.csv"
LABELS = {"linear_qr_A": "linear QR, A long", "linear_qr_B": "linear QR, B",
          "lightgbm_A": "LightGBM, A long", "lightgbm_B": "LightGBM, B"}


def training_rows(table: pd.DataFrame, case: str, track: str, train_end: pd.Timestamp
                  ) -> pd.DataFrame:
    ok = rl.track_rows(table, case, track)
    return table[ok & table["target_norm"].notna() & (table.index < train_end)]


def load_params(case: str, track: str, path: Path = PARAMS_PATH
                ) -> tuple[dict[str, float], dict[float, int]]:
    """Chosen setting and trees per level written by this script."""
    r = pd.read_csv(path).set_index(["case", "track"]).loc[(case, track)]
    params = {"learning_rate": float(r["learning_rate"]), "num_leaves": int(r["num_leaves"]),
              "min_data_in_leaf": int(r["min_data_in_leaf"])}
    return params, {tau: int(r[f"trees_{tau}"]) for tau in bl.QUANTILES}


def fit_track(table: pd.DataFrame, case: str, track: str, train_end: pd.Timestamp,
              val_hours: pd.DatetimeIndex) -> dict[str, object]:
    cols = rl.columns(case, track)
    train = training_rows(table, case, track, train_end)
    t0 = time.perf_counter()
    grid, params, trees = lq.tune(train, cols, lq.INNER_MONTHS[track])
    t1 = time.perf_counter()
    models = lq.fit_quantiles(train, cols, params, trees)
    t2 = time.perf_counter()
    val = table.reindex(val_hours)
    val = val[rl.track_rows(val, case, track)]
    raw = lq.predict_raw(val, models, cols)
    key = {"case": case, "track": track}
    chosen = {**key, **params, **{f"trees_{tau}": n for tau, n in trees.items()}}
    summary = {**key, "features": len(cols), "training_rows": len(train),
               "training_start": str(train.index.min()), "training_end_exclusive": str(train_end),
               "inner_val_start": grid["inner_val_start"].iloc[0],
               "inner_train_rows": int(grid["inner_train_rows"].iloc[0]),
               "inner_val_rows": int(grid["inner_val_rows"].iloc[0]),
               "settings_tried": len(grid), "tuning_seconds": round(t1 - t0, 1),
               "final_fit_seconds": round(t2 - t1, 1),
               "crossing_share_before_sort": rel.crossing_share(raw)}
    return {"q_norm": lq.sorted_quantiles(raw), "q_raw": raw, "tuning": grid.assign(**key),
            "chosen": chosen, "summary": summary}


def run_case(table: pd.DataFrame, base: dict[str, object], case: str) -> dict[str, pd.DataFrame]:
    linear = rl.run_case(table, base, case)  # baselines and linear models on their common hours
    fits = {t: fit_track(table, case, t, base["train_end"], base["ev"]) for t in TRACKS}
    lin = linear["comparison"]
    val = table.reindex(base["ev"])
    common = base["ev"]
    for t in rl.TRACKS:  # the hours of the linear comparison
        common = common[rl.track_rows(val, case, t).reindex(common).to_numpy()]
    for f in fits.values():
        if not common.isin(f["q_norm"].index).all():
            raise ValueError(f"{case}: LightGBM has no forecast for some evaluated hours")
    if (lin["hours"] != len(common)).any():
        raise ValueError(f"{case}: hours differ from the linear comparison")
    y, cy = base["y"].reindex(common), base["cy"].reindex(common)
    best = lin[lin["method"] == lin["best_baseline"].iloc[0]].iloc[0]
    rows, rel_rows = [], []
    for t, f in fits.items():
        q = f["q_norm"].reindex(common).mul(cy, axis=0)
        r = rel.reliability(y, q)
        m = {"case": case, "method": f"lightgbm_{t}", **rb.metrics(y, q[0.5], q, cy),
             "reliability_mad": rel.mean_abs_deviation(r),
             "crossing_share_before_sort": rel.crossing_share(f["q_raw"].reindex(common))}
        m["mae_share_of_mean"] = m["mae_mwh"] / y.mean()
        m["best_baseline"] = best["method"]
        m["pinball_skill_vs_best_baseline"] = 1 - m["pinball_mwh"] / best["pinball_mwh"]
        m["mean_target_mwh"] = y.mean()
        rows.append(m)
        rel_rows.append(r.assign(case=case, method=f"lightgbm_{t}"))
    comparison = pd.concat([lin, pd.DataFrame(rows)], ignore_index=True)
    reliability = pd.concat([linear["reliability"], *rel_rows], ignore_index=True)
    return {"comparison": comparison, "reliability": reliability,
            "tuning": pd.concat([f["tuning"] for f in fits.values()], ignore_index=True),
            "chosen_params": pd.DataFrame([f["chosen"] for f in fits.values()]),
            "summary": pd.DataFrame([f["summary"] for f in fits.values()])}


# ---------------------------------------------------------------- figures

METHODS = [*rb.BASELINES, "linear_qr_A", "linear_qr_B", "lightgbm_A", "lightgbm_B"]


def pinball_plot(m: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for ax, (case, g) in zip(axes, m.groupby("case", sort=False), strict=True):
        g = g.set_index("method").loc[METHODS[::-1]]
        colors = [eda.SERIES[2] if i.startswith("lightgbm") else eda.SERIES[1]
                  if i.startswith("linear") else eda.SERIES[0] for i in g.index]
        ax.barh(g.index, g["pinball_mwh"], color=colors, height=0.5)
        for i, v in enumerate(g["pinball_mwh"]):
            ax.annotate(f"{v:,.0f}", (v, i), xytext=(4, 0), textcoords="offset points",
                        va="center", fontsize=8, color=eda.INK_2)
        eda.style(ax, f"{case}: pinball loss, validation 2025", "Pinball loss (MWh)", "")
        ax.set_xlim(0, g["pinball_mwh"].max() * 1.15)
    handles = [plt.Rectangle((0, 0), 1, 1, color=eda.SERIES[i]) for i in range(3)]
    fig.legend(handles, ["baseline", "linear quantile regression", "LightGBM"], frameon=False,
               fontsize=8, ncol=3, loc="lower center")
    eda.save(fig, "pinball_by_method.png", OUT_DIR, rect=(0, 0.07, 1, 1))


def reliability_plot(r: pd.DataFrame) -> None:
    models = list(LABELS)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    for ax, (case, g) in zip(axes, r.groupby("case", sort=False), strict=True):
        ax.axhline(0, color=eda.INK_2, linewidth=1, linestyle="--")
        for i, method in enumerate(models):
            s = g[g["method"] == method]
            ax.plot(s["level"], s["deviation"], color=eda.SERIES[i], linewidth=2, marker="o",
                    markersize=3, label=LABELS[method])
        eda.style(ax, f"{case}: observed share minus level, validation 2025", "Nominal level",
                  "Deviation")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=8, ncol=4, loc="lower center")
    eda.save(fig, "reliability.png", OUT_DIR, rect=(0, 0.07, 1, 1))


# ---------------------------------------------------------------- main


def main() -> int:
    t0 = time.perf_counter()
    master, runs, gap_days = bf.load_inputs()
    out: dict[str, list[pd.DataFrame]] = {}
    for case in bf.CASES:
        table = bf.build(master, case, runs, gap_days)
        base = rb.baseline_forecasts(master, case, gap_days)
        for key, t in run_case(table, base, case).items():
            out.setdefault(key, []).append(t)
    tables = {k: pd.concat(v, ignore_index=True) for k, v in out.items()}
    tables["summary"]["total_script_seconds"] = round(time.perf_counter() - t0, 1)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for key, t in tables.items():
        t.to_csv(OUT_DIR / f"{key}.csv", index=False, float_format="%.6g")
    pinball_plot(tables["comparison"])
    reliability_plot(tables["reliability"])
    with pd.option_context("display.width", 260, "display.max_columns", 30):
        print(tables["summary"].T.to_string())
        print(tables["chosen_params"].iloc[:, :5].to_string(index=False))
        cols = ["case", "method", "hours", "mae_mwh", "rmse_mwh", "pinball_mwh", "coverage_80",
                "width_80_mwh", "coverage_90", "width_90_mwh", "reliability_mad",
                "crossing_share_before_sort", "pinball_skill_vs_best_baseline"]
        print(tables["comparison"][cols].to_string(index=False, float_format=lambda v: f"{v:.4f}"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
