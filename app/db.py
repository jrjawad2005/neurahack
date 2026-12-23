"""SQLite storage (WAL). The api service is the only writer."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone

# Vercel's disk is read-only except /tmp, so the demo database lives there (it resets whenever Vercel starts a new instance).
_DEFAULT_DB = ("/tmp/nrw/platform.db" if os.environ.get("VERCEL") else
               os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "var", "platform.db"))
DB_PATH = os.environ.get("DB_PATH", _DEFAULT_DB)

SCHEMA = """
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dma (dma_id TEXT PRIMARY KEY, name TEXT, zone_code TEXT, centroid_lat REAL, centroid_lon REAL,
  population_est INTEGER, pipe_km_est REAL, parent_dma_id TEXT, polygon_json TEXT, batch_id TEXT);
CREATE TABLE IF NOT EXISTS critical_site (site_id TEXT PRIMARY KEY, name TEXT, site_type TEXT, dma_id TEXT, lat REAL, lon REAL, batch_id TEXT);
CREATE TABLE IF NOT EXISTS crew (crew_id TEXT PRIMARY KEY, crew_name TEXT, crew_type TEXT, assignee_role TEXT, shift TEXT,
  shift_start TEXT, shift_end TEXT, status TEXT, base_zone_code TEXT, max_jobs_per_shift INTEGER, batch_id TEXT);
CREATE TABLE IF NOT EXISTS landmark (landmark_id TEXT PRIMARY KEY, landmark TEXT, aliases TEXT, dma_id TEXT, lat REAL, lon REAL, batch_id TEXT);
CREATE TABLE IF NOT EXISTS metric (id INTEGER PRIMARY KEY AUTOINCREMENT, dma_id TEXT NOT NULL, observed_at TEXT NOT NULL,
  metered_consumption_kl REAL, night_flow_kl_h REAL, inflow_kl REAL, flags_json TEXT, ground_truth_tag TEXT,
  record_source TEXT, batch_id TEXT, ingested_at TEXT, UNIQUE(dma_id, observed_at));
CREATE TABLE IF NOT EXISTS data_quality_event (id INTEGER PRIMARY KEY AUTOINCREMENT, dma_id TEXT, sensor_id TEXT,
  flags_json TEXT, effective_at TEXT, effective_until TEXT, applies_to_observed_at TEXT, reason TEXT, batch_id TEXT, ingested_at TEXT);
CREATE TABLE IF NOT EXISTS sensor_status (id INTEGER PRIMARY KEY AUTOINCREMENT, sensor_id TEXT, dma_id TEXT, feed_status TEXT,
  last_live_at TEXT, effective_at TEXT, batch_id TEXT, ingested_at TEXT);
CREATE TABLE IF NOT EXISTS pressure_event (event_id TEXT PRIMARY KEY, dma_id TEXT, ts_start TEXT, ts_end TEXT, severity TEXT,
  pressure_kpa REAL, sensor_id TEXT, feed_status TEXT, record_source TEXT, batch_id TEXT, ingested_at TEXT);
CREATE TABLE IF NOT EXISTS report (report_id TEXT PRIMARY KEY, ts TEXT, channel TEXT, text TEXT, language TEXT, landmark TEXT,
  dma_id_hint TEXT, lat REAL, lon REAL, duplicate_of TEXT, is_history INTEGER DEFAULT 0, record_source TEXT, batch_id TEXT, ingested_at TEXT);
CREATE TABLE IF NOT EXISTS work_order (wo_id TEXT PRIMARY KEY, dma_id TEXT, opened_at TEXT, type TEXT, status TEXT,
  priority_hint TEXT, sla_hours_remaining REAL, sla_due_at TEXT, assignee_role TEXT, closed_at TEXT, resolution_code TEXT,
  notes TEXT, batch_id TEXT, ingested_at TEXT);
CREATE TABLE IF NOT EXISTS ingest_batch (batch_id TEXT PRIMARY KEY, entity TEXT, file_name TEXT, sha256 TEXT,
  replay_session_id TEXT, accepted INTEGER, rejected INTEGER, duplicates INTEGER, status TEXT, created_at TEXT, as_of TEXT);
CREATE TABLE IF NOT EXISTS rejection (id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id TEXT, entity TEXT, row_no INTEGER,
  raw_json TEXT, reasons_json TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS replay_session (replay_session_id TEXT PRIMARY KEY, scenario TEXT, started_at TEXT,
  as_of_before TEXT, as_of_after TEXT, status TEXT, run_id TEXT);
CREATE TABLE IF NOT EXISTS ranking_run (run_id TEXT PRIMARY KEY, replay_session_id TEXT, trigger TEXT, as_of TEXT, created_at TEXT,
  input_watermark TEXT, input_summary_json TEXT, baseline_version TEXT, policy_version TEXT, model_version TEXT,
  intelligence_status TEXT, fallback_used INTEGER, latency_ms REAL, payload_json TEXT);
CREATE TABLE IF NOT EXISTS ranking_item (run_id TEXT, dma_id TEXT, rank INTEGER, priority REAL, verdict TEXT,
  evidence_strength TEXT, review_required INTEGER, PRIMARY KEY (run_id, dma_id));
CREATE TABLE IF NOT EXISTS role_evidence (id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, dma_id TEXT, role TEXT,
  status TEXT, evidence_json TEXT);
CREATE TABLE IF NOT EXISTS case_event (id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, type TEXT, from_status TEXT,
  to_status TEXT, actor TEXT, actor_role TEXT, as_of TEXT, created_at TEXT, payload_json TEXT, policy_version TEXT);
CREATE TABLE IF NOT EXISTS case_projection (case_id TEXT PRIMARY KEY, dma_id TEXT, wo_id TEXT, status TEXT, owner TEXT,
  sent_to TEXT, next_step TEXT, title TEXT, created_at TEXT, updated_at TEXT, last_run_id TEXT, sla_due_at TEXT, crew_id TEXT);
CREATE INDEX IF NOT EXISTS ix_metric_dma ON metric(dma_id, observed_at);
CREATE INDEX IF NOT EXISTS ix_case_event ON case_event(case_id, id);
CREATE TABLE IF NOT EXISTS crew_member (member_id TEXT PRIMARY KEY, crew_id TEXT, full_name TEXT NOT NULL, role TEXT,
  duty_status TEXT, phone_ext TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS crew_assignment (id INTEGER PRIMARY KEY AUTOINCREMENT, crew_id TEXT NOT NULL, case_id TEXT NOT NULL,
  dma_id TEXT, assigned_at TEXT, assigned_by TEXT, as_of TEXT, released_at TEXT, released_by TEXT, release_reason TEXT);
CREATE INDEX IF NOT EXISTS ix_assign_open ON crew_assignment(crew_id, released_at);
CREATE TABLE IF NOT EXISTS crew_event (id INTEGER PRIMARY KEY AUTOINCREMENT, crew_id TEXT, member_id TEXT, type TEXT,
  actor TEXT, actor_role TEXT, as_of TEXT, created_at TEXT, payload_json TEXT);
CREATE TABLE IF NOT EXISTS activity_log (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, kind TEXT NOT NULL,
  type TEXT, level TEXT, message TEXT, actor TEXT, session_id TEXT, dma_id TEXT, case_id TEXT, crew_id TEXT,
  method TEXT, path TEXT, status INTEGER, ms REAL, data_json TEXT);
CREATE INDEX IF NOT EXISTS ix_activity_kind ON activity_log(kind, id);
"""

_local = threading.local()
_lock = threading.RLock()      # serialise writers inside this process (SQLite allows one writer)


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def conn() -> sqlite3.Connection:
    c = getattr(_local, "conn", None)
    if c is None:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        c = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.execute("PRAGMA busy_timeout=30000")
        _local.conn = c
    return c


def init() -> None:
    with _lock:
        conn().executescript(SCHEMA)
        cols = {r[1] for r in conn().execute("PRAGMA table_info(case_projection)").fetchall()}
        if "sla_due_at" not in cols:                       # migration for databases created before v1.1
            conn().execute("ALTER TABLE case_projection ADD COLUMN sla_due_at TEXT")
        if "crew_id" not in cols:                          # migration for databases created before v1.3
            conn().execute("ALTER TABLE case_projection ADD COLUMN crew_id TEXT")
        conn().commit()


def reset_file() -> None:
    """Delete the database file (used by `reset`)."""
    c = getattr(_local, "conn", None)
    if c is not None:
        c.close()
        _local.conn = None
    for suffix in ("", "-wal", "-shm"):
        try:
            os.remove(DB_PATH + suffix)
        except FileNotFoundError:
            pass


def q(sql: str, args=()) -> list[dict]:
    return [dict(r) for r in conn().execute(sql, args).fetchall()]


def one(sql: str, args=()) -> dict | None:
    r = conn().execute(sql, args).fetchone()
    return dict(r) if r else None


def get_state(key: str, default=None):
    r = one("SELECT value FROM state WHERE key=?", (key,))
    return json.loads(r["value"]) if r else default


def set_state(key: str, value) -> None:
    conn().execute("INSERT INTO state(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                   (key, json.dumps(value)))


class transaction:
    """`with transaction():` -> one SQLite transaction under the process write lock.

    Nestable: an inner `with transaction()` joins the outer one, so a whole replay bundle (several files) commits
    or rolls back as a unit. Only the outermost block commits.
    """

    def __enter__(self):
        _lock.acquire()
        depth = getattr(_local, "depth", 0)
        if depth == 0:
            conn().execute("BEGIN IMMEDIATE")
        _local.depth = depth + 1
        return conn()

    def __exit__(self, exc_type, exc, tb):
        try:
            _local.depth -= 1
            if _local.depth == 0:
                if exc_type:
                    conn().rollback()
                else:
                    conn().commit()
        finally:
            _lock.release()
        return False


KEEP_ON_RESET = {"activity_log"}     # the activity / click log is an audit trail: a demo reset does not erase it


def wipe() -> None:
    """Empty every table (used by reset). Safer than deleting the file while other threads hold connections."""
    with transaction() as c:
        for (name,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
            if name not in KEEP_ON_RESET:
                c.execute(f"DELETE FROM {name}")
