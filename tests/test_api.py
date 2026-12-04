"""End-to-end API tests: start the real server (in-process intel) on a temp DB and exercise it over HTTP."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def base():
    port = free_port()
    tmp = tempfile.mkdtemp()
    env = {**os.environ, "PORT": str(port), "DB_PATH": os.path.join(tmp, "t.db"), "INTEL_URL": "", "BREAKER_RESET_S": "0.5"}
    p = subprocess.Popen([sys.executable, "-m", "app.main"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(url + "/health", timeout=1)
            break
        except Exception:
            time.sleep(0.2)
    yield url
    p.terminate()
    p.wait(5)


def req(base, path, method="GET", body=None, expect=None):
    data = json.dumps(body).encode() if body is not None else (b"{}" if method == "POST" else None)
    r = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            code, raw = resp.status, resp.read()
    except urllib.error.HTTPError as e:
        code, raw = e.code, e.read()
    if expect is not None:
        assert code == expect, (code, raw[:300])
    try:
        return code, json.loads(raw)
    except ValueError:
        return code, raw.decode()


def items(base):
    return {i["dma_id"]: i for i in req(base, "/api/queue")[1]["items"]}


def test_ready_and_baseline(base):
    code, r = req(base, "/ready", expect=200)
    assert r["checks"]["database"] == "ok" and r["as_of"] == "2025-12-01T16:14:00Z"
    q = req(base, "/api/queue")[1]
    assert len(q["items"]) == 8 and q["model_version"] == "intel-1.1" and q["as_of"] == "2025-12-01T16:14:00Z"
    assert all("priority" in i and "evidence_strength" in i for i in q["items"])


def test_invalid_rows_rejected_and_logged_idempotent(base):
    with open(os.path.join(ROOT, "data", "Data_Pack", "samples", "invalid_ingest.csv"), encoding="utf-8") as f:
        n_rows = sum(1 for line in f if line.strip()) - 1                      # actual fixture count, header excluded
    _, r = req(base, "/api/scenarios/INVALID/replay", "POST", expect=200)
    res = r["results"][0]
    assert res["rejected"] == n_rows and res["accepted"] == 0
    assert all(x["reasons"] for x in res["rejections"])
    reasons = " ".join(" ".join(x["reasons"]) for x in res["rejections"])
    for frag in (">= 0", "invalid UTC timestamp", "not in DMA master", "unknown data_quality_flags", "not a number", "dma_id missing"):
        assert frag in reasons
    _, again = req(base, "/api/scenarios/INVALID/replay", "POST")
    assert again["results"][0]["status"] == "duplicate_batch"
    _, rej = req(base, "/api/ingest/rejections")
    assert len(rej) == n_rows and all(x["raw"] and x["row_no"] and x["created_at"] and x["file_name"] for x in rej)


def test_ingest_api_row_validation(base):
    bad = {"rows": [{"report_id": "RPT-T-1", "ts": "yesterday", "channel": "app", "text": "x", "language": "en"}]}
    code, r = req(base, "/api/ingest/citizen_reports?rank=0", "POST", bad)
    assert code == 422 and r["rejected"] == 1


def test_scenario_B_end_to_end(base):
    req(base, "/api/scenarios/reset", "POST", expect=200)
    _, r = req(base, "/api/scenarios/B/replay", "POST", expect=200)
    assert r["as_of_after"] == "2025-12-01T18:00:00Z"
    d = items(base)["DMA-DHN-003"]
    assert d["verdict"] == "report_driven_suspicion" and d["review_required"] and d["evidence_strength"] != "High"
    assert d["report_summary"]["raw_submissions"] == 10 and d["report_summary"]["distinct_supply_incidents"] <= 2
    assert d["verdict"] not in ("corroborated_suspected_loss", "suspected_loss", "multi_cause")
    _, again = req(base, "/api/scenarios/B/replay", "POST")
    assert all(x["status"] == "duplicate_batch" for x in again["results"])
    _, bn = req(base, "/api/alerts/DMA-DHN-003?lang=bn")
    assert "অভিযোগ" in bn["text"] and "যাচাই" in bn["text"]


def test_scenario_C_degraded_per_dma(base):
    req(base, "/api/scenarios/reset", "POST", expect=200)
    req(base, "/api/scenarios/C/replay", "POST", expect=200)
    it = items(base)
    assert it["DMA-GUL-014"]["freshness"]["pressure"] == "stale" and it["DMA-GUL-014"]["evidence_strength"] in ("Medium", "Low")
    assert it["DMA-MDP-007"]["freshness"]["pressure"] == "offline" and it["DMA-MDP-007"]["evidence_strength"] == "Low"
    assert it["DMA-DHN-003"]["freshness"]["pressure"] == "live"
    assert all(i["evidence_strength"] != "High" for i in it.values())
    _, d = req(base, "/api/dma/DMA-GUL-014")
    q = d["quality_events"][0]
    assert q["applies_to_observed_at"] == "2025-12-01T00:00:00Z" and q["effective_at"] == "2025-12-01T18:00:00Z"
    assert any(s["last_live_at"] == "2025-12-01T14:32:00Z" for s in d["sensors"])


def test_scenario_E_closure_audit_and_rank(base):
    req(base, "/api/scenarios/reset", "POST", expect=200)
    before = items(base)["DMA-GUL-014"]["priority"]
    req(base, "/api/scenarios/E/replay", "POST", expect=200)
    assert items(base)["DMA-GUL-014"]["priority"] < before
    _, cases = req(base, "/api/cases")
    c = next(x for x in cases if x["wo_id"] == "WO-8831")
    assert c["status"] == "closed" and c["owner"] == "crew_lead_night"
    _, audit = req(base, "/api/cases/CASE-WO-8831/audit")
    last = audit[-1]
    assert last["to_status"] == "closed" and last["payload"]["resolution_code"] == "leak_repaired"
    assert last["payload"]["closed_at"] == "2025-12-01T20:15:00Z"


def test_case_workflow_rules(base):
    req(base, "/api/scenarios/reset", "POST", expect=200)
    code, c = req(base, "/api/cases", "POST", {"dma_id": "DMA-UTT-011", "actor": "coord"})
    assert req(base, "/api/cases", "POST", {"dma_id": "DMA-MDP-007"})[1]["case_id"] == "CASE-WO-9012"  # no duplicate case
    cid = c["case_id"]
    req(base, f"/api/cases/{cid}/transition", "POST", {"to": "assigned", "note": "", "owner": "CREW-N1"}, expect=409)
    req(base, f"/api/cases/{cid}/transition", "POST", {"to": "resolved", "note": "skip"}, expect=409)
    _, c2 = req(base, f"/api/cases/{cid}/transition", "POST",
                {"to": "assigned", "note": "acoustic verification tonight", "owner": "crew_lead_night", "sent_to": "CREW-N1"}, expect=200)
    assert c2["status"] == "assigned" and c2["owner"] == "crew_lead_night" and c2["sent_to"] == "CREW-N1"
    req(base, f"/api/cases/{cid}/transition", "POST", {"to": "acknowledged", "note": "on it"}, expect=200)
    req(base, f"/api/cases/{cid}/transition", "POST", {"to": "escalated", "note": "need engineer"}, expect=409)  # no target
    _, esc = req(base, f"/api/cases/{cid}/transition", "POST",
                 {"to": "escalated", "note": "need engineer", "sent_to": "zone_engineer"}, expect=200)  # from acknowledged
    assert esc["status"] == "escalated" and esc["sent_to"] == "zone_engineer"
    req(base, f"/api/cases/{cid}/transition", "POST", {"to": "in_progress", "note": "crew on site"}, expect=200)
    _, fixed = req(base, f"/api/cases/{cid}/correct", "POST",
                   {"note": "wrong next step typed", "fields": {"next_step": "Acoustic survey, Sector 7"}}, expect=200)
    assert fixed["next_step"] == "Acoustic survey, Sector 7" and fixed["status"] == "in_progress"
    _, a = req(base, f"/api/cases/{cid}/audit")
    assert [e["to_status"] for e in a] == ["proposed", "assigned", "acknowledged", "escalated", "in_progress", None]
    assert a[-1]["type"] == "case.correction" and a[-1]["payload"]["previous"]["next_step"]       # history kept
    assert all(e["actor"] and e["policy_version"] and e["created_at"] for e in a)
    _, rebuilt = req(base, "/api/cases/rebuild", "POST", expect=200)
    assert rebuilt["rebuilt_cases"] >= 5
    _, again = req(base, f"/api/cases")
    assert next(x for x in again if x["case_id"] == cid)["next_step"] == "Acoustic survey, Sector 7"  # projection from events
    code, csv_text = req(base, "/api/audit/export.csv")
    assert "case_id" in csv_text and cid in csv_text


def test_intel_failure_fallback_breaker_recovery(base):
    req(base, "/api/scenarios/reset", "POST", expect=200)
    req(base, "/api/admin/faults", "POST", {"intel_down": True})
    for _ in range(3):
        _, r = req(base, "/api/rerank", "POST")
    q = req(base, "/api/queue")[1]
    assert q["fallback_used"] and q["model_version"] == "fallback-1.0" and all(i["review_required"] for i in q["items"])
    assert r["breaker"]["state"] == "open"
    req(base, "/api/admin/faults", "POST", {"intel_down": False})
    time.sleep(0.6)
    _, r = req(base, "/api/rerank", "POST")
    assert r["intelligence_status"] == "intel" and r["breaker"]["state"] == "closed"


def test_clearing_intel_fault_recovers_immediately_even_while_breaker_open(base):
    """Regression for the stuck 'circuit breaker open: intel not called' screen (no sleep, no manual re-rank)."""
    req(base, "/api/scenarios/reset", "POST", expect=200)
    req(base, "/api/admin/faults", "POST", {"intel_down": True})
    for _ in range(3):
        req(base, "/api/rerank", "POST")
    assert req(base, "/api/queue")[1]["breaker"]["state"] == "open"
    _, r = req(base, "/api/admin/faults", "POST", {"intel_down": False})
    assert r["intelligence_status"] == "intel"
    q = req(base, "/api/queue")[1]
    assert not q["fallback_used"] and q["breaker"]["state"] == "closed" and not q.get("fallback_reason")


def test_status_endpoint_tracks_database_and_runs(base):
    req(base, "/api/scenarios/reset", "POST", expect=200)
    _, a = req(base, "/api/status", expect=200)
    assert a["database"] == "ok" and a["run"]["intelligence_status"] == "intel"
    req(base, "/api/rerank", "POST")
    _, b = req(base, "/api/status")
    assert a["fingerprint"] != b["fingerprint"]
    req(base, "/api/admin/faults", "POST", {"db_down": True})
    code, c = req(base, "/api/status")
    assert code == 200 and c["database"] == "unavailable"        # the poll endpoint itself never fails when the DB does
    req(base, "/api/admin/faults", "POST", {"db_down": False})
    assert req(base, "/api/status")[1]["database"] == "ok"


def test_role_down_and_db_down(base):
    req(base, "/api/scenarios/reset", "POST", expect=200)
    req(base, "/api/admin/faults", "POST", {"disabled_roles": ["citizen_nlp"]})
    assert all("citizen_nlp" in i["gaps"] and i["review_required"] for i in items(base).values())
    req(base, "/api/admin/faults", "POST", {"disabled_roles": [], "db_down": True})
    q = req(base, "/api/queue")[1]
    assert q["read_only"] and "last-good" in q["degraded_reason"]
    req(base, "/api/admin/faults", "POST", {"db_down": False})


def test_metrics_exposed(base):
    _, m = req(base, "/metrics")
    for name in ("nrw_http_requests_total", "nrw_ingest_rows_total", "nrw_ranking_runs_total", "nrw_circuit_state",
                 "nrw_fusion_verdict_total", "nrw_case_transitions_total", "nrw_review_required_total",
                 "nrw_fallback_activations_total", "nrw_ranking_latency_seconds", "nrw_feed_age_seconds"):
        assert name in m


def test_sla_due_at_stored_once_and_counted_from_as_of(base):
    req(base, "/api/scenarios/reset", "POST", expect=200)
    _, cs = req(base, "/api/cases")
    c = next(x for x in cs if x["wo_id"] == "WO-8831")
    assert c["sla_due_at"] == "2025-12-03T04:14:00Z"                  # baseline as_of 2025-12-01T16:14Z + 36 h
    it = items(base)["DMA-GUL-014"]
    assert it["criteria_detail"]["urgency_detail"][0]["age_excluded_as_evidence"]   # WO age used as evidence only


def test_reports_alias_and_reingest_no_duplicates(base):
    rows = {"rows": [{"report_id": "RPT-T-9", "ts": "2025-12-01T16:00:00Z", "channel": "app", "text": "Uttara Sector 7 pani nai",
                      "language": "mixed"}]}
    _, r1 = req(base, "/api/ingest/reports?rank=0", "POST", rows, expect=200)
    _, r2 = req(base, "/api/ingest/reports?rank=0", "POST", rows, expect=200)
    assert r1["accepted"] == 1 and r2["status"] == "duplicate_batch"


def test_scenario_C_recovery_closes_stale_flag(base):
    req(base, "/api/scenarios/reset", "POST", expect=200)
    req(base, "/api/scenarios/C/replay", "POST", expect=200)
    _, d = req(base, "/api/dma/DMA-GUL-014")
    assert d["quality_events"][0]["effective_until"] is None
    obs_before = [m["observed_at"] for m in d["series"]]
    recovery = {"global_ingest_status": "ok", "sensors": [{"sensor_id": "SNS-GUL-14A", "dma_id": "DMA-GUL-014",
                "feed_status": "live", "last_live_at": "2025-12-01T19:00:00Z"}], "dma_metric_overlay": []}
    _, r = req(base, "/api/ingest/pressure_feed_status", "POST", recovery, expect=200)
    assert r["closed_quality_events"] >= 1 and r["effective_at"] == "2025-12-01T19:00:00Z"
    _, d2 = req(base, "/api/dma/DMA-GUL-014")
    assert d2["quality_events"][0]["effective_until"] == "2025-12-01T19:00:00Z"
    assert [m["observed_at"] for m in d2["series"]] == obs_before          # original observation times preserved
    assert items(base)["DMA-GUL-014"]["freshness"]["pressure"] == "live"


def test_scenario_D_api_keeps_leak_and_demand(base):
    req(base, "/api/scenarios/reset", "POST", expect=200)
    req(base, "/api/scenarios/D/replay", "POST", expect=200)
    p = set(items(base)["DMA-MDP-007"]["patterns"])
    assert {"suspected_physical_loss", "demand_surge"} <= p


def test_every_ranking_response_is_versioned(base):
    q = req(base, "/api/queue")[1]
    assert all(q.get(k) for k in ("run_id", "as_of", "policy_version", "model_version"))
    _, v = req(base, "/api/version", expect=200)
    assert v["policy_version"] and v["model_version"] and v["api_framework"]
    _, rd = req(base, "/ready", expect=200)
    assert rd["status"] == "ok"


# ---------------------------------------------------------------- live updates (Server-Sent Events)
def _sse(base, path="/api/events", seconds=4.0, headers=None):
    """Read the event stream for a few seconds and return the parsed events."""
    import socket
    r = urllib.request.Request(base + path, headers=headers or {})
    evs = []
    try:
        with urllib.request.urlopen(r, timeout=seconds) as resp:
            assert resp.headers.get("content-type", "").startswith("text/event-stream")
            for raw in resp:
                line = raw.decode("utf-8").rstrip("\n")
                if line.startswith("data: "):
                    evs.append(json.loads(line[6:]))
    except (socket.timeout, TimeoutError, OSError):
        pass
    return evs


def test_event_stream_pushes_changes_live(base):
    import threading
    req(base, "/api/scenarios/reset", "POST", expect=200)
    got = {}
    t = threading.Thread(target=lambda: got.setdefault("evs", _sse(base, seconds=5)))
    t.start()
    time.sleep(1.0)
    req(base, "/api/admin/faults", "POST", {"intel_down": True})
    req(base, "/api/admin/faults", "POST", {"intel_down": False})
    req(base, "/api/scenarios/B/replay", "POST", expect=200)
    t.join()
    evs = got["evs"]
    types = [e["type"] for e in evs]
    assert types[0] == "hello" and evs[0]["fingerprint"]
    assert "faults" in types and "replay" in types and "run" in types
    seqs = [e["seq"] for e in evs[1:]]
    assert seqs == sorted(seqs)                                             # in order, no duplicates
    msgs = " | ".join(e["message"] for e in evs)
    assert "backup ranking" in msgs and "Scenario B loaded" in msgs


def test_event_stream_resumes_from_last_event_id(base):
    _, a = req(base, "/api/activity?n=5")
    last = a["seq"]
    req(base, "/api/rerank", "POST")
    evs = _sse(base, seconds=2, headers={"Last-Event-ID": str(last)})
    assert any(e["type"] == "run" and e["seq"] > last for e in evs)          # the missed event is replayed
    evs2 = _sse(base, seconds=2, headers={"Last-Event-ID": "999999999"})     # e.g. the server restarted: no hang
    assert evs2 and evs2[0]["type"] == "hello"


def test_reset_clears_every_simulated_problem_and_the_breaker(base):
    req(base, "/api/admin/faults", "POST", {"intel_down": True, "disabled_roles": ["citizen_nlp"]})
    for _ in range(3):
        req(base, "/api/rerank", "POST")
    assert req(base, "/api/queue")[1]["breaker"]["state"] == "open"
    req(base, "/api/scenarios/reset", "POST", expect=200)
    _, st = req(base, "/api/status")
    assert st["faults"] == {"intel_down": False, "db_down": False, "disabled_roles": []}
    q = req(base, "/api/queue")[1]
    assert q["intelligence_status"] == "intel" and not q["fallback_used"] and q["breaker"]["state"] == "closed"
    _, act = req(base, "/api/activity?n=10")
    assert any(e["type"] == "reset" for e in act["events"])


def test_english_message_is_plain_and_its_numbers_match_the_evidence(base):
    import re
    req(base, "/api/scenarios/reset", "POST", expect=200)
    for dma in items(base):
        _, al = req(base, f"/api/alerts/{dma}?lang=en", expect=200)
        t = al["text"]
        assert "What to do next:" in t and "How sure we are:" in t and "Nothing is sent automatically" in t
        for jargon in ("[temporal_nrw]", "[hydraulic_ops]", "z=", "Bel(", "THETA", "_"):
            assert jargon not in t, (dma, jargon)
        assert "PRIORITY CASE" in al["technical"]                       # audit format still available
    _, it = req(base, "/api/dma/DMA-MDP-007", expect=200)
    it = it.get("item", it)
    nf = next(e for e in it["roles"]["temporal_nrw"]["evidence"] if e.get("unit") == "kL/h")
    _, al = req(base, "/api/alerts/DMA-MDP-007?lang=en")
    pct = re.search(r"Water use at night is ([0-9.]+)% above normal", al["text"])
    assert pct and abs(float(pct.group(1)) - 100 * (nf["value"] / nf["baseline"] - 1)) < 0.6
