"""Ingest: schema + semantic validation, idempotent batches, row-level rejections, baseline load, scenario replay."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import uuid
from datetime import datetime, timedelta

import jsonschema

from . import db
from .logs import log
from .metrics import METRICS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get("DATA_DIR", os.path.join(ROOT, "data"))
PACK = os.path.join(DATA, "Data_Pack")
SCHEMAS = os.path.join(PACK, "schemas")
FLAG_ENUM = {"ok", "estimated", "stale", "interpolated", "billing_batch"}
ENTITY_SCHEMA = {"dma_master": "dma_master", "dma_metrics": "dma_metrics", "citizen_reports": "citizen_reports",
                 "work_orders": "work_orders", "pressure_events": "pressure_events", "critical_sites": "critical_sites",
                 "crews": "crews", "landmark_gazetteer": "landmark_gazetteer"}
_schema_cache: dict = {}


def schema(name: str) -> dict:
    if name not in _schema_cache:
        with open(os.path.join(SCHEMAS, f"{name}.schema.json"), encoding="utf-8") as f:
            _schema_cache[name] = json.load(f)
    return _schema_cache[name]


def parse_ts(v) -> str:
    if not isinstance(v, str):
        raise ValueError("timestamp missing")
    try:
        d = datetime.strptime(v, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        raise ValueError(f"invalid UTC timestamp {v!r} (expected YYYY-MM-DDTHH:MM:SSZ)")
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def _null(v):
    return None if v is None or (isinstance(v, str) and v.strip() in ("", "null", "NULL", "None")) else v


def _num(v, field, required=True):
    v = _null(v)
    if v is None:
        if required:
            raise ValueError(f"{field} missing")
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{field} is not a number: {v!r}")


def read_csv_bytes(raw: bytes) -> list[dict]:
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


# ------------------------------------------------------------------ per-entity normalisation + validation
def known_dmas() -> set[str]:
    return {r["dma_id"] for r in db.q("SELECT dma_id FROM dma")}


def normalise_row(entity: str, r: dict, dmas: set[str]) -> dict:
    """Returns a clean row or raises ValueError with all reasons joined."""
    reasons = []
    r = {k: (v.strip() if isinstance(v, str) else v) for k, v in r.items() if k is not None}
    out = dict(r)
    try:
        if entity == "dma_metrics":
            out["ts"] = parse_ts(r.get("ts"))
            for f in ("metered_consumption_kl", "night_flow_kl_h", "inflow_kl"):
                try:
                    out[f] = _num(r.get(f), f, required=f != "inflow_kl")
                    if out[f] is not None and out[f] < 0:
                        reasons.append(f"{f} must be >= 0 (got {out[f]})")
                except ValueError as e:
                    reasons.append(str(e))
            flags = [t.strip() for t in (r.get("data_quality_flags") or "").split("|") if t.strip()] or []
            bad = [t for t in flags if t not in FLAG_ENUM]
            if not flags:
                reasons.append("data_quality_flags missing")
            if bad:
                reasons.append(f"unknown data_quality_flags {bad}")
            out["data_quality_flags"] = flags
            out["ground_truth_tag"] = _null(r.get("ground_truth_tag"))
        elif entity == "citizen_reports":
            out["ts"] = parse_ts(r.get("ts"))
            for f in ("lat", "lon"):
                out[f] = _num(r.get(f), f, required=False)
            for f in ("landmark", "dma_id_hint", "duplicate_of"):
                out[f] = _null(r.get(f))
        elif entity == "work_orders":
            out["opened_at"] = parse_ts(r.get("opened_at"))
            out["sla_hours_remaining"] = _num(r.get("sla_hours_remaining"), "sla_hours_remaining", required=False)
            for f in ("assignee_role", "priority_hint", "closed_at", "resolution_code", "notes"):
                out[f] = _null(r.get(f))
        elif entity == "pressure_events":
            out["ts_start"] = parse_ts(r.get("ts_start"))
            out["ts_end"] = parse_ts(r["ts_end"]) if _null(r.get("ts_end")) else None
            out["pressure_kpa"] = _num(r.get("pressure_kpa"), "pressure_kpa")
        elif entity == "dma_master":
            for f in ("centroid_lat", "centroid_lon", "pipe_km_est"):
                out[f] = _num(r.get(f), f, required=f != "pipe_km_est")
            out["population_est"] = int(float(r["population_est"])) if _null(r.get("population_est")) else None
            out["parent_dma_id"] = _null(r.get("parent_dma_id"))
        elif entity in ("critical_sites", "landmark_gazetteer"):
            out["lat"], out["lon"] = _num(r.get("lat"), "lat"), _num(r.get("lon"), "lon")
        elif entity == "crews":
            out["shift_start"], out["shift_end"] = parse_ts(r.get("shift_start")), parse_ts(r.get("shift_end"))
            out["assignee_role"] = _null(r.get("assignee_role"))
            out["max_jobs_per_shift"] = int(float(r["max_jobs_per_shift"])) if _null(r.get("max_jobs_per_shift")) else 1
    except ValueError as e:
        reasons.append(str(e))
    # DMA references must exist in the master list
    for f in ("dma_id",):
        if entity != "dma_master" and f in r and entity in ("dma_metrics", "work_orders", "pressure_events",
                                                            "critical_sites", "landmark_gazetteer"):
            if not _null(r.get(f)):
                reasons.append("dma_id missing")
            elif r[f] not in dmas:
                reasons.append(f"dma_id {r[f]!r} not in DMA master list")
    if not reasons:
        doc = {k: v for k, v in out.items() if v is not None and k in schema(ENTITY_SCHEMA[entity])["properties"]}
        v = jsonschema.Draft202012Validator(schema(ENTITY_SCHEMA[entity]))
        reasons += [f"{'/'.join(map(str, e.path)) or 'row'}: {e.message}" for e in v.iter_errors(doc)]
    if reasons:
        raise ValueError("; ".join(reasons))
    return out


# ------------------------------------------------------------------ writers
def _insert(entity: str, r: dict, batch_id: str, record_source: str, as_of: str | None, is_history: int) -> str:
    """Returns 'accepted' or 'duplicate'; raises ValueError on a conflicting duplicate."""
    c = db.conn()
    ing = db.now_utc()
    if entity == "dma_metrics":
        ex = db.one("SELECT * FROM metric WHERE dma_id=? AND observed_at=?", (r["dma_id"], r["ts"]))
        vals = (r["metered_consumption_kl"], r["night_flow_kl_h"], r["inflow_kl"])
        if ex:
            if (ex["metered_consumption_kl"], ex["night_flow_kl_h"], ex["inflow_kl"]) == vals:
                return "duplicate"
            raise ValueError(f"conflicts with existing observation {r['dma_id']} {r['ts']} (corrections must be explicit)")
        c.execute("INSERT INTO metric(dma_id,observed_at,metered_consumption_kl,night_flow_kl_h,inflow_kl,flags_json,"
                  "ground_truth_tag,record_source,batch_id,ingested_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (r["dma_id"], r["ts"], *vals, json.dumps(r["data_quality_flags"]), r.get("ground_truth_tag"),
                   r.get("record_source") or record_source, batch_id, ing))
    elif entity == "citizen_reports":
        if db.one("SELECT 1 FROM report WHERE report_id=?", (r["report_id"],)):
            return "duplicate"
        c.execute("INSERT INTO report(report_id,ts,channel,text,language,landmark,dma_id_hint,lat,lon,duplicate_of,is_history,"
                  "record_source,batch_id,ingested_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (r["report_id"], r["ts"], r["channel"], r["text"], r["language"], r.get("landmark"), r.get("dma_id_hint"),
                   r.get("lat"), r.get("lon"), r.get("duplicate_of"), is_history, r.get("record_source") or record_source,
                   batch_id, ing))
    elif entity == "work_orders":
        if db.one("SELECT 1 FROM work_order WHERE wo_id=?", (r["wo_id"],)):
            return "duplicate"
        due = None
        if r.get("sla_hours_remaining") is not None and as_of:
            due = (datetime.strptime(as_of, "%Y-%m-%dT%H:%M:%SZ") + timedelta(hours=r["sla_hours_remaining"])).strftime("%Y-%m-%dT%H:%M:%SZ")
        c.execute("INSERT INTO work_order(wo_id,dma_id,opened_at,type,status,priority_hint,sla_hours_remaining,sla_due_at,"
                  "assignee_role,closed_at,resolution_code,notes,batch_id,ingested_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (r["wo_id"], r["dma_id"], r["opened_at"], r["type"], r["status"], r.get("priority_hint"),
                   r.get("sla_hours_remaining"), due, r.get("assignee_role"), r.get("closed_at"), r.get("resolution_code"),
                   r.get("notes"), batch_id, ing))
        from . import cases
        cases.open_from_work_order(r, as_of)
    elif entity == "pressure_events":
        if db.one("SELECT 1 FROM pressure_event WHERE event_id=?", (r["event_id"],)):
            return "duplicate"
        c.execute("INSERT INTO pressure_event VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (r["event_id"], r["dma_id"], r["ts_start"], r.get("ts_end"), r["severity"], r["pressure_kpa"],
                   r.get("sensor_id"), r.get("feed_status") or "live", r.get("record_source") or record_source, batch_id, ing))
        if r.get("sensor_id") and not db.one("SELECT 1 FROM sensor_status WHERE sensor_id=?", (r["sensor_id"],)):
            c.execute("INSERT INTO sensor_status(sensor_id,dma_id,feed_status,last_live_at,effective_at,batch_id,ingested_at)"
                      " VALUES(?,?,?,?,?,?,?)", (r["sensor_id"], r["dma_id"], "live", None, r["ts_start"], batch_id, ing))
    elif entity == "dma_master":
        if db.one("SELECT 1 FROM dma WHERE dma_id=?", (r["dma_id"],)):
            return "duplicate"
        c.execute("INSERT INTO dma(dma_id,name,zone_code,centroid_lat,centroid_lon,population_est,pipe_km_est,parent_dma_id,batch_id)"
                  " VALUES(?,?,?,?,?,?,?,?,?)", (r["dma_id"], r["name"], r["zone_code"], r["centroid_lat"], r["centroid_lon"],
                                                 r.get("population_est"), r.get("pipe_km_est"), r.get("parent_dma_id"), batch_id))
    elif entity == "critical_sites":
        if db.one("SELECT 1 FROM critical_site WHERE site_id=?", (r["site_id"],)):
            return "duplicate"
        c.execute("INSERT INTO critical_site VALUES(?,?,?,?,?,?,?)",
                  (r["site_id"], r["name"], r["site_type"], r["dma_id"], r["lat"], r["lon"], batch_id))
    elif entity == "crews":
        if db.one("SELECT 1 FROM crew WHERE crew_id=?", (r["crew_id"],)):
            return "duplicate"
        c.execute("INSERT INTO crew VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (r["crew_id"], r["crew_name"], r["crew_type"], r.get("assignee_role"), r["shift"], r["shift_start"],
                   r["shift_end"], r["status"], r.get("base_zone_code"), r["max_jobs_per_shift"], batch_id))
    elif entity == "landmark_gazetteer":
        if db.one("SELECT 1 FROM landmark WHERE landmark_id=?", (r["landmark_id"],)):
            return "duplicate"
        c.execute("INSERT INTO landmark VALUES(?,?,?,?,?,?,?)",
                  (r["landmark_id"], r["landmark"], r["aliases"], r["dma_id"], r["lat"], r["lon"], batch_id))
    return "accepted"


def ingest_rows(entity: str, rows: list[dict], file_name: str, raw: bytes, replay_session_id: str | None = None,
                record_source: str = "original", is_history: int = 0) -> dict:
    """Validate and store rows in ONE transaction. Same content twice -> no-op (idempotent batch)."""
    if entity not in ENTITY_SCHEMA:
        raise ValueError(f"unknown entity {entity!r}")
    sha = hashlib.sha256(entity.encode() + b"\0" + raw).hexdigest()
    prev = db.one("SELECT * FROM ingest_batch WHERE sha256=?", (sha,))
    if prev:
        METRICS.inc("ingest_batches_total", entity=entity, result="duplicate_batch")
        log("ingest.duplicate_batch", entity=entity, file=file_name, batch_id=prev["batch_id"])
        return {**prev, "status": "duplicate_batch", "note": "identical file already ingested; nothing changed"}
    batch_id = "B-" + uuid.uuid4().hex[:10]
    acc = rej = dup = 0
    rejected = []
    with db.transaction():
        as_of = db.get_state("as_of")
        dmas = known_dmas()
        for i, raw_row in enumerate(rows, start=2):        # row 1 is the CSV header
            try:
                clean = normalise_row(entity, raw_row, dmas)
                res = _insert(entity, clean, batch_id, record_source, as_of, is_history)
                if entity == "dma_master" and res == "accepted":
                    dmas.add(clean["dma_id"])
                acc += res == "accepted"
                dup += res == "duplicate"
            except ValueError as e:
                rej += 1
                rejected.append({"row_no": i, "reasons": str(e).split("; ")})
                db.conn().execute("INSERT INTO rejection(batch_id,entity,row_no,raw_json,reasons_json,created_at) VALUES(?,?,?,?,?,?)",
                                  (batch_id, entity, i, json.dumps(raw_row, ensure_ascii=False), json.dumps(str(e).split("; ")), db.now_utc()))
                log("ingest.reject", level="WARNING", entity=entity, file=file_name, row_no=i, reasons=str(e))
        status = "rejected" if rej and not acc and not dup else ("partial" if rej else "ok")
        db.conn().execute("INSERT INTO ingest_batch VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                          (batch_id, entity, file_name, sha, replay_session_id, acc, rej, dup, status, db.now_utc(), as_of))
    METRICS.inc("ingest_rows_total", acc, entity=entity, result="accepted")
    METRICS.inc("ingest_rows_total", rej, entity=entity, result="rejected")
    METRICS.inc("ingest_rows_total", dup, entity=entity, result="duplicate")
    log("ingest.batch", entity=entity, file=file_name, batch_id=batch_id, accepted=acc, rejected=rej, duplicates=dup)
    return {"batch_id": batch_id, "entity": entity, "file_name": file_name, "accepted": acc, "rejected": rej,
            "duplicates": dup, "status": status, "rejections": rejected}


def ingest_file(entity: str, path: str, **kw) -> dict:
    with open(path, "rb") as f:
        raw = f.read()
    return ingest_rows(entity, read_csv_bytes(raw), os.path.basename(path), raw, **kw)


# ------------------------------------------------------------------ scenario-specific JSON files
def ingest_feed_status(path: str | None, replay_session_id: str | None, raw: bytes | None = None,
                       file_name: str | None = None) -> dict:
    """Scenario C: sensor statuses + flag-only overlays. Readings are never modified.

    The status is effective at the feed's own event time (latest overlay ts or latest last_live_at), never at the
    wall clock, and the replay clock advances to it. A sensor reported live again closes its DMA's open stale/offline
    quality events with effective_until = its last_live_at.
    """
    raw = raw if raw is not None else open(path, "rb").read()
    file_name = file_name or (os.path.basename(path) if path else "feed_status.json")
    doc = json.loads(raw)
    sha = hashlib.sha256(b"pressure_feed_status\0" + raw).hexdigest()
    if db.one("SELECT 1 FROM ingest_batch WHERE sha256=?", (sha,)):
        return {"status": "duplicate_batch", "file_name": file_name}
    jsonschema.validate(doc, schema("pressure_feed_status"))
    batch_id = "B-" + uuid.uuid4().hex[:10]
    ing = db.now_utc()
    event_times = [o["ts"] for o in doc["dma_metric_overlay"]] + [s["last_live_at"] for s in doc["sensors"] if s.get("last_live_at")]
    eff = max(event_times) if event_times else db.get_state("as_of")
    closed = 0
    with db.transaction() as c:
        if eff > db.get_state("as_of"):
            db.set_state("as_of", eff)
        for s in doc["sensors"]:
            c.execute("INSERT INTO sensor_status(sensor_id,dma_id,feed_status,last_live_at,effective_at,batch_id,ingested_at)"
                      " VALUES(?,?,?,?,?,?,?)", (s["sensor_id"], s["dma_id"], s["feed_status"], s["last_live_at"], eff,
                                                 batch_id, ing))
            if s["feed_status"] == "live":           # recovery closes any open quality event for that DMA
                closed += c.execute("UPDATE data_quality_event SET effective_until=? WHERE dma_id=? AND effective_until IS NULL",
                                    (s["last_live_at"], s["dma_id"])).rowcount
        for o in doc["dma_metric_overlay"]:
            last = db.one("SELECT observed_at FROM metric WHERE dma_id=? AND observed_at<=? ORDER BY observed_at DESC LIMIT 1",
                          (o["dma_id"], o["ts"]))
            c.execute("INSERT INTO data_quality_event(dma_id,flags_json,effective_at,effective_until,applies_to_observed_at,"
                      "reason,batch_id,ingested_at) VALUES(?,?,?,?,?,?,?,?)",
                      (o["dma_id"], json.dumps(o["data_quality_flags"]), o["ts"], None, last["observed_at"] if last else None,
                       f"feed status overlay ({doc.get('global_ingest_status')})", batch_id, ing))
        db.set_state("global_ingest_status", doc.get("global_ingest_status", "ok"))
        c.execute("INSERT INTO ingest_batch VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (batch_id, "pressure_feed_status", file_name, sha, replay_session_id,
                   len(doc["sensors"]) + len(doc["dma_metric_overlay"]), 0, 0, "ok", ing, db.get_state("as_of")))
    log("ingest.feed_status", sensors=len(doc["sensors"]), overlays=len(doc["dma_metric_overlay"]), batch_id=batch_id,
        closed_quality_events=closed)
    return {"batch_id": batch_id, "status": "ok", "file_name": file_name, "sensors": len(doc["sensors"]),
            "overlays": len(doc["dma_metric_overlay"]), "closed_quality_events": closed, "effective_at": eff}


def ingest_wo_update(path: str, replay_session_id: str | None) -> dict:
    """Scenario E: merge by wo_id, keep unchanged fields (owner), record the change as case events."""
    raw = open(path, "rb").read()
    upd = json.loads(raw)
    sha = hashlib.sha256(b"work_order_update\0" + raw).hexdigest()
    if db.one("SELECT 1 FROM ingest_batch WHERE sha256=?", (sha,)):
        return {"status": "duplicate_batch", "file_name": os.path.basename(path)}
    jsonschema.validate(upd, schema("work_order_update"))
    wo = db.one("SELECT * FROM work_order WHERE wo_id=?", (upd["wo_id"],))
    if not wo:
        raise ValueError(f"work order {upd['wo_id']} not found")
    batch_id = "B-" + uuid.uuid4().hex[:10]
    with db.transaction() as c:
        c.execute("UPDATE work_order SET status=?, closed_at=COALESCE(?,closed_at), resolution_code=COALESCE(?,resolution_code),"
                  " notes=COALESCE(?,notes), batch_id=? WHERE wo_id=?",
                  (upd["status"], upd.get("closed_at"), upd.get("resolution_code"), upd.get("notes"), batch_id, upd["wo_id"]))
        from . import cases
        cases.record_wo_update(wo, upd, db.get_state("as_of"))
        c.execute("INSERT INTO ingest_batch VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (batch_id, "work_order_update", os.path.basename(path), sha, replay_session_id, 1, 0, 0, "ok",
                   db.now_utc(), db.get_state("as_of")))
    log("ingest.wo_update", wo_id=upd["wo_id"], status=upd["status"], owner_preserved=wo.get("assignee_role"))
    return {"batch_id": batch_id, "status": "ok", "wo_id": upd["wo_id"], "new_status": upd["status"]}


# ------------------------------------------------------------------ baseline + replays
SAMPLES = os.path.join(PACK, "samples")
GEN = os.path.join(DATA, "generated")


def _max_ts(paths_fields) -> str:
    best = ""
    for path, field in paths_fields:
        with open(path, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r.get(field):
                    best = max(best, r[field])
    return best


def load_baseline() -> dict:
    """Load the Data_Pack baseline + labelled generated history into an empty database."""
    db.init()
    if db.one("SELECT 1 FROM dma LIMIT 1"):
        return {"status": "already_loaded"}
    as_of = _max_ts([(os.path.join(SAMPLES, "citizen_reports.csv"), "ts"), (os.path.join(SAMPLES, "pressure_events.csv"), "ts_start"),
                     (os.path.join(SAMPLES, "dma_metrics.csv"), "ts")])
    with db.transaction():
        db.set_state("as_of", as_of)
        db.set_state("baseline_as_of", as_of)
        db.set_state("global_ingest_status", "ok")
    res = [ingest_file("dma_master", os.path.join(SAMPLES, "dma_master.csv")),
           ingest_file("landmark_gazetteer", os.path.join(SAMPLES, "landmark_gazetteer.csv")),
           ingest_file("critical_sites", os.path.join(SAMPLES, "critical_sites.csv")),
           ingest_file("crews", os.path.join(SAMPLES, "crews.csv")),
           ingest_file("dma_metrics", os.path.join(GEN, "dma_metrics_history.csv"), record_source="generated"),
           ingest_file("dma_metrics", os.path.join(SAMPLES, "dma_metrics.csv")),
           ingest_file("pressure_events", os.path.join(GEN, "pressure_events_history.csv"), record_source="generated"),
           ingest_file("pressure_events", os.path.join(SAMPLES, "pressure_events.csv")),
           ingest_file("citizen_reports", os.path.join(GEN, "citizen_reports_history.csv"), record_source="generated", is_history=1),
           ingest_file("citizen_reports", os.path.join(SAMPLES, "citizen_reports.csv")),
           ingest_file("work_orders", os.path.join(SAMPLES, "work_orders.csv"))]
    geo = json.load(open(os.path.join(SAMPLES, "dma_boundaries.geojson"), encoding="utf-8"))
    with db.transaction() as c:
        for f in geo["features"]:
            c.execute("UPDATE dma SET polygon_json=? WHERE dma_id=?",
                      (json.dumps(f["geometry"]["coordinates"][0]), f["properties"]["dma_id"]))
    log("baseline.loaded", as_of=as_of, batches=len(res))
    return {"status": "loaded", "as_of": as_of, "batches": [{k: r.get(k) for k in ("entity", "file_name", "accepted", "rejected", "duplicates")} for r in res]}


SCEN = os.path.join(PACK, "scenarios")
REPLAYS = {
    "A": [("dma_metrics", os.path.join(SCEN, "scenario_a_billing_spike", "dma_metrics_overlay.csv"))],
    "B": [("citizen_reports", os.path.join(SCEN, "scenario_b_report_flood", "citizen_reports_burst.csv")),
          ("dma_metrics", os.path.join(SCEN, "scenario_b_report_flood", "dma_metrics_overlay.csv"))],
    "C": [("pressure_feed_status", os.path.join(SCEN, "scenario_c_stale_pressure", "pressure_feed_status.json"))],
    "D": [("dma_metrics", os.path.join(SCEN, "scenario_d_combined_stress", "dma_metrics_overlay.csv"))],
    "E": [("work_order_update", os.path.join(SCEN, "scenario_e_case_closure", "work_order_update.json")),
          ("dma_metrics", os.path.join(SCEN, "scenario_e_case_closure", "dma_metrics_normalize.csv"))],
    "H": [("dma_metrics", os.path.join(GEN, "holdout_injection_completed.csv"))],
    "INVALID": [("dma_metrics", os.path.join(SAMPLES, "invalid_ingest.csv"))],
}
SCENARIO_CLOCK = {"A": "2025-12-02T00:00:00Z", "B": "2025-12-01T18:00:00Z", "C": "2025-12-01T18:00:00Z",
                  "D": "2025-12-03T00:00:00Z", "E": "2025-12-02T00:00:00Z", "H": "2025-12-02T00:00:00Z"}
SCENARIO_LABEL = {"A": "Billing-cycle consumption spike", "B": "Report flood, stable metrics", "C": "Stale / offline pressure feed",
                  "D": "Heat demand + real leak", "E": "Work order closed, metrics normalise", "H": "Holdout self-test injection",
                  "INVALID": "Invalid ingest file (rejection test)"}


def replay(sid: str) -> dict:
    sid = sid.upper()
    if sid not in REPLAYS:
        raise ValueError(f"unknown scenario {sid!r}")
    rs_id = f"RS-{sid}-" + uuid.uuid4().hex[:6]
    before = db.get_state("as_of")
    results = []
    # ONE transaction for the whole bundle: every file applies, or none does (no partially applied scenario).
    with db.transaction() as c:
        for entity, path in REPLAYS[sid]:
            if entity == "pressure_feed_status":
                results.append(ingest_feed_status(path, rs_id))
            elif entity == "work_order_update":
                if sid == "E":                           # the closure happened at 20:15: advance the clock first
                    db.set_state("as_of", max(db.get_state("as_of"), json.load(open(path, encoding="utf-8"))["closed_at"]))
                results.append(ingest_wo_update(path, rs_id))
            else:
                results.append(ingest_file(entity, path, replay_session_id=rs_id, record_source="scenario"))
        after = max(before, db.get_state("as_of"), SCENARIO_CLOCK.get(sid, before))
        db.set_state("as_of", after)
        c.execute("INSERT INTO replay_session VALUES(?,?,?,?,?,?,?)", (rs_id, sid, db.now_utc(), before, after, "applied", None))
    METRICS.inc("replays_total", scenario=sid)
    log("replay.applied", scenario=sid, replay_session_id=rs_id, as_of_before=before, as_of_after=after)
    return {"replay_session_id": rs_id, "scenario": sid, "label": SCENARIO_LABEL[sid], "as_of_before": before,
            "as_of_after": after, "results": results}
