"""Contract tests for the OpenAI, Anthropic and Google adapters (Phase 2 acceptance 10):
chat, streaming, tool-call round-trip and error → fallback classification, against
recorded wire formats. No network, no real keys."""

from __future__ import annotations

import base64
from typing import Any

import httpx2
import pytest
from llm_wire import (
    SYNTHETIC_KEY,
    Wire,
    anthropic_sse,
    google_sse,
    json_response,
    openai_sse,
)

from app.llm.anthropic_provider import AnthropicProvider
from app.llm.base import LLMProvider
from app.llm.errors import LLMError
from app.llm.google_provider import GoogleProvider
from app.llm.openai_provider import OpenAICompatibleProvider, OpenAIProvider
from app.llm.types import ChatMessage, ChatRequest, ImagePart, ToolResult, ToolSpec

TIME_TOOL = ToolSpec(
    name="time.now",
    description="Current time",
    parameters={"type": "object", "properties": {"tz": {"type": "string"}}, "required": ["tz"]},
)


def make(kind: str, wire: Wire) -> LLMProvider:
    client = wire.client()
    if kind == "openai":
        return OpenAIProvider("openai", SYNTHETIC_KEY, max_retries=0, http_client=client)
    if kind == "compatible":
        return OpenAICompatibleProvider(
            "local", None, "http://127.0.0.1:11434/v1", max_retries=0, http_client=client
        )
    if kind == "anthropic":
        return AnthropicProvider("anthropic", SYNTHETIC_KEY, max_retries=0, http_client=client)
    return GoogleProvider("google", SYNTHETIC_KEY, max_retries=0, http_client=client)


def request(model: str, *messages: ChatMessage, tools: tuple[ToolSpec, ...] = ()) -> ChatRequest:
    return ChatRequest(
        model=model, messages=messages, system="You are JARVIS.", tools=tools, max_tokens=256, temperature=0.2
    )


async def drain(provider: LLMProvider, req: ChatRequest) -> list[Any]:
    return [chunk async for chunk in provider.stream(req)]


# ---------------------------------------------------------------- OpenAI wire


def oa_chunk(delta: dict[str, Any], finish: str | None = None) -> dict[str, Any]:
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion.chunk",
        "created": 1,
        "model": "gpt-test",
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }


OA_USAGE = {
    "id": "chatcmpl-1",
    "object": "chat.completion.chunk",
    "created": 1,
    "model": "gpt-test",
    "choices": [],
    "usage": {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17},
}


def openai_text() -> Any:
    return openai_sse(
        [
            oa_chunk({"role": "assistant", "content": "Hel"}),
            oa_chunk({"content": "lo"}),
            oa_chunk({}, "stop"),
            OA_USAGE,
        ]
    )


def openai_tool_call() -> Any:
    return openai_sse(
        [
            oa_chunk(
                {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "time__now", "arguments": '{"tz"'},
                        }
                    ],
                }
            ),
            oa_chunk({"tool_calls": [{"index": 0, "function": {"arguments": ': "UTC"}'}}]}),
            oa_chunk({}, "tool_calls"),
            OA_USAGE,
        ]
    )


# ------------------------------------------------------------- Anthropic wire


def an_start() -> dict[str, Any]:
    return {
        "type": "message_start",
        "message": {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-test",
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": {"input_tokens": 12, "output_tokens": 1},
        },
    }


def an_end(stop: str) -> list[dict[str, Any]]:
    return [
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop, "stop_sequence": None},
            "usage": {"output_tokens": 5},
        },
        {"type": "message_stop"},
    ]


def anthropic_text() -> Any:
    return anthropic_sse(
        [
            an_start(),
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Hel"}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "lo"}},
            {"type": "content_block_stop", "index": 0},
            *an_end("end_turn"),
        ]
    )


def anthropic_tool_call() -> Any:
    return anthropic_sse(
        [
            an_start(),
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "tool_use", "id": "call_1", "name": "time__now", "input": {}},
            },
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "input_json_delta", "partial_json": '{"tz"'},
            },
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "input_json_delta", "partial_json": ': "UTC"}'},
            },
            {"type": "content_block_stop", "index": 0},
            *an_end("tool_use"),
        ]
    )


# ---------------------------------------------------------------- Google wire

SIGNATURE = base64.b64encode(b"opaque-thought-signature").decode()


def g_resp(parts: list[dict[str, Any]], finish: str | None = None, usage: bool = False) -> dict[str, Any]:
    candidate: dict[str, Any] = {"content": {"role": "model", "parts": parts}, "index": 0}
    if finish:
        candidate["finishReason"] = finish
    body: dict[str, Any] = {"candidates": [candidate], "modelVersion": "gemini-test"}
    if usage:
        body["usageMetadata"] = {"promptTokenCount": 12, "candidatesTokenCount": 5, "totalTokenCount": 17}
    return body


def google_text() -> Any:
    return google_sse([g_resp([{"text": "Hel"}]), g_resp([{"text": "lo"}], "STOP", usage=True)])


def google_tool_call() -> Any:
    return google_sse(
        [
            g_resp(
                [
                    {
                        "functionCall": {"name": "time__now", "args": {"tz": "UTC"}},
                        "thoughtSignature": SIGNATURE,
                    }
                ],
                "STOP",
                usage=True,
            )
        ]
    )


TEXT = {"openai": openai_text, "compatible": openai_text, "anthropic": anthropic_text, "google": google_text}
TOOL = {
    "openai": openai_tool_call,
    "compatible": openai_tool_call,
    "anthropic": anthropic_tool_call,
    "google": google_tool_call,
}
MODEL = {
    "openai": "gpt-test",
    "compatible": "local-test",
    "anthropic": "claude-test",
    "google": "gemini-test",
}
KINDS = ["openai", "compatible", "anthropic", "google"]


# ---------------------------------------------------------------- tests


@pytest.mark.parametrize("kind", KINDS)
async def test_streaming_text_and_usage(kind: str) -> None:
    wire = Wire(TEXT[kind]())
    provider = make(kind, wire)

    chunks = await drain(provider, request(MODEL[kind], ChatMessage.user("Hi")))

    assert "".join(c.text for c in chunks if c.kind == "text") == "Hello"
    done = chunks[-1]
    assert done.kind == "done" and done.finish_reason == "stop"
    assert (done.usage.tokens_in, done.usage.tokens_out) == (12, 5)
    assert SYNTHETIC_KEY not in wire.requests[0].content.decode()
    await provider.aclose()


@pytest.mark.parametrize("kind", KINDS)
async def test_chat_collects_the_stream(kind: str) -> None:
    provider = make(kind, Wire(TEXT[kind]()))
    response = await provider.chat(request(MODEL[kind], ChatMessage.user("Hi")))
    assert (response.text, response.finish_reason, response.model) == ("Hello", "stop", MODEL[kind])


@pytest.mark.parametrize("kind", KINDS)
async def test_tool_call_round_trip(kind: str) -> None:
    wire = Wire(TOOL[kind](), TEXT[kind]())
    provider = make(kind, wire)
    first = await provider.chat(
        request(MODEL[kind], ChatMessage.user("What time is it?"), tools=(TIME_TOOL,))
    )

    assert first.finish_reason == "tool_calls"
    [call] = first.tool_calls
    assert (call.name, call.arguments) == ("time.now", {"tz": "UTC"})

    second = await provider.chat(
        request(
            MODEL[kind],
            ChatMessage.user("What time is it?"),
            ChatMessage.assistant("", (call,)),
            ChatMessage.tool(ToolResult(call_id=call.id, name=call.name, content="12:00 UTC")),
            tools=(TIME_TOOL,),
        )
    )
    assert second.text == "Hello"

    sent = wire.body(1)
    if kind in ("openai", "compatible"):
        assert sent["tools"][0]["function"]["name"] == "time__now"
        assistant, tool = sent["messages"][2], sent["messages"][3]
        assert assistant["tool_calls"][0]["function"] == {"name": "time__now", "arguments": '{"tz": "UTC"}'}
        assert tool == {"role": "tool", "tool_call_id": "call_1", "content": "12:00 UTC"}
        assert sent["messages"][0] == {"role": "system", "content": "You are JARVIS."}
        token_param = "max_completion_tokens" if kind == "openai" else "max_tokens"
        assert sent[token_param] == 256
    elif kind == "anthropic":
        assert sent["system"] == "You are JARVIS."
        assert sent["tools"][0]["input_schema"] == TIME_TOOL.parameters
        assert sent["messages"][1]["content"][0] == {
            "type": "tool_use",
            "id": "call_1",
            "name": "time__now",
            "input": {"tz": "UTC"},
        }
        assert sent["messages"][2] == {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "call_1", "content": "12:00 UTC", "is_error": False}
            ],
        }
    else:
        assert sent["systemInstruction"]["parts"][0]["text"] == "You are JARVIS."
        model_turn, tool_turn = sent["contents"][1], sent["contents"][2]
        assert model_turn["role"] == "model"
        assert model_turn["parts"][0]["functionCall"] == {"name": "time__now", "args": {"tz": "UTC"}}
        # Gemini thought signatures must travel back unchanged.
        assert model_turn["parts"][0]["thoughtSignature"] == SIGNATURE
        assert tool_turn["parts"][0]["functionResponse"] == {
            "name": "time__now",
            "response": {"result": "12:00 UTC"},
        }
        assert "automaticFunctionCalling" not in str(sent)  # SDK-side option, never sent


async def test_anthropic_merges_parallel_tool_results_into_one_user_turn() -> None:
    wire = Wire(anthropic_text())
    provider = make("anthropic", wire)
    first = ToolResult(call_id="a", name="time.now", content="1")
    second = ToolResult(call_id="b", name="time.now", content="2")
    await provider.chat(
        request(
            "claude-test",
            ChatMessage.user("Hi"),
            ChatMessage.tool(first),
            ChatMessage.tool(second),
            ChatMessage.user("and?"),
        )
    )
    messages = wire.body()["messages"]
    assert [m["role"] for m in messages] == ["user"]
    assert [b["type"] for b in messages[0]["content"]] == ["text", "tool_result", "tool_result", "text"]


@pytest.mark.parametrize("kind", ["openai", "anthropic", "google"])
async def test_images_are_sent_inline(kind: str) -> None:
    wire = Wire(TEXT[kind]())
    provider = make(kind, wire)
    image = ImagePart(mime="image/png", data=b"\x89PNG synthetic")
    await provider.chat(request(MODEL[kind], ChatMessage.user("What is this?", (image,))))
    encoded = base64.b64encode(image.data).decode()
    assert encoded in wire.requests[0].content.decode()


def error_body(kind: str, status: int) -> dict[str, Any]:
    if kind == "anthropic":
        return {"type": "error", "error": {"type": "api_error", "message": "synthetic"}}
    if kind == "google":
        return {"error": {"code": status, "message": "synthetic", "status": "UNAVAILABLE"}}
    return {"error": {"message": "synthetic", "type": "server_error", "code": None}}


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(
    ("status", "expected", "fallback"),
    [
        (429, "rate_limited", True),
        (500, "server_error", True),
        (503, "server_error", True),
        (400, "bad_request", False),
        (401, "auth", False),
        (404, "model_not_found", False),
    ],
)
async def test_http_errors_are_classified_for_fallback(
    kind: str, status: int, expected: str, fallback: bool
) -> None:
    wire = Wire(json_response(status, error_body(kind, status)))
    provider = make(kind, wire)
    with pytest.raises(LLMError) as caught:
        await provider.chat(request(MODEL[kind], ChatMessage.user("Hi")))
    assert caught.value.kind == expected
    assert caught.value.fallback_eligible is fallback
    assert SYNTHETIC_KEY not in str(caught.value)
    assert "synthetic" not in caught.value.message  # provider body is never copied


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (httpx2.ReadTimeout("synthetic"), "timeout"),
        (httpx2.ConnectError("synthetic"), "connection"),
    ],
)
async def test_transport_errors_are_fallback_eligible(kind: str, exc: Exception, expected: str) -> None:
    provider = make(kind, Wire(exc))
    with pytest.raises(LLMError) as caught:
        await provider.chat(request(MODEL[kind], ChatMessage.user("Hi")))
    assert caught.value.kind == expected
    assert caught.value.fallback_eligible


async def test_refusals_are_not_errors_and_never_fall_back() -> None:
    openai_refusal = openai_sse(
        [oa_chunk({"role": "assistant", "refusal": "I can't help with that."}), oa_chunk({}, "stop")]
    )
    anthropic_refusal = anthropic_sse([an_start(), *an_end("refusal")])
    google_refusal = google_sse([g_resp([], "SAFETY", usage=True)])
    for kind, wire_response in (
        ("openai", openai_refusal),
        ("anthropic", anthropic_refusal),
        ("google", google_refusal),
    ):
        response = await make(kind, Wire(wire_response)).chat(request(MODEL[kind], ChatMessage.user("Hi")))
        assert response.finish_reason == "refused", kind


async def test_anthropic_overloaded_event_inside_stream_is_a_server_error() -> None:
    wire = Wire(
        anthropic_sse(
            [an_start(), {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}]
        )
    )
    with pytest.raises(LLMError) as caught:
        await make("anthropic", wire).chat(request("claude-test", ChatMessage.user("Hi")))
    assert caught.value.kind == "server_error" and caught.value.fallback_eligible


async def test_length_finish_reason() -> None:
    wire = Wire(openai_sse([oa_chunk({"content": "Hel"}), oa_chunk({}, "length"), OA_USAGE]))
    response = await make("openai", wire).chat(request("gpt-test", ChatMessage.user("Hi")))
    assert response.finish_reason == "length"


async def test_list_models() -> None:
    openai_models = json_response(
        200,
        {
            "object": "list",
            "data": [
                {"id": "gpt-b", "object": "model", "created": 1, "owned_by": "x"},
                {"id": "gpt-a", "object": "model", "created": 1, "owned_by": "x"},
            ],
        },
    )
    anthropic_models = json_response(
        200,
        {
            "data": [
                {
                    "type": "model",
                    "id": "claude-test",
                    "display_name": "Claude Test",
                    "created_at": "2026-01-01T00:00:00Z",
                }
            ],
            "has_more": False,
            "first_id": "claude-test",
            "last_id": "claude-test",
        },
    )
    google_models = json_response(
        200,
        {
            "models": [
                {
                    "name": "models/gemini-test",
                    "displayName": "Gemini Test",
                    "supportedActions": ["generateContent"],
                }
            ]
        },
    )
    assert [m.id for m in await make("openai", Wire(openai_models)).list_models()] == ["gpt-a", "gpt-b"]
    [claude] = await make("anthropic", Wire(anthropic_models)).list_models()
    assert (claude.id, claude.display_name) == ("claude-test", "Claude Test")
    [gemini] = await make("google", Wire(google_models)).list_models()
    assert (gemini.id, gemini.display_name) == ("gemini-test", "Gemini Test")


@pytest.mark.parametrize("kind", ["openai", "anthropic", "google"])
async def test_key_travels_only_in_auth_header(kind: str) -> None:
    wire = Wire(TEXT[kind]())
    await make(kind, wire).chat(request(MODEL[kind], ChatMessage.user("Hi")))
    sent = wire.requests[0]
    assert SYNTHETIC_KEY not in str(sent.url)
    assert SYNTHETIC_KEY not in sent.content.decode()
    header = {"openai": "authorization", "anthropic": "authorization", "google": "x-goog-api-key"}[kind]
    assert SYNTHETIC_KEY in sent.headers[header]


async def test_embeddings() -> None:
    openai_embed = json_response(
        200,
        {
            "object": "list",
            "data": [
                {"object": "embedding", "index": 1, "embedding": [0.3, 0.4]},
                {"object": "embedding", "index": 0, "embedding": [0.1, 0.2]},
            ],
            "model": "embed-test",
            "usage": {"prompt_tokens": 2, "total_tokens": 2},
        },
    )
    assert await make("openai", Wire(openai_embed)).embed(["a", "b"], "embed-test") == [
        [0.1, 0.2],
        [0.3, 0.4],
    ]
    google_embed = json_response(200, {"embeddings": [{"values": [0.5, 0.6]}]})
    assert await make("google", Wire(google_embed)).embed(["a"], "embed-test") == [[0.5, 0.6]]
    with pytest.raises(LLMError) as caught:
        await make("anthropic", Wire()).embed(["a"], "any")
    assert caught.value.kind == "unsupported"
