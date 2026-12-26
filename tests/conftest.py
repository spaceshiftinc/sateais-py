"""テスト共通の Fake 実装

`ApiClient` Protocol を満たすインメモリの FakeApiClient。
Client / CLI のテストで HTTP 通信を排除するために使う。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import pytest

from sateais import ApiClient
from sateais._types import (
    AnalysisPreview,
    AnalysisRequest,
    Job,
    JobStatus,
    PreviewCredits,
)


@dataclass
class FakeApiClient:
    """Fake ApiClient

    Attributes:
        submitted: 投入された AnalysisRequest のリスト
        previewed: プレビューを要求された AnalysisRequest のリスト
        fetched: get_job() で問い合わせられた job_id のリスト
        fetched_results: get_job_result() で問い合わせられた job_id のリスト
        fetched_archives: get_job_result_archive() で問い合わせられた job_id のリスト
        next_job: get_job / submit_analysis が返す Job
        next_preview: preview_analysis が返す AnalysisPreview
        job_sequence: 指定されている場合、get_job 呼び出しごとに先頭から消費（例外なら送出）
        result: get_job_result が返す GeoJSON dict
        archive: get_job_result_archive が返す zip バイト列
        result_errors: 指定されている場合、結果の取得（GeoJSON / zip）ごとに先頭から消費して送出
        closed: close() が呼ばれたかのフラグ
    """

    submitted: list[AnalysisRequest] = field(default_factory=list)
    previewed: list[AnalysisRequest] = field(default_factory=list)
    fetched: list[str] = field(default_factory=list)
    fetched_results: list[str] = field(default_factory=list)
    fetched_archives: list[str] = field(default_factory=list)
    next_job: Job | None = None
    next_preview: AnalysisPreview | None = None
    job_sequence: list[Job | Exception] = field(default_factory=list)
    result: dict[str, Any] = field(default_factory=dict)
    archive: bytes = b"PK\x03\x04fake"
    result_errors: list[Exception] = field(default_factory=list)
    closed: bool = False

    def submit_analysis(self, request: AnalysisRequest) -> Job:
        self.submitted.append(request)
        assert self.next_job is not None, "FakeApiClient.next_job not set"
        return self.next_job

    def preview_analysis(self, request: AnalysisRequest) -> AnalysisPreview:
        self.previewed.append(request)
        assert self.next_preview is not None, "FakeApiClient.next_preview not set"
        return self.next_preview

    def get_job(self, job_id: str) -> Job:
        self.fetched.append(job_id)
        if self.job_sequence:
            item = self.job_sequence.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        assert self.next_job is not None, "FakeApiClient.next_job not set"
        return self.next_job

    def get_job_result(self, job_id: str) -> dict[str, Any]:
        self.fetched_results.append(job_id)
        if self.result_errors:
            raise self.result_errors.pop(0)
        return self.result

    def get_job_result_archive(self, job_id: str) -> bytes:
        self.fetched_archives.append(job_id)
        if self.result_errors:
            raise self.result_errors.pop(0)
        return self.archive

    def close(self) -> None:
        self.closed = True


@dataclass
class FakeClock:
    """sleep した分だけ進む時計（wait の待ち時間を実時間なしで検証する）"""

    now: float = 0.0
    sleeps: list[float] = field(default_factory=list)

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    fake = FakeClock()
    monkeypatch.setattr(time, "sleep", fake.sleep)
    monkeypatch.setattr(time, "monotonic", lambda: fake.now)
    return fake


def make_job(
    job_id: str = "j-1",
    status: JobStatus = JobStatus.PENDING,
    **extra: Any,
) -> Job:
    """テスト用の Job 生成ヘルパー"""
    return Job(job_id=job_id, status=status, **extra)


def make_preview(
    endpoint_id: str = "ship",
    *,
    estimated: float | None = 1.0,
    balance: float | None = 100.0,
    sufficient: bool | None = True,
    **extra: Any,
) -> AnalysisPreview:
    """テスト用の AnalysisPreview 生成ヘルパー"""
    return AnalysisPreview(
        endpoint_id=endpoint_id,
        credits=PreviewCredits(estimated=estimated, balance=balance, sufficient=sufficient),
        **extra,
    )


# Protocol 適合の静的確認（mypy がチェック）
_a: ApiClient = FakeApiClient()
