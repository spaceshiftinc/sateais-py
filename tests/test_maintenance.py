"""計画停止の応答（503 MAINTENANCE）のテスト

応答の見分けと Retry-After の読み取り、wait() が待ち続けること、投入を
自動で送り直さないことを守る。
"""

from __future__ import annotations

import os
import struct
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

import httpx
import pytest

from sateais import APIError, Client, JobStatus, JobTimeoutError, MaintenanceError
from sateais._http import HttpApiClient
from sateais._spinner import SatelliteSpinner, _render
from sateais.cli import _SpinnerProgress, main
from tests.conftest import FakeApiClient, FakeClock, make_job

_BODY = {"error": {"code": "MAINTENANCE", "message": "Under maintenance."}}


def _client(response: httpx.Response, seen: list[httpx.Request] | None = None) -> Client:
    """固定の応答を返す HttpApiClient を結線した Client"""

    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return response

    http = httpx.Client(base_url="https://api.test", transport=httpx.MockTransport(handler))
    return Client(api=HttpApiClient("sk_test", http_client=http))


def _maintenance(retry_after: int | None = None) -> MaintenanceError:
    return MaintenanceError(503, "MAINTENANCE", "Under maintenance.", retry_after=retry_after)


# --- 応答の見分け ---


def test_maintenance_response_raises_maintenance_error() -> None:
    client = _client(httpx.Response(503, json=_BODY, headers={"Retry-After": "120"}))
    # これまでの `except APIError` でも捕まる
    with pytest.raises(APIError) as exc:
        client.jobs.status("j-1")
    err = exc.value
    assert isinstance(err, MaintenanceError)
    assert (err.status_code, err.code, err.message) == (503, "MAINTENANCE", "Under maintenance.")
    assert err.retry_after == 120


@pytest.mark.parametrize(
    "status_code,body",
    [
        (503, {"error": {"code": "SERVICE_UNAVAILABLE", "message": "x"}}),
        (503, {"message": "Service Unavailable"}),
        (500, _BODY),
    ],
)
def test_other_server_errors_stay_plain_api_error(status_code: int, body: dict) -> None:
    client = _client(httpx.Response(status_code, json=body, headers={"Retry-After": "120"}))
    with pytest.raises(APIError) as exc:
        client.jobs.status("j-1")
    assert type(exc.value) is APIError


@pytest.mark.parametrize(
    "header,expected",
    [
        (None, None),
        ("0", 0),
        ("", None),
        ("-5", None),
        ("1.5", None),
        ("soon", None),
        ("9" * 5000, None),
        ("Wed, 99 Foo 2026 00:00:00 GMT", None),
        ("Mon, 01 Jan 99999999999 00:00:00 GMT", None),
        ("Wed, 21 Oct 2015 07:28:00 GMT", 0),
    ],
)
def test_retry_after_is_seconds_or_none(header: str | None, expected: int | None) -> None:
    headers = {} if header is None else {"Retry-After": header}
    with pytest.raises(MaintenanceError) as exc:
        _client(httpx.Response(503, json=_BODY, headers=headers)).jobs.status("j-1")
    assert exc.value.retry_after == expected


def test_retry_after_http_date_becomes_remaining_seconds() -> None:
    at = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=600), usegmt=True)
    with pytest.raises(MaintenanceError) as exc:
        _client(httpx.Response(503, json=_BODY, headers={"Retry-After": at})).jobs.status("j-1")
    assert exc.value.retry_after is not None
    assert 590 <= exc.value.retry_after <= 600


# --- 投入は送り直さない ---


def test_submission_is_not_resent_on_maintenance() -> None:
    seen: list[httpx.Request] = []
    client = _client(httpx.Response(503, json=_BODY, headers={"Retry-After": "0"}), seen)
    with pytest.raises(MaintenanceError):
        client.analyze.ship(scene_id="S1A_X")
    assert len(seen) == 1


# --- wait() は待ち続ける ---


@pytest.mark.parametrize("retry_after,slept", [(120, 120), (5, 30), (None, 30)])
def test_wait_continues_through_maintenance(
    clock: FakeClock, retry_after: int | None, slept: int
) -> None:
    """待つ秒は Retry-After とポーリング間隔の大きいほう"""
    api = FakeApiClient(
        job_sequence=[
            make_job(status=JobStatus.PROCESSING),
            _maintenance(retry_after),
            make_job(status=JobStatus.COMPLETED),
        ],
        result={"features": []},
    )
    assert Client(api=api).jobs.wait("j-1", poll_interval=30) == {"features": []}
    assert clock.sleeps == [30, slept]


def test_wait_continues_when_result_download_hits_maintenance(clock: FakeClock) -> None:
    """完了を見たあとの結果の取得で止まっていても待つ。完了の通知は 1 回だけ"""
    api = FakeApiClient(
        next_job=make_job(status=JobStatus.COMPLETED),
        result={"features": []},
        result_errors=[_maintenance(60)],
    )
    polls: list[str] = []
    result = Client(api=api).jobs.wait("j-1", on_poll=lambda j: polls.append(j.status.value))
    assert result == {"features": []}
    assert clock.sleeps == [60]
    assert polls == ["completed"]


_LULC_DONE = make_job(status=JobStatus.COMPLETED, result_path="s3://b/j-1/result.zip")


def test_wait_archive_continues_through_maintenance(clock: FakeClock) -> None:
    """zip の結果でも、問い合わせと取得のどちらで止まっても待つ。既定の間隔も wait と同じ"""
    api = FakeApiClient(
        job_sequence=[make_job(status=JobStatus.PROCESSING), _maintenance(60), _LULC_DONE],
        result_errors=[_maintenance(90)],
        archive=b"PKzip",
    )
    assert Client(api=api).jobs.wait_archive("j-1") == b"PKzip"
    assert clock.sleeps == [30, 60, 90]


def test_cli_waits_when_zip_download_hits_maintenance(clock: FakeClock, tmp_path: Path) -> None:
    """完了のあと zip を取る直前に止まっても、待って書き出す"""
    api = FakeApiClient(next_job=_LULC_DONE, result_errors=[_maintenance(60)], archive=b"PKzip")
    out_file = tmp_path / "lulc.zip"
    assert main(["jobs", "wait", "j-1", "-o", str(out_file)], api=api) == 0
    assert out_file.read_bytes() == b"PKzip"
    assert clock.sleeps == [60]


def test_wait_honors_timeout_during_maintenance(clock: FakeClock) -> None:
    """Retry-After が timeout より長くても、timeout で抜ける"""
    api = FakeApiClient(job_sequence=[_maintenance(3600), _maintenance(3600)])
    with pytest.raises(JobTimeoutError) as exc:
        Client(api=api).jobs.wait("j-1", poll_interval=30, timeout=100)
    assert clock.now == 100
    assert isinstance(exc.value.__cause__, MaintenanceError)


@pytest.mark.parametrize("retry_after", [None, 0])
def test_wait_never_hammers_during_maintenance(clock: FakeClock, retry_after: int | None) -> None:
    """間隔 0 の指定でも、計画停止の間は休まず打ち続けない"""
    api = FakeApiClient(
        job_sequence=[_maintenance(retry_after), make_job(status=JobStatus.COMPLETED)]
    )
    Client(api=api).jobs.wait("j-1", poll_interval=0)
    assert clock.sleeps == [1]


def test_cli_says_once_per_outage_that_it_is_waiting(
    clock: FakeClock, capsys: pytest.CaptureFixture[str]
) -> None:
    """黙って止まったように見せない。同じ停止の間は繰り返さない"""
    processing = make_job(status=JobStatus.PROCESSING)
    api = FakeApiClient(
        job_sequence=[processing, _maintenance(5400), _maintenance(1800), processing]
        + [_maintenance(None), make_job(status=JobStatus.COMPLETED)],
    )
    assert main(["jobs", "wait", "j-1"], api=api) == 0
    lines = [line for line in capsys.readouterr().err.splitlines() if "maintenance" in line]
    assert lines == [
        "[j-1] SateAIs is under planned maintenance; still waiting (about 90 min left)",
        "[j-1] SateAIs is under planned maintenance; still waiting",
    ]


@pytest.mark.parametrize("columns,shows_minutes", [(40, False), (69, False), (70, True)])
def test_cli_spinner_stays_on_one_line_during_maintenance(
    monkeypatch: pytest.MonkeyPatch, columns: int, shows_minutes: bool
) -> None:
    """折り返すと、待つ間ずっと画面が流れる。狭い端末では短い文にする"""
    monkeypatch.setenv("COLUMNS", str(columns))
    spinner = SatelliteSpinner()
    _SpinnerProgress(spinner).on_maintenance(_maintenance(86_400))
    line = _render(3, spinner._status)[0]  # 点が最も多いコマ
    assert ("under maintenance" if shows_minutes else "API paused") in line
    assert ("1440 min" in line) is shows_minutes
    assert len(line) <= columns


def test_cli_spinner_measures_the_terminal_it_draws_on() -> None:
    """結果をファイルに送る（stdout が端末でない）ときも、描く先（stderr）の幅で決める"""
    pty = pytest.importorskip("pty")
    fcntl, termios = pytest.importorskip("fcntl"), pytest.importorskip("termios")
    main_fd, terminal_fd = pty.openpty()
    fcntl.ioctl(terminal_fd, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 50, 0, 0))
    with os.fdopen(main_fd), os.fdopen(terminal_fd, "w") as terminal:
        spinner = SatelliteSpinner(terminal)
        _SpinnerProgress(spinner).on_maintenance(_maintenance(5_400))
    assert spinner._status == "API paused"


@pytest.mark.parametrize("retry_after", [3_601, 86_400, 10**18])
def test_wait_rechecks_within_an_hour(clock: FakeClock, retry_after: int) -> None:
    """長い Retry-After でも 1 時間で確かめ直す（予定より早い再開に気づく。time.sleep は長すぎると OSError）"""
    api = FakeApiClient(
        job_sequence=[_maintenance(retry_after), make_job(status=JobStatus.COMPLETED)],
    )
    Client(api=api).jobs.wait("j-1")
    assert clock.sleeps == [3_600]


@pytest.mark.parametrize("status_code", [500, 503])
def test_wait_still_raises_other_server_errors(clock: FakeClock, status_code: int) -> None:
    api = FakeApiClient(job_sequence=[APIError(status_code, "INTERNAL_ERROR", "boom")])
    with pytest.raises(APIError) as exc:
        Client(api=api).jobs.wait("j-1")
    assert exc.value.status_code == status_code
    assert clock.sleeps == []
