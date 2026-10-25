"""Publication delay of `uevm`: one call for the last 30 days. Raw data is not saved.

Usage:
    python -m src.data.uevm_lag

Makes exactly one eptr2 call ("uevm", the 30 days before today up to today). Credentials are
read by eptr2 from .env and are never printed; errors are scrubbed. Writes per-day row and
non-empty counts and a one-row summary to reports/data_audit/uevm_publication_lag/.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from src.data.fetch_epias import SERVICES, TZ, make_client, scrub

OUT_DIR = Path("reports/data_audit/uevm_publication_lag")
WINDOW_DAYS = 30
CHECK_COLUMNS = ["sun", "wind"]


def day_summary(df: pd.DataFrame | None, start: str, end: str) -> pd.DataFrame:
    """Per calendar day from start to end: rows and non-empty values of CHECK_COLUMNS."""
    days = pd.date_range(start, end, freq="D").strftime("%Y-%m-%d")
    out = pd.DataFrame({"day": days})
    if df is None or len(df) == 0:
        out["rows"] = 0
        for col in CHECK_COLUMNS:
            out[f"non_empty_{col}"] = 0
    else:
        d = pd.to_datetime(df["date"], utc=True).dt.tz_convert(TZ).dt.strftime("%Y-%m-%d")
        g = df.assign(day=d).groupby("day")
        out["rows"] = out["day"].map(g.size()).fillna(0).astype(int)
        for col in CHECK_COLUMNS:
            out[f"non_empty_{col}"] = out["day"].map(g[col].count()).fillna(0).astype(int)
    out["complete"] = (out["rows"] == 24) & (out[[f"non_empty_{c}" for c in CHECK_COLUMNS]]
                                             .eq(24).all(axis=1))
    return out


def summary(days: pd.DataFrame, called_at: datetime) -> dict[str, object]:
    complete = days.loc[days["complete"], "day"]
    last = complete.max() if len(complete) else None
    after = days[days["day"] > last] if last else days
    return {"called_at": called_at.isoformat(timespec="seconds"),
            "window_start": days["day"].min(), "window_end": days["day"].max(),
            "complete_days": int(days["complete"].sum()),
            "last_complete_day": last or "",
            "lag_days": (pd.Timestamp(called_at.date()) - pd.Timestamp(last)).days if last
            else f">= {WINDOW_DAYS}",
            "days_after_last_with_rows": int((after["rows"] > 0).sum()),
            "incomplete_days_before_last": int((~days.loc[days["day"] <= last, "complete"]).sum())
            if last else 0}


def main() -> int:
    now = datetime.now(ZoneInfo(TZ))
    end = now.strftime("%Y-%m-%d")
    start = (now - pd.Timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%d")
    try:
        df = make_client().call(SERVICES["uevm"], start_date=start, end_date=end)
    except Exception as exc:  # noqa: BLE001
        print(f"CALL FAILED: {scrub(f'{type(exc).__name__}: {exc}')}")
        return 1
    days = day_summary(df, start, end)
    row = summary(days, now)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    days.to_csv(OUT_DIR / "uevm_days.csv", index=False)
    pd.DataFrame([row]).to_csv(OUT_DIR / "uevm_lag_summary.csv", index=False)
    print(f"rows returned: {0 if df is None else len(df)}")
    print(days.to_string(index=False))
    print(pd.Series(row).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
