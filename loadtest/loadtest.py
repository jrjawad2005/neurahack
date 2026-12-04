"""Load test (stdlib only): closed-loop virtual users against three meaningful paths. Writes docs/LOADTEST.md.

  python loadtest/loadtest.py --base http://localhost:8000 --users 10 25 50 --seconds 15

Paths:
  GET  /api/queue                      dashboard backend (latest ranked queue with evidence)
  POST /api/rerank                     prioritization: snapshot -> intel service (3 roles + fusion + ranking) -> stored run
  POST /api/ingest/reports?rank=0      ingest: schema validation + idempotent insert of a new report
"""
from __future__ import annotations

import argparse
import json
import os
import random
import statistics
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def call(method: str, url: str, body: bytes | None = None) -> tuple[int, float]:
    req = urllib.request.Request(url, data=body, method=method, headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            r.read()
            return r.status, time.perf_counter() - t0
    except urllib.error.HTTPError as e:
        return e.code, time.perf_counter() - t0
    except Exception:  # noqa: BLE001
        return 0, time.perf_counter() - t0


_counter = iter(range(10**9))
_lock = threading.Lock()


def report_body() -> bytes:
    with _lock:
        n = next(_counter)
    dma = random.choice(["DMA-UTT-011", "DMA-MOT-012", "DMA-BRD-005"])
    return json.dumps({"rows": [{"report_id": f"RPT-LT-{os.getpid()}-{n:07d}", "ts": "2025-11-27T10:00:00Z", "channel": "app",
                                 "text": "load test report: low pressure", "language": "en", "landmark": "", "dma_id_hint": dma,
                                 "lat": "", "lon": "", "duplicate_of": ""}]}).encode()


PATHS = {
    "GET /api/queue": lambda base: call("GET", base + "/api/queue"),
    "POST /api/rerank": lambda base: call("POST", base + "/api/rerank", b"{}"),
    "POST /api/ingest/reports": lambda base: call("POST", base + "/api/ingest/reports?rank=0", report_body()),
}


def run_level(base: str, path: str, users: int, seconds: float) -> dict:
    lat, codes = [], []
    stop = time.time() + seconds

    def worker():
        while time.time() < stop:
            code, dt = PATHS[path](base)
            with _lock:
                lat.append(dt)
                codes.append(code)

    ts = [threading.Thread(target=worker) for _ in range(users)]
    t0 = time.time()
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    wall = time.time() - t0
    lat_ms = sorted(x * 1000 for x in lat)
    q = lambda p: lat_ms[min(len(lat_ms) - 1, int(p * len(lat_ms)))] if lat_ms else float("nan")  # noqa: E731
    errors = sum(1 for c in codes if c == 0 or c >= 500 or (c >= 400 and c != 422))
    return {"path": path, "users": users, "requests": len(codes), "rps": len(codes) / wall, "p50": q(0.50), "p95": q(0.95),
            "p99": q(0.99), "max": lat_ms[-1] if lat_ms else float("nan"), "mean": statistics.fmean(lat_ms) if lat_ms else 0,
            "errors": errors, "error_rate": errors / max(1, len(codes))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--users", type=int, nargs="+", default=[10, 25, 50])
    ap.add_argument("--seconds", type=float, default=15)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "LOADTEST.md"))
    a = ap.parse_args()
    results = []
    for path in PATHS:
        for u in a.users:
            r = run_level(a.base, path, u, a.seconds)
            results.append(r)
            print(f"{path:38} users={u:3} n={r['requests']:6} rps={r['rps']:7.1f} p50={r['p50']:7.1f}ms "
                  f"p95={r['p95']:7.1f}ms p99={r['p99']:7.1f}ms errors={r['errors']} ({100 * r['error_rate']:.2f}%)")
    ready = json.loads(urllib.request.urlopen(a.base + "/ready").read())
    lines = ["# Load-test report", "",
             f"Run at {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} with `python loadtest/loadtest.py "
             f"--base {a.base} --users {' '.join(map(str, a.users))} --seconds {a.seconds:g}`.", "",
             "Method: closed-loop virtual users (each sends its next request as soon as the previous one returns) for "
             f"{a.seconds:g} s per level; latency is measured client-side end to end. Errors = connection failures, 5xx, "
             "or 4xx other than 422 (a 422 is a correctly rejected invalid row). Intel mode at test time: "
             f"`{ready['checks'].get('intel')}`, breaker `{ready['breaker']['state']}`.", "",
             "| Path | Users | Requests | Req/s | p50 ms | p95 ms | p99 ms | Max ms | Errors | Error rate |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| `{r['path']}` | {r['users']} | {r['requests']} | {r['rps']:.1f} | {r['p50']:.1f} | {r['p95']:.1f} | "
                     f"{r['p99']:.1f} | {r['max']:.1f} | {r['errors']} | {100 * r['error_rate']:.2f}% |")
    lines += ["", "Paths: `GET /api/queue` is the dashboard backend; `POST /api/rerank` is the full prioritization path "
              "(snapshot from SQLite → intel service: 3 roles, fusion, ranking → stored versioned run); "
              "`POST /api/ingest/reports` is schema-validated, idempotent ingest of a new report.",
              "", "Notes: single api process with SQLite (one writer at a time, WAL). Prioritization runs are serialised "
              "by design (one consistent run at a time), so their latency grows with concurrency while the error rate "
              "stays at zero; reads are served concurrently. Server-side histograms for the same period are at `/metrics` "
              "(`nrw_http_request_duration_seconds`, `nrw_ranking_latency_seconds`)."]
    with open(a.out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("wrote", a.out)


if __name__ == "__main__":
    main()
