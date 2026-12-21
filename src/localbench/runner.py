"""
Runner: orchestrates ONE (model, benchmark) attempt end to end —
sandbox creation, agent loop, verification, scoring, teardown, persistence.

Error containment (requirement #18): every stage is wrapped so that a
failure (Ollama down, sandbox crash, model producing garbage, an unhandled
exception anywhere in the agent loop) turns into a clearly-statused
RunResult instead of propagating and killing a multi-model/multi-benchmark
batch. The sandbox is always torn down in a `finally` block, and results are
always written even on failure, so nothing is lost (requirement #6/#19).
"""

from __future__ import annotations

import time
import traceback
from pathlib import Path

from .agent.loop import AgentLoop, AgentRunResult
from .benchmark import BenchmarkSpec
from .eventbus import EventBus
from .events import EventType
from .ollama.client import OllamaClient
from .sandbox import create_sandbox
from .sandbox.base import Sandbox
from .scoring.scorer import compute_score
from .store import ResultStore, RunMeta, RunResult, new_run_id
from .verify import VerificationResult, run_verification, stage_verify_assets


async def run_attempt(
    *,
    model: str,
    spec: BenchmarkSpec,
    client: OllamaClient,
    store: ResultStore,
    prefer_docker: bool = True,
    docker_image: str | None = None,
    live_subscriber=None,
) -> RunResult:
    run_id = new_run_id(model, spec.id)
    started_at = time.time()
    bus = EventBus(run_id=run_id, log_path=store.events_path(run_id))
    if live_subscriber is not None:
        bus.subscribe(live_subscriber)

    sandbox: Sandbox | None = None
    agent_result: AgentRunResult | None = None
    verification: VerificationResult | None = None
    status = "error"
    error_msg: str | None = None

    try:
        bus.emit(EventType.RUN_STARTED, model=model, benchmark_id=spec.id, difficulty=spec.difficulty.value)

        bus.emit(EventType.SANDBOX_CREATING, prefer_docker=prefer_docker)
        sandbox_kwargs = {"image": docker_image} if docker_image else {}
        sandbox = await create_sandbox(prefer_docker=prefer_docker, **sandbox_kwargs)

        store.write_meta(RunMeta(
            run_id=run_id, model=model, benchmark_id=spec.id, benchmark_name=spec.name,
            difficulty=spec.difficulty.value, isolation_level=sandbox.isolation_level.value,
            started_at=started_at,
        ))

        try:
            await sandbox.start(spec.setup_path)
        except Exception as exc:
            bus.emit(EventType.SANDBOX_ERROR, error=str(exc))
            raise

        bus.emit(EventType.SANDBOX_READY, isolation_level=sandbox.isolation_level.value)

        bus.emit(EventType.TASK_STARTED, benchmark_id=spec.id)
        loop = AgentLoop(
            client=client, model=model, sandbox=sandbox, bus=bus,
            max_iterations=spec.max_iterations, command_timeout_s=min(spec.timeout_s, 180.0),
        )
        agent_result = await loop.run(spec.task_prompt)
        bus.emit(EventType.TASK_FINISHED, submitted=agent_result.submitted, error=agent_result.error)

        # Snapshot the model's actual changes NOW, before staging any
        # harness-owned verify-time assets or running the verify command —
        # otherwise files the harness itself writes (verify.sh, staged
        # hidden tests) and test-run side effects (__pycache__ etc, already
        # filtered by snapshot_diff's ignore list) would be misattributed to
        # the model.
        diff = await sandbox.snapshot_diff(spec.setup_path)

        # Stage verify.sh/py and any held-out grading-only files into the
        # sandbox now, AFTER the agent has stopped, so they were never
        # visible to the model during its attempt.
        verify_script_name = spec.verify_cmd.split()[-1] if spec.verify_cmd else "verify.sh"
        await stage_verify_assets(sandbox, spec.dir, verify_script_name, spec.verify_files)

        verification = await run_verification(
            sandbox, spec.verify_cmd, timeout_s=spec.timeout_s, bus=bus, seed_dir=spec.setup_path,
            diff=diff,
        )

        bus.emit(EventType.SCORING_STARTED)
        breakdown = compute_score(spec, agent_result, verification)
        for k, v in breakdown.metrics.items():
            bus.emit(EventType.SCORING_METRIC, metric=k, value=v, weight=breakdown.weights.get(k))
        bus.emit(EventType.SCORING_FINISHED, total=breakdown.total)

        if agent_result.error == "max_iterations_exhausted":
            status = "timeout" if verification.timed_out else "failed"
        elif not agent_result.submitted and agent_result.error:
            status = "error"
        else:
            status = "passed" if verification.passed else "failed"

        finished_at = time.time()
        result = RunResult(
            run_id=run_id, model=model, benchmark_id=spec.id, difficulty=spec.difficulty.value,
            status=status, score_total=breakdown.total, score_metrics=breakdown.metrics,
            submitted=agent_result.submitted, verification_passed=verification.passed,
            tests_passed=verification.tests_passed, tests_total=verification.tests_total,
            iterations_used=agent_result.iterations_used, retries=agent_result.retries,
            tool_call_counts=agent_result.tool_call_counts,
            native_usage_totals=agent_result.native_usage_totals,
            started_at=started_at, finished_at=finished_at, duration_s=finished_at - started_at,
            error=agent_result.error, diff_summary=verification.diff,
        )
        store.write_result(result)
        bus.emit(EventType.RUN_FINISHED, status=status, score=breakdown.total)
        return result

    except Exception as exc:
        error_msg = f"{type(exc).__name__}: {exc}"
        bus.emit(EventType.RUN_CRASHED, error=error_msg, traceback=traceback.format_exc())
        finished_at = time.time()
        result = RunResult(
            run_id=run_id, model=model, benchmark_id=spec.id, difficulty=spec.difficulty.value,
            status="error", score_total=None, score_metrics={},
            submitted=bool(agent_result and agent_result.submitted),
            verification_passed=(verification.passed if verification else None),
            tests_passed=(verification.tests_passed if verification else None),
            tests_total=(verification.tests_total if verification else None),
            iterations_used=(agent_result.iterations_used if agent_result else 0),
            retries=(agent_result.retries if agent_result else 0),
            tool_call_counts=(agent_result.tool_call_counts if agent_result else {}),
            native_usage_totals=(agent_result.native_usage_totals if agent_result else {}),
            started_at=started_at, finished_at=finished_at, duration_s=finished_at - started_at,
            error=error_msg,
        )
        store.write_result(result)
        return result
    finally:
        if sandbox is not None:
            try:
                await sandbox.stop()
            except Exception as exc:
                bus.emit(EventType.SANDBOX_ERROR, error=f"teardown failed: {exc}")
        bus.close()
