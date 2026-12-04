"""Locust profile: the two paths the spec names, at 10 / 25 / 50 concurrent users.

  docker compose --profile loadtest up --build          (runs all three levels headless, CSVs in ./loadtest/results)
  or:  locust -f loadtest/locustfile.py --headless -u 25 -r 25 -t 30s --host http://localhost:8000 --csv loadtest/results/u25

Each simulated operator mostly reads the queue and sometimes submits a new citizen report (schema-validated,
idempotent ingest; ?rank=0 so the load measures ingest, not a re-rank per report).
"""
import itertools
import random
import threading
from datetime import datetime, timezone

from locust import HttpUser, between, task

_ids = itertools.count()
_lock = threading.Lock()
TEXTS = ["Uttara Sector 7 e pani nai", "Jatrabari te pani kom", "Johnson Road pressure low", "মতিঝিলে পানি নেই"]


def report():
    with _lock:
        n = next(_ids)
    return {"rows": [{"report_id": f"RPT-LOCUST-{random.getrandbits(32):08x}-{n}",
                      "ts": datetime.now(timezone.utc).strftime("2025-12-01T%H:%M:00Z"),
                      "channel": "app", "text": random.choice(TEXTS), "language": "mixed"}]}


class Operator(HttpUser):
    wait_time = between(0.0, 0.05)

    @task(4)
    def queue(self):
        self.client.get("/api/queue", name="GET /api/queue")

    @task(1)
    def ingest_report(self):
        self.client.post("/api/ingest/reports?rank=0", json=report(), name="POST /api/ingest/reports")
