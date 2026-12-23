"""Build an intelligence snapshot straight from files (used by validation/tests; `api` builds it from SQLite).

Scenario overlays here mirror the api's replay semantics so tests exercise the same behaviour.
"""
from __future__ import annotations

import csv
import json
import os
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACK = os.path.join(ROOT, "data", "Data_Pack")
BASELINE_AS_OF = "2025-12-01T16:14:00Z"          # latest timestamp in the baseline sample files (RPT-1003)


def _csv(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _metric(r, source=None):
    return {"dma_id": r["dma_id"], "observed_at": r["ts"], "metered_consumption_kl": float(r["metered_consumption_kl"]),
            "night_flow_kl_h": float(r["night_flow_kl_h"]), "inflow_kl": float(r["inflow_kl"]),
            "flags": (r.get("data_quality_flags") or "ok").split("|"),
            "record_source": source or r.get("record_source") or "original"}


def _null(v):
    return None if v in ("", "null", None) else v


def base_snapshot() -> dict:
    s = os.path.join(PACK, "samples")
    dmas = _csv(os.path.join(s, "dma_master.csv"))
    metrics = [_metric(r, "generated") for r in _csv(os.path.join(ROOT, "data", "generated", "dma_metrics_history.csv"))]
    metrics += [_metric(r, "original") for r in _csv(os.path.join(s, "dma_metrics.csv"))]
    pe = _csv(os.path.join(ROOT, "data", "generated", "pressure_events_history.csv")) + _csv(os.path.join(s, "pressure_events.csv"))
    for e in pe:
        e["ts_end"] = _null(e.get("ts_end"))
    sensors = {}
    for e in sorted(pe, key=lambda e: e["ts_start"]):
        sensors[e["dma_id"]] = {"sensor_id": e["sensor_id"], "feed_status": "live", "last_live_at": None}
    wos = []
    for w in _csv(os.path.join(s, "work_orders.csv")):
        w = {k: _null(v) for k, v in w.items()}
        w["sla_due_at"] = (datetime.strptime(BASELINE_AS_OF, "%Y-%m-%dT%H:%M:%SZ")
                           + timedelta(hours=float(w["sla_hours_remaining"]))).strftime("%Y-%m-%dT%H:%M:%SZ")
        wos.append(w)
    geo = json.load(open(os.path.join(s, "dma_boundaries.geojson"), encoding="utf-8"))
    return {
        "as_of": BASELINE_AS_OF, "dmas": dmas, "metrics": metrics, "pressure_events": pe, "sensors": sensors,
        "work_orders": wos, "reports": [{k: _null(v) for k, v in r.items()} for r in _csv(os.path.join(s, "citizen_reports.csv"))],
        "critical_sites": _csv(os.path.join(s, "critical_sites.csv")), "crews": _csv(os.path.join(s, "crews.csv")),
        "gazetteer": _csv(os.path.join(s, "landmark_gazetteer.csv")),
        "polygons": {f["properties"]["dma_id"]: f["geometry"]["coordinates"][0] for f in geo["features"]},
        "disabled_roles": [],
    }


def hours_left(snap: dict) -> dict:
    now = datetime.strptime(snap["as_of"], "%Y-%m-%dT%H:%M:%SZ")
    return {w["wo_id"]: (datetime.strptime(w["sla_due_at"], "%Y-%m-%dT%H:%M:%SZ") - now).total_seconds() / 3600
            for w in snap["work_orders"]}


def apply_scenario(snap: dict, sid: str) -> dict:
    sc = os.path.join(PACK, "scenarios")
    if sid == "A":
        snap["metrics"] += [_metric(r, "scenario") for r in _csv(os.path.join(sc, "scenario_a_billing_spike", "dma_metrics_overlay.csv"))]
        snap["as_of"] = max(snap["as_of"], "2025-12-02T00:00:00Z")
    if sid == "B":
        snap["reports"] += [{k: _null(v) for k, v in r.items()} for r in _csv(os.path.join(sc, "scenario_b_report_flood", "citizen_reports_burst.csv"))]
        # intraday overlay: a point-in-time check of the same day; stored as an observation at 18:00
        snap["metrics"] += [_metric(r, "scenario") for r in _csv(os.path.join(sc, "scenario_b_report_flood", "dma_metrics_overlay.csv"))]
        snap["as_of"] = max(snap["as_of"], "2025-12-01T18:00:00Z")
    if sid == "C":
        doc = json.load(open(os.path.join(sc, "scenario_c_stale_pressure", "pressure_feed_status.json"), encoding="utf-8"))
        for s_ in doc["sensors"]:
            snap["sensors"][s_["dma_id"]] = {"sensor_id": s_["sensor_id"], "feed_status": s_["feed_status"],
                                             "last_live_at": s_["last_live_at"]}
        for o in doc["dma_metric_overlay"]:          # flags only: tag the last known reading, keep its timestamp
            rows = [m for m in snap["metrics"] if m["dma_id"] == o["dma_id"] and m["observed_at"] <= o["ts"]]
            last = max(rows, key=lambda m: m["observed_at"])
            snap.setdefault("quality_events", []).append({"dma_id": o["dma_id"], "flags": o["data_quality_flags"],
                                                          "effective_at": o["ts"], "applies_to": last["observed_at"]})
            last["flags"] = sorted(set(last["flags"]) - {"ok"} | set(o["data_quality_flags"]))
        snap["as_of"] = max(snap["as_of"], "2025-12-01T18:00:00Z")
    if sid == "D":
        snap["metrics"] += [_metric(r, "scenario") for r in _csv(os.path.join(sc, "scenario_d_combined_stress", "dma_metrics_overlay.csv"))]
        snap["as_of"] = max(snap["as_of"], "2025-12-03T00:00:00Z")
    if sid == "E":
        upd = json.load(open(os.path.join(sc, "scenario_e_case_closure", "work_order_update.json"), encoding="utf-8"))
        for w in snap["work_orders"]:
            if w["wo_id"] == upd["wo_id"]:
                w.update({k: v for k, v in upd.items() if k != "wo_id"})   # owner (assignee_role) preserved
        snap["metrics"] += [_metric(r, "scenario") for r in _csv(os.path.join(sc, "scenario_e_case_closure", "dma_metrics_normalize.csv"))]
        snap["as_of"] = max(snap["as_of"], "2025-12-02T00:00:00Z")
    return snap


def report_rates(snap: dict) -> dict:
    from . import citizen
    dmas = {d["dma_id"]: {"centroid_lat": float(d["centroid_lat"]), "centroid_lon": float(d["centroid_lon"])} for d in snap["dmas"]}
    res = citizen.Resolver(dmas, snap["gazetteer"], snap["polygons"])
    hist = _csv(os.path.join(ROOT, "data", "generated", "citizen_reports_history.csv"))
    return citizen.history_rates(hist, res, "2025-10-15T00:00:00Z", "2025-11-28T00:00:00Z")
