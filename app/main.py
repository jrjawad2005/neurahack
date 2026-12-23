"""`api` service: ingest, replay, ranking runs, cases, explanations, health/metrics and the operator UI."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import time
import urllib.request
from datetime import datetime, timedelta

try:                                   # FastAPI when installed (Docker / requirements.txt); plain Starlette otherwise.
    from fastapi import FastAPI as _App  # FastAPI is a Starlette subclass, so the same routes work under both.
    FRAMEWORK = "FastAPI"
except ImportError:                    # pragma: no cover - depends on the environment
    from starlette.applications import Starlette as _App
    FRAMEWORK = "Starlette (FastAPI not installed)"
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import activity as actlog, analytics, cases, crews, db, explain, ingest, service
from .events import BUS, sse, start_watcher, stop_watcher
from .logs import log
from .metrics import METRICS

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
VERSION = {"app": "nrw-command-platform 1.4", "policy_version": "policy-1.0", "model_version": "intel-1.1",
           "fallback_version": service.FALLBACK_VERSION, "api_framework": FRAMEWORK}
ENTITY_ALIAS = {"reports": "citizen_reports", "metrics": "dma_metrics", "pressure": "pressure_events"}


def ok(data, status=200):
    return JSONResponse(data, status_code=status)


def err(msg, status=400, **extra):
    return JSONResponse({"error": msg, **extra}, status_code=status)


class Timing:
    """Pure ASGI middleware (no response buffering, so the live event stream is not held back): request metrics and a
    JSON 500 for unhandled errors."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        t0, state = time.perf_counter(), {"status": 500, "started": False}

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                state["status"], state["started"] = message["status"], True
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as e:  # noqa: BLE001
            log("http.error", level="ERROR", path=scope.get("path"), error=repr(e))
            if not state["started"]:
                await JSONResponse({"error": "internal error", "detail": repr(e)}, status_code=500)(scope, receive, send_wrapper)
        finally:
            route = scope.get("route")
            path = getattr(route, "path", None) or scope.get("path", "")
            if scope.get("path", "").startswith("/api/") and scope.get("path") not in QUIET_PATHS:
                _log_request(scope, path, state["status"], time.perf_counter() - t0)
            if not path.startswith("/static") and path != "/api/events":
                METRICS.inc("http_requests_total", route=path, method=scope.get("method", ""), status=f"{state['status'] // 100}xx")
                METRICS.observe("http_request_duration_seconds", time.perf_counter() - t0, route=path)


QUIET_PATHS = {"/api/events", "/api/status", "/api/activity", "/api/activity-log", "/api/ui-events", "/api/health",
               "/api/ready", "/api/version"}


def _log_request(scope, route, status, secs):
    """Every API call that fetched (read) or changed (write) data goes into the activity log."""
    hdr = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
    pp = scope.get("path_params") or {}
    qs = (scope.get("query_string") or b"").decode("latin-1")[:120]
    method = scope.get("method", "GET")
    actlog.record("write" if method != "GET" else "read", type=route, method=method,
                    path=scope.get("path", "") + (f"?{qs}" if qs else ""), status=status, ms=round(secs * 1000, 1),
                    session_id=hdr.get("x-session"), actor=hdr.get("x-actor"), dma_id=pp.get("dma_id"),
                    case_id=pp.get("case_id"), crew_id=pp.get("crew_id"), level="error" if status >= 500 else
                    "warning" if status >= 400 else "info")


def _read_only():
    """Writes are refused while the database is (simulated) down: the screen shows the last good data read-only."""
    return err("The database is offline, so changes cannot be saved right now. Try again when it is back.", 503) \
        if service.FAULTS["db_down"] else None


async def _body(request):
    try:
        b = await request.json()
    except Exception:  # noqa: BLE001
        raise ValueError("request body must be JSON")
    if not isinstance(b, dict):
        raise ValueError("request body must be a JSON object")
    return b


def _as_of():
    return db.get_state("as_of")


def _actor(body):
    return body.get("actor") or "operator", body.get("actor_role") or "control_room_coordinator"


# ------------------------------------------------------------------ health / metrics / version
def health(request):
    return ok({"status": "ok", "service": "api"})


def ready(request):
    checks = {}
    try:
        db.one("SELECT 1 x")
        checks["database"] = "ok" if not service.FAULTS["db_down"] else "fault-injected"
    except Exception as e:  # noqa: BLE001
        checks["database"] = f"error: {e}"
    if service.INTEL_URL:
        try:
            with urllib.request.urlopen(service.INTEL_URL.rstrip("/") + "/health", timeout=1.5) as r:
                checks["intel"] = "ok" if r.status == 200 else f"status {r.status}"
        except Exception as e:  # noqa: BLE001
            checks["intel"] = f"unreachable: {type(e).__name__}"
    else:
        checks["intel"] = "in-process"
    if service.FAULTS["intel_down"]:
        checks["intel"] = "fault-injected"
    run = db.one("SELECT run_id, as_of, created_at, intelligence_status FROM ranking_run ORDER BY created_at DESC, rowid DESC LIMIT 1")
    status = "ok" if checks["database"] == "ok" and checks["intel"] in ("ok", "in-process") else "degraded"
    return ok({"status": status, "checks": checks, "breaker": service.BREAKER.info(), "as_of": _as_of(),
               "global_ingest_status": db.get_state("global_ingest_status", "ok"), "last_run": run, "faults": service.FAULTS,
               "auto_recovery_s": service.AUTO_RECOVER_S},
              200 if checks["database"] == "ok" else 503)


def status(request):
    """Tiny change-detector for the UI: when `fingerprint` changes, the screen reloads itself."""
    return ok(service.status())


SSE_MAX_S = float(os.environ.get("SSE_MAX_S", "45" if os.environ.get("VERCEL") else "300"))      # browsers reconnect automatically after this


async def events(request):
    """Server-Sent Events: every change the operator cares about, within ~0.5 s. Resumes from Last-Event-ID."""
    try:
        last = int(request.headers.get("last-event-id") or request.query_params.get("since") or BUS.seq)
    except ValueError:
        last = BUS.seq
    last = min(last, BUS.seq)          # server restarted (counter reset): resume from now; the hello event resyncs the screen

    async def stream():
        yield "retry: 1500\n\n"
        st = await run_in_threadpool(service.status)
        yield sse({"seq": BUS.seq, "type": "hello", "message": "", "level": "info", "ts": "", **st})
        nonlocal last
        t_end, idle = time.monotonic() + SSE_MAX_S, 0
        while time.monotonic() < t_end:
            if await request.is_disconnected():
                return
            evs = BUS.since(last)
            for e in evs:
                last = e["seq"]
                yield sse(e)
            idle = 0 if evs else idle + 1
            if idle >= 60:                             # ~15 s of silence: comment keeps proxies from closing it
                idle = 0
                yield ": keep-alive\n\n"
            await asyncio.sleep(0.25)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


def activity(request):
    n = min(200, int(request.query_params.get("n", "50")))
    return ok({"seq": BUS.seq, "events": BUS.recent(n)})


def metrics(request):
    return PlainTextResponse(service.METRICS.render(), media_type="text/plain; version=0.0.4")


def version(request):
    from intel import ranker
    return ok({**VERSION, "weights": ranker.WEIGHTS, "consistency_ratio": ranker.CONSISTENCY_RATIO, "criteria": ranker.CRITERIA,
               "leaflet_vendored": os.path.exists(os.path.join(STATIC, "vendor", "leaflet", "leaflet.js"))})


# ------------------------------------------------------------------ queue / dma / alerts
def queue(request):
    try:
        q = service.queue()
    except Exception as e:  # noqa: BLE001
        return err(f"queue unavailable: {e}", 503)
    slim = dict(q)
    slim["items"] = [{k: v for k, v in it.items() if k != "roles"} for it in q["items"]]
    for it, full in zip(slim["items"], q["items"]):
        r3 = (full.get("roles") or {}).get("citizen_nlp", {})
        it["report_summary"] = r3.get("summary")
    as_of = _as_of()
    try:
        slim["cases"] = db.q("SELECT p.*, c.crew_name FROM case_projection p LEFT JOIN crew c ON c.crew_id=p.crew_id "
                             "ORDER BY p.updated_at DESC")
        slim["crews"] = crews.roster(as_of)
        slim["crew_summary"] = crews.summary(as_of)
        slim["case_counts"] = cases.counts(as_of)
        _overlay_crews(slim["items"])
    except Exception:  # noqa: BLE001 - DB down: the queue is the last good snapshot; the counters stay as they were
        if not q.get("read_only"):
            raise
    return ok(slim)


def _overlay_crews(items):
    """An area whose case already has a crew shows that crew, not a new proposal."""
    on = {r["dma_id"]: r for r in db.q("SELECT a.dma_id, a.crew_id, a.case_id, c.crew_name FROM crew_assignment a "
                                       "JOIN crew c ON c.crew_id=a.crew_id WHERE a.released_at IS NULL")}
    for it in items:
        a = on.get(it["dma_id"])
        if a:
            it["crew"] = {"status": "assigned", "crew_id": a["crew_id"], "crew_name": a["crew_name"], "case_id": a["case_id"]}


def dma_detail(request):
    dma_id = request.path_params["dma_id"]
    d = db.one("SELECT * FROM dma WHERE dma_id=?", (dma_id,))
    if not d:
        return err("unknown DMA", 404)
    q = service.queue()
    item = next((i for i in q["items"] if i["dma_id"] == dma_id), None)
    if item:
        item = dict(item)
        _overlay_crews([item])
    as_of = _as_of()
    start = (datetime.strptime(as_of, "%Y-%m-%dT%H:%M:%SZ") - timedelta(days=35)).strftime("%Y-%m-%dT%H:%M:%SZ")
    series = db.q("SELECT observed_at,metered_consumption_kl,night_flow_kl_h,inflow_kl,flags_json,record_source FROM metric "
                  "WHERE dma_id=? AND observed_at BETWEEN ? AND ? ORDER BY observed_at", (dma_id, start, as_of))
    for s in series:
        s["flags"] = json.loads(s.pop("flags_json") or "[]")
    return ok({
        "dma": {**d, "polygon": json.loads(d["polygon_json"]) if d.get("polygon_json") else None},
        "item": item, "run": {k: q.get(k) for k in ("run_id", "as_of", "created_at", "model_version", "policy_version",
                                                    "intelligence_status", "read_only")},
        "series": series,
        "quality_events": db.q("SELECT * FROM data_quality_event WHERE dma_id=? ORDER BY effective_at", (dma_id,)),
        "sensors": db.q("SELECT * FROM sensor_status WHERE dma_id=? ORDER BY effective_at DESC, id DESC LIMIT 5", (dma_id,)),
        "work_orders": db.q("SELECT * FROM work_order WHERE dma_id=?", (dma_id,)),
        "cases": db.q("SELECT p.*, c.crew_name FROM case_projection p LEFT JOIN crew c ON c.crew_id=p.crew_id "
                      "WHERE p.dma_id=? ORDER BY p.status='closed', p.updated_at DESC", (dma_id,)),
        "critical_sites": db.q("SELECT * FROM critical_site WHERE dma_id=?", (dma_id,)),
    })


def alerts(request):
    dma_id = request.path_params["dma_id"]
    lang = request.query_params.get("lang", "en")
    q = service.queue()
    item = next((i for i in q["items"] if i["dma_id"] == dma_id), None)
    if not item:
        return err("unknown DMA", 404)
    return ok(explain.bangla(item, q) if lang == "bn" else explain.english(item, q))


def map_data(request):
    q = service.queue()
    items = {i["dma_id"]: i for i in q["items"]}
    dmas = db.q("SELECT dma_id,name,centroid_lat,centroid_lon,population_est,polygon_json FROM dma")
    for d in dmas:
        d["polygon"] = json.loads(d.pop("polygon_json")) if d.get("polygon_json") else None
        it = items.get(d["dma_id"], {})
        d.update({k: it.get(k) for k in ("rank", "priority", "verdict", "evidence_strength", "review_required")})
    reps = db.q("SELECT report_id,ts,lat,lon,dma_id_hint,text FROM report WHERE is_history=0 AND ts<=? AND lat IS NOT NULL", (_as_of(),))
    return ok({"dmas": dmas, "sites": db.q("SELECT * FROM critical_site"), "reports": reps,
               "landmarks": db.q("SELECT landmark_id,landmark,dma_id,lat,lon FROM landmark")})


def runs(request):
    return ok(db.q("SELECT run_id,replay_session_id,trigger,as_of,created_at,model_version,policy_version,intelligence_status,"
                   "fallback_used,latency_ms FROM ranking_run ORDER BY created_at DESC, rowid DESC LIMIT 50"))


# ------------------------------------------------------------------ cases
async def cases_route(request):
    if request.method == "GET":
        p = request.query_params
        try:
            rows = cases.listing(_as_of(), p.get("filter", "all"), p.get("sort", "updated"), p.get("q", ""),
                                 p.get("crew") or None, p.get("dma") or None)
        except ValueError as e:
            return err(str(e), 422)
        try:
            items = {i["dma_id"]: i for i in service.queue()["items"]}
        except Exception:  # noqa: BLE001
            items = {}
        for r in rows:
            it = items.get(r["dma_id"]) or {}
            r.update({"rank": it.get("rank"), "priority": it.get("priority"), "verdict": it.get("verdict")})
        if p.get("sort") == "priority":
            rows.sort(key=lambda r: (r["rank"] is None, r["rank"] or 0, r["case_id"]))
        return ok(rows)
    if (ro := _read_only()):
        return ro
    body = await request.json()
    if not body.get("dma_id"):
        return err("dma_id required")
    actor, role = _actor(body)
    q = service.queue()
    item = next((i for i in q["items"] if i["dma_id"] == body["dma_id"]), None)
    c = cases.create(body["dma_id"], actor, role, body.get("title") or (item["verdict"].replace("_", " ") if item else "case"),
                     body.get("next_step") or (item["action"]["text"] if item else "Review"), q.get("run_id"), _as_of())
    BUS.publish("case", f"Case {c['case_id']} opened for {body['dma_id']}", case_id=c["case_id"], dma_id=body["dma_id"],
                status=c["status"], actor=actor)
    return ok(c, 201)


async def case_transition(request):
    if (ro := _read_only()):
        return ro
    body = await request.json()
    actor, role = _actor(body)
    before = crews.crew_for_case(request.path_params["case_id"])
    try:
        c = cases.transition(request.path_params["case_id"], body.get("to", ""), actor, role, body.get("note", ""), _as_of(),
                             owner=body.get("owner"), sent_to=body.get("sent_to"), next_step=body.get("next_step"),
                             run_id=(service.latest_run() or {}).get("run_id"))
    except KeyError as e:
        return err(str(e), 404)
    except ValueError as e:
        return err(str(e), 409)
    BUS.publish("case", f"Case {c['case_id']} is now {c['status'].replace('_', ' ')}"
                + (f" (owner {c['owner']})" if c.get("owner") else ""), case_id=c["case_id"], dma_id=c["dma_id"], status=c["status"],
                actor=actor, crew_id=c.get("crew_id"))
    _crew_changed(before, c, actor)
    return ok(c)


def _crew_changed(before, c, actor):
    after = c.get("crew_id")
    if before == after:
        return
    if before:
        BUS.publish("crew", f"{before} is free again ({c['case_id']} {c['status'].replace('_', ' ')})", level="success",
                    crew_id=before, case_id=c["case_id"], dma_id=c["dma_id"], actor=actor)
    if after:
        BUS.publish("crew", f"{after} sent to {c['dma_id']} for {c['case_id']}", crew_id=after, case_id=c["case_id"],
                    dma_id=c["dma_id"], actor=actor)
    service.rank("crew change")                      # crew proposals for the other areas change with availability


def case_detail(request):
    cid = request.path_params["case_id"]
    c = db.one("SELECT p.*, d.name dma_name, d.zone_code FROM case_projection p LEFT JOIN dma d ON d.dma_id=p.dma_id "
               "WHERE p.case_id=?", (cid,))
    if not c:
        return err("case not found", 404)
    as_of = _as_of()
    item = None
    try:
        item = next((i for i in service.queue()["items"] if i["dma_id"] == c["dma_id"]), None)
    except Exception:  # noqa: BLE001
        pass
    roster = {r["crew_id"]: r for r in crews.roster(as_of)}
    crew = roster.get(c.get("crew_id")) if c.get("crew_id") else None
    hours_left = None
    if c.get("sla_due_at") and as_of:
        hours_left = round((datetime.strptime(c["sla_due_at"], "%Y-%m-%dT%H:%M:%SZ")
                            - datetime.strptime(as_of, "%Y-%m-%dT%H:%M:%SZ")).total_seconds() / 3600, 1)
    return ok({"case": c, "as_of": as_of, "hours_left": hours_left,
               "area": item and {k: item.get(k) for k in ("rank", "priority", "verdict", "evidence_strength", "review_required",
                                                          "action", "loss_proxy_kl_day", "crew")},
               "crew": crew and {k: crew[k] for k in ("crew_id", "crew_name", "crew_type", "state", "state_label", "lead",
                                                     "staff_on_duty", "job_count", "capacity")},
               "work_order": db.one("SELECT * FROM work_order WHERE wo_id=?", (c["wo_id"],)) if c.get("wo_id") else None,
               "history": cases.audit(cid),
               "crew_history": db.q("SELECT a.*, w.crew_name FROM crew_assignment a LEFT JOIN crew w ON w.crew_id=a.crew_id "
                                    "WHERE a.case_id=? ORDER BY a.id", (cid,)),
               "allowed": sorted(cases.TRANSITIONS.get(c["status"], []))})


def analytics_route(request):
    """Every chart's numbers, computed from the database on each call."""
    if service.FAULTS["db_down"]:
        return err("The database is offline; charts keep their last values.", 503)
    try:
        days = int(request.query_params.get("days", "14"))
    except ValueError:
        return err("days must be a number", 422)
    return ok(analytics.build(_as_of(), days))


DATA_KINDS = {
    "metrics": ("metric", "observed_at", ["observed_at", "dma_id", "inflow_kl", "metered_consumption_kl", "night_flow_kl_h",
                                          "flags_json", "ground_truth_tag", "record_source", "batch_id"]),
    "reports": ("report", "ts", ["ts", "report_id", "dma_id_hint", "channel", "language", "landmark", "text", "duplicate_of",
                                 "is_history", "record_source", "batch_id"]),
    "pressure": ("pressure_event", "ts_start", ["ts_start", "ts_end", "event_id", "dma_id", "severity", "pressure_kpa", "sensor_id",
                                                "feed_status", "record_source", "batch_id"]),
}


def data_history(request):
    """Every stored row of the history (real and generated), straight from the database, newest first."""
    kind = request.path_params["kind"]
    if kind not in DATA_KINDS:
        return err(f"kind must be one of {list(DATA_KINDS)}", 404)
    table, tcol, cols = DATA_KINDS[kind]
    p = request.query_params
    dcol = "dma_id_hint" if kind == "reports" else "dma_id"
    where, args = ["1=1"], []
    if p.get("dma"):
        where.append(f"{dcol}=?"); args.append(p["dma"])
    src = p.get("source", "all")
    if src == "generated":
        where.append("record_source LIKE 'generated%'")
    elif src == "real":
        where.append("(record_source IS NULL OR record_source NOT LIKE 'generated%')")
    if p.get("q"):
        where.append("(" + " OR ".join(f"CAST({c} AS TEXT) LIKE ?" for c in cols) + ")"); args += [f"%{p['q'][:60]}%"] * len(cols)
    w = " AND ".join(where)
    rows = db.q(f"SELECT {','.join(cols)} FROM {table} WHERE {w} ORDER BY {tcol} DESC, {dcol}", args)
    summ = db.one(f"SELECT COUNT(*) n, SUM(record_source LIKE 'generated%') gen, MIN({tcol}) first, MAX({tcol}) last FROM {table}") or {}
    if p.get("format") == "csv":
        import csv as _csv
        import io as _io
        buf = _io.StringIO(); wr = _csv.writer(buf); wr.writerow(cols)
        for r in rows:
            wr.writerow([r[c] for c in cols])
        return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename={kind}_history.csv"})
    return ok({"kind": kind, "rows": rows, "shown": len(rows), "total": summ.get("n") or 0, "generated": summ.get("gen") or 0,
               "real": (summ.get("n") or 0) - (summ.get("gen") or 0), "first": summ.get("first"), "last": summ.get("last"),
               "as_of": _as_of()})


def cases_summary(request):
    as_of = _as_of()
    return ok({"as_of": as_of, "cases": cases.counts(as_of), "crews": crews.summary(as_of)})


# ------------------------------------------------------------------ crews and staff
def crews_route(request):
    as_of = _as_of()
    return ok({"as_of": as_of, "crews": crews.roster(as_of), "summary": crews.summary(as_of),
               "roles": list(crews.ROLES), "member_status": list(crews.MEMBER_STATUS), "crew_status": list(crews.CREW_STATUS)})


async def crew_status(request):
    if (ro := _read_only()):
        return ro
    try:
        body = await _body(request)
        actor, role = _actor(body)
        c = crews.set_status(request.path_params["crew_id"], body.get("status", ""), actor, role, body.get("note", ""), _as_of(),
                             call_in=bool(body.get("call_in")), hours=body.get("hours") or 8)
    except KeyError as e:
        return err(str(e), 404)
    except ValueError as e:
        return err(str(e), 409)
    label = {"available": "available", "busy": "busy with other work", "off_shift": "off shift"}[c["status"]]
    BUS.publish("crew", f"{c['crew_name']} " + ("called in for an extra shift" if body.get("call_in") else f"marked {label}"),
                crew_id=c["crew_id"], actor=actor, level="info")
    service.rank("crew change")
    return ok(c)


def crew_history(request):
    cid = request.path_params["crew_id"]
    if not db.one("SELECT 1 FROM crew WHERE crew_id=?", (cid,)):
        return err("crew not found", 404)
    return ok({"events": crews.history(cid), "assignments": crews.assignments(cid)})


async def staff_route(request):
    if request.method == "GET":
        return ok(db.q("SELECT m.*, c.crew_name FROM crew_member m LEFT JOIN crew c ON c.crew_id=m.crew_id "
                       "ORDER BY m.crew_id, m.role != 'crew_lead', m.full_name"))
    if (ro := _read_only()):
        return ro
    try:
        body = await _body(request)
        actor, role = _actor(body)
        m = crews.add_member(body.get("crew_id", ""), body.get("full_name", ""), body.get("role", ""), actor, role, _as_of(),
                             body.get("duty_status") or "off_duty", body.get("phone_ext") or None)
    except ValueError as e:
        return err(str(e), 422)
    BUS.publish("staff", f"New staff member {m['member_id']} added to {m['crew_id']}", crew_id=m["crew_id"], actor=actor,
                level="success", member_id=m["member_id"])
    service.rank("crew change")
    return ok(m, 201)


async def staff_update(request):
    if (ro := _read_only()):
        return ro
    try:
        body = await _body(request)
        actor, role = _actor(body)
        m = crews.update_member(request.path_params["member_id"], actor, role, _as_of(), body.get("note", ""),
                                duty_status=body.get("duty_status"), role=body.get("role"), crew_id=body.get("crew_id"),
                                full_name=body.get("full_name"))
    except KeyError as e:
        return err(str(e), 404)
    except ValueError as e:
        return err(str(e), 422)
    BUS.publish("staff", f"Staff {m['member_id']} ({m['crew_id']}) is now {m['duty_status'].replace('_', ' ')}",
                crew_id=m["crew_id"], actor=actor, member_id=m["member_id"])
    service.rank("crew change")
    return ok(m)


# ------------------------------------------------------------------ activity log (clicks, events, reads and writes)
async def ui_events(request):
    try:
        body = await _body(request)
        n = actlog.clicks(body.get("session_id"), body.get("actor"), body.get("events") or [])
    except ValueError as e:
        return err(str(e), 422)
    return ok({"stored": n})


def activity_log(request):
    p = request.query_params
    try:
        limit = int(p.get("limit", "100"))
        before = int(p["before"]) if p.get("before") else None
    except ValueError:
        return err("limit and before must be numbers", 422)
    try:
        return ok(actlog.query(p.get("kind"), p.get("q", ""), limit, before, p.get("case"), p.get("crew"), p.get("dma"),
                                 p.get("session")))
    except Exception as e:  # noqa: BLE001
        return err(f"activity log unavailable: {e}", 503)


def activity_export(request):
    return Response(actlog.export_csv(request.query_params.get("kind")), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=activity_log.csv"})


def case_audit(request):
    return ok(cases.audit(request.path_params["case_id"]))


def audit_export(request):
    return Response(cases.export_csv(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=case_audit.csv"})


def cases_rebuild(request):
    return ok({"rebuilt_cases": cases.rebuild_all(), "note": "projection rebuilt from the append-only case_event log"})


# ------------------------------------------------------------------ ingest / replay / faults
async def ingest_route(request):
    entity = ENTITY_ALIAS.get(request.path_params["entity"], request.path_params["entity"])
    if entity in ("pressure_feed_status", "feed_status"):          # JSON document, not rows
        raw = await request.body()
        try:
            res = ingest.ingest_feed_status(None, None, raw=raw)
        except (ValueError, KeyError) as e:
            return err(f"invalid feed status document: {e}", 422)
        except Exception as e:  # jsonschema.ValidationError
            return err(f"invalid feed status document: {getattr(e, 'message', e)}", 422)
        run = service.rank("ingest pressure_feed_status") if res.get("status") == "ok" else None
        BUS.publish("ingest", f"Pressure feed status received ({res.get('sensors', 0)} sensors)", entity="pressure_feed_status",
                    status=res.get("status"))
        return ok({**res, "run_id": run and run["run_id"]})
    ctype = request.headers.get("content-type", "")
    try:
        if ctype.startswith("multipart/form-data"):
            form = await request.form()
            up = form.get("file")
            raw = await up.read()
            rows, name = ingest.read_csv_bytes(raw), up.filename
        elif ctype.startswith("text/csv"):
            raw = await request.body()
            rows, name = ingest.read_csv_bytes(raw), "upload.csv"
        else:
            body = await request.json()
            rows = body["rows"] if isinstance(body, dict) else body
            raw, name = json.dumps(rows, sort_keys=True).encode(), "api.json"
        res = ingest.ingest_rows(entity, rows, name, raw)
    except ValueError as e:
        return err(str(e), 422)
    except (KeyError, json.JSONDecodeError) as e:
        return err(f"bad request body: {e}", 400)
    BUS.publish("ingest", f"{name}: {res.get('accepted', 0)} {entity.replace('_', ' ')} accepted"
                + (f", {res['rejected']} rejected" if res.get("rejected") else "")
                + (" (already received)" if res.get("status") == "duplicate_batch" else ""),
                level="warning" if res.get("rejected") else "info", entity=entity, status=res.get("status"),
                accepted=res.get("accepted", 0), rejected=res.get("rejected", 0))
    run = None
    if res.get("accepted") and request.query_params.get("rank", "1") != "0":
        run = service.rank(f"ingest {entity}")["run_id"]
    return ok({**res, "run_id": run}, 200 if res.get("status") != "rejected" else 422)


def rejections(request):
    rows = db.q("SELECT r.*, b.file_name FROM rejection r LEFT JOIN ingest_batch b ON b.batch_id=r.batch_id "
                "ORDER BY r.id DESC LIMIT 200")
    for r in rows:
        r["raw"] = json.loads(r.pop("raw_json"))
        r["reasons"] = json.loads(r.pop("reasons_json"))
    return ok(rows)


def batches(request):
    return ok(db.q("SELECT * FROM ingest_batch ORDER BY created_at DESC LIMIT 100"))


def scenarios(request):
    return ok([{"id": k, "label": v, "clock_after": ingest.SCENARIO_CLOCK.get(k)} for k, v in ingest.SCENARIO_LABEL.items()])


def replay(request):
    sid = request.path_params["sid"].upper()
    try:
        r = ingest.replay(sid)
    except ValueError as e:
        return err(str(e), 404)
    BUS.publish("replay", f"Scenario {sid} loaded: {r.get('label', '')}", scenario=sid, as_of=r.get("as_of_after"))
    run = service.rank(f"replay {sid}", r["replay_session_id"])
    return ok({**r, "run_id": run["run_id"], "intelligence_status": run["intelligence_status"]})


def reset(request):
    """Back to the starting point: baseline data AND no simulated failures, breaker closed, supervisor counters cleared."""
    service.FAULTS.update({"intel_down": False, "db_down": False, "disabled_roles": []})
    service.BREAKER.reset()
    service._sup.update({"probe_fails": 0, "attempt_fails": 0, "next_try": 0.0})
    actlog.flush()
    db.wipe()
    res = ingest.load_baseline()
    crews.seed_members()
    BUS.publish("reset", "Demo reset: starting data reloaded, all simulated problems cleared", as_of=res.get("as_of"))
    run = service.rank("reset")
    log("platform.reset", as_of=res.get("as_of"))
    return ok({"status": "reset", "as_of": res.get("as_of"), "run_id": run["run_id"]})


async def faults(request):
    if request.method == "POST":
        body = await request.json()
        for k in ("intel_down", "db_down"):
            if k in body:
                service.FAULTS[k] = bool(body[k])
        if "disabled_roles" in body:
            service.FAULTS["disabled_roles"] = [r for r in body["disabled_roles"]
                                                if r in ("temporal_nrw", "hydraulic_ops", "citizen_nlp")]
        if "breaker_reset_s" in body:
            service.BREAKER.reset_timeout = float(body["breaker_reset_s"])
        log("faults.changed", faults=service.FAULTS)
        on = [k for k in ("intel_down", "db_down") if service.FAULTS[k]] + [f"{r} off" for r in service.FAULTS["disabled_roles"]]
        BUS.publish("faults", ("Simulated problems now active: " + ", ".join(x.replace("_", " ") for x in on)) if on
                    else "All simulated problems cleared", level="warning" if on else "success", faults=dict(service.FAULTS))
        if not service.FAULTS["db_down"]:
            run = service.rank("faults changed")
            return ok({"faults": service.FAULTS, "run_id": run["run_id"], "intelligence_status": run["intelligence_status"],
                       "breaker": service.BREAKER.info()})
    return ok({"faults": service.FAULTS, "breaker": service.BREAKER.info()})


def rerank(request):
    run = service.rank("manual re-rank")
    return ok({"run_id": run["run_id"], "intelligence_status": run["intelligence_status"], "breaker": service.BREAKER.info()})


async def case_correct(request):
    if (ro := _read_only()):
        return ro
    body = await request.json()
    before = crews.crew_for_case(request.path_params["case_id"])
    actor, role = _actor(body)
    try:
        c = cases.correct(request.path_params["case_id"], actor, role, body.get("note", ""), _as_of(), body.get("fields") or {})
    except KeyError as e:
        return err(str(e), 404)
    except ValueError as e:
        return err(str(e), 409)
    BUS.publish("case", f"Case {c['case_id']} corrected", case_id=c["case_id"], dma_id=c["dma_id"], actor=actor)
    _crew_changed(before, c, actor)
    return ok(c)


def index(request):
    return FileResponse(os.path.join(STATIC, "index.html"))


def startup():
    db.init()
    BUS.sinks.append(actlog.from_event)
    actlog.start(blocked=lambda: service.FAULTS["db_down"])
    ingest.load_baseline()
    crews.seed_members()
    if db.one("SELECT 1 FROM case_projection WHERE status='open' LIMIT 1"):   # upgrade a v1.0 database in place
        log("cases.legacy_status_migrated", rebuilt=cases.rebuild_all())
    if not db.one("SELECT 1 FROM ranking_run LIMIT 1"):
        service.rank("startup")
    service.start_supervisor()
    start_watcher(service.status)
    log("api.started", as_of=_as_of(), intel_url=service.INTEL_URL or "in-process")


routes = [
    Route("/", index), Route("/health", health), Route("/ready", ready), Route("/metrics", metrics),
    Route("/api/health", health), Route("/api/ready", ready), Route("/api/version", version), Route("/api/status", status),
    Route("/api/events", events), Route("/api/activity", activity),
    Route("/api/queue", queue), Route("/api/map", map_data), Route("/api/runs", runs),
    Route("/api/dma/{dma_id}", dma_detail), Route("/api/alerts/{dma_id}", alerts),
    Route("/api/cases", cases_route, methods=["GET", "POST"]), Route("/api/cases/summary", cases_summary),
    Route("/api/cases/rebuild", cases_rebuild, methods=["POST"]),
    Route("/api/cases/{case_id}/transition", case_transition, methods=["POST"]),
    Route("/api/cases/{case_id}/correct", case_correct, methods=["POST"]),
    Route("/api/cases/{case_id}/audit", case_audit), Route("/api/cases/{case_id}", case_detail),
    Route("/api/analytics", analytics_route), Route("/api/data/{kind}", data_history), Route("/api/crews", crews_route), Route("/api/crews/{crew_id}/status", crew_status, methods=["POST"]),
    Route("/api/crews/{crew_id}/history", crew_history),
    Route("/api/staff", staff_route, methods=["GET", "POST"]), Route("/api/staff/{member_id}", staff_update, methods=["POST"]),
    Route("/api/ui-events", ui_events, methods=["POST"]), Route("/api/activity-log", activity_log),
    Route("/api/activity-log/export.csv", activity_export), Route("/api/audit/export.csv", audit_export),
    Route("/api/ingest/rejections", rejections), Route("/api/ingest/batches", batches),
    Route("/api/ingest/{entity}", ingest_route, methods=["POST"]),
    Route("/api/scenarios", scenarios), Route("/api/scenarios/reset", reset, methods=["POST"]),
    Route("/api/scenarios/{sid}/replay", replay, methods=["POST"]),
    Route("/api/admin/faults", faults, methods=["GET", "POST"]), Route("/api/rerank", rerank, methods=["POST"]),
    Mount("/static", app=StaticFiles(directory=STATIC), name="static"),
]
@contextlib.asynccontextmanager
async def lifespan(app):
    startup()
    yield
    service.stop_supervisor()
    stop_watcher()
    actlog.stop()


app = _App(routes=routes, middleware=[Middleware(Timing)], lifespan=lifespan)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), log_level="warning",
                timeout_graceful_shutdown=3)          # open live-update streams must not block Ctrl+C
