"""
Thin Ollama HTTP client.

No model names are hard-coded anywhere in this file or in localbench in
general (requirement #2): available models are discovered at runtime via
GET /api/tags, and any model Ollama knows about is usable, including ones
installed after this code was written.

Token/timing data reported by Ollama in the final streamed chunk (eval_count,
prompt_eval_count, eval_duration, ...) is passed through verbatim as
`native_usage`. localbench never invents numbers for fields Ollama doesn't
provide (requirement #24) — if a model/server doesn't report them, they are
simply absent (None), and calling code must treat missing usage as "unknown",
never as zero.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

import httpx


class OllamaError(RuntimeError):
    pass


class OllamaConnectionError(OllamaError):
    pass


@dataclass
class ModelInfo:
    name: str
    size_bytes: int | None = None
    parameter_size: str | None = None
    quantization: str | None = None
    family: str | None = None
    modified_at: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class ChatChunk:
    """One streamed piece of a chat response."""
    role: str | None = None
    content_delta: str = ""
    thinking_delta: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    done: bool = False
    native_usage: dict[str, Any] | None = None  # only set on the final (done) chunk


class OllamaClient:
    def __init__(self, base_url: str = "http://localhost:11434", timeout: float = 600.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def list_models(self) -> list[ModelInfo]:
        async with httpx.AsyncClient(timeout=30.0) as client:
            try:
                resp = await client.get(f"{self.base_url}/api/tags")
                resp.raise_for_status()
            except httpx.ConnectError as exc:
                raise OllamaConnectionError(
                    f"Could not reach Ollama at {self.base_url}. "
                    f"Is `ollama serve` running?"
                ) from exc
            data = resp.json()
        models = []
        for m in data.get("models", []):
            details = m.get("details", {}) or {}
            models.append(
                ModelInfo(
                    name=m["name"],
                    size_bytes=m.get("size"),
                    parameter_size=details.get("parameter_size"),
                    quantization=details.get("quantization_level"),
                    family=details.get("family"),
                    modified_at=m.get("modified_at"),
                    raw=m,
                )
            )
        return models

    async def show_model(self, name: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(f"{self.base_url}/api/show", json={"name": name})
            resp.raise_for_status()
            return resp.json()

    async def chat_stream(
        self,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        options: dict[str, Any] | None = None,
    ) -> AsyncIterator[ChatChunk]:
        """Stream a chat completion. Yields ChatChunk objects as they arrive.

        Whether `thinking_delta` or `tool_calls` are ever populated depends
        entirely on whether the specific model/Ollama version supports and
        emits them — we surface whatever is actually present and nothing more.
        """
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
        }
        if tools:
            body["tools"] = tools
        if options:
            body["options"] = options

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                async with client.stream(
                    "POST", f"{self.base_url}/api/chat", json=body
                ) as resp:
                    if resp.status_code != 200:
                        text = await resp.aread()
                        raise OllamaError(
                            f"Ollama chat request failed ({resp.status_code}): "
                            f"{text.decode(errors='replace')[:500]}"
                        )
                    async for line in resp.aiter_lines():
                        if not line.strip():
                            continue
                        try:
                            data = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        yield self._parse_chunk(data)
            except httpx.ConnectError as exc:
                raise OllamaConnectionError(
                    f"Lost connection to Ollama at {self.base_url}"
                ) from exc

    @staticmethod
    def _parse_chunk(data: dict[str, Any]) -> ChatChunk:
        msg = data.get("message", {}) or {}
        chunk = ChatChunk(
            role=msg.get("role"),
            content_delta=msg.get("content", "") or "",
            thinking_delta=msg.get("thinking", "") or "",
            tool_calls=msg.get("tool_calls", []) or [],
            done=bool(data.get("done")),
        )
        if chunk.done:
            usage_keys = (
                "total_duration", "load_duration",
                "prompt_eval_count", "prompt_eval_duration",
                "eval_count", "eval_duration",
            )
            usage = {k: data[k] for k in usage_keys if k in data}
            chunk.native_usage = usage or None
        return chunk

    async def is_available(self) -> bool:
        try:
            await self.list_models()
            return True
        except OllamaError:
            return False
