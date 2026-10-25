"""Periods of the forecast setup and the delivery days removed by D-26. No model, no network.

Usage:
    python -m src.features.periods

Output: reports/forecast_setup/periods.csv (one row per track, target and period).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.data import fetch_weather as fw
from src.features.info_set import MAIN_RUN

OUT_DIR = Path("reports/forecast_setup")
# (track, period, start, end); the solar test ends in 2026-08 (sun_uevm is empty in 2026-09).
PERIODS = [
    ("A", "train", "2020-01-01", "2024-12-31"),
    ("A", "validation", "2025-01-01", "2025-12-31"),
    ("A", "test", "2026-01-01", "2026-09-30"),
    ("B", "train", "2024-03-01", "2024-12-31"),
    ("B", "validation", "2025-01-01", "2025-12-31"),
    ("B", "test", "2026-01-01", "2026-09-30"),
]
TARGET_END = {"wind_rt": "2026-09-30", "sun_uevm": "2026-08-31"}


def first_weather_day(raw_dir: Path = fw.OUT_DIR, kind: str = MAIN_RUN) -> pd.Timestamp:
    """First delivery day covered by the downloaded runs of `kind`."""
    first = min(pd.read_csv(p, usecols=["run_utc"])["run_utc"].min()
                for p in raw_dir.glob(f"single_runs_{kind}_*.csv"))
    days_before, _ = fw.KINDS[kind]
    return pd.Timestamp(first).normalize() + pd.Timedelta(days=days_before)


def periods(gaps: pd.DataFrame, weather_start: pd.Timestamp) -> pd.DataFrame:
    gap_days = sorted(fw.known_gap_days(gaps, MAIN_RUN, permanent_only=False))
    rows = []
    for target, target_end in TARGET_END.items():
        for track, period, start, end in PERIODS:
            start_ts = pd.Timestamp(start)
            if track == "B":
                start_ts = max(start_ts, weather_start)
            end_ts = min(pd.Timestamp(end), pd.Timestamp(target_end))
            days = pd.date_range(start_ts, end_ts, freq="D").strftime("%Y-%m-%d")
            removed = [d for d in gap_days if d in set(days)]
            # D-26: removed from evaluation of both tracks and from training of track B only.
            applies = period != "train" or track == "B"
            rows.append({"target": target, "track": track, "period": period,
                         "start": start_ts.date(), "end": end_ts.date(), "days": len(days),
                         "gap_days_in_period": len(removed),
                         "gap_days_removed": len(removed) if applies else 0,
                         "days_used": len(days) - (len(removed) if applies else 0),
                         "removed_dates": " ".join(removed) if applies else ""})
    return pd.DataFrame(rows)


def main() -> int:
    gaps = fw.load_known_gaps(fw.KNOWN_GAPS_PATH)
    start = first_weather_day()
    table = periods(gaps, start)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUT_DIR / "periods.csv", index=False)
    print(f"first delivery day with {MAIN_RUN} weather: {start.date()}")
    print(table.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
