"""Role 2: Hydraulic and operational intelligence (transparent rules, no learned weights).

Scenario C: when the pressure feed is stale or offline, pressure evidence is FROZEN at the sensor's last_live_at
(events after it are not trusted), and the absence of events is not read as normal pressure.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from .fusion import normalise, validate_mass

SEVERITY_MASS = {"high": 0.5, "medium": 0.35, "low": 0.2}


def _ts(s: str | None) -> datetime | None:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ") if s else None


def analyse(dma_id: str, as_of: str, pressure_events: list[dict], sensor: dict | None,
            work_orders: list[dict]) -> dict:
    """sensor: {"sensor_id", "feed_status": live|stale|offline, "last_live_at"} or None (no sensor)."""
    now = _ts(as_of)
    feed = (sensor or {}).get("feed_status", "none")
    last_live = _ts((sensor or {}).get("last_live_at"))
    # evidence horizon: live -> as_of; stale/offline -> frozen at last_live_at
    horizon = now if feed == "live" or last_live is None else min(now, last_live)
    age_min = int((now - last_live).total_seconds() // 60) if last_live and feed != "live" else 0
    evidence, mass = [], {"LEAK|DEMAND": 0.0, "LEAK": 0.0, "NORMAL": 0.0}
    recent = []
    for e in pressure_events:
        if e["dma_id"] != dma_id:
            continue
        start, end = _ts(e["ts_start"]), _ts(e.get("ts_end") or None)
        if start > horizon:
            continue                                   # not trusted: after the feed stopped being live
        active = end is None or end >= horizon - timedelta(hours=24)
        if active:
            recent.append(e)
    if recent:
        top = max(recent, key=lambda e: SEVERITY_MASS.get(e["severity"], 0))
        mass["LEAK|DEMAND"] = SEVERITY_MASS.get(top["severity"], 0)
        for e in recent:
            ongoing = not e.get("ts_end")
            evidence.append({
                "source_type": "pressure", "kind": "measured", "hypothesis": "LEAK|DEMAND", "status": "supports",
                "source_record_ids": [e["event_id"]], "observed_at": e["ts_start"], "ingested_at": e.get("ingested_at"),
                "value": float(e["pressure_kpa"]),
                "unit": "kPa", "explanation": f"{e['severity']} pressure event {e['event_id']} at {e['pressure_kpa']} kPa, "
                                             f"{'ongoing' if ongoing else 'ended ' + e['ts_end']} (sensor {e.get('sensor_id')})"})
    elif feed == "live":
        quiet = not any(e["dma_id"] == dma_id and _ts(e["ts_start"]) >= now - timedelta(hours=72) for e in pressure_events)
        if quiet:
            mass["NORMAL"] = 0.3
            evidence.append({"source_type": "sensor", "kind": "derived", "hypothesis": "NORMAL", "status": "supports",
                             "explanation": "Live pressure feed, no pressure event in 72 h"})
    if feed in ("stale", "offline"):
        evidence.append({"source_type": "sensor", "kind": "measured", "hypothesis": "THETA", "status": "unknown",
                         "observed_at": (sensor or {}).get("last_live_at"),
                         "explanation": f"Pressure feed {feed} since {(sensor or {}).get('last_live_at')} "
                                        f"({age_min} min): pressure evidence frozen at that time"})
    open_wos = [w for w in work_orders if w["dma_id"] == dma_id and w["status"] not in ("closed",)]
    evidence_wos = []
    for w in open_wos:
        age_d = (now - _ts(w["opened_at"])).total_seconds() / 86400
        if w["type"] == "suspected_leak" and age_d > 7:
            mass["LEAK"] = max(mass["LEAK"], 0.15)
            st = "supports"
            evidence_wos.append(w["wo_id"])            # the ranker then uses only its SLA for urgency (no double count)
        else:
            st = "unknown"
        evidence.append({"source_type": "work_order", "kind": "measured", "hypothesis": "LEAK", "status": st,
                         "source_record_ids": [w["wo_id"]], "observed_at": w["opened_at"], "ingested_at": w.get("ingested_at"),
                         "explanation": f"{w['wo_id']} {w['type']} {w['status']}, open {age_d:.0f} d"
                                        + (" (unresolved suspected leak > 7 days)" if st == "supports" else "")})
    status = {"live": "available", "stale": "degraded", "offline": "degraded"}.get(feed, "insufficient_data")
    committed = {k: v for k, v in mass.items() if v > 0}
    final = normalise(committed)                       # cap committed mass at 0.95, remainder on THETA
    validate_mass(final)
    return {
        "role": "hydraulic_ops", "role_version": "1.0", "dma_id": dma_id, "status": status, "observed_at": as_of,
        "inputs_quality": {"freshness": feed if feed != "none" else "unknown",
                           "last_live_at": (sensor or {}).get("last_live_at"), "age_min": age_min},
        "patterns": ([{"name": "hydraulic_stress", "status": "active", "strength": mass.get("LEAK|DEMAND", 0)}] if recent else [])
                    + ([{"name": "pressure_feed_" + feed, "status": "active", "strength": 1.0}] if feed in ("stale", "offline") else []),
        "mass": final, "open_work_orders": [w["wo_id"] for w in open_wos], "evidence_work_orders": evidence_wos,
        "evidence": evidence,
        "limitations": ([] if feed == "live" else ["pressure evidence not current"] if feed != "none"
                        else ["no pressure sensor: absence of events is not evidence of normal pressure"]),
    }
