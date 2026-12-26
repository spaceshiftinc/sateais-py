"""例外階層

SDK が送出する例外はすべて SateAIsError を継承する。
HTTP エラーは _http モジュールで APIError サブクラスへマップされる。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ._types import Job


class SateAIsError(Exception):
    """SDK の基底例外"""


class APIError(SateAIsError):
    """API がエラーレスポンスを返した

    Attributes:
        status_code: HTTPステータスコード
        code: APIエラーコード（VALIDATION_ERROR など）
        message: エラーメッセージ
    """

    def __init__(self, status_code: int, code: str | None, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        suffix = f"[{code}] " if code else ""
        super().__init__(f"HTTP {status_code}: {suffix}{message}")


class AuthenticationError(APIError):
    """認証エラー（401 / 403）"""


class ValidationError(APIError):
    """リクエスト形式が不正（400）"""


class InsufficientCreditsError(APIError):
    """クレジット不足（402）"""


class NotFoundError(APIError):
    """リソースが見つからない（404 / 410）"""


class RateLimitError(APIError):
    """レート制限超過（429）"""


class MaintenanceError(APIError):
    """計画停止のため API が受け付けを止めている（503 `MAINTENANCE`）

    投入でこの例外になったとき、ジョブは作られていない。SDK は自動で送り直さない。

    Attributes:
        retry_after: 再開の目安までの秒数（`Retry-After` ヘッダ）。無い・読めないときは None
    """

    def __init__(
        self,
        status_code: int,
        code: str | None,
        message: str,
        *,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(status_code, code, message)
        self.retry_after = retry_after


class JobFailedError(SateAIsError):
    """ジョブが failed 状態で終了した

    Attributes:
        job: 失敗した Job エンティティ
    """

    def __init__(self, job: Job) -> None:
        self.job = job
        code = job.error_code or "UNKNOWN"
        msg = job.error_message or "(no message)"
        super().__init__(f"Job {job.job_id} failed: [{code}] {msg}")


class JobTimeoutError(SateAIsError):
    """ジョブがタイムアウト時間内に完了しなかった"""


class UnknownJobStatusError(SateAIsError):
    """ジョブのステータスが未知（UNKNOWN）のまま連続して解決しなかった

    API が認識できないステータスを返し続けている状態。既定の無限待機では
    completed/failed にならない限り永久にポーリングし続けてしまうため、
    UNKNOWN が一定回数連続した時点でハングを避けるために送出する。
    """


class CredentialsNotFoundError(SateAIsError):
    """APIキーが解決できなかった"""


class InvalidAnalysisRequestError(SateAIsError):
    """AnalysisRequest のパラメータ組み合わせが不正"""
