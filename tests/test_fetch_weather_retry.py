"""Tests for retries and known gaps in src.data.fetch_weather. No network: fake responses."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from src.data import fetch_weather as fw
from src.data.probe_weather import Response
from tests.test_fetch_weather import fake_body, fake_get_factory, no_sleep

PERMANENT = "HTTP 400: The requested model run is not available. Model: ecmwf_ifs"
URL = fw.request_url(pd.Timestamp("2025-02-08 12:00", tz="UTC"))
GAP = {"kind": "d2_12z", "delivery_day": "2025-02-10", "run_utc": "2025-02-08T12:00",
       "gap_type": "absent", "missing_variables": "all", "permanent": True, "cause": PERMANENT,
       "source": "test", "recorded_at": ""}


def scripted_get(script: list, calls: list[str] | None = None):
    """Each call takes the next item: an Exception is raised, a Response is returned; when the
    script is used up, a complete body for the requested run is returned."""
    script = list(script)

    def get(url: str) -> Response:
        if calls is not None:
            calls.append(url)
        if script:
            item = script.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        run = url.split("run=")[1].split("&")[0]
        return Response(200, {}, fake_body(pd.Timestamp(run, tz="UTC")), 0.0)

    return get


def test_half_json_is_retried() -> None:
    waits: list[float] = []
    half = json.JSONDecodeError("Expecting value", '{"hourly": {"ti', 15)
    out = fw.get_with_retry(scripted_get([half]), URL, sleep=waits.append)
    assert (out.status, out.attempts) == ("ok", 2)
    assert waits == [fw.BASE_DELAY]


def test_empty_or_malformed_response_is_retried() -> None:
    script = [Response(200, {}, None, 0.0), Response(200, {}, [{"no": "hourly"}], 0.0)]
    out = fw.get_with_retry(scripted_get(script), URL, sleep=no_sleep)
    assert (out.status, out.attempts) == ("ok", 3)


def test_transient_errors_back_off_exponentially_then_fail() -> None:
    waits: list[float] = []
    script = [ConnectionResetError("reset"), Response(0, {}, None, 0.0, "URLError: x"),
              Response(503, {}, None, 0.0, "HTTP 503: busy"), TimeoutError("timed out")]
    out = fw.get_with_retry(scripted_get(script), URL, max_attempts=4, sleep=waits.append)
    assert (out.status, out.attempts) == ("failed", 4)
    assert "TimeoutError" in out.error
    assert waits == [fw.BASE_DELAY, 2 * fw.BASE_DELAY, 4 * fw.BASE_DELAY]


def test_429_respects_retry_after() -> None:
    waits: list[float] = []
    script = [Response(429, {"Retry-After": "30"}, None, 0.0, "HTTP 429: too many")]
    out = fw.get_with_retry(scripted_get(script), URL, sleep=waits.append)
    assert out.status == "ok" and waits == [30.0]


def test_permanent_400_is_not_retried() -> None:
    calls: list[str] = []
    out = fw.get_with_retry(scripted_get([Response(400, {}, None, 0.0, PERMANENT)], calls),
                            URL, sleep=no_sleep)
    assert (out.status, out.attempts, len(calls)) == ("permanent", 1, 1)


def test_other_400_is_not_retried() -> None:
    calls: list[str] = []
    out = fw.get_with_retry(scripted_get([Response(400, {}, None, 0.0, "HTTP 400: bad")],
                                         calls), URL, sleep=no_sleep)
    assert (out.status, len(calls)) == ("failed", 1)


def test_permanent_400_is_recorded_and_not_requested_again(tmp_path: Path) -> None:
    gaps, log = tmp_path / "gaps.csv", tmp_path / "log.csv"

    def get(url: str) -> Response:
        if "run=2025-02-08T12:00" in url:  # delivery day 2025-02-10 for d2_12z
            return Response(400, {}, None, 0.0, PERMANENT)
        return scripted_get([])(url)

    r = fw.run(get, "2025-02", "2025-02", ["d2_12z"], tmp_path, log, pause=0.0,
               sleep=no_sleep, gaps_path=gaps)[0]
    assert r.status == "ok" and r.known_gap_days == 1
    known = fw.load_known_gaps(gaps)
    assert known[["kind", "delivery_day", "gap_type"]].values.tolist() == [
        ["d2_12z", "2025-02-10", "absent"]]

    calls: list[str] = []
    r2 = fw.run(scripted_get([], calls), "2025-02", "2025-02", ["d2_12z"], tmp_path, log,
                pause=0.0, sleep=no_sleep, gaps_path=gaps)[0]
    assert calls == [] and r2.status == "skipped_valid"


def test_only_missing_days_are_requested_and_other_rows_kept(tmp_path: Path) -> None:
    log = tmp_path / "log.csv"
    fw.run(fake_get_factory(fail_runs={"2025-02-08T12:00"}), "2025-02", "2025-02", ["d2_12z"],
           tmp_path, log, pause=0.0, sleep=no_sleep, gaps_path=tmp_path / "gaps.csv")
    before = pd.read_csv(fw.raw_path(tmp_path, "d2_12z", "2025-02"))
    calls: list[str] = []
    fw.run(scripted_get([], calls), "2025-02", "2025-02", ["d2_12z"], tmp_path, log,
           pause=0.0, sleep=no_sleep, gaps_path=tmp_path / "gaps.csv")
    after = pd.read_csv(fw.raw_path(tmp_path, "d2_12z", "2025-02"))
    assert len(calls) == 1 and "run=2025-02-08T12:00" in calls[0]
    assert after["run_utc"].nunique() == before["run_utc"].nunique() + 1


def test_recheck_gaps_requests_the_gap_and_clears_it(tmp_path: Path) -> None:
    gaps, log = tmp_path / "gaps.csv", tmp_path / "log.csv"
    fw.save_known_gaps([GAP], gaps)
    fw.run(fake_get_factory(fail_runs={"2025-02-08T12:00"}), "2025-02", "2025-02", ["d2_12z"],
           tmp_path, log, pause=0.0, sleep=no_sleep, gaps_path=gaps)
    calls: list[str] = []
    r = fw.run(scripted_get([], calls), "2025-02", "2025-02", ["d2_12z"], tmp_path, log,
               pause=0.0, sleep=no_sleep, gaps_path=gaps, recheck_gaps=True)[0]
    assert len(calls) == 1 and "run=2025-02-08T12:00" in calls[0]
    assert r.status == "ok"
    assert fw.load_known_gaps(gaps).empty
    assert pd.read_csv(fw.raw_path(tmp_path, "d2_12z", "2025-02"))["run_utc"].nunique() == 28


def test_verify_separates_known_gaps(tmp_path: Path) -> None:
    gaps, log = tmp_path / "gaps.csv", tmp_path / "log.csv"
    fw.run(fake_get_factory(fail_runs={"2025-02-08T12:00"}), "2025-02", "2025-02", ["d2_12z"],
           tmp_path, log, pause=0.0, sleep=no_sleep, gaps_path=gaps)
    before = fw.verify("2025-02", "2025-02", ["d2_12z"], tmp_path, tmp_path / "v.csv", gaps)
    assert before.loc[0, "missing_unexpected"] == len(fw.LOCATIONS)
    fw.save_known_gaps([GAP], gaps)
    after = fw.verify("2025-02", "2025-02", ["d2_12z"], tmp_path, tmp_path / "v.csv", gaps)
    assert after.loc[0, "missing_unexpected"] == 0
    assert after.loc[0, "missing_known_gaps"] == len(fw.LOCATIONS)
    assert after.loc[0, "known_gap_days"] == "2025-02-10"
