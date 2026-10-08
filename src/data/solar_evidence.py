"""Evidence on the solar series rt-gen, uevm and kgup. Evidence only: no target is chosen here.

Usage:
    python -m src.data.solar_evidence

Input: data/processed/hourly_master.parquet. Daytime rule: provisional D-20 (10 percent of the
monthly peak of the rt-gen hourly profile, `audit_kgup_eak.daytime_mask`).
Output: reports/data_audit/solar/*.csv and solar_monthly.png.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.data.audit_kgup_eak import daytime_mask
from src.data.build_master import OUT_PATH as MASTER_PATH

OUT_DIR = Path("reports/data_audit/solar")
SWITCH = "2025-03"  # month from which kgup solar looked like uevm (DATA_NOTES section 8.3)
SERIES = {"sun_rt": "rt-gen", "sun_uevm": "uevm", "kgup_sun": "kgup"}
# Default categorical slots 1 to 3 (dataviz reference palette, light mode).
COLORS = {"sun_rt": "#2a78d6", "sun_uevm": "#eb6834", "kgup_sun": "#1baf7a"}


def daytime(df: pd.DataFrame) -> pd.DataFrame:
    return df.loc[daytime_mask(df["sun_rt"]), list(SERIES)]


def nearest(kgup: float, rt: float, uevm: float) -> str | None:
    """Which reference mean is closer to the kgup mean; None if any of the three is missing."""
    if pd.isna(kgup) or pd.isna(rt) or pd.isna(uevm):
        return None
    return "rt-gen" if abs(kgup - rt) <= abs(kgup - uevm) else "uevm"


def monthly(day: pd.DataFrame) -> pd.DataFrame:
    """Daytime mean and peak per month and the ratios between series."""
    g = day.groupby(day.index.strftime("%Y-%m"))
    out = pd.concat([g.mean().add_prefix("mean_"), g.max().add_prefix("peak_")], axis=1)
    out.insert(0, "daytime_hours", g.size())
    for stat in ("mean", "peak"):
        out[f"{stat}_uevm_over_rt"] = out[f"{stat}_sun_uevm"] / out[f"{stat}_sun_rt"]
        out[f"{stat}_kgup_over_uevm"] = out[f"{stat}_kgup_sun"] / out[f"{stat}_sun_uevm"]
        out[f"{stat}_kgup_over_rt"] = out[f"{stat}_kgup_sun"] / out[f"{stat}_sun_rt"]
    out["nearest_to_kgup_by_mean"] = [
        nearest(k, r, u) for k, r, u in
        zip(out["mean_kgup_sun"], out["mean_sun_rt"], out["mean_sun_uevm"], strict=True)
    ]
    out.index.name = "month"
    return out.reset_index()


def period_comparison(day: pd.DataFrame, switch: str = SWITCH) -> pd.DataFrame:
    """Before and from `switch`: MAE and mean difference of kgup against rt-gen and uevm."""
    rows = []
    month = day.index.strftime("%Y-%m")
    for period, mask in ((f"before {switch}", month < switch), (f"from {switch}", month >= switch)):
        for ref in ("sun_rt", "sun_uevm"):
            both = day.loc[mask, ["kgup_sun", ref]].dropna()
            diff = both["kgup_sun"] - both[ref]
            rows.append({
                "period": period, "reference": SERIES[ref], "hours": len(both),
                "months": both.index.strftime("%Y-%m").nunique(),
                "corr": both["kgup_sun"].corr(both[ref]),
                "mae": diff.abs().mean(), "mean_diff": diff.mean(),
                "mean_ref": both[ref].mean(), "mean_kgup": both["kgup_sun"].mean(),
                "ratio_of_means": both["kgup_sun"].mean() / both[ref].mean(),
            })
    return pd.DataFrame(rows)


def gap_months(df: pd.DataFrame, start: str = "2023-01", end: str = "2024-02") -> pd.DataFrame:
    """Per month around the 2023-10..12 gap: hours with kgup and eak solar present."""
    d = df.loc[start:end]
    g = d.groupby(d.index.strftime("%Y-%m"))
    out = pd.DataFrame({
        "hours": g.size(),
        "kgup_sun_present_hours": g["kgup_sun"].count(),
        "eak_sun_present_hours": g["eak_sun"].count(),
        "sun_rt_mean": g["sun_rt"].mean(), "sun_uevm_mean": g["sun_uevm"].mean(),
    })
    out.index.name = "month"
    return out.reset_index()


def daily(df: pd.DataFrame, month: str = "2026-05") -> pd.DataFrame:
    """Daily daytime mean and max of the three series in one month, with ratios."""
    day = daytime(df)
    day = day[day.index.strftime("%Y-%m") == month]
    g = day.groupby(day.index.strftime("%Y-%m-%d"))
    out = pd.concat([g.mean().add_prefix("mean_"), g.max().add_prefix("max_")], axis=1)
    out["mean_kgup_over_uevm"] = out["mean_kgup_sun"] / out["mean_sun_uevm"]
    out["mean_kgup_over_rt"] = out["mean_kgup_sun"] / out["mean_sun_rt"]
    out.index.name = "day"
    return out.reset_index()


def plot(table: pd.DataFrame, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    x = pd.PeriodIndex(table["month"], freq="M").to_timestamp()
    fig, (top, bottom) = plt.subplots(2, 1, figsize=(11, 7), sharex=True,
                                      gridspec_kw={"height_ratios": [3, 2]})
    for col, name in SERIES.items():
        top.plot(x, table[f"mean_{col}"], color=COLORS[col], lw=2, label=name)
    top.set_ylabel("Daytime mean (MWh per hour, unit not verified)")
    top.set_title("Monthly daytime mean solar generation: rt-gen, uevm, kgup")
    top.legend(frameon=False, loc="upper left")

    for col, name, color in (("mean_kgup_over_uevm", "kgup / uevm", COLORS["sun_uevm"]),
                             ("mean_kgup_over_rt", "kgup / rt-gen", COLORS["sun_rt"])):
        bottom.plot(x, table[col], color=color, lw=2, marker="o", ms=4, label=name)
    bottom.axhline(1, color="#52514e", lw=1, ls=":")
    bottom.set_ylabel("Ratio of daytime means")
    bottom.legend(frameon=False, loc="upper left")
    for ax in (top, bottom):
        ax.axvline(pd.Timestamp(f"{SWITCH}-01"), color="#52514e", lw=1, ls="--")
        ax.grid(axis="y", color="#e6e5e1", lw=0.8)
        ax.spines[["top", "right"]].set_visible(False)
    top.annotate(f"{SWITCH}", (pd.Timestamp(f"{SWITCH}-01"), top.get_ylim()[1]),
                 xytext=(4, -12), textcoords="offset points", color="#52514e", fontsize=9)
    fig.text(0.01, 0.005, "Daytime: hours with monthly rt-gen profile >= 10% of its peak "
             "(provisional, D-20). kgup solar missing before 2023 and in 2023-10..12.",
             fontsize=8, color="#52514e")
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    fig.savefig(path, dpi=130)
    plt.close(fig)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.read_parquet(MASTER_PATH)
    day = daytime(df)
    tables = {
        "solar_daytime_monthly": monthly(day),
        "kgup_period_comparison": period_comparison(day),
        "solar_gap_2023": gap_months(df),
        "solar_daily_2026-05": daily(df),
    }
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        for name, table in tables.items():
            table.to_csv(OUT_DIR / f"{name}.csv", index=False, float_format="%.4f")
            print(f"\n== {name}\n{table.to_string(index=False, float_format='%.3f')}")
    plot(tables["solar_daytime_monthly"], OUT_DIR / "solar_monthly.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
