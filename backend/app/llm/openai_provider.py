"""OpenAI (GPT) and OpenAI-compatible adapters over Chat Completions."""

from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx2
import openai

from app.llm.base import ToolNames, collect, parse_arguments
from app.llm.errors import LLMError
from app.llm.sdk_errors import map_sdk_error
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

_FINISH: dict[str, FinishReason] = {
    "stop": "stop",
    "length": "length",
    "tool_calls": "tool_calls",
    "function_call": "tool_calls",
    "content_filter": "refused",
}
_CAUGHT = (openai.OpenAIError, httpx2.HTTPError)


class OpenAIProvider:
    kind = "openai"
    max_tokens_param = "max_completion_tokens"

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
        self._client = openai.AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout_s,
            max_retries=max_retries,
            http_client=http_client,
        )

    def capabilities(self) -> Capabilities:
        return Capabilities(streaming=True, tools=True, vision=True, embeddings=True)

    def _payload(self, request: ChatRequest, names: ToolNames) -> dict[str, Any]:
        messages: list[dict[str, Any]] = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        for message in request.messages:
            if message.role == "user":
                content: Any = message.content
                if message.images:
                    content = [{"type": "text", "text": message.content}] + [
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:{img.mime};base64,{base64.b64encode(img.data).decode()}"
                            },
                        }
                        for img in message.images
                    ]
                messages.append({"role": "user", "content": content})
            elif message.role == "assistant":
                item: dict[str, Any] = {"role": "assistant", "content": message.content or None}
                if message.tool_calls:
                    item["tool_calls"] = [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {
                                "name": names.wire(call.name),
                                "arguments": json.dumps(call.arguments),
                            },
                        }
                        for call in message.tool_calls
                    ]
                messages.append(item)
            elif message.tool_result is not None:
                messages.append(
                    {"role": "tool", "tool_call_id": message.tool_result.call_id, "content": message.content}
                )
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
            self.max_tokens_param: request.max_tokens,
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": names.wire(tool.name),
                        "description": tool.description,
                        "parameters": tool.parameters,
                    },
                }
                for tool in request.tools
            ]
        return payload

    async def stream(self, request: ChatRequest) -> AsyncIterator[ChatChunk]:
        names = ToolNames(request.tools)
        partial: dict[int, dict[str, str]] = {}
        usage = Usage()
        finish: FinishReason = "other"
        refused = False
        try:
            stream = await self._client.chat.completions.create(**self._payload(request, names))
            try:
                async for chunk in stream:
                    if chunk.usage is not None:
                        usage = Usage(chunk.usage.prompt_tokens or 0, chunk.usage.completion_tokens or 0)
                    for choice in chunk.choices:
                        delta = choice.delta
                        if delta.content:
                            yield ChatChunk(kind="text", text=delta.content)
                        if getattr(delta, "refusal", None):
                            refused = True
                        for tool_delta in delta.tool_calls or []:
                            slot = partial.setdefault(tool_delta.index, {"id": "", "name": "", "args": ""})
                            if tool_delta.id:
                                slot["id"] = tool_delta.id
                            if tool_delta.function is not None:
                                if tool_delta.function.name:
                                    slot["name"] = tool_delta.function.name
                                if tool_delta.function.arguments:
                                    slot["args"] += tool_delta.function.arguments
                        if choice.finish_reason:
                            finish = _FINISH.get(choice.finish_reason, "other")
            finally:
                await stream.close()
        except _CAUGHT as exc:
            raise map_sdk_error(openai, exc, self.provider_id) from None
        for index in sorted(partial):
            slot = partial[index]
            yield ChatChunk(
                kind="tool_call",
                tool_call=ToolCall(
                    id=slot["id"] or f"call_{index}",
                    name=names.jarvis(slot["name"]),
                    arguments=parse_arguments(slot["args"]),
                ),
            )
        if refused:
            finish = "refused"
        yield ChatChunk(kind="done", usage=usage, finish_reason=finish)

    async def chat(self, request: ChatRequest) -> ChatResponse:
        return await collect(request.model, self.stream(request))

    async def embed(self, texts: list[str], model: str) -> list[list[float]]:
        try:
            response = await self._client.embeddings.create(model=model, input=texts)
        except _CAUGHT as exc:
            raise map_sdk_error(openai, exc, self.provider_id) from None
        return [list(item.embedding) for item in sorted(response.data, key=lambda item: item.index)]

    async def list_models(self) -> list[ModelInfo]:
        try:
            return sorted(
                [ModelInfo(id=model.id) async for model in self._client.models.list()], key=lambda m: m.id
            )
        except _CAUGHT as exc:
            raise map_sdk_error(openai, exc, self.provider_id) from None

    async def aclose(self) -> None:
        await self._client.close()


class OpenAICompatibleProvider(OpenAIProvider):
    """Any server speaking the OpenAI Chat Completions protocol (Ollama, LM Studio, vLLM, …)."""

    kind = "openai_compatible"
    max_tokens_param = "max_tokens"

    def __init__(
        self,
        provider_id: str,
        api_key: str | None,
        base_url: str,
        timeout_s: float = 60.0,
        max_retries: int = 1,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        if not base_url:
            raise LLMError("bad_request", provider_id)
        # Local servers often need no key; the SDK insists on a non-empty one.
        super().__init__(provider_id, api_key or "not-needed", base_url, timeout_s, max_retries, http_client)

    def capabilities(self) -> Capabilities:
        return Capabilities(streaming=True, tools=True, vision=False, embeddings=True)
