"""FakeLLMProvider: scripted and deterministic, for tests and offline development.

Each call consumes the next :class:`FakeTurn`; when the script runs out the provider
answers with a fixed echo. Every request is recorded in ``requests`` so tests can
assert exactly what would have been sent to a real provider (CG-1, secrets, context).
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field

from app.llm.base import collect
from app.llm.errors import ErrorKind, LLMError
from app.llm.types import (
    Capabilities,
    ChatChunk,
    ChatRequest,
    ChatResponse,
    FinishReason,
    ModelInfo,
    ToolCall,
    Usage,
)


@dataclass
class FakeTurn:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    error: ErrorKind | None = None  # raised before any output…
    error_after_chunks: int | None = None  # …or after this many text chunks
    chunk_delay_s: float = 0.0
    finish_reason: FinishReason | None = None
    usage: Usage | None = None


Script = list[FakeTurn] | Callable[[ChatRequest], FakeTurn]


class FakeLLMProvider:
    def __init__(
        self,
        provider_id: str = "fake",
        script: Script | None = None,
        models: tuple[str, ...] = ("fake-small", "fake-large"),
        embedding_dim: int = 8,
    ) -> None:
        self.provider_id = provider_id
        self._script: Script = script if script is not None else []
        self.models = models
        self.embedding_dim = embedding_dim
        self.requests: list[ChatRequest] = []
        self.list_models_error: ErrorKind | None = None
        self.closed = False

    def capabilities(self) -> Capabilities:
        return Capabilities(streaming=True, tools=True, vision=True, embeddings=True)

    def _next_turn(self, request: ChatRequest) -> FakeTurn:
        if callable(self._script):
            return self._script(request)
        if self._script:
            return self._script.pop(0)
        last = request.messages[-1].content if request.messages else ""
        return FakeTurn(text=f"Fake reply to: {last}")

    async def stream(self, request: ChatRequest) -> AsyncIterator[ChatChunk]:
        self.requests.append(request)
        if request.model not in self.models:
            raise LLMError("model_not_found", self.provider_id, 404)
        turn = self._next_turn(request)
        if turn.error and turn.error_after_chunks is None:
            raise LLMError(turn.error, self.provider_id, _status_for(turn.error))
        words = turn.text.split(" ") if turn.text else []
        for index, word in enumerate(words):
            if turn.error and turn.error_after_chunks is not None and index >= turn.error_after_chunks:
                raise LLMError(turn.error, self.provider_id, _status_for(turn.error))
            if turn.chunk_delay_s:
                await asyncio.sleep(turn.chunk_delay_s)
            yield ChatChunk(kind="text", text=word if index == 0 else " " + word)
        for call in turn.tool_calls:
            yield ChatChunk(kind="tool_call", tool_call=call)
        usage = turn.usage or Usage(
            tokens_in=sum(len(m.content.split()) for m in request.messages) + 10,
            tokens_out=max(len(words), 1),
        )
        finish = turn.finish_reason or ("tool_calls" if turn.tool_calls else "stop")
        yield ChatChunk(kind="done", usage=usage, finish_reason=finish)

    async def chat(self, request: ChatRequest) -> ChatResponse:
        return await collect(request.model, self.stream(request))

    async def embed(self, texts: list[str], model: str) -> list[list[float]]:
        vectors = []
        for text in texts:
            digest = hashlib.sha256(text.encode("utf-8")).digest()
            vectors.append([digest[i] / 255 for i in range(self.embedding_dim)])
        return vectors

    async def list_models(self) -> list[ModelInfo]:
        if self.list_models_error:
            raise LLMError(self.list_models_error, self.provider_id, _status_for(self.list_models_error))
        return [ModelInfo(id=m, display_name=m) for m in self.models]

    async def aclose(self) -> None:
        self.closed = True


def _status_for(kind: ErrorKind) -> int | None:
    return {
        "timeout": None,
        "connection": None,
        "rate_limited": 429,
        "server_error": 503,
        "auth": 401,
        "bad_request": 400,
        "refused": None,
        "model_not_found": 404,
    }.get(kind)
