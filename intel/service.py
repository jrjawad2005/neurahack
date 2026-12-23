"""The `intel` HTTP service: stateless, POST /score with a snapshot -> ranked run. Never touches the database."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time

try:
    from fastapi import FastAPI as _App
    FRAMEWORK = "FastAPI"
except ImportError:                    # pragma: no cover
    from starlette.applications import Starlette as _App
    FRAMEWORK = "Starlette (FastAPI not installed)"
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route

from . import citizen, pipeline

_RATE_CACHE: dict = {}
STATS = {"requests": 0, "errors": 0, "latency_sum": 0.0}


def _log(event, **f):
    sys.stdout.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "service": "intel",
                                 "event": event, **f}) + "\n")
    sys.stdout.flush()


def report_rates(snap: dict) -> dict:
    hist = snap.get("report_history") or []
    key = hashlib.sha256(json.dumps(sorted(r["report_id"] for r in hist)).encode()).hexdigest()
    if key not in _RATE_CACHE:
        dmas = {d["dma_id"]: {"centroid_lat": float(d["centroid_lat"]), "centroid_lon": float(d["centroid_lon"])} for d in snap["dmas"]}
        res = citizen.Resolver(dmas, snap["gazetteer"], snap.get("polygons"))
        if hist:
            from datetime import datetime, timedelta
            start = min(r["ts"] for r in hist)[:10] + "T00:00:00Z"
            last = datetime.strptime(max(r["ts"] for r in hist)[:10], "%Y-%m-%d") + timedelta(days=1)
            _RATE_CACHE[key] = citizen.history_rates(hist, res, start, last.strftime("%Y-%m-%dT00:00:00Z"))
        else:
            _RATE_CACHE[key] = {}
    return _RATE_CACHE[key]


def score(snap: dict) -> dict:
    snap = dict(snap)
    snap["report_rates"] = report_rates(snap)
    return pipeline.run(snap)


async def score_route(request: Request):
    t0 = time.perf_counter()
    STATS["requests"] += 1
    try:
        snap = await request.json()
        out = score(snap)
        dt = time.perf_counter() - t0
        STATS["latency_sum"] += dt
        _log("score", as_of=snap.get("as_of"), items=len(out["items"]), latency_ms=round(dt * 1000, 1),
             disabled_roles=snap.get("disabled_roles"))
        return JSONResponse(out)
    except Exception as e:  # noqa: BLE001
        STATS["errors"] += 1
        _log("score.error", error=repr(e))
        return JSONResponse({"error": repr(e)}, status_code=500)


async def health(request: Request):
    return JSONResponse({"status": "ok", "service": "intel", "model_version": pipeline.MODEL_VERSION, "framework": FRAMEWORK,
                         "database_access": "none (stateless)"})


async def metrics(request: Request):
    n = max(1, STATS["requests"])
    return PlainTextResponse(
        "# TYPE nrw_intel_requests_total counter\n"
        f"nrw_intel_requests_total {STATS['requests']}\n"
        "# TYPE nrw_intel_errors_total counter\n"
        f"nrw_intel_errors_total {STATS['errors']}\n"
        "# TYPE nrw_intel_latency_seconds_avg gauge\n"
        f"nrw_intel_latency_seconds_avg {STATS['latency_sum'] / n:.6f}\n", media_type="text/plain; version=0.0.4")


app = _App(routes=[Route("/score", score_route, methods=["POST"]), Route("/health", health), Route("/metrics", metrics)])

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8001")), log_level="warning")
