"""Ranking orchestration: snapshot from SQLite -> intel (through a circuit breaker) or fallback -> versioned run."""
from __future__ import annotations

import json
import sqlite3
import math
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone

from . import crews, db
from .events import BUS
from .logs import log
from .metrics import METRICS

INTEL_URL = os.environ.get("INTEL_URL", "")          # empty -> run the intelligence in-process (cut-line mode)
INTEL_TIMEOUT = float(os.environ.get("INTEL_TIMEOUT", "3"))
FALLBACK_VERSION = "fallback-1.0"
FAULTS = {"intel_down": False, "db_down": False, "disabled_roles": []}
_LAST_GOOD: dict = {}                                 # last-good queue, served if the DB fails
_rank_lock = threading.Lock()


def _ts(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------ circuit breaker (closed / open / half-open)
class CircuitBreaker:
    def __init__(self, fail_max: int = 3, reset_timeout: float = 30.0):
        self.fail_max, self.reset_timeout = fail_max, reset_timeout
        self.state, self.failures, self.opened_at = "closed", 0, 0.0
        self.lock = threading.Lock()
        self.last_error = None

    def _gauge(self):
        METRICS.set("circuit_state", {"closed": 0, "half_open": 1, "open": 2}[self.state], service="intel")

    def allow(self) -> bool:
        with self.lock:
            if self.state == "open" and time.time() - self.opened_at >= self.reset_timeout:
                self.state = "half_open"
                log("breaker.half_open", target="intel")
                BUS.publish("breaker", "Trying the intelligence service again (cool-down over)", state="half_open")
                self._gauge()
            return self.state in ("closed", "half_open")

    def success(self):
        with self.lock:
            if self.state != "closed":
                log("breaker.closed", target="intel", previous=self.state)
                BUS.publish("breaker", "Intelligence service connection restored", state="closed")
            self.state, self.failures, self.last_error = "closed", 0, None
            self._gauge()

    def failure(self, err: str):
        with self.lock:
            self.failures += 1
            self.last_error = err
            if self.state == "half_open" or self.failures >= self.fail_max:
                if self.state != "open":
                    log("breaker.open", level="WARNING", target="intel", failures=self.failures, error=err)
                    BUS.publish("breaker", f"Stopped calling the intelligence service after {self.failures} failures; "
                                f"retrying in {self.reset_timeout:.0f} s", level="warning", state="open")
                self.state, self.opened_at = "open", time.time()
            self._gauge()

    def reset(self) -> None:
        """Back to a clean closed state (used by the demo Reset)."""
        with self.lock:
            self.state, self.failures, self.last_error, self.opened_at = "closed", 0, None, 0.0
            self._gauge()

    def force_half_open(self, why: str) -> None:
        """Let the next call probe intel now instead of waiting out the cool-down (used once a health check passes)."""
        with self.lock:
            if self.state == "open":
                self.state = "half_open"
                log("breaker.half_open", target="intel", reason=why)
                self._gauge()

    def info(self) -> dict:
        retry = max(0.0, self.reset_timeout - (time.time() - self.opened_at)) if self.state == "open" else 0
        return {"state": self.state, "failures": self.failures, "last_error": self.last_error, "retry_in_s": round(retry, 1)}


BREAKER = CircuitBreaker(fail_max=int(os.environ.get("BREAKER_FAIL_MAX", "3")),
                         reset_timeout=float(os.environ.get("BREAKER_RESET_S", "30")))
BREAKER._gauge()


# ------------------------------------------------------------------ snapshot from the database
def build_snapshot() -> dict:
    as_of = db.get_state("as_of")
    dmas = db.q("SELECT dma_id,name,zone_code,centroid_lat,centroid_lon,population_est,polygon_json FROM dma ORDER BY dma_id")
    # ground_truth_tag is deliberately NOT selected: it exists for validation only and ranking must never read it
    metrics = db.q("SELECT id,dma_id,observed_at,ingested_at,metered_consumption_kl,night_flow_kl_h,inflow_kl,flags_json,"
                   "record_source FROM metric WHERE observed_at<=? ORDER BY dma_id,observed_at", (as_of,))
    by_key = {(m["dma_id"], m["observed_at"]): m for m in metrics}
    for m in metrics:
        m["flags"] = json.loads(m.pop("flags_json") or '["ok"]')
    # quality overlays: applied as flags on the reading they refer to, without changing it (bitemporal)
    for e in db.q("SELECT * FROM data_quality_event WHERE effective_at<=? AND (effective_until IS NULL OR effective_until>?)",
                  (as_of, as_of)):
        m = by_key.get((e["dma_id"], e["applies_to_observed_at"]))
        if m:
            m["flags"] = sorted(set(m["flags"]) - {"ok"} | set(json.loads(e["flags_json"])))
            m["quality_event_effective_at"] = e["effective_at"]
    sensors = {}
    for s in db.q("SELECT * FROM sensor_status WHERE effective_at<=? ORDER BY effective_at, id", (as_of,)):
        sensors[s["dma_id"]] = {"sensor_id": s["sensor_id"], "feed_status": s["feed_status"], "last_live_at": s["last_live_at"]}
    wos = db.q("SELECT * FROM work_order")
    hours_left = {w["wo_id"]: (_ts(w["sla_due_at"]) - _ts(as_of)).total_seconds() / 3600 for w in wos if w["sla_due_at"]}
    polys = {d["dma_id"]: json.loads(d["polygon_json"]) for d in dmas if d.get("polygon_json")}
    for d in dmas:
        d.pop("polygon_json", None)
    return {
        "as_of": as_of, "dmas": dmas, "metrics": metrics,
        "pressure_events": db.q("SELECT event_id,dma_id,ts_start,ts_end,severity,pressure_kpa,sensor_id,feed_status,"
                                "ingested_at FROM pressure_event WHERE ts_start<=?", (as_of,)),
        "sensors": sensors, "work_orders": wos, "wo_hours_left": hours_left,
        "reports": db.q("SELECT report_id,ts,channel,text,language,landmark,dma_id_hint,lat,lon,duplicate_of,ingested_at "
                        "FROM report WHERE is_history=0 AND ts<=?", (as_of,)),
        "report_history": db.q("SELECT report_id,ts,channel,text,language,landmark,dma_id_hint,lat,lon,duplicate_of FROM report "
                               "WHERE is_history=1"),
        "critical_sites": db.q("SELECT * FROM critical_site"), "crews": crews.for_ranking(as_of),
        "gazetteer": db.q("SELECT landmark_id,landmark,aliases,dma_id,lat,lon FROM landmark"), "polygons": polys,
        "disabled_roles": list(FAULTS["disabled_roles"]),
        "input_watermark": {"metrics": max((m["observed_at"] for m in metrics), default=None),
                            "reports": max((r["ts"] for r in db.q("SELECT ts FROM report WHERE is_history=0 AND ts<=?", (as_of,))), default=None)},
    }


# ------------------------------------------------------------------ intel call + fallback
def call_intel(snap: dict) -> dict:
    if FAULTS["intel_down"]:
        raise ConnectionError("intel unavailable (fault injection)")
    if not INTEL_URL:
        from intel.service import score
        return score(snap)
    req = urllib.request.Request(INTEL_URL.rstrip("/") + "/score", data=json.dumps(snap).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=INTEL_TIMEOUT) as resp:
        return json.loads(resp.read())


def probe_intel() -> bool:
    """Cheap health check of the intelligence service (does not rank, does not touch the breaker's failure count)."""
    if FAULTS["intel_down"]:
        return False
    if not INTEL_URL:
        return True                                   # in-process mode: always available
    try:
        with urllib.request.urlopen(INTEL_URL.rstrip("/") + "/health", timeout=min(INTEL_TIMEOUT, 1.5)) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def fallback_rank(snap: dict, reason: str) -> dict:
    """Rule-only ranking that needs no intelligence: open work orders, SLA, critical sites. Everything needs review."""
    pts = {"high": 40, "medium": 25, "low": 10}
    sites = {"hospital": 30, "clinic": 20, "school": 15}
    items = []
    for d in snap["dmas"]:
        wos = [w for w in snap["work_orders"] if w["dma_id"] == d["dma_id"] and w["status"] != "closed"]
        wo_pts = max((pts.get(w.get("priority_hint") or "low", 10) for w in wos), default=0)
        sla = max((30 * max(0.0, min(1.0, 1 - snap["wo_hours_left"].get(w["wo_id"], 1e9) / 120)) for w in wos), default=0)
        site_pts = min(30, sum(sites.get(s["site_type"], 5) for s in snap["critical_sites"] if s["dma_id"] == d["dma_id"]))
        items.append({
            "dma_id": d["dma_id"], "dma_name": d["name"], "priority": round(wo_pts + sla + site_pts, 1),
            "criteria": {"work_order_priority": wo_pts, "sla_urgency": round(sla, 1), "critical_sites": site_pts},
            "contributions": {"work_order_priority": wo_pts, "sla_urgency": round(sla, 1), "critical_sites": site_pts},
            "evidence_strength": "Not assessed", "strength_reasons": [f"fallback ranking: {reason}"],
            "verdict": "unassessed_fallback", "action": {"code": "review", "text": "Manual review: intelligence unavailable"},
            "policy_rule": "FALLBACK", "review_required": True, "gaps": ["temporal_nrw", "hydraulic_ops", "citizen_nlp"],
            "patterns": [], "open_work_orders": [w["wo_id"] for w in wos], "crew": {"status": "not_assessed"},
            "freshness": {"pressure": snap["sensors"].get(d["dma_id"], {}).get("feed_status", "unknown"),
                          "pressure_last_live_at": snap["sensors"].get(d["dma_id"], {}).get("last_live_at")},
            "critical_sites": [s for s in snap["critical_sites"] if s["dma_id"] == d["dma_id"]],
        })
    items.sort(key=lambda i: (-i["priority"], i["dma_id"]))
    for k, it in enumerate(items, 1):
        it["rank"] = k
    return {"as_of": snap["as_of"], "policy_version": FALLBACK_VERSION, "model_version": FALLBACK_VERSION, "items": items,
            "unassigned_reports": [], "fallback_reason": reason}


# ------------------------------------------------------------------ ranking run
def _rank_change(item: dict, prev: dict | None) -> dict:
    if not prev:
        return {"delta": None, "reason": "first run"}
    delta = prev["rank"] - item["rank"]
    reasons = []
    if prev["verdict"] != item["verdict"]:
        reasons.append(f"verdict {prev['verdict']} -> {item['verdict']}")
    if abs((prev["priority"] or 0) - item["priority"]) >= 1:
        reasons.append(f"priority {prev['priority']} -> {item['priority']}")
    if prev["evidence_strength"] != item["evidence_strength"]:
        reasons.append(f"evidence {prev['evidence_strength']} -> {item['evidence_strength']}")
    return {"delta": delta, "reason": "; ".join(reasons) or "no material change"}


def rank(trigger: str, replay_session_id: str | None = None) -> dict:
    with _rank_lock:
        t0 = time.perf_counter()
        snap = build_snapshot()
        source, err = "intel", None
        # If the breaker is open but intel is healthy again (fault cleared, container restarted), do not wait out the
        # cool-down and do not save yet another "circuit breaker open" fallback run: probe it now.
        if BREAKER.state == "open" and probe_intel():
            BREAKER.force_half_open("intel health check passed")
        if BREAKER.allow():
            try:
                result = call_intel(snap)
                BREAKER.success()
            except (urllib.error.URLError, ConnectionError, TimeoutError, OSError, ValueError) as e:
                err = f"{type(e).__name__}: {e}"
                BREAKER.failure(err)
                result, source = fallback_rank(snap, f"intel call failed ({err})"), "fallback"
        else:
            err = "circuit open"
            result, source = fallback_rank(snap, "circuit breaker open: intel not called"), "fallback"
        latency = (time.perf_counter() - t0) * 1000
        run_id = "RUN-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:10]
        prev_run = db.one("SELECT run_id FROM ranking_run ORDER BY created_at DESC, rowid DESC LIMIT 1")
        prev = {r["dma_id"]: r for r in db.q("SELECT * FROM ranking_item WHERE run_id=?", (prev_run["run_id"],))} if prev_run else {}
        for it in result["items"]:
            it["rank_change"] = _rank_change(it, prev.get(it["dma_id"]))
        gen_share = db.one("SELECT AVG(record_source='generated') g FROM metric")["g"]
        run = {"run_id": run_id, "replay_session_id": replay_session_id, "trigger": trigger, "as_of": snap["as_of"],
               "created_at": db.now_utc(), "input_watermark": snap["input_watermark"],
               "input_summary": {"metrics": len(snap["metrics"]), "reports": len(snap["reports"]),
                                 "pressure_events": len(snap["pressure_events"]), "work_orders": len(snap["work_orders"]),
                                 "disabled_roles": snap["disabled_roles"]},
               "baseline_version": f"generated history v1.0 seed=42 ({gen_share:.0%} of metric rows generated)",
               "policy_version": result["policy_version"], "model_version": result["model_version"],
               "intelligence_status": source, "fallback_used": source == "fallback", "fallback_reason": result.get("fallback_reason"),
               "latency_ms": round(latency, 1), "breaker": BREAKER.info(), "items": result["items"],
               "unassigned_reports": result.get("unassigned_reports", []), "weights": result.get("weights"),
               "consistency_ratio": result.get("consistency_ratio"), "global_ingest_status": db.get_state("global_ingest_status", "ok")}
        with db.transaction() as c:
            c.execute("INSERT INTO ranking_run VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (run_id, replay_session_id, trigger, run["as_of"], run["created_at"], json.dumps(run["input_watermark"]),
                       json.dumps(run["input_summary"]), run["baseline_version"], run["policy_version"], run["model_version"],
                       source, int(source == "fallback"), run["latency_ms"], json.dumps(run, ensure_ascii=False, default=str)))
            for it in result["items"]:
                c.execute("INSERT INTO ranking_item VALUES(?,?,?,?,?,?,?)",
                          (run_id, it["dma_id"], it["rank"], it["priority"], it["verdict"], it["evidence_strength"],
                           int(it["review_required"])))
                for role, out in (it.get("roles") or {}).items():
                    c.execute("INSERT INTO role_evidence(run_id,dma_id,role,status,evidence_json) VALUES(?,?,?,?,?)",
                              (run_id, it["dma_id"], role, out.get("status"), json.dumps(out.get("evidence", []), ensure_ascii=False)))
            if replay_session_id:
                c.execute("UPDATE replay_session SET run_id=? WHERE replay_session_id=?", (run_id, replay_session_id))
        METRICS.inc("ranking_runs_total", source=source)
        METRICS.observe("ranking_latency_seconds", latency / 1000, source=source)
        if source == "fallback":
            METRICS.inc("fallback_activations_total")
        for it in result["items"]:
            METRICS.inc("fusion_verdict_total", verdict=it["verdict"])
            if it["review_required"]:
                METRICS.inc("review_required_total")
            last = it.get("freshness", {}).get("pressure_last_live_at")
            if last:
                METRICS.set("feed_age_seconds", (_ts(snap["as_of"]) - _ts(last)).total_seconds(), dma=it["dma_id"])
        for role in ("temporal_nrw", "hydraulic_ops", "citizen_nlp"):
            METRICS.set("intel_role_enabled", 0 if role in snap["disabled_roles"] else 1, role=role)
        log("ranking.run", run_id=run_id, trigger=trigger, source=source, as_of=snap["as_of"], latency_ms=round(latency, 1),
            top=[(i["dma_id"], i["priority"], i["verdict"]) for i in result["items"][:3]], error=err)
        _LAST_GOOD.clear()
        _LAST_GOOD.update(run)
        prev_src = (prev_run and db.one("SELECT intelligence_status s FROM ranking_run WHERE run_id=?", (prev_run["run_id"],)))
        prev_src = prev_src["s"] if prev_src else None
        if prev_src == "intel" and source == "fallback":
            msg, lvl = "Intelligence service unavailable: switched to the backup ranking. Every area needs a human check.", "error"
        elif prev_src == "fallback" and source == "intel":
            msg, lvl = "Intelligence service is back: full ranking restored.", "success"
        else:
            top = result["items"][0] if result["items"] else None
            msg, lvl = (f"Ranking updated ({trigger})" + (f": top area {top['dma_id']}" if top else "")), "info"
        BUS.publish("run", msg, level=lvl, run_id=run_id, source=source, trigger=trigger, as_of=snap["as_of"])
        return run


DB_RETRIES = int(os.environ.get("DB_RETRIES", "3"))


def latest_run() -> dict:
    """Read the latest saved run, retrying database errors with exponential backoff (50, 100, 200 ms)."""
    delay, last_err = 0.05, None
    for attempt in range(DB_RETRIES):
        try:
            if FAULTS["db_down"]:
                raise sqlite3.OperationalError("database unavailable (fault injection)")
            r = db.one("SELECT payload_json FROM ranking_run ORDER BY created_at DESC, rowid DESC LIMIT 1")
            return json.loads(r["payload_json"]) if r else None
        except sqlite3.Error as e:
            last_err = e
            METRICS.inc("db_retries_total")
            if attempt < DB_RETRIES - 1:
                time.sleep(delay)
                delay *= 2
    raise RuntimeError(f"database unavailable after {DB_RETRIES} attempts: {last_err}")


def queue() -> dict:
    """Latest saved run; if the DB fails, serve the last-good snapshot read-only with a banner."""
    try:
        run = latest_run()
        if run is None:
            run = rank("startup")
        return {**run, "breaker": BREAKER.info(), "read_only": False}   # live breaker, not the copy saved with the run
    except Exception as e:  # noqa: BLE001
        if _LAST_GOOD:
            log("db.degraded_read", level="WARNING", error=str(e))
            return {**_LAST_GOOD, "read_only": True, "degraded_reason": f"database unavailable, showing last-good snapshot "
                                                                         f"from run {_LAST_GOOD['run_id']}"}
        raise


# ------------------------------------------------------------------ self-healing supervisor
# Without this, the saved queue only changes when something triggers a ranking run. After intel (or the DB) came back,
# the screen kept showing the old "fallback" run until an operator pressed Re-rank. The supervisor closes that gap:
#   * last run came from the fallback and intel is healthy again  -> re-rank automatically (auto-recovery)
#   * last run came from intel and intel has been unreachable twice in a row -> re-rank so the screen shows the truth
AUTO_RECOVER_S = float(os.environ.get("AUTO_RECOVER_S", "1"))      # seconds between checks; 0 turns the supervisor off
_sup = {"thread": None, "stop": threading.Event(), "probe_fails": 0, "attempt_fails": 0, "next_try": 0.0, "healthy": None}


def recovery_tick() -> str | None:
    """One supervisor check. Returns the trigger text of the run it started, or None. Never raises."""
    try:
        if FAULTS["db_down"]:
            return None                                   # cannot write a run while the DB is (simulated) down
        last = db.one("SELECT intelligence_status s FROM ranking_run ORDER BY created_at DESC, rowid DESC LIMIT 1")
        if not last:
            return None
        healthy = probe_intel()
        if _sup.get("healthy") is not None and healthy != _sup["healthy"]:
            BUS.publish("health", "Intelligence service is answering again" if healthy
                        else "Intelligence service is not answering", level="success" if healthy else "warning",
                        intel="up" if healthy else "down")
        _sup["healthy"] = healthy
        _sup["probe_fails"] = 0 if healthy else _sup["probe_fails"] + 1
        trigger = None
        if last["s"] == "fallback" and healthy and time.time() >= _sup["next_try"]:
            trigger = "auto-recovery: intelligence service is back"
        elif last["s"] == "intel" and _sup["probe_fails"] >= 2:      # 2 misses in a row: ignore a single blip
            trigger = "auto-failover: intelligence service unreachable"
        if not trigger:
            return None
        run = rank(trigger)
        if trigger.startswith("auto-recovery"):
            if run["intelligence_status"] == "intel":
                _sup["attempt_fails"] = 0
                METRICS.inc("auto_recoveries_total")
                log("supervisor.recovered", run_id=run["run_id"])
            else:                                          # intel answers /health but scoring still fails: back off
                _sup["attempt_fails"] += 1
                _sup["next_try"] = time.time() + min(30.0, AUTO_RECOVER_S * 2 ** _sup["attempt_fails"])
        return trigger
    except Exception as e:  # noqa: BLE001 - a supervisor must never die
        log("supervisor.error", level="WARNING", error=repr(e))
        return None


def _supervisor_loop():
    while not _sup["stop"].wait(AUTO_RECOVER_S):
        recovery_tick()


def start_supervisor() -> None:
    if AUTO_RECOVER_S <= 0 or (_sup["thread"] and _sup["thread"].is_alive()):
        return
    _sup["stop"].clear()
    t = threading.Thread(target=_supervisor_loop, name="nrw-supervisor", daemon=True)
    _sup["thread"] = t
    t.start()
    log("supervisor.started", interval_s=AUTO_RECOVER_S)


def stop_supervisor() -> None:
    _sup["stop"].set()


# ------------------------------------------------------------------ change fingerprint (the UI polls this)
def status() -> dict:
    """Small, cheap snapshot of everything the screen depends on. If `fingerprint` changes, the UI reloads."""
    db_ok, run, case_sig = True, None, None
    try:
        if FAULTS["db_down"]:
            raise sqlite3.OperationalError("database unavailable (fault injection)")
        run = db.one("SELECT run_id, intelligence_status, created_at FROM ranking_run ORDER BY created_at DESC, rowid DESC LIMIT 1")
        c = db.one("SELECT (SELECT COUNT(*) FROM case_projection) n, (SELECT MAX(id) FROM case_event) e, "
                   "(SELECT MAX(id) FROM crew_event) w")
        case_sig = f"{c['n']}:{c['e']}:{c['w']}"
    except sqlite3.Error:
        db_ok = False
    br = BREAKER.info()
    fp = "|".join(str(x) for x in (run and run["run_id"], run and run["intelligence_status"], br["state"], db_ok,
                                    case_sig, json.dumps(FAULTS, sort_keys=True), db.get_state("as_of") if db_ok else None))
    return {"fingerprint": fp, "database": "ok" if db_ok else "unavailable", "run": run, "breaker": br, "faults": FAULTS,
            "checked_at": db.now_utc()}
