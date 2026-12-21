"""
LocalProcessSandbox: fallback isolation when Docker is not available.

IMPORTANT — read before trusting this for anything sensitive:

This backend confines file operations to a temp directory by path-prefix
checks, and runs shell commands with that directory as cwd. That is all it
does. It does NOT:

  * prevent a command from reading/writing anywhere else the OS user can
    reach (home directory, other benchmarks' scratch dirs, etc.)
  * prevent network access
  * enforce CPU/memory/pid limits
  * prevent the command from outliving the sandbox object if it detaches

It exists only so localbench remains usable on machines without Docker.
localbench surfaces `isolation_level == PROCESS_ONLY` in run metadata and
CLI banners specifically so nobody mistakes this for a real security
boundary. Prefer DockerSandbox whenever Docker is available.
"""

from __future__ import annotations

import asyncio
import shutil
import tempfile
import time
from pathlib import Path
from typing import AsyncIterator

from .base import CommandResult, IsolationLevel, OutputChunk, Sandbox


class LocalProcessSandbox(Sandbox):
    isolation_level = IsolationLevel.PROCESS_ONLY

    def __init__(self):
        self._workdir: Path | None = None
        self._seed_dir: Path | None = None
        self._last_result: CommandResult | None = None

    async def start(self, seed_dir: Path) -> None:
        self._seed_dir = seed_dir
        self._workdir = Path(tempfile.mkdtemp(prefix="localbench-sbx-"))
        shutil.copytree(seed_dir, self._workdir, dirs_exist_ok=True)

    async def stop(self) -> None:
        if self._workdir and self._workdir.exists():
            shutil.rmtree(self._workdir, ignore_errors=True)

    def _path(self, rel_path: str) -> Path:
        assert self._workdir is not None
        p = (self._workdir / rel_path).resolve()
        if not p.is_relative_to(self._workdir.resolve()):
            raise ValueError(f"path escapes sandbox: {rel_path}")
        return p

    async def read_file(self, rel_path: str) -> str:
        return await asyncio.to_thread(self._path(rel_path).read_text, encoding="utf-8")

    async def write_file(self, rel_path: str, content: str) -> None:
        p = self._path(rel_path)
        await asyncio.to_thread(p.parent.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(p.write_text, content, encoding="utf-8")

    async def delete_file(self, rel_path: str) -> None:
        p = self._path(rel_path)
        if p.is_dir():
            await asyncio.to_thread(shutil.rmtree, p, True)
        elif p.exists():
            await asyncio.to_thread(p.unlink)

    async def list_dir(self, rel_path: str = ".") -> list[str]:
        p = self._path(rel_path)
        if not p.exists():
            return []
        return sorted(str(c.relative_to(self._workdir)) for c in p.rglob("*"))

    async def exists(self, rel_path: str) -> bool:
        return self._path(rel_path).exists()

    async def run_command_stream(
        self, command: str, timeout_s: float
    ) -> AsyncIterator[OutputChunk]:
        start = time.monotonic()
        proc = await asyncio.create_subprocess_shell(
            command,
            cwd=str(self._workdir),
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
            try:
                proc.kill()
            except ProcessLookupError:
                pass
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
        from .docker_sandbox import _diff_trees
        assert self._workdir is not None
        return _diff_trees(seed_dir, self._workdir)
