"""
DockerSandbox: real OS-level isolation for one benchmark attempt.

Each instance gets its own container, its own bind-mounted (copied, not
shared) workdir, no network by default, and CPU/memory/pids limits. The
container is torn down and, unless the user asked to keep it for debugging,
its scratch directory is deleted at the end of the run — so the next
attempt (same or different model) always starts from an identical, clean
copy of the benchmark's `setup/` tree (requirement #7/#28: no cross-run
contamination).

We shell out to the `docker` CLI rather than depend on the docker Python SDK,
to keep the dependency surface small (requirement #26) — `docker` is either
present on the host or it isn't, and the CLI's behavior is stable/well-known.
"""

from __future__ import annotations

import asyncio
import shlex
import shutil
import tempfile
import time
import uuid
from pathlib import Path
from typing import AsyncIterator

from .base import CommandResult, IsolationLevel, OutputChunk, Sandbox


class DockerUnavailableError(RuntimeError):
    pass


DEFAULT_IMAGE = "python:3.11-slim"


class DockerSandbox(Sandbox):
    isolation_level = IsolationLevel.CONTAINER

    def __init__(
        self,
        image: str = DEFAULT_IMAGE,
        cpu_limit: str = "2",
        memory_limit: str = "2g",
        pids_limit: int = 256,
        network: bool = False,
        keep_on_stop: bool = False,
    ):
        self.image = image
        self.cpu_limit = cpu_limit
        self.memory_limit = memory_limit
        self.pids_limit = pids_limit
        self.network = network
        self.keep_on_stop = keep_on_stop

        self.container_name = f"localbench-{uuid.uuid4().hex[:10]}"
        self._host_dir: Path | None = None
        self._seed_dir: Path | None = None
        self._started = False
        self._last_result: CommandResult | None = None

    @staticmethod
    async def check_available() -> bool:
        try:
            proc = await asyncio.create_subprocess_exec(
                "docker", "info",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            rc = await proc.wait()
            return rc == 0
        except FileNotFoundError:
            return False

    async def start(self, seed_dir: Path) -> None:
        self._seed_dir = seed_dir
        self._host_dir = Path(tempfile.mkdtemp(prefix="localbench-sbx-"))
        shutil.copytree(seed_dir, self._host_dir, dirs_exist_ok=True)

        cmd = [
            "docker", "run", "-d",
            "--name", self.container_name,
            "-v", f"{self._host_dir}:/workspace",
            "-w", "/workspace",
            "--cpus", self.cpu_limit,
            "--memory", self.memory_limit,
            "--pids-limit", str(self.pids_limit),
        ]
        if not self.network:
            cmd += ["--network", "none"]
        cmd += [self.image, "sleep", "infinity"]

        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        _, stderr = await proc.communicate()
        if proc.returncode != 0:
            raise DockerUnavailableError(
                f"docker run failed: {stderr.decode(errors='replace')}"
            )
        self._started = True

    async def stop(self) -> None:
        if self._started:
            proc = await asyncio.create_subprocess_exec(
                "docker", "rm", "-f", self.container_name,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await proc.wait()
            self._started = False
        if self._host_dir and self._host_dir.exists() and not self.keep_on_stop:
            shutil.rmtree(self._host_dir, ignore_errors=True)

    def _host_path(self, rel_path: str) -> Path:
        assert self._host_dir is not None
        p = (self._host_dir / rel_path).resolve()
        if not p.is_relative_to(self._host_dir.resolve()):
            raise ValueError(f"path escapes sandbox: {rel_path}")
        return p

    async def read_file(self, rel_path: str) -> str:
        p = self._host_path(rel_path)
        return await asyncio.to_thread(p.read_text, encoding="utf-8")

    async def write_file(self, rel_path: str, content: str) -> None:
        p = self._host_path(rel_path)
        await asyncio.to_thread(p.parent.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(p.write_text, content, encoding="utf-8")

    async def delete_file(self, rel_path: str) -> None:
        p = self._host_path(rel_path)
        if p.is_dir():
            await asyncio.to_thread(shutil.rmtree, p, True)
        elif p.exists():
            await asyncio.to_thread(p.unlink)

    async def list_dir(self, rel_path: str = ".") -> list[str]:
        p = self._host_path(rel_path)
        if not p.exists():
            return []
        return sorted(str(child.relative_to(self._host_dir)) for child in p.rglob("*"))

    async def exists(self, rel_path: str) -> bool:
        return self._host_path(rel_path).exists()

    async def run_command_stream(
        self, command: str, timeout_s: float
    ) -> AsyncIterator[OutputChunk]:
        start = time.monotonic()
        docker_cmd = [
            "docker", "exec", self.container_name,
            "sh", "-c", command,
        ]
        proc = await asyncio.create_subprocess_exec(
            *docker_cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        stdout_buf: list[str] = []
        stderr_buf: list[str] = []
        timed_out = False

        async def pump(stream, buf, name):
            while True:
                line = await stream.readline()
                if not line:
                    break
                text = line.decode(errors="replace")
                buf.append(text)
                yield OutputChunk(stream=name, data=text)

        async def merged():
            out_gen = pump(proc.stdout, stdout_buf, "stdout")
            err_gen = pump(proc.stderr, stderr_buf, "stderr")
            out_task = asyncio.ensure_future(out_gen.__anext__())
            err_task = asyncio.ensure_future(err_gen.__anext__())
            pending = {out_task: out_gen, err_task: err_gen}
            while pending:
                done, _ = await asyncio.wait(pending.keys(), return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    gen = pending.pop(task)
                    try:
                        chunk = task.result()
                        yield chunk
                        pending[asyncio.ensure_future(gen.__anext__())] = gen
                    except StopAsyncIteration:
                        continue

        try:
            async with asyncio.timeout(timeout_s):
                async for chunk in merged():
                    yield chunk
                await proc.wait()
        except (asyncio.TimeoutError, TimeoutError):
            timed_out = True
            proc.kill()
            await proc.wait()

        self._last_result = CommandResult(
            exit_code=proc.returncode if proc.returncode is not None else -1,
            stdout="".join(stdout_buf),
            stderr="".join(stderr_buf),
            timed_out=timed_out,
            duration_s=time.monotonic() - start,
        )

    @property
    def last_result(self) -> CommandResult | None:
        return self._last_result

    async def snapshot_diff(self, seed_dir: Path) -> dict:
        assert self._host_dir is not None
        return _diff_trees(seed_dir, self._host_dir)


DEFAULT_IGNORE_PATTERNS = (
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".git",
    "node_modules",
    ".venv",
    "venv",
)


def _is_ignored(rel_path, ignore_patterns) -> bool:
    parts = rel_path.parts
    return any(
        part == pattern or part.endswith(".pyc")
        for part in parts
        for pattern in ignore_patterns
    )


def _diff_trees(before: Path, after: Path, ignore_patterns=DEFAULT_IGNORE_PATTERNS) -> dict:
    before_files = {
        p.relative_to(before): p for p in before.rglob("*")
        if p.is_file() and not _is_ignored(p.relative_to(before), ignore_patterns)
    }
    after_files = {
        p.relative_to(after): p for p in after.rglob("*")
        if p.is_file() and not _is_ignored(p.relative_to(after), ignore_patterns)
    }

    added = sorted(str(p) for p in after_files.keys() - before_files.keys())
    removed = sorted(str(p) for p in before_files.keys() - after_files.keys())
    modified = []
    for rel in before_files.keys() & after_files.keys():
        try:
            if before_files[rel].read_bytes() != after_files[rel].read_bytes():
                modified.append(str(rel))
        except OSError:
            modified.append(str(rel))
    modified.sort()
    return {"added": added, "removed": removed, "modified": modified}
