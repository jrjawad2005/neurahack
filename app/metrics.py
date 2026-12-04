"""Minimal Prometheus metrics (text exposition format 0.0.4): counters, gauges and histograms with labels."""
from __future__ import annotations

import threading

BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)
HELP = {
    "http_requests_total": ("counter", "HTTP requests by route, method and status class"),
    "http_request_duration_seconds": ("histogram", "HTTP request latency by route"),
    "ingest_rows_total": ("counter", "Ingested rows by entity and result (accepted/rejected/duplicate)"),
    "ingest_batches_total": ("counter", "Ingest batches by entity and result"),
    "replays_total": ("counter", "Scenario replays applied"),
    "ranking_runs_total": ("counter", "Ranking runs by source (intel/fallback)"),
    "ranking_latency_seconds": ("histogram", "End-to-end ranking run latency"),
    "fusion_verdict_total": ("counter", "Fusion verdicts emitted (per DMA per run)"),
    "review_required_total": ("counter", "Queue items flagged review_required"),
    "fallback_activations_total": ("counter", "Times the fallback ranker produced the queue"),
    "circuit_state": ("gauge", "Circuit breaker state for intel (0 closed, 1 half-open, 2 open)"),
    "case_transitions_total": ("counter", "Case state transitions by target status"),
    "feed_age_seconds": ("gauge", "Age of the pressure feed relative to the replay clock, per DMA"),
    "intel_role_enabled": ("gauge", "1 if the intelligence role is enabled, 0 if disabled by fault injection"),
}


class Metrics:
    def __init__(self, prefix: str = "nrw_"):
        self.prefix = prefix
        self.lock = threading.Lock()
        self.counters: dict = {}
        self.gauges: dict = {}
        self.hists: dict = {}

    @staticmethod
    def _key(name, labels):
        return name, tuple(sorted(labels.items()))

    def inc(self, name: str, value: float = 1, **labels) -> None:
        if not value:
            return
        with self.lock:
            k = self._key(name, labels)
            self.counters[k] = self.counters.get(k, 0) + value

    def set(self, name: str, value: float, **labels) -> None:
        with self.lock:
            self.gauges[self._key(name, labels)] = value

    def observe(self, name: str, value: float, **labels) -> None:
        with self.lock:
            k = self._key(name, labels)
            h = self.hists.setdefault(k, {"buckets": [0] * len(BUCKETS), "sum": 0.0, "count": 0})
            for i, b in enumerate(BUCKETS):
                if value <= b:
                    h["buckets"][i] += 1
            h["sum"] += value
            h["count"] += 1

    def render(self) -> str:
        def lab(labels, extra=None):
            items = list(labels) + (extra or [])
            return "{" + ",".join(f'{k}="{v}"' for k, v in items) + "}" if items else ""

        out, seen = [], set()
        with self.lock:
            for store, kind in ((self.counters, "counter"), (self.gauges, "gauge")):
                for (name, labels), v in sorted(store.items()):
                    if name not in seen:
                        seen.add(name)
                        out.append(f"# HELP {self.prefix}{name} {HELP.get(name, ('', name))[1]}")
                        out.append(f"# TYPE {self.prefix}{name} {kind}")
                    out.append(f"{self.prefix}{name}{lab(labels)} {v}")
            for (name, labels), h in sorted(self.hists.items()):
                if name not in seen:
                    seen.add(name)
                    out.append(f"# HELP {self.prefix}{name} {HELP.get(name, ('', name))[1]}")
                    out.append(f"# TYPE {self.prefix}{name} histogram")
                for b, c in zip(BUCKETS, h["buckets"]):
                    out.append(f"{self.prefix}{name}_bucket{lab(labels, [('le', b)])} {c}")
                out.append(f"{self.prefix}{name}_bucket{lab(labels, [('le', '+Inf')])} {h['count']}")
                out.append(f"{self.prefix}{name}_sum{lab(labels)} {h['sum']:.6f}")
                out.append(f"{self.prefix}{name}_count{lab(labels)} {h['count']}")
        return "\n".join(out) + "\n"


METRICS = Metrics()
