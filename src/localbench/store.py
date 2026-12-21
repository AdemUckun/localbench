"""
Result storage.

Plain files on disk, no database (requirement #26: don't add infrastructure
this project doesn't need). Layout:

    <results_root>/
      runs/
        <run_id>/
          events.jsonl     <- full raw event stream (requirement #6)
          result.json      <- structured final result (requirement #22)
          meta.json        <- run identity: model, benchmark id/version,
                              sandbox isolation level, timestamps, git-style
                              config hash, so runs are comparable/reproducible
                              (requirement #14)

Every run gets a unique run_id. Nothing is ever overwritten in place, so
historical runs remain inspectable and comparable (requirement #15).
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


def new_run_id(model: str, benchmark_id: str) -> str:
    ts = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    safe_model = model.replace("/", "_").replace(":", "-")
    return f"{ts}-{safe_model}-{benchmark_id}-{uuid.uuid4().hex[:6]}"


@dataclass
class RunMeta:
    run_id: str
    model: str
    benchmark_id: str
    benchmark_name: str
    difficulty: str
    isolation_level: str
    started_at: float
    localbench_version: str = "0.1.0"
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class RunResult:
    run_id: str
    model: str
    benchmark_id: str
    difficulty: str
    status: str  # "passed" | "failed" | "error" | "timeout" | "interrupted"
    score_total: float | None
    score_metrics: dict[str, float]
    submitted: bool
    verification_passed: bool | None
    tests_passed: int | None
    tests_total: int | None
    iterations_used: int
    retries: int
    tool_call_counts: dict[str, int]
    native_usage_totals: dict[str, int]
    started_at: float
    finished_at: float
    duration_s: float
    error: str | None = None
    diff_summary: dict[str, Any] = field(default_factory=dict)


class ResultStore:
    def __init__(self, root: Path):
        self.root = root
        self.runs_dir = root / "runs"
        self.runs_dir.mkdir(parents=True, exist_ok=True)

    def run_dir(self, run_id: str) -> Path:
        d = self.runs_dir / run_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def events_path(self, run_id: str) -> Path:
        return self.run_dir(run_id) / "events.jsonl"

    def write_meta(self, meta: RunMeta) -> None:
        p = self.run_dir(meta.run_id) / "meta.json"
        p.write_text(json.dumps(asdict(meta), indent=2), encoding="utf-8")

    def write_result(self, result: RunResult) -> None:
        p = self.run_dir(result.run_id) / "result.json"
        p.write_text(json.dumps(asdict(result), indent=2), encoding="utf-8")

    def mark_interrupted(self, run_id: str) -> None:
        """Best-effort marker written if the process is killed mid-run, so a
        later `localbench inspect` shows the run as incomplete rather than
        silently missing (requirement #19)."""
        p = self.run_dir(run_id) / "INTERRUPTED"
        p.write_text(str(time.time()), encoding="utf-8")

    def list_runs(self) -> list[str]:
        return sorted(
            (p.name for p in self.runs_dir.iterdir() if p.is_dir()),
            reverse=True,
        )

    def load_result(self, run_id: str) -> RunResult | None:
        p = self.runs_dir / run_id / "result.json"
        if not p.exists():
            return None
        data = json.loads(p.read_text(encoding="utf-8"))
        return RunResult(**data)

    def load_meta(self, run_id: str) -> RunMeta | None:
        p = self.runs_dir / run_id / "meta.json"
        if not p.exists():
            return None
        data = json.loads(p.read_text(encoding="utf-8"))
        return RunMeta(**data)

    def is_interrupted(self, run_id: str) -> bool:
        return (self.runs_dir / run_id / "INTERRUPTED").exists()
