"""Hourly data of the validation year 2025 for the read-only dashboard (D-52, D-53). No network,
no model: nothing is fitted or predicted, and 2026 is not read.

Usage:
    python -m src.app.export_dashboard_data               # checks, then writes
    python -m src.app.export_dashboard_data --check-only  # checks only, writes nothing

Inputs (saved, not committed):
    data/interim/calibration/lightgbm_{wind,solar}_B.parquet: out-of-sample quantiles of 2025
        in MWh written by src/models/run_calibration.py (19 levels, uncalibrated and calibrated)
        with the target y and the target capacity;
    data/processed/hourly_master.parquet: prices from 2024-11-01 to 2025-12-31 (the 30-day tau
        window of early 2025 needs the last months of 2024), as src/decision/simulate.py reads
        them.
Wind, LightGBM B: uncalibrated and calibrated quantiles (rolling 180 days, hours h - 1 to h + 1,
the frozen window of TEST_PLAN section 3) and the five arms of D-43. Solar, LightGBM B:
uncalibrated quantiles and the arms median_uncal and tau_uncal only. The calibrated solar
quantiles of the forecast file use the rolling 60-day window, not the frozen seasonal window
(D-48), and are not read.

Decision of each hour: the functions of src/decision/costs.py in the order of
src/decision/simulate.simulate (estimated tau: 30-day means to D-2; bid: quantile at tau,
interpolated, tau clipped to [0.05, 0.95], bids below zero set to zero; cost in TL). simulate
itself is not imported: it imports src/models/run_calibration.py and through it LightGBM and the
model fitting code. tests/test_dashboard_data.py checks that both give the same bids and costs.

Checks, on the CSV text as it will be written (parsed back), before anything is written:
    rows = the 2025 hours of reports/test/run_info.csv;
    pinball loss of the quantiles = reports/test/forecast_quality.csv (2025);
    quantiles non-decreasing over the 19 levels (nothing is sorted here);
    timestamps with offset +03:00, unique, increasing, all in 2025;
    yearly total cost and hours per arm = reports/test/validation_2025/totals.csv and
    reports/decision/totals.csv (solar also reports/decision/solar_seasonal/totals.csv).
Values are compared at the saved precision: the CSV files of reports/ hold 6 significant digits.
If one check fails, nothing is written and the table of checks shows the difference.

Outputs (reports/dashboard/): hourly_fan_lightgbm_{wind,solar}_B_2025.csv,
hourly_decision_lightgbm_{wind,solar}_B_2025.csv and manifest.csv (source paths and SHA-256,
rows, period, label, command). Every file carries LABEL. The SHA-256 of an output is computed on
the file with LF line endings (git may check it out with CRLF on Windows).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from src.decision import costs as dc

TZ = "Europe/Istanbul"
OFFSET = "+03:00"
YEAR = 2025
PERIOD = "2025 (validation)"
FORECAST_DIR = Path("data/interim/calibration")
MASTER_PATH = Path("data/processed/hourly_master.parquet")
PRICE_START = pd.Timestamp("2024-11-01", tz=TZ)
PRICE_END = pd.Timestamp("2026-01-01", tz=TZ)  # exclusive: 2026 is not read (D-38)
OUT_DIR = Path("reports/dashboard")
RUN_INFO = Path("reports/test/run_info.csv")
QUALITY = Path("reports/test/forecast_quality.csv")
TOTALS = {"wind": (Path("reports/test/validation_2025/totals.csv"),
                   Path("reports/decision/totals.csv")),
          "solar": (Path("reports/test/validation_2025/totals.csv"),
                    Path("reports/decision/totals.csv"),
                    Path("reports/decision/solar_seasonal/totals.csv"))}
FAMILY, TRACK = "lightgbm", "B"
LABEL = "2025 validation; re-derived from saved quantiles and prices; reproduces saved totals"
COMMAND = "python -m src.app.export_dashboard_data"
SIGNIFICANT = 6  # digits of the CSV files in reports/
# arm -> (distribution, tau), as src/decision/simulate.ARMS
ARMS = {"median_uncal": ("uncal", "median"), "tau_uncal": ("uncal", "tau_hat"),
        "tau_cal": ("cal", "tau_hat"), "oracle_cal": ("cal", "tau_oracle"),
        "median_cal": ("cal", "median")}
CASES = {"wind": {"kinds": ("uncal", "cal"),
                  "arms": ("median_uncal", "median_cal", "tau_uncal", "tau_cal", "oracle_cal")},
         "solar": {"kinds": ("uncal",), "arms": ("median_uncal", "tau_uncal")}}
DECIMALS = {"mwh": 3, "price": 4, "tl": 2, "tau": 6}


@dataclass
class Checks:
    rows: list[dict] = field(default_factory=list)

    def add(self, check: str, target: str, expected: object, found: object, ok: bool) -> None:
        self.rows.append({"check": check, "target": target, "expected": expected,
                          "found": found, "ok": bool(ok)})

    @property
    def passed(self) -> bool:
        return all(r["ok"] for r in self.rows)

    def table(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows, columns=["check", "target", "expected", "found", "ok"])


# ---------------------------------------------------------------- helpers


def at_saved_precision(value: float, digits: int = SIGNIFICANT) -> float:
    """`value` as a CSV file of reports/ holds it (float_format %.6g)."""
    return float(f"{value:.{digits}g}")


def same_at_saved_precision(value: float, saved: float, digits: int = SIGNIFICANT) -> bool:
    return at_saved_precision(value, digits) == float(saved)


def levels_of(columns: list[str], kind: str) -> list[str]:
    return [c for c in columns if c.startswith(f"{kind}_") and c[len(kind) + 1:][:1].isdigit()]


def quantile_frame(frame: pd.DataFrame, kind: str) -> pd.DataFrame:
    """Quantile columns `<kind>_<level>` with the levels as float column names."""
    cols = levels_of(list(frame.columns), kind)
    return frame[cols].set_axis([float(c.split("_", 1)[1]) for c in cols], axis=1)


def crossing_hours(q: pd.DataFrame) -> int:
    """Hours where a higher level has a lower value than the level below."""
    return int((np.diff(q.to_numpy(dtype=float), axis=1) < 0).any(axis=1).sum())


def pinball_mwh(y: pd.Series, q: pd.DataFrame) -> float:
    """Mean quantile loss over hours and levels, as src/models/run_baselines.pinball."""
    levels = np.asarray(q.columns, dtype=float)
    u = y.to_numpy(dtype=float)[:, None] - q.to_numpy(dtype=float)
    return float(np.mean(dc.pinball(u, levels)))


def offsets_ok(index: pd.DatetimeIndex) -> bool:
    if index.tz is None:
        return False
    return bool(all(ts.isoformat().endswith(OFFSET) for ts in index))


def require_finite(values: pd.Series | pd.DataFrame, name: str) -> None:
    if not np.isfinite(np.asarray(values, dtype=float)).all():
        raise ValueError(f"non-finite {name}")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def sha256_lf(path: Path) -> str:
    """SHA-256 of a text file with CRLF read as LF."""
    return sha256(path.read_bytes().replace(b"\r\n", b"\n"))


# ---------------------------------------------------------------- inputs


def forecast_path(case: str) -> Path:
    return FORECAST_DIR / f"{FAMILY}_{case}_{TRACK}.parquet"


def load_forecasts(case: str) -> tuple[pd.Series, pd.Series, dict[str, pd.DataFrame]]:
    """Target, target capacity and the quantiles of the kinds of the case; other columns of
    the file are not read."""
    path = forecast_path(case)
    all_cols = pq.read_schema(path).names
    kinds = CASES[case]["kinds"]
    cols = ["y_mwh", "capacity_target"] + [c for k in kinds for c in levels_of(all_cols, k)]
    f = pd.read_parquet(path, columns=cols)
    return f["y_mwh"], f["capacity_target"], {k: quantile_frame(f, k) for k in kinds}


def load_prices(path: Path = MASTER_PATH, start: pd.Timestamp = PRICE_START,
                end: pd.Timestamp = PRICE_END) -> pd.DataFrame:
    """Prices and unit costs in [start, end), as src/decision/simulate.load_prices."""
    m = pd.read_parquet(path, columns=["ptf", "imb_price_pos", "imb_price_neg"])
    p = m[(m.index >= start) & (m.index < end)].copy()
    p["c_short"], p["c_surplus"] = dc.unit_costs(p["ptf"], p["imb_price_pos"], p["imb_price_neg"])
    return p


# ---------------------------------------------------------------- decision


def decide(y: pd.Series, q: dict[str, pd.DataFrame], p: pd.DataFrame, tau_hat: pd.Series,
           arms: tuple[str, ...]) -> pd.DataFrame:
    """Bid and cost of each hour of `y` for `arms`, in the order of simulate.simulate: tau* of
    the realized costs (costs.tau_from_costs), bid = quantile at tau (costs.quantile_at) clipped
    at zero, cost = costs.imbalance_cost. A non-finite target, forecast, tau, bid or cost raises
    ValueError."""
    require_finite(y, "target")
    for kind, frame in q.items():
        require_finite(frame.reindex(y.index), f"forecasts ({kind})")
    require_finite(tau_hat.reindex(y.index), "estimated tau")
    p = p.reindex(y.index)
    tau_star, _ = dc.tau_from_costs(p["c_surplus"], p["c_short"])
    taus = {"median": pd.Series(0.5, index=y.index), "tau_hat": tau_hat.reindex(y.index),
            "tau_oracle": tau_star}
    h = pd.DataFrame({"y_mwh": y, "ptf": p["ptf"], "c_surplus": p["c_surplus"],
                      "c_short": p["c_short"], "tau_hat": taus["tau_hat"], "tau_star": tau_star})
    prices = (p["ptf"], p["imb_price_pos"], p["imb_price_neg"])
    for arm in arms:
        dist, level = ARMS[arm]
        raw, _ = dc.quantile_at(q[dist], taus[level])
        bid = raw.clip(lower=0)
        cost = dc.imbalance_cost(y, bid, *prices)
        require_finite(bid, f"bid, arm {arm}")
        require_finite(cost, f"cost, arm {arm}")
        h[f"bid_{arm}"], h[f"cost_{arm}"] = bid, cost
    return h


# ---------------------------------------------------------------- tables


def time_strings(index: pd.DatetimeIndex) -> list[str]:
    return [ts.isoformat() for ts in index]


def fan_table(y: pd.Series, capacity: pd.Series, q: dict[str, pd.DataFrame]) -> pd.DataFrame:
    parts = [y.rename("y_mwh"), capacity.rename("capacity_target")]
    for kind, frame in q.items():
        parts.append(frame.set_axis([f"{kind}_{lv:g}" for lv in frame.columns], axis=1))
    t = pd.concat(parts, axis=1).round(DECIMALS["mwh"])
    t.insert(0, "time", time_strings(t.index))
    t.insert(0, "label", LABEL)
    return t.reset_index(drop=True)


def decision_table(h: pd.DataFrame) -> pd.DataFrame:
    t = h.copy()
    for c in t.columns:
        kind = ("mwh" if c == "y_mwh" or c.startswith("bid_") else
                "tl" if c.startswith("cost_") else
                "tau" if c.startswith("tau_") else "price")
        t[c] = t[c].round(DECIMALS[kind])
    t.insert(0, "time", time_strings(t.index))
    t.insert(0, "label", LABEL)
    return t.reset_index(drop=True)


def to_csv_bytes(t: pd.DataFrame) -> bytes:
    return t.to_csv(index=False, lineterminator="\n").encode("utf-8")


def parse_back(data: bytes) -> pd.DataFrame:
    """The CSV as the dashboard reads it, with the time column as a tz-aware index."""
    t = pd.read_csv(io.BytesIO(data))
    t.index = pd.DatetimeIndex(pd.to_datetime(t["time"], format="ISO8601")).tz_convert(TZ)
    return t


# ---------------------------------------------------------------- checks


def expected_hours(case: str, run_info: Path = RUN_INFO) -> int:
    r = pd.read_csv(run_info)
    return int(r.loc[r["period"] == PERIOD, f"{case}_hours"].iloc[0])


def check_time(checks: Checks, name: str, t: pd.DataFrame, source: pd.DatetimeIndex) -> None:
    strings = t["time"].astype(str)
    checks.add("time offset +03:00", name, "all rows", f"{int(strings.str.endswith(OFFSET).sum())}"
               f" of {len(t)}", bool(strings.str.endswith(OFFSET).all()) and offsets_ok(source))
    same = len(t.index) == len(source) and bool((t.index == source).all())
    checks.add("time equals source index", name, "identical", "identical" if same else "differs",
               same)
    ordered = t.index.is_unique and t.index.is_monotonic_increasing
    checks.add("time unique and increasing", name, True, bool(ordered), ordered)
    years = sorted(set(t.index.year))
    checks.add("year", name, [YEAR], years, years == [YEAR])


def check_fan(checks: Checks, case: str, name: str, t: pd.DataFrame, source: pd.DatetimeIndex,
              quality: pd.DataFrame) -> None:
    n = expected_hours(case)
    checks.add("rows = run_info (2025)", name, n, len(t), len(t) == n)
    check_time(checks, name, t, source)
    for kind in CASES[case]["kinds"]:
        q = quantile_frame(t, kind)
        checks.add(f"levels ({kind})", name, 19, q.shape[1], q.shape[1] == 19)
        cross = crossing_hours(q)
        checks.add(f"crossing hours ({kind})", name, 0, cross, cross == 0)
        row = quality[(quality["case"] == case)
                      & (quality["method"] == f"{FAMILY}_{TRACK}_{kind}")].iloc[0]
        pin = pinball_mwh(t["y_mwh"], q)
        checks.add(f"pinball MWh ({kind}) = forecast_quality", name, float(row["pinball_mwh_2025"]),
                   at_saved_precision(pin), same_at_saved_precision(pin, row["pinball_mwh_2025"]))
        checks.add(f"hours ({kind}) = forecast_quality", name, int(row["hours_2025"]), len(t),
                   int(row["hours_2025"]) == len(t))
    if "cal" not in CASES[case]["kinds"]:
        unexpected = [c for c in t.columns if c.startswith("cal_")]
        checks.add("no calibrated columns", name, 0, len(unexpected), not unexpected)


def check_decision(checks: Checks, case: str, name: str, t: pd.DataFrame,
                   source: pd.DatetimeIndex) -> None:
    n = expected_hours(case)
    checks.add("rows = run_info (2025)", name, n, len(t), len(t) == n)
    check_time(checks, name, t, source)
    arms = CASES[case]["arms"]
    present = sorted(c[len("cost_"):] for c in t.columns if c.startswith("cost_"))
    checks.add("arms", name, sorted(arms), present, present == sorted(arms))
    for ref_path in TOTALS[case]:
        ref = pd.read_csv(ref_path)
        ref = ref[(ref["family"] == FAMILY) & (ref["case"] == case) & (ref["track"] == TRACK)]
        for arm in arms:
            r = ref[ref["arm"] == arm].iloc[0]
            total = float(t[f"cost_{arm}"].sum())
            checks.add(f"total cost TL {arm}", f"{name} vs {ref_path.as_posix()}",
                       float(r["total_cost_tl"]), at_saved_precision(total),
                       same_at_saved_precision(total, r["total_cost_tl"]))
            checks.add(f"hours {arm}", f"{name} vs {ref_path.as_posix()}", int(r["hours"]), len(t),
                       int(r["hours"]) == len(t))


# ---------------------------------------------------------------- main


@dataclass(frozen=True)
class Output:
    data: bytes
    rows: int
    sources: tuple[Path, ...]
    checked_against: tuple[Path, ...]
    content: str


def build(checks: Checks) -> dict[str, Output]:
    """All outputs as bytes, with their sources and a description; every check is recorded."""
    quality = pd.read_csv(QUALITY)
    p = load_prices()
    if p.index.max() >= PRICE_END or p.index.min() < PRICE_START:
        raise SystemExit("prices outside 2024-11-01 to 2025-12-31 were read")
    out: dict[str, Output] = {}
    for case, spec in CASES.items():
        y, capacity, q = load_forecasts(case)
        tau_hat, _, _ = dc.estimate_tau(p["c_short"], p["c_surplus"], y.index)
        h = decide(y, q, p, tau_hat, spec["arms"])
        fan_name = f"hourly_fan_{FAMILY}_{case}_{TRACK}_{YEAR}.csv"
        dec_name = f"hourly_decision_{FAMILY}_{case}_{TRACK}_{YEAR}.csv"
        fan, dec = to_csv_bytes(fan_table(y, capacity, q)), to_csv_bytes(decision_table(h))
        fan_back, dec_back = parse_back(fan), parse_back(dec)
        check_fan(checks, case, fan_name, fan_back, y.index, quality)
        check_decision(checks, case, dec_name, dec_back, y.index)
        kinds = " and ".join(spec["kinds"])
        out[fan_name] = Output(
            fan, len(fan_back), (forecast_path(case),), (RUN_INFO, QUALITY),
            f"{case}, LightGBM B: realized generation y_mwh, target capacity and the 19 {kinds} "
            f"quantiles (MWh) of each hour, copied from the saved forecasts")
        out[dec_name] = Output(
            dec, len(dec_back), (forecast_path(case), MASTER_PATH), (RUN_INFO, *TOTALS[case]),
            f"{case}, LightGBM B: ptf, c_surplus, c_short (TL/MWh), estimated tau_hat (30 days "
            f"to D-2), realized tau_star, bid (MWh) and imbalance cost (TL) of each hour for the "
            f"arms {', '.join(spec['arms'])}")
    return out


def manifest(outputs: dict[str, Output]) -> pd.DataFrame:
    hashes: dict[Path, str] = {}
    rows = []
    for name, o in outputs.items():
        for s in o.sources:
            hashes.setdefault(s, sha256_file(s))
        rows.append({"file": name, "label": LABEL, "period": PERIOD, "rows": o.rows,
                     "columns": len(pd.read_csv(io.BytesIO(o.data), nrows=0).columns),
                     "content": o.content,
                     "source_paths": ";".join(s.as_posix() for s in o.sources),
                     "source_sha256": ";".join(hashes[s] for s in o.sources),
                     "checked_against": ";".join(r.as_posix() for r in o.checked_against),
                     "sha256_lf": sha256(o.data), "command": COMMAND})
    return pd.DataFrame(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check-only", action="store_true", help="run the checks, write nothing")
    args = ap.parse_args(argv)
    checks = Checks()
    outputs = build(checks)
    table = checks.table()
    with pd.option_context("display.width", 250, "display.max_rows", 200,
                           "display.max_colwidth", 80):
        print(table.to_string(index=False))
    if not checks.passed:
        print(f"\n{int((~table['ok']).sum())} check(s) failed: nothing written.")
        return 1
    print(f"\nAll {len(table)} checks passed.")
    if args.check_only:
        return 0
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, o in outputs.items():
        (OUT_DIR / name).write_bytes(o.data)
    m = manifest(outputs)
    (OUT_DIR / "manifest.csv").write_bytes(to_csv_bytes(m))
    for name in [*outputs, "manifest.csv"]:
        print(f"Written: {OUT_DIR / name} ({(OUT_DIR / name).stat().st_size / 1e6:.2f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
