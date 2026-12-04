"""Aggregates for the charts. Everything is computed in SQL from the live database on every call, so each chart moves
the moment the data does: a scenario replay, a crew assignment, a ranking run or a click.

`build(as_of, days)` returns one document; the screen draws every chart on the overview and the small charts in the
other sections from it. No numbers are invented: each series says which table it comes from.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import activity, db

FMT = "%Y-%m-%dT%H:%M:%SZ"


def _ts(s: str) -> datetime:
    return datetime.strptime(s, FMT)


def _pct(a, b):
    return round(100.0 * a / b, 2) if b else None


def network(as_of: str, days: int) -> dict:
    """Whole-network daily water balance from `metric`: water in, water billed, the gap, and night use."""
    start = (_ts(as_of) - timedelta(days=days + 28)).strftime(FMT)
    rows = db.q("SELECT substr(observed_at,1,10) day, SUM(inflow_kl) inflow, SUM(metered_consumption_kl) billed, "
                "SUM(night_flow_kl_h) night, COUNT(*) areas FROM metric WHERE observed_at<=? AND observed_at>=? "
                "AND inflow_kl IS NOT NULL GROUP BY day ORDER BY day", (as_of, start))
    for r in rows:
        r["gap"] = round((r["inflow"] or 0) - (r["billed"] or 0), 1)
        r["gap_pct"] = _pct(r["gap"], r["inflow"])
        for k in ("inflow", "billed", "night"):
            r[k] = round(r[k] or 0, 1)
    shown, before = rows[-days:], rows[:-1][-28:]
    typical = round(sum(r["gap_pct"] or 0 for r in before) / len(before), 2) if before else None
    typical_night = round(sum(r["night"] for r in before) / len(before), 1) if before else None
    last = rows[-1] if rows else None
    return {"days": shown, "typical_gap_pct": typical, "typical_night": typical_night, "latest": last,
            "source": "metric (daily readings of every area)"}


def areas(as_of: str, days: int = 14) -> dict:
    start = (_ts(as_of) - timedelta(days=days)).strftime(FMT)
    out: dict = {}
    for r in db.q("SELECT dma_id, observed_at, night_flow_kl_h nf, inflow_kl i, metered_consumption_kl m FROM metric "
                  "WHERE observed_at<=? AND observed_at>? ORDER BY dma_id, observed_at", (as_of, start)):
        a = out.setdefault(r["dma_id"], {"night": [], "gap_pct": []})
        a["night"].append(round(r["nf"] or 0, 2))
        a["gap_pct"].append(_pct((r["i"] or 0) - (r["m"] or 0), r["i"]))
    return out


def complaints(as_of: str, days: int = 14) -> dict:
    end = _ts(as_of)
    start = (end - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    rows = db.q("SELECT substr(ts,1,10) day, channel, COUNT(*) n FROM report WHERE ts<=? AND substr(ts,1,10)>=? "
                "GROUP BY day, channel", (as_of, start))
    channels = sorted({r["channel"] or "other" for r in rows}) or ["app", "call_center", "social", "ward_booth"]
    series = []
    for i in range(days):
        d = (end - timedelta(days=days - 1 - i)).strftime("%Y-%m-%d")
        by = {c: 0 for c in channels}
        for r in rows:
            if r["day"] == d:
                by[r["channel"] or "other"] += r["n"]
        series.append({"day": d, "by": by, "total": sum(by.values())})
    last24 = db.one("SELECT COUNT(*) n FROM report WHERE ts<=? AND ts>?", (as_of, (end - timedelta(hours=24)).strftime(FMT)))
    dup = db.one("SELECT COUNT(*) n, SUM(duplicate_of IS NOT NULL AND duplicate_of != '') d FROM report WHERE is_history=0 AND ts<=?",
                 (as_of,))
    return {"days": series, "channels": channels, "last_24h": last24["n"] if last24 else 0,
            "current": dup["n"] if dup else 0, "marked_duplicates": (dup["d"] or 0) if dup else 0,
            "source": "report (citizen complaints, including the generated history)"}


def runs(limit: int = 12) -> dict:
    rs = db.q("SELECT run_id, created_at, trigger, intelligence_status, latency_ms FROM ranking_run "
              "ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,))[::-1]
    ids = [r["run_id"] for r in rs]
    items = db.q(f"SELECT run_id, dma_id, priority, rank FROM ranking_item WHERE run_id IN ({','.join('?' * len(ids))})", ids) if ids else []
    for r in rs:
        r["priority"] = {i["dma_id"]: i["priority"] for i in items if i["run_id"] == r["run_id"]}
    st = db.one("SELECT COUNT(*) n, AVG(latency_ms) ms, SUM(intelligence_status='intel') intel FROM "
                "(SELECT latency_ms, intelligence_status FROM ranking_run ORDER BY created_at DESC, rowid DESC LIMIT 50)") or {}
    total = db.one("SELECT COUNT(*) n FROM ranking_run") or {"n": 0}
    return {"runs": rs, "total": total["n"], "avg_latency_ms": round(st.get("ms") or 0, 1),
            "intel_share": _pct(st.get("intel") or 0, st.get("n") or 0), "source": "ranking_run + ranking_item"}


def operator_activity(minutes: int = 30) -> dict:
    activity.flush()
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    start = now - timedelta(minutes=minutes - 1)
    rows = db.q("SELECT substr(ts,1,16) m, kind, COUNT(*) n FROM activity_log WHERE ts>=? GROUP BY m, kind",
                (start.strftime("%Y-%m-%dT%H:%M"),))
    series = []
    for i in range(minutes):
        m = (start + timedelta(minutes=i)).strftime("%Y-%m-%dT%H:%M")
        by = {k: 0 for k in activity.KINDS}
        for r in rows:
            if r["m"] == m:
                by[r["kind"]] = r["n"]
        series.append({"minute": m + "Z", "by": by})
    tot = {r["kind"]: r["n"] for r in db.q("SELECT kind, COUNT(*) n FROM activity_log GROUP BY kind")}
    return {"minutes": series, "totals": tot, "source": "activity_log"}


def cases_view(as_of: str) -> dict:
    rows = db.q("SELECT p.status, p.owner, p.crew_id, p.sla_due_at FROM case_projection p")
    b = {"overdue": 0, "under_24h": 0, "h24_72": 0, "over_72h": 0, "no_deadline": 0}
    who = {"crew": 0, "team": 0, "nobody": 0}
    crew_ids = {r["crew_id"] for r in db.q("SELECT crew_id FROM crew")}
    for r in rows:
        if r["status"] == "closed":
            continue
        who["crew" if r["owner"] in crew_ids else "team" if r["owner"] else "nobody"] += 1
        if r["status"] == "resolved":
            continue
        if not r["sla_due_at"]:
            b["no_deadline"] += 1
            continue
        h = (_ts(r["sla_due_at"]) - _ts(as_of)).total_seconds() / 3600
        b["overdue" if h < 0 else "under_24h" if h < 24 else "h24_72" if h < 72 else "over_72h"] += 1
    by_status = {r["status"]: r["n"] for r in db.q("SELECT status, COUNT(*) n FROM case_projection GROUP BY status")}
    return {"deadlines": b, "who": who, "by_status": by_status, "source": "case_projection"}


def people() -> dict:
    return {"duty": {r["duty_status"]: r["n"] for r in db.q("SELECT duty_status, COUNT(*) n FROM crew_member GROUP BY duty_status")},
            "roles": {r["role"]: r["n"] for r in db.q("SELECT role, COUNT(*) n FROM crew_member GROUP BY role")}}


def data_in() -> dict:
    b = db.one("SELECT COUNT(*) files, SUM(accepted) ok, SUM(rejected) bad, SUM(duplicates) dup FROM ingest_batch") or {}
    by = db.q("SELECT entity, SUM(accepted) ok, SUM(rejected) bad FROM ingest_batch GROUP BY entity ORDER BY ok DESC")
    return {"files": b.get("files") or 0, "accepted": b.get("ok") or 0, "rejected": b.get("bad") or 0,
            "duplicates": b.get("dup") or 0, "by_entity": by, "source": "ingest_batch"}


def build(as_of: str, days: int = 14) -> dict:
    days = max(7, min(48, int(days)))
    return {"as_of": as_of, "range_days": days, "generated_at": db.now_utc(), "network": network(as_of, days),
            "areas": areas(as_of, 14), "complaints": complaints(as_of, 14), "runs": runs(12),
            "activity": operator_activity(30), "cases": cases_view(as_of), "people": people(), "data_in": data_in()}
