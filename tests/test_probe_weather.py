"""Tests for src.data.probe_weather. No network: HTTP calls are replaced by fakes."""

from __future__ import annotations

import io
import urllib.error
from pathlib import Path

import pandas as pd
import pytest

from src.data import probe_weather as pw


def body(times: list[str], values: list[float | None], var: str = "wind_speed_100m") -> dict:
    return {"latitude": 40.25, "longitude": 26.5, "timezone": "GMT", "utc_offset_seconds": 0,
            "hourly_units": {"time": "iso8601", var: "km/h"},
            "hourly": {"time": times, var: values}}


def test_build_url_joins_lists_and_has_no_credentials() -> None:
    url = pw.build_url(pw.ARCHIVE, pw.coords(["canakkale", "izmir"])
                       | {"hourly": ["wind_speed_10m", "wind_speed_100m"],
                          "run": "2024-06-01T00:00"})
    assert "latitude=40.15,38.42" in url
    assert "hourly=wind_speed_10m,wind_speed_100m" in url
    assert "run=2024-06-01T00:00" in url
    for probe, _ in pw.probes():
        assert not {"apikey", "key", "token", "password"} & {k.lower() for k in probe.params}


def test_hourly_frames_single_object_and_list() -> None:
    one = body(["2020-01-01T00:00"], [1.0])
    assert list(pw.hourly_frames(one, ["canakkale"])) == ["canakkale"]
    two = pw.hourly_frames([one, one], ["canakkale", "izmir"])
    assert [len(df) for df in two.values()] == [1, 1]


def test_summarize_nan_share_and_first_valid_time() -> None:
    probe = pw.Probe("p", pw.ARCHIVE, {})
    resp = pw.Response(200, {"X-RateLimit-Remaining": "5"},
                       body(["t0", "t1", "t2", "t3"], [None, None, 3.0, 4.0]), 0.1)
    row = pw.summarize(probe, resp, ["canakkale"])[0]
    assert row["nan_share"] == 0.5 and row["first_valid_time"] == "t2"
    assert row["rate_headers"] == {"X-RateLimit-Remaining": "5"}
    assert row["unit"] == "km/h"


def test_summarize_error_response() -> None:
    probe = pw.Probe("p", pw.SINGLE_RUNS, {}, expect_error=True)
    resp = pw.Response(400, {}, {"error": True, "reason": "not available"}, 0.1,
                       error="HTTP 400: not available")
    rows = pw.summarize(probe, resp, ["canakkale"])
    assert len(rows) == 1 and rows[0]["status"] == 400 and rows[0]["expect_error"]


def test_http_get_returns_429_without_raising(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(req, timeout):
        raise urllib.error.HTTPError(
            req.full_url, 429, "Too Many Requests", {"Retry-After": "60"},
            io.BytesIO(b'{"error": true, "reason": "Minutely API request limit exceeded"}'))

    monkeypatch.setattr(pw.urllib.request, "urlopen", fake_urlopen)
    resp = pw.http_get("https://example.org/x")
    assert resp.status == 429
    assert "limit exceeded" in resp.error
    assert resp.headers["Retry-After"] == "60"


def test_http_get_network_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(req, timeout):
        raise urllib.error.URLError("no route")

    monkeypatch.setattr(pw.urllib.request, "urlopen", fake_urlopen)
    resp = pw.http_get("https://example.org/x")
    assert resp.status == 0 and "URLError" in resp.error


def test_run_with_fake_client_writes_summary(tmp_path: Path) -> None:
    calls: list[str] = []

    def fake_get(url: str) -> pw.Response:
        calls.append(url)
        if "not_a_variable" in url:
            return pw.Response(400, {}, {"error": True, "reason": "bad"}, 0.0, "HTTP 400: bad")
        n = 6 if "latitude=40.15,38.42" in url else 1
        item = body(["2020-01-01T00:00", "2020-01-01T01:00"], [1.0, 2.0])
        return pw.Response(200, {}, [item] * n if n > 1 else item, 0.0)

    waits: list[float] = []
    summary = pw.run(get=fake_get, out_dir=tmp_path, pause=0.5, sleep=waits.append)
    assert len(calls) == len(pw.probes()) == len(waits)
    assert (tmp_path / "probe_summary.csv").exists()
    saved = pd.read_csv(tmp_path / "probe_summary.csv")
    assert set(saved["probe"]) == {p.name for p, _ in pw.probes()}
    assert summary.loc[summary["probe"] == "archive_era5_2020-01", "location"].nunique() == 6
