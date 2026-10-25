"""Tests for src.features.periods (synthetic gap table)."""

from __future__ import annotations

import pandas as pd

from src.features import periods as pr


def gaps(*days: str) -> pd.DataFrame:
    return pd.DataFrame({"kind": "d2_12z", "delivery_day": list(days), "permanent": True})


def test_gap_days_removed_from_evaluation_and_track_b_training_only() -> None:
    t = pr.periods(gaps("2024-05-01", "2025-08-06"), pd.Timestamp("2024-03-16"))
    t = t[t["target"] == "wind_rt"].set_index(["track", "period"])
    assert t.loc[("A", "train"), "gap_days_removed"] == 0  # track A may train on them
    assert t.loc[("B", "train"), "gap_days_removed"] == 1
    assert t.loc[("A", "validation"), "days_used"] == 364
    assert str(t.loc[("B", "train"), "start"]) == "2024-03-16"


def test_solar_test_ends_in_august() -> None:
    t = pr.periods(gaps(), pd.Timestamp("2024-03-16"))
    solar = t[(t["target"] == "sun_uevm") & (t["period"] == "test")]
    assert (solar["end"].astype(str) == "2026-08-31").all() and (solar["days"] == 243).all()
