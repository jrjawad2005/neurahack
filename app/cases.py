"""Event-sourced cases: every change is an immutable case_event; case_projection is derived from the events."""
from __future__ import annotations

import csv
import io
import json

from . import crews, db
from .logs import log
from .metrics import METRICS

POLICY_VERSION = "policy-1.0"
STATES = ("proposed", "assigned", "acknowledged", "in_progress", "resolved", "closed", "escalated")
ACTIVE = {"proposed", "assigned", "acknowledged", "in_progress", "resolved", "escalated"}
TRANSITIONS = {                                      # escalated is reachable from every active state
    "proposed": {"assigned", "closed", "escalated"},
    "assigned": {"acknowledged", "proposed", "escalated"},
    "acknowledged": {"in_progress", "escalated"},
    "in_progress": {"resolved", "escalated"},
    "resolved": {"closed", "in_progress", "escalated"},
    "escalated": {"assigned", "in_progress", "closed"},
    "closed": {"proposed"},                           # reopen
}
WO_STATUS = {"open": "proposed", "assigned": "assigned", "in_progress": "in_progress", "closed": "closed",
             "escalated": "escalated"}
CORRECTABLE = ("owner", "sent_to", "next_step", "title", "sla_due_at")
LEGACY_STATUS = {"open": "proposed"}                  # v1.0 databases stored the first state as "open"
NEXT_STEP = {"suspected_leak": "Acoustic verification before excavation", "pressure_survey": "Pressure survey",
             "meter_audit": "Meter / billing data review", "illegal_connection_review": "Field review (category only, not a finding)"}


def _append(case_id, etype, frm, to, actor, actor_role, as_of, payload) -> None:
    """Write one event (call inside a transaction)."""
    db.conn().execute("INSERT INTO case_event(case_id,type,from_status,to_status,actor,actor_role,as_of,created_at,payload_json,"
                      "policy_version) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (case_id, etype, frm, to, actor, actor_role, as_of, db.now_utc(), json.dumps(payload, ensure_ascii=False),
                       POLICY_VERSION))
    _project_one(case_id)


def _project_one(case_id: str) -> None:
    """Rebuild one case's projection from its events (event sourcing: the events are the source of truth)."""
    evs = db.q("SELECT * FROM case_event WHERE case_id=? ORDER BY id", (case_id,))
    if not evs:
        return
    st = {"case_id": case_id, "dma_id": None, "wo_id": None, "status": None, "owner": None, "sent_to": None,
          "next_step": None, "title": None, "created_at": evs[0]["as_of"], "updated_at": None, "last_run_id": None,
          "sla_due_at": None, "crew_id": None}
    for e in evs:
        p = json.loads(e["payload_json"] or "{}")
        for k in ("dma_id", "wo_id", "owner", "sent_to", "next_step", "title", "last_run_id", "sla_due_at", "crew_id"):
            if k in p:
                st[k] = p[k]
        for k, v in (p.get("corrected") or {}).items():   # compensating correction event: later value wins
            st[k] = v
        if e["to_status"]:
            st["status"] = LEGACY_STATUS.get(e["to_status"], e["to_status"])
        st["updated_at"] = e["as_of"]
    cols = ("case_id", "dma_id", "wo_id", "status", "owner", "sent_to", "next_step", "title", "created_at", "updated_at",
            "last_run_id", "sla_due_at", "crew_id")
    db.conn().execute(f"INSERT OR REPLACE INTO case_projection({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                      tuple(st[k] for k in cols))


def rebuild_all() -> int:
    with db.transaction() as c:
        c.execute("DELETE FROM case_projection")
        ids = [r["case_id"] for r in db.q("SELECT DISTINCT case_id FROM case_event")]
        for cid in ids:
            _project_one(cid)
    return len(ids)


def open_from_work_order(wo: dict, as_of: str | None) -> None:
    """Called inside the ingest transaction for each imported work order."""
    cid = f"CASE-{wo['wo_id']}"
    if db.one("SELECT 1 FROM case_event WHERE case_id=?", (cid,)):
        return
    owner = wo.get("assignee_role")
    due = None
    if wo.get("sla_hours_remaining") is not None and as_of:   # stored once: snapshot as_of + hours remaining
        from datetime import datetime, timedelta
        due = (datetime.strptime(as_of, "%Y-%m-%dT%H:%M:%SZ") + timedelta(hours=float(wo["sla_hours_remaining"]))
               ).strftime("%Y-%m-%dT%H:%M:%SZ")
    _append(cid, "case.created_from_work_order", None, WO_STATUS.get(wo["status"], "proposed"), "system:ingest", "system", as_of,
            {"dma_id": wo["dma_id"], "wo_id": wo["wo_id"], "owner": owner, "sent_to": owner,
             "next_step": NEXT_STEP.get(wo["type"], "Review"), "title": f"{wo['type']} ({wo['wo_id']})",
             "priority_hint": wo.get("priority_hint"), "sla_hours_remaining": wo.get("sla_hours_remaining"),
             "sla_due_at": due})


def record_wo_update(wo: dict, upd: dict, as_of: str) -> None:
    """Scenario E (inside the ingest transaction): merge result recorded as an event; owner preserved."""
    cid = f"CASE-{wo['wo_id']}"
    cur = db.one("SELECT status FROM case_projection WHERE case_id=?", (cid,))
    freed = crews.release_case(cid, "system:work_order_feed", "system", as_of, upd["status"]) if upd["status"] in crews.RELEASE_ON else []
    _append(cid, "work_order.updated", cur["status"] if cur else None, upd["status"], "system:work_order_feed", "system", as_of,
            {"owner": wo.get("assignee_role"), "closed_at": upd.get("closed_at"), "resolution_code": upd.get("resolution_code"),
             "notes": upd.get("notes"), "next_step": "None: closed" if upd["status"] == "closed" else None,
             "owner_preserved": True, **({"crew_id": None, "crew_released": freed} if freed else {})})
    METRICS.inc("case_transitions_total", to=upd["status"])


def create(dma_id: str, actor: str, actor_role: str, title: str, next_step: str, run_id: str | None, as_of: str) -> dict:
    existing = db.one("SELECT * FROM case_projection WHERE dma_id=? AND status != 'closed' ORDER BY created_at LIMIT 1", (dma_id,))
    if existing:
        return {**existing, "note": "an active case already exists for this DMA"}
    cid = f"CASE-{dma_id}-{(db.one('SELECT COUNT(*) n FROM case_event') or {'n': 0})['n'] + 1:04d}"
    with db.transaction():
        _append(cid, "case.created", None, "proposed", actor, actor_role, as_of,
                {"dma_id": dma_id, "wo_id": None, "owner": None, "sent_to": None, "next_step": next_step, "title": title,
                 "last_run_id": run_id})
    METRICS.inc("case_transitions_total", to="proposed")
    log("case.created", case_id=cid, dma_id=dma_id, actor=actor)
    return db.one("SELECT * FROM case_projection WHERE case_id=?", (cid,))


def transition(case_id: str, to: str, actor: str, actor_role: str, note: str, as_of: str, owner: str | None = None,
               sent_to: str | None = None, next_step: str | None = None, run_id: str | None = None) -> dict:
    cur = db.one("SELECT * FROM case_projection WHERE case_id=?", (case_id,))
    if not cur:
        raise KeyError(f"case {case_id} not found")
    if to not in TRANSITIONS.get(cur["status"], set()):
        raise ValueError(f"transition {cur['status']} -> {to} not allowed (allowed: {sorted(TRANSITIONS.get(cur['status'], []))})")
    if not note or not note.strip():
        raise ValueError("a note is required for every transition")
    if not actor:
        raise ValueError("actor is required")
    if to == "assigned" and not owner:
        raise ValueError("assigning requires an owner")
    if to == "escalated" and not (sent_to or owner):
        raise ValueError("escalating requires sent_to (who it is escalated to)")
    payload = {"note": note.strip()}
    for k, v in (("owner", owner), ("sent_to", sent_to), ("next_step", next_step), ("last_run_id", run_id)):
        if v:
            payload[k] = v
    plan = _crew_plan(cur, to, owner, as_of)                 # validated before anything is written
    with db.transaction():
        _apply_crew_plan(cur, plan, actor, actor_role, as_of, payload, reason=to)
        _append(case_id, f"case.{to}", cur["status"], to, actor, actor_role, as_of, payload)
        if cur["wo_id"]:
            db.conn().execute("UPDATE work_order SET status=? WHERE wo_id=?",
                              ({"proposed": "open", "acknowledged": "assigned", "resolved": "in_progress"}.get(to, to), cur["wo_id"]))
    METRICS.inc("case_transitions_total", to=to)
    log("case.transition", case_id=case_id, frm=cur["status"], to=to, actor=actor, actor_role=actor_role)
    return db.one("SELECT * FROM case_projection WHERE case_id=?", (case_id,))


def correct(case_id: str, actor: str, actor_role: str, note: str, as_of: str, fields: dict) -> dict:
    """Corrections never edit or delete history: they append a compensating `case.correction` event."""
    cur = db.one("SELECT * FROM case_projection WHERE case_id=?", (case_id,))
    if not cur:
        raise KeyError(f"case {case_id} not found")
    if not note or not note.strip():
        raise ValueError("a note is required for a correction")
    bad = [k for k in fields if k not in CORRECTABLE]
    if bad or not fields:
        raise ValueError(f"correctable fields are {list(CORRECTABLE)} (got {sorted(fields) or 'none'})")
    plan = _crew_plan(cur, cur["status"], fields.get("owner"), as_of) if "owner" in fields else None
    payload = {"note": note.strip(), "corrected": fields, "previous": {k: cur.get(k) for k in fields}}
    with db.transaction():
        if plan:
            _apply_crew_plan(cur, plan, actor, actor_role, as_of, payload, reason="owner corrected")
        _append(case_id, "case.correction", cur["status"], None, actor, actor_role, as_of, payload)
    log("case.correction", case_id=case_id, fields=sorted(fields), actor=actor)
    return db.one("SELECT * FROM case_projection WHERE case_id=?", (case_id,))


def _crew_plan(cur: dict, to: str, owner: str | None, as_of: str | None) -> dict:
    """Decide what happens to field crews for this change. Raises ValueError (nothing written) if the crew cannot go."""
    current = crews.crew_for_case(cur["case_id"])
    if to in crews.RELEASE_ON:
        return {"release": bool(current), "assign": None}
    if not owner:
        return {"release": False, "assign": None}
    if owner in crews.ids():
        if owner == current:
            return {"release": False, "assign": None}
        crews.check_assignable(owner, as_of, cur["case_id"])
        return {"release": bool(current), "assign": owner}
    return {"release": bool(current), "assign": None}             # handed to a team or person: the crew is freed


def _apply_crew_plan(cur, plan, actor, actor_role, as_of, payload, reason) -> None:
    if plan["release"]:
        payload["crew_released"] = crews.release_case(cur["case_id"], actor, actor_role, as_of, reason)
        payload["crew_id"] = None
    if plan["assign"]:
        crews.assign(plan["assign"], cur["case_id"], cur["dma_id"], actor, actor_role, as_of)
        payload["crew_id"] = plan["assign"]


SORTS = {"updated": "p.updated_at DESC, p.case_id", "created": "p.created_at DESC, p.case_id",
         "deadline": "p.sla_due_at IS NULL, p.sla_due_at, p.case_id", "status": "p.status, p.case_id",
         "area": "p.dma_id, p.case_id", "case": "p.case_id"}
FILTERS = {"all": "1=1", "open": "p.status != 'closed'", "closed": "p.status = 'closed'",
           "needs_owner": "p.status != 'closed' AND (p.owner IS NULL OR p.owner = '')",
           "with_crew": "p.status != 'closed' AND p.crew_id IS NOT NULL",
           "in_progress": "p.status IN ('acknowledged','in_progress')", "escalated": "p.status = 'escalated'",
           "resolved": "p.status = 'resolved'", "assigned": "p.status = 'assigned'", "proposed": "p.status = 'proposed'",
           "overdue": "p.status NOT IN ('closed','resolved') AND p.sla_due_at IS NOT NULL AND p.sla_due_at < :as_of"}


def listing(as_of: str | None, flt: str = "open", sort: str = "updated", text: str = "", crew_id: str | None = None,
            dma_id: str | None = None) -> list[dict]:
    if flt not in FILTERS:
        raise ValueError(f"filter must be one of {list(FILTERS)}")
    if sort not in SORTS and sort != "priority":
        raise ValueError(f"sort must be one of {list(SORTS) + ['priority']}")
    where, args = [FILTERS[flt]], {"as_of": as_of or ""}
    if text:
        where.append("(p.case_id LIKE :t OR p.dma_id LIKE :t OR d.name LIKE :t OR p.owner LIKE :t OR p.title LIKE :t "
                     "OR p.wo_id LIKE :t OR c.crew_name LIKE :t)")
        args["t"] = f"%{text[:60]}%"
    if crew_id:
        where.append("p.crew_id = :crew")
        args["crew"] = crew_id
    if dma_id:
        where.append("p.dma_id = :dma")
        args["dma"] = dma_id
    rows = db.q("SELECT p.*, d.name dma_name, c.crew_name, "
                "(SELECT COUNT(*) FROM case_event e WHERE e.case_id=p.case_id) events, "
                "(SELECT MAX(created_at) FROM case_event e WHERE e.case_id=p.case_id) last_change_at "
                "FROM case_projection p LEFT JOIN dma d ON d.dma_id=p.dma_id LEFT JOIN crew c ON c.crew_id=p.crew_id "
                f"WHERE {' AND '.join(where)} ORDER BY {SORTS.get(sort, SORTS['updated'])}", args)
    for r in rows:
        r["overdue"] = bool(r["sla_due_at"] and as_of and r["sla_due_at"] < as_of and r["status"] not in ("closed", "resolved"))
    return rows


def counts(as_of: str | None) -> dict:
    out = {k: (db.one(f"SELECT COUNT(*) n FROM case_projection p WHERE {w}", {"as_of": as_of or ""}) or {"n": 0})["n"]
           for k, w in FILTERS.items()}
    out["by_status"] = {r["status"]: r["n"] for r in db.q("SELECT status, COUNT(*) n FROM case_projection GROUP BY status")}
    return out


def audit(case_id: str) -> list[dict]:
    rows = db.q("SELECT * FROM case_event WHERE case_id=? ORDER BY id", (case_id,))
    for r in rows:
        r["payload"] = json.loads(r.pop("payload_json") or "{}")
    return rows


def export_csv() -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["event_id", "case_id", "type", "from_status", "to_status", "actor", "actor_role", "as_of", "created_at",
                "policy_version", "payload"])
    for r in db.q("SELECT * FROM case_event ORDER BY id"):
        w.writerow([r["id"], r["case_id"], r["type"], r["from_status"], r["to_status"], r["actor"], r["actor_role"],
                    r["as_of"], r["created_at"], r["policy_version"], r["payload_json"]])
    return buf.getvalue()
