"""Activity log: one database table that records everything that happens on the platform.

Three kinds of row go into `activity_log`:

* `click`   – what the operator did on the screen (button, tab, filter, selection), sent by the browser in small batches.
* `event`   – what changed on the server (ranking run, case or crew change, data received, failure switched on/off).
* `write` / `read` – every API call that changed data (POST) or fetched data (GET), with status and duration.

Rows are queued in memory and written in batches by a background thread (every FLUSH_S seconds), so logging never
slows down a request or runs inside someone else's transaction. While the database is (simulated) down the rows wait
in the queue and are written as soon as it is back. Free text is never logged (notes, search words beyond 60 chars,
staff names): only ids, labels and numbers. Old rows are pruned beyond MAX_ROWS.
"""
from __future__ import annotations

import csv
import io
import json
import os
import threading
import time
from datetime import datetime, timezone

from . import db

FLUSH_S = float(os.environ.get("ACTIVITY_FLUSH_S", "0.5"))
MAX_ROWS = int(os.environ.get("ACTIVITY_MAX_ROWS", "100000"))
KINDS = ("click", "event", "write", "read")
CLICK_ACTIONS = {"click", "change", "select", "tab", "view", "filter", "sort", "search", "open", "close", "copy", "toggle",
                 "submit", "page"}
COLS = ("ts", "kind", "type", "level", "message", "actor", "session_id", "dma_id", "case_id", "crew_id", "method", "path",
        "status", "ms", "data_json")
_q: list[tuple] = []
_lock = threading.Lock()
_t = {"thread": None, "stop": threading.Event(), "blocked": lambda: False, "written": 0}


def _s(v, n=120):
    if v is None:
        return None
    v = str(v).replace("\n", " ").strip()
    return v[:n] or None


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def record(kind: str, **f) -> None:
    data = f.pop("data", None)
    row = (f.get("ts") or now(), kind, _s(f.get("type"), 60), _s(f.get("level"), 10), _s(f.get("message"), 300),
           _s(f.get("actor"), 60), _s(f.get("session_id"), 40), _s(f.get("dma_id"), 40), _s(f.get("case_id"), 60),
           _s(f.get("crew_id"), 40), _s(f.get("method"), 8), _s(f.get("path"), 200), f.get("status"), f.get("ms"),
           json.dumps(data, ensure_ascii=False, default=str)[:2000] if data else None)
    with _lock:
        _q.append(row)
        if len(_q) > 20000:                   # database gone for a long time: keep the newest
            del _q[:len(_q) - 20000]


def from_event(ev: dict) -> None:
    """Sink for the live event bus: every event except the internal screen-fingerprint ones is stored."""
    if ev.get("type") in ("state", "hello"):
        return
    extra = {k: v for k, v in ev.items() if k not in ("seq", "type", "message", "level", "ts", "dma_id", "case_id", "crew_id",
                                                     "actor")}
    record("event", ts=ev.get("ts"), type=ev.get("type"), level=ev.get("level"), message=ev.get("message"),
           actor=ev.get("actor"), dma_id=ev.get("dma_id"), case_id=ev.get("case_id"), crew_id=ev.get("crew_id"),
           data={"seq": ev.get("seq"), **extra} if extra or ev.get("seq") else None)


def clicks(session_id: str | None, actor: str | None, events: list) -> int:
    """Store a batch of screen actions from the browser. Input is validated and trimmed; unknown actions are dropped."""
    if not isinstance(events, list):
        raise ValueError("events must be a list")
    if len(events) > 100:
        raise ValueError("at most 100 events per batch")
    n = 0
    for e in events:
        if not isinstance(e, dict) or e.get("action") not in CLICK_ACTIONS:
            continue
        ts = _s(e.get("ts"), 30)
        if not ts or not ts[:4].isdigit():
            ts = None
        record("click", ts=ts, type=e.get("action"), message=_s(e.get("label"), 120), actor=actor, session_id=session_id,
               dma_id=e.get("dma_id"), case_id=e.get("case_id"), crew_id=e.get("crew_id"),
               path=_s(e.get("target"), 120), data={"view": _s(e.get("view"), 30), "value": _s(e.get("value"), 60)}
               if e.get("view") or e.get("value") else None)
        n += 1
    return n


def flush() -> int:
    if _t["blocked"]():
        return 0
    with _lock:
        rows = _q[:]
        _q.clear()
    if not rows:
        return 0
    try:
        with db.transaction() as c:
            c.executemany(f"INSERT INTO activity_log({','.join(COLS)}) VALUES({','.join('?' * len(COLS))})", rows)
            _t["written"] += len(rows)
            if _t["written"] >= 2000:
                _t["written"] = 0
                c.execute("DELETE FROM activity_log WHERE id <= (SELECT MAX(id) FROM activity_log) - ?", (MAX_ROWS,))
    except Exception:  # noqa: BLE001 - put them back and try again next tick
        with _lock:
            _q[:0] = rows
        return 0
    return len(rows)


def pending() -> int:
    with _lock:
        return len(_q)


def _loop():
    while not _t["stop"].wait(FLUSH_S):
        flush()


def start(blocked=None) -> None:
    if blocked:
        _t["blocked"] = blocked
    if _t["thread"] and _t["thread"].is_alive():
        return
    _t["stop"].clear()
    _t["thread"] = threading.Thread(target=_loop, name="activity-writer", daemon=True)
    _t["thread"].start()


def stop() -> None:
    _t["stop"].set()
    flush()


def query(kind: str | None = None, text: str = "", limit: int = 100, before: int | None = None, case_id: str | None = None,
          crew_id: str | None = None, dma_id: str | None = None, session_id: str | None = None) -> dict:
    flush()
    where, args = ["1=1"], []
    if kind:
        ks = [k for k in kind.split(",") if k in KINDS]
        if ks:
            where.append(f"kind IN ({','.join('?' * len(ks))})")
            args += ks
    for col, v in (("case_id", case_id), ("crew_id", crew_id), ("dma_id", dma_id), ("session_id", session_id)):
        if v:
            where.append(f"{col}=?")
            args.append(v)
    if text:
        where.append("(message LIKE ? OR type LIKE ? OR path LIKE ? OR case_id LIKE ? OR dma_id LIKE ? OR crew_id LIKE ?)")
        args += [f"%{text[:60]}%"] * 6
    if before:
        where.append("id < ?")
        args.append(int(before))
    limit = max(1, min(500, int(limit)))
    rows = db.q(f"SELECT * FROM activity_log WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?", (*args, limit))
    for r in rows:
        r["data"] = json.loads(r.pop("data_json")) if r.get("data_json") else None
    tot = {r["kind"]: r["n"] for r in db.q("SELECT kind, COUNT(*) n FROM activity_log GROUP BY kind")}
    return {"rows": rows, "counts": tot, "total": sum(tot.values()), "pending": pending(),
            "next_before": rows[-1]["id"] if len(rows) == limit else None}


def export_csv(kind: str | None = None) -> str:
    flush()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(("id",) + COLS)
    sql = "SELECT * FROM activity_log" + (" WHERE kind=?" if kind in KINDS else "") + " ORDER BY id"
    for r in db.q(sql, (kind,) if kind in KINDS else ()):
        w.writerow([r["id"]] + [r[c] for c in COLS])
    return buf.getvalue()


def wait_flushed(timeout: float = 3.0) -> None:
    t = time.monotonic() + timeout
    while pending() and time.monotonic() < t:
        flush()
        time.sleep(0.05)
