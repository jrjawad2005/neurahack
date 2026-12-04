"""Rule-level tests for the published methods (one test per rule in the spec). Pure functions, no server."""
import math
import os
import sys
from datetime import datetime, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from intel import citizen, fusion, hydraulic, pipeline, ranker, temporal, snapshot_files as S  # noqa: E402

T0 = datetime(2025, 11, 1)


def ts(d, h=0):
    return (T0 + timedelta(days=d, hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")


def series(last=None, days=35):
    """Flat synthetic DMA: night flow 10 kL/h, inflow 500, consumption 400 (balance 100). Scales hit their floors:
    night flow 0.2 kL/h (2%), consumption 4 kL/day (1%), balance 4 kL/day (1% of consumption)."""
    rows = [{"dma_id": "T", "observed_at": ts(d), "night_flow_kl_h": 10.0 + (0.05 if d % 2 else -0.05),
             "inflow_kl": 500.0, "metered_consumption_kl": 400.0, "flags": ["ok"], "record_source": "original", "id": d}
            for d in range(days)]
    if last:
        rows.append({"dma_id": "T", "observed_at": ts(days), "night_flow_kl_h": 10.0, "inflow_kl": 500.0,
                     "metered_consumption_kl": 400.0, "flags": ["ok"], "record_source": "original", "id": days, **last})
    return rows


def r1(**last):
    rows = series(last)
    return temporal.analyse(rows, rows[-1]["observed_at"], "T")


def total(m):
    return sum(m.values())


# ---------------------------------------------------------------- Role 1
def test_strength_helper_and_z_cap():
    assert temporal.s(2) == 0 and temporal.s(4) == 0.5 and temporal.s(6) == 1 and temporal.s(99) == 1
    assert temporal.z(1e9, 0, 1) == 10 and temporal.z(-1e9, 0, 1) == -10


def test_role1_both_estimators_rise_is_suspected_loss():
    out = r1(night_flow_kl_h=11.0, inflow_kl=516.0)          # z_nf = 5, z_bal = 4
    p = {x["name"]: x["strength"] for x in out["patterns"]}
    assert p["suspected_physical_loss"] == pytest.approx(min(temporal.s(5), temporal.s(4)))
    assert out["raw_mass"]["LEAK"] == pytest.approx(0.8 * 0.5)
    assert out["raw_mass"]["NORMAL"] == pytest.approx(0.7 * (1 - 0.5))
    assert total(out["mass"]) == pytest.approx(1.0) and out["mass"]["THETA"] == pytest.approx(0.25)
    ev = out["evidence"][0]
    assert ev["source_record_ids"] and ev["observed_at"] and "unit" in ev and ev["kind"] in ("measured", "derived")


def test_role1_single_estimator_rules():
    nf = r1(night_flow_kl_h=11.0)                              # night flow alone (z=5)
    assert {x["name"]: x["strength"] for x in nf["patterns"]}["possible_physical_loss"] == pytest.approx(0.6 * temporal.s(5))
    bal = r1(inflow_kl=516.0)                                  # balance alone (z=4)
    assert {x["name"]: x["strength"] for x in bal["patterns"]}["possible_loss_anomaly"] == pytest.approx(0.4 * temporal.s(4))


def test_role1_estimator_conflict_goes_to_unknown():
    out = r1(night_flow_kl_h=11.0, metered_consumption_kl=420.0)   # night flow up, balance strongly down
    assert "estimators_conflict" in [p["name"] for p in out["patterns"]]
    assert out["mass"] == {"THETA": 1.0}


def test_role1_billing_artifact_and_demand_rules():
    bill = r1(metered_consumption_kl=420.0, flags=["billing_batch"])
    assert {x["name"]: x["strength"] for x in bill["patterns"]}["billing_artifact"] == 1.0
    assert bill["raw_mass"]["ARTIFACT"] == pytest.approx(0.8) and bill["raw_mass"]["NORMAL"] == 0   # not a clean row
    dem = r1(metered_consumption_kl=420.0, inflow_kl=520.0)    # consumption z=5, balance flat, night flow flat
    assert dem["raw_mass"]["DEMAND"] == pytest.approx(0.6 * temporal.s(5))
    falling = r1(metered_consumption_kl=420.0, inflow_kl=520.0, night_flow_kl_h=9.5)   # night flow falling
    assert falling["raw_mass"]["DEMAND"] == 0


def test_role1_cusum_drift_and_restart():
    rows = series()
    for k in range(6):                                          # sustained +4z drift for six nights
        rows.append({**rows[-1], "observed_at": ts(35 + k), "night_flow_kl_h": 10.8, "id": 100 + k})
    mid = temporal.analyse(rows[:-3], rows[-4]["observed_at"], "T")
    assert any(p["name"] == "persistent_drift" for p in mid["patterns"]) or mid["cusum"] > 0
    after = rows + [{**rows[0], "observed_at": ts(41 + k), "id": 200 + k} for k in range(8)]   # repaired: back to normal
    end = temporal.analyse(after, after[-1]["observed_at"], "T")
    assert not any(p["name"] == "persistent_drift" for p in end["patterns"])


def test_role1_burst_detector():
    out = r1(night_flow_kl_h=11.5, inflow_kl=536.0)
    assert any(p["name"] == "sudden_burst" for p in out["patterns"]) and out["burst_z"] > temporal.BURST_Z


def test_role1_loss_proxy_is_labelled_proxy():
    lp = r1(night_flow_kl_h=11.0, inflow_kl=516.0)["loss_proxy_kl_day"]
    assert lp["night_flow_estimate"] == pytest.approx(24.0, abs=0.01) and lp["balance_estimate"] == pytest.approx(16.0, abs=0.01)
    assert "proxy" in lp["label"] and "continues all day" in lp["assumptions"]


def test_role1_baseline_excludes_flagged_rows_and_future():
    rows = series()
    rows[-1]["flags"] = ["stale"]
    out = temporal.analyse(rows + [{**rows[0], "observed_at": ts(99), "night_flow_kl_h": 99}], ts(34), "T")
    assert out["observed_at"] == ts(34) and out["status"] == "degraded"          # future row ignored, stale -> degraded
    assert "NORMAL" not in out["raw_mass"] or out["raw_mass"]["NORMAL"] == 0      # NORMAL only for a clean latest row


# ---------------------------------------------------------------- Role 2
def h(events=(), sensor=None, wos=(), as_of="2025-12-01T18:00:00Z"):
    return hydraulic.analyse("T", as_of, list(events), sensor, list(wos))


LIVE = {"sensor_id": "S", "feed_status": "live", "last_live_at": None}


def ev(sev, start="2025-12-01T15:00:00Z", end=None):
    return {"event_id": "E" + sev, "dma_id": "T", "ts_start": start, "ts_end": end, "severity": sev, "pressure_kpa": 150,
            "sensor_id": "S"}


def test_role2_severity_masses_and_cap():
    for sev, m in (("high", 0.5), ("medium", 0.35), ("low", 0.2)):
        assert h([ev(sev)], LIVE)["mass"]["LEAK|DEMAND"] == pytest.approx(m)
    ended = h([ev("high", "2025-11-30T10:00:00Z", "2025-11-30T20:00:00Z")], LIVE)        # ended within 24 h
    assert ended["mass"]["LEAK|DEMAND"] == pytest.approx(0.5)
    old = h([ev("high", "2025-11-28T10:00:00Z", "2025-11-28T12:00:00Z")], LIVE)          # ended > 24 h ago
    assert "LEAK|DEMAND" not in old["mass"]


def test_role2_work_order_and_quiet_live_feed():
    wo = {"wo_id": "W1", "dma_id": "T", "opened_at": "2025-11-20T00:00:00Z", "type": "suspected_leak", "status": "open"}
    out = h([], LIVE, [wo])
    assert out["mass"]["LEAK"] == pytest.approx(0.15) and out["evidence_work_orders"] == ["W1"]
    assert h([], LIVE)["mass"]["NORMAL"] == pytest.approx(0.3)                            # live + quiet 72 h
    for feed in ("stale", "offline"):
        assert "NORMAL" not in h([], {"sensor_id": "S", "feed_status": feed, "last_live_at": "2025-12-01T10:00:00Z"})["mass"]
    assert h([], None)["mass"] == {"THETA": 1.0}                                         # no sensor: no NORMAL


def test_role2_stale_feed_freezes_evidence_at_last_live():
    late = ev("high", "2025-12-01T16:00:00Z")
    out = h([late], {"sensor_id": "S", "feed_status": "stale", "last_live_at": "2025-12-01T14:32:00Z"})
    assert "LEAK|DEMAND" not in out["mass"] and out["inputs_quality"]["last_live_at"] == "2025-12-01T14:32:00Z"


# ---------------------------------------------------------------- Role 3
def test_role3_count_test_dispersion_choice_and_c():
    assert citizen.count_p_value(3, {"windows": 10, "mean": 0.1, "var": 0.1})[1] == "empirical_threshold"
    assert citizen.count_p_value(3, {"windows": 40, "mean": 0.2, "var": 0.25})[1] == "poisson"         # var/mean 1.25
    assert citizen.count_p_value(3, {"windows": 40, "mean": 0.2, "var": 0.6})[1] == "negative_binomial"  # var/mean 3
    p, _ = citizen.count_p_value(2, {"windows": 40, "mean": 0.2, "var": 0.2})
    assert p == pytest.approx(1 - math.exp(-0.2) * (1 + 0.2))


def _clusters(texts, dma="DMA-DHN-003", minutes=None, dup=None):
    reps = []
    for k, t in enumerate(texts):
        norm = citizen.normalise(t)
        c = citizen.concepts(norm)
        reps.append({"report_id": f"R{k}", "ts": ts(30, 0)[:11] + f"{17 + (minutes or [0] * 99)[k] // 60:02d}:{(minutes or [0] * 99)[k] % 60:02d}:00Z",
                     "text": t, "norm": norm, "concepts": sorted(c), "complaint_type": citizen.complaint_type(c)[0],
                     "channel": "app", "duplicate_of": (dup or {}).get(k),
                     "location": {"dma_id": dma, "ambiguous": False, "confidence": 1.0, "needs_review": False, "candidates": []}})
    return citizen.cluster(reps)


def test_role3_union_find_links_and_window():
    cl = _clusters(["pani nai", "no water here", "low pressure"], minutes=[0, 5, 10])
    sig = {tuple(c["report_ids"]) for c in cl}
    assert ("R0", "R1") in sig and ("R2",) in sig                       # equal concept signature merges, LOW does not
    far = _clusters(["pani nai", "pani nai"], minutes=[0, 150])          # 150 min apart: never linked
    assert len(far) == 2
    chain = _clusters(["aaaa", "bbbb", "cccc"], minutes=[0, 30, 60], dup={1: "R0", 2: "R1"})
    assert len(chain) == 1 and len(chain[0]["explicit_links"]) == 2      # union-find merges the chain consistently


def test_role3_mass_rules():
    rate = {"windows": 40, "mean": 0.05, "var": 0.05}
    vis = [{"cluster_id": "C1", "dma_id": "T", "start": "2025-12-01T17:00:00Z", "end": "2025-12-01T17:00:00Z",
            "complaint_type": "visible_leak", "report_ids": ["R"], "raw": 1, "linked_duplicates": 0, "algorithmic_duplicates": 0,
            "independent_reports": 1, "explicit_links": [], "algorithmic_links": [], "signature_links": [], "channels": [],
            "location_confidence": 1.0, "ambiguous": False, "needs_review": False, "candidate_dmas": [], "ingested_at": None,
            "candidate_links": []}]
    clusters = vis + [{**vis[0], "cluster_id": "C2", "complaint_type": "no_water"}, {**vis[0], "cluster_id": "C3", "complaint_type": "no_water"}]
    out = citizen.analyse("T", clusters, "2025-12-01T18:00:00Z", rate)
    p = out["count_test"]["p_value"]
    c = min(1, max(0, (-math.log10(p) - 1) / 3))
    assert out["mass"]["LEAK|DEMAND"] == pytest.approx(0.6 * c) and out["mass"]["LEAK"] == pytest.approx(0.2 * c)
    none = citizen.analyse("T", [], "2025-12-01T18:00:00Z", rate)
    assert none["mass"] == {"THETA": 1.0}                                 # no reports: unknown, never NORMAL


def test_role3_location_rules():
    snap = S.base_snapshot()
    dmas = {d["dma_id"]: {"centroid_lat": float(d["centroid_lat"]), "centroid_lon": float(d["centroid_lon"])} for d in snap["dmas"]}
    res = citizen.Resolver(dmas, snap["gazetteer"], snap["polygons"])
    loc = lambda text, **kw: res.resolve({"text": text, **kw}, citizen.normalise(text))
    m = loc("Mirpur e pani nai")
    assert m["ambiguous"] and m["needs_review"] and set(m["candidates"]) == {"DMA-MDP-007", "DMA-MDP-019"}
    d = dmas["DMA-UTT-011"]
    near = loc("x", lat=d["centroid_lat"] + 0.001, lon=d["centroid_lon"])     # ~110 m from its centroid
    assert near["dma_id"] == "DMA-UTT-011" and near["method"] == "centroid"
    far = loc("x", lat=d["centroid_lat"] + 0.009, lon=d["centroid_lon"])      # ~1 km: beyond 600 m
    assert far["dma_id"] is None and far["ambiguous"]


# ---------------------------------------------------------------- reliability, fusion, policy
def test_reliability_table():
    rel = pipeline.reliability
    assert rel("temporal_nrw", {"status": "available", "inputs_quality": {"baseline_generated_share": 0.2}}) == pytest.approx(0.9)
    assert rel("temporal_nrw", {"status": "degraded", "inputs_quality": {"baseline_generated_share": 0.8}}) == pytest.approx(0.45)
    assert rel("hydraulic_ops", {"inputs_quality": {"freshness": "live"}}) == 1.0
    assert rel("hydraulic_ops", {"inputs_quality": {"freshness": "stale", "age_min": 180}}) == pytest.approx(0.6 * math.exp(-0.5))
    assert rel("hydraulic_ops", {"inputs_quality": {"freshness": "offline"}}) == pytest.approx(0.1)
    assert rel("hydraulic_ops", {"inputs_quality": {"freshness": "unknown"}, "mass": {"LEAK": 0.15}}) == 0.0
    assert rel("citizen_nlp", {"inputs_quality": {"location_confidence": 0.8}}) == pytest.approx(0.8)
    assert rel("citizen_nlp", {"status": "unavailable"}) == 0.0


def test_discount_once_and_yager_conflict_to_theta():
    d = fusion.discount({"LEAK": 0.6, "THETA": 0.4}, 0.5)
    assert d == pytest.approx({"LEAK": 0.3, "THETA": 0.7})
    m, k = fusion.combine_yager([{"LEAK": 0.8, "THETA": 0.2}, {"NORMAL": 0.5, "THETA": 0.5}])
    assert k == pytest.approx(0.4) and m["THETA"] == pytest.approx(0.1 + 0.4)
    fusion.validate_mass(m)
    with pytest.raises(ValueError):
        fusion.validate_mass({"LEAK": 0.5})


def test_unknown_is_not_normal_and_total_ignorance_is_not_leak():
    f = fusion.fuse({"a": {"THETA": 1.0}, "b": {"THETA": 1.0}}, {"a": 1.0, "b": 1.0})
    assert f["NORMAL"]["bel"] == 0 and f["LEAK"]["bel"] == 0 and f["ignorance_leak"] == pytest.approx(1.0)
    x, _ = ranker.criteria(f, None, [], 0, [], {})
    assert x["likelihood"] == pytest.approx(100 * (0.25 + 0.5 * 0.25))       # BetP spreads ignorance; never 100
    band, _ = ranker.strength(f, "live", [])
    assert band == "Low"


def test_evidence_band_rules():
    def fused(bel, pl, betp):
        return {"LEAK": {"bel": bel, "pl": pl, "betp": betp}, "ARTIFACT": {"bel": 0, "pl": 0, "betp": 0},
                "ignorance_leak": pl - bel, "conflict": 0.0}
    assert ranker.strength(fused(0.7, 0.9, 0.8), "live", [])[0] == "High"
    assert ranker.strength(fused(0.7, 0.9, 0.8), "stale", [])[0] == "Medium"         # stale caps at Medium
    assert ranker.strength(fused(0.7, 0.9, 0.8), "offline", [])[0] == "Low"          # offline caps at Low
    assert ranker.strength(fused(0.5, 0.95, 0.6), "live", [])[0] == "Medium"         # ignorance 0.45 > 0.25
    assert ranker.strength(fused(0.1, 0.5, 0.3), "live", [])[0] == "Low"


# ---------------------------------------------------------------- ranking
def test_anchors_weights_and_ranges():
    assert sum(ranker.WEIGHTS.values()) == pytest.approx(1.0) and ranker.CONSISTENCY_RATIO < 0.1
    assert {k: round(v, 3) for k, v in ranker.WEIGHTS.items()} == {"likelihood": 0.348, "magnitude": 0.255, "consequence": 0.255, "urgency": 0.142}
    f = fusion.fuse({"a": {"LEAK": 0.9, "THETA": 0.1}}, {"a": 1.0})
    sites = [{"site_type": t} for t in ("hospital", "clinic", "school")]           # 90 points, capped at 70
    x, _ = ranker.criteria(f, [100, 300], sites, 120000, [], {})
    assert x["magnitude"] == 100 and x["consequence"] == 100 and 0 <= x["likelihood"] <= 100
    x, _ = ranker.criteria(f, [0, 75], [{"site_type": "school"}], 30000, [], {})
    assert x["magnitude"] == pytest.approx(25.0) and x["consequence"] == pytest.approx(20 + 15)
    wo = [{"wo_id": "W", "age_days": 4}]
    assert ranker.criteria(f, None, [], 0, wo, {"W": -1})[0]["urgency"] == 100                      # overdue
    assert ranker.criteria(f, None, [], 0, wo, {"W": 60})[0]["urgency"] == pytest.approx(50)        # 1 - 60/120
    assert ranker.criteria(f, None, [], 0, [{"wo_id": "W", "age_days": 30}], {})[0]["urgency"] == 100  # age cap
    pr, contrib = ranker.score({"likelihood": 100, "magnitude": 100, "consequence": 100, "urgency": 100})
    assert pr == pytest.approx(100.0, abs=0.1)


def test_work_order_age_not_double_counted():
    f = fusion.fuse({"a": {"THETA": 1.0}}, {"a": 1.0})
    wo = [{"wo_id": "W", "age_days": 13}]
    plain = ranker.criteria(f, None, [], 0, wo, {"W": 100})[0]["urgency"]
    as_evidence = ranker.criteria(f, None, [], 0, wo, {"W": 100}, evidence_wos={"W"})[0]["urgency"]
    assert plain == pytest.approx(65) and as_evidence == pytest.approx(100 * (1 - 100 / 120), abs=0.1)


def test_fixed_anchor_scores_do_not_depend_on_candidate_set():
    snap = S.base_snapshot()
    snap["report_rates"], snap["wo_hours_left"] = S.report_rates(snap), S.hours_left(snap)
    before = {i["dma_id"]: i["priority"] for i in pipeline.run(snap)["items"]}
    extra = dict(snap)
    extra["dmas"] = snap["dmas"] + [{**snap["dmas"][0], "dma_id": "DMA-NEW-999", "name": "new"}]
    extra["metrics"] = snap["metrics"] + [{**m, "dma_id": "DMA-NEW-999", "observed_at": m["observed_at"]}
                                          for m in snap["metrics"] if m["dma_id"] == snap["dmas"][0]["dma_id"]]
    after = {i["dma_id"]: i["priority"] for i in pipeline.run(extra)["items"]}
    assert "DMA-NEW-999" in after and all(after[k] == v for k, v in before.items())


def test_weight_sensitivity_plus_minus_20_percent():
    snap = S.base_snapshot()
    snap["report_rates"], snap["wo_hours_left"] = S.report_rates(snap), S.hours_left(snap)
    items = pipeline.run(snap)["items"]
    base_top = [i["dma_id"] for i in items[:3]]
    checks = 0
    for k in ranker.CRITERIA:
        for f in (0.8, 1.2):
            w = dict(ranker.WEIGHTS)
            w[k] *= f
            tot = sum(w.values())
            w = {a: b / tot for a, b in w.items()}
            assert sum(w.values()) == pytest.approx(1.0)
            top = [d for _, d in sorted(((-ranker.score(i["criteria"], w)[0], i["dma_id"]) for i in items))][:3]
            checks += 1
            assert set(top) == set(base_top)
    assert checks == 8
