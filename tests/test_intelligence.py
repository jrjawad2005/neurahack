"""Acceptance tests for the intelligence layer (run: pytest -q)."""
import itertools
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from intel import citizen, fusion, pipeline, ranker, snapshot_files as S  # noqa: E402

RATES = None


def run(scen=(), disabled=()):
    global RATES
    s = S.base_snapshot()
    for x in scen:
        S.apply_scenario(s, x)
    if RATES is None:
        RATES = S.report_rates(s)
    s["report_rates"], s["wo_hours_left"], s["disabled_roles"] = RATES, S.hours_left(s), list(disabled)
    out = pipeline.run(s)
    return out, {i["dma_id"]: i for i in out["items"]}


# ---------- fusion maths
def test_fusion_mass_conserved_and_order_independent():
    ms = [{"LEAK": 0.5, "THETA": 0.5}, {"LEAK|DEMAND": 0.4, "NORMAL": 0.2, "THETA": 0.4}, {"NORMAL": 0.3, "THETA": 0.7}]
    results = [fusion.combine_yager(list(p))[0] for p in itertools.permutations(ms)]
    for r in results:
        assert abs(sum(r.values()) - 1) < 1e-9
        assert all(abs(r.get(k, 0) - results[0].get(k, 0)) < 1e-12 for k in set(r) | set(results[0]))


def test_total_ignorance_is_not_leak_confidence():
    f = fusion.fuse({"a": {"THETA": 1.0}}, {"a": 1.0})
    assert f["LEAK"]["bel"] == 0 and f["ignorance_leak"] == pytest.approx(1.0)
    assert f["LEAK"]["betp"] == pytest.approx(0.25)          # pignistic spread, far from full confidence


def test_ahp_consistent():
    assert ranker.CONSISTENCY_RATIO < 0.1
    assert abs(sum(ranker.WEIGHTS.values()) - 1) < 1e-9


# ---------- citizen role
def test_citizen_rules():
    snap = S.base_snapshot()
    res = citizen.Resolver({d["dma_id"]: {"centroid_lat": float(d["centroid_lat"]), "centroid_lon": float(d["centroid_lon"])}
                            for d in snap["dmas"]}, snap["gazetteer"], snap["polygons"])
    loc = lambda text, **kw: res.resolve({"text": text, **kw}, citizen.normalise(text))
    assert loc("mirpur e pani nai")["ambiguous"]                          # bare Mirpur never guessed
    assert loc("Mirpur 10 e pani nai")["dma_id"] == "DMA-MDP-007"
    assert loc("x", dma_id_hint="DMA-XXX-999")["dma_id"] is None           # invalid hint not trusted
    assert loc("Danmondi 27 no water")["dma_id"] == "DMA-DHN-003"          # typo -> fuzzy alias
    assert citizen.complaint_type(citizen.concepts(citizen.normalise("পানির বিল অনেক বেশি")))[0] == "billing"


# ---------- scenarios end to end
def test_scenario_B_report_flood_is_verify_first_not_leak():
    out, it = run(["B"])
    d = it["DMA-DHN-003"]
    c = d["roles"]["citizen_nlp"]["summary"]
    assert c["raw_submissions"] == 10 and c["distinct_supply_incidents"] <= 2 and c["explicit_duplicate_links"] >= 4
    assert d["roles"]["temporal_nrw"]["status"] == "available"   # live metrics stay visible
    assert d["verdict"] not in ("corroborated_suspected_loss", "suspected_loss", "multi_cause")
    assert d["verdict"] == "report_driven_suspicion" and d["action"]["code"] == "verify_first"
    assert d["review_required"] and d["evidence_strength"] != "High"
    assert d["crew"]["status"] in ("proposed", "queued")                   # never dispatched


def test_scenario_C_stale_and_offline_never_high():
    out, it = run(["C"])
    assert it["DMA-GUL-014"]["evidence_strength"] in ("Medium", "Low") and it["DMA-GUL-014"]["review_required"]
    assert it["DMA-MDP-007"]["evidence_strength"] == "Low" and it["DMA-MDP-007"]["review_required"]
    assert it["DMA-GUL-014"]["freshness"]["pressure_last_live_at"] == "2025-12-01T14:32:00Z"
    assert it["DMA-DHN-003"]["freshness"]["pressure"] == "live"
    assert all(i["evidence_strength"] != "High" for i in out["items"])


def test_scenario_A_billing_is_artifact():
    _, it = run(["A"])
    assert it["DMA-JTR-002"]["verdict"] == "data_artifact" and it["DMA-JTR-002"]["action"]["code"] == "meter_review"


def test_scenario_D_leak_and_demand_coexist():
    _, it = run(["D"])
    p = set(it["DMA-MDP-007"]["patterns"])
    assert "suspected_physical_loss" in p and "demand_surge" in p and it["DMA-MDP-007"]["verdict"] == "multi_cause"


def test_scenario_E_closure_refreshes_rank():
    _, before = run([])
    _, after = run(["E"])
    assert after["DMA-GUL-014"]["priority"] < before["DMA-GUL-014"]["priority"]
    assert "WO-8831" not in after["DMA-GUL-014"]["open_work_orders"]


def test_role_down_is_not_treated_as_normal():
    _, it = run(["C"], disabled=["temporal_nrw"])
    assert all(i["review_required"] for i in it.values())
    assert all("temporal_nrw" in i["gaps"] for i in it.values())


def test_no_auto_dispatch_and_crew_capacity():
    out, _ = run(["B"])
    assigned = [i for i in out["items"] if i["crew"].get("crew_id") == "CREW-N1"]
    assert len(assigned) <= 2 and all(i["crew"]["status"] == "proposed" for i in assigned)
