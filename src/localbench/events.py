"""
Event model for localbench.

Every observable thing that happens during a benchmark run — a model token,
a tool call, a command's stdout, a test result, a retry, a scoring decision —
is represented as one `Event`. This is the single source of truth:

  * The live terminal UI is a *renderer* of a stream of Events.
  * The persisted run log (events.jsonl) is the *same* stream, written
    to disk as it is produced.

Because both derive from the same stream, live output and post-hoc logs
cannot drift apart (requirement: live view and logs must stay consistent).

We never fabricate fields. If a value (tokens, timing, etc.) is not actually
known, the field is omitted / None rather than estimated and presented as fact.
Fields that ARE estimated/derived (as opposed to reported verbatim by Ollama)
are namespaced under `derived` in the payload so consumers can tell the
difference between "Ollama told us this" and "we computed this".
"""

from __future__ import annotations

import enum
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any


class EventType(str, enum.Enum):
    # Lifecycle
    RUN_STARTED = "run_started"
    RUN_FINISHED = "run_finished"
    RUN_ABORTED = "run_aborted"
    RUN_CRASHED = "run_crashed"

    TASK_STARTED = "task_started"
    TASK_FINISHED = "task_finished"

    # Sandbox
    SANDBOX_CREATING = "sandbox_creating"
    SANDBOX_READY = "sandbox_ready"
    SANDBOX_DESTROYED = "sandbox_destroyed"
    SANDBOX_ERROR = "sandbox_error"

    # Agent loop / model
    MODEL_REQUEST_SENT = "model_request_sent"
    MODEL_TOKEN = "model_token"                # incremental streamed text
    MODEL_REASONING_TOKEN = "model_reasoning_token"  # if model exposes thinking
    MODEL_MESSAGE_COMPLETE = "model_message_complete"
    MODEL_ERROR = "model_error"
    MODEL_RETRY = "model_retry"
    MODEL_TIMEOUT = "model_timeout"

    # Tool use
    TOOL_CALL_REQUESTED = "tool_call_requested"
    TOOL_CALL_RESULT = "tool_call_result"
    TOOL_CALL_ERROR = "tool_call_error"

    # Filesystem activity (as observed inside the sandbox)
    FILE_READ = "file_read"
    FILE_WRITE = "file_write"
    FILE_DELETE = "file_delete"

    # Command execution
    COMMAND_STARTED = "command_started"
    COMMAND_OUTPUT = "command_output"          # streamed stdout/stderr chunk
    COMMAND_FINISHED = "command_finished"

    # Testing / verification
    TEST_RUN_STARTED = "test_run_started"
    TEST_RUN_OUTPUT = "test_run_output"
    TEST_RUN_FINISHED = "test_run_finished"

    # Scoring
    SCORING_STARTED = "scoring_started"
    SCORING_METRIC = "scoring_metric"
    SCORING_FINISHED = "scoring_finished"

    # Generic
    LOG = "log"
    WARNING = "warning"
    ERROR = "error"


@dataclass
class Event:
    type: EventType
    run_id: str
    payload: dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)
    seq: int = 0
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def to_json(self) -> str:
        d = {
            "id": self.id,
            "seq": self.seq,
            "ts": self.ts,
            "run_id": self.run_id,
            "type": self.type.value,
            "payload": self.payload,
        }
        return json.dumps(d, ensure_ascii=False, default=str)

    @staticmethod
    def from_json(line: str) -> "Event":
        d = json.loads(line)
        return Event(
            type=EventType(d["type"]),
            run_id=d["run_id"],
            payload=d.get("payload", {}),
            ts=d["ts"],
            seq=d.get("seq", 0),
            id=d.get("id", uuid.uuid4().hex[:12]),
        )
