"""
Sandbox abstraction.

A Sandbox is an isolated environment in which one benchmark attempt (one
model x one task) executes. It owns:

  * a private filesystem rooted at some workdir, seeded from the benchmark's
    `setup/` tree, and destroyed/reset between runs;
  * the ability to run shell commands inside that isolated environment and
    stream their stdout/stderr back to the caller;
  * (for container-based backends) restricted network and resource limits.

Two implementations are provided:

  * DockerSandbox (preferred): true OS-level isolation via a container.
    Blocks/limits network by default, resource-limited, disposable.
  * LocalProcessSandbox (fallback when Docker is unavailable): commands run
    as a plain subprocess chrooted-in-spirit to a temp directory via cwd.
    This is explicitly a WEAKER isolation boundary — it does not stop a
    command from reading/writing outside the temp dir, using the network,
    or affecting the host process tree. localbench surfaces this loudly
    (both in the CLI and in the run's recorded metadata) rather than
    silently pretending it is equivalent to container isolation.

Callers should treat `Sandbox.isolation_level` as ground truth about how much
protection is actually in effect for a given run.
"""

from __future__ import annotations

import abc
import enum
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator


class IsolationLevel(str, enum.Enum):
    CONTAINER = "container"       # Docker: real OS-level isolation
    PROCESS_ONLY = "process_only"  # fallback: cwd-scoped subprocess, NOT a security boundary


@dataclass
class CommandResult:
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False
    duration_s: float = 0.0


@dataclass
class OutputChunk:
    stream: str  # "stdout" | "stderr"
    data: str


class Sandbox(abc.ABC):
    isolation_level: IsolationLevel

    @abc.abstractmethod
    async def start(self, seed_dir: Path) -> None:
        """Create the sandbox and populate its workdir from seed_dir."""

    @abc.abstractmethod
    async def stop(self) -> None:
        """Destroy the sandbox and all its state."""

    @abc.abstractmethod
    async def read_file(self, rel_path: str) -> str:
        ...

    @abc.abstractmethod
    async def write_file(self, rel_path: str, content: str) -> None:
        ...

    @abc.abstractmethod
    async def delete_file(self, rel_path: str) -> None:
        ...

    @abc.abstractmethod
    async def list_dir(self, rel_path: str = ".") -> list[str]:
        ...

    @abc.abstractmethod
    async def exists(self, rel_path: str) -> bool:
        ...

    @abc.abstractmethod
    def run_command_stream(
        self, command: str, timeout_s: float
    ) -> AsyncIterator[OutputChunk]:
        """Run a shell command, yielding output chunks as they are produced.
        The final chunk stream will be followed by the caller reading
        `last_result` for the exit code once the generator is exhausted.
        """

    @property
    @abc.abstractmethod
    def last_result(self) -> CommandResult | None:
        """Result of the most recently completed run_command_stream call."""

    @abc.abstractmethod
    async def snapshot_diff(self, seed_dir: Path) -> dict:
        """Return a summary of files added/modified/deleted relative to seed_dir."""
