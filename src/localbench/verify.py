"""
Verification: after the agent stops (submitted or exhausted), we run the
benchmark's own verification command inside the SAME sandbox the model was
working in, and grade based on that outcome — never based on what the model
said in its `submit` summary (requirement #11).

Convention for verify scripts (verify.sh / verify.py, benchmark author's
choice): they must exit 0 for full pass, non-zero otherwise, and SHOULD
print a single line of the form:

    LOCALBENCH_RESULT: {"passed": true, "tests_passed": 8, "tests_total": 10, "details": "..."}

to stdout so the harness can capture structured pass/fail counts. If no such
line is present, the harness falls back to exit-code-only pass/fail, which
is still fully automatic and still never trusts model self-report — it's
just coarser-grained.

Verify-time asset staging: `spec.verify_cmd` and any files a benchmark wants
present only at grading time (e.g. held-out acceptance tests the model must
never see, so it cannot special-case them) are NOT part of `setup/` and are
therefore never visible to the agent during the attempt. This module copies
them into the sandbox itself, via the sandbox's own file-write API (so it
works identically for DockerSandbox and LocalProcessSandbox), immediately
before running verification — after the agent has already stopped.

A benchmark declares extra verify-time files in benchmark.yaml as:

    verify_files:
      - test_hidden.py   # relative to the benchmark directory root

`verify.sh` itself is always staged this way too, so benchmark authors don't
need to duplicate it into `setup/`.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .eventbus import EventBus
from .events import EventType
from .sandbox.base import Sandbox

RESULT_LINE_RE = re.compile(r"LOCALBENCH_RESULT:\s*(\{.*\})\s*$")


@dataclass
class VerificationResult:
    passed: bool
    exit_code: int
    tests_passed: int | None = None
    tests_total: int | None = None
    details: str = ""
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    diff: dict = field(default_factory=dict)


async def stage_verify_assets(sandbox: Sandbox, benchmark_dir: Path, verify_script_name: str, extra_files: list[str]) -> None:
    """Copy verify.sh/py (and any declared held-out files) into the sandbox.

    Runs strictly after the agent loop has finished, so nothing staged here
    is ever visible to the model during its attempt.
    """
    script_path = benchmark_dir / verify_script_name
    if script_path.exists():
        await sandbox.write_file(verify_script_name, script_path.read_text(encoding="utf-8"))
    for rel in extra_files:
        src = benchmark_dir / rel
        if src.exists():
            await sandbox.write_file(rel, src.read_text(encoding="utf-8"))


async def run_verification(
    sandbox: Sandbox,
    verify_cmd: str,
    timeout_s: float,
    bus: EventBus,
    seed_dir,
    diff: dict | None = None,
) -> VerificationResult:
    """`diff` should be captured BEFORE staging verify-time assets and before
    running the verify command, so that files the harness itself writes
    (verify.sh, staged hidden test files) and test-run side effects
    (__pycache__, .pytest_cache) are never misattributed to the model as
    "files it changed". If not provided, falls back to computing the diff
    at this point (post-verification), which is less accurate but still
    functional for callers that don't need the distinction.
    """
    bus.emit(EventType.TEST_RUN_STARTED, command=verify_cmd)

    stdout_parts, stderr_parts = [], []
    async for chunk in sandbox.run_command_stream(verify_cmd, timeout_s):
        bus.emit(EventType.TEST_RUN_OUTPUT, stream=chunk.stream, data=chunk.data)
        (stdout_parts if chunk.stream == "stdout" else stderr_parts).append(chunk.data)

    result = sandbox.last_result
    assert result is not None
    stdout = "".join(stdout_parts)
    stderr = "".join(stderr_parts)

    structured: dict | None = None
    for line in reversed(stdout.splitlines()):
        m = RESULT_LINE_RE.search(line.strip())
        if m:
            try:
                structured = json.loads(m.group(1))
            except json.JSONDecodeError:
                structured = None
            break

    if structured is not None:
        vr = VerificationResult(
            passed=(bool(structured.get("passed", result.exit_code == 0))
                    and result.exit_code == 0 and not result.timed_out),
            exit_code=result.exit_code,
            tests_passed=structured.get("tests_passed"),
            tests_total=structured.get("tests_total"),
            details=structured.get("details", ""),
            stdout=stdout, stderr=stderr, timed_out=result.timed_out,
        )
    else:
        vr = VerificationResult(
            passed=(result.exit_code == 0 and not result.timed_out),
            exit_code=result.exit_code,
            details="no structured LOCALBENCH_RESULT line found; graded on exit code only",
            stdout=stdout, stderr=stderr, timed_out=result.timed_out,
        )

    vr.diff = diff if diff is not None else await sandbox.snapshot_diff(seed_dir)

    bus.emit(
        EventType.TEST_RUN_FINISHED,
        passed=vr.passed, exit_code=vr.exit_code,
        tests_passed=vr.tests_passed, tests_total=vr.tests_total,
        timed_out=vr.timed_out,
    )
    return vr
