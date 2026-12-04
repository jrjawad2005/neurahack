"""Storage-level guarantees, in-process on a temp database: transactional replay bundles, idempotency, provenance."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "storage.db")
os.environ["INTEL_URL"] = ""

import pytest  # noqa: E402

from app import db, ingest, service  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def baseline():
    assert db.DB_PATH == os.environ["DB_PATH"]
    db.init()
    ingest.load_baseline()


def counts():
    return {t: db.one(f"SELECT COUNT(*) n FROM {t}")["n"] for t in ("metric", "report", "ingest_batch", "replay_session")}


def test_replay_bundle_is_all_or_nothing(monkeypatch):
    before = counts()
    real = ingest.ingest_file

    def boom(entity, path, **kw):               # second file of bundle B fails after the first one was written
        if entity == "dma_metrics":
            raise RuntimeError("simulated failure mid-bundle")
        return real(entity, path, **kw)

    monkeypatch.setattr(ingest, "ingest_file", boom)
    with pytest.raises(RuntimeError):
        ingest.replay("B")
    assert counts() == before                     # the reports file written first was rolled back too


def test_reimport_same_file_and_scenario_creates_no_duplicates():
    ingest.replay("A")
    once = counts()
    ingest.replay("A")
    twice = counts()
    assert twice["metric"] == once["metric"] and twice["report"] == once["report"]


def test_snapshot_never_contains_ground_truth_and_carries_provenance():
    snap = service.build_snapshot()
    assert all("ground_truth_tag" not in m for m in snap["metrics"])
    assert all(m["ingested_at"] and m["id"] for m in snap["metrics"])
    assert all("ingested_at" in r for r in snap["reports"])


def test_negative_apparent_balance_is_not_rejected():
    raw = b"dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags,ground_truth_tag\n" \
          b"DMA-JTR-002,2025-12-05T00:00:00Z,900.0,10.0,800.0,ok,\n"
    r = ingest.ingest_rows("dma_metrics", ingest.read_csv_bytes(raw), "neg.csv", raw)
    assert r["accepted"] == 1 and r["rejected"] == 0


def test_flag_normalisation_and_null_literal():
    clean = ingest.normalise_row("dma_metrics", {"dma_id": "DMA-JTR-002", "ts": "2025-12-06T00:00:00Z", "metered_consumption_kl": "1",
                                                 "night_flow_kl_h": "1", "inflow_kl": "2", "data_quality_flags": "stale|estimated",
                                                 "ground_truth_tag": "null"}, ingest.known_dmas())
    assert clean["data_quality_flags"] == ["stale", "estimated"] and clean["ground_truth_tag"] is None


# ---------------------------------------------------------------- self-healing: the screen must follow the database
def _reset_intel_state():
    service.FAULTS.update({"intel_down": False, "db_down": False, "disabled_roles": []})
    service.BREAKER.success()
    service._sup.update({"probe_fails": 0, "attempt_fails": 0, "next_try": 0.0})


def test_clearing_the_fault_does_not_save_a_stale_breaker_fallback(monkeypatch):
    """Regression: clearing 'intel down' while the breaker was still open saved 'circuit breaker open: intel not called'."""
    _reset_intel_state()
    service.FAULTS["intel_down"] = True
    for _ in range(3):
        assert service.rank("t")["fallback_used"]
    assert service.BREAKER.state == "open"
    service.FAULTS["intel_down"] = False                         # intel is healthy again; breaker cool-down (30 s) not over
    run = service.rank("fault cleared")
    assert run["intelligence_status"] == "intel" and not run["fallback_used"]
    assert service.BREAKER.state == "closed"


def test_supervisor_recovers_by_itself_without_any_trigger():
    _reset_intel_state()
    service.FAULTS["intel_down"] = True
    for _ in range(3):
        service.rank("t")
    service.FAULTS["intel_down"] = False                         # nobody calls rank() or presses Re-rank
    assert service.queue()["fallback_used"]                      # the screen would still be stuck here
    assert service.recovery_tick() == "auto-recovery: intelligence service is back"
    q = service.queue()
    assert q["intelligence_status"] == "intel" and not q["fallback_used"] and q["breaker"]["state"] == "closed"
    assert service.recovery_tick() is None                       # healthy and current: it does nothing


def test_supervisor_failover_needs_two_misses_then_shows_the_truth(monkeypatch):
    _reset_intel_state()
    service.rank("t")
    monkeypatch.setattr(service, "probe_intel", lambda: False)
    monkeypatch.setattr(service, "call_intel", lambda snap: (_ for _ in ()).throw(ConnectionError("down")))
    assert service.recovery_tick() is None                       # one missed probe is a blip, not an outage
    assert service.recovery_tick() == "auto-failover: intelligence service unreachable"
    assert service.queue()["fallback_used"]
    assert service.recovery_tick() is None                       # already showing fallback: no run spam
    monkeypatch.undo()
    _reset_intel_state()
    service.rank("cleanup")


def test_supervisor_backs_off_when_intel_is_up_but_scoring_keeps_failing(monkeypatch):
    _reset_intel_state()
    service.rank("t")
    monkeypatch.setattr(service, "call_intel", lambda snap: (_ for _ in ()).throw(ConnectionError("scoring broken")))
    service.rank("t")                                            # latest run is now a fallback
    monkeypatch.setattr(service, "probe_intel", lambda: True)    # /health answers, /score does not
    assert service.recovery_tick() and service._sup["attempt_fails"] == 1
    runs = db.one("SELECT COUNT(*) n FROM ranking_run")["n"]
    assert service.recovery_tick() is None                       # backing off, no new fallback run per tick
    assert db.one("SELECT COUNT(*) n FROM ranking_run")["n"] == runs
    monkeypatch.undo()
    _reset_intel_state()
    service.rank("cleanup")


def test_status_fingerprint_changes_with_every_screen_relevant_change():
    _reset_intel_state()
    service.rank("t")
    a = service.status()
    assert a["database"] == "ok"
    service.rank("again")
    b = service.status()
    assert a["fingerprint"] != b["fingerprint"]                  # new run
    service.FAULTS["db_down"] = True
    c = service.status()
    assert c["database"] == "unavailable" and c["fingerprint"] != b["fingerprint"]
    service.FAULTS["db_down"] = False
    assert service.status()["fingerprint"] == b["fingerprint"]   # DB back, nothing else changed: back to the same state
    _reset_intel_state()
