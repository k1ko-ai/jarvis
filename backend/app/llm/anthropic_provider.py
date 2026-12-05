"""Anthropic (Claude) adapter over the Messages API."""

from __future__ import annotations

import base64
from collections.abc import AsyncIterator
from typing import Any

import anthropic
import httpx2

from app.llm.base import ToolNames, collect, parse_arguments
from app.llm.errors import LLMError
from app.llm.sdk_errors import map_sdk_error
from app.llm.types import (
    Capabilities,
    ChatChunk,
    ChatMessage,
    ChatRequest,
    ChatResponse,
    FinishReason,
    ModelInfo,
    ToolCall,
    Usage,
)

_FINISH: dict[str, FinishReason] = {
    "end_turn": "stop",
    "stop_sequence": "stop",
    "max_tokens": "length",
    "tool_use": "tool_calls",
    "refusal": "refused",
}
_CAUGHT = (anthropic.AnthropicError, httpx2.HTTPError)


def _blocks(message: ChatMessage, names: ToolNames) -> tuple[str, list[dict[str, Any]]]:
    if message.role == "user":
        blocks: list[dict[str, Any]] = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": image.mime,
                    "data": base64.b64encode(image.data).decode(),
                },
            }
            for image in message.images
        ]
        if message.content:
            blocks.append({"type": "text", "text": message.content})
        return "user", blocks
    if message.role == "assistant":
        blocks = [{"type": "text", "text": message.content}] if message.content else []
        blocks += [
            {"type": "tool_use", "id": call.id, "name": names.wire(call.name), "input": call.arguments}
            for call in message.tool_calls
        ]
        return "assistant", blocks
    result = message.tool_result
    assert result is not None
    return "user", [
        {
            "type": "tool_result",
            "tool_use_id": result.call_id,
            "content": result.content,
            "is_error": result.is_error,
        }
    ]


def to_messages(request: ChatRequest, names: ToolNames) -> list[dict[str, Any]]:
    """Consecutive turns of the same role are merged: tool results of one assistant
    turn must arrive together in a single user message."""
    merged: list[dict[str, Any]] = []
    for message in request.messages:
        role, blocks = _blocks(message, names)
        if not blocks:
            continue
        if merged and merged[-1]["role"] == role:
            merged[-1]["content"].extend(blocks)
        else:
            merged.append({"role": role, "content": blocks})
    return merged


class AnthropicProvider:
    kind = "anthropic"

    def __init__(
        self,
        provider_id: str,
        api_key: str,
        base_url: str | None = None,
        timeout_s: float = 60.0,
        max_retries: int = 1,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        self.provider_id = provider_id
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout_s,
            max_retries=max_retries,
            http_client=http_client,
        )

    def capabilities(self) -> Capabilities:
        return Capabilities(streaming=True, tools=True, vision=True, embeddings=False)

    async def stream(self, request: ChatRequest) -> AsyncIterator[ChatChunk]:
        names = ToolNames(request.tools)
        payload: dict[str, Any] = {
            "model": request.model,
            "max_tokens": request.max_tokens,
            "messages": to_messages(request, names),
            "stream": True,
        }
        if request.system:
            payload["system"] = request.system
        # The current Messages API has no sampling parameters: ChatRequest.temperature is ignored here.
        if request.tools:
            payload["tools"] = [
                {"name": names.wire(t.name), "description": t.description, "input_schema": t.parameters}
                for t in request.tools
            ]
        usage = Usage()
        finish: FinishReason = "other"
        tools_open: dict[int, dict[str, str]] = {}
        try:
            stream = await self._client.messages.create(**payload)
            try:
                async for event in stream:
                    kind = event.type
                    if kind == "message_start":
                        start_usage = event.message.usage
                        usage.tokens_in = (
                            (start_usage.input_tokens or 0)
                            + (getattr(start_usage, "cache_creation_input_tokens", None) or 0)
                            + (getattr(start_usage, "cache_read_input_tokens", None) or 0)
                        )
                        usage.tokens_out = start_usage.output_tokens or 0
                    elif kind == "content_block_start" and event.content_block.type == "tool_use":
                        block = event.content_block
                        tools_open[event.index] = {"id": block.id, "name": block.name, "json": ""}
                    elif kind == "content_block_delta":
                        delta = event.delta
                        if delta.type == "text_delta" and delta.text:
                            yield ChatChunk(kind="text", text=delta.text)
                        elif delta.type == "input_json_delta" and event.index in tools_open:
                            tools_open[event.index]["json"] += delta.partial_json
                    elif kind == "content_block_stop" and event.index in tools_open:
                        slot = tools_open.pop(event.index)
                        yield ChatChunk(
                            kind="tool_call",
                            tool_call=ToolCall(
                                id=slot["id"],
                                name=names.jarvis(slot["name"]),
                                arguments=parse_arguments(slot["json"]),
                            ),
                        )
                    elif kind == "message_delta":
                        if event.delta.stop_reason:
                            finish = _FINISH.get(event.delta.stop_reason, "other")
                        if event.usage is not None and event.usage.output_tokens is not None:
                            usage.tokens_out = event.usage.output_tokens
            finally:
                await stream.close()
        except _CAUGHT as exc:
            raise map_sdk_error(anthropic, exc, self.provider_id) from None
        yield ChatChunk(kind="done", usage=usage, finish_reason=finish)

    async def chat(self, request: ChatRequest) -> ChatResponse:
        return await collect(request.model, self.stream(request))

    async def embed(self, texts: list[str], model: str) -> list[list[float]]:
        raise LLMError("unsupported", self.provider_id)

    async def list_models(self) -> list[ModelInfo]:
        try:
            return [
                ModelInfo(id=model.id, display_name=getattr(model, "display_name", None))
                async for model in self._client.models.list()
            ]
        except _CAUGHT as exc:
            raise map_sdk_error(anthropic, exc, self.provider_id) from None

    async def aclose(self) -> None:
        await self._client.close()
