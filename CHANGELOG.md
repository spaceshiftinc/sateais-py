# Changelog

このプロジェクトの主要な変更は本ファイルに記録します。
形式は [Keep a Changelog](https://keepachangelog.com/) に準じ、バージョニングは
[Semantic Versioning](https://semver.org/) に従います。

## [Unreleased]

## [0.3.0] - 2026-12-26

Sentinel-2 を使う土地利用・土地被覆分類（LULC）と盛土検知、計画停止への対応が主な内容。API の
`POST /api/v1/analyze/lulc` / `POST /api/v1/analyze/embankment` と
`GET /api/v1/jobs/{job_id}/result.zip` に追随する。

### Added

- SDK: `client.analyze.embankment(polygon=, date_start=, date_end=)` /
  `client.preview.embankment(...)`（盛土検知の Sentinel-2 版。結果は GeoJSON）。
  `satellite_id` の既定は `"sentinel-2"`。ALOS-2 版（`before_tif_id` + `after_tif_id`）は未対応
- SDK: `AnalysisType.EMBANKMENT`、`AnalysisType.fixed_satellite_id` /
  `AnalysisType.accepts_orbit_direction`
- CLI: `sateais analyze embankment` / `sateais preview embankment`
  （`--polygon` / `--date-start` / `--date-end`）
- SDK: `client.analyze.lulc(polygon=, month=)` / `client.preview.lulc(...)`。
  `satellite_id` の既定は `"sentinel-2"`（API が要求する値）
- SDK: `AnalysisType.LULC`、`AnalysisRequest.month`、`AnalysisType.requires_month` /
  `AnalysisType.default_satellite_id`
- SDK: 結果が zip アーカイブのジョブ向けに `client.jobs.result_archive()` /
  `client.jobs.wait_archive()`（いずれも `bytes` を返す）と `Job.result_is_archive`
- CLI: `sateais analyze lulc` / `sateais preview lulc`（`--polygon` / `--month`）。
  `--json` でも `month` を受け付ける
- CLI: `jobs result` / `jobs wait` / `analyze --wait` は結果が zip のジョブなら `-o FILE` に
  バイナリで書き出す（`-o` なしはエラー。`analyze lulc --wait` は投入前に弾く）
- SDK: 計画停止の応答（503 `MAINTENANCE`）を表す例外 `MaintenanceError` を追加。`APIError` の
  サブクラスなので、今の `except APIError` はそのまま効く。`retry_after` で `Retry-After` を秒の整数で
  読める（秒と HTTP の日付の両方を受け、無い・読めないときは `None`）。投入は、二重の投入を避けるため
  自動で送り直さない

### Changed

- **破壊的変更**: `ApiClient` Protocol に `get_job_result_archive()` を追加。独自実装を
  `Client(api=...)` に注入している場合は同メソッドの追加が必要（0.x のため minor で出す）
- `AnalysisRequest.validate()` が lulc 以外の種別での `month` 指定を拒否する
- `client.jobs.wait()` は結果が zip のジョブで、GeoJSON の取得を試みず `SateAIsError` を送出し
  `wait_archive()` を案内する（従来は JSON デコード失敗の `APIError` になっていた）
- CLI: `jobs result` は結果の形式を判定するため、取得前にジョブの状態を 1 回問い合わせる
- SDK / CLI: `jobs.wait()` の `poll_interval` と CLI の `--poll-interval` の既定を 10 秒から 30 秒に変更。
  指定した値は今のまま効く
- SDK / CLI: `jobs.wait()` / `jobs.wait_archive()` は、計画停止の応答が返ってもジョブを失敗にせず、`Retry-After`（1 時間まで）と
  `poll_interval` の大きいほうの秒（1 秒以上）だけ待って続ける。ほかの 5xx は今のまま例外になる
- CLI: `jobs wait` と `analyze --wait` は、計画停止の間も待ち続け、そのことと再開の目安を stderr に出す
  （前は終了コード 7 で終わっていた）。待つ時間を限るには `--timeout` を付ける
- SDK: 既定の間隔が延びたため、未知のステータスが続いて `UnknownJobStatusError` になるまでの時間も
  約 100 秒から約 300 秒に延びる（回数の `max_unknown_polls=10` は同じ）

### Fixed

- SDK / CLI: `jobs.wait()` が、`timeout` の残りより `poll_interval` が長いときに `timeout` を過ぎるまで
  待っていた。残りの秒だけ待ち、最後に 1 回確かめてから `JobTimeoutError` を送出する

## [0.2.0] - 2026-09-01

投入前プレビューへの対応が主な内容。API の `POST /api/v1/analyze/{endpoint}/preview`
（api-orchestrator PR #288〜#295）に追随する。

### Added

- SDK: 投入前プレビュー `client.preview.*`（ship / oilslick / newbuilding / disappearbuilding /
  timeseries）。`client.analyze.*` と同じ引数で、ジョブを作らず・クレジットを消費せずに
  解析される見込みの範囲（`coverage`）と消費見込み（`credits`）を返す。残高不足は例外ではなく
  `credits.sufficient=False` で返る
- SDK: プレビューのエンティティ `AnalysisPreview` / `PreviewCredits` / `Coverage` /
  `CoverageMethod` / `SceneWarning` を public API に追加
- CLI: `sateais preview <endpoint>`（`analyze` と同じパラメータ・`--json` / `-o` に対応）
- CLI: 期間指定エンドポイント（newbuilding / disappearbuilding / timeseries）に
  `--orbit-direction` を追加。SDK は元から受け付けていたが CLI からは `--json` 経由でしか
  指定できず、軌道方向でシーン選定が変わるためプレビューと実際の投入が食い違いえた

### Changed

- **破壊的変更**: `ApiClient` Protocol に `preview_analysis()` を追加。独自実装を
  `Client(api=...)` に注入している場合は同メソッドの追加が必要。0.x のため minor を
  メジャー相当として扱う（方針は `CLAUDE.md` の「後方互換性」に明記した）
- `Analyze` の解析メソッドを、`Preview` と共有する内部基底クラス `_AnalysisEndpoints` に集約
  （public なシグネチャ・戻り値は変更なし）

### Fixed

- PEP 561 のマーカー `py.typed` を同梱。型ヒントは全て揃っているのにマーカーが無く、
  利用者側の mypy / pyright からは型が一切見えず（`module is installed, but missing
  library stubs or py.typed marker`）すべて `Any` に落ちていた

## [0.1.0] - 2026-07-13

初回の安定版リリース。内容は `0.1.0rc1` 〜 `0.1.0rc3` の累積で、RC からの機能変更はありません。

### Added

- SDK: `Client` ファサードと解析メソッド5種（ship / oilslick / newbuilding / disappearbuilding / timeseries）
- SDK: ジョブ管理 (`jobs.status` / `jobs.result` / `jobs.wait`)
- CLI: `sateais login`, `sateais analyze <endpoint>`, `sateais jobs {status,result,wait}`
- ファイルベース認証情報ストア（`~/.sateais/credentials`、パーミッション 0600）
- 環境変数 `SATEAIS_API_KEY` / `SATEAIS_BASE_URL` 対応
- AnalysisRequest のドメインルール検証
- 例外階層: `SateAIsError` → `APIError` 系 / `JobFailedError` / `JobTimeoutError` /
  `CredentialsNotFoundError` / `InvalidAnalysisRequestError` / `UnknownJobStatusError`
- 軽量 Hexagonal 構成（HTTP 通信のみ `ApiClient` Port で抽象化）
- `Sentinel-1C`（S1C）の相対軌道番号オフセット（172, ESA 定義）に対応

## [0.1.0rc3] - 2026-06-23

### Added

- 例外 `UnknownJobStatusError` を追加。`jobs.wait()` で未知ステータス（`UNKNOWN`）が
  `max_unknown_polls` 回連続した場合に送出し、既定の無限待機でのハングを防ぐ
- `Sentinel-1C`（S1C）の相対軌道番号オフセット（172, ESA 定義）に対応

### Fixed

- CLI: `-o/--output` の書き込み失敗・`login` の認証ファイル保存失敗（`OSError`）で
  生のトレースバックを露出せず、クリーンなエラーで終了コード 1 にするよう修正
- API 応答に `job_id` が欠落／非オブジェクトの場合に生の `KeyError` ではなく `APIError` を送出
- `get_job_result` が JSON 配列/スカラを受けた場合に `dict` 契約を守り `APIError` を送出
- `jobs.wait()` が未知ステータスを返し続けると無限ループしていた問題を修正（上記 `UnknownJobStatusError`）
- 待機アニメーションが `NO_COLOR` で完全停止していたのを修正（`NO_COLOR` は色のみ無効化し、アニメは継続）
- シーンID デコードで暦日として無効な日時を整形せず素の値で表示するよう修正

## [0.1.0rc2] - 2026-06-19

### Changed

- `Client(api=...)` 注入時は API キー解決を必須にせず、解決できなければ
  `client.api_key` を `None` とする（認証は注入した `ApiClient` の責務）
- 通信失敗（HTTP ステータスを持たないエラー）の CLI 終了コードを 7 → 1（一般エラー）に変更
- `Job` を不変（`frozen=True`）に変更
- HTTP `User-Agent` を `sateais-py/<version>` 形式に変更

### Fixed

- CLI `--json @FILE` で存在しないファイルを指定した際にトレースバックを露出せず
  クリーンなエラーメッセージで終了するよう修正
- API 応答ボディが非 JSON の場合に生の `ValueError` ではなく `APIError` を送出
- 認証ファイル保存時の権限を強化（ディレクトリ `0700`、書込み前から `0600`）
- ドキュメントの用語不整合を修正（`detect` → `analyze` 系へ統一）

## [0.1.0rc1] - 2026-06-17

### Added

- SDK: `Client` ファサードと解析メソッド5種（ship / oilslick / newbuilding / disappearbuilding / timeseries）
- SDK: ジョブ管理 (`jobs.status` / `jobs.result` / `jobs.wait`)
- CLI: `sateais login`, `sateais analyze <endpoint>`, `sateais jobs {status,result,wait}`
- ファイルベース認証情報ストア（`~/.sateais/credentials`、パーミッション 0600）
- 環境変数 `SATEAIS_API_KEY` / `SATEAIS_BASE_URL` 対応
- AnalysisRequest のドメインルール検証
- 例外階層: `SateAIsError` → `APIError` 系 / `JobFailedError` / `JobTimeoutError` / `CredentialsNotFoundError` / `InvalidAnalysisRequestError`
- 軽量 Hexagonal 構成（HTTP 通信のみ `ApiClient` Port で抽象化）
