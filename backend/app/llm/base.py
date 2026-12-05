"""The ``LLMProvider`` protocol and helpers shared by adapters."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator, Iterable
from typing import Any, Protocol

from app.llm.types import (
    Capabilities,
    ChatChunk,
    ChatRequest,
    ChatResponse,
    FinishReason,
    ModelInfo,
    ToolCall,
    ToolSpec,
    Usage,
)


class LLMProvider(Protocol):
    """One configured provider account. Implementations raise only ``LLMError``."""

    provider_id: str

    def capabilities(self) -> Capabilities: ...

    def stream(self, request: ChatRequest) -> AsyncIterator[ChatChunk]: ...

    async def chat(self, request: ChatRequest) -> ChatResponse: ...

    async def embed(self, texts: list[str], model: str) -> list[list[float]]: ...

    async def list_models(self) -> list[ModelInfo]: ...

    async def aclose(self) -> None: ...


async def collect(model: str, chunks: AsyncIterator[ChatChunk]) -> ChatResponse:
    """Aggregate a stream into a single response (``chat`` = streamed and collected)."""
    text: list[str] = []
    calls: list[ToolCall] = []
    usage = Usage()
    finish: FinishReason = "other"
    async for chunk in chunks:
        if chunk.kind == "text":
            text.append(chunk.text)
        elif chunk.kind == "tool_call" and chunk.tool_call is not None:
            calls.append(chunk.tool_call)
        elif chunk.kind == "done":
            usage = chunk.usage or usage
            finish = chunk.finish_reason or finish
    return ChatResponse(text="".join(text), tool_calls=calls, usage=usage, finish_reason=finish, model=model)


_WIRE_SAFE = re.compile(r"[^a-zA-Z0-9_-]")


class ToolNames:
    """JARVIS tool names (``memory.search``) ↔ provider-safe names (``memory__search``)."""

    def __init__(self, tools: Iterable[ToolSpec]) -> None:
        self._to_wire: dict[str, str] = {}
        self._from_wire: dict[str, str] = {}
        for tool in tools:
            wire = _WIRE_SAFE.sub("_", tool.name.replace(".", "__"))[:64]
            self._to_wire[tool.name] = wire
            self._from_wire[wire] = tool.name

    def wire(self, name: str) -> str:
        return self._to_wire.get(name) or _WIRE_SAFE.sub("_", name.replace(".", "__"))[:64]

    def jarvis(self, wire_name: str) -> str:
        return self._from_wire.get(wire_name, wire_name)


def parse_arguments(raw: str | None) -> dict[str, Any]:
    """Tool-call arguments from a model are untrusted JSON; malformed input becomes ``{}``
    plus a marker the tool layer reports back to the model as an error."""
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except ValueError:
        return {"__invalid_json__": True}
    return value if isinstance(value, dict) else {"__invalid_json__": True}
