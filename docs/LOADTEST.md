# Load-test report

Run at 2026-12-04 06:56 UTC with `python loadtest/loadtest.py --base http://localhost:8000 --users 10 25 50 --seconds 15`.

Target: the **Docker Compose deployment** (`api` and `intel` in separate containers; re-rank crosses the container network) on a 2-vCPU machine, platform v1.1 (`intel-1.1`, `policy-1.0`).

Tool: the dependency-free load tool `loadtest/loadtest.py` (actually run, numbers below). The equivalent Locust profile `loadtest/locustfile.py` (`docker compose --profile loadtest up`) exercises the same two spec paths at 10/25/50 users; it could not be run in the build environment because Locust and its image could not be downloaded there, so no Locust numbers are reported.

Method: closed-loop virtual users (each sends its next request as soon as the previous one returns) for 15 s per level; latency is measured client-side end to end. Errors = connection failures, 5xx, or 4xx other than 422 (a 422 is a correctly rejected invalid row). Intel mode at test time: `ok`, breaker `closed`.

| Path | Users | Requests | Req/s | p50 ms | p95 ms | p99 ms | Max ms | Errors | Error rate |
|---|---|---|---|---|---|---|---|---|---|
| `GET /api/queue` | 10 | 8209 | 546.8 | 17.7 | 26.9 | 34.7 | 68.5 | 0 | 0.00% |
| `GET /api/queue` | 25 | 8326 | 554.1 | 44.4 | 61.2 | 72.7 | 89.6 | 0 | 0.00% |
| `GET /api/queue` | 50 | 8683 | 576.5 | 82.1 | 143.3 | 168.7 | 235.3 | 0 | 0.00% |
| `POST /api/rerank` | 10 | 815 | 53.8 | 182.8 | 208.9 | 219.3 | 238.8 | 0 | 0.00% |
| `POST /api/rerank` | 25 | 854 | 55.5 | 451.2 | 497.9 | 505.0 | 511.8 | 0 | 0.00% |
| `POST /api/rerank` | 50 | 872 | 55.2 | 923.3 | 976.8 | 989.8 | 1004.2 | 0 | 0.00% |
| `POST /api/ingest/reports` | 10 | 11263 | 750.5 | 12.8 | 19.2 | 24.2 | 37.7 | 0 | 0.00% |
| `POST /api/ingest/reports` | 25 | 7731 | 513.4 | 47.1 | 66.4 | 79.7 | 118.4 | 0 | 0.00% |
| `POST /api/ingest/reports` | 50 | 5858 | 387.1 | 123.1 | 180.9 | 218.1 | 280.2 | 0 | 0.00% |

Paths: `GET /api/queue` is the dashboard backend; `POST /api/rerank` is the full prioritization path (snapshot from SQLite → intel service: 3 roles, fusion, ranking → stored versioned run); `POST /api/ingest/reports` is schema-validated, idempotent ingest of a new report.

Notes: single api process with SQLite (one writer at a time, WAL). Prioritization runs are serialised by design (one consistent run at a time), so their latency grows with concurrency while the error rate stays at zero; reads are served concurrently. Server-side histograms for the same period are at `/metrics` (`nrw_http_request_duration_seconds`, `nrw_ranking_latency_seconds`).
