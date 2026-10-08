"""Probe candidate EPIAS services on a few short date windows. No bulk download.

Usage:
    python -m src.data.probe_services

For each (service, window) the raw response is saved to reports/data_audit/probe/ and a
one-line summary is appended to reports/data_audit/probe/probe_summary.csv. Credentials are
handled by eptr2 (see fetch_epias.make_client) and never printed.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pandas as pd

from src.data.fetch_epias import make_client, scrub

OUT_DIR = Path("reports/data_audit/probe")

# (start_date, end_date) windows: one short recent window plus two single days for history.
WINDOWS: list[tuple[str, str]] = [
    ("2025-08-01", "2025-08-03"),
    ("2020-08-01", "2020-08-01"),
    ("2022-08-01", "2022-08-01"),
]


def requests() -> list[tuple[str, str, dict[str, Any]]]:
    """(service, label, kwargs) for every probe call."""
    calls: list[tuple[str, str, dict[str, Any]]] = []
    for start, end in WINDOWS:
        label = start if start == end else f"{start}_{end}"
        for service in ("kgup", "eak"):
            calls.append((service, label, {"start_date": start, "end_date": end, "region": "TR1"}))
        # ren-capacity takes a monthly period instead of a date range.
        calls.append(("ren-capacity", label, {"period": start[:8] + "01"}))
    return calls


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    client = make_client()
    rows: list[dict[str, Any]] = []
    for service, label, kwargs in requests():
        t0 = time.perf_counter()
        try:
            df = client.call(service, **kwargs)
            error = ""
        except Exception as exc:  # noqa: BLE001 - report and continue
            df, error = None, scrub(f"{type(exc).__name__}: {exc}")
        n = 0 if df is None else len(df)
        if n:
            df.to_csv(OUT_DIR / f"{service}_{label}.csv", index=False)
        params = {k: v for k, v in kwargs.items()}
        rows.append({
            "service": service, "window": label, "params": params, "rows": n,
            "columns": "|".join(map(str, df.columns)) if n else "",
            "seconds": round(time.perf_counter() - t0, 2), "error": error,
        })
        print(f"{service:<13} {label:<23} rows={n:<5} {error}", flush=True)
    pd.DataFrame(rows).to_csv(OUT_DIR / "probe_summary.csv", index=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
