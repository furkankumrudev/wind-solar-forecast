"""Tests for src.data.fetch_epias. No network: eptr2 is replaced by a fake client."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from src.data import fetch_epias as fe


def hourly_frame(month: str, n: int | None = None) -> pd.DataFrame:
    start, end = fe.month_bounds(month)
    idx = pd.date_range(start, end, freq="h", inclusive="left")
    if n is not None:
        idx = idx[:n]
    dates = [ts.isoformat() for ts in idx]
    return pd.DataFrame({"date": dates, "value": range(len(dates))})


class FakeClient:
    """Returns queued responses per call; an Exception instance in the queue is raised."""

    def __init__(self, responses: list) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, dict]] = []

    def call(self, key: str, **kwargs):
        self.calls.append((key, kwargs))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def no_sleep(_: float) -> None:
    pass


# ---------------------------------------------------------------- chunking


def test_month_range_inclusive_and_across_years() -> None:
    assert fe.month_range("2020-11", "2021-02") == ["2020-11", "2020-12", "2021-01", "2021-02"]
    assert len(fe.month_range("2020-01", "2026-09")) == 81


def test_month_range_rejects_reversed() -> None:
    with pytest.raises(ValueError):
        fe.month_range("2021-02", "2021-01")


def test_month_dates_and_expected_hours() -> None:
    assert fe.month_dates("2024-02") == ("2024-02-01", "2024-02-29")
    assert fe.expected_hours("2024-02") == 29 * 24
    assert fe.expected_hours("2023-02") == 28 * 24
    assert fe.expected_hours("2026-05") == 744


def test_request_parameters_cover_whole_month(tmp_path: Path) -> None:
    client = FakeClient([hourly_frame("2021-04")])
    fe.fetch_month(client, "imb", "2021-04", tmp_path, sleep=no_sleep)
    assert client.calls == [("mcp-smp-imb", {"start_date": "2021-04-01", "end_date": "2021-04-30"})]


# ---------------------------------------------------------------- row-count validation


def test_validate_accepts_full_month() -> None:
    assert fe.validate_hourly(hourly_frame("2025-08"), "2025-08") == []


def test_validate_flags_missing_day() -> None:
    problems = fe.validate_hourly(hourly_frame("2026-05", n=720), "2026-05")
    assert problems == ["rows 720 != expected 744"]


def test_validate_flags_duplicates_and_naive_dates() -> None:
    df = hourly_frame("2025-08")
    df.loc[1, "date"] = df.loc[0, "date"]
    assert any("duplicated" in p for p in fe.validate_hourly(df, "2025-08"))

    naive = pd.DataFrame({"date": pd.date_range("2025-08-01", periods=744, freq="h").astype(str)})
    assert "date is not timezone-aware" in fe.validate_hourly(naive, "2025-08")


def test_validate_flags_dates_outside_month() -> None:
    df = hourly_frame("2025-08")
    df.loc[0, "date"] = "2025-07-31T23:00:00+03:00"
    assert any("outside" in p for p in fe.validate_hourly(df, "2025-08"))


# ---------------------------------------------------------------- empty table


def test_empty_table_is_failure_and_not_saved(tmp_path: Path) -> None:
    client = FakeClient([pd.DataFrame()] * 3)
    r = fe.fetch_month(client, "uevm", "2026-09", tmp_path, max_attempts=3, sleep=no_sleep)
    assert r.status == "empty"
    assert r.attempts == 3
    assert not fe.raw_path(tmp_path, "uevm", "2026-09").exists()


def test_retry_succeeds_after_empty_and_error(tmp_path: Path) -> None:
    client = FakeClient([pd.DataFrame(), RuntimeError("timeout"), hourly_frame("2025-08")])
    r = fe.fetch_month(client, "gen", "2025-08", tmp_path, max_attempts=3, sleep=no_sleep)
    assert (r.status, r.attempts, r.rows) == ("ok", 3, 744)


def test_invalid_table_is_saved_and_logged(tmp_path: Path) -> None:
    client = FakeClient([hourly_frame("2026-05", n=720)] * 2)
    r = fe.fetch_month(client, "lep", "2026-05", tmp_path, max_attempts=2, sleep=no_sleep)
    assert r.status == "invalid"
    assert "720" in r.error
    assert fe.raw_path(tmp_path, "lep", "2026-05").exists()


def test_error_message_is_scrubbed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EPTR_PASSWORD", "s3cret-pw")
    client = FakeClient([RuntimeError("login failed for password=s3cret-pw TGT-abc123")])
    r = fe.fetch_month(client, "mcp", "2025-08", tmp_path, max_attempts=1, sleep=no_sleep)
    assert r.status == "error"
    assert "s3cret-pw" not in r.error
    assert "abc123" not in r.error


# ---------------------------------------------------------------- resume


def test_valid_existing_file_is_not_downloaded_again(tmp_path: Path) -> None:
    hourly_frame("2025-08").to_csv(fe.raw_path(tmp_path, "gen", "2025-08"), index=False)
    client = FakeClient([])  # any call would fail with IndexError
    r = fe.fetch_month(client, "gen", "2025-08", tmp_path, sleep=no_sleep)
    assert r.status == "skipped_valid"
    assert client.calls == []


def test_invalid_existing_file_is_downloaded_again(tmp_path: Path) -> None:
    hourly_frame("2025-08", n=100).to_csv(fe.raw_path(tmp_path, "gen", "2025-08"), index=False)
    client = FakeClient([hourly_frame("2025-08")])
    r = fe.fetch_month(client, "gen", "2025-08", tmp_path, sleep=no_sleep)
    assert r.status == "ok"
    assert len(client.calls) == 1


def test_run_continues_after_failure_and_writes_log(tmp_path: Path) -> None:
    client = FakeClient([RuntimeError("boom"), hourly_frame("2025-08")])
    log = tmp_path / "log.csv"
    results = fe.run(client, ["mcp", "gen"], "2025-08", "2025-08", tmp_path, log,
                     max_attempts=1, sleep=no_sleep, verbose=False)
    assert [r.status for r in results] == ["error", "ok"]
    logged = pd.read_csv(log)
    assert list(logged.columns) == fe.LOG_FIELDS
    assert logged["status"].tolist() == ["error", "ok"]
