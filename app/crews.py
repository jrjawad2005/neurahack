"""Crews and staff (a small HR roster): who is on duty, which crew is free, and which case each crew is working on.

Everything here lives in SQLite and every change is written as an append-only `crew_event`, so the screen and the
audit trail always come from the database:

* `crew`            – the crew list (from the Data_Pack `crews.csv`), plus the duty status the control room sets.
* `crew_member`     – the people in each crew and their duty status (on duty, off duty, on leave, sick).
* `crew_assignment` – one row per crew-to-case assignment; `released_at` is filled when the job ends.

A crew's live state is worked out from those three tables and the data clock (`as_of`):
free -> on a job -> at its job limit, or off shift / busy elsewhere / nobody on duty.
"""
from __future__ import annotations

import csv
import json
import os
import re

from . import db
from .logs import log

MEMBERS_CSV = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "generated", "crew_members.csv")
CREW_STATUS = ("available", "busy", "off_shift")                       # what the control room can set
MEMBER_STATUS = ("on_duty", "off_duty", "on_leave", "sick")
ROLES = ("crew_lead", "acoustic_technician", "pipe_fitter", "excavator_operator", "engineer", "pressure_technician",
         "meter_auditor", "data_clerk", "driver")
STATE_LABEL = {"free": "Free", "on_job": "On a job", "full": "At job limit", "busy": "Busy with other work",
               "off_shift": "Off shift", "no_staff": "Nobody on duty"}
ASSIGNABLE = {"free", "on_job"}
RELEASE_ON = {"resolved", "closed", "proposed"}                      # case states that end a crew's job
_NAME = re.compile(r"^[A-Za-zঀ-৿][A-Za-zঀ-৿ .'\-]{1,59}$")


def _event(crew_id, etype, actor, actor_role, as_of, payload, member_id=None) -> None:
    db.conn().execute("INSERT INTO crew_event(crew_id,member_id,type,actor,actor_role,as_of,created_at,payload_json) "
                      "VALUES(?,?,?,?,?,?,?,?)", (crew_id, member_id, etype, actor, actor_role, as_of, db.now_utc(),
                                                  json.dumps(payload, ensure_ascii=False)))


def seed_members() -> int:
    """Load the (synthetic) staff list once, when the crew_member table is empty."""
    if db.one("SELECT 1 FROM crew_member LIMIT 1") or not os.path.exists(MEMBERS_CSV):
        return 0
    with open(MEMBERS_CSV, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    now = db.now_utc()
    with db.transaction() as c:
        for r in rows:
            c.execute("INSERT OR IGNORE INTO crew_member VALUES(?,?,?,?,?,?,?,?)",
                      (r["member_id"], r["crew_id"], r["full_name"], r["role"], r["duty_status"], r.get("phone_ext"), now, now))
    return len(rows)


def ids() -> set[str]:
    return {r["crew_id"] for r in db.q("SELECT crew_id FROM crew")}


def _on_shift(c: dict, as_of: str | None) -> bool:
    return not as_of or (c["shift_start"] or "") <= as_of <= (c["shift_end"] or "9999")


def _state(c: dict, jobs: int, on_duty: int, has_members: bool, as_of: str | None) -> str:
    on_shift = _on_shift(c, as_of)
    if c["status"] == "off_shift" or not on_shift:
        return "off_shift"
    if c["status"] == "busy":
        return "busy"
    if has_members and on_duty == 0:
        return "no_staff"
    cap = int(c.get("max_jobs_per_shift") or 1)
    return "full" if jobs >= cap else "on_job" if jobs else "free"


def roster(as_of: str | None) -> list[dict]:
    crews = db.q("SELECT * FROM crew ORDER BY crew_id")
    members = db.q("SELECT * FROM crew_member ORDER BY crew_id, role != 'crew_lead', full_name")
    jobs = db.q("SELECT a.*, p.status case_status, p.title, d.name dma_name FROM crew_assignment a "
                "LEFT JOIN case_projection p ON p.case_id=a.case_id LEFT JOIN dma d ON d.dma_id=a.dma_id "
                "WHERE a.released_at IS NULL ORDER BY a.id")
    out = []
    for c in crews:
        mem = [m for m in members if m["crew_id"] == c["crew_id"]]
        cj = [j for j in jobs if j["crew_id"] == c["crew_id"]]
        on_duty = sum(1 for m in mem if m["duty_status"] == "on_duty")
        st = _state(c, len(cj), on_duty, bool(mem), as_of)
        cap = int(c.get("max_jobs_per_shift") or 1)
        out.append({**c, "state": st, "state_label": STATE_LABEL[st], "assignable": st in ASSIGNABLE, "on_shift": _on_shift(c, as_of),
                    "jobs": cj, "job_count": len(cj), "capacity": cap, "members": mem, "staff_total": len(mem),
                    "staff_on_duty": on_duty, "lead": next((m["full_name"] for m in mem if m["role"] == "crew_lead"), None)})
    return out


def summary(as_of: str | None) -> dict:
    r = roster(as_of)
    count = {k: sum(1 for c in r if c["state"] == k) for k in STATE_LABEL}
    return {"total": len(r), "free": count["free"], "working": count["on_job"] + count["full"], "states": count,
            "assignable": sum(1 for c in r if c["assignable"]), "active_jobs": sum(c["job_count"] for c in r),
            "staff_total": sum(c["staff_total"] for c in r), "staff_on_duty": sum(c["staff_on_duty"] for c in r)}


def crew_for_case(case_id: str) -> str | None:
    r = db.one("SELECT crew_id FROM crew_assignment WHERE case_id=? AND released_at IS NULL ORDER BY id DESC LIMIT 1", (case_id,))
    return r["crew_id"] if r else None


def check_assignable(crew_id: str, as_of: str | None, case_id: str | None = None) -> dict:
    c = next((x for x in roster(as_of) if x["crew_id"] == crew_id), None)
    if not c:
        raise ValueError(f"unknown crew {crew_id}")
    if case_id and any(j["case_id"] == case_id for j in c["jobs"]):
        return c                                                          # already on this case
    if not c["assignable"]:
        why = {"full": f"{c['crew_name']} already has {c['job_count']} of {c['capacity']} jobs",
               "off_shift": f"{c['crew_name']} is off shift", "busy": f"{c['crew_name']} is busy with other work",
               "no_staff": f"nobody in {c['crew_name']} is on duty"}[c["state"]]
        raise ValueError(f"cannot assign: {why}. Choose another crew or a team.")
    return c


def assign(crew_id: str, case_id: str, dma_id: str | None, actor: str, actor_role: str, as_of: str | None) -> None:
    """Call inside a transaction, after check_assignable."""
    if crew_for_case(case_id) == crew_id:
        return
    db.conn().execute("INSERT INTO crew_assignment(crew_id,case_id,dma_id,assigned_at,assigned_by,as_of) VALUES(?,?,?,?,?,?)",
                      (crew_id, case_id, dma_id, db.now_utc(), actor, as_of))
    _event(crew_id, "crew.assigned", actor, actor_role, as_of, {"case_id": case_id, "dma_id": dma_id})
    log("crew.assigned", crew_id=crew_id, case_id=case_id, actor=actor)


def release_case(case_id: str, actor: str, actor_role: str, as_of: str | None, reason: str) -> list[str]:
    """Call inside a transaction. Ends every open assignment for the case; returns the crews that were freed."""
    rows = db.q("SELECT id, crew_id FROM crew_assignment WHERE case_id=? AND released_at IS NULL", (case_id,))
    for r in rows:
        db.conn().execute("UPDATE crew_assignment SET released_at=?, released_by=?, release_reason=? WHERE id=?",
                          (db.now_utc(), actor, reason, r["id"]))
        _event(r["crew_id"], "crew.released", actor, actor_role, as_of, {"case_id": case_id, "reason": reason})
        log("crew.released", crew_id=r["crew_id"], case_id=case_id, reason=reason)
    return [r["crew_id"] for r in rows]


def set_status(crew_id: str, status: str, actor: str, actor_role: str, note: str, as_of: str | None, call_in: bool = False,
               hours: float = 8) -> dict:
    """Set what the control room knows about a crew. `call_in` brings an off-shift crew in for an extra shift of `hours`
    starting at the current data time (its shift times are changed and the change is recorded)."""
    cur = db.one("SELECT * FROM crew WHERE crew_id=?", (crew_id,))
    if not cur:
        raise KeyError(f"crew {crew_id} not found")
    if status not in CREW_STATUS:
        raise ValueError(f"status must be one of {list(CREW_STATUS)}")
    if not (note or "").strip():
        raise ValueError("a note is required")
    open_jobs = db.q("SELECT case_id FROM crew_assignment WHERE crew_id=? AND released_at IS NULL", (crew_id,))
    if status != "available" and open_jobs:
        raise ValueError(f"{cur['crew_name']} is still on {', '.join(j['case_id'] for j in open_jobs)}. "
                         "Move the case to another crew or finish it first.")
    if call_in and (status != "available" or not as_of):
        raise ValueError("a call-in makes the crew available from the current data time")
    if call_in and not 1 <= float(hours) <= 12:
        raise ValueError("an extra shift is 1 to 12 hours")
    with db.transaction() as c:
        c.execute("UPDATE crew SET status=? WHERE crew_id=?", (status, crew_id))
        payload = {"from": cur["status"], "to": status, "note": note.strip()}
        if call_in:
            from datetime import datetime, timedelta
            end = (datetime.strptime(as_of, "%Y-%m-%dT%H:%M:%SZ") + timedelta(hours=float(hours))).strftime("%Y-%m-%dT%H:%M:%SZ")
            c.execute("UPDATE crew SET shift='extra', shift_start=?, shift_end=? WHERE crew_id=?", (as_of, end, crew_id))
            payload.update({"call_in": True, "previous_shift": [cur["shift_start"], cur["shift_end"]], "shift": [as_of, end]})
        _event(crew_id, "crew.called_in" if call_in else "crew.status_changed", actor, actor_role, as_of, payload)
    log("crew.status_changed", crew_id=crew_id, to=status, actor=actor)
    return db.one("SELECT * FROM crew WHERE crew_id=?", (crew_id,))


def _clean_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not _NAME.match(name):
        raise ValueError("name must be 2-60 letters (spaces, dots, hyphens and apostrophes allowed)")
    return name


def add_member(crew_id: str, full_name: str, role: str, actor: str, actor_role: str, as_of: str | None,
               duty_status: str = "off_duty", phone_ext: str | None = None) -> dict:
    if not db.one("SELECT 1 FROM crew WHERE crew_id=?", (crew_id,)):
        raise ValueError(f"unknown crew {crew_id}")
    if role not in ROLES:
        raise ValueError(f"role must be one of {list(ROLES)}")
    if duty_status not in MEMBER_STATUS:
        raise ValueError(f"duty status must be one of {list(MEMBER_STATUS)}")
    if phone_ext and not re.fullmatch(r"\d{2,6}", str(phone_ext)):
        raise ValueError("extension must be 2-6 digits")
    name = _clean_name(full_name)
    n = (db.one("SELECT COUNT(*) n FROM crew_member") or {"n": 0})["n"] + 1
    mid = f"STF-{n:03d}"
    while db.one("SELECT 1 FROM crew_member WHERE member_id=?", (mid,)):
        n += 1
        mid = f"STF-{n:03d}"
    now = db.now_utc()
    with db.transaction() as c:
        c.execute("INSERT INTO crew_member VALUES(?,?,?,?,?,?,?,?)", (mid, crew_id, name, role, duty_status, phone_ext, now, now))
        _event(crew_id, "member.added", actor, actor_role, as_of, {"role": role, "duty_status": duty_status}, member_id=mid)
    log("member.added", member_id=mid, crew_id=crew_id, actor=actor)          # no names in logs (PII)
    return db.one("SELECT * FROM crew_member WHERE member_id=?", (mid,))


def update_member(member_id: str, actor: str, actor_role: str, as_of: str | None, note: str = "", **fields) -> dict:
    cur = db.one("SELECT * FROM crew_member WHERE member_id=?", (member_id,))
    if not cur:
        raise KeyError(f"staff member {member_id} not found")
    ch = {}
    if fields.get("duty_status") is not None:
        if fields["duty_status"] not in MEMBER_STATUS:
            raise ValueError(f"duty status must be one of {list(MEMBER_STATUS)}")
        ch["duty_status"] = fields["duty_status"]
    if fields.get("role") is not None:
        if fields["role"] not in ROLES:
            raise ValueError(f"role must be one of {list(ROLES)}")
        ch["role"] = fields["role"]
    if fields.get("crew_id") is not None:
        if not db.one("SELECT 1 FROM crew WHERE crew_id=?", (fields["crew_id"],)):
            raise ValueError(f"unknown crew {fields['crew_id']}")
        ch["crew_id"] = fields["crew_id"]
    if fields.get("full_name") is not None:
        ch["full_name"] = _clean_name(fields["full_name"])
    ch = {k: v for k, v in ch.items() if v != cur.get(k)}
    if not ch:
        raise ValueError("nothing to change")
    with db.transaction() as c:
        c.execute(f"UPDATE crew_member SET {', '.join(f'{k}=?' for k in ch)}, updated_at=? WHERE member_id=?",
                  (*ch.values(), db.now_utc(), member_id))
        prev = {k: cur.get(k) for k in ch if k != "full_name"}
        _event(ch.get("crew_id", cur["crew_id"]), "member.updated", actor, actor_role, as_of,
               {"changed": {k: v for k, v in ch.items() if k != "full_name"}, "renamed": "full_name" in ch,
                "previous": prev, "note": (note or "").strip()}, member_id=member_id)
    log("member.updated", member_id=member_id, fields=sorted(ch), actor=actor)
    return db.one("SELECT * FROM crew_member WHERE member_id=?", (member_id,))


def history(crew_id: str | None = None, limit: int = 200) -> list[dict]:
    rows = db.q("SELECT * FROM crew_event " + ("WHERE crew_id=? " if crew_id else "") + "ORDER BY id DESC LIMIT ?",
                ((crew_id, limit) if crew_id else (limit,)))
    for r in rows:
        r["payload"] = json.loads(r.pop("payload_json") or "{}")
    return rows


def assignments(crew_id: str | None = None, limit: int = 200) -> list[dict]:
    return db.q("SELECT * FROM crew_assignment " + ("WHERE crew_id=? " if crew_id else "") + "ORDER BY id DESC LIMIT ?",
                ((crew_id, limit) if crew_id else (limit,)))


def for_ranking(as_of: str | None) -> list[dict]:
    """Crews as the ranker should see them: only crews that can take work, with their remaining job slots."""
    out = []
    for c in roster(as_of):
        base = {k: c[k] for k in ("crew_id", "crew_name", "crew_type", "assignee_role", "shift", "shift_start", "shift_end",
                                  "base_zone_code", "batch_id")}
        st = "available" if c["assignable"] else (c["status"] if c["status"] != "available" else "busy")
        out.append({**base, "status": st,
                    "max_jobs_per_shift": max(0, c["capacity"] - c["job_count"]) if c["assignable"] else c["capacity"]})
    return out
