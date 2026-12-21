"""
Benchmark definition & discovery.

A benchmark is a self-contained directory:

    my_benchmark/
      benchmark.yaml   <- manifest (metadata, difficulty, timeouts, scoring weights)
      setup/           <- initial repository state seeded into the sandbox
      verify.sh        <- (or verify.py) run inside the sandbox AFTER the model
                          is done; must be deterministic and must not depend
                          on the model's own claims of success
      task.md          <- the natural-language task prompt shown to the model

Adding a new benchmark = adding a new directory under a benchmarks root.
Nothing in the runner needs to change (requirement #16/#17): discovery is a
directory scan, and everything benchmark-specific (task, tests, grading,
difficulty, required tools) lives inside that directory.

localbench ships a `benchmarks/` root with built-in tasks, but any directory
passed via --benchmarks-dir is scanned the same way, so users can maintain
their own private benchmark suites without touching this package at all.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


class Difficulty(str, enum.Enum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"
    EXPERT = "expert"


DEFAULT_SCORING_WEIGHTS = {
    "task_success": 0.40,
    "test_pass_rate": 0.25,
    "no_regressions": 0.15,
    "instruction_adherence": 0.05,
    "efficiency": 0.05,
    "code_quality": 0.05,
    "autonomy": 0.05,
}


@dataclass
class BenchmarkSpec:
    id: str                      # directory name; stable identifier
    name: str
    description: str
    difficulty: Difficulty
    dir: Path
    task_file: str = "task.md"
    setup_dir: str = "setup"
    verify_cmd: str = "bash verify.sh"
    verify_files: list[str] = field(default_factory=list)  # extra files staged only at grading time
    timeout_s: float = 600.0
    max_iterations: int = 30
    allowed_commands: list[str] | None = None  # None = unrestricted within sandbox
    required_tools: list[str] = field(default_factory=lambda: [
        "read_file", "write_file", "list_dir", "run_command", "submit",
    ])
    scoring_weights: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_SCORING_WEIGHTS))
    tags: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def task_prompt(self) -> str:
        p = self.dir / self.task_file
        return p.read_text(encoding="utf-8")

    @property
    def setup_path(self) -> Path:
        return self.dir / self.setup_dir

    @property
    def verify_path(self) -> Path:
        # verify script lives at the benchmark root, executed with sandbox cwd
        return self.dir


def load_benchmark(dir_path: Path) -> BenchmarkSpec:
    manifest_path = dir_path / "benchmark.yaml"
    if not manifest_path.exists():
        raise FileNotFoundError(f"no benchmark.yaml in {dir_path}")
    data = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}

    weights = dict(DEFAULT_SCORING_WEIGHTS)
    weights.update(data.get("scoring_weights", {}) or {})

    return BenchmarkSpec(
        id=data.get("id", dir_path.name),
        name=data.get("name", dir_path.name),
        description=data.get("description", ""),
        difficulty=Difficulty(data.get("difficulty", "medium")),
        dir=dir_path,
        task_file=data.get("task_file", "task.md"),
        setup_dir=data.get("setup_dir", "setup"),
        verify_cmd=data.get("verify_cmd", "bash verify.sh"),
        verify_files=data.get("verify_files", []),
        timeout_s=float(data.get("timeout_s", 600.0)),
        max_iterations=int(data.get("max_iterations", 30)),
        allowed_commands=data.get("allowed_commands"),
        required_tools=data.get("required_tools", [
            "read_file", "write_file", "list_dir", "run_command", "submit",
        ]),
        scoring_weights=weights,
        tags=data.get("tags", []),
        raw=data,
    )


def discover_benchmarks(*roots: Path) -> list[BenchmarkSpec]:
    """Scan one or more directories for benchmark subdirectories.

    A subdirectory is a benchmark iff it contains a `benchmark.yaml`.
    Directories that fail to parse are skipped with the error attached
    to their entry rather than crashing discovery for everything else
    (requirement #18: one bad benchmark must not break the others).
    """
    specs: list[BenchmarkSpec] = []
    seen_ids: set[str] = set()
    for root in roots:
        if not root.exists():
            continue
        for child in sorted(root.iterdir()):
            if not child.is_dir():
                continue
            manifest = child / "benchmark.yaml"
            if not manifest.exists():
                continue
            try:
                spec = load_benchmark(child)
            except Exception as exc:
                # Represent broken benchmarks visibly rather than silently dropping them.
                specs.append(
                    BenchmarkSpec(
                        id=f"{child.name} (BROKEN)",
                        name=child.name,
                        description=f"Failed to load: {exc}",
                        difficulty=Difficulty.MEDIUM,
                        dir=child,
                        raw={"error": str(exc)},
                    )
                )
                continue
            if spec.id in seen_ids:
                raise ValueError(f"duplicate benchmark id: {spec.id!r} (in {child})")
            seen_ids.add(spec.id)
            specs.append(spec)
    return specs
