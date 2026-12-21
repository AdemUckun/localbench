import asyncio
from pathlib import Path

import pytest

from localbench.agent.loop import AgentLoop
from localbench.eventbus import EventBus
from localbench.ollama.client import ChatChunk, OllamaConnectionError
from localbench.sandbox.local_sandbox import LocalProcessSandbox


@pytest.fixture
async def sandbox(tmp_path):
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / "f.txt").write_text("hello")
    sbx = LocalProcessSandbox()
    await sbx.start(seed)
    yield sbx
    await sbx.stop()


@pytest.fixture
def bus(tmp_path):
    b = EventBus(run_id="test-run", log_path=tmp_path / "events.jsonl")
    yield b
    b.close()


class FlakyThenSubmitClient:
    """Fails twice with a connection error, then succeeds and submits."""

    def __init__(self, failures_before_success: int):
        self.failures_before_success = failures_before_success
        self.calls = 0

    async def chat_stream(self, model, messages, tools=None, options=None):
        self.calls += 1
        if self.calls <= self.failures_before_success:
            raise OllamaConnectionError("simulated transient failure")
            yield  # pragma: no cover
        yield ChatChunk(
            role="assistant",
            tool_calls=[{"function": {"name": "submit", "arguments": '{"summary": "done"}'}}],
            done=True,
        )


class SlowClient:
    async def chat_stream(self, model, messages, tools=None, options=None):
        await asyncio.sleep(5)
        yield ChatChunk(role="assistant", content_delta="too slow", done=True)  # pragma: no cover


async def test_retries_are_correctly_counted_on_transient_failures(sandbox, bus):
    """Regression test: AgentRunResult.retries must reflect actual retry
    attempts made by _call_model_with_retry, not stay stuck at 0. This
    matters because scoring's efficiency/autonomy metrics depend on it."""
    client = FlakyThenSubmitClient(failures_before_success=2)
    loop = AgentLoop(
        client=client, model="flaky-model", sandbox=sandbox, bus=bus,
        max_iterations=3, max_retries=3, model_call_timeout_s=5,
    )
    result = await loop.run("do the task")
    assert result.submitted is True
    assert result.retries == 2


async def test_zero_retries_when_model_succeeds_first_try(sandbox, bus):
    client = FlakyThenSubmitClient(failures_before_success=0)
    loop = AgentLoop(
        client=client, model="reliable-model", sandbox=sandbox, bus=bus,
        max_iterations=3, max_retries=3, model_call_timeout_s=5,
    )
    result = await loop.run("do the task")
    assert result.submitted is True
    assert result.retries == 0


async def test_exhausting_all_retries_reports_error_and_correct_count(sandbox, bus):
    client = FlakyThenSubmitClient(failures_before_success=100)  # never succeeds
    loop = AgentLoop(
        client=client, model="always-fails", sandbox=sandbox, bus=bus,
        max_iterations=2, max_retries=2, model_call_timeout_s=5,
    )
    result = await loop.run("do the task")
    assert result.submitted is False
    assert result.error is not None
    assert result.retries == 2  # max_retries attempts made before giving up


async def test_model_call_timeout_aborts_promptly_without_hanging(sandbox, bus):
    loop = AgentLoop(
        client=SlowClient(), model="slow-model", sandbox=sandbox, bus=bus,
        max_iterations=1, max_retries=0, model_call_timeout_s=0.2,
    )
    result = await asyncio.wait_for(loop.run("do the task"), timeout=2.0)
    assert result.submitted is False
    assert "timed out" in (result.error or "")


async def test_no_tool_calls_nudges_model_instead_of_ending_attempt(sandbox, bus):
    class PlainTextThenSubmitClient:
        def __init__(self):
            self.calls = 0

        async def chat_stream(self, model, messages, tools=None, options=None):
            self.calls += 1
            if self.calls == 1:
                yield ChatChunk(role="assistant", content_delta="Let me think about this.", done=True)
            else:
                yield ChatChunk(
                    role="assistant",
                    tool_calls=[{"function": {"name": "submit", "arguments": '{"summary": "done"}'}}],
                    done=True,
                )

    loop = AgentLoop(
        client=PlainTextThenSubmitClient(), model="chatty-model", sandbox=sandbox, bus=bus,
        max_iterations=5, max_retries=1, model_call_timeout_s=5,
    )
    result = await loop.run("do the task")
    assert result.submitted is True
    assert result.iterations_used == 2


async def test_max_iterations_exhausted_without_submit(sandbox, bus):
    class NeverSubmitsClient:
        async def chat_stream(self, model, messages, tools=None, options=None):
            yield ChatChunk(
                role="assistant",
                tool_calls=[{"function": {"name": "list_dir", "arguments": "{}"}}],
                done=True,
            )

    loop = AgentLoop(
        client=NeverSubmitsClient(), model="stuck-model", sandbox=sandbox, bus=bus,
        max_iterations=3, max_retries=0, model_call_timeout_s=5,
    )
    result = await loop.run("do the task")
    assert result.submitted is False
    assert result.error == "max_iterations_exhausted"
    assert result.iterations_used == 3


async def test_native_usage_accumulates_across_iterations(sandbox, bus):
    class UsageReportingClient:
        def __init__(self):
            self.calls = 0

        async def chat_stream(self, model, messages, tools=None, options=None):
            self.calls += 1
            if self.calls < 2:
                yield ChatChunk(
                    role="assistant",
                    tool_calls=[{"function": {"name": "list_dir", "arguments": "{}"}}],
                    done=True,
                    native_usage={"eval_count": 100, "prompt_eval_count": 50},
                )
            else:
                yield ChatChunk(
                    role="assistant",
                    tool_calls=[{"function": {"name": "submit", "arguments": '{"summary": "done"}'}}],
                    done=True,
                    native_usage={"eval_count": 200, "prompt_eval_count": 30},
                )

    loop = AgentLoop(
        client=UsageReportingClient(), model="usage-model", sandbox=sandbox, bus=bus,
        max_iterations=5, max_retries=0, model_call_timeout_s=5,
    )
    result = await loop.run("do the task")
    assert result.native_usage_totals["eval_count"] == 300
    assert result.native_usage_totals["prompt_eval_count"] == 80


async def test_no_native_usage_reported_leaves_totals_empty(sandbox, bus):
    class NoUsageClient:
        async def chat_stream(self, model, messages, tools=None, options=None):
            yield ChatChunk(
                role="assistant",
                tool_calls=[{"function": {"name": "submit", "arguments": '{"summary": "done"}'}}],
                done=True,
                native_usage=None,
            )

    loop = AgentLoop(
        client=NoUsageClient(), model="no-usage-model", sandbox=sandbox, bus=bus,
        max_iterations=3, max_retries=0, model_call_timeout_s=5,
    )
    result = await loop.run("do the task")
    # Must be empty, not fabricated as zero.
    assert result.native_usage_totals == {}


async def test_incomplete_model_stream_cannot_submit(sandbox, bus):
    class TruncatedClient:
        async def chat_stream(self, model, messages, tools=None, options=None):
            yield ChatChunk(
                role="assistant",
                tool_calls=[{"function": {"name": "submit", "arguments": '{"summary": "done"}'}}],
                done=False,
            )

    loop = AgentLoop(
        client=TruncatedClient(), model="truncated", sandbox=sandbox, bus=bus,
        max_iterations=1, max_retries=0,
    )
    result = await loop.run("do the task")
    assert result.submitted is False
    assert result.error is not None
