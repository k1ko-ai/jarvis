import asyncio

import pytest

from app.llm.base import ToolNames, parse_arguments
from app.llm.errors import LLMError, kind_for_status
from app.llm.fake import FakeLLMProvider, FakeTurn
from app.llm.types import ChatMessage, ChatRequest, ToolCall, ToolSpec, Usage


def req(text: str = "Hi", model: str = "fake-small") -> ChatRequest:
    return ChatRequest(model=model, messages=(ChatMessage.user(text),))


async def test_scripted_turns_are_deterministic_and_recorded() -> None:
    call = ToolCall(id="c1", name="time.now", arguments={"tz": "UTC"})
    fake = FakeLLMProvider(
        script=[FakeTurn(tool_calls=[call]), FakeTurn(text="It is noon", usage=Usage(3, 4))]
    )
    first = await fake.chat(req("time?"))
    second = await fake.chat(req("thanks"))
    third = await fake.chat(req("echo me"))

    assert (first.finish_reason, first.tool_calls) == ("tool_calls", [call])
    assert (second.text, second.usage) == ("It is noon", Usage(3, 4))
    assert third.text == "Fake reply to: echo me"
    assert [r.messages[-1].content for r in fake.requests] == ["time?", "thanks", "echo me"]


async def test_errors_before_and_during_the_stream() -> None:
    fake = FakeLLMProvider(
        script=[
            FakeTurn(error="rate_limited"),
            FakeTurn(text="one two three", error="connection", error_after_chunks=2),
        ]
    )
    with pytest.raises(LLMError) as caught:
        await fake.chat(req())
    assert caught.value.kind == "rate_limited" and caught.value.status == 429

    received: list[str] = []
    with pytest.raises(LLMError) as caught:
        async for chunk in fake.stream(req()):
            received.append(chunk.text)
    assert received == ["one", " two"] and caught.value.fallback_eligible


async def test_unknown_model_and_cancellation() -> None:
    fake = FakeLLMProvider(script=lambda _r: FakeTurn(text="slow " * 50, chunk_delay_s=0.05))
    with pytest.raises(LLMError) as caught:
        await fake.chat(req(model="missing"))
    assert caught.value.kind == "model_not_found"

    task = asyncio.create_task(fake.chat(req()))
    await asyncio.sleep(0.1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_embeddings_and_models() -> None:
    fake = FakeLLMProvider()
    [a, b] = await fake.embed(["x", "x"], "fake-embed")
    assert a == b and len(a) == 8
    assert [m.id for m in await fake.list_models()] == ["fake-small", "fake-large"]
    fake.list_models_error = "auth"
    with pytest.raises(LLMError):
        await fake.list_models()


def test_tool_names_round_trip_and_bad_arguments() -> None:
    names = ToolNames([ToolSpec("memory.search", "", {}), ToolSpec("time.now", "", {})])
    assert names.wire("memory.search") == "memory__search"
    assert names.jarvis("memory__search") == "memory.search"
    assert parse_arguments('{"q": 1}') == {"q": 1}
    assert parse_arguments("not json") == {"__invalid_json__": True}
    assert parse_arguments("[1]") == {"__invalid_json__": True}
    assert parse_arguments(None) == {}


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (401, "auth"),
        (403, "auth"),
        (402, "rate_limited"),
        (429, "rate_limited"),
        (404, "model_not_found"),
        (408, "timeout"),
        (504, "timeout"),
        (500, "server_error"),
        (529, "server_error"),
        (400, "bad_request"),
    ],
)
def test_status_mapping(status: int, kind: str) -> None:
    assert kind_for_status(status) == kind
