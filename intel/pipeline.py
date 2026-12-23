"""End-to-end intelligence run: snapshot -> 3 roles -> reliability -> fusion -> policy -> priority -> crews.

The snapshot is plain JSON-able data (what `api` sends to `intel`):
  as_of, dmas[{dma_id,name,population_est,centroid_lat,centroid_lon}], metrics[{dma_id,observed_at,...,flags,
  record_source}], pressure_events[], sensors{dma_id: {sensor_id,feed_status,last_live_at}}, work_orders[],
  reports[] (already ingested raw reports), report_rates{dma_id: {windows,mean,var}}, critical_sites[], crews[],
  gazetteer[], polygons{dma_id: [[lon,lat],...]}, wo_hours_left{wo_id: h}, disabled_roles[]
"""
from __future__ import annotations

import math
import time
from datetime import datetime

from . import citizen, fusion, hydraulic, ranker, temporal

MODEL_VERSION = "intel-1.1"
ROLES = ("temporal_nrw", "hydraulic_ops", "citizen_nlp")


def _ts(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")


def reliability(role: str, out: dict) -> float:
    """Single authoritative reliability (alpha) per role; roles never discount themselves."""
    q = out.get("inputs_quality", {})
    if out.get("status") in ("unavailable",):
        return 0.0
    if role == "temporal_nrw":
        a = 0.9 if out.get("status") == "available" else 0.5
        return a * (0.9 if q.get("baseline_generated_share", 0) > 0.5 else 1.0)
    if role == "hydraulic_ops":
        f = q.get("freshness")
        if f == "live":
            return 1.0
        if f == "stale":
            return 0.6 * math.exp(-(q.get("age_min", 0) / 60) / 6)
        if f == "offline":
            return 0.1
        return 0.0                                                  # no sensor: role reliability 0
    if role == "citizen_nlp":
        return float(q.get("location_confidence", 0.0))
    return 0.0


def policy(r1: dict, r2: dict, r3: dict, fused: dict, amb_reports: bool) -> dict:
    """Published policy table (policy-1.0). Returns verdict, action, review flags and the rule that fired."""
    p1 = {p["name"] for p in r1.get("patterns", [])}
    p3 = {p["name"] for p in r3.get("patterns", [])}
    feed = r2.get("inputs_quality", {}).get("freshness")
    loss = bool(p1 & {"suspected_physical_loss", "persistent_drift"})
    possible = bool(p1 & {"possible_physical_loss", "possible_loss_anomaly", "gradual_trend"})
    review, caps = False, []
    if "estimators_conflict" in p1 or r1.get("status") == "insufficient_data" and not p3:
        v, a, rule = "unknown_not_normal", ("review", "Human review: evidence insufficient or contradictory"), "P6"
        review = True
    elif "billing_artifact" in p1 and not loss:
        v, a, rule = "data_artifact", ("meter_review", "Meter / billing data review (no leak crew)"), "P4"
    elif loss and "demand_surge" in p1:
        v, a, rule = "multi_cause", ("acoustic_verification", "Acoustic verification; demand surge also active"), "P5"
    elif loss and feed in ("stale", "offline"):
        v, a, rule = "suspected_loss_degraded_evidence", ("acoustic_verification",
                     "Verify pressure feed, then acoustic verification before excavation"), "P3"
        review = True
    elif loss:
        corroborated = bool(r2.get("mass", {}).get("LEAK|DEMAND") or r2.get("mass", {}).get("LEAK") or "report_spike" in p3)
        v = "corroborated_suspected_loss" if corroborated else "suspected_loss"
        a, rule = ("acoustic_verification", "Acoustic verification before excavation"), "P1"
    elif "report_spike" in p3 and not (loss or possible):
        v, a, rule = "report_driven_suspicion", ("verify_first",
                     "Verify first: pressure check at the reported location, contact reporters"), "P2"
        review = True
    elif possible:
        v, a, rule = "possible_loss_partial_evidence", ("verify_first", "Investigate: check meter data quality and night flow"), "P7"
    else:
        v, a, rule = "no_current_anomaly", ("monitor", "Monitor"), "P0"
    if fused["ignorance_leak"] > 0.4:
        review = True; caps.append(f"ignorance {fused['ignorance_leak']:.2f} > 0.4")
    if fused["conflict"] > 0.3:
        review = True; caps.append(f"role conflict K={fused['conflict']:.2f} > 0.3")
    if amb_reports:
        review = True; caps.append("a report's DMA mapping is ambiguous (review)")
    return {"verdict": v, "action": {"code": a[0], "text": a[1]}, "rule": rule, "review_required": review, "caps": caps}


def run(snap: dict) -> dict:
    t0 = time.perf_counter()
    as_of = snap["as_of"]
    disabled = set(snap.get("disabled_roles", []))
    dmas = {d["dma_id"]: d for d in snap["dmas"]}
    resolver = citizen.Resolver({k: {"centroid_lat": float(v["centroid_lat"]), "centroid_lon": float(v["centroid_lon"])}
                                 for k, v in dmas.items()}, snap["gazetteer"], snap.get("polygons"))
    reports = [r for r in snap.get("reports", []) if r["ts"] <= as_of]
    clusters = citizen.cluster(citizen.enrich(reports, resolver))
    metrics_by = {}
    for m in snap["metrics"]:
        metrics_by.setdefault(m["dma_id"], []).append(m)
    items = []
    for dma_id, d in dmas.items():
        rows = sorted(metrics_by.get(dma_id, []), key=lambda r: r["observed_at"])
        r1 = temporal.analyse(rows, as_of, dma_id) if "temporal_nrw" not in disabled else {"status": "unavailable"}
        r2 = hydraulic.analyse(dma_id, as_of, snap.get("pressure_events", []), snap.get("sensors", {}).get(dma_id),
                               snap.get("work_orders", [])) if "hydraulic_ops" not in disabled else {"status": "unavailable"}
        r3 = citizen.analyse(dma_id, clusters, as_of, snap.get("report_rates", {}).get(
            dma_id, {"windows": 0, "mean": 0.05, "var": 0.05})) if "citizen_nlp" not in disabled else {"status": "unavailable"}
        outs = {"temporal_nrw": r1, "hydraulic_ops": r2, "citizen_nlp": r3}
        alphas = {k: reliability(k, v) for k, v in outs.items()}
        fused = fusion.fuse({k: v.get("mass", {"THETA": 1.0}) for k, v in outs.items()}, alphas)
        t_win = _ts(as_of)
        amb = any(c["needs_review"] and (c["dma_id"] == dma_id or dma_id in c["candidate_dmas"])
                  and 0 <= (t_win - _ts(c["start"])).total_seconds() <= citizen.WINDOW_H * 3600 for c in clusters)
        pol = policy(r1, r2, r3, fused, amb)
        sites = [s for s in snap.get("critical_sites", []) if s["dma_id"] == dma_id]
        open_wos = []
        for w in snap.get("work_orders", []):
            if w["dma_id"] == dma_id and w["status"] != "closed":
                open_wos.append({**w, "age_days": (_ts(as_of) - _ts(w["opened_at"])).total_seconds() / 86400})
        x, detail = ranker.criteria(fused, r1.get("loss_proxy_kl_day", {}).get("range"), sites,
                                    int(d.get("population_est") or 0), open_wos, snap.get("wo_hours_left", {}),
                                    evidence_wos=set(r2.get("evidence_work_orders", [])))
        pr, contrib = ranker.score(x)
        feed = r2.get("inputs_quality", {}).get("freshness", "unknown")
        cap_feed = feed
        if "stale" in r1.get("inputs_quality", {}).get("latest_flags", []) and feed not in ("offline",):
            cap_feed = "stale"                         # stale metric reading: freshness cap applies as well
        band, reasons = ranker.strength(fused, cap_feed, pol["caps"])
        gaps = [k for k, v in outs.items() if v.get("status") == "unavailable"]
        if gaps:
            pol["review_required"] = True
            if band != "Low":
                band = {"High": "Medium", "Medium": "Low"}[band]
                reasons.append("evidence band lowered one step: a role is unavailable")
            reasons.append("missing roles: " + ", ".join(gaps))
        items.append({
            "dma_id": dma_id, "dma_name": d.get("name"), "priority": pr, "criteria": x, "contributions": contrib,
            "criteria_detail": detail, "evidence_strength": band, "strength_reasons": reasons,
            "belief": {h: {k: round(v, 3) for k, v in fused[h].items()} for h in sorted(fusion.FRAME)},
            "ignorance_leak": round(fused["ignorance_leak"], 3), "conflict": round(fused["conflict"], 3),
            "fused_mass": {k: round(v, 4) for k, v in fused["mass"].items()}, "discounted_masses": fused["discounted"],
            "reliability": {k: round(v, 3) for k, v in alphas.items()},
            "patterns": [p["name"] for o in outs.values() for p in o.get("patterns", [])],
            "verdict": pol["verdict"], "action": pol["action"], "policy_rule": pol["rule"],
            "review_required": pol["review_required"], "gaps": gaps,
            "freshness": {"pressure": feed, "pressure_last_live_at": r2.get("inputs_quality", {}).get("last_live_at"),
                          "metrics_latest": r1.get("observed_at")},
            "loss_proxy_kl_day": r1.get("loss_proxy_kl_day"), "roles": outs, "critical_sites": sites,
            "open_work_orders": [w["wo_id"] for w in open_wos],
        })
    items.sort(key=lambda i: (-i["priority"], i["dma_id"]))
    for k, it in enumerate(items, 1):
        it["rank"] = k
    ranker.assign_crews(items, snap.get("crews", []), as_of)
    return {"as_of": as_of, "policy_version": ranker.POLICY_VERSION, "model_version": MODEL_VERSION,
            "weights": {k: round(v, 3) for k, v in ranker.WEIGHTS.items()},
            "consistency_ratio": round(ranker.CONSISTENCY_RATIO, 4),
            "roles_disabled": sorted(disabled), "items": items,
            "unassigned_reports": [c for c in clusters if not c["dma_id"]],
            "latency_ms": round(1000 * (time.perf_counter() - t0), 1)}
