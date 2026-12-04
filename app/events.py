"""Real-time change feed for the operator screen.

* `BUS.publish(type, message, **data)` is called wherever something the operator cares about happens: a ranking run,
  an ingest, a scenario replay or reset, a case change, a simulated failure switched on or off, the intelligence
  service going down or coming back.
* A watcher thread compares a cheap fingerprint of the screen-relevant state every WATCH_S seconds and publishes a
  `state` event when anything changed by any other route (e.g. the breaker's cool-down ending, the DB coming back).
* `GET /api/events` streams the bus to browsers as Server-Sent Events, so the screen updates within ~0.5 s instead
  of waiting for a poll. `GET /api/activity` returns the recent events for the activity feed.
Everything is in-process and thread-safe; the bus keeps the last 500 events so a reconnecting browser can catch up
from its Last-Event-ID.
"""
from __future__ import annotations

import collections
import os
import threading
import time
from datetime import datetime, timezone

from .logs import log

WATCH_S = float(os.environ.get("WATCH_S", "0.5"))


class EventBus:
    def __init__(self, size: int = 500):
        self._buf: collections.deque = collections.deque(maxlen=size)
        self._lock = threading.Lock()
        self.seq = 0
        self.sinks: list = []              # e.g. the activity log, which stores every event in the database

    def publish(self, type_: str, message: str = "", level: str = "info", **data) -> int:
        with self._lock:
            self.seq += 1
            ev = {"seq": self.seq, "type": type_, "message": message, "level": level,
                  "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z", **data}
            self._buf.append(ev)
            seq = self.seq
        for sink in self.sinks:
            try:
                sink(ev)
            except Exception:  # noqa: BLE001 - a broken sink must never break the live feed
                pass
        return seq

    def since(self, seq: int) -> list[dict]:
        with self._lock:
            if seq >= self.seq:
                return []
            return [e for e in self._buf if e["seq"] > seq]

    def recent(self, n: int = 50, include_state: bool = False) -> list[dict]:
        with self._lock:
            evs = [e for e in self._buf if include_state or e["type"] != "state"]
        return evs[-n:][::-1]


BUS = EventBus()

# ------------------------------------------------------------------ watcher: catches changes no handler announced
_w = {"thread": None, "stop": threading.Event(), "fp": None}


def _watch_loop(status_fn):
    while not _w["stop"].wait(WATCH_S):
        try:
            st = status_fn()
            if st["fingerprint"] != _w["fp"]:
                first = _w["fp"] is None
                _w["fp"] = st["fingerprint"]
                if not first:
                    BUS.publish("state", "", fingerprint=st["fingerprint"], database=st["database"],
                                breaker=st["breaker"]["state"], run_id=(st.get("run") or {}).get("run_id"))
        except Exception as e:  # noqa: BLE001 - the watcher must never die
            log("events.watch_error", level="WARNING", error=repr(e))


def start_watcher(status_fn) -> None:
    if WATCH_S <= 0 or (_w["thread"] and _w["thread"].is_alive()):
        return
    _w["stop"].clear()
    t = threading.Thread(target=_watch_loop, args=(status_fn,), name="nrw-watcher", daemon=True)
    _w["thread"] = t
    t.start()


def stop_watcher() -> None:
    _w["stop"].set()


def sse(ev: dict) -> str:
    import json
    return f"id: {ev['seq']}\nevent: {ev['type']}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"


def now() -> float:
    return time.time()
