"""
Live terminal UI.

Renders the same Event stream that gets persisted to events.jsonl
(requirement #21: live view and logs must stay consistent — this class
never invents information the bus didn't emit).

Layout follows the shape requested: model/benchmark/task identity, current
step, live model output, tool activity, command output, file activity, test
output, errors/retries, timing. Large output is kept usable by ring-buffering
each pane to its last N lines rather than dropping information — the full,
untruncated stream is always in events.jsonl even when the live pane below
only shows a tail (requirement #5: keep the terminal usable without hiding
important information from the durable record).
"""

from __future__ import annotations

import time
from collections import deque

from rich.console import Group
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from ..events import Event, EventType

_PANE_LINES = 14


class RingText:
    def __init__(self, maxlen: int = _PANE_LINES):
        self.lines: deque[str] = deque(maxlen=maxlen)

    def add(self, text: str) -> None:
        for line in text.splitlines() or [text]:
            self.lines.append(line)

    def render(self) -> Text:
        return Text("\n".join(self.lines) if self.lines else "(none yet)", overflow="fold")


class LiveRunView:
    """Subscribe this to an EventBus; call `.start()`/`.stop()` around the run."""

    def __init__(self, model: str, benchmark_name: str, difficulty: str):
        self.model = model
        self.benchmark_name = benchmark_name
        self.difficulty = difficulty
        self.started_at = time.time()

        self.current_step = "starting"
        self.model_output = RingText()
        self.tool_activity = RingText()
        self.command_output = RingText()
        self.file_activity = RingText()
        self.test_output = RingText()
        self.errors = RingText(maxlen=8)
        self.retries = 0
        self.iteration = 0
        self.status = "running"
        self.final_score: float | None = None

        self._live: Live | None = None

    # ---- public lifecycle -------------------------------------------------

    def start(self) -> Live:
        self._live = Live(self._render(), refresh_per_second=8, transient=False)
        self._live.start()
        return self._live

    def stop(self) -> None:
        if self._live is not None:
            self._live.update(self._render())
            self._live.stop()

    # ---- EventBus subscriber entrypoint ------------------------------------

    def __call__(self, ev: Event) -> None:
        self._handle(ev)
        if self._live is not None:
            self._live.update(self._render())

    # ---- event handling -----------------------------------------------------

    def _handle(self, ev: Event) -> None:
        p = ev.payload
        t = ev.type

        if t == EventType.SANDBOX_CREATING:
            self.current_step = "creating sandbox"
        elif t == EventType.SANDBOX_READY:
            self.current_step = f"sandbox ready ({p.get('isolation_level')})"
        elif t == EventType.TASK_STARTED:
            self.current_step = "agent working"
        elif t == EventType.LOG and "iteration" in p.get("message", ""):
            self.current_step = p["message"]
        elif t == EventType.MODEL_REQUEST_SENT:
            self.model_output.add(f"[-> model, {p.get('message_count')} msgs in context]")
        elif t == EventType.MODEL_TOKEN:
            self.model_output.add(p.get("text", ""))
        elif t == EventType.MODEL_REASONING_TOKEN:
            self.model_output.add(f"(thinking) {p.get('text', '')}")
        elif t == EventType.TOOL_CALL_REQUESTED:
            self.tool_activity.add(f"-> {p.get('tool')}({_short(p.get('arguments'))})")
        elif t == EventType.TOOL_CALL_RESULT:
            ok = "ok" if p.get("ok") else "FAIL"
            self.tool_activity.add(f"<- {p.get('tool')} [{ok}]")
        elif t == EventType.TOOL_CALL_ERROR:
            self.errors.add(f"tool error: {p.get('tool')}: {p.get('error')}")
        elif t == EventType.FILE_READ:
            mark = "" if p.get("found", True) else " (not found)"
            self.file_activity.add(f"read  {p.get('path')}{mark}")
        elif t == EventType.FILE_WRITE:
            mark = "overwrite" if p.get("overwrite") else "new"
            self.file_activity.add(f"write {p.get('path')} ({mark}, {p.get('bytes')}B)")
        elif t == EventType.FILE_DELETE:
            self.file_activity.add(f"del   {p.get('path')}")
        elif t == EventType.COMMAND_STARTED:
            self.command_output.add(f"$ {p.get('command')}")
        elif t == EventType.COMMAND_OUTPUT:
            self.command_output.add(p.get("data", ""))
        elif t == EventType.COMMAND_FINISHED:
            self.command_output.add(f"[exit {p.get('exit_code')}, {p.get('duration_s', 0):.1f}s]")
        elif t == EventType.TEST_RUN_STARTED:
            self.current_step = "running verification"
            self.test_output.add(f"$ {p.get('command')}")
        elif t == EventType.TEST_RUN_OUTPUT:
            self.test_output.add(p.get("data", ""))
        elif t == EventType.TEST_RUN_FINISHED:
            self.test_output.add(
                f"[passed={p.get('passed')} exit={p.get('exit_code')} "
                f"tests={p.get('tests_passed')}/{p.get('tests_total')}]"
            )
        elif t == EventType.MODEL_RETRY:
            self.retries += 1
            self.errors.add(f"retry #{p.get('attempt')}: {p.get('reason')}")
        elif t == EventType.MODEL_TIMEOUT:
            self.errors.add(f"model timeout after {p.get('timeout_s')}s")
        elif t == EventType.MODEL_ERROR:
            self.errors.add(f"model error ({p.get('kind')}): {p.get('error')}")
        elif t == EventType.SANDBOX_ERROR:
            self.errors.add(f"sandbox error: {p.get('error')}")
        elif t == EventType.RUN_CRASHED:
            self.status = "crashed"
            self.errors.add(f"CRASHED: {p.get('error')}")
        elif t == EventType.RUN_FINISHED:
            self.status = p.get("status", "finished")
            self.final_score = p.get("score")
        elif t == EventType.WARNING:
            self.errors.add(f"warning: {p.get('message')}")

    # ---- rendering ----------------------------------------------------------

    def _render(self):
        elapsed = time.time() - self.started_at
        header = Table.grid(expand=True)
        header.add_column(justify="left")
        header.add_column(justify="right")
        header.add_row(
            f"[bold]{self.model}[/bold]  vs  [bold]{self.benchmark_name}[/bold] "
            f"[dim]({self.difficulty})[/dim]",
            f"step: {self.current_step}   elapsed: {elapsed:.0f}s   retries: {self.retries}",
        )

        body = Table.grid(expand=True)
        body.add_column(ratio=1)
        body.add_column(ratio=1)
        body.add_row(
            Panel(self.model_output.render(), title="LIVE MODEL OUTPUT", border_style="cyan"),
            Panel(self.tool_activity.render(), title="TOOL ACTIVITY", border_style="magenta"),
        )
        body.add_row(
            Panel(self.command_output.render(), title="COMMAND OUTPUT", border_style="yellow"),
            Panel(self.file_activity.render(), title="FILE ACTIVITY", border_style="green"),
        )
        body.add_row(
            Panel(self.test_output.render(), title="TEST OUTPUT", border_style="blue"),
            Panel(self.errors.render(), title="ERRORS / RETRIES", border_style="red"),
        )

        footer_text = f"status: {self.status}"
        if self.final_score is not None:
            footer_text += f"   score: {self.final_score:.3f}"
        footer = Panel(Text(footer_text), border_style="white")

        return Group(Panel(header, border_style="bold white"), body, footer)


def _short(s, limit: int = 80) -> str:
    if s is None:
        return ""
    s = str(s)
    return s if len(s) <= limit else s[: limit - 3] + "..."
