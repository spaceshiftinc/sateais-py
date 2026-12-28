# sateais

[日本語](https://github.com/spaceshiftinc/sateais-py/blob/v0.3.0/README.md) | **English**

The official Python SDK and CLI for SateAIs. It provides unified programmatic and
command-line access to the SAR satellite image analysis APIs (ship detection,
oil slick detection, new / disappeared building detection, and time-series change
detection), plus land use / land cover (LULC) classification and embankment detection
that use Sentinel-2.

```bash
pip install sateais
```

This package includes **both the SDK and the CLI**.

## Quickstart

```python
from sateais import Client

client = Client()                                  # credentials resolved automatically
job = client.analyze.ship(scene_id="S1A_IW_GRDH_...")
result = client.jobs.wait(job.job_id)              # synchronous polling until completion
print(len(result["features"]), "ships detected")
```

```bash
sateais login --api-key sk_live_xxxxx
sateais analyze ship --scene-id S1A_IW_GRDH_... --wait -o ships.geojson
```

To see which area would be analyzed and what it would cost before submitting, use
[Preview before submitting](#preview-before-submitting).

## Authentication

API keys can be issued from the [SateAIs Console](https://console.spcsft.com).

Resolution order: `api_key` argument > `SATEAIS_API_KEY` environment variable > `~/.sateais/credentials`

```bash
sateais login --api-key sk_live_xxxxx     # → ~/.sateais/credentials (0600)
# or
export SATEAIS_API_KEY=sk_live_xxxxx
```

## SDK

### Analysis methods

| Method | Input pattern |
|---|---|
| `client.analyze.ship(...)` | `scene_id`, or `polygon`+`date` |
| `client.analyze.oilslick(...)` | Same as above |
| `client.analyze.newbuilding(...)` | `polygon`+`date_start`+`date_end` |
| `client.analyze.disappearbuilding(...)` | Same as above |
| `client.analyze.timeseries(...)` | Same as above |
| `client.analyze.lulc(...)` | `polygon`+`month` (result is a zip archive) |
| `client.analyze.embankment(...)` | `polygon`+`date_start`+`date_end` (Sentinel-2) |

See the [API reference](https://docs.spcsft.com/) for detailed parameters.

### Preview before submitting

`client.preview.*` takes the **same arguments** as `client.analyze.*` and returns which
area would be analyzed and how many credits it would consume, without creating a job.
No credits are spent.

The polygon you specify and the area actually analyzed do not always match (scenes may
not cover the whole area), so checking beforehand lets you widen the period or split the
area instead of finding out after submission.

```python
preview = client.preview.newbuilding(
    polygon="POLYGON((139.0 35.0, 139.11 35.0, 139.11 35.09, 139.0 35.09, 139.0 35.0))",
    date_start="2025-01-01",
    date_end="2025-06-30",
)

preview.area_sqkm            # estimated analyzed area (km²)
preview.credits.estimated    # estimated cost. None means "not determinable yet", not 0
preview.credits.balance      # current balance
preview.credits.sufficient   # whether the balance covers it. None if estimated is None
preview.credits.shortfall    # missing amount. 0.0 if sufficient, None if undeterminable

if preview.coverage is not None:                 # not returned for some inputs (see below)
    preview.coverage.ratio                       # fraction of the requested area (0.0-1.0)
    preview.coverage.requested_area_sqkm         # area you requested (km²)
    preview.coverage.polygon                     # WKT of the analyzed area, reusable as input

for w in preview.warnings:                       # warnings known before submission
    print(w.code, w.message)

if preview.credits.sufficient:
    job = client.analyze.newbuilding(...)        # submit with the same arguments
```

- An insufficient balance is **not** an error here (`credits.sufficient=False`); only submission raises `InsufficientCreditsError`
- Validation other than the balance runs the same functions in the same order as submission, so **if the preview passes, submission almost always passes** (the exceptions depend on the state at submission time: the concurrency limit `429` and an insufficient balance `402`)
- The estimate comes from the requested area while billing uses the actual processed area (NoData excluded), so **actual usage never exceeds the estimate**
- `coverage` is returned for inputs that specify a `polygon` (not for `scene_id` inputs, and not when the scene search is unavailable). `None` means "cannot be determined", which is different from "100% will be analyzed" (`ratio=1.0`)
- For inputs where the billed area is not the requested polygon (e.g. `scene_id`), `credits.estimated` is `None` and `warnings` contains `CREDITS_NOT_ESTIMABLE`

### Land use / land cover (LULC)

Classifies every 10 m pixel into 15 classes from a year of Sentinel-2 and Sentinel-1 imagery.
The result is a zip archive (`classes.tif` / `class_stats.json` / `legend.json` /
`visual.png`), not GeoJSON, so use `jobs.wait_archive()` / `jobs.result_archive()` to get it
as bytes.

```python
from pathlib import Path

polygon = "POLYGON((136.27 36.23, 136.37 36.23, 136.37 36.33, 136.27 36.33, 136.27 36.23))"
preview = client.preview.lulc(polygon=polygon, month="2026-08")   # estimated on the bounding box
job = client.analyze.lulc(polygon=polygon, month="2026-08")       # analyses 2025-09 to 2026-08
Path("lulc.zip").write_bytes(client.jobs.wait_archive(job.job_id))
```

- `month` is the last month of the 12-month period (`YYYY-MM`): **even months only**, `2018-02` or later, and already ended
- The polygon's **whole bounding box** is analysed and billed (bounding-box area 0.5–700 km²). Keep AOIs close to a rectangle
- `satellite_id` must be `"sentinel-2"` (the default; Sentinel-1 is also used internally, but permission is checked on Sentinel-2)
- `scene_id` / `date*` / `orbit_direction` are not accepted
- Calling `jobs.wait()` on a job with a zip result raises `SateAIsError` pointing to `wait_archive()`

### Embankment detection

Compares two low-cloud Sentinel-2 scenes, one picked near each end of the period, and returns
areas that look like embankments (raised ground) as polygons. The result is GeoJSON like the
other detection APIs (properties: `area_sqm` / `confidence`), so use `jobs.wait()` /
`jobs.result()`.

```python
polygon = "POLYGON((136.85 35.10, 136.95 35.10, 136.95 35.18, 136.85 35.18, 136.85 35.10))"
preview = client.preview.embankment(polygon=polygon, date_start="2025-05-01", date_end="2026-05-01")
job = client.analyze.embankment(polygon=polygon, date_start="2025-05-01", date_end="2026-05-01")
geojson = client.jobs.wait(job.job_id)
```

- The area is measured on the polygon's **bounding box** and must be 0.1–12,500 km². There is no limit on the length of the period
- **Only one Sentinel-2 tile is analysed.** If the AOI spans tiles, the part outside the chosen
  tile is neither analysed nor billed. Check the analysed share with the preview's `coverage`
  before submitting (the estimate is based on that area)
- `satellite_id` must be `"sentinel-2"` (the default). `orbit_direction` is not accepted
- Only the Sentinel-2 variant is supported. The ALOS-2 variant (comparing two uploaded GeoTIFFs)
  is not available from the SDK

### Job management

```python
job = client.jobs.status(job_id)            # fetch the current state once
geojson = client.jobs.result(job_id)        # result of a completed job
geojson = client.jobs.wait(
    job_id,
    poll_interval=30,                       # seconds (default 30)
    timeout=600,                            # seconds, None for no limit
    on_poll=lambda j: print(j.status),      # progress callback
)
data = client.jobs.result_archive(job_id)   # zip result (lulc) as bytes
data = client.jobs.wait_archive(job_id)     # same, after waiting (same arguments as wait)
job.result_is_archive                       # whether the result is a zip (known once completed)
```

During planned maintenance `wait()` / `wait_archive()` do not raise: they keep waiting, sleeping for the
larger of `Retry-After` (capped at one hour) and `poll_interval` (this time counts toward `timeout`).

### Exceptions

| Exception | Condition |
|---|---|
| `AuthenticationError` | 401 / 403 |
| `ValidationError` | 400 |
| `InsufficientCreditsError` | 402 |
| `NotFoundError` | 404 / 410 |
| `RateLimitError` | 429 |
| `MaintenanceError` | 503 `MAINTENANCE` (planned maintenance). `retry_after` holds the seconds until the expected resumption (`None` if unavailable) |
| `APIError` | Other HTTP errors |
| `JobFailedError` | Job failed during `wait()` |
| `JobTimeoutError` | `wait()` timed out |
| `CredentialsNotFoundError` | API key could not be resolved |
| `InvalidAnalysisRequestError` | Invalid combination of required parameters |

`MaintenanceError` is a subclass of `APIError`. The SDK never resends a submission
(`client.analyze.*`) automatically, to avoid duplicate jobs. Wait about `retry_after`
seconds and submit again.

## CLI

```bash
sateais login [--api-key sk_...]                  # save the API key (prompts if omitted)
sateais analyze <endpoint> [options] [--wait] [-o FILE]
sateais preview <endpoint> [options] [-o FILE]    # analyzed area and cost estimate, no job
sateais jobs status <job_id>
sateais jobs result <job_id> [-o FILE]           # -o is required for zip results (lulc)
sateais jobs wait   <job_id> [-o FILE] [--poll-interval N] [--timeout N]
sateais scene <scene_id>                          # decode a Sentinel-1 scene ID into its components
```

### Previewing before submission

`preview` takes the same parameters as `analyze` and prints the analyzed area and cost
estimate as JSON without creating a job. The exit code is 0 even when the balance is
insufficient (matching the API, which returns 200 for that case).

```bash
sateais preview newbuilding \
  --polygon "POLYGON((139.0 35.0, 139.11 35.0, 139.11 35.09, 139.0 35.09, 139.0 35.0))" \
  --date-start 2025-01-01 --date-end 2025-06-30
```

```json
{
  "endpoint_id": "newbuilding",
  "credits": { "estimated": 1.0, "balance": 480.0, "sufficient": true },
  "area_sqkm": 78.4,
  "coverage": {
    "method": "estimated",
    "requested_area_sqkm": 100.2,
    "ratio": 0.78,
    "polygon": "POLYGON ((139.000000 35.000000, ...))"
  },
  "warnings": [{ "code": "LOW_AOI_COVERAGE", "message": "Scenes cover only 78% of the requested area." }]
}
```

A `null` in `credits.estimated` means "not determinable before submission", not "free",
and a `null` `coverage` means "cannot be determined". Do not render them as 0 or 100%.

### Land use / land cover (LULC)

The result is a zip archive, so `--wait`, `jobs result` and `jobs wait` require `-o FILE`.
If `-o` is missing on `analyze lulc --wait`, the CLI fails before submitting (and before any
credits are consumed).

```bash
sateais preview lulc --polygon "POLYGON((...))" --month 2026-08
sateais analyze lulc --polygon "POLYGON((...))" --month 2026-08 --wait -o lulc.zip
```

### Embankment detection

```bash
sateais preview embankment --polygon "POLYGON((...))" --date-start 2025-05-01 --date-end 2026-05-01
sateais analyze embankment --polygon "POLYGON((...))" --date-start 2025-05-01 --date-end 2026-05-01 \
  --wait -o embankment.geojson
```

### Passing parameters as JSON

Instead of individual flags, `analyze` / `preview` parameters can be supplied together via
`--json`. When both are given, individual flags override the JSON values.

```bash
# Inline JSON string
sateais analyze ship --json '{"scene_id": "S1A_IW_GRDH_..."}'

# Read from a file (@ prefix)
sateais analyze timeseries --json @params.json

# Read from stdin (-)
cat params.json | sateais analyze newbuilding --json -

# Use JSON as a base and override individual fields with flags
sateais analyze ship --json @base.json --scene-id S1A_OTHER
```

Accepted keys: `satellite_id` / `scene_id` / `polygon` / `date` /
`date_start` / `date_end` / `date_direction` / `orbit_direction` / `month`.
Unknown keys raise an error.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Success |
| 1 | General error (e.g. invalid arguments) |
| 2 | Job failed |
| 3 | wait timed out |
| 4 | Authentication error (401/403, missing API key) |
| 5 | Insufficient credits (402) |
| 6 | Other 4xx |
| 7 | Server error (5xx) |
| 130 | Ctrl-C |

## Architecture

A lightweight Hexagonal design. Only HTTP communication is abstracted behind the
`ApiClient` Protocol, so it can be swapped out for tests or alternative transports.

```
__init__.py
   ↓
_client.py , cli.py        ← Client facade / CLI
   ↓
_http.py                   ← ApiClient Protocol + HttpApiClient
   ↓
_types.py , _errors.py     ← entities / exceptions
```

For details, see [docs/ARCHITECTURE.md](https://github.com/spaceshiftinc/sateais-py/blob/v0.3.0/docs/ARCHITECTURE.md), and [docs/CONTRIBUTING.md](https://github.com/spaceshiftinc/sateais-py/blob/v0.3.0/docs/CONTRIBUTING.md) for contributors.

## Support

For technical inquiries, please contact [console-support@spcsft.com](mailto:console-support@spcsft.com).

## License

MIT — see [LICENSE](https://github.com/spaceshiftinc/sateais-py/blob/v0.3.0/LICENSE).
