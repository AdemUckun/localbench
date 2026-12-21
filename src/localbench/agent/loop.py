"""
The agent loop: drives one (model, benchmark) attempt from start to submit
or exhaustion, using Ollama's native tool-calling.

This is deliberately model-agnostic (requirement #23): every model receives
the same system prompt, the same tool schema, and the same iteration/timeout
budget. Differences in how well a model uses tools are exactly what the
benchmark is trying to measure — the harness must not special-case any model
family.

Every meaningful step (model request sent, streamed tokens, tool calls and
their results, retries, timeouts) is emitted onto the EventBus so the live
UI and the persisted log see the same thing (requirements #4/#6/#21).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from ..eventbus import EventBus
from ..events import EventType
from ..ollama.client import OllamaClient, OllamaConnectionError, OllamaError
from ..sandbox.base import Sandbox
from .tools import TOOL_SCHEMAS, ToolExecutor

SYSTEM_PROMPT = """\
You are an autonomous coding agent working inside an isolated project sandbox.
You have tools to explore the project, read and edit files, run shell commands
(including tests), and submit your work when done.

Work the way a careful senior engineer would:
1. Explore the project structure and read relevant files before changing anything.
2. Form a plan based on what the code actually does, not assumptions.
3. Make focused changes.
4. Run the project's tests (and any other relevant commands) to check your work.
5. If something fails, diagnose the real cause and fix it — don't guess repeatedly.
6. When you are confident the task is complete and verified, call `submit` with
   a summary of what you changed.

You must actually verify your work using the tools available (e.g. running
tests) before submitting. Do not submit based on assumption alone.
"""


@dataclass
class AgentRunResult:
    submitted: bool
    submit_summary: str | None
    iterations_used: int
    tool_call_counts: dict[str, int] = field(default_factory=dict)
    retries: int = 0
    timed_out: bool = False
    error: str | None = None
    native_usage_totals: dict[str, int] = field(default_factory=dict)  # only fields Ollama actually reported


class AgentLoop:
    def __init__(
        self,
        client: OllamaClient,
        model: str,
        sandbox: Sandbox,
        bus: EventBus,
        max_iterations: int = 30,
        command_timeout_s: float = 120.0,
        model_call_timeout_s: float = 300.0,
        max_retries: int = 2,
    ):
        self.client = client
        self.model = model
        self.sandbox = sandbox
        self.bus = bus
        self.max_iterations = max_iterations
        self.command_timeout_s = command_timeout_s
        self.model_call_timeout_s = model_call_timeout_s
        self.max_retries = max_retries
        self.executor = ToolExecutor(sandbox, bus)

    async def run(self, task_prompt: str) -> AgentRunResult:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": task_prompt},
        ]

        tool_counts: dict[str, int] = {}
        usage_totals: dict[str, int] = {}
        retries = 0

        for iteration in range(1, self.max_iterations + 1):
            self.bus.emit(EventType.LOG, message=f"iteration {iteration}/{self.max_iterations}")

            assistant_msg, err, attempts_used = await self._call_model_with_retry(messages)
            retries += attempts_used
            if err is not None:
                return AgentRunResult(
                    submitted=False, submit_summary=None, iterations_used=iteration,
                    tool_call_counts=tool_counts, retries=retries, error=err,
                    native_usage_totals=usage_totals,
                )

            for k, v in (assistant_msg.get("_native_usage") or {}).items():
                if isinstance(v, (int, float)):
                    usage_totals[k] = usage_totals.get(k, 0) + v

            clean_msg = {k: v for k, v in assistant_msg.items() if not k.startswith("_")}
            messages.append(clean_msg)

            tool_calls = assistant_msg.get("tool_calls") or []
            if not tool_calls:
                # Model responded with plain text and no tool call — nudge once,
                # rather than silently ending the attempt.
                messages.append({
                    "role": "user",
                    "content": (
                        "Please continue using tools to make progress, or call "
                        "`submit` if you believe the task is complete."
                    ),
                })
                continue

            submitted_result: AgentRunResult | None = None
            tool_results_msgs = []
            for call in tool_calls:
                fn = call.get("function", {})
                name = fn.get("name", "")
                raw_args = fn.get("arguments", "")
                if isinstance(raw_args, dict):
                    import json as _json
                    raw_args = _json.dumps(raw_args)

                tool_counts[name] = tool_counts.get(name, 0) + 1
                self.bus.emit(EventType.TOOL_CALL_REQUESTED, tool=name, arguments=raw_args)

                outcome = await self.executor.execute(name, raw_args, self.command_timeout_s)
                self.bus.emit(EventType.TOOL_CALL_RESULT, tool=name, ok=outcome.ok, result=outcome.result)

                tool_results_msgs.append({
                    "role": "tool",
                    "content": outcome.result,
                })

                if outcome.is_submit:
                    submitted_result = AgentRunResult(
                        submitted=True,
                        submit_summary=outcome.submit_summary,
                        iterations_used=iteration,
                        tool_call_counts=tool_counts,
                        retries=retries,
                        native_usage_totals=usage_totals,
                    )

            messages.extend(tool_results_msgs)

            if submitted_result is not None:
                return submitted_result

        return AgentRunResult(
            submitted=False, submit_summary=None, iterations_used=self.max_iterations,
            tool_call_counts=tool_counts, retries=retries,
            error="max_iterations_exhausted", native_usage_totals=usage_totals,
        )

    async def _call_model_with_retry(self, messages: list[dict[str, Any]]) -> tuple[dict | None, str | None, int]:
        last_err = None
        attempts_used = 0
        for attempt in range(self.max_retries + 1):
            if attempt > 0:
                attempts_used += 1
                self.bus.emit(EventType.MODEL_RETRY, attempt=attempt, reason=last_err)
            try:
                msg = await asyncio.wait_for(
                    self._call_model_once(messages), timeout=self.model_call_timeout_s
                )
                return msg, None, attempts_used
            except asyncio.TimeoutError:
                last_err = f"model call timed out after {self.model_call_timeout_s}s"
                self.bus.emit(EventType.MODEL_TIMEOUT, timeout_s=self.model_call_timeout_s)
            except OllamaConnectionError as exc:
                last_err = str(exc)
                self.bus.emit(EventType.MODEL_ERROR, error=last_err, kind="connection")
            except OllamaError as exc:
                last_err = str(exc)
                self.bus.emit(EventType.MODEL_ERROR, error=last_err, kind="api")
        return None, last_err, attempts_used

    async def _call_model_once(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        self.bus.emit(EventType.MODEL_REQUEST_SENT, model=self.model, message_count=len(messages))

        content_parts: list[str] = []
        thinking_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        native_usage: dict[str, Any] | None = None
        role = "assistant"
        completed = False

        async for chunk in self.client.chat_stream(self.model, messages, tools=TOOL_SCHEMAS):
            if chunk.role:
                role = chunk.role
            if chunk.content_delta:
                content_parts.append(chunk.content_delta)
                self.bus.emit(EventType.MODEL_TOKEN, text=chunk.content_delta)
            if chunk.thinking_delta:
                thinking_parts.append(chunk.thinking_delta)
                self.bus.emit(EventType.MODEL_REASONING_TOKEN, text=chunk.thinking_delta)
            if chunk.tool_calls:
                tool_calls.extend(chunk.tool_calls)
            if chunk.done:
                completed = True
                native_usage = chunk.native_usage

        if not completed:
            raise OllamaError("model stream ended before completion")

        full_content = "".join(content_parts)
        self.bus.emit(
            EventType.MODEL_MESSAGE_COMPLETE,
            content_preview=full_content[:2000],
            tool_call_count=len(tool_calls),
            native_usage=native_usage,
        )

        msg: dict[str, Any] = {"role": role, "content": full_content}
        if tool_calls:
            msg["tool_calls"] = tool_calls
        if native_usage:
            msg["_native_usage"] = native_usage
        return msg
