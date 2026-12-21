"""
EventBus: the single point through which every Event flows.

Design goal (see requirements #4/#6/#21): whatever the live terminal shows
must be exactly what gets persisted to disk, and nothing observable should
be dropped. We achieve this by having exactly one producer path — `emit()` —
which synchronously assigns a sequence number, writes the event to the JSONL
log (durable, flushed immediately), and then fans it out to any number of
live subscribers (e.g. the Rich live-UI renderer). Subscribers can't cause
events to be lost even if they crash: subscriber errors are caught and
reported as their own LOG event rather than killing the run.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from .events import Event, EventType

Subscriber = Callable[[Event], None]


class EventBus:
    def __init__(self, run_id: str, log_path: Path):
        self.run_id = run_id
        self.log_path = log_path
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = open(self.log_path, "a", encoding="utf-8")
        self._lock = threading.Lock()
        self._seq = 0
        self._subscribers: list[Subscriber] = []

    def subscribe(self, fn: Subscriber) -> None:
        self._subscribers.append(fn)

    def emit(self, type: EventType, **payload) -> Event:
        with self._lock:
            self._seq += 1
            ev = Event(type=type, run_id=self.run_id, payload=payload, seq=self._seq)
            self._fh.write(ev.to_json() + "\n")
            self._fh.flush()
        for sub in list(self._subscribers):
            try:
                sub(ev)
            except Exception as exc:  # subscriber failures must never kill the run
                # Avoid infinite recursion if the LOG emit itself fails.
                try:
                    self._emit_internal_error(sub, exc)
                except Exception:
                    pass
        return ev

    def _emit_internal_error(self, sub: Subscriber, exc: Exception) -> None:
        with self._lock:
            self._seq += 1
            ev = Event(
                type=EventType.WARNING,
                run_id=self.run_id,
                payload={"message": f"event subscriber {sub!r} raised: {exc!r}"},
                seq=self._seq,
            )
            self._fh.write(ev.to_json() + "\n")
            self._fh.flush()

    def close(self) -> None:
        with self._lock:
            if not self._fh.closed:
                self._fh.close()

    def __enter__(self) -> "EventBus":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def read_events(log_path: Path):
    """Replay a persisted run log. Used by `localbench inspect` and tests."""
    if not log_path.exists():
        return
    with open(log_path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                yield Event.from_json(line)
