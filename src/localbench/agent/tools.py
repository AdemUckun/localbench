"""
Tool schema exposed to the model, and the executor that actually performs
each tool call against a Sandbox, emitting Events for every filesystem and
command action along the way (requirement #4: file read/write/delete,
command start/output/finish must all be observable live and logged).

Tools are intentionally minimal and generic — read/write/delete/list a file,
run a shell command, run the benchmark's test command, and submit. This
covers essentially any real coding-agent workflow (explore -> edit -> run
-> observe -> fix -> retry -> submit) without baking in per-benchmark
special cases, keeping the runner benchmark-agnostic (requirement #23).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from ..eventbus import EventBus
from ..events import EventType
from ..sandbox.base import Sandbox

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read the full contents of a text file in the project.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path relative to project root."}
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create or overwrite a text file with the given content.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path relative to project root."},
                    "content": {"type": "string", "description": "Full new file content."},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_file",
            "description": "Delete a file or directory in the project.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path relative to project root."}
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "List files and directories, recursively, under a path (default: project root).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path relative to project root.", "default": "."}
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": (
                "Run a shell command inside the project's isolated sandbox "
                "(e.g. to run tests, install deps, inspect code with grep, etc.). "
                "Returns stdout, stderr and exit code."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Shell command to execute."}
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit",
            "description": (
                "Call this when you believe the task is complete and you want it "
                "graded. Provide a brief summary of what you changed and why."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "summary": {"type": "string", "description": "Summary of the work done."}
                },
                "required": ["summary"],
            },
        },
    },
]


@dataclass
class ToolCallOutcome:
    name: str
    ok: bool
    result: str
    is_submit: bool = False
    submit_summary: str | None = None


class ToolExecutor:
    """Executes a single tool call against a sandbox, emitting events."""

    MAX_RESULT_CHARS = 20_000  # keep runaway command output from blowing up context/logs

    def __init__(self, sandbox: Sandbox, bus: EventBus):
        self.sandbox = sandbox
        self.bus = bus

    async def execute(self, tool_name: str, raw_args: str, command_timeout_s: float) -> ToolCallOutcome:
        try:
            args = json.loads(raw_args) if raw_args else {}
        except json.JSONDecodeError as exc:
            msg = f"invalid tool arguments JSON: {exc}"
            self.bus.emit(EventType.TOOL_CALL_ERROR, tool=tool_name, error=msg, raw_args=raw_args)
            return ToolCallOutcome(name=tool_name, ok=False, result=msg)

        try:
            if tool_name == "read_file":
                return await self._read_file(args)
            elif tool_name == "write_file":
                return await self._write_file(args)
            elif tool_name == "delete_file":
                return await self._delete_file(args)
            elif tool_name == "list_dir":
                return await self._list_dir(args)
            elif tool_name == "run_command":
                return await self._run_command(args, command_timeout_s)
            elif tool_name == "submit":
                summary = args.get("summary", "")
                return ToolCallOutcome(
                    name=tool_name, ok=True, result="Submission received.",
                    is_submit=True, submit_summary=summary,
                )
            else:
                msg = f"unknown tool: {tool_name}"
                self.bus.emit(EventType.TOOL_CALL_ERROR, tool=tool_name, error=msg)
                return ToolCallOutcome(name=tool_name, ok=False, result=msg)
        except Exception as exc:
            msg = f"{type(exc).__name__}: {exc}"
            self.bus.emit(EventType.TOOL_CALL_ERROR, tool=tool_name, error=msg, args=args)
            return ToolCallOutcome(name=tool_name, ok=False, result=f"Error: {msg}")

    def _truncate(self, s: str) -> str:
        if len(s) <= self.MAX_RESULT_CHARS:
            return s
        head = s[: self.MAX_RESULT_CHARS // 2]
        tail = s[-self.MAX_RESULT_CHARS // 2:]
        return f"{head}\n...[truncated {len(s) - self.MAX_RESULT_CHARS} chars]...\n{tail}"

    async def _read_file(self, args) -> ToolCallOutcome:
        path = args["path"]
        if not await self.sandbox.exists(path):
            result = f"File not found: {path}"
            self.bus.emit(EventType.FILE_READ, path=path, found=False)
            return ToolCallOutcome(name="read_file", ok=False, result=result)
        content = await self.sandbox.read_file(path)
        self.bus.emit(EventType.FILE_READ, path=path, found=True, bytes=len(content))
        return ToolCallOutcome(name="read_file", ok=True, result=self._truncate(content))

    async def _write_file(self, args) -> ToolCallOutcome:
        path, content = args["path"], args["content"]
        existed = await self.sandbox.exists(path)
        await self.sandbox.write_file(path, content)
        self.bus.emit(EventType.FILE_WRITE, path=path, bytes=len(content), overwrite=existed)
        return ToolCallOutcome(name="write_file", ok=True, result=f"Wrote {len(content)} bytes to {path}")

    async def _delete_file(self, args) -> ToolCallOutcome:
        path = args["path"]
        existed = await self.sandbox.exists(path)
        await self.sandbox.delete_file(path)
        self.bus.emit(EventType.FILE_DELETE, path=path, existed=existed)
        return ToolCallOutcome(name="delete_file", ok=True, result=f"Deleted {path}" if existed else f"{path} did not exist")

    async def _list_dir(self, args) -> ToolCallOutcome:
        path = args.get("path", ".")
        entries = await self.sandbox.list_dir(path)
        result = "\n".join(entries) if entries else "(empty)"
        return ToolCallOutcome(name="list_dir", ok=True, result=self._truncate(result))

    async def _run_command(self, args, timeout_s: float) -> ToolCallOutcome:
        command = args["command"]
        self.bus.emit(EventType.COMMAND_STARTED, command=command, timeout_s=timeout_s)
        async for chunk in self.sandbox.run_command_stream(command, timeout_s):
            self.bus.emit(EventType.COMMAND_OUTPUT, stream=chunk.stream, data=chunk.data)
        result = self.sandbox.last_result
        assert result is not None
        self.bus.emit(
            EventType.COMMAND_FINISHED,
            command=command,
            exit_code=result.exit_code,
            timed_out=result.timed_out,
            duration_s=result.duration_s,
        )
        text = f"[exit code: {result.exit_code}{' (TIMED OUT)' if result.timed_out else ''}]\n"
        text += f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        return ToolCallOutcome(name="run_command", ok=(result.exit_code == 0), result=self._truncate(text))
