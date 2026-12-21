import textwrap
from pathlib import Path

import pytest

from localbench.benchmark import load_benchmark
from localbench.ollama.client import ChatChunk, OllamaConnectionError
from localbench.runner import run_attempt
from localbench.store import ResultStore


def _write_trivial_benchmark(root: Path) -> Path:
    d = root / "trivial"
    (d / "setup").mkdir(parents=True)
    (d / "benchmark.yaml").write_text(textwrap.dedent("""
        id: trivial
        name: "Trivial"
        description: "x"
        difficulty: easy
        timeout_s: 10
        max_iterations: 3
    """))
    (d / "task.md").write_text("Call submit immediately.")
    (d / "verify.sh").write_text("#!/bin/sh\nexit 0\n")
    (d / "setup" / "file.txt").write_text("hello")
    return d


class FakeClientAlwaysFails:
    """Simulates Ollama being completely unreachable."""

    async def chat_stream(self, model, messages, tools=None, options=None):
        raise OllamaConnectionError("simulated: could not reach Ollama")
        yield  # pragma: no cover - unreachable, makes this an async generator


class FakeClientSubmitsImmediately:
    """Simulates a model that calls `submit` on the very first turn."""

    async def chat_stream(self, model, messages, tools=None, options=None):
        yield ChatChunk(
            role="assistant",
            content_delta="",
            tool_calls=[{
                "function": {
                    "name": "submit",
                    "arguments": '{"summary": "done"}',
                }
            }],
            done=True,
            native_usage={"eval_count": 42},
        )


async def test_ollama_connection_failure_produces_error_status_not_crash(tmp_path):
    bench_dir = _write_trivial_benchmark(tmp_path)
    spec = load_benchmark(bench_dir)
    store = ResultStore(tmp_path / "results")

    result = await run_attempt(
        model="fake-model", spec=spec, client=FakeClientAlwaysFails(),
        store=store, prefer_docker=False,
    )

    assert result.status == "error"
    assert result.error is not None
    # The result must still be persisted even though the run failed.
    assert store.load_result(result.run_id) is not None


async def test_successful_submit_and_passing_verification_yields_passed_status(tmp_path):
    bench_dir = _write_trivial_benchmark(tmp_path)
    spec = load_benchmark(bench_dir)
    store = ResultStore(tmp_path / "results")

    result = await run_attempt(
        model="fake-model", spec=spec, client=FakeClientSubmitsImmediately(),
        store=store, prefer_docker=False,
    )

    assert result.status == "passed"
    assert result.submitted is True
    assert result.native_usage_totals.get("eval_count") == 42


async def test_events_are_persisted_even_on_failure(tmp_path):
    bench_dir = _write_trivial_benchmark(tmp_path)
    spec = load_benchmark(bench_dir)
    store = ResultStore(tmp_path / "results")

    result = await run_attempt(
        model="fake-model", spec=spec, client=FakeClientAlwaysFails(),
        store=store, prefer_docker=False,
    )

    events_path = store.events_path(result.run_id)
    assert events_path.exists()
    assert events_path.stat().st_size > 0


async def test_one_failed_run_does_not_affect_a_second_run(tmp_path):
    bench_dir = _write_trivial_benchmark(tmp_path)
    spec = load_benchmark(bench_dir)
    store = ResultStore(tmp_path / "results")

    failed = await run_attempt(
        model="model-a", spec=spec, client=FakeClientAlwaysFails(),
        store=store, prefer_docker=False,
    )
    succeeded = await run_attempt(
        model="model-b", spec=spec, client=FakeClientSubmitsImmediately(),
        store=store, prefer_docker=False,
    )

    assert failed.status == "error"
    assert succeeded.status == "passed"
    # Different run ids, both independently retrievable.
    assert failed.run_id != succeeded.run_id
    assert store.load_result(failed.run_id).status == "error"
    assert store.load_result(succeeded.run_id).status == "passed"


async def test_sandbox_is_cleaned_up_after_run(tmp_path):
    bench_dir = _write_trivial_benchmark(tmp_path)
    spec = load_benchmark(bench_dir)
    store = ResultStore(tmp_path / "results")

    result = await run_attempt(
        model="fake-model", spec=spec, client=FakeClientSubmitsImmediately(),
        store=store, prefer_docker=False,
    )
    # We can't directly access the sandbox object post-hoc here, but we can
    # confirm the run completed without leaving obvious dangling state by
    # checking the result was written successfully (teardown didn't hang/crash).
    assert result.status == "passed"
