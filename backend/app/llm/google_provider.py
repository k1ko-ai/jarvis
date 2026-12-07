"""Google (Gemini) adapter over the google-genai SDK (Gemini Developer API)."""

from __future__ import annotations

import base64
from collections.abc import AsyncIterator
from typing import Any

import httpx2
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.llm.base import ToolNames, collect
from app.llm.errors import LLMError, kind_for_status
from app.llm.sdk_errors import map_transport_error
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

_REFUSAL_REASONS = {
    "SAFETY",
    "RECITATION",
    "BLOCKLIST",
    "PROHIBITED_CONTENT",
    "SPII",
    "IMAGE_SAFETY",
    "IMAGE_PROHIBITED_CONTENT",
    "MODEL_ARMOR",
}
_CAUGHT = (genai_errors.APIError, httpx2.HTTPError)
_SIGNATURE = "thought_signature"  # key in ToolCall.extra (base64 text, JSON-safe)
_PROVIDER_ID = "gemini_id"  # key in ToolCall.extra when Gemini supplied a call id


def _map_error(exc: BaseException, provider: str) -> LLMError:
    if isinstance(exc, genai_errors.APIError):
        status = int(exc.code) if isinstance(exc.code, int) else 0
        return LLMError(kind_for_status(status) if status else "unknown", provider, status or None)
    return map_transport_error(exc, provider)


def _parts(message: ChatMessage, names: ToolNames) -> tuple[str, list[types.Part]]:
    if message.role == "user":
        parts = [types.Part.from_bytes(data=img.data, mime_type=img.mime) for img in message.images]
        if message.content:
            parts.append(types.Part(text=message.content))
        return "user", parts
    if message.role == "assistant":
        parts = [types.Part(text=message.content)] if message.content else []
        for call in message.tool_calls:
            signature = call.extra.get(_SIGNATURE)
            parts.append(
                types.Part(
                    function_call=types.FunctionCall(
                        id=call.extra.get(_PROVIDER_ID), name=names.wire(call.name), args=call.arguments
                    ),
                    thought_signature=base64.b64decode(signature) if signature else None,
                )
            )
        return "model", parts
    result = message.tool_result
    assert result is not None
    response = {"error": result.content} if result.is_error else {"result": result.content}
    call_id = result.call_id if not result.call_id.startswith("jarvis_") else None
    return "user", [
        types.Part(
            function_response=types.FunctionResponse(
                id=call_id, name=names.wire(result.name), response=response
            )
        )
    ]


def to_contents(request: ChatRequest, names: ToolNames) -> list[types.Content]:
    contents: list[types.Content] = []
    for message in request.messages:
        role, parts = _parts(message, names)
        if not parts:
            continue
        if contents and contents[-1].role == role and contents[-1].parts is not None:
            contents[-1].parts.extend(parts)
        else:
            contents.append(types.Content(role=role, parts=parts))
    return contents


class GoogleProvider:
    kind = "google"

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
        options = types.HttpOptions(
            timeout=int(timeout_s * 1000),
            base_url=base_url,
            httpx_async_client=http_client,
            retry_options=types.HttpRetryOptions(attempts=max_retries + 1) if max_retries else None,
        )
        self._client = genai.Client(api_key=api_key, http_options=options)

    def capabilities(self) -> Capabilities:
        return Capabilities(streaming=True, tools=True, vision=True, embeddings=True)

    def _config(self, request: ChatRequest, names: ToolNames) -> types.GenerateContentConfig:
        config: dict[str, Any] = {
            "max_output_tokens": request.max_tokens,
            # JARVIS runs tools itself (permission levels, audit): never let the SDK call them.
            "automatic_function_calling": types.AutomaticFunctionCallingConfig(disable=True),
        }
        if request.system:
            config["system_instruction"] = request.system
        if request.temperature is not None:
            config["temperature"] = request.temperature
        if request.tools:
            config["tools"] = [
                types.Tool(
                    function_declarations=[
                        types.FunctionDeclaration(
                            name=names.wire(t.name),
                            description=t.description,
                            parameters_json_schema=t.parameters,
                        )
                        for t in request.tools
                    ]
                )
            ]
        return types.GenerateContentConfig(**config)

    async def stream(self, request: ChatRequest) -> AsyncIterator[ChatChunk]:
        names = ToolNames(request.tools)
        usage = Usage()
        finish: FinishReason = "other"
        saw_calls = False
        count = 0
        try:
            responses = await self._client.aio.models.generate_content_stream(
                model=request.model, contents=to_contents(request, names), config=self._config(request, names)
            )
            async for response in responses:
                meta = response.usage_metadata
                if meta is not None:
                    usage.tokens_in = meta.prompt_token_count or usage.tokens_in
                    usage.tokens_out = (meta.candidates_token_count or 0) + (meta.thoughts_token_count or 0)
                feedback = response.prompt_feedback
                if feedback is not None and feedback.block_reason:
                    finish = "refused"
                for candidate in response.candidates or []:
                    for part in (candidate.content.parts if candidate.content else None) or []:
                        if part.thought:
                            continue
                        if part.function_call is not None:
                            saw_calls = True
                            count += 1
                            call = part.function_call
                            extra: dict[str, Any] = {}
                            if call.id:
                                extra[_PROVIDER_ID] = call.id
                            if part.thought_signature:
                                extra[_SIGNATURE] = base64.b64encode(part.thought_signature).decode()
                            yield ChatChunk(
                                kind="tool_call",
                                tool_call=ToolCall(
                                    id=call.id or f"jarvis_{count}",
                                    name=names.jarvis(call.name or ""),
                                    arguments=dict(call.args or {}),
                                    extra=extra,
                                ),
                            )
                        elif part.text:
                            yield ChatChunk(kind="text", text=part.text)
                    reason = candidate.finish_reason
                    if reason is not None:
                        name = reason.name if hasattr(reason, "name") else str(reason)
                        if name in _REFUSAL_REASONS:
                            finish = "refused"
                        elif name == "MAX_TOKENS":
                            finish = "length"
                        elif name == "STOP":
                            finish = "stop"
                        else:
                            finish = "other"
        except _CAUGHT as exc:
            raise _map_error(exc, self.provider_id) from None
        if saw_calls and finish == "stop":
            finish = "tool_calls"
        yield ChatChunk(kind="done", usage=usage, finish_reason=finish)

    async def chat(self, request: ChatRequest) -> ChatResponse:
        return await collect(request.model, self.stream(request))

    async def embed(self, texts: list[str], model: str) -> list[list[float]]:
        try:
            # Typed as Any: the SDK's union of content types is invariant in list[...] (mypy).
            contents: Any = list(texts)
            response = await self._client.aio.models.embed_content(model=model, contents=contents)
        except _CAUGHT as exc:
            raise _map_error(exc, self.provider_id) from None
        return [list(item.values or []) for item in response.embeddings or []]

    async def list_models(self) -> list[ModelInfo]:
        try:
            pager = await self._client.aio.models.list()
            models = [
                ModelInfo(id=(model.name or "").removeprefix("models/"), display_name=model.display_name)
                async for model in pager
            ]
        except _CAUGHT as exc:
            raise _map_error(exc, self.provider_id) from None
        return [model for model in models if model.id]

    async def aclose(self) -> None:
        await self._client.aio.aclose()
