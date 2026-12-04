"""v1.3: crews and staff in the database, crew assignment through cases, case board filters/counters, case summary,
and the activity log (clicks, events, reads and writes). Runs the real server over HTTP on a temporary database."""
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


def _port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def base():
    port, tmp = _port(), tempfile.mkdtemp()
    env = {**os.environ, "PORT": str(port), "DB_PATH": os.path.join(tmp, "t.db"), "INTEL_URL": "", "BREAKER_RESET_S": "0.5",
           "ACTIVITY_FLUSH_S": "0.1"}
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


def req(base, path, method="GET", body=None, expect=None, headers=None):
    data = json.dumps(body).encode() if body is not None else (b"{}" if method == "POST" else None)
    r = urllib.request.Request(base + path, data=data, method=method,
                               headers={"Content-Type": "application/json", **(headers or {})})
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


def reset(base):
    req(base, "/api/scenarios/reset", "POST", expect=200)


def summary(base):
    return req(base, "/api/cases/summary", expect=200)[1]


def move(base, case_id, to, owner=None, expect=200, note="test step"):
    return req(base, f"/api/cases/{case_id}/transition", "POST",
               {"to": to, "note": note, "owner": owner, "sent_to": owner, "actor": "tester"}, expect=expect)[1]


def crew(base, crew_id):
    return next(c for c in req(base, "/api/crews", expect=200)[1]["crews"] if c["crew_id"] == crew_id)


def test_counters_come_from_the_database_and_are_right(base):
    reset(base)
    rows = req(base, "/api/cases?filter=all", expect=200)[1]
    s = summary(base)["cases"]
    assert s["all"] == len(rows) == 4
    assert s["open"] == sum(r["status"] != "closed" for r in rows)
    assert s["needs_owner"] == sum(r["status"] != "closed" and not r["owner"] for r in rows) == 2   # was wrongly 3 before v1.3
    q = req(base, "/api/queue", expect=200)[1]
    assert q["case_counts"]["open"] == s["open"] and q["crew_summary"]["free"] == 1


def test_assigning_a_crew_makes_it_busy_and_finishing_frees_it(base):
    reset(base)
    assert summary(base)["crews"]["free"] == 1
    c = move(base, "CASE-WO-9100", "assigned", "CREW-N1")
    assert c["crew_id"] == "CREW-N1" and c["owner"] == "CREW-N1"
    s = summary(base)
    assert s["crews"]["free"] == 0 and s["crews"]["active_jobs"] == 1 and s["cases"]["with_crew"] == 1
    n1 = crew(base, "CREW-N1")
    assert n1["state"] == "on_job" and [j["case_id"] for j in n1["jobs"]] == ["CASE-WO-9100"]
    item = req(base, "/api/queue")[1]["items"]
    assert next(i for i in item if i["dma_id"] == "DMA-DHN-003")["crew"]["status"] == "assigned"
    for to in ("acknowledged", "in_progress"):
        move(base, "CASE-WO-9100", to)
        assert summary(base)["crews"]["free"] == 0                 # still on the job
    move(base, "CASE-WO-9100", "resolved")
    assert summary(base)["crews"]["free"] == 1 and crew(base, "CREW-N1")["jobs"] == []
    d = req(base, "/api/cases/CASE-WO-9100", expect=200)[1]
    assert d["case"]["crew_id"] is None and d["crew_history"][0]["release_reason"] == "resolved"


def test_crew_rules_off_shift_busy_and_job_limit(base):
    reset(base)
    _, e = req(base, "/api/cases/CASE-WO-9155/transition", "POST", {"to": "assigned", "owner": "CREW-D1", "note": "x"}, expect=409)
    assert "off shift" in e["error"]
    _, e = req(base, "/api/cases/CASE-WO-9155/transition", "POST", {"to": "assigned", "owner": "CREW-N2", "note": "x"}, expect=409)
    assert "busy" in e["error"]
    move(base, "CASE-WO-9100", "assigned", "CREW-N1")
    move(base, "CASE-WO-9155", "assigned", "CREW-N1")                 # capacity 2
    assert crew(base, "CREW-N1")["state"] == "full"
    _, e = req(base, "/api/cases/CASE-WO-8831/transition", "POST", {"to": "assigned", "owner": "CREW-N1", "note": "x"}, expect=409)
    assert "2 of 2 jobs" in e["error"]
    case = req(base, "/api/cases/CASE-WO-8831")[1]["case"]
    assert case["status"] == "proposed" and case["crew_id"] is None       # nothing written when refused


def test_handing_a_case_to_a_team_or_reopening_frees_the_crew(base):
    reset(base)
    move(base, "CASE-WO-9100", "assigned", "CREW-N1")
    move(base, "CASE-WO-9100", "proposed")                             # undo the assignment
    assert summary(base)["crews"]["free"] == 1
    move(base, "CASE-WO-9100", "assigned", "CREW-N1")
    move(base, "CASE-WO-9100", "escalated", "zone_engineer_mirpur")     # handed to a person: crew freed
    assert summary(base)["crews"]["free"] == 1 and req(base, "/api/cases/CASE-WO-9100")[1]["case"]["crew_id"] is None


def test_work_order_closed_by_the_feed_frees_the_crew(base):
    reset(base)
    move(base, "CASE-WO-8831", "assigned", "CREW-N1")
    assert summary(base)["crews"]["free"] == 0
    req(base, "/api/scenarios/E/replay", "POST", expect=200)
    assert req(base, "/api/cases/CASE-WO-8831")[1]["case"]["status"] == "closed"
    assert summary(base)["crews"]["free"] == 1


def test_case_board_filters_sorting_and_search(base):
    reset(base)
    move(base, "CASE-WO-9100", "assigned", "CREW-N1")
    move(base, "CASE-WO-9155", "closed")
    get = lambda q: req(base, "/api/cases?" + q, expect=200)[1]
    assert {r["case_id"] for r in get("filter=with_crew")} == {"CASE-WO-9100"}
    assert {r["case_id"] for r in get("filter=closed")} == {"CASE-WO-9155"}
    assert "CASE-WO-9155" not in {r["case_id"] for r in get("filter=open")}
    assert all(not r["owner"] for r in get("filter=needs_owner"))
    ranks = [r["rank"] for r in get("filter=all&sort=priority")]
    assert ranks == sorted(ranks)
    dl = [r["sla_due_at"] for r in get("filter=all&sort=deadline")]
    assert dl == sorted(dl)
    assert [r["case_id"] for r in get("filter=all&q=Mirpur")] == ["CASE-WO-9012"]
    assert [r["case_id"] for r in get("filter=all&q=Night%20Acoustic")] == ["CASE-WO-9100"]
    req(base, "/api/cases?filter=bogus", expect=422)
    s = summary(base)["cases"]
    assert s["closed"] == 1 and s["open"] == 3 and s["all"] == 4


def test_case_summary_has_everything_the_panel_shows(base):
    reset(base)
    move(base, "CASE-WO-9012", "acknowledged", "CREW-N1", note="sending acoustic crew")
    d = req(base, "/api/cases/CASE-WO-9012", expect=200)[1]
    assert d["case"]["dma_name"] and d["area"]["rank"] == 1 and d["work_order"]["wo_id"] == "WO-9012"
    assert d["crew"]["crew_id"] == "CREW-N1" and d["crew"]["state"] == "on_job"
    assert d["history"][-1]["payload"]["note"] == "sending acoustic crew" and d["hours_left"] is not None
    assert "in_progress" in d["allowed"]
    req(base, "/api/cases/CASE-NOPE", expect=404)


def test_staff_records_and_duty_status_drive_crew_state(base):
    reset(base)
    staff = req(base, "/api/staff", expect=200)[1]
    n1 = [m for m in staff if m["crew_id"] == "CREW-N1"]
    assert len(n1) == 3
    for m in n1:
        req(base, f"/api/staff/{m['member_id']}", "POST", {"duty_status": "sick", "actor": "tester"}, expect=200)
    assert crew(base, "CREW-N1")["state"] == "no_staff" and summary(base)["crews"]["free"] == 0
    _, e = req(base, "/api/cases/CASE-WO-9100/transition", "POST", {"to": "assigned", "owner": "CREW-N1", "note": "x"}, expect=409)
    assert "nobody" in e["error"]
    req(base, f"/api/staff/{n1[0]['member_id']}", "POST", {"duty_status": "on_duty"}, expect=200)
    assert crew(base, "CREW-N1")["state"] == "free"
    _, m = req(base, "/api/staff", "POST", {"full_name": "Test Person", "crew_id": "CREW-N2", "role": "pipe_fitter",
                                             "duty_status": "on_duty", "phone_ext": "2299"}, expect=201)
    assert m["member_id"].startswith("STF-") and crew(base, "CREW-N2")["staff_total"] == 5
    req(base, "/api/staff", "POST", {"full_name": "<script>", "crew_id": "CREW-N2", "role": "pipe_fitter"}, expect=422)
    req(base, "/api/staff", "POST", {"full_name": "Ok Name", "crew_id": "CREW-N2", "role": "astronaut"}, expect=422)
    req(base, "/api/staff", "POST", {"full_name": "Ok Name", "crew_id": "CREW-X", "role": "pipe_fitter"}, expect=422)
    req(base, "/api/staff/STF-999", "POST", {"duty_status": "on_duty"}, expect=404)
    h = req(base, "/api/crews/CREW-N1/history", expect=200)[1]
    assert any(e["type"] == "member.updated" for e in h["events"])
    assert "Test Person" not in json.dumps(req(base, "/api/crews/CREW-N2/history")[1])      # no names in the audit payloads


def test_crew_status_and_call_in(base):
    reset(base)
    move(base, "CASE-WO-9100", "assigned", "CREW-N1")
    _, e = req(base, "/api/crews/CREW-N1/status", "POST", {"status": "off_shift", "note": "end"}, expect=409)
    assert "CASE-WO-9100" in e["error"]                               # cannot stand down a crew that is on a job
    req(base, "/api/crews/CREW-N2/status", "POST", {"status": "available"}, expect=409)   # a note is required
    req(base, "/api/crews/CREW-N2/status", "POST", {"status": "available", "note": "repair done"}, expect=200)
    assert crew(base, "CREW-N2")["state"] == "free"
    assert crew(base, "CREW-D1")["state"] == "off_shift"
    for m in [m for m in req(base, "/api/staff")[1] if m["crew_id"] == "CREW-D1"]:
        req(base, f"/api/staff/{m['member_id']}", "POST", {"duty_status": "on_duty"}, expect=200)
    req(base, "/api/crews/CREW-D1/status", "POST", {"status": "available", "note": "overtime", "call_in": True}, expect=200)
    d1 = crew(base, "CREW-D1")
    assert d1["state"] == "free" and d1["shift"] == "extra" and d1["on_shift"]
    move(base, "CASE-WO-9155", "assigned", "CREW-D1")
    req(base, "/api/crews/NOPE/status", "POST", {"status": "available", "note": "x"}, expect=404)


def test_every_click_read_write_and_event_is_stored(base):
    reset(base)
    _, r = req(base, "/api/ui-events", "POST", {"session_id": "S-test", "actor": "tester", "events": [
        {"action": "click", "label": "Assign", "target": "assigned", "case_id": "CASE-WO-9100", "ts": "2026-01-01T00:00:00Z"},
        {"action": "tab", "label": "Map"}, {"action": "rm -rf", "label": "dropped"}]}, expect=200)
    assert r["stored"] == 2
    req(base, "/api/ui-events", "POST", {"events": [{"action": "click"}] * 101}, expect=422)
    move(base, "CASE-WO-9100", "assigned", "CREW-N1")
    req(base, "/api/crews", headers={"X-Session": "S-test"})
    time.sleep(0.4)
    log = req(base, "/api/activity-log?limit=500", expect=200)[1]
    kinds = {r["kind"] for r in log["rows"]}
    assert {"click", "event", "write", "read"} <= kinds
    assert any(r["kind"] == "click" and r["message"] == "Assign" and r["session_id"] == "S-test" for r in log["rows"])
    assert any(r["kind"] == "write" and r["case_id"] == "CASE-WO-9100" and r["status"] == 200 for r in log["rows"])
    assert any(r["kind"] == "event" and r["type"] == "crew" and r["crew_id"] == "CREW-N1" for r in log["rows"])
    assert any(r["kind"] == "read" and r["path"] == "/api/crews" and r["session_id"] == "S-test" for r in log["rows"])
    assert "test step" not in json.dumps(log)                        # notes (free text) are never copied into the log
    only = req(base, "/api/activity-log?kind=click&q=Assign")[1]["rows"]
    assert only and all(r["kind"] == "click" for r in only)
    before = log["total"]
    reset(base)
    time.sleep(0.3)
    assert req(base, "/api/activity-log?limit=1")[1]["total"] > before       # the log survives a demo reset
    code, csv_text = req(base, "/api/activity-log/export.csv")
    assert code == 200 and csv_text.startswith("id,ts,kind")


def test_writes_are_refused_while_the_database_is_down_and_logs_wait(base):
    reset(base)
    req(base, "/api/admin/faults", "POST", {"db_down": True}, expect=200)
    try:
        _, e = req(base, "/api/cases/CASE-WO-9100/transition", "POST", {"to": "assigned", "owner": "CREW-N1", "note": "x"},
                   expect=503)
        assert "offline" in e["error"]
        req(base, "/api/staff", "POST", {"full_name": "A B", "crew_id": "CREW-N1", "role": "driver"}, expect=503)
        req(base, "/api/crews/CREW-N2/status", "POST", {"status": "available", "note": "x"}, expect=503)
        req(base, "/api/ui-events", "POST", {"events": [{"action": "click", "label": "while down"}]}, expect=200)
        time.sleep(0.3)
    finally:
        req(base, "/api/admin/faults", "POST", {"db_down": False}, expect=200)
    time.sleep(0.4)
    assert req(base, "/api/activity-log?kind=click&q=while%20down")[1]["rows"]     # queued, then saved when it came back
    assert summary(base)["crews"]["free"] == 1


def test_data_history_lists_every_row_real_and_generated(base):
    reset(base)
    d = req(base, "/api/data/metrics", expect=200)[1]
    assert d["total"] == d["shown"] == d["real"] + d["generated"] and d["generated"] >= 300 and d["real"] > 0
    assert d["first"][:10] <= "2025-10-15" and d["last"][:10] >= "2025-12-01"
    gen = req(base, "/api/data/metrics?source=generated")[1]["rows"]
    assert gen and all(r["record_source"].startswith("generated") for r in gen)
    real = req(base, "/api/data/metrics?source=real")[1]["rows"]
    assert real and not any((r["record_source"] or "").startswith("generated") for r in real)
    one = req(base, "/api/data/metrics?dma=DMA-MDP-007")[1]["rows"]
    assert one and {r["dma_id"] for r in one} == {"DMA-MDP-007"}
    assert req(base, "/api/data/reports")[1]["total"] > 100 and req(base, "/api/data/pressure")[1]["total"] > 10
    code, csv_text = req(base, "/api/data/metrics?format=csv")
    assert code == 200 and csv_text.startswith("observed_at,dma_id") and csv_text.count("\n") == d["total"] + 1
    req(base, "/api/data/secrets", expect=404)


def test_analytics_feeds_every_chart_from_the_database(base):
    reset(base)
    a = req(base, "/api/analytics?days=14", expect=200)[1]
    assert len(a["network"]["days"]) == 14 and a["network"]["latest"]["day"] == "2025-12-01"
    assert set(a["areas"]) and len(a["complaints"]["days"]) == 14 and a["runs"]["runs"]
    before = a["cases"]["who"]["crew"]
    move(base, "CASE-WO-9100", "assigned", "CREW-N1")
    assert req(base, "/api/analytics")[1]["cases"]["who"]["crew"] == before + 1
    req(base, "/api/analytics?days=abc", expect=422)
